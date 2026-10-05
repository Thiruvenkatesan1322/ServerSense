import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from nmon_monitor.managed_models import (
    AgentPerformanceSnapshot,
    AgentPolicyProposal,
    AgentPolicyVersion,
    OperatorFeedback,
    TicketAgentRun,
)
from nmon_monitor.services import agent_learning_service, agent_policy_service


DEMO_USERNAME = "agent-learning-demo"
DEMO_RUN_PREFIX = "rl-demo-"
DEMO_DATASET = "agent_learning_week_demo_v1"


class Command(BaseCommand):
    help = "Seed an isolated seven-day agent-learning dataset for policy tests."

    def add_arguments(self, parser):
        parser.add_argument(
            "--runs-per-scenario",
            type=int,
            default=24,
            help="Comparable runs per scenario (minimum 20).",
        )
        parser.add_argument(
            "--run-learning",
            action="store_true",
            help="Generate a pending policy proposal immediately after seeding.",
        )
        parser.add_argument(
            "--cleanup",
            action="store_true",
            help="Remove only demo runs, feedback, and non-active demo proposals.",
        )

    def handle(self, *args, **options):
        if options["cleanup"]:
            result = self._cleanup()
            self.stdout.write(json.dumps(result, indent=2))
            return

        count = options["runs_per_scenario"]
        if count < agent_learning_service.DEFAULT_MINIMUM_COMPARABLE_RUNS:
            raise CommandError("--runs-per-scenario cannot be lower than 20")

        cleanup = self._cleanup()
        user = self._demo_user()
        now = timezone.now()
        baseline = agent_policy_service.baseline_policy_configuration()
        created = []

        with transaction.atomic():
            for index in range(count):
                created.append(self._create_cpu_retry_run(user, index, count, now, baseline))
                created.append(self._create_memory_escalation_run(user, index, count, now, baseline))
                created.append(self._create_disk_run(user, index, count, now, baseline))
                created.append(self._create_network_run(user, index, count, now, baseline))

        proposal = None
        learning_result = None
        if options["run_learning"]:
            learning_result = agent_learning_service.generate_weekly_policy_proposal(
                created_by=user,
                now=now,
                dataset=DEMO_DATASET,
            )
            proposal = learning_result.get("proposal")

        payload = {
            "dataset": DEMO_DATASET,
            "window_start": (now - timedelta(days=7)).isoformat(),
            "window_end": now.isoformat(),
            "removed_previous_demo": cleanup,
            "runs_created": len(created),
            "runs_per_scenario": count,
            "scenarios": {
                "cpu": "Attempt 1 pause fails; attempt 2 SIGTERM resolves.",
                "memory": "Attempt 1 fails and escalates with active-incident risk.",
                "disk": "Mostly resolves; deterministic subset has service regression.",
                "network": "Attempt 1 fails and escalates without service regression.",
            },
            "proposal_created": bool(proposal),
            "proposal_id": str(proposal.proposal_id) if proposal else None,
            "proposed_policy_version": (
                proposal.proposed_policy_version if proposal else None
            ),
            "proposal_confidence_pct": (
                proposal.confidence_pct if proposal else None
            ),
            "proposed_changes": proposal.proposed_changes if proposal else [],
            "records_analyzed": (
                learning_result["summary"]["records"] if learning_result else None
            ),
        }
        self.stdout.write(json.dumps(payload, indent=2, default=str))

    @staticmethod
    def _demo_user():
        User = get_user_model()
        user, _ = User.objects.get_or_create(
            username=DEMO_USERNAME,
            defaults={"is_active": False},
        )
        if user.is_active:
            user.is_active = False
            user.save(update_fields=["is_active"])
        return user

    @staticmethod
    def _cleanup():
        user = get_user_model().objects.filter(username=DEMO_USERNAME).first()
        active_demo_versions = AgentPolicyVersion.objects.filter(
            is_active=True,
            proposal__created_by=user,
        ).count() if user else 0
        if active_demo_versions:
            raise CommandError(
                "A demo-generated policy is active. Roll back to a non-demo version before cleanup."
            )
        feedback_deleted, _ = OperatorFeedback.objects.filter(
            context__dataset=DEMO_DATASET
        ).delete()
        snapshots_deleted, _ = AgentPerformanceSnapshot.objects.filter(
            metadata__dataset=DEMO_DATASET,
        ).delete()
        runs_deleted, _ = TicketAgentRun.objects.filter(
            run_id__startswith=DEMO_RUN_PREFIX
        ).delete()
        proposals_deleted = 0
        proposals_preserved = 0
        if user:
            proposals = AgentPolicyProposal.objects.filter(created_by=user)
            proposals_preserved = proposals.filter(
                policy_version__isnull=False
            ).count()
            proposals_deleted, _ = proposals.filter(
                policy_version__isnull=True,
            ).exclude(
                status=AgentPolicyProposal.STATUS_APPROVED,
            ).delete()
        return {
            "feedback_deleted": feedback_deleted,
            "snapshots_deleted": snapshots_deleted,
            "runs_deleted": runs_deleted,
            "proposals_deleted": proposals_deleted,
            "proposals_preserved_for_audit": proposals_preserved,
        }

    @staticmethod
    def _timestamp(index, count, now):
        fraction = index / max(count - 1, 1)
        return now - timedelta(days=6, hours=12) + timedelta(days=6 * fraction)

    def _create_run(
        self,
        *,
        user,
        run_id,
        metric,
        status,
        history,
        risk_factors,
        occurred_at,
        duration_seconds,
        cost_usd,
        feedback_rating,
    ):
        state = {
            "run_id": run_id,
            "metric": metric,
            "attempt": len(history),
            "attempt_history": history,
            "proposed_action": {
                "risk_assessment": {
                    "triggered": risk_factors,
                    "approval_mandatory": True,
                }
            },
            "usage": {"estimated_cost_usd": cost_usd},
            "status": status,
            "demo_dataset": DEMO_DATASET,
        }
        if metric == "cpu":
            sequence = int(run_id.rsplit("-", 1)[-1])
            state["diagnosis"] = {
                "top_lab_processes": [{
                    "command": "python3",
                    "cwd": "/home/thiru/serversense_lab_tasks",
                    "pid": 48000 + sequence,
                    "cpu_pct": 99.0,
                    "owner": "thiru",
                }],
            }
        run = TicketAgentRun.objects.create(
            run_id=run_id,
            user=user,
            ticket_text=f"[DEMO] {metric.upper()} learning scenario",
            status=status,
            state=state,
            proposed_action=state["proposed_action"],
        )
        TicketAgentRun.objects.filter(pk=run.pk).update(
            created_at=occurred_at,
            updated_at=occurred_at + timedelta(seconds=duration_seconds),
        )
        OperatorFeedback.objects.create(
            user=user,
            rating=feedback_rating,
            comment="Synthetic feedback for governed policy-learning demo.",
            context={
                "run_id": run_id,
                "metric": metric,
                "dataset": DEMO_DATASET,
                "synthetic": True,
            },
        )
        OperatorFeedback.objects.filter(
            user=user,
            context__run_id=run_id,
        ).update(created_at=occurred_at + timedelta(seconds=duration_seconds + 30))
        return run_id

    @staticmethod
    def _attempt(policy, *, healthy, services_healthy=True, executed=True):
        return {
            "attempt": policy["attempt"],
            "policy": policy,
            "action": {
                "executed": executed,
                "action": policy["action_id"],
                "policy_parameters": policy["parameters"],
            },
            "validation": {
                "healthy": healthy,
                "metric_healthy": healthy,
                "services_healthy": services_healthy,
                "missing_services": [] if services_healthy else ["demo-app.service"],
            },
        }

    def _create_cpu_retry_run(self, user, index, count, now, baseline):
        attempt1 = agent_policy_service.policy_for("cpu", 1, baseline)
        attempt2 = agent_policy_service.policy_for("cpu", 2, baseline)
        return self._create_run(
            user=user,
            run_id=f"{DEMO_RUN_PREFIX}cpu-{index:03d}",
            metric="cpu",
            status=TicketAgentRun.STATUS_RESOLVED,
            history=[
                self._attempt(attempt1, healthy=False),
                self._attempt(attempt2, healthy=True),
            ],
            risk_factors=["production", "business_hours"],
            occurred_at=self._timestamp(index, count, now),
            duration_seconds=240 + index,
            cost_usd=0.014,
            feedback_rating=OperatorFeedback.RATING_RESOLUTION_WORKED,
        )

    def _create_memory_escalation_run(self, user, index, count, now, baseline):
        policy = agent_policy_service.policy_for("memory", 1, baseline)
        return self._create_run(
            user=user,
            run_id=f"{DEMO_RUN_PREFIX}memory-{index:03d}",
            metric="memory",
            status=TicketAgentRun.STATUS_ESCALATED,
            history=[self._attempt(policy, healthy=False)],
            risk_factors=["active_incident", "business_hours"],
            occurred_at=self._timestamp(index, count, now) + timedelta(minutes=5),
            duration_seconds=180 + index,
            cost_usd=0.012,
            feedback_rating=OperatorFeedback.RATING_RESOLUTION_FAILED,
        )

    def _create_disk_run(self, user, index, count, now, baseline):
        policy = agent_policy_service.policy_for("disk", 1, baseline)
        regression = index < max(2, count // 10)
        return self._create_run(
            user=user,
            run_id=f"{DEMO_RUN_PREFIX}disk-{index:03d}",
            metric="disk",
            status=(
                TicketAgentRun.STATUS_ESCALATED
                if regression else TicketAgentRun.STATUS_RESOLVED
            ),
            history=[self._attempt(
                policy,
                healthy=not regression,
                services_healthy=not regression,
            )],
            risk_factors=["tier1", "recent_deployment"],
            occurred_at=self._timestamp(index, count, now) + timedelta(minutes=10),
            duration_seconds=150 + index,
            cost_usd=0.010,
            feedback_rating=(
                OperatorFeedback.RATING_RESOLUTION_FAILED
                if regression else OperatorFeedback.RATING_RESOLUTION_WORKED
            ),
        )

    def _create_network_run(self, user, index, count, now, baseline):
        policy = agent_policy_service.policy_for("network", 1, baseline)
        return self._create_run(
            user=user,
            run_id=f"{DEMO_RUN_PREFIX}network-{index:03d}",
            metric="network",
            status=TicketAgentRun.STATUS_ESCALATED,
            history=[self._attempt(policy, healthy=False)],
            risk_factors=["recent_deployment"],
            occurred_at=self._timestamp(index, count, now) + timedelta(minutes=15),
            duration_seconds=210 + index,
            cost_usd=0.013,
            feedback_rating=OperatorFeedback.RATING_NOT_HELPFUL,
        )