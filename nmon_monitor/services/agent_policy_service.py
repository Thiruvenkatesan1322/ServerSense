"""Deterministic policy engine and governed SOP catalog for serversense_lab."""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List

from vector_db_service import NmonVectorDB

from .knowledge_graph_service import Neo4jKnowledgeGraphService


POLICY_VERSION = "2026.08.2"
MAX_ATTEMPTS = 3
ALLOWED_USER_SERVICES = ()
ALLOWED_CACHE_PATHS = (
    "~/serversense_lab_tmp",
    "~/.cache/pip",
    "~/.cache/thumbnails",
    "~/.npm/_cacache",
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


def policy_for(metric: str, attempt: int) -> Dict[str, Any]:
    if metric not in _POLICIES:
        raise ValueError("Unsupported remediation metric")
    if not isinstance(attempt, int) or not 1 <= attempt <= MAX_ATTEMPTS:
        raise ValueError(f"Attempt must be between 1 and {MAX_ATTEMPTS}")
    parameters = deepcopy(_POLICIES[metric][attempt - 1])
    details = _ACTION_DETAILS[metric]
    if metric == "cpu":
        action_id = parameters.pop("action_id")
        risk = parameters.pop("risk")
        rollback = parameters.pop("rollback")
        if action_id == "temporarily_pause_high_cpu_lab_task":
            description = (
                f"Pause the highest-CPU process under ~/serversense_lab_tasks for "
                f"{parameters['pause_seconds']} seconds only if it uses at least "
                f"{parameters['process_cpu_threshold_pct']:.0f}% CPU."
            )
        elif action_id == "terminate_high_cpu_lab_task":
            description = (
                "Send SIGTERM to the highest-CPU process under ~/serversense_lab_tasks "
                f"only if it still uses at least {parameters['process_cpu_threshold_pct']:.0f}% CPU."
            )
        else:
            description = (
                "Send SIGKILL to the same verified high-CPU lab process only after SIGTERM failed "
                f"and it still uses at least {parameters['process_cpu_threshold_pct']:.0f}% CPU."
            )
    elif metric == "memory":
        description = (
            f"Send SIGTERM to the highest-memory process under ~/serversense_lab_tasks "
            f"only if it uses at least {parameters['process_memory_threshold_pct']:.0f}% memory."
        )
    elif metric == "disk":
        description = (
            f"Delete only regular files older than {parameters['minimum_age_days']} days "
            "from the allowlisted user cache paths."
        )
    else:
        description = (
            f"Pause an established-network process under ~/serversense_lab_tasks for "
            f"{parameters['pause_seconds']} seconds."
        )
    if metric != "cpu":
        action_id = details["action_id"]
        risk = details["risk"]
        rollback = details["rollback"]
    return {
        "policy_id": f"serversense_lab:{metric}:attempt-{attempt}",
        "policy_version": POLICY_VERSION,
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