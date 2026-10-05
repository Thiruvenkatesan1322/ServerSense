"""Detect recurring suspect processes before governed remediation approval."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta
from pathlib import PurePosixPath
from typing import Any, Dict, Iterable, Optional

from django.utils import timezone

from nmon_monitor.managed_models import TicketAgentRun


LOOKBACK_DAYS = 7
MINIMUM_STRONG_PRIOR_OCCURRENCES = 2
MINIMUM_WEAK_PRIOR_OCCURRENCES = 3
COMPLETED_STATUSES = {
    TicketAgentRun.STATUS_RESOLVED,
    TicketAgentRun.STATUS_ESCALATED,
    TicketAgentRun.STATUS_REJECTED,
}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _cmdline_signature(value: Any) -> str:
    parts = str(value or "").replace("\x00", " ").split()
    if not parts:
        return ""
    executable = PurePosixPath(parts[0]).name.lower()
    stable_arg = ""
    for part in parts[1:]:
        if part.startswith("-"):
            continue
        if part.endswith((".py", ".sh", ".jar", ".js")) or "/" in part:
            stable_arg = part.lower()
            break
    return " ".join(item for item in (executable, stable_arg) if item)


def process_identity(process: Dict[str, Any]) -> Dict[str, Any]:
    command = _clean(process.get("command"))
    cwd = _clean(process.get("cwd"))
    executable = _clean(process.get("executable"))
    cmdline = _cmdline_signature(process.get("cmdline"))
    return {
        "command": command,
        "cwd": cwd,
        "executable": executable,
        "cmdline_signature": cmdline,
        "pid": process.get("pid"),
        "owner": _clean(process.get("owner")),
    }


def _match(current: Dict[str, Any], historical: Dict[str, Any]):
    if not current["command"] or not current["cwd"]:
        return None
    if current["command"] != historical["command"] or current["cwd"] != historical["cwd"]:
        return None
    current_strong = (
        current.get("executable"), current.get("cmdline_signature")
    )
    historical_strong = (
        historical.get("executable"), historical.get("cmdline_signature")
    )
    if all(current_strong) and all(historical_strong):
        if current_strong != historical_strong:
            return None
        return "command_cwd_executable_cmdline"
    if current.get("executable") and historical.get("executable"):
        if current["executable"] != historical["executable"]:
            return None
        return "command_cwd_executable"
    return "command_cwd"


def _top_process(state: Dict[str, Any]) -> Dict[str, Any]:
    candidates = [
        process
        for process in (state.get("diagnosis") or {}).get("top_lab_processes") or []
        if process and process.get("command") and process.get("cwd")
    ]
    return max(
        candidates,
        key=lambda process: float(process.get("cpu_pct") or 0.0),
        default={},
    )


def analyze_recurring_cause(
    state: Dict[str, Any],
    *,
    now=None,
    runs: Optional[Iterable[Any]] = None,
) -> Dict[str, Any]:
    """Return a warning when the same suspect signature recurs in the last week."""
    current_process = _top_process(state)
    current = process_identity(current_process)
    if not current["command"] or not current["cwd"]:
        return {"recurring": False, "reason": "No stable process identity was captured."}

    now = now or timezone.now()
    window_start = now - timedelta(days=LOOKBACK_DAYS)
    if runs is None:
        runs = TicketAgentRun.objects.filter(
            created_at__gte=window_start,
            created_at__lte=now,
            state__metric=state.get("metric"),
            status__in=COMPLETED_STATUSES,
        ).exclude(run_id=state.get("run_id") or "")

    matches = []
    for run in runs:
        historical_state = dict(getattr(run, "state", {}) or {})
        historical_status = getattr(
            run, "status", historical_state.get("status") or "unknown"
        )
        if historical_status not in COMPLETED_STATUSES:
            continue
        historical_process = _top_process(historical_state)
        historical = process_identity(historical_process)
        basis = _match(current, historical)
        if not basis:
            continue
        history = list(historical_state.get("attempt_history") or [])
        matches.append({
            "run_id": getattr(run, "run_id", historical_state.get("run_id") or ""),
            "observed_at": getattr(run, "created_at", now).isoformat(),
            "status": historical_status,
            "attempts": max(len(history), int(historical_state.get("attempt") or 1)),
            "pid": historical_process.get("pid"),
            "peak_cpu_pct": historical_process.get("cpu_pct"),
            "action_ids": [
                (item.get("policy") or {}).get("action_id")
                or (item.get("action") or {}).get("action")
                for item in history
                if (item.get("policy") or {}).get("action_id")
                or (item.get("action") or {}).get("action")
            ],
            "match_basis": basis,
            "synthetic": bool(historical_state.get("demo_dataset")),
        })
    matches.sort(key=lambda item: item["observed_at"])

    strong_matches = [
        item for item in matches if item["match_basis"] != "command_cwd"
    ]
    basis_counts = Counter(item["match_basis"] for item in matches)
    strongest_basis = max(
        basis_counts,
        key=lambda value: {
            "command_cwd": 1,
            "command_cwd_executable": 2,
            "command_cwd_executable_cmdline": 3,
        }[value],
        default=None,
    )
    identity_evidence_strength = {
        "command_cwd": 60.0,
        "command_cwd_executable": 80.0,
        "command_cwd_executable_cmdline": 95.0,
    }.get(strongest_basis)
    outcomes = Counter(item["status"] for item in matches)
    synthetic_occurrences = sum(bool(item.get("synthetic")) for item in matches)
    real_matches = [item for item in matches if not item.get("synthetic")]
    synthetic_matches = [item for item in matches if item.get("synthetic")]
    real_outcomes = Counter(item["status"] for item in real_matches)
    synthetic_outcomes = Counter(item["status"] for item in synthetic_matches)
    recurring = (
        len(strong_matches) >= MINIMUM_STRONG_PRIOR_OCCURRENCES
        or len(matches) >= MINIMUM_WEAK_PRIOR_OCCURRENCES
    )
    if not recurring:
        return {
            "recurring": False,
            "window_days": LOOKBACK_DAYS,
            "prior_occurrences": len(matches),
            "minimum_prior_occurrences": (
                MINIMUM_STRONG_PRIOR_OCCURRENCES
                if strong_matches else MINIMUM_WEAK_PRIOR_OCCURRENCES
            ),
            "strong_prior_occurrences": len(strong_matches),
            "process_identity": current,
            "match_basis": strongest_basis,
            "identity_evidence_strength_pct": identity_evidence_strength,
            "outcomes": dict(outcomes),
            "real_outcomes": dict(real_outcomes),
            "synthetic_outcomes": dict(synthetic_outcomes),
            "synthetic_occurrences": synthetic_occurrences,
            "real_occurrences": len(real_matches),
            "contains_synthetic_evidence": synthetic_occurrences > 0,
            "timeline": matches[-10:],
            "real_timeline": real_matches[-10:],
            "synthetic_timeline": synthetic_matches[-10:],
            "root_cause_not_proven": True,
        }

    distinct_pids = sorted({item["pid"] for item in matches if item.get("pid")})
    return {
        "recurring": True,
        "warning_level": "high" if len(matches) >= 4 else "medium",
        "window_days": LOOKBACK_DAYS,
        "prior_occurrences": len(matches),
        "occurrences_including_current": len(matches) + 1,
        "first_seen": matches[0]["observed_at"],
        "last_seen": matches[-1]["observed_at"],
        "process_identity": current,
        "historical_pids": distinct_pids,
        "match_basis": strongest_basis,
        "identity_evidence_strength_pct": identity_evidence_strength,
        "identity_confidence_pct": identity_evidence_strength,
        "outcomes": dict(outcomes),
        "real_outcomes": dict(real_outcomes),
        "synthetic_outcomes": dict(synthetic_outcomes),
        "synthetic_occurrences": synthetic_occurrences,
        "real_occurrences": len(real_matches),
        "contains_synthetic_evidence": synthetic_occurrences > 0,
        "timeline": matches[-10:],
        "real_timeline": real_matches[-10:],
        "synthetic_timeline": synthetic_matches[-10:],
        "root_cause_not_proven": True,
        "recommendation": (
            "Pause before approving repeated containment. Investigate the process owner, "
            "startup source, scheduler, application code, workload configuration, and recent "
            "deployments. The recurring signature is evidence of repetition, not proof of root cause."
        ),
    }