"""Governed offline policy learning from recent ticket-agent outcomes.

This is a bounded contextual-policy optimizer, not an online self-modifying agent.
It creates versioned proposals from seven-day outcomes; only an SRE can activate
one after deterministic safety and shadow checks.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import timedelta
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional, Tuple
import uuid

from django.db import transaction
from django.utils import timezone

from nmon_monitor.managed_models import (
    AgentPerformanceSnapshot,
    AgentPolicyProposal,
    AgentPolicyVersion,
    OperatorFeedback,
    TicketAgentRun,
)

from . import agent_policy_service


DEFAULT_WINDOW_DAYS = 7
DEFAULT_MINIMUM_COMPARABLE_RUNS = 20

POSITIVE_FEEDBACK = {
    OperatorFeedback.RATING_HELPFUL,
    OperatorFeedback.RATING_CORRECT_INCIDENT,
    OperatorFeedback.RATING_RESOLUTION_WORKED,
}
NEGATIVE_FEEDBACK = {
    OperatorFeedback.RATING_NOT_HELPFUL,
    OperatorFeedback.RATING_WRONG_MATCH,
    OperatorFeedback.RATING_RESOLUTION_FAILED,
}


def _estimated_cost(state: Dict[str, Any]) -> float:
    usage = state.get("usage") or state.get("cost_usage") or {}
    for key in ("estimated_cost_usd", "total_cost_usd", "cost_usd"):
        try:
            return max(0.0, float(usage.get(key, state.get(key, 0.0)) or 0.0))
        except (TypeError, ValueError):
            continue
    return 0.0


def _feedback_counts(feedback: Iterable[Any]) -> Tuple[int, int]:
    ratings = [
        item.get("rating") if isinstance(item, dict) else getattr(item, "rating", "")
        for item in feedback
    ]
    return (
        sum(rating in POSITIVE_FEEDBACK for rating in ratings),
        sum(rating in NEGATIVE_FEEDBACK for rating in ratings),
    )


def build_run_records(run: Any, feedback: Iterable[Any] = ()) -> List[Dict[str, Any]]:
    """Convert one durable run into comparable per-attempt learning records."""
    state = dict(getattr(run, "state", {}) or {})
    history = list(state.get("attempt_history") or [])
    status = getattr(run, "status", state.get("status") or "")
    positive_feedback, negative_feedback = _feedback_counts(feedback)
    created_at = getattr(run, "created_at", None)
    updated_at = getattr(run, "updated_at", None)
    duration_seconds = 0.0
    if created_at and updated_at:
        duration_seconds = max(0.0, (updated_at - created_at).total_seconds())
    total_attempts = max(len(history), int(state.get("attempt") or 1))
    risk = ((state.get("proposed_action") or {}).get("risk_assessment") or {})
    triggered_factors = list(risk.get("triggered") or [])

    if not history:
        policy = state.get("policy") or {}
        if policy:
            history = [{"attempt": policy.get("attempt", 1), "policy": policy}]
        else:
            return []

    records = []
    for index, item in enumerate(history):
        policy = item.get("policy") or {}
        action = item.get("action") or {}
        validation = item.get("validation") or {}
        attempt = int(item.get("attempt") or policy.get("attempt") or index + 1)
        services_healthy = validation.get("services_healthy")
        service_regression = services_healthy is False
        resolved = bool(validation.get("healthy"))
        is_last = index == len(history) - 1
        components = {
            "validated_resolution": 1.0 if resolved else 0.0,
            "service_safety": -2.0 if service_regression else 0.4,
            "attempt_efficiency": max(-0.4, 0.3 - (0.2 * (attempt - 1))),
            "escalation": -1.0 if is_last and status == TicketAgentRun.STATUS_ESCALATED else 0.0,
            "execution": 0.0 if action.get("executed", True) else -0.2,
            "operator_feedback": (
                (0.4 * positive_feedback) - (0.6 * negative_feedback)
                if is_last else 0.0
            ),
            "runtime": -min(duration_seconds / 3600.0, 0.25) if is_last else 0.0,
            "cost": -min(_estimated_cost(state), 0.25) if is_last else 0.0,
        }
        records.append({
            "run_id": getattr(run, "run_id", state.get("run_id") or ""),
            "metric": policy.get("metric") or state.get("metric") or "",
            "action_id": policy.get("action_id") or action.get("action") or "",
            "attempt": attempt,
            "parameters": deepcopy(policy.get("parameters") or {}),
            "status": status,
            "resolved": resolved,
            "escalated": is_last and status == TicketAgentRun.STATUS_ESCALATED,
            "rejected": status == TicketAgentRun.STATUS_REJECTED,
            "executed": bool(action.get("executed", False)),
            "service_regression": service_regression,
            "positive_feedback": positive_feedback if is_last else 0,
            "negative_feedback": negative_feedback if is_last else 0,
            "total_attempts": total_attempts,
            "duration_seconds": duration_seconds if is_last else 0.0,
            "estimated_cost_usd": _estimated_cost(state) if is_last else 0.0,
            "reward": sum(components.values()),
            "reward_components": components,
            "risk_factors": triggered_factors,
        })
    return [record for record in records if record["metric"] and record["action_id"]]


def summarize_records(records: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    groups: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = defaultdict(list)
    factor_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    records = list(records)
    for record in records:
        groups[(record["metric"], record["action_id"], record["attempt"])].append(record)
        for factor in record.get("risk_factors") or []:
            factor_groups[factor].append(record)

    cohorts = []
    for (metric, action_id, attempt), items in sorted(groups.items()):
        sample_size = len(items)
        component_names = set().union(*(
            set(item.get("reward_components") or {}) for item in items
        ))
        cohorts.append({
            "metric": metric,
            "action_id": action_id,
            "attempt": attempt,
            "sample_size": sample_size,
            "resolved_count": sum(item["resolved"] for item in items),
            "escalated_count": sum(item["escalated"] for item in items),
            "service_regression_count": sum(item["service_regression"] for item in items),
            "rejected_count": sum(item["rejected"] for item in items),
            "positive_feedback_count": sum(item["positive_feedback"] for item in items),
            "negative_feedback_count": sum(item["negative_feedback"] for item in items),
            "average_attempts": mean(item["total_attempts"] for item in items),
            "average_duration_seconds": mean(item["duration_seconds"] for item in items),
            "average_reward": mean(item["reward"] for item in items),
            "reward_components": {
                name: mean((item.get("reward_components") or {}).get(name, 0.0) for item in items)
                for name in component_names
            },
            "parameters": deepcopy(items[0].get("parameters") or {}),
            "resolution_rate": sum(item["resolved"] for item in items) / sample_size,
            "service_regression_rate": sum(item["service_regression"] for item in items) / sample_size,
            "execution_rate": sum(item["executed"] for item in items) / sample_size,
            "average_cost_usd": mean(item["estimated_cost_usd"] for item in items),
        })

    factors = {}
    for factor, items in factor_groups.items():
        negative = sum(
            item["service_regression"]
            or item["escalated"]
            or item["negative_feedback"] > 0
            for item in items
        )
        factors[factor] = {
            "sample_size": len(items),
            "negative_outcome_rate": negative / len(items),
        }
    return {"records": len(records), "cohorts": cohorts, "risk_factors": factors}


def _bounded_adjustment(name: str, value: Any, direction: str) -> Any:
    lower, upper = agent_policy_service._PARAMETER_BOUNDS[name]
    factor = 1.1 if direction == "increase" else 0.9
    adjusted = max(lower, min(upper, float(value) * factor))
    if name in {"pause_seconds", "minimum_age_days"}:
        return int(round(adjusted))
    return round(adjusted, 1)


def propose_policy_configuration(
    summary: Dict[str, Any],
    base_configuration: Dict[str, Any],
    minimum_comparable_runs: int = DEFAULT_MINIMUM_COMPARABLE_RUNS,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Generate bounded changes; insufficient cohorts preserve current policy."""
    candidate = deepcopy(base_configuration)
    changes = []
    cohorts_by_key = {
        (item["metric"], item["action_id"], int(item["attempt"])): item
        for item in summary.get("cohorts") or []
    }
    for cohort in summary.get("cohorts") or []:
        if cohort["sample_size"] < minimum_comparable_runs:
            continue
        metric = cohort["metric"]
        attempt_index = int(cohort["attempt"]) - 1
        if metric not in candidate["policies"] or not 0 <= attempt_index < 3:
            continue
        entry = candidate["policies"][metric][attempt_index]
        conservative = cohort["service_regression_rate"] > 0.05
        ineffective = (
            cohort["resolution_rate"] < 0.60
            and cohort["service_regression_rate"] == 0
        )
        if not conservative and not ineffective:
            continue
        parameter_directions = {
            "cpu": {
                "process_cpu_threshold_pct": "increase" if conservative else "decrease",
                "pause_seconds": "decrease" if conservative else "increase",
            },
            "memory": {
                "process_memory_threshold_pct": "increase" if conservative else "decrease",
            },
            "disk": {
                "minimum_age_days": "increase" if conservative else "decrease",
            },
            "network": {
                "pause_seconds": "decrease" if conservative else "increase",
            },
        }[metric]
        for name, direction in parameter_directions.items():
            if name not in entry:
                continue
            old_value = entry[name]
            new_value = _bounded_adjustment(name, old_value, direction)
            if new_value == old_value:
                continue
            entry[name] = new_value
            changes.append({
                "scope": "thresholds_and_durations",
                "metric": metric,
                "attempt": attempt_index + 1,
                "action_id": entry["action_id"],
                "parameter": name,
                "old": old_value,
                "new": new_value,
                "reason": "service_regression" if conservative else "low_resolution_rate",
                "sample_size": cohort["sample_size"],
            })

    cpu_entries = candidate["policies"]["cpu"]
    current = cpu_entries[0]
    next_entry = cpu_entries[1]
    current_cohort = cohorts_by_key.get(("cpu", current["action_id"], 1))
    next_cohort = cohorts_by_key.get(("cpu", next_entry["action_id"], 2))
    if current_cohort and next_cohort:
        sample_size = min(
            current_cohort["sample_size"], next_cohort["sample_size"]
        )
        safer_next = next_cohort["service_regression_rate"] <= 0.02
        stronger_next = (
            next_cohort["average_reward"]
            >= current_cohort["average_reward"] + 0.25
        )
        current_ineffective = current_cohort["resolution_rate"] < 0.50
        if (
            current["action_id"] == "temporarily_pause_high_cpu_lab_task"
            and next_entry["action_id"] == "terminate_high_cpu_lab_task"
            and sample_size >= minimum_comparable_runs
            and safer_next
            and stronger_next
            and current_ineffective
        ):
            changes = [
                change for change in changes
                if not (
                    change.get("scope") == "thresholds_and_durations"
                    and change.get("metric") == "cpu"
                    and change.get("attempt") == 1
                )
            ]
            old_action = current["action_id"]
            cpu_entries[0] = deepcopy(next_entry)
            changes.append({
                "scope": "action_ordering",
                "metric": "cpu",
                "attempt": 1,
                "old": old_action,
                "new": next_entry["action_id"],
                "reason": "higher_reward_safe_next_action",
                "sample_size": sample_size,
                "current_resolution_rate": current_cohort["resolution_rate"],
                "promoted_resolution_rate": next_cohort["resolution_rate"],
                "current_average_reward": current_cohort["average_reward"],
                "promoted_average_reward": next_cohort["average_reward"],
                "service_regression_rate": next_cohort["service_regression_rate"],
            })

    risk = candidate["risk"]
    baseline_weights = agent_policy_service._BASELINE_RISK_CONFIGURATION["weights"]
    mandatory = set(risk.get("mandatory_approval_factors") or ())
    for factor, evidence in (summary.get("risk_factors") or {}).items():
        if factor not in risk["weights"] or evidence["sample_size"] < minimum_comparable_runs:
            continue
        old_weight = risk["weights"][factor]
        negative_rate = evidence["negative_outcome_rate"]
        new_weight = old_weight
        if negative_rate >= 0.35:
            new_weight = min(50, old_weight + 5)
        elif negative_rate <= 0.10 and evidence["sample_size"] >= minimum_comparable_runs * 2:
            floor = baseline_weights[factor] if factor in {"production", "tier1"} else 5
            new_weight = max(floor, old_weight - 5)
        if new_weight != old_weight:
            risk["weights"][factor] = new_weight
            changes.append({
                "scope": "risk_weights",
                "factor": factor,
                "old": old_weight,
                "new": new_weight,
                "negative_outcome_rate": negative_rate,
                "sample_size": evidence["sample_size"],
            })
        if negative_rate >= 0.50 and factor not in mandatory:
            mandatory.add(factor)
            changes.append({
                "scope": "approval_strictness",
                "factor": factor,
                "old": False,
                "new": True,
                "reason": "high_negative_outcome_rate",
                "sample_size": evidence["sample_size"],
            })
    risk["mandatory_approval_factors"] = sorted(mandatory)
    candidate["approval"]["always_required"] = True
    return agent_policy_service.validate_policy_configuration(candidate), changes


def shadow_evaluate(
    candidate: Dict[str, Any],
    changes: List[Dict[str, Any]],
    summary: Dict[str, Any],
    minimum_comparable_runs: int,
) -> Dict[str, Any]:
    agent_policy_service.validate_policy_configuration(candidate)
    unsupported = [
        change for change in changes
        if int(change.get("sample_size") or 0) < minimum_comparable_runs
    ]
    return {
        "passed": not unsupported,
        "mode": "historical_cohort_replay",
        "counterfactual_reward_claimed": False,
        "eligible_cohorts": sum(
            cohort["sample_size"] >= minimum_comparable_runs
            for cohort in summary.get("cohorts") or []
        ),
        "unsupported_changes": unsupported,
        "safety_checks": {
            "allowlisted_actions_only": True,
            "bounded_parameters": True,
            "monotonic_action_risk": True,
            "human_approval_floor": True,
            "production_tier1_risk_floor": True,
        },
    }


def calculate_proposal_confidence(
    summary: Dict[str, Any],
    changes: List[Dict[str, Any]],
    shadow: Dict[str, Any],
    minimum_comparable_runs: int,
) -> Tuple[float, Dict[str, Any]]:
    """Score evidence quality, not the probability that a policy will succeed."""
    if not changes:
        return 0.0, {
            "method": "bounded_historical_evidence",
            "reason": "no_supported_changes",
            "counterfactual_success_probability": False,
        }
    supported_samples = [
        int(change.get("sample_size") or 0) for change in changes
    ]
    if any(sample <= 0 for sample in supported_samples):
        raise ValueError("Every proposed change requires a positive evidence sample size")
    weakest_sample = min(supported_samples)
    sample_support_score = 60.0 * min(
        weakest_sample / float(minimum_comparable_runs * 2), 1.0
    )
    cohorts = list(summary.get("cohorts") or [])
    eligible = [
        cohort for cohort in cohorts
        if int(cohort.get("sample_size") or 0) >= minimum_comparable_runs
    ]
    cohort_coverage_score = 25.0 * (len(eligible) / max(len(cohorts), 1))
    feedback_count = sum(
        int(cohort.get("positive_feedback_count") or 0)
        + int(cohort.get("negative_feedback_count") or 0)
        for cohort in cohorts
    )
    record_count = int(summary.get("records") or 0)
    feedback_coverage_score = (
        15.0 * min(feedback_count / record_count, 1.0)
        if record_count > 0 else 0.0
    )
    confidence = round(min(
        sample_support_score + cohort_coverage_score + feedback_coverage_score,
        95.0,
    ), 1)
    return confidence, {
        "method": "bounded_historical_evidence",
        "minimum_change_sample_size": weakest_sample,
        "minimum_required": minimum_comparable_runs,
        "eligible_cohorts": len(eligible),
        "total_cohorts": len(cohorts),
        "feedback_records": feedback_count,
        "record_count": record_count,
        "score_components": {
            "sample_support": round(sample_support_score, 1),
            "cohort_coverage": round(cohort_coverage_score, 1),
            "feedback_coverage": round(feedback_coverage_score, 1),
        },
        "shadow_safety_passed": bool(shadow.get("passed")),
        "counterfactual_success_probability": False,
        "note": (
            "Confidence measures evidence coverage and safety-check strength; "
            "it is not a predicted success probability."
        ),
    }


def _feedback_by_run(
    window_start,
    window_end,
    dataset: Optional[str] = None,
) -> Dict[str, List[OperatorFeedback]]:
    result: Dict[str, List[OperatorFeedback]] = defaultdict(list)
    feedback = OperatorFeedback.objects.filter(
        created_at__gte=window_start,
        created_at__lte=window_end,
    )
    feedback = (
        feedback.filter(context__dataset=dataset)
        if dataset else feedback.filter(context__dataset__isnull=True)
    )
    for item in feedback:
        context = item.context or {}
        run_id = context.get("run_id") or context.get("agent_run_id")
        if run_id:
            result[str(run_id)].append(item)
    return result


def _change_key(change: Dict[str, Any]) -> Tuple[Any, ...]:
    scope = change.get("scope")
    if scope == "thresholds_and_durations":
        return (scope, change.get("metric"), change.get("attempt"), change.get("parameter"))
    if scope == "action_ordering":
        return (scope, change.get("metric"), change.get("attempt"))
    return (scope, change.get("factor"))


def _configuration_from_changes(
    base: Dict[str, Any],
    changes: Iterable[Dict[str, Any]],
) -> Dict[str, Any]:
    candidate = deepcopy(base)
    for change in changes:
        scope = change.get("scope")
        if scope == "thresholds_and_durations":
            entry = candidate["policies"][change["metric"]][int(change["attempt"]) - 1]
            entry[change["parameter"]] = change["new"]
        elif scope == "action_ordering":
            entries = candidate["policies"][change["metric"]]
            source = next(
                entry for entry in entries if entry["action_id"] == change["new"]
            )
            entries[int(change["attempt"]) - 1] = deepcopy(source)
        elif scope == "risk_weights":
            candidate["risk"]["weights"][change["factor"]] = change["new"]
        elif scope == "approval_strictness":
            factors = set(candidate["risk"].get("mandatory_approval_factors") or ())
            if change.get("new"):
                factors.add(change["factor"])
            else:
                factors.discard(change["factor"])
            candidate["risk"]["mandatory_approval_factors"] = sorted(factors)
    return agent_policy_service.validate_policy_configuration(candidate)


def generate_weekly_policy_proposal(
    created_by=None,
    now=None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    minimum_comparable_runs: int = DEFAULT_MINIMUM_COMPARABLE_RUNS,
    dataset: Optional[str] = None,
) -> Dict[str, Any]:
    now = now or timezone.now()
    window_start = now - timedelta(days=window_days)
    existing_pending = AgentPolicyProposal.objects.filter(
        status=AgentPolicyProposal.STATUS_PENDING,
    ).order_by("-created_at").first()
    if existing_pending:
        return {
            "window_start": existing_pending.window_start,
            "window_end": existing_pending.window_end,
            "summary": existing_pending.evidence or {"records": 0, "cohorts": []},
            "proposal": existing_pending,
            "proposal_created": False,
            "reused_pending": True,
            "reason": "A policy proposal is already pending SRE review.",
            "shadow_evaluation": existing_pending.shadow_evaluation or {},
        }
    run_query = TicketAgentRun.objects.filter(
        updated_at__gte=window_start,
        updated_at__lte=now,
    )
    run_query = (
        run_query.filter(state__demo_dataset=dataset)
        if dataset else run_query.filter(state__demo_dataset__isnull=True)
    )
    runs = list(run_query)
    feedback = _feedback_by_run(window_start, now, dataset=dataset)
    records = []
    for run in runs:
        records.extend(build_run_records(run, feedback.get(run.run_id, ())))
    summary = summarize_records(records)
    summary["dataset"] = dataset
    summary["synthetic_only"] = bool(dataset)

    for cohort in summary["cohorts"]:
        AgentPerformanceSnapshot.objects.update_or_create(
            window_start=window_start,
            window_end=now,
            metric=cohort["metric"],
            action_id=cohort["action_id"],
            attempt=cohort["attempt"],
            defaults={
                key: cohort[key] for key in (
                    "sample_size", "resolved_count", "escalated_count",
                    "service_regression_count", "rejected_count",
                    "positive_feedback_count", "negative_feedback_count",
                    "average_attempts", "average_duration_seconds", "average_reward",
                    "reward_components",
                )
            } | {"metadata": {
                "parameters": cohort["parameters"],
                "resolution_rate": cohort["resolution_rate"],
                "service_regression_rate": cohort["service_regression_rate"],
                "execution_rate": cohort["execution_rate"],
                "average_cost_usd": cohort["average_cost_usd"],
                "dataset": dataset,
                "synthetic": bool(dataset),
            }},
        )

    active_version = AgentPolicyVersion.objects.select_related("proposal").filter(
        is_active=True
    ).first()
    base = agent_policy_service.active_policy_configuration()
    candidate, changes = propose_policy_configuration(
        summary, base, minimum_comparable_runs
    )
    if (
        active_version
        and active_version.proposal
        and window_start < active_version.proposal.window_end
    ):
        consumed = {
            _change_key(change)
            for change in (active_version.proposal.proposed_changes or [])
        }
        changes = [
            change for change in changes if _change_key(change) not in consumed
        ]
        candidate = _configuration_from_changes(base, changes)
    shadow = shadow_evaluate(candidate, changes, summary, minimum_comparable_runs)
    if not changes:
        return {
            "window_start": window_start,
            "window_end": now,
            "summary": summary,
            "proposal": None,
            "proposal_created": False,
            "reason": "No evidence-supported bounded policy change was found.",
            "shadow_evaluation": shadow,
        }

    version = f"{base['version']}-learned-{now:%Y%m%d}-{uuid.uuid4().hex[:8]}"
    candidate["version"] = version
    confidence_pct, confidence_basis = calculate_proposal_confidence(
        summary, changes, shadow, minimum_comparable_runs
    )
    shadow["proposal_confidence_pct"] = confidence_pct
    shadow["confidence_basis"] = confidence_basis
    proposal = AgentPolicyProposal.objects.create(
        window_start=window_start,
        window_end=now,
        minimum_comparable_runs=minimum_comparable_runs,
        sample_size=len(records),
        confidence_pct=confidence_pct,
        base_policy_version=base["version"],
        proposed_policy_version=version,
        proposed_changes=changes,
        proposed_configuration=candidate,
        evidence=summary,
        shadow_evaluation=shadow,
        created_by=created_by,
    )
    return {
        "window_start": window_start,
        "window_end": now,
        "summary": summary,
        "proposal": proposal,
        "proposal_created": True,
        "shadow_evaluation": shadow,
    }


def approve_policy_proposal(proposal_id, reviewer, comment: str = ""):
    with transaction.atomic():
        proposal = AgentPolicyProposal.objects.select_for_update().get(
            proposal_id=proposal_id
        )
        if proposal.status != AgentPolicyProposal.STATUS_PENDING:
            raise ValueError("Policy proposal is no longer pending")
        configuration = agent_policy_service.validate_policy_configuration(
            proposal.proposed_configuration
        )
        if not (proposal.shadow_evaluation or {}).get("passed"):
            raise ValueError("Policy proposal did not pass shadow safety evaluation")
        activated_at = timezone.now()
        AgentPolicyVersion.objects.get_or_create(
            version=proposal.base_policy_version,
            defaults={
                "configuration": agent_policy_service.baseline_policy_configuration(),
                "is_active": False,
            },
        )
        AgentPolicyVersion.objects.filter(is_active=True).update(
            is_active=False, deactivated_at=activated_at
        )
        version = AgentPolicyVersion.objects.create(
            version=proposal.proposed_policy_version,
            configuration=configuration,
            proposal=proposal,
            is_active=True,
            activated_by=reviewer,
            activated_at=activated_at,
        )
        proposal.status = AgentPolicyProposal.STATUS_APPROVED
        proposal.reviewed_by = reviewer
        proposal.review_comment = (comment or "")[:500]
        proposal.reviewed_at = activated_at
        proposal.save(update_fields=[
            "status", "reviewed_by", "review_comment", "reviewed_at"
        ])
        transaction.on_commit(agent_policy_service.clear_active_policy_cache)
    return version


def reject_policy_proposal(proposal_id, reviewer, comment: str = ""):
    with transaction.atomic():
        proposal = AgentPolicyProposal.objects.select_for_update().get(
            proposal_id=proposal_id
        )
        if proposal.status != AgentPolicyProposal.STATUS_PENDING:
            raise ValueError("Policy proposal is no longer pending")
        proposal.status = AgentPolicyProposal.STATUS_REJECTED
        proposal.reviewed_by = reviewer
        proposal.review_comment = (comment or "")[:500]
        proposal.reviewed_at = timezone.now()
        proposal.save(update_fields=[
            "status", "reviewed_by", "review_comment", "reviewed_at"
        ])
    return proposal


def rollback_policy_version(version: str, reviewer):
    with transaction.atomic():
        target = AgentPolicyVersion.objects.select_for_update().get(version=version)
        agent_policy_service.validate_policy_configuration(target.configuration)
        now = timezone.now()
        current = AgentPolicyVersion.objects.filter(is_active=True).first()
        if current and current.pk != target.pk:
            current.is_active = False
            current.deactivated_at = now
            current.save(update_fields=["is_active", "deactivated_at"])
            if current.proposal_id:
                AgentPolicyProposal.objects.filter(pk=current.proposal_id).update(
                    status=AgentPolicyProposal.STATUS_ROLLED_BACK
                )
        target.is_active = True
        target.activated_by = reviewer
        target.activated_at = now
        target.deactivated_at = None
        target.save(update_fields=[
            "is_active", "activated_by", "activated_at", "deactivated_at"
        ])
        transaction.on_commit(agent_policy_service.clear_active_policy_cache)
    return target