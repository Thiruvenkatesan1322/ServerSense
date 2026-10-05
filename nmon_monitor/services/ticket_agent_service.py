"""Governed LangGraph workflow for evidence-based ticket investigation."""
from __future__ import annotations

import inspect
import json
import queue
import re
import threading
import uuid
from typing import Any, Callable, Dict, List, Optional, TypedDict

from django.core.cache import cache
from django.db import close_old_connections, transaction
from django.utils import timezone
from langgraph.graph import END, START, StateGraph

import llm_client
from vector_db_service import NmonVectorDB

from nmon_monitor.managed_models import ChatSession, TicketAgentRun

from . import agent_policy_service, agent_risk_service, intent_rules_service, operational_intelligence_service
from .cpu_process_service import (
    cpu_contributing_processes,
    cpu_process_observations,
    group_cpu_processes,
    process_ownership,
)
from .knowledge_graph_service import KnowledgeGraphQuestionService
from .paramiko_lab_tool import (
    LAB_HOST as AGENT_SSH_HOST,
    LAB_TARGET as AGENT_SSH_TARGET,
    LAB_USER as AGENT_SSH_USER,
)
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
            "/home/thiru/serversense_lab_tasks, only when classified as an OS process and using at least 20% CPU."
        ),
        "verify": "Confirm the process resumed automatically and CPU usage decreased.",
        "rollback": "Automatic: SIGCONT resumes the process after 5 seconds.",
        "risk": "low",
    },
    "memory": {
        "action_id": "terminate_high_memory_lab_task",
        "selected_action": (
            "Send SIGTERM to the highest-memory process running under "
            "/home/thiru/serversense_lab_tasks, only when it uses at least 10% memory."
        ),
        "verify": "Confirm memory usage decreased and the lab task stopped cleanly.",
        "rollback": "Restart the lab task manually if it is still required.",
        "risk": "medium",
    },
    "disk": {
        "action_id": "clean_old_lab_temp_files",
        "selected_action": (
            "Delete only regular files older than 24 hours under /home/thiru/serversense_lab_tmp."
        ),
        "verify": "Confirm reclaimed bytes and improved free space on the lab filesystem.",
        "rollback": "Deleted temporary files are not restored; required files must not be placed there.",
        "risk": "medium",
    },
    "network": {
        "action_id": "temporarily_pause_network_lab_task",
        "selected_action": (
            "Temporarily pause for 5 seconds an established-network process running under "
            "/home/thiru/serversense_lab_tasks."
        ),
        "verify": "Confirm the process resumed automatically and network traffic decreased.",
        "rollback": "Automatic: SIGCONT resumes the process after 5 seconds.",
        "risk": "low",
    },
}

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
    service_gate: Dict[str, Any]
    service_gate_history: List[Dict[str, Any]]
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


def _cpu_ownership_error(diagnosis: Dict[str, Any]) -> str:
    processes = cpu_contributing_processes(diagnosis)
    if not processes:
        return (
            "CPU remediation skipped: the contributing process could not be identified. "
            "Manual review is required."
        )
    for process in processes:
        ownership = process_ownership(process)
        if ownership != "root":
            if ownership == "non_root":
                reason = (
                    f"Application process {process.get('pid') or 'unknown'} "
                    "is consuming high CPU. Review the recommendations with the Application Team."
                )
            else:
                reason = (
                    f"Process {process.get('pid') or 'unknown'} could not be classified. "
                    "Manual review is required."
                )
            return (
                f"CPU remediation skipped: {reason} "
                "No process will be paused or terminated."
            )
    return ""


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
        service_check_func: Callable[..., Dict[str, Any]] = None,
        recurring_cause_func: Callable[..., Dict[str, Any]] = None,
        progress_callback: Callable[[Dict[str, Any]], None] = None,
    ):
        if (
            diagnosis_func is None
            or action_executor is None
            or validation_func is None
            or service_check_func is None
        ):
            from .serversense_lab_service import (
                check_serversense_lab_services,
                diagnose_serversense_lab,
                execute_serversense_lab_remediation,
                validate_serversense_lab,
            )
            diagnosis_func = diagnosis_func or diagnose_serversense_lab
            action_executor = action_executor or execute_serversense_lab_remediation
            validation_func = validation_func or validate_serversense_lab
            service_check_func = service_check_func or check_serversense_lab_services
        self.chat = chat or llm_client.chat
        self.vector_db_factory = vector_db_factory
        self.graph_context_factory = graph_context_factory
        self.diagnosis_func = diagnosis_func
        self.action_executor = action_executor
        self.validation_func = validation_func
        self.service_check_func = service_check_func
        self.progress_callback = progress_callback
        if recurring_cause_func is None:
            from .recurring_cause_service import analyze_recurring_cause

            recurring_cause_func = analyze_recurring_cause
        self.recurring_cause_func = recurring_cause_func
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
        builder.add_node("service_check_before_approval", self._service_check_before_approval)
        builder.add_node("service_blocked", self._service_blocked)
        builder.add_node("await_approval", self._await_approval)
        builder.add_edge(START, "diagnose")
        builder.add_conditional_edges(
            "diagnose",
            self._route_diagnosis,
            {"confirmed": "select_tools", "no_issue": "no_issue", "failed": END, "ineligible": END},
        )
        builder.add_edge("no_issue", END)
        builder.add_edge("select_tools", "gather_context")
        builder.add_edge("gather_context", "plan")
        builder.add_edge("plan", "reason")
        builder.add_edge("reason", "policy")
        builder.add_edge("policy", "service_check_before_approval")
        builder.add_conditional_edges(
            "service_check_before_approval",
            self._route_service_gate,
            {"healthy": "await_approval", "blocked": "service_blocked"},
        )
        builder.add_edge("service_blocked", END)
        builder.add_edge("await_approval", END)
        return builder.compile()

    def _build_execution_graph(self):
        builder = StateGraph(TicketAgentState)
        builder.add_node("service_check_before_action", self._service_check_before_action)
        builder.add_node("service_blocked", self._service_blocked)
        builder.add_node("action", self._action_agent)
        builder.add_node("validate", self._validation_agent)
        builder.add_node("advance_attempt", self._advance_attempt)
        builder.add_node("policy", self._policy_engine)
        builder.add_node("service_check_before_approval", self._service_check_before_approval)
        builder.add_node("await_approval", self._await_approval)
        builder.add_node("resolved", self._resolved)
        builder.add_node("escalated", self._escalated)
        builder.add_edge(START, "service_check_before_action")
        builder.add_conditional_edges(
            "service_check_before_action",
            self._route_service_gate,
            {"healthy": "action", "blocked": "service_blocked"},
        )
        builder.add_edge("service_blocked", END)
        builder.add_conditional_edges(
            "action",
            self._route_action,
            {"validate": "validate", "blocked": "escalated"},
        )
        builder.add_conditional_edges(
            "validate",
            self._route_validation,
            {"resolved": "resolved", "retry": "advance_attempt", "escalated": "escalated"},
        )
        builder.add_edge("advance_attempt", "policy")
        builder.add_edge("policy", "service_check_before_approval")
        builder.add_conditional_edges(
            "service_check_before_approval",
            self._route_service_gate,
            {"healthy": "await_approval", "blocked": "service_blocked"},
        )
        builder.add_edge("await_approval", END)
        builder.add_edge("resolved", END)
        builder.add_edge("escalated", END)
        return builder.compile()

    def _initial_state(
        self,
        ticket: str,
        conversation_context: str = "",
    ) -> TicketAgentState:
        self._validate_execution_target(ticket)
        metric = intent_rules_service.extract_metric(ticket)
        if metric not in {"cpu", "memory", "disk", "network"}:
            raise ValueError("Ticket agent requires CPU, memory, disk, or network")
        return {
            "run_id": uuid.uuid4().hex,
            "ticket": ticket,
            "hostname": AGENT_SERVER_NAME,
            "metric": metric,
            "execution_target": AGENT_SSH_TARGET,
            "attempt": 1,
            "conversation_context": conversation_context or "",
            "attempt_history": [],
            "service_gate_history": [],
            "decisions": [],
            "status": TicketAgentRun.STATUS_RUNNING,
            "errors": [],
        }

    def invoke(self, ticket: str, conversation_context: str = "") -> TicketAgentState:
        return self.graph.invoke(self._initial_state(ticket, conversation_context))

    def _emit_progress(self, payload: Dict[str, Any]) -> None:
        if self.progress_callback is None:
            return
        try:
            self.progress_callback(dict(payload))
        except Exception:
            return

    def _call_with_progress(self, function, *args, **kwargs):
        if self.progress_callback is not None:
            try:
                parameters = inspect.signature(function).parameters.values()
                accepts_progress = any(
                    parameter.name == "progress_callback"
                    or parameter.kind == inspect.Parameter.VAR_KEYWORD
                    for parameter in parameters
                )
            except (TypeError, ValueError):
                accepts_progress = False
            if accepts_progress:
                kwargs["progress_callback"] = self.progress_callback
        return function(*args, **kwargs)

    def resume_after_approval(self, state: TicketAgentState) -> TicketAgentState:
        if state.get("status") != TicketAgentRun.STATUS_APPROVED:
            raise ValueError("Ticket agent state must be approved before execution")
        return self.execution_graph.invoke(state)

    def _diagnose(self, state: TicketAgentState) -> Dict[str, Any]:
        try:
            diagnosis = self._call_with_progress(
                self.diagnosis_func, state["metric"]
            )
        except Exception as error:
            return {
                "status": TicketAgentRun.STATUS_FAILED,
                "errors": list(state.get("errors") or []) + [f"diagnosis: {error}"],
            }
        inventory = diagnosis.get("service_inventory") or {}
        baseline = inventory.get("service_baseline") or {}
        history = list(state.get("service_gate_history") or [])
        history.append({
            "gate": "diagnosis_baseline",
            "sample_count": int(baseline.get("sample_count") or 3),
            "sample_interval_seconds": float(
                baseline.get("sample_interval_seconds") or 5
            ),
            "membership_rule": (
                baseline.get("membership_rule") or "present_in_all_samples"
            ),
            "services_healthy": True,
            "protected_system_services": list(inventory.get("system_services") or []),
            "protected_user_services": list(inventory.get("user_services") or []),
            "excluded_transient_system_services": list(
                baseline.get("excluded_transient_system_services") or []
            ),
            "excluded_transient_user_services": list(
                baseline.get("excluded_transient_user_services") or []
            ),
        })
        update = {
            "diagnosis": diagnosis,
            "service_inventory": inventory,
            "service_gate_history": history,
        }
        if state["metric"] == "cpu" and diagnosis.get("issue_confirmed"):
            reason = _cpu_ownership_error(diagnosis)
            if reason:
                update.update({
                    "status": TicketAgentRun.STATUS_ESCALATED,
                    "proposed_action": {
                        "approval_required": False,
                        "execution_allowed": False,
                        "blocked_by_process_owner": True,
                        "selected_action": reason,
                    },
                    "execution": {"executed": False, "reason": reason},
                    "escalation": {"reason": reason, "attempts": 0},
                })
        return update

    @staticmethod
    def _route_diagnosis(state: TicketAgentState) -> str:
        if state.get("status") == TicketAgentRun.STATUS_FAILED:
            return "failed"
        if (state.get("proposed_action") or {}).get("blocked_by_process_owner"):
            return "ineligible"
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
                "Ground the plan in the live three-sample diagnosis and Neo4j host topology only.",
                "Select only the immutable policy action for the current attempt.",
            ]
        }

    @staticmethod
    def _select_tools(state: TicketAgentState) -> Dict[str, Any]:
        tools = ["skill_guidance", "governed_playbook"]
        if state.get("hostname"):
            tools.insert(1, "neo4j_context")
        return {"selected_tools": tools}

    def _gather_context(self, state: TicketAgentState) -> Dict[str, Any]:
        context: Dict[str, Any] = {}
        evidence: List[Dict[str, Any]] = []
        errors = list(state.get("errors") or [])
        hostname = state.get("hostname")
        metric = state.get("metric")
        metrics = [metric] if metric in operational_intelligence_service.METRICS else None

        for tool in state.get("selected_tools") or []:
            evidence_count = len(evidence)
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
                            "investigation_prompt": skill.prompts.get("investigation", "")[:2400],
                            "planning_prompt": skill.prompts.get("planning", "")[:2400],
                            "workflow": skill.workflow,
                            "examples": list(skill.examples[:3]),
                            "executable_actions": executable,
                            "recommendation_only": recommend,
                            "validation": list(skill.validation),
                            "supporting_skills": [s.skill_id for s in selection.supporting],
                            "supporting_guidance": [
                                {
                                    "skill_id": supporting.skill_id,
                                    "title": supporting.title,
                                    "investigation_prompt": supporting.prompts.get(
                                        "investigation", ""
                                    )[:1200],
                                    "validation": list(supporting.validation),
                                }
                                for supporting in selection.supporting
                            ],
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
            latest_evidence = evidence[-1] if len(evidence) > evidence_count else {}
            self._emit_progress({
                "kind": "tool_result",
                "stage": "evidence",
                "tool": tool,
                "available": not bool((context.get(tool) or {}).get("unavailable")),
                "summary": latest_evidence.get("summary") or (
                    (context.get(tool) or {}).get("error") or "Evidence source checked."
                ),
            })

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
                    "Apply the supplied skill prompts and workflow as procedural guidance. "
                    "Skill examples are patterns, not evidence; never copy facts from them into the incident. "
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
                "likely_cause": (
                    "Live telemetry confirms sustained pressure, but the underlying root "
                    "cause is not established. Review the identified process and its startup source."
                ),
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

    def _policy_engine(self, state: TicketAgentState) -> Dict[str, Any]:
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
        proposed_action["policy_learning"] = (
            agent_policy_service.policy_learning_context(
                state["metric"],
                int(state.get("attempt") or 1),
                policy["policy_version"],
            )
        )
        try:
            proposed_action["recurring_cause_warning"] = self.recurring_cause_func(state)
        except Exception as error:
            proposed_action["recurring_cause_warning"] = {
                "recurring": False,
                "unavailable": True,
                "error": str(error),
            }
        if assessment.get("approval_mandatory"):
            proposed_action["approval_mandatory"] = True
        return {"policy": policy, "proposed_action": proposed_action}

    def _run_service_gate(self, state: TicketAgentState, gate: str) -> Dict[str, Any]:
        try:
            result = self._call_with_progress(
                self.service_check_func,
                state.get("service_inventory") or {},
                gate=gate,
            )
        except Exception as error:
            result = {
                "gate": gate,
                "sample_count": 3,
                "sample_interval_seconds": 5,
                "confirmation_rule": "missing_from_all_samples",
                "services_healthy": False,
                "missing_services": [],
                "error": str(error),
            }
        history = list(state.get("service_gate_history") or [])
        history.append({
            key: value for key, value in result.items()
            if key != "service_inventory"
        })
        proposed_action = dict(state.get("proposed_action") or {})
        proposed_action["service_protection"] = {
            "baseline": history[0] if history else {},
            "latest_gate": history[-1],
            "checks_completed": len(history),
        }
        return {
            "service_gate": result,
            "service_gate_history": history,
            "proposed_action": proposed_action,
        }

    def _service_check_before_approval(self, state: TicketAgentState) -> Dict[str, Any]:
        return self._run_service_gate(state, "pre_approval")

    def _service_check_before_action(self, state: TicketAgentState) -> Dict[str, Any]:
        reason = (
            _cpu_ownership_error(state.get("diagnosis") or {})
            if state.get("metric") == "cpu" else ""
        )
        if reason:
            return {
                "service_gate": {
                    "gate": "process_ownership", "services_healthy": False,
                    "error": reason, "sample_count": 0,
                },
                "proposed_action": {
                    **(state.get("proposed_action") or {}),
                    "approval_required": False,
                    "execution_allowed": False,
                    "blocked_by_process_owner": True,
                    "selected_action": reason,
                },
            }
        return self._run_service_gate(state, "pre_action")

    @staticmethod
    def _route_service_gate(state: TicketAgentState) -> str:
        return (
            "healthy"
            if (state.get("service_gate") or {}).get("services_healthy")
            else "blocked"
        )

    @staticmethod
    def _service_blocked(state: TicketAgentState) -> Dict[str, Any]:
        gate = state.get("service_gate") or {}
        proposed_action = dict(state.get("proposed_action") or {})
        proposed_action.update({
            "approval_required": False,
            "execution_allowed": False,
            "blocked_by_service_gate": True,
        })
        missing = gate.get("missing_services") or []
        detail = "Service safety check failed"
        if missing:
            detail += ": " + ", ".join(missing)
        elif gate.get("error"):
            detail += ": " + str(gate["error"])
        return {
            "status": TicketAgentRun.STATUS_FAILED,
            "proposed_action": proposed_action,
            "errors": list(state.get("errors") or []) + [detail],
        }

    @staticmethod
    def _await_approval(_state: TicketAgentState) -> Dict[str, Any]:
        return {"status": TicketAgentRun.STATUS_AWAITING_APPROVAL}

    def _action_agent(self, state: TicketAgentState) -> Dict[str, Any]:
        attempt = int(state.get("attempt") or 1)
        try:
            execution = self.action_executor(
                state["metric"],
                attempt=attempt,
                policy=state.get("policy") or {},
            )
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
        update = {"execution": execution, "attempt_history": history}
        if state.get("metric") == "cpu" and execution.get("blocked_by_process_owner"):
            diagnosis = dict(state.get("diagnosis") or {})
            observations = execution.get("observed_processes") or []
            diagnosis["process_samples"] = cpu_process_observations(diagnosis) + observations
            diagnosis["process_groups"] = group_cpu_processes(diagnosis["process_samples"])
            update.update({
                "diagnosis": diagnosis,
                "proposed_action": {
                    **(state.get("proposed_action") or {}),
                    "approval_required": False,
                    "execution_allowed": False,
                    "blocked_by_process_owner": True,
                    "selected_action": execution.get("reason") or _cpu_ownership_error(diagnosis),
                },
            })
        return update

    @staticmethod
    def _route_action(state: TicketAgentState) -> str:
        return (
            "blocked" if (state.get("execution") or {}).get("blocked_by_process_owner")
            else "validate"
        )

    def _validation_agent(self, state: TicketAgentState) -> Dict[str, Any]:
        try:
            validation = self._call_with_progress(
                self.validation_func,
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
        gate_history = list(state.get("service_gate_history") or [])
        service_check = validation.get("service_check") or {
            "gate": "post_action_validation",
            "sample_count": 3,
            "sample_interval_seconds": 5,
            "confirmation_rule": "missing_from_all_samples",
            "services_healthy": validation.get("services_healthy", False),
            "missing_services": validation.get("missing_services") or [],
        }
        gate_history.append({
            key: value for key, value in service_check.items()
            if key != "service_inventory"
        })
        return {
            "validation": validation,
            "attempt_history": history,
            "service_gate": service_check,
            "service_gate_history": gate_history,
        }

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
        execution = state.get("execution") or {}
        if execution.get("blocked_by_process_owner"):
            return {
                "status": TicketAgentRun.STATUS_ESCALATED,
                "escalation": {
                    "reason": execution.get("reason") or "CPU process classification requires manual review.",
                    "attempts": len(state.get("attempt_history") or []),
                    "human_action_required": True,
                },
            }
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
    process_by_identity = {}
    observed_processes = cpu_process_observations(state.get("diagnosis") or {})
    for item in observed_processes:
        if not item:
            continue
        key = (item.get("pid"), item.get("command"), item.get("cwd"))
        current = process_by_identity.get(key)
        if current is None or float(item.get("cpu_pct") or 0) > float(current.get("cpu_pct") or 0):
            process_by_identity[key] = item
    top_processes = [
        {
            "command": item.get("command"),
            "pid": item.get("pid"),
            "cwd": item.get("cwd"),
            "owner": item.get("owner"),
            "executable": item.get("executable"),
            "cpu_pct": item.get("cpu_pct"),
        }
        for item in sorted(
            process_by_identity.values(),
            key=lambda process: float(process.get("cpu_pct") or 0),
            reverse=True,
        )[:5]
    ]
    return {
        "workloads": workloads,
        "process_groups": group_cpu_processes(observed_processes) if state.get("metric") == "cpu" else {},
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
            f"{item.get('command') or 'unknown'} (PID {item.get('pid')}, "
            f"owner {item.get('owner') or 'unknown'})"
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


def _policy_learning_lines(context: Dict[str, Any]) -> List[str]:
    if not context:
        return []
    version = context.get("effective_policy_version") or "unknown"
    learned = bool(context.get("learned_policy_active"))
    lines = [
        "\n**Policy Learning (weekly offline RL)**",
        f"- Effective policy: `{version}` "
        f"({'approved learned policy' if learned else 'deterministic baseline'}).",
    ]
    applied = context.get("applied_changes") or []
    if learned:
        lines.append(
            f"- This attempt uses {len(applied)} approved metric-specific change(s); "
            f"evidence confidence "
            f"{float(context.get('active_confidence_pct') or 0):.1f}% "
            "(coverage, not success probability)."
        )
    pending = context.get("pending_proposal") or {}
    if pending:
        sample_size = int(pending.get("sample_size") or 0)
        lines.extend([
            f"- Pending review (not applied): `{pending.get('proposed_policy_version')}` · "
            f"{float(pending.get('confidence_pct') or 0):.1f}% evidence confidence · "
            f"{sample_size} comparable run(s) · shadow "
            f"{'passed' if pending.get('shadow_passed') else 'not passed'}.",
        ])
        for change in (pending.get("changes") or [])[:4]:
            scope = str(change.get("scope") or "policy").replace("_", " ")
            if "parameter" in change:
                detail = (
                    f"{change['parameter']}: {change.get('old')} -> {change.get('new')}"
                )
            else:
                detail = f"{change.get('old')} -> {change.get('new')}"
            lines.append(f"  - Proposed {scope}: {detail}")
        global_changes = pending.get("global_changes") or []
        if global_changes:
            factors = sorted({
                str(change.get("factor") or "unknown").replace("_", " ")
                for change in global_changes
            })
            lines.append(
                "- Global governance review: " + ", ".join(factors) + "."
            )
    elif not learned:
        lines.append("- No pending learned proposal is available for this plan.")
    lines.append("- Human approval and executor safety bounds remain mandatory.")
    return lines


def _service_protection_lines(context: Dict[str, Any]) -> List[str]:
    if not context:
        return []
    baseline = context.get("baseline") or {}
    latest = context.get("latest_gate") or {}
    protected_system = baseline.get("protected_system_services") or []
    protected_user = baseline.get("protected_user_services") or []
    excluded = (
        (baseline.get("excluded_transient_system_services") or [])
        + (baseline.get("excluded_transient_user_services") or [])
    )
    return [
        "\n**Protected Service Baseline**",
        f"- Baseline: {baseline.get('sample_count', 3)} samples at "
        f"{baseline.get('sample_interval_seconds', 5)}-second intervals; "
        "a service must appear in all three samples.",
        f"- Protected services: {len(protected_system)} system, "
        f"{len(protected_user)} user.",
        f"- Transient services excluded: {len(excluded)}.",
        f"- Latest safety gate: {latest.get('gate') or 'unknown'} - "
        f"{'healthy' if latest.get('services_healthy') else 'blocked'}.",
    ]


def _recurring_cause_lines(context: Dict[str, Any]) -> List[str]:
    if not context or not context.get("recurring"):
        return []
    identity = context.get("process_identity") or {}
    real_count = int(context.get("real_occurrences") or 0)
    outcomes = (
        context.get("real_outcomes") if real_count else context.get("outcomes")
    ) or {}
    occurrence_count = real_count or int(context.get("prior_occurrences") or 0)
    lines = [
        "\n**Recurring Process Advisory**",
        f"- `{identity.get('command') or 'unknown'}` from "
        f"`{identity.get('cwd') or 'unknown'}` matched "
        f"{occurrence_count} {'non-demo ' if real_count else ''}completed incident(s) in the last "
        f"{context.get('window_days', 7)} days.",
        "- Prior outcomes: " + (
            ", ".join(f"{name}={count}" for name, count in sorted(outcomes.items()))
            or "not available"
        ) + ".",
        f"- Match evidence strength: "
        f"{float(context.get('identity_evidence_strength_pct') or context.get('identity_confidence_pct') or 0):.1f}%; "
        "PID is not used for matching.",
    ]
    if context.get("contains_synthetic_evidence"):
        lines.append(
            f"- Test data: {context.get('synthetic_occurrences', 0)} synthetic match(es) "
            "are tracked separately from non-demo history."
        )
    lines.extend([
        "- **Recommendation:** investigate its startup source, scheduler, application code "
        "and recent deployments before repeating containment.",
        "- Recurrence is evidence of repetition, not proof of root cause.",
    ])
    return lines


def format_ticket_agent_answer(
    state: TicketAgentState,
    *,
    include_recurring_warning: bool = True,
) -> str:
    diagnosis = state.get("diagnosis") or {}
    action = state.get("proposed_action") or {}
    if action.get("blocked_by_process_owner"):
        reason = _cpu_ownership_error(diagnosis) or action.get("selected_action") or "Manual review is required."
        return "**CPU Remediation Skipped: Manual Review Required**\n" + reason
    if state.get("status") == TicketAgentRun.STATUS_NO_ISSUE:
        values = ", ".join(str(value) for value in diagnosis.get("values") or [])
        lines = [
            "**Diagnosis Complete: No Sustained Issue**",
            f"- Server: `{state.get('hostname') or AGENT_SERVER_NAME}`",
            f"- Metric: {state.get('metric')}",
        ]
        if state.get("metric") == "cpu" and diagnosis.get("max_core_values"):
            lines.extend([
                "- Whole-server CPU samples (0-100%): " + ", ".join(
                    str(value) for value in diagnosis.get("aggregate_values") or []
                ),
                "- Busiest logical CPU samples (0-100%): " + ", ".join(
                    str(value) for value in diagnosis["max_core_values"]
                ),
                "- Process CPU samples (% of one logical CPU): " + ", ".join(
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
        gate = state.get("service_gate") or {}
        if gate:
            return "\n".join([
                "**Remediation Blocked by Service Safety Gate**",
                f"- Gate: {gate.get('gate') or 'unknown'}",
                f"- Service samples: {gate.get('sample_count', 3)} at "
                f"{gate.get('sample_interval_seconds', 5)}-second intervals.",
                "- Missing services confirmed across all samples: "
                + (", ".join(gate.get("missing_services") or []) or "none reported"),
                "- Action: None. No SSH remediation was executed.",
            ])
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
            f"busiest core {max(busiest):.1f}%, governed process {max(processes):.1f}% "
            f"of one logical CPU ({max(processes) / 100.0:.2f} logical CPUs)",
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
        *_service_protection_lines(action.get("service_protection")),
        *_policy_learning_lines(action.get("policy_learning")),
        *_application_lines(action.get("running_applications")),
        *_risk_lines(action.get("risk_assessment")),
        *(
            _recurring_cause_lines(action.get("recurring_cause_warning"))
            if include_recurring_warning else []
        ),
        "\n**Approval Required**",
        "Approve this plan or reject it. ServerSense never executes LLM-generated shell text; it will run only the selected allowlisted action.",
    ])
    return "\n".join(lines)


def format_ticket_agent_outcome(state: TicketAgentState) -> str:
    if (state.get("proposed_action") or {}).get("blocked_by_process_owner"):
        return format_ticket_agent_answer(state)
    status = state.get("status")
    attempt = int(state.get("attempt") or 1)
    execution = state.get("execution") or {}
    validation = state.get("validation") or {}
    if status == TicketAgentRun.STATUS_FAILED and state.get("service_gate"):
        gate = state["service_gate"]
        return "\n".join([
            "**Remediation Blocked by Service Safety Gate**",
            f"- Gate: {gate.get('gate') or 'unknown'}",
            "- Missing services: "
            + (", ".join(gate.get("missing_services") or []) or "none reported"),
            "- No SSH action was executed.",
        ])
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


def _investigation_node_event(
    node: str,
    state: TicketAgentState,
) -> Dict[str, Any]:
    if node == "diagnose":
        diagnosis = state.get("diagnosis") or {}
        processes = diagnosis.get("top_lab_processes") or []
        return {
            "phase": "diagnose",
            "status": (
                "failed"
                if state.get("status") == TicketAgentRun.STATUS_FAILED
                else "done"
            ),
            "diagnosis": {
                "metric": diagnosis.get("metric"),
                "sample_count": diagnosis.get("sample_count"),
                "sample_interval_seconds": diagnosis.get("sample_interval_seconds"),
                "values": diagnosis.get("values") or [],
                "cpu_samples": diagnosis.get("cpu_samples") or [],
                "threshold": diagnosis.get("threshold"),
                "issue_confirmed": bool(diagnosis.get("issue_confirmed")),
                "reason": diagnosis.get("reason"),
                "top_process": max(
                    processes,
                    key=lambda item: float(item.get("cpu_pct") or 0.0),
                    default={},
                ),
            },
        }
    if node == "select_tools":
        return {
            "phase": "evidence",
            "status": "running",
            "selected_tools": state.get("selected_tools") or [],
        }
    if node == "gather_context":
        return {
            "phase": "evidence",
            "status": "done",
            "evidence": [{
                "source": item.get("source"),
                "summary": item.get("summary"),
            } for item in (state.get("evidence") or [])],
        }
    if node == "plan":
        return {
            "phase": "plan",
            "status": "done",
            "steps": state.get("plan") or [],
        }
    if node == "reason":
        reasoning = state.get("reasoning") or {}
        return {
            "phase": "reason",
            "status": "done",
            "assessment": {
                "summary": reasoning.get("summary"),
                "confidence": reasoning.get("confidence"),
                "risks": reasoning.get("risks") or [],
            },
        }
    if node == "policy":
        policy = state.get("policy") or {}
        action = state.get("proposed_action") or {}
        learning = action.get("policy_learning") or {}
        return {
            "phase": "policy",
            "status": "done",
            "policy": {
                "version": policy.get("policy_version"),
                "action_id": policy.get("action_id"),
                "risk": policy.get("risk"),
                "learned_policy_active": bool(learning.get("learned_policy_active")),
                "source": learning.get("source"),
            },
        }
    if node == "service_check_before_approval":
        gate = state.get("service_gate") or {}
        return {
            "phase": "safety",
            "status": "done" if gate.get("services_healthy") else "failed",
            "service_check": {
                "gate": gate.get("gate"),
                "sample_count": gate.get("sample_count"),
                "services_healthy": bool(gate.get("services_healthy")),
                "missing_services": gate.get("missing_services") or [],
                "protected_system_services": (
                    gate.get("protected_system_services") or []
                ),
                "protected_user_services": (
                    gate.get("protected_user_services") or []
                ),
            },
        }
    if node == "await_approval":
        return {"phase": "approval", "status": "ready"}
    if node == "service_blocked":
        return {"phase": "safety", "status": "failed"}
    return {"phase": node, "status": "done"}


def _next_investigation_event(
    node: str,
    state: TicketAgentState,
) -> Optional[Dict[str, Any]]:
    if (
        node == "diagnose"
        and (state.get("diagnosis") or {}).get("issue_confirmed")
        and not (state.get("proposed_action") or {}).get("blocked_by_process_owner")
    ):
        return {"phase": "evidence", "status": "running"}
    next_phases = {
        "gather_context": "plan",
        "plan": "reason",
        "reason": "policy",
        "policy": "safety",
    }
    phase = next_phases.get(node)
    return {"phase": phase, "status": "running"} if phase else None


def stream_start_ticket_agent(
    ticket: str,
    user,
    session_id: str = None,
    conversation_context: str = "",
    workflow: TicketAgentWorkflow = None,
):
    """Stream real investigation progress and persist the terminal graph state."""
    session = None
    if session_id:
        session = ChatSession.objects.filter(session_id=session_id, user=user).first()
    user_id = user.pk
    session_pk = session.pk if session else None
    workflow = workflow or TicketAgentWorkflow()
    event_queue = queue.Queue()
    complete = object()
    result: Dict[str, Any] = {}
    previous_callback = workflow.progress_callback

    def publish_progress(payload):
        stage = payload.get("stage")
        phase = {
            "diagnosis": "diagnose",
            "service_baseline": "baseline",
            "evidence": "evidence",
            "pre_approval": "safety",
        }.get(stage, stage or "activity")
        event_queue.put({**payload, "phase": phase, "status": "sample"})

    def investigate():
        close_old_connections()
        workflow.progress_callback = publish_progress
        try:
            initial = workflow._initial_state(ticket, conversation_context)
            running = dict(initial)
            event_queue.put({
                "phase": "diagnose",
                "status": "running",
                "run_id": initial["run_id"],
                "metric": initial["metric"],
                "hostname": initial["hostname"],
            })
            for update in workflow.graph.stream(initial, stream_mode="updates"):
                for node, node_update in update.items():
                    running.update(node_update or {})
                    event_queue.put(_investigation_node_event(node, running))
                    next_event = _next_investigation_event(node, running)
                    if next_event:
                        event_queue.put(next_event)
            result["run"] = TicketAgentRun.objects.create(
                run_id=running["run_id"],
                user_id=user_id,
                session_id=session_pk,
                ticket_text=ticket,
                status=running["status"],
                state=running,
                proposed_action=running.get("proposed_action") or {},
            )
        except Exception as error:
            result["error"] = error
        finally:
            workflow.progress_callback = previous_callback
            close_old_connections()
            event_queue.put(complete)

    worker = threading.Thread(
        target=investigate,
        name="serversense-incident-investigation",
        daemon=True,
    )
    worker.start()
    while True:
        event = event_queue.get()
        if event is complete:
            break
        yield event
    worker.join()
    if result.get("error"):
        raise result["error"]

    run = result["run"]
    state = run.state or {}
    proposed = run.proposed_action or {}
    yield {
        "phase": "final",
        "status": run.status,
        "agent_run_id": run.run_id,
        "agent_status": run.status,
        **ticket_agent_controls(run),
        "answer": format_ticket_agent_answer(
            state, include_recurring_warning=False
        ),
        "proposed_action": proposed,
        "risk_assessment": proposed.get("risk_assessment") or {},
        "running_applications": proposed.get("running_applications") or {},
    }


def ticket_agent_controls(run: TicketAgentRun) -> Dict[str, Any]:
    state = run.state or {}
    proposed = state.get("proposed_action") or run.proposed_action or {}
    diagnosis = state.get("diagnosis") or {}
    ownership_reason = ""
    if (
        state.get("metric") == "cpu"
        and diagnosis.get("issue_confirmed")
        and run.status in {
            TicketAgentRun.STATUS_AWAITING_APPROVAL,
            TicketAgentRun.STATUS_APPROVED,
            TicketAgentRun.STATUS_ESCALATED,
            TicketAgentRun.STATUS_FAILED,
        }
    ):
        ownership_reason = _cpu_ownership_error(diagnosis)
    ownership_blocked = bool(
        proposed.get("blocked_by_process_owner") or ownership_reason
    )
    manual_required = (
        ownership_blocked or run.status == TicketAgentRun.STATUS_ESCALATED
    )
    reason = ownership_reason or (state.get("escalation") or {}).get("reason")
    if not reason and ownership_blocked:
        reason = proposed.get("selected_action") or "The process type could not be verified."
    handoff = dict(state.get("manual_handoff") or {})
    if manual_required:
        handoff.setdefault("comments", "\n".join(filter(None, [
            run.ticket_text,
            f"Manual review required for {state.get('hostname') or AGENT_SERVER_NAME}.",
            reason,
            "Automated execution is disabled. Review the workload with its owner.",
        ])))
        handoff["reason"] = reason or "Human review is required."
        handoff["external_delivery"] = False
        if state.get("metric") == "cpu" and "recommendations" not in handoff:
            from .cpu_recommendation_service import build_cpu_handoff_recommendations

            handoff["recommendations"] = build_cpu_handoff_recommendations(state)
    return {
        "process_groups": (
            group_cpu_processes(cpu_process_observations(diagnosis))
            if state.get("metric") == "cpu" else {}
        ),
        "approval_required": bool(
            run.status == TicketAgentRun.STATUS_AWAITING_APPROVAL
            and not manual_required
            and proposed.get("execution_allowed") is not False
            and proposed.get("approval_required") is not False
        ),
        "manual_handoff_required": manual_required,
        "manual_handoff": handoff if manual_required else None,
    }


def record_ticket_agent_handoff(run_id: str, user, comments: str) -> TicketAgentRun:
    if not isinstance(comments, str) or not comments.strip():
        raise ValueError("Handoff comments are required")
    comments = comments.strip()
    if len(comments) > 2000:
        raise ValueError("Handoff comments cannot exceed 2000 characters")
    with transaction.atomic():
        run = TicketAgentRun.objects.select_for_update().get(run_id=run_id, user=user)
        controls = ticket_agent_controls(run)
        if not controls["manual_handoff_required"]:
            raise ValueError("This run does not require a manual handoff")
        if cache.get(f"ticket_agent_execution_lock:{AGENT_SERVER_NAME}") == run.run_id:
            raise ValueError("Wait for the current execution to finish before recording a handoff")
        state = dict(run.state or {})
        handoff = {
            "comments": comments,
            "recorded_by": user.get_username(),
            "recorded_at": timezone.now().isoformat(),
            "status": "recorded_for_manual_review",
            "external_delivery": False,
        }
        if controls["manual_handoff"].get("recommendations"):
            handoff["recommendations"] = controls["manual_handoff"]["recommendations"]
        state["manual_handoff"] = handoff
        decisions = list(state.get("decisions") or [])
        decisions.append({
            "decision": "manual_handoff",
            "attempt": int(state.get("attempt") or 1),
            "comment": comments,
            "decided_by": handoff["recorded_by"],
            "decided_at": handoff["recorded_at"],
        })
        state["decisions"] = decisions
        state["escalation"] = {
            **(state.get("escalation") or {}),
            "reason": controls["manual_handoff"]["reason"],
            "human_action_required": True,
        }
        proposed = dict(state.get("proposed_action") or run.proposed_action or {})
        proposed.update({"approval_required": False, "execution_allowed": False})
        state["proposed_action"] = proposed
        state["status"] = TicketAgentRun.STATUS_ESCALATED
        run.status = TicketAgentRun.STATUS_ESCALATED
        run.state = state
        run.proposed_action = proposed
        run.save(update_fields=["status", "state", "proposed_action", "updated_at"])
    return run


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
        if ticket_agent_controls(run)["manual_handoff_required"]:
            raise ValueError("Manual review is required; approval and execution are disabled")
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
    event_queue = queue.Queue()
    complete = object()
    result: Dict[str, Any] = {}
    previous_callback = workflow.progress_callback

    def publish_progress(payload):
        stage = payload.get("stage")
        if stage == "pre_action":
            phase = "service_check"
            gate = "pre_action"
        else:
            phase = "validate" if stage in {
                "validation", "post_action_validation"
            } else (stage or "activity")
            gate = None
        event_queue.put({
            **payload,
            "phase": phase,
            "status": "sample",
            **({"gate": gate} if gate else {}),
        })

    def execute():
        close_old_connections()
        workflow.progress_callback = publish_progress
        running = dict(state)
        service_checked = False
        acted = False
        validated = False
        try:
            event_queue.put({
                "phase": "service_check",
                "gate": "pre_action",
                "status": "running",
                "attempt": start_attempt,
            })
            for snapshot in workflow.execution_graph.stream(state, stream_mode="values"):
                running = snapshot
                gate = running.get("service_gate") or {}
                history = running.get("attempt_history") or []
                if not service_checked and gate.get("gate") == "pre_action":
                    service_checked = True
                    event_queue.put({
                        "phase": "service_check",
                        "gate": "pre_action",
                        "status": (
                            "done" if gate.get("services_healthy") else "failed"
                        ),
                        "service_check": gate,
                    })
                    if gate.get("services_healthy"):
                        event_queue.put({
                            "phase": "act",
                            "status": "running",
                            "attempt": start_attempt,
                        })
                elif not service_checked and len(history) > prior_history:
                    service_checked = True
                    event_queue.put({
                        "phase": "service_check",
                        "gate": "pre_action",
                        "status": "done",
                        "service_check": {
                            "gate": "pre_action",
                            "services_healthy": True,
                            "resumed_after_gate": True,
                        },
                    })
                    event_queue.put({
                        "phase": "act",
                        "status": "running",
                        "attempt": start_attempt,
                    })
                if not acted and len(history) > prior_history:
                    acted = True
                    execution = running.get("execution") or {}
                    ownership_blocked = bool(execution.get("blocked_by_process_owner"))
                    event_queue.put({
                        "phase": "act",
                        "status": "blocked" if ownership_blocked else "done",
                        "execution": execution,
                    })
                    if not ownership_blocked:
                        event_queue.put({"phase": "validate", "status": "running"})
                if (
                    not validated
                    and len(history) > prior_history
                    and history[-1].get("validation") is not None
                ):
                    validated = True
                    validation = history[-1].get("validation") or {}
                    event_queue.put({
                        "phase": "validate",
                        "status": "done" if validation.get("healthy") else "failed",
                        "validation": validation,
                    })
            result["running"] = running
        except Exception as error:
            result["error"] = error
        finally:
            workflow.progress_callback = previous_callback
            close_old_connections()
            event_queue.put(complete)

    worker = threading.Thread(
        target=execute,
        name="serversense-incident-execution",
        daemon=True,
    )
    worker.start()
    try:
        while True:
            event = event_queue.get()
            if event is complete:
                break
            yield event
    finally:
        worker.join()
        cache.delete(lock_key)
        running = result.get("running")
        if running is not None and not result.get("error"):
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
    if result.get("error"):
        raise result["error"]
    running = result["running"]
    report_available = run.status == TicketAgentRun.STATUS_RESOLVED
    yield {
        "phase": "final",
        "status": run.status,
        "attempt": int(running.get("attempt") or start_attempt),
        **ticket_agent_controls(run),
        "agent_run_id": run.run_id,
        "proposed_action": run.proposed_action,
        "answer": format_ticket_agent_outcome(running),
        "report_available": report_available,
        "report_url": (
            f"/api/incidents/{run.run_id}/report/" if report_available else None
        ),
        "report_pdf_url": (
            f"/api/incidents/{run.run_id}/report/pdf/" if report_available else None
        ),
    }
