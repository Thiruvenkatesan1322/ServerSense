"""Classify captured CPU process ownership without using the SSH account."""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List


def process_ownership(process: Dict[str, Any]) -> str:
    uids = process.get("uids")
    owner_uid = process.get("owner_uid")
    if (
        not isinstance(uids, (list, tuple))
        or len(uids) != 4
        or any(type(uid) is not int or uid < 0 for uid in uids)
        or type(owner_uid) is not int
        or owner_uid != uids[1]
    ):
        return "unknown"
    return "root" if all(uid == 0 for uid in uids) else "non_root"


def process_cpu_value(process: Dict[str, Any]) -> float:
    value = process.get("cpu_pct")
    if isinstance(value, bool):
        return 0.0
    try:
        value = float(value)
    except (TypeError, ValueError):
        return 0.0
    return value if math.isfinite(value) and value >= 0 else 0.0


def cpu_process_observations(diagnosis: Dict[str, Any]) -> List[Dict[str, Any]]:
    observations = diagnosis.get("process_samples")
    if not isinstance(observations, list) or not observations:
        observations = [
            process
            for snapshot in diagnosis.get("snapshots") or []
            for process in (snapshot.get("cpu") or {}).get("lab_processes") or []
        ]
    if not observations:
        observations = diagnosis.get("top_lab_processes") or []
    return [process for process in observations if isinstance(process, dict)]


def group_cpu_processes(
    processes: Iterable[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    groups = {"root": {}, "non_root": {}, "unknown": {}}
    for process in processes:
        ownership = process_ownership(process)
        identity = tuple(str(process.get(field)) for field in (
            "pid", "start_time", "owner_uid", "uids", "command", "cwd", "executable",
        ))
        previous = groups[ownership].get(identity)
        if previous is None or process_cpu_value(process) > process_cpu_value(previous):
            groups[ownership][identity] = {
                **{field: process[field] for field in (
                    "pid", "start_time", "owner", "owner_uid", "uids", "command",
                    "cwd", "executable", "cpu_pct",
                ) if field in process},
                "ownership_classification": ownership,
            }
    return {
        ownership: sorted(items.values(), key=process_cpu_value, reverse=True)
        for ownership, items in groups.items()
    }


def cpu_contributing_processes(diagnosis: Dict[str, Any]) -> List[Dict[str, Any]]:
    threshold = diagnosis.get("threshold")
    try:
        threshold = float(threshold)
    except (TypeError, ValueError):
        threshold = 80.0
    if not math.isfinite(threshold) or threshold <= 0:
        threshold = 80.0
    processes = [
        process for process in diagnosis.get("top_lab_processes") or []
        if isinstance(process, dict)
    ]
    for process in cpu_process_observations(diagnosis):
        if process_cpu_value(process) >= threshold and process not in processes:
            processes.append(process)
    return processes