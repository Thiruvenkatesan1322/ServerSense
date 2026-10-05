"""Deterministic policy engine and governed SOP catalog for serversense_lab."""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List

from django.core.cache import cache

from vector_db_service import NmonVectorDB

from .knowledge_graph_service import Neo4jKnowledgeGraphService


POLICY_VERSION = "2026.08.2"
MAX_ATTEMPTS = 3
ACTIVE_POLICY_CACHE_KEY = "serversense:agent-policy:active"
ALLOWED_USER_SERVICES = ()
ALLOWED_CACHE_PATHS = (
    "/home/thiru/serversense_lab_tmp",
    "/home/thiru/.cache/pip",
    "/home/thiru/.cache/thumbnails",
    "/home/thiru/.npm/_cacache",
)

_POLICIES = {
    "cpu": (
        {
            "action_id": "temporarily_pause_high_cpu_lab_task",
            "risk": "low",
            "rollback": "Automatic SIGCONT after the bounded pause.",
            "process_cpu_threshold_pct": 20.0,
            "pause_seconds": 5,
        },
        {
            "action_id": "terminate_high_cpu_lab_task",
            "risk": "medium",
            "rollback": "Restart the lab task from its approved workload definition if required.",
            "process_cpu_threshold_pct": 15.0,
            "signal": "SIGTERM",
        },
        {
            "action_id": "force_terminate_high_cpu_lab_task",
            "risk": "high",
            "rollback": "Restart the lab task from its approved workload definition; process state cannot be restored.",
            "process_cpu_threshold_pct": 10.0,
            "signal": "SIGKILL",
        },
    ),
    "memory": (
        {"process_memory_threshold_pct": 20.0, "signal": "SIGTERM"},
        {"process_memory_threshold_pct": 15.0, "signal": "SIGTERM"},
        {"process_memory_threshold_pct": 10.0, "signal": "SIGTERM"},
    ),
    "disk": (
        {"minimum_age_days": 90},
        {"minimum_age_days": 60},
        {"minimum_age_days": 30},
    ),
    "network": (
        {"pause_seconds": 5},
        {"pause_seconds": 10},
        {"pause_seconds": 15},
    ),
}

_ACTION_DETAILS = {
    "cpu": {
        "action_id": "temporarily_pause_high_cpu_lab_task",
        "risk": "low",
        "rollback": "Automatic SIGCONT after the bounded pause.",
        "verification": "Aggregate CPU, busiest logical CPU, and governed lab-process CPU remain below 80% for three samples and all baseline services remain active.",
    },
    "memory": {
        "action_id": "terminate_high_memory_lab_task",
        "risk": "medium",
        "rollback": "Restart the lab task manually from its approved definition if required.",
        "verification": "Memory remains below 85% for three samples and all baseline services remain active.",
    },
    "disk": {
        "action_id": "clean_old_user_cache_files",
        "risk": "medium",
        "rollback": "Deleted cache files are not restored; application data is never in scope.",
        "verification": "Disk remains below 85% for three samples and all baseline services remain active.",
    },
    "network": {
        "action_id": "temporarily_pause_network_lab_task",
        "risk": "low",
        "rollback": "Automatic SIGCONT after the bounded pause.",
        "verification": "Traffic remains below 2x baseline for three samples and all baseline services remain active.",
    },
}

_CPU_CATALOG_DOCUMENTS = {
    "temporarily_pause_high_cpu_lab_task": "cpu_pause_process",
    "terminate_high_cpu_lab_task": "cpu_kill_process",
    "force_terminate_high_cpu_lab_task": "cpu_kill_process",
}

_BASELINE_RISK_CONFIGURATION = {
    "weights": {
        "production": 40,
        "tier1": 40,
        "active_incident": 25,
        "recent_deployment": 20,
        "business_hours": 15,
    },
    "mandatory_approval_factors": ["production", "tier1"],
}

_PARAMETER_BOUNDS = {
    "process_cpu_threshold_pct": (5.0, 50.0),
    "process_memory_threshold_pct": (5.0, 40.0),
    "pause_seconds": (3, 30),
    "minimum_age_days": (14, 180),
}

_ACTION_RISK_RANK = {
    "temporarily_pause_high_cpu_lab_task": 1,
    "terminate_high_cpu_lab_task": 2,
    "force_terminate_high_cpu_lab_task": 3,
    "terminate_high_memory_lab_task": 2,
    "clean_old_user_cache_files": 2,
    "temporarily_pause_network_lab_task": 1,
}

_BASELINE_CPU_ACTION_ORDER = (
    "temporarily_pause_high_cpu_lab_task",
    "terminate_high_cpu_lab_task",
    "force_terminate_high_cpu_lab_task",
)

_ALLOWED_CPU_ACTION_ORDERS = {
    _BASELINE_CPU_ACTION_ORDER,
    (
        "terminate_high_cpu_lab_task",
        "terminate_high_cpu_lab_task",
        "force_terminate_high_cpu_lab_task",
    ),
}


def baseline_policy_configuration() -> Dict[str, Any]:
    policies = {}
    for metric, entries in _POLICIES.items():
        policies[metric] = []
        for entry in entries:
            item = deepcopy(entry)
            if metric != "cpu":
                item["action_id"] = _ACTION_DETAILS[metric]["action_id"]
                item["risk"] = _ACTION_DETAILS[metric]["risk"]
                item["rollback"] = _ACTION_DETAILS[metric]["rollback"]
            policies[metric].append(item)
    return {
        "version": POLICY_VERSION,
        "policies": policies,
        "risk": deepcopy(_BASELINE_RISK_CONFIGURATION),
        "approval": {"always_required": True},
    }


def validate_policy_configuration(configuration: Dict[str, Any]) -> Dict[str, Any]:
    """Validate learned policy data without allowing it to expand execution scope."""
    if not isinstance(configuration, dict):
        raise ValueError("Policy configuration must be a mapping")
    normalized = deepcopy(configuration)
    policies = normalized.get("policies")
    baseline = baseline_policy_configuration()
    if not isinstance(policies, dict) or set(policies) != set(_POLICIES):
        raise ValueError("Policy configuration must define all governed metrics")

    for metric, entries in policies.items():
        if not isinstance(entries, list) or len(entries) != MAX_ATTEMPTS:
            raise ValueError(f"{metric} policy must contain exactly {MAX_ATTEMPTS} attempts")
        allowed_actions = {
            item["action_id"] for item in baseline["policies"][metric]
        }
        previous_rank = 0
        action_order = []
        for attempt_index, entry in enumerate(entries):
            action_id = entry.get("action_id")
            if action_id not in allowed_actions:
                raise ValueError(f"Policy action '{action_id}' is not allowlisted for {metric}")
            action_order.append(action_id)
            rank = _ACTION_RISK_RANK[action_id]
            if rank < previous_rank:
                raise ValueError("Learned action ordering cannot reduce risk across attempts")
            previous_rank = rank
            for name, value in entry.items():
                if name not in _PARAMETER_BOUNDS:
                    continue
                lower, upper = _PARAMETER_BOUNDS[name]
                if not isinstance(value, (int, float)) or not lower <= value <= upper:
                    raise ValueError(f"{name} must be between {lower} and {upper}")
        if metric == "cpu" and tuple(action_order) not in _ALLOWED_CPU_ACTION_ORDERS:
            raise ValueError(
                "CPU learning may only promote SIGTERM to attempt 1; SIGKILL must remain attempt 3"
            )

    risk = normalized.get("risk") or {}
    weights = risk.get("weights") or {}
    if set(weights) != set(_BASELINE_RISK_CONFIGURATION["weights"]):
        raise ValueError("Risk configuration must define every governed factor")
    for factor, value in weights.items():
        if not isinstance(value, int) or not 5 <= value <= 50:
            raise ValueError(f"Risk weight '{factor}' must be an integer between 5 and 50")
    for factor in ("production", "tier1"):
        if weights[factor] < _BASELINE_RISK_CONFIGURATION["weights"][factor]:
            raise ValueError(f"Risk weight '{factor}' cannot be lower than the safety baseline")
    mandatory = set(risk.get("mandatory_approval_factors") or ())
    if not {"production", "tier1"}.issubset(mandatory):
        raise ValueError("Production and Tier-1 approval requirements cannot be removed")
    if not (normalized.get("approval") or {}).get("always_required"):
        raise ValueError("Human approval is mandatory for every executable policy")
    normalized["version"] = str(normalized.get("version") or POLICY_VERSION)
    return normalized


def clear_active_policy_cache() -> None:
    cache.delete(ACTIVE_POLICY_CACHE_KEY)


def active_policy_configuration() -> Dict[str, Any]:
    cached = cache.get(ACTIVE_POLICY_CACHE_KEY)
    if cached is not None:
        return validate_policy_configuration(cached)
    try:
        from nmon_monitor.managed_models import AgentPolicyVersion

        active = AgentPolicyVersion.objects.filter(is_active=True).first()
        configuration = active.configuration if active else baseline_policy_configuration()
    except Exception:
        configuration = baseline_policy_configuration()
    configuration = validate_policy_configuration(configuration)
    cache.set(ACTIVE_POLICY_CACHE_KEY, configuration, 60)
    return configuration


def policy_learning_context(
    metric: str,
    attempt: int,
    effective_version: str,
) -> Dict[str, Any]:
    """Describe approved and pending weekly-learning policy provenance."""
    context = {
        "effective_policy_version": effective_version,
        "baseline_policy_version": POLICY_VERSION,
        "learned_policy_active": effective_version != POLICY_VERSION,
        "source": (
            "approved_weekly_learning"
            if effective_version != POLICY_VERSION
            else "deterministic_baseline"
        ),
        "pending_proposal": None,
        "applied_changes": [],
    }
    try:
        from nmon_monitor.managed_models import AgentPolicyProposal, AgentPolicyVersion

        active = AgentPolicyVersion.objects.select_related("proposal").filter(
            is_active=True,
            version=effective_version,
        ).first()
        if active and active.proposal:
            context["active_proposal_id"] = str(active.proposal.proposal_id)
            context["active_confidence_pct"] = active.proposal.confidence_pct
            context["applied_changes"] = [
                change for change in (active.proposal.proposed_changes or [])
                if change.get("metric") == metric
                and change.get("attempt") in (None, attempt)
            ]

        pending = AgentPolicyProposal.objects.filter(
            status=AgentPolicyProposal.STATUS_PENDING,
        ).order_by("-created_at").first()
        if pending:
            relevant_changes = [
                change for change in (pending.proposed_changes or [])
                if change.get("metric") == metric
                and change.get("attempt") in (None, attempt)
            ]
            global_changes = [
                change for change in (pending.proposed_changes or [])
                if change.get("metric") is None
            ]
            cohorts = [
                cohort for cohort in ((pending.evidence or {}).get("cohorts") or [])
                if cohort.get("metric") == metric
                and int(cohort.get("attempt") or 0) == attempt
            ]
            context["pending_proposal"] = {
                "proposal_id": str(pending.proposal_id),
                "proposed_policy_version": pending.proposed_policy_version,
                "confidence_pct": pending.confidence_pct,
                "shadow_passed": bool(
                    (pending.shadow_evaluation or {}).get("passed")
                ),
                "window_start": pending.window_start.isoformat(),
                "window_end": pending.window_end.isoformat(),
                "sample_size": max(
                    [int(cohort.get("sample_size") or 0) for cohort in cohorts]
                    or [0]
                ),
                "changes": relevant_changes,
                "global_changes": global_changes,
            }
    except Exception:
        pass
    return context


def policy_for(
    metric: str,
    attempt: int,
    configuration: Dict[str, Any] = None,
) -> Dict[str, Any]:
    configuration = validate_policy_configuration(
        configuration or active_policy_configuration()
    )
    if metric not in configuration["policies"]:
        raise ValueError("Unsupported remediation metric")
    if not isinstance(attempt, int) or not 1 <= attempt <= MAX_ATTEMPTS:
        raise ValueError(f"Attempt must be between 1 and {MAX_ATTEMPTS}")
    parameters = deepcopy(configuration["policies"][metric][attempt - 1])
    details = _ACTION_DETAILS[metric]
    action_id = parameters.pop("action_id")
    risk = parameters.pop("risk")
    rollback = parameters.pop("rollback")
    if metric == "cpu":
        if action_id == "temporarily_pause_high_cpu_lab_task":
            description = (
                f"Pause the highest-CPU OS process under /home/thiru/serversense_lab_tasks for "
                f"{parameters['pause_seconds']} seconds only if it uses at least "
                f"{parameters['process_cpu_threshold_pct']:.0f}% CPU."
            )
        elif action_id == "terminate_high_cpu_lab_task":
            description = (
                "Send SIGTERM to the highest-CPU OS process under /home/thiru/serversense_lab_tasks "
                f"only if it still uses at least {parameters['process_cpu_threshold_pct']:.0f}% CPU."
            )
        else:
            description = (
                "Send SIGKILL to the same verified high-CPU OS process only after SIGTERM failed "
                f"and it still uses at least {parameters['process_cpu_threshold_pct']:.0f}% CPU."
            )
    elif metric == "memory":
        description = (
            f"Send SIGTERM to the highest-memory process under /home/thiru/serversense_lab_tasks "
            f"only if it uses at least {parameters['process_memory_threshold_pct']:.0f}% memory."
        )
    elif metric == "disk":
        description = (
            f"Delete only regular files older than {parameters['minimum_age_days']} days "
            "from the allowlisted user cache paths."
        )
    else:
        description = (
            f"Pause an established-network process under /home/thiru/serversense_lab_tasks for "
            f"{parameters['pause_seconds']} seconds."
        )
    return {
        "policy_id": f"serversense_lab:{metric}:attempt-{attempt}",
        "policy_version": configuration["version"],
        "metric": metric,
        "attempt": attempt,
        "max_attempts": MAX_ATTEMPTS,
        "action_id": action_id,
        "catalog_document_id": (
            _CPU_CATALOG_DOCUMENTS[action_id] if metric == "cpu" else None
        ),
        "description": description,
        "parameters": parameters,
        "risk": risk,
        "rollback": rollback,
        "verification": details["verification"],
        "approval_required": True,
        "allowed_user_services": list(ALLOWED_USER_SERVICES),
        "allowed_cache_paths": list(ALLOWED_CACHE_PATHS) if metric == "disk" else [],
    }


def sop_documents() -> List[Dict[str, Any]]:
    diagnosis = {
        "cpu": "Confirm aggregate CPU, busiest logical CPU, or a governed lab-process at or above 80% for three samples over 30 seconds.",
        "memory": "Confirm memory at or above 85% for three samples over 30 seconds.",
        "disk": "Confirm disk utilization at or above 85% for three samples over 30 seconds.",
        "network": "Confirm combined RX/TX at or above 2x its baseline for three samples over 30 seconds.",
    }
    documents = []
    for metric in _POLICIES:
        policies = [policy_for(metric, attempt) for attempt in range(1, MAX_ATTEMPTS + 1)]
        ladder = "; ".join(
            f"attempt {policy['attempt']}: {policy['parameters']}"
            for policy in policies
        )
        documents.append({
            "id": f"serversense_lab_sop_{metric}_{POLICY_VERSION}",
            "title": f"ServerSense lab {metric} remediation SOP",
            "metric": metric,
            "version": POLICY_VERSION,
            "diagnosis": diagnosis[metric],
            "content": (
                f"{diagnosis[metric]} If no sustained issue is confirmed, stop without action. "
                f"Policy ladder: {ladder}. Obtain fresh operator approval before every attempt. "
                f"Validation: {_ACTION_DETAILS[metric]['verification']} "
                f"After three failed attempts, escalate to a human operator. "
                "Never execute LLM-generated shell commands."
            ),
            "policies": policies,
        })
    return documents


def seed_serversense_lab_sops(
    vector_db_factory=NmonVectorDB,
    graph_factory=Neo4jKnowledgeGraphService,
) -> Dict[str, Any]:
    documents = sop_documents()
    vector_db = vector_db_factory()
    for document in documents:
        vector_db.store_knowledge(
            doc_id=document["id"],
            title=document["title"],
            content=document["content"],
            category="governed_sop",
            hostname="serversense_lab",
            extra_meta={
                "metric": document["metric"],
                "version": document["version"],
                "governed": True,
            },
        )

    graph = graph_factory()
    try:
        graph.upsert_serversense_lab_sops(documents)
    finally:
        graph.close()
    return {
        "hostname": "serversense_lab",
        "version": POLICY_VERSION,
        "sops": len(documents),
        "policy_levels": len(documents) * MAX_ATTEMPTS,
        "stores": {"qdrant": "updated", "neo4j": "updated"},
    }