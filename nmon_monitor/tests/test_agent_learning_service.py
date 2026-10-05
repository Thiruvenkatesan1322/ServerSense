from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase
from django.utils import timezone

from nmon_monitor.services import agent_learning_service as service
from nmon_monitor.services import agent_policy_service


def run_with_outcome(
    run_id,
    *,
    resolved=False,
    service_regression=False,
    status="resolved",
    metric="cpu",
    action_id="temporarily_pause_high_cpu_lab_task",
    parameters=None,
):
    now = timezone.now()
    return SimpleNamespace(
        run_id=run_id,
        status=status,
        created_at=now - timedelta(seconds=120),
        updated_at=now,
        state={
            "metric": metric,
            "attempt": 1,
            "proposed_action": {"risk_assessment": {"triggered": ["production"]}},
            "attempt_history": [{
                "attempt": 1,
                "policy": {
                    "metric": metric,
                    "attempt": 1,
                    "action_id": action_id,
                    "parameters": parameters or {
                        "process_cpu_threshold_pct": 20.0,
                        "pause_seconds": 5,
                    },
                },
                "action": {"executed": True, "action": action_id},
                "validation": {
                    "healthy": resolved,
                    "services_healthy": not service_regression,
                },
            }],
        },
    )


class AgentLearningServiceTests(SimpleTestCase):
    def test_service_regression_dominates_reward(self):
        healthy = service.build_run_records(run_with_outcome("healthy", resolved=True))[0]
        regressed = service.build_run_records(run_with_outcome(
            "regressed", service_regression=True, status="escalated"
        ))[0]

        self.assertGreater(healthy["reward"], 1.0)
        self.assertLess(regressed["reward"], -2.0)

    def test_minimum_evidence_gate_preserves_policy(self):
        records = [
            service.build_run_records(run_with_outcome(str(index), resolved=False))[0]
            for index in range(19)
        ]
        summary = service.summarize_records(records)
        baseline = agent_policy_service.baseline_policy_configuration()

        candidate, changes = service.propose_policy_configuration(summary, baseline, 20)

        self.assertEqual(changes, [])
        self.assertEqual(candidate, baseline)

    def test_low_resolution_cohort_proposes_bounded_change(self):
        records = [
            service.build_run_records(run_with_outcome(str(index), resolved=False))[0]
            for index in range(20)
        ]
        summary = service.summarize_records(records)
        baseline = agent_policy_service.baseline_policy_configuration()

        candidate, changes = service.propose_policy_configuration(summary, baseline, 20)

        self.assertEqual(
            candidate["policies"]["cpu"][0]["process_cpu_threshold_pct"], 18.0
        )
        self.assertEqual(candidate["policies"]["cpu"][0]["pause_seconds"], 6)
        self.assertTrue(candidate["approval"]["always_required"])
        self.assertTrue(any(change["scope"] == "thresholds_and_durations" for change in changes))

    def test_configuration_rejects_new_executor_and_relaxed_approval(self):
        candidate = agent_policy_service.baseline_policy_configuration()
        candidate["policies"]["cpu"][0]["action_id"] = "run_arbitrary_shell"
        with self.assertRaisesRegex(ValueError, "not allowlisted"):
            agent_policy_service.validate_policy_configuration(candidate)

        candidate = agent_policy_service.baseline_policy_configuration()
        candidate["approval"]["always_required"] = False
        with self.assertRaisesRegex(ValueError, "Human approval"):
            agent_policy_service.validate_policy_configuration(candidate)

    def test_shadow_evaluation_declares_no_counterfactual_reward(self):
        baseline = agent_policy_service.baseline_policy_configuration()
        result = service.shadow_evaluate(baseline, [], {"cohorts": []}, 20)

        self.assertTrue(result["passed"])
        self.assertFalse(result["counterfactual_reward_claimed"])
        self.assertTrue(result["safety_checks"]["human_approval_floor"])

    def test_proposal_confidence_is_bounded_and_explained(self):
        summary = {
            "records": 40,
            "cohorts": [{
                "sample_size": 40,
                "positive_feedback_count": 20,
                "negative_feedback_count": 0,
            }],
        }
        changes = [{"scope": "risk_weights", "sample_size": 40}]
        confidence, basis = service.calculate_proposal_confidence(
            summary, changes, {"passed": True}, 20
        )

        self.assertEqual(confidence, 92.5)
        self.assertEqual(basis["score_components"]["sample_support"], 60.0)
        self.assertEqual(basis["score_components"]["cohort_coverage"], 25.0)
        self.assertEqual(basis["score_components"]["feedback_coverage"], 7.5)
        self.assertFalse(basis["counterfactual_success_probability"])

    def test_proposal_confidence_has_no_feedback_points_without_records(self):
        confidence, basis = service.calculate_proposal_confidence(
            {"records": 0, "cohorts": []},
            [{"scope": "risk_weights", "sample_size": 20}],
            {"passed": False},
            20,
        )

        self.assertEqual(confidence, 30.0)
        self.assertEqual(basis["score_components"]["feedback_coverage"], 0.0)
        self.assertFalse(basis["shadow_safety_passed"])

    def test_cpu_action_order_cannot_be_changed_by_learning(self):
        baseline = agent_policy_service.baseline_policy_configuration()
        summary = {
            "cohorts": [
                {
                    "metric": "cpu", "action_id": "temporarily_pause_high_cpu_lab_task",
                    "attempt": 1, "sample_size": 20, "resolution_rate": 0.30,
                    "service_regression_rate": 0.0, "average_reward": 0.1,
                },
                {
                    "metric": "cpu", "action_id": "terminate_high_cpu_lab_task",
                    "attempt": 2, "sample_size": 20, "resolution_rate": 0.90,
                    "service_regression_rate": 0.0, "average_reward": 0.8,
                },
            ],
            "risk_factors": {},
        }

        candidate, changes = service.propose_policy_configuration(summary, baseline, 20)

        self.assertEqual(
            [entry["action_id"] for entry in candidate["policies"]["cpu"]],
            [
                "terminate_high_cpu_lab_task",
                "terminate_high_cpu_lab_task",
                "force_terminate_high_cpu_lab_task",
            ],
        )
        promotion = next(
            change for change in changes if change["scope"] == "action_ordering"
        )
        self.assertEqual(promotion["old"], "temporarily_pause_high_cpu_lab_task")
        self.assertEqual(promotion["new"], "terminate_high_cpu_lab_task")
        self.assertEqual(promotion["promoted_resolution_rate"], 0.90)

    @patch.object(service.AgentPolicyProposal.objects, "filter")
    def test_existing_pending_proposal_is_reused(self, proposal_filter):
        now = timezone.now()
        pending = SimpleNamespace(
            window_start=now - timedelta(days=7),
            window_end=now,
            evidence={"records": 20, "cohorts": []},
            shadow_evaluation={"passed": True},
        )
        proposal_filter.return_value.order_by.return_value.first.return_value = pending

        result = service.generate_weekly_policy_proposal(now=now)

        self.assertIs(result["proposal"], pending)
        self.assertTrue(result["reused_pending"])
        self.assertFalse(result["proposal_created"])

    def test_rebuilding_configuration_applies_only_unconsumed_changes(self):
        active = agent_policy_service.baseline_policy_configuration()
        active["risk"]["weights"]["active_incident"] = 30
        changes = [{
            "scope": "risk_weights",
            "factor": "recent_deployment",
            "old": 20,
            "new": 25,
            "sample_size": 20,
        }]

        candidate = service._configuration_from_changes(active, changes)

        self.assertEqual(candidate["risk"]["weights"]["recent_deployment"], 25)
        self.assertEqual(candidate["risk"]["weights"]["active_incident"], 30)
