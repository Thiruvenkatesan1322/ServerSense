from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from nmon_monitor.management.commands.seed_agent_learning_demo import (
    DEMO_RUN_PREFIX,
    DEMO_USERNAME,
)
from nmon_monitor.managed_models import (
    AgentPerformanceSnapshot,
    AgentPolicyProposal,
    AgentPolicyVersion,
    OperatorFeedback,
    TicketAgentRun,
)
from nmon_monitor.services import agent_learning_service, agent_policy_service


class SeedAgentLearningDemoTests(TestCase):
    def test_production_learning_excludes_synthetic_demo_records(self):
        call_command(
            "seed_agent_learning_demo",
            runs_per_scenario=20,
            run_learning=False,
            verbosity=0,
        )

        result = agent_learning_service.generate_weekly_policy_proposal(
            now=timezone.now(),
        )

        self.assertEqual(result["summary"]["records"], 0)
        self.assertFalse(result["summary"]["synthetic_only"])
        self.assertIsNone(result["proposal"])

    def test_seed_learning_and_cleanup(self):
        call_command(
            "seed_agent_learning_demo",
            runs_per_scenario=20,
            run_learning=True,
            verbosity=0,
        )

        self.assertEqual(
            TicketAgentRun.objects.filter(run_id__startswith=DEMO_RUN_PREFIX).count(),
            80,
        )
        self.assertEqual(
            OperatorFeedback.objects.filter(user__username=DEMO_USERNAME).count(),
            80,
        )
        proposal = AgentPolicyProposal.objects.get(created_by__username=DEMO_USERNAME)
        self.assertEqual(proposal.sample_size, 100)
        self.assertEqual(proposal.evidence["dataset"], "agent_learning_week_demo_v1")
        self.assertTrue(proposal.evidence["synthetic_only"])
        scopes = {change["scope"] for change in proposal.proposed_changes}
        self.assertIn("thresholds_and_durations", scopes)
        self.assertIn("action_ordering", scopes)
        self.assertIn("approval_strictness", scopes)
        self.assertIn("risk_weights", scopes)

        call_command("seed_agent_learning_demo", cleanup=True, verbosity=0)

        self.assertFalse(
            TicketAgentRun.objects.filter(run_id__startswith=DEMO_RUN_PREFIX).exists()
        )
        self.assertFalse(
            OperatorFeedback.objects.filter(user__username=DEMO_USERNAME).exists()
        )
        self.assertFalse(
            AgentPerformanceSnapshot.objects.filter(
                metadata__dataset="agent_learning_week_demo_v1"
            ).exists()
        )
        self.assertFalse(
            AgentPolicyProposal.objects.filter(created_by__username=DEMO_USERNAME).exists()
        )

    def test_cleanup_preserves_versioned_demo_proposal_for_audit(self):
        user = get_user_model().objects.create_user(DEMO_USERNAME, is_active=False)
        now = timezone.now()
        configuration = agent_policy_service.baseline_policy_configuration()
        proposal = AgentPolicyProposal.objects.create(
            status=AgentPolicyProposal.STATUS_ROLLED_BACK,
            window_start=now - timedelta(days=7),
            window_end=now,
            minimum_comparable_runs=20,
            sample_size=80,
            base_policy_version=configuration["version"],
            proposed_policy_version="demo-audit-version",
            proposed_changes=[],
            proposed_configuration=configuration,
            evidence={},
            shadow_evaluation={"passed": True},
            created_by=user,
        )
        AgentPolicyVersion.objects.create(
            version="demo-audit-version",
            configuration=configuration,
            proposal=proposal,
            is_active=False,
        )

        call_command("seed_agent_learning_demo", cleanup=True, verbosity=0)

        self.assertTrue(AgentPolicyProposal.objects.filter(pk=proposal.pk).exists())
        self.assertTrue(
            AgentPolicyVersion.objects.filter(proposal_id=proposal.pk).exists()
        )