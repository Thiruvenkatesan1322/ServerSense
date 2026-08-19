"""Governed LangGraph workflow for evidence-based ticket investigation."""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, Callable, Dict, List, Optional, TypedDict

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from langgraph.graph import END, START, StateGraph

import llm_client
from vector_db_service import NmonVectorDB

from nmon_monitor.managed_models import ChatSession, TicketAgentRun

from . import agent_policy_service, agent_risk_service, intent_rules_service, operational_intelligence_service
from .knowledge_graph_service import KnowledgeGraphQuestionService
from .skill_registry_service import get_skill_registry


APPROVED_TOOLS = {
    "timescale_analysis": "Measured baselines, episodes, forecasts, and correlations",
    "qdrant_history": "Similar time-series windows, incidents, and knowledge documents",
    "neo4j_context": "Ownership, workloads, dependencies, and business impact",
    "governed_playbook": "Approved diagnosis, action, verification, and rollback steps",
}

LAB_REMEDIATION_ACTIONS = {
    "cpu": {
        "action_id": "temporarily_pause_high_cpu_lab_task",
        "selected_action": (
            "Temporarily pause for 5 seconds the highest-CPU process running under "
            "~/serversense_lab_tasks, only when it uses at least 20% CPU."
        ),
        "verify": "Confirm the process resumed automatically and CPU usage decreased.",
        "rollback": "Automatic: SIGCONT resumes the process after 5 seconds.",
        "risk": "low",
    },
    "memory": {
        "action_id": "terminate_high_memory_lab_task",
        "selected_action": (
            "Send SIGTERM to the highest-memory process running under "
            "~/serversense_lab_tasks, only when it uses at least 10% memory."
        ),
        "verify": "Confirm memory usage decreased and the lab task stopped cleanly.",
        "rollback": "Restart the lab task manually if it is still required.",
        "risk": "medium",
    },
    "disk": {
        "action_id": "clean_old_lab_temp_files",
        "selected_action": (
            "Delete only regular files older than 24 hours under ~/serversense_lab_tmp."
        ),
        "verify": "Confirm reclaimed bytes and improved free space on the lab filesystem.",
        "rollback": "Deleted temporary files are not restored; required files must not be placed there.",
        "risk": "medium",
    },
    "network": {
        "action_id": "temporarily_pause_network_lab_task",
        "selected_action": (
            "Temporarily pause for 5 seconds an established-network process running under "
            "~/serversense_lab_tasks."
        ),
        "verify": "Confirm the process resumed automatically and network traffic decreased.",
        "rollback": "Automatic: SIGCONT resumes the process after 5 seconds.",
        "risk": "low",
    },
}

AGENT_SSH_USER = "thiru"
AGENT_SSH_HOST = "192.168.36.129"
AGENT_SSH_TARGET = f"{AGENT_SSH_USER}@{AGENT_SSH_HOST}"
AGENT_SERVER_NAME = "serversense_lab"
_IP_ADDRESS = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_LEGACY_SERVER = re.compile(r"\bprod-server-(?:0[1-9]|10)\b", re.IGNORECASE)
_SSH_TARGET = re.compile(
    r"\bssh\s+(?:(?P<user>[A-Za-z0-9_.-]+)@)?(?P<host>[A-Za-z0-9_.-]+)",
    re.IGNORECASE,
)


class TicketAgentState(TypedDict, total=False):
    run_id: str
    ticket: str
    hostname: Optional[str]
    metric: str
    execution_target: str
    attempt: int
    conversation_context: str
    diagnosis: Dict[str, Any]
    service_inventory: Dict[str, Any]
    plan: List[str]
    selected_tools: List[str]
    context: Dict[str, Any]
    evidence: List[Dict[str, Any]]
    reasoning: Dict[str, Any]
    policy: Dict[str, Any]
    proposed_action: Dict[str, Any]
    execution: Dict[str, Any]
    validation: Dict[str, Any]
    attempt_history: List[Dict[str, Any]]
    decisions: List[Dict[str, Any]]
    escalation: Dict[str, Any]
    status: str
    errors: List[str]


def _safe_json(content: str) -> Dict[str, Any]:
    raw = (content or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE)
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        return {}
    try:
        payload = json.loads(raw[start:end + 1])
        return payload if isinstance(payload, dict) else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def _proposal_from_policy(
    state: TicketAgentState,
    policy: Dict[str, Any],
) -> Dict[str, Any]:
    return {
        "title": f"ServerSense lab {state['metric']} remediation attempt {policy['attempt']}",
        "risk": policy["risk"],
        "approval_required": True,
        "attempt": policy["attempt"],
        "max_attempts": policy["max_attempts"],
        "policy_id": policy["policy_id"],
        "policy_version": policy["policy_version"],
        "actions": [policy["description"]],
        "selected_action": policy["description"],
        "verify": policy["verification"],
        "rollback": policy["rollback"],
        "execution_mode": "ssh_after_approval",
        "execution_target": state["execution_target"],
        "execution_allowed": True,
        "execution_action": policy["action_id"],
        "catalog_document_id": policy.get("catalog_document_id"),
        "parameters": policy["parameters"],
    }


class TicketAgentWorkflow:
    def __init__(
        self,
        chat: Callable[..., Dict[str, Any]] = None,
        vector_db_factory: Callable[[], Any] = NmonVectorDB,
        graph_context_factory: Callable[[], Any] = KnowledgeGraphQuestionService,
        diagnosis_func: Callable[..., Dict[str, Any]] = None,
        action_executor: Callable[..., Dict[str, Any]] = None,
        validation_func: Callable[..., Dict[str, Any]] = None,
    ):
        if diagnosis_func is None or action_executor is None or validation_func is None:
            from .serversense_lab_service import (
                diagnose_serversense_lab,
                execute_serversense_lab_remediation,
                validate_serversense_lab,
            )
            diagnosis_func = diagnosis_func or diagnose_serversense_lab
            action_executor = action_executor or execute_serversense_lab_remediation
            validation_func = validation_func or validate_serversense_lab
        self.chat = chat or llm_client.chat
        self.vector_db_factory = vector_db_factory
        self.graph_context_factory = graph_context_factory
        self.diagnosis_func = diagnosis_func
        self.action_executor = action_executor
        self.validation_func = validation_func
        self.graph = self._build_investigation_graph()
        self.execution_graph = self._build_execution_graph()

    def _build_investigation_graph(self):
        builder = StateGraph(TicketAgentState)
        builder.add_node("diagnose", self._diagnose)
        builder.add_node("no_issue", self._no_issue)
        builder.add_node("plan", self._plan)
        builder.add_node("select_tools", self._select_tools)
        builder.add_node("gather_context", self._gather_context)
        builder.add_node("reason", self._reason)
        builder.add_node("policy", self._policy_engine)
        builder.add_node("await_approval", self._await_approval)
        builder.add_edge(START, "diagnose")
        builder.add_conditional_edges(
            "diagnose",
            self._route_diagnosis,
            {"confirmed": "select_tools", "no_issue": "no_issue", "failed": END},
        )
        builder.add_edge("no_issue", END)
        builder.add_edge("select_tools", "gather_context")
        builder.add_edge("gather_context", "plan")
        builder.add_edge("plan", "reason")
        builder.add_edge("reason", "policy")
        builder.add_edge("policy", "await_approval")
        builder.add_edge("await_approval", END)
        return builder.compile()

    def _build_execution_graph(self):
        builder = StateGraph(TicketAgentState)
        builder.add_node("action", self._action_agent)
        builder.add_node("validate", self._validation_agent)
        builder.add_node("advance_attempt", self._advance_attempt)
        builder.add_node("policy", self._policy_engine)
        builder.add_node("await_approval", self._await_approval)
        builder.add_node("resolved", self._resolved)
        builder.add_node("escalated", self._escalated)
        builder.add_edge(START, "action")
        builder.add_edge("action", "validate")
        builder.add_conditional_edges(
            "validate",
            self._route_validation,
            {"resolved": "resolved", "retry": "advance_attempt", "escalated": "escalated"},
        )
        builder.add_edge("advance_attempt", "policy")
        builder.add_edge("policy", "await_approval")
        builder.add_edge("await_approval", END)
        builder.add_edge("resolved", END)
        builder.add_edge("escalated", END)
        return builder.compile()

    def invoke(self, ticket: str, conversation_context: str = "") -> TicketAgentState:
        self._validate_execution_target(ticket)
        metric = intent_rules_service.extract_metric(ticket)
        if metric not in {"cpu", "memory", "disk", "network"}:
            raise ValueError("Ticket agent requires CPU, memory, disk, or network")
        initial: TicketAgentState = {
            "run_id": uuid.uuid4().hex,
            "ticket": ticket,
            "hostname": AGENT_SERVER_NAME,
            "metric": metric,
            "execution_target": AGENT_SSH_TARGET,
            "attempt": 1,
            "conversation_context": conversation_context or "",
            "attempt_history": [],
            "decisions": [],
            "status": TicketAgentRun.STATUS_RUNNING,
            "errors": [],
        }
        return self.graph.invoke(initial)

    def resume_after_approval(self, state: TicketAgentState) -> TicketAgentState:
        if state.get("status") != TicketAgentRun.STATUS_APPROVED:
            raise ValueError("Ticket agent state must be approved before execution")
        return self.execution_graph.invoke(state)

    def _diagnose(self, state: TicketAgentState) -> Dict[str, Any]:
        try:
            diagnosis = self.diagnosis_func(state["metric"])
        except Exception as error:
            return {
                "status": TicketAgentRun.STATUS_FAILED,
                "errors": list(state.get("errors") or []) + [f"diagnosis: {error}"],
            }
        return {
            "diagnosis": diagnosis,
            "service_inventory": diagnosis.get("service_inventory") or {},
        }

    @staticmethod
    def _route_diagnosis(state: TicketAgentState) -> str:
        if state.get("status") == TicketAgentRun.STATUS_FAILED:
            return "failed"
        return "confirmed" if (state.get("diagnosis") or {}).get("issue_confirmed") else "no_issue"

    @staticmethod
    def _no_issue(_state: TicketAgentState) -> Dict[str, Any]:
        return {
            "status": TicketAgentRun.STATUS_NO_ISSUE,
            "proposed_action": {
                "approval_required": False,
                "execution_allowed": False,
                "selected_action": "No action required because the issue was not sustained.",
            },
        }

    @staticmethod
    def _validate_execution_target(ticket: str):
        text = ticket or ""
        legacy_server = _LEGACY_SERVER.search(text)
        if legacy_server:
            raise ValueError(
                f"Ticket agent can only operate on {AGENT_SERVER_NAME} "
                f"({AGENT_SSH_TARGET}); {legacy_server.group(0)} is not allowed"
            )
        for host in _IP_ADDRESS.findall(text):
            if host != AGENT_SSH_HOST:
                raise ValueError(
                    f"Ticket agent is restricted to {AGENT_SSH_TARGET}; "
                    f"alternate target {host} is not allowed"
                )
        for match in _SSH_TARGET.finditer(text):
            user = match.group("user") or AGENT_SSH_USER
            host = match.group("host")
            if user != AGENT_SSH_USER or host != AGENT_SSH_HOST:
                raise ValueError(
                    f"Ticket agent is restricted to {AGENT_SSH_TARGET}; "
                    f"alternate target {user}@{host} is not allowed"
                )

    @staticmethod
    def _plan(state: TicketAgentState) -> Dict[str, Any]:
        target = state.get("hostname") or "the affected server"
        metric = state.get("metric") or "reported symptoms"
        diagnosis = state.get("diagnosis") or {}
        inventory = state.get("service_inventory") or {}
        return {
            "plan": [
                f"Use the confirmed three-sample {metric} diagnosis for {target}.",
                f"Preserve {len(inventory.get('system_services') or [])} active system services "
                f"and {len(inventory.get('user_services') or [])} active user services.",
                f"Apply threshold {diagnosis.get('threshold')} with policy attempt {state.get('attempt', 1)}.",
                f"Keep any approved execution scoped to {state['execution_target']}.",
                "Consolidate live diagnosis, TimescaleDB, Qdrant SOP/history, and Neo4j topology.",
                "Select only the immutable policy action for the current attempt.",
            ]
        }

    @staticmethod
    def _select_tools(state: TicketAgentState) -> Dict[str, Any]:
        tools = ["skill_guidance", "qdrant_history", "governed_playbook"]
        if state.get("hostname"):
            tools.insert(1, "timescale_analysis")
            tools.insert(3, "neo4j_context")
        return {"selected_tools": tools}

    def _gather_context(self, state: TicketAgentState) -> Dict[str, Any]:
        context: Dict[str, Any] = {}
        evidence: List[Dict[str, Any]] = []
        errors = list(state.get("errors") or [])
        hostname = state.get("hostname")
        metric = state.get("metric")
        metrics = [metric] if metric in operational_intelligence_service.METRICS else None

        for tool in state.get("selected_tools") or []:
            try:
                if tool == "timescale_analysis" and hostname:
                    episodes = operational_intelligence_service.get_incident_episodes(
                        hostname, metrics
                    )
                    forecasts = operational_intelligence_service.build_capacity_forecasts(
                        hostname, metrics
                    )
                    timeline = operational_intelligence_service.build_root_cause_timeline(
                        hostname
                    )
                    context[tool] = {
                        "episodes": episodes[:12],
                        "forecasts": forecasts,
                        "drivers": (timeline.get("drivers") or [])[:10],
                        "evidence_points": timeline.get("evidence_points", 0),
                    }
                    evidence.append({
                        "source": "timescaledb",
                        "hostname": hostname,
                        "summary": (
                            f"{len(episodes)} anomaly episodes, {len(forecasts)} forecasts, "
                            f"and {len(context[tool]['drivers'])} metric relationships."
                        ),
                    })
                elif tool == "skill_guidance":
                    registry = get_skill_registry()
                    matches = registry.route(
                        metric=metric,
                        text=state["ticket"],
                        evidence_metrics=[metric] if metric else None,
                    )
                    selection = registry.select(matches)
                    skill = selection.primary
                    if skill is not None:
                        executable = [
                            action.title for action in skill.executable_actions()
                        ]
                        recommend = [
                            action.title for action in skill.actions
                            if action.kind == "remediate" and not action.execution_enabled
                        ]
                        context[tool] = {
                            "skill_id": skill.skill_id,
                            "title": skill.title,
                            "policy_id": skill.policy_id,
                            "executable_actions": executable,
                            "recommendation_only": recommend,
                            "validation": list(skill.validation),
                            "supporting_skills": [s.skill_id for s in selection.supporting],
                        }
                        evidence.append({
                            "source": "skill",
                            "hostname": hostname,
                            "summary": (
                                f"{skill.title}: {len(executable)} executable and "
                                f"{len(recommend)} recommendation-only governed actions."
                            ),
                        })
                    else:
                        context[tool] = {"skill_id": None}
                elif tool == "qdrant_history":
                    vector_db = self.vector_db_factory()
                    knowledge = vector_db.search_knowledge(state["ticket"], n_results=12)
                    knowledge = [item for item in knowledge if (
                        (item.get("metadata") or {}).get("hostname") in (None, "", hostname)
                        and (item.get("metadata") or {}).get("metric") in (None, metric)
                    )][:6]
                    windows = vector_db.find_similar_timeseries(
                        description=state["ticket"], hostname=hostname, n_results=6
                    )
                    context[tool] = {
                        "knowledge": knowledge,
                        "similar_windows": windows,
                    }
                    for item in (knowledge[:3] + windows[:3]):
                        evidence.append({
                            "source": "qdrant",
                            "hostname": (item.get("metadata") or {}).get("hostname") or hostname,
                            "summary": (item.get("document") or "")[:320],
                            "similarity": item.get("relevance", item.get("similarity")),
                        })
                elif tool == "neo4j_context" and hostname:
                    graph_service = self.graph_context_factory()
                    graph_context = (
                        graph_service.agent_context(hostname)
                        if hasattr(graph_service, "agent_context")
                        else graph_service.business_context(hostname)
                    )
                    context[tool] = graph_context
                    try:
                        if hasattr(graph_service, "agent_risk_context"):
                            context["risk_context"] = graph_service.agent_risk_context(hostname)
                    except Exception:
                        context["risk_context"] = {}
                    if graph_context.get("evidence"):
                        evidence.append(graph_context["evidence"])
                    else:
                        evidence.append({
                            "source": "neo4j",
                            "hostname": hostname,
                            "summary": (
                                f"{len(graph_context.get('runbooks') or [])} governed runbooks and "
                                f"{len(graph_context.get('policies') or [])} policy levels mapped."
                            ),
                        })
                elif tool == "governed_playbook":
                    incident_type = operational_intelligence_service._infer_incident_type(
                        state["ticket"],
                        (context.get("timescale_analysis") or {}).get("episodes") or [],
                    )
                    playbook = operational_intelligence_service.select_playbook(incident_type)
                    context[tool] = playbook
                    evidence.append({
                        "source": "governed_playbook",
                        "hostname": hostname,
                        "summary": (
                            f"{playbook['title']}; risk {playbook['risk']}; "
                            f"approval required {playbook['approval_required']}."
                        ),
                    })
            except Exception as error:
                errors.append(f"{tool}: {error}")
                context[tool] = {"unavailable": True, "error": str(error)}

        if state.get("conversation_context"):
            context["conversation"] = state["conversation_context"][-2000:]
        return {"context": context, "evidence": evidence, "errors": errors}

    def _reason(self, state: TicketAgentState) -> Dict[str, Any]:
        compact_context = json.dumps({
            "diagnosis": state.get("diagnosis") or {},
            "context": state.get("context") or {},
        }, default=str)[:12000]
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a governed server-ticket analyst. Reason only from supplied evidence. "
                    "Return JSON only with keys summary, likely_cause, confidence, risks, "
                    "evidence_refs. Never claim an exact process or confirmed customer impact "
                    "unless the evidence explicitly proves it. confidence must be 0 to 1."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Ticket: {state['ticket']}\nServer: {state.get('hostname')}\n"
                    f"Evidence: {compact_context}"
                ),
            },
        ]
        try:
            response = self.chat(
                messages=messages,
                options={"temperature": 0.0, "num_predict": 300},
            )
            reasoning = _safe_json(((response or {}).get("message") or {}).get("content", ""))
        except Exception as error:
            reasoning = {}
            errors = list(state.get("errors") or []) + [f"reason: {error}"]
        else:
            errors = list(state.get("errors") or [])
        if not reasoning:
            timescale = (state.get("context") or {}).get("timescale_analysis") or {}
            reasoning = {
                "summary": "Evidence was gathered, but model reasoning was unavailable.",
                "likely_cause": "Use measured episodes and correlations for manual review.",
                "confidence": 0.0,
                "risks": ["Do not execute remediation without operator validation."],
                "evidence_refs": [item.get("source") for item in state.get("evidence") or []],
                "measured_episodes": len(timescale.get("episodes") or []),
            }
        try:
            reasoning["confidence"] = max(0.0, min(1.0, float(reasoning.get("confidence", 0))))
        except (TypeError, ValueError):
            reasoning["confidence"] = 0.0
        return {"reasoning": reasoning, "errors": errors}

    @staticmethod
    def _policy_engine(state: TicketAgentState) -> Dict[str, Any]:
        policy = agent_policy_service.policy_for(
            state["metric"],
            int(state.get("attempt") or 1),
        )
        proposed_action = _proposal_from_policy(state, policy)
        skill_context = (state.get("context") or {}).get("skill_guidance") or {}
        if skill_context.get("skill_id"):
            proposed_action["skill_id"] = skill_context["skill_id"]
            proposed_action["governed_actions"] = {
                "executable": skill_context.get("executable_actions") or [],
                "recommendation_only": skill_context.get("recommendation_only") or [],
            }
        risk_context = (state.get("context") or {}).get("risk_context") or {}
        assessment = agent_risk_service.assess_risk(risk_context, metric=state["metric"])
        proposed_action["risk_assessment"] = assessment
        proposed_action["running_applications"] = _running_applications(state)
        if assessment.get("approval_mandatory"):
            proposed_action["approval_mandatory"] = True
        return {"policy": policy, "proposed_action": proposed_action}

    @staticmethod
    def _await_approval(_state: TicketAgentState) -> Dict[str, Any]:
        return {"status": TicketAgentRun.STATUS_AWAITING_APPROVAL}

    def _action_agent(self, state: TicketAgentState) -> Dict[str, Any]:
        attempt = int(state.get("attempt") or 1)
        try:
            execution = self.action_executor(state["metric"], attempt=attempt)
        except Exception as error:
            execution = {
                "executed": False,
                "metric": state["metric"],
                "attempt": attempt,
                "hostname": AGENT_SERVER_NAME,
                "execution_target": AGENT_SSH_TARGET,
                "error": str(error),
            }
        history = list(state.get("attempt_history") or [])
        history.append({
            "attempt": attempt,
            "policy": state.get("policy") or {},
            "action": execution,
        })
        return {"execution": execution, "attempt_history": history}

    def _validation_agent(self, state: TicketAgentState) -> Dict[str, Any]:
        try:
            validation = self.validation_func(
                state["metric"],
                state.get("diagnosis") or {},
                state.get("service_inventory") or {},
            )
        except Exception as error:
            validation = {
                "healthy": False,
                "metric_healthy": False,
                "services_healthy": False,
                "missing_services": [],
                "error": str(error),
            }
        history = list(state.get("attempt_history") or [])
        if history:
            history[-1] = {**history[-1], "validation": validation}
        return {"validation": validation, "attempt_history": history}

    @staticmethod
    def _route_validation(state: TicketAgentState) -> str:
        validation = state.get("validation") or {}
        if validation.get("healthy"):
            return "resolved"
        if not validation.get("services_healthy", False):
            return "escalated"
        if int(state.get("attempt") or 1) >= agent_policy_service.MAX_ATTEMPTS:
            return "escalated"
        return "retry"

    @staticmethod
    def _advance_attempt(state: TicketAgentState) -> Dict[str, Any]:
        return {"attempt": int(state.get("attempt") or 1) + 1}

    @staticmethod
    def _resolved(_state: TicketAgentState) -> Dict[str, Any]:
        return {"status": TicketAgentRun.STATUS_RESOLVED}

    @staticmethod
    def _escalated(state: TicketAgentState) -> Dict[str, Any]:
        validation = state.get("validation") or {}
        service_regression = not validation.get("services_healthy", True)
        return {
            "status": TicketAgentRun.STATUS_ESCALATED,
            "escalation": {
                "reason": (
                    "Validation detected a baseline service regression; automated retries stopped."
                    if service_regression else
                    "ServerSense AI could not restore verified health after three governed attempts."
                ),
                "attempts": len(state.get("attempt_history") or []),
                "missing_services": validation.get("missing_services") or [],
                "human_action_required": True,
            },
        }


def _running_applications(state: TicketAgentState) -> Dict[str, Any]:
    inventory = (
        state.get("service_inventory")
        or (state.get("diagnosis") or {}).get("service_inventory")
        or {}
    )
    neo4j = (state.get("context") or {}).get("neo4j_context") or {}
    workloads = [value for value in [neo4j.get("workload")] if value]
    top_processes = [
        {"command": item.get("command"), "pid": item.get("pid"), "cwd": item.get("cwd")}
        for item in ((state.get("diagnosis") or {}).get("top_lab_processes") or [])[:5]
        if item
    ]
    return {
        "workloads": workloads,
        "system_services": list(inventory.get("system_services") or [])[:20],
        "user_services": list(inventory.get("user_services") or [])[:20],
        "top_processes": top_processes,
    }


def _application_lines(apps: Dict[str, Any]) -> List[str]:
    if not apps:
        return []
    lines = ["\n**Running Applications (review before remediation)**"]
    if apps.get("workloads"):
        lines.append("- Workloads: " + ", ".join(str(item) for item in apps["workloads"]))
    if apps.get("top_processes"):
        lines.append("- Top processes: " + ", ".join(
            f"{item.get('command') or 'unknown'} (PID {item.get('pid')})"
            for item in apps["top_processes"]
        ))
    if apps.get("user_services"):
        lines.append("- User services: " + ", ".join(apps["user_services"][:8]))
    if apps.get("system_services"):
        lines.append("- System services: " + ", ".join(apps["system_services"][:8]))
    lines.append("Confirm these are expected before approving any action.")
    return lines


def _risk_lines(assessment: Dict[str, Any]) -> List[str]:
    if not assessment:
        return []
    lines = [
        "\n**Risk Assessment (graph-informed)**",
        f"- Level: {str(assessment.get('level', 'unknown')).upper()} "
        f"(score {assessment.get('score')})",
    ]
    for factor in assessment.get("factors") or []:
        if factor.get("triggered"):
            lines.append(f"- {factor.get('detail')}")
    if assessment.get("approval_mandatory"):
        lines.append(
            "- Approval is MANDATORY for this host; automated remediation is not permitted."
        )
    return lines


def format_ticket_agent_answer(state: TicketAgentState) -> str:
    diagnosis = state.get("diagnosis") or {}
    if state.get("status") == TicketAgentRun.STATUS_NO_ISSUE:
        values = ", ".join(str(value) for value in diagnosis.get("values") or [])
        lines = [
            "**Diagnosis Complete: No Sustained Issue**",
            f"- Server: `{state.get('hostname') or AGENT_SERVER_NAME}`",
            f"- Metric: {state.get('metric')}",
        ]
        if state.get("metric") == "cpu" and diagnosis.get("max_core_values"):
            lines.extend([
                "- Aggregate CPU samples: " + ", ".join(
                    str(value) for value in diagnosis.get("aggregate_values") or []
                ),
                "- Busiest-core samples: " + ", ".join(
                    str(value) for value in diagnosis["max_core_values"]
                ),
                "- Top governed-process samples: " + ", ".join(
                    str(value) for value in diagnosis.get("max_lab_process_values") or []
                ),
            ])
        else:
            lines.append(f"- Samples: {values or 'not available'}")
        lines.extend([
            f"- Result: {diagnosis.get('reason') or 'Threshold was not sustained.'}",
            "- Action: None. No approval or SSH remediation is required.",
        ])
        return "\n".join(lines)
    if state.get("status") == TicketAgentRun.STATUS_FAILED:
        return "**Diagnosis Failed**\n" + "; ".join(state.get("errors") or ["Unknown error"])

    reasoning = state.get("reasoning") or {}
    action = state.get("proposed_action") or {}
    metric = state.get("metric") or "resource"
    lines = [f"**{metric.upper()} Incident Confirmed**"]
    lines.append(f"- Server: `{state.get('hostname') or AGENT_SERVER_NAME}`")
    if state.get("metric") == "cpu" and diagnosis.get("max_core_values"):
        aggregate = diagnosis.get("aggregate_values") or []
        busiest = diagnosis.get("max_core_values") or []
        processes = diagnosis.get("max_lab_process_values") or []
        lines.extend([
            f"- Evidence: aggregate peak {max(aggregate):.1f}%, "
            f"busiest core {max(busiest):.1f}%, governed process {max(processes):.1f}%",
        ])
        top_process = next(
            (item for item in diagnosis.get("top_lab_processes") or [] if item),
            None,
        )
        if top_process:
            lines.append(
                f"- Suspect process: `{top_process.get('command') or 'unknown'}` "
                f"(PID {top_process.get('pid')}, `{top_process.get('cwd') or 'unknown cwd'}`)"
            )
    else:
        lines.append(
            "- Evidence samples: " + ", ".join(
                str(value) for value in diagnosis.get("values") or []
            )
        )
    lines.extend([
        "\n**Assessment**",
        f"- Likely cause: {reasoning.get('likely_cause') or 'Not established'}",
        f"- Confidence: {float(reasoning.get('confidence') or 0) * 100:.0f}%",
        *(
            [f"- Governed actions ({action['skill_id']}): "
             f"{', '.join((action.get('governed_actions') or {}).get('executable') or []) or 'none executable'}"]
            if action.get("skill_id") else []
        ),
        "\n**Selected Plan**",
        f"1. {action.get('selected_action')}",
        f"2. Validate: {action.get('verify')}",
        "3. If validation fails, stop and request fresh approval before the next governed attempt.",
        "\n**Safety**",
        f"- Risk: {action.get('risk')}",
        f"- Rollback: {action.get('rollback')}",
        f"- Execution target: `{state['execution_target']}` only",
        *_application_lines(action.get("running_applications")),
        *_risk_lines(action.get("risk_assessment")),
        "\n**Approval Required**",
        "Approve this plan or reject it. ServerSense never executes LLM-generated shell text; it will run only the selected allowlisted action.",
    ])
    return "\n".join(lines)


def format_ticket_agent_outcome(state: TicketAgentState) -> str:
    status = state.get("status")
    attempt = int(state.get("attempt") or 1)
    execution = state.get("execution") or {}
    validation = state.get("validation") or {}
    if status == TicketAgentRun.STATUS_RESOLVED:
        return "\n".join([
            f"**Resolved after attempt {attempt}**",
            f"- Action: {execution.get('action') or execution.get('reason') or 'Governed no-op'}",
            f"- Metric samples healthy: {'yes' if validation.get('metric_healthy') else 'no'}",
            f"- Baseline services healthy: {'yes' if validation.get('services_healthy') else 'no'}",
        ])
    if status == TicketAgentRun.STATUS_AWAITING_APPROVAL:
        action = state.get("proposed_action") or {}
        previous = max(1, attempt - 1)
        return "\n".join([
            f"**Attempt {previous} did not restore verified health**",
            f"- Metric healthy: {'yes' if validation.get('metric_healthy') else 'no'}",
            f"- Services healthy: {'yes' if validation.get('services_healthy') else 'no'}",
            f"- Missing services: {', '.join(validation.get('missing_services') or []) or 'none'}",
            f"\n**Fresh Approval Required for Attempt {attempt}**",
            f"- {action.get('selected_action')}",
            f"- Risk: {action.get('risk')}",
            f"- Rollback: {action.get('rollback')}",
        ])
    if status == TicketAgentRun.STATUS_ESCALATED:
        escalation = state.get("escalation") or {}
        return "\n".join([
            "**Human Escalation Required**",
            f"- {escalation.get('reason') or 'Three governed attempts did not restore health.'}",
            f"- Attempts completed: {escalation.get('attempts') or attempt}",
            "- ServerSense AI will perform no further action.",
        ])
    if status == TicketAgentRun.STATUS_REJECTED:
        return "**Proposal rejected.** No SSH action was executed."
    return f"**Agent status:** {status or 'unknown'}"


def start_ticket_agent(
    ticket: str,
    user,
    session_id: str = None,
    conversation_context: str = "",
    workflow: TicketAgentWorkflow = None,
) -> TicketAgentRun:
    session = None
    if session_id:
        session = ChatSession.objects.filter(session_id=session_id, user=user).first()
    if workflow is None:
        from .serversense_lab_service import sync_serversense_lab

        try:
            sync_serversense_lab()
        except Exception as error:
            raise ValueError(
                f"Unable to refresh {AGENT_SERVER_NAME} evidence: {error}"
            ) from error
        workflow = TicketAgentWorkflow()
    state = workflow.invoke(ticket, conversation_context=conversation_context)
    return TicketAgentRun.objects.create(
        run_id=state["run_id"],
        user=user,
        session=session,
        ticket_text=ticket,
        status=state["status"],
        state=state,
        proposed_action=state.get("proposed_action") or {},
    )


def decide_ticket_agent(
    run_id: str,
    user,
    decision: str,
    comment: str = "",
) -> TicketAgentRun:
    if decision not in {"approve", "reject"}:
        raise ValueError("Decision must be approve or reject")
    with transaction.atomic():
        run = TicketAgentRun.objects.select_for_update().get(run_id=run_id, user=user)
        if run.status != TicketAgentRun.STATUS_AWAITING_APPROVAL:
            raise ValueError("Ticket agent run is no longer awaiting approval")
        state = dict(run.state or {})
        run.status = (
            TicketAgentRun.STATUS_APPROVED
            if decision == "approve"
            else TicketAgentRun.STATUS_REJECTED
        )
        run.decision_comment = (comment or "")[:500]
        run.decided_by = user
        run.decided_at = timezone.now()
        state["status"] = run.status
        state["operator_decision"] = decision
        state["decision_comment"] = run.decision_comment
        decisions = list(state.get("decisions") or [])
        decisions.append({
            "attempt": int(state.get("attempt") or 1),
            "decision": decision,
            "comment": run.decision_comment,
            "decided_by": user.get_username(),
            "decided_at": run.decided_at.isoformat(),
        })
        state["decisions"] = decisions
        run.state = state
        run.save(update_fields=[
            "status", "decision_comment", "decided_by", "decided_at",
            "state", "proposed_action", "updated_at",
        ])
    return run


def execute_approved_ticket_agent(
    run: TicketAgentRun,
    workflow: TicketAgentWorkflow = None,
) -> TicketAgentRun:
    if run.status != TicketAgentRun.STATUS_APPROVED:
        raise ValueError("Ticket agent run must be approved before execution")
    state = dict(run.state or {})
    if state.get("hostname") != AGENT_SERVER_NAME:
        raise ValueError(f"Execution is restricted to {AGENT_SERVER_NAME}")
    if state.get("execution_target") != AGENT_SSH_TARGET:
        raise ValueError(f"Execution is restricted to {AGENT_SSH_TARGET}")
    lock_key = f"ticket_agent_execution_lock:{AGENT_SERVER_NAME}"
    if not cache.add(lock_key, run.run_id, timeout=180):
        run.status = TicketAgentRun.STATUS_AWAITING_APPROVAL
        state["status"] = TicketAgentRun.STATUS_AWAITING_APPROVAL
        state["operator_decision"] = "execution_deferred"
        run.state = state
        run.decision_comment = ""
        run.decided_by = None
        run.decided_at = None
        run.save(update_fields=[
            "status", "state", "decision_comment", "decided_by",
            "decided_at", "updated_at",
        ])
        raise ValueError(f"Another {AGENT_SERVER_NAME} remediation is already running")
    try:
        workflow = workflow or TicketAgentWorkflow()
        resumed = workflow.resume_after_approval(state)
    finally:
        cache.delete(lock_key)
    run.status = resumed["status"]
    run.state = resumed
    run.proposed_action = resumed.get("proposed_action") or {}
    if run.status == TicketAgentRun.STATUS_AWAITING_APPROVAL:
        run.decision_comment = ""
        run.decided_by = None
        run.decided_at = None
    run.save(update_fields=[
        "status", "state", "proposed_action", "decision_comment",
        "decided_by", "decided_at", "updated_at",
    ])
    return run


def stream_execute_approved_ticket_agent(run, workflow: TicketAgentWorkflow = None):
    """Execute an approved run while yielding live LangGraph node events.

    Yields dicts describing each phase transition (act running/done, validate
    running/done/failed) and a terminal ``final`` event with the outcome. The
    deterministic execution and persistence are identical to
    ``execute_approved_ticket_agent``; only the progress is streamed.
    """
    if run.status != TicketAgentRun.STATUS_APPROVED:
        raise ValueError("Ticket agent run must be approved before execution")
    state = dict(run.state or {})
    if state.get("hostname") != AGENT_SERVER_NAME:
        raise ValueError(f"Execution is restricted to {AGENT_SERVER_NAME}")
    if state.get("execution_target") != AGENT_SSH_TARGET:
        raise ValueError(f"Execution is restricted to {AGENT_SSH_TARGET}")
    lock_key = f"ticket_agent_execution_lock:{AGENT_SERVER_NAME}"
    if not cache.add(lock_key, run.run_id, timeout=180):
        raise ValueError(f"Another {AGENT_SERVER_NAME} remediation is already running")

    workflow = workflow or TicketAgentWorkflow()
    start_attempt = int(state.get("attempt") or 1)
    prior_history = len(state.get("attempt_history") or [])
    running = dict(state)
    acted = False
    validated = False
    try:
        yield {"phase": "act", "status": "running", "attempt": start_attempt}
        for snapshot in workflow.execution_graph.stream(state, stream_mode="values"):
            running = snapshot
            history = running.get("attempt_history") or []
            if not acted and len(history) > prior_history:
                acted = True
                yield {"phase": "act", "status": "done", "execution": running.get("execution") or {}}
                yield {"phase": "validate", "status": "running"}
            if not validated and len(history) > prior_history and history[-1].get("validation") is not None:
                validated = True
                validation = history[-1].get("validation") or {}
                yield {
                    "phase": "validate",
                    "status": "done" if validation.get("healthy") else "failed",
                    "validation": validation,
                }
    finally:
        cache.delete(lock_key)

    run.status = running.get("status")
    run.state = running
    run.proposed_action = running.get("proposed_action") or {}
    if run.status == TicketAgentRun.STATUS_AWAITING_APPROVAL:
        run.decision_comment = ""
        run.decided_by = None
        run.decided_at = None
    run.save(update_fields=[
        "status", "state", "proposed_action", "decision_comment",
        "decided_by", "decided_at", "updated_at",
    ])
    yield {
        "phase": "final",
        "status": run.status,
        "attempt": int(running.get("attempt") or start_attempt),
        "approval_required": run.status == TicketAgentRun.STATUS_AWAITING_APPROVAL,
        "answer": format_ticket_agent_outcome(running),
    }
