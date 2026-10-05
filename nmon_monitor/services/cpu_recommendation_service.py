"""Select application-team CPU guidance from captured evidence and a local KB."""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import json
import math
from pathlib import Path, PurePosixPath
import re
import shlex
from typing import Any, Dict

from .cpu_process_service import (
    cpu_contributing_processes,
    cpu_process_observations,
    group_cpu_processes,
    process_ownership,
)

KNOWLEDGE_BASE_PATH = Path(__file__).resolve().parent.parent / "skills" / "cpu" / "recommendations.json"


@lru_cache(maxsize=1)
def _load_knowledge_base() -> Dict[str, Any]:
    with KNOWLEDGE_BASE_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _values(items):
    return [number for item in items or [] if (number := _number(item)) is not None]


def _python_match(process, pattern):
    for field in ("executable", "command"):
        name = PurePosixPath(str(process.get(field) or "")).name.lower()
        if re.fullmatch(pattern, name):
            return f"Observed {field}: {name}"
    try:
        arguments = shlex.split(str(process.get("cmdline") or ""))
    except ValueError:
        arguments = []
    if arguments:
        name = PurePosixPath(arguments[0]).name.lower()
        if re.fullmatch(pattern, name):
            return f"Observed command-line executable: {name}"
    return None


def build_cpu_handoff_recommendations(state: Dict[str, Any]) -> Dict[str, Any]:
    diagnosis = state.get("diagnosis") or {}
    if state.get("metric") != "cpu" or not diagnosis.get("issue_confirmed"):
        return {}
    processes = cpu_process_observations(diagnosis)
    contributors = cpu_contributing_processes(diagnosis)
    application_processes = [
        item for item in contributors if process_ownership(item) != "root"
    ]
    process = max(
        application_processes or contributors or processes,
        key=lambda item: _number(item.get("cpu_pct")) or 0.0,
        default={},
    )
    process_values = _values([
        item.get("cpu_pct") for item in processes
        if process.get("pid") is not None
        and item.get("pid") == process.get("pid")
        and item.get("owner_uid") == process.get("owner_uid")
        and item.get("command") == process.get("command")
        and item.get("start_time") == process.get("start_time")
        and item.get("uids") == process.get("uids")
    ])
    evidence = {
        "hostname": state.get("hostname") or diagnosis.get("hostname"),
        "process": {
            field: process[field]
            for field in ("pid", "owner", "owner_uid", "command", "executable", "cwd")
            if process.get(field) is not None
        },
        "ownership_classification": process_ownership(process),
        "process_groups": group_cpu_processes(processes),
        "threshold": _number(diagnosis.get("threshold")),
        "server_cpu_values": _values(diagnosis.get("aggregate_values")),
        "busiest_core_cpu_values": _values(diagnosis.get("max_core_values")),
        "process_cpu_values": process_values,
        "process_cpu_basis": "100% equals one fully used logical CPU",
    }
    try:
        knowledge = _load_knowledge_base()
        python_profile = knowledge["profiles"]["python"]
        match = _python_match(process, python_profile["process_name_pattern"])
        profile = python_profile if match else knowledge["profiles"]["generic"]
        recommendations = deepcopy(profile["recommendations"])
    except (OSError, ValueError, KeyError, TypeError):
        return {
            "status": "unavailable",
            "summary": "Recommendation knowledge is unavailable. Retain the evidence for manual application review.",
            "evidence": evidence,
            "items": [],
        }

    runtime_label = "Python workload" if match else "Application workload"
    summary = f"{runtime_label} observed during a confirmed CPU incident."
    if process_values:
        summary += f" The captured process reached {max(process_values):.1f}% of one logical CPU."
    summary += " The initiating cause still needs investigation."
    return {
        "status": "available",
        "runtime": "python" if match else "unclassified",
        "summary": summary,
        "match_basis": match or "Python runtime not established from captured process identity.",
        "knowledge_base": {
            "id": profile["id"], "version": knowledge["version"], "title": profile["title"],
        },
        "evidence": evidence,
        "items": recommendations,
        "verification": knowledge["verification"],
        "caution": knowledge["caution"],
    }