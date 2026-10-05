"""Deterministic graph-informed risk scoring for governed remediation.

Turns Neo4j business context (production, tier/criticality, active incidents,
recent deployments) plus the current clock (business hours) into a risk score and
a governance decision. Pure and side-effect free so it is fully unit-testable; the
LLM never influences the score.
"""
from __future__ import annotations

from datetime import datetime, time
from typing import Any, Dict, List, Optional


# Factor weights (0-100 scale). Production and Tier-1 dominate by design.
WEIGHT_PRODUCTION = 40
WEIGHT_TIER1 = 40
WEIGHT_ACTIVE_INCIDENT = 25
WEIGHT_RECENT_DEPLOYMENT = 20
WEIGHT_BUSINESS_HOURS = 15

# Business hours: Mon-Fri, 09:00-18:00 local.
BUSINESS_START = time(9, 0)
BUSINESS_END = time(18, 0)

_TIER1_TOKENS = {"tier1", "tier-1", "tier 1", "1", "critical", "mission-critical"}

_LEVELS = (
    (70, "critical"),
    (45, "high"),
    (20, "medium"),
)


def is_business_hours(now: Optional[datetime] = None) -> bool:
    now = now or datetime.now()
    if now.weekday() >= 5:  # Saturday/Sunday
        return False
    return BUSINESS_START <= now.time() < BUSINESS_END


def _is_tier1(context: Dict[str, Any]) -> bool:
    tier = str(context.get("tier") or "").strip().lower()
    if tier in _TIER1_TOKENS:
        return True
    for value in context.get("criticalities") or []:
        if str(value or "").strip().lower() in _TIER1_TOKENS:
            return True
    return False


def _level_for(score: int) -> str:
    for threshold, label in _LEVELS:
        if score >= threshold:
            return label
    return "low"


def assess_risk(
    context: Dict[str, Any],
    now: Optional[datetime] = None,
    metric: Optional[str] = None,
    configuration: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Score remediation risk from graph context + clock.

    ``context`` keys (all optional, safe defaults): ``is_production`` (bool),
    ``tier`` / ``criticalities``, ``active_incidents`` (list),
    ``recent_deployments`` (list, already filtered to the recency window).
    """
    context = context or {}
    if configuration is None:
        try:
            from .agent_policy_service import active_policy_configuration

            configuration = active_policy_configuration().get("risk") or {}
        except Exception:
            configuration = {}
    weights = {
        "production": WEIGHT_PRODUCTION,
        "tier1": WEIGHT_TIER1,
        "active_incident": WEIGHT_ACTIVE_INCIDENT,
        "recent_deployment": WEIGHT_RECENT_DEPLOYMENT,
        "business_hours": WEIGHT_BUSINESS_HOURS,
        **((configuration or {}).get("weights") or {}),
    }
    mandatory_factors = set(
        (configuration or {}).get("mandatory_approval_factors")
        or ("production", "tier1")
    )
    is_production = bool(context.get("is_production"))
    tier1 = _is_tier1(context)
    active_incidents = list(context.get("active_incidents") or [])
    recent_deployments = list(context.get("recent_deployments") or [])
    business_hours = is_business_hours(now)

    factors: List[Dict[str, Any]] = []
    score = 0

    def add(name: str, triggered: bool, weight: int, detail: str) -> None:
        nonlocal score
        if triggered:
            score += weight
        factors.append({
            "factor": name,
            "triggered": triggered,
            "weight": weight,
            "detail": detail,
        })

    add("production", is_production, weights["production"],
        "Host is a production system." if is_production else "Non-production host.")
    add("tier1", tier1, weights["tier1"],
        "Tier-1 / business-critical workload." if tier1 else "Not Tier-1.")
    add("active_incident", bool(active_incidents), weights["active_incident"],
        (f"{len(active_incidents)} active incident(s) on this host."
         if active_incidents else "No active incidents."))
    add("recent_deployment", bool(recent_deployments), weights["recent_deployment"],
        (f"{len(recent_deployments)} recent deployment(s) — may be the root cause."
         if recent_deployments else "No recent deployments."))
    add("business_hours", business_hours, weights["business_hours"],
        "Inside business hours — higher blast radius." if business_hours
        else "Outside business hours.")

    score = min(100, score)
    level = _level_for(score)
    triggered_map = {
        "production": is_production,
        "tier1": tier1,
        "active_incident": bool(active_incidents),
        "recent_deployment": bool(recent_deployments),
        "business_hours": business_hours,
    }
    approval_mandatory = any(
        triggered_map.get(factor, False) for factor in mandatory_factors
    )
    block_auto_remediation = bool(
        is_production or tier1 or active_incidents or recent_deployments
    )
    triggered = [factor["factor"] for factor in factors if factor["triggered"]]
    summary = (
        f"{level.upper()} risk (score {score}). "
        + ("Approval mandatory; automated remediation is not permitted without a human decision. "
           if approval_mandatory else "")
        + ("Drivers: " + ", ".join(triggered) + "." if triggered else "No elevated risk factors.")
    )
    return {
        "score": score,
        "level": level,
        "approval_mandatory": approval_mandatory,
        "block_auto_remediation": block_auto_remediation,
        "metric": metric,
        "factors": factors,
        "triggered": triggered,
        "mandatory_approval_factors": sorted(mandatory_factors),
        "summary": summary,
    }
