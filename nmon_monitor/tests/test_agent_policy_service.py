from datetime import timedelta
from unittest.mock import Mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from nmon_monitor.managed_models import AgentPolicyProposal

from nmon_monitor.services.agent_policy_service import (
    MAX_ATTEMPTS,
    baseline_policy_configuration,
    policy_for,
    policy_learning_context,
    seed_serversense_lab_sops,
    sop_documents,
    validate_policy_configuration,
)


class AgentPolicyServiceTests(SimpleTestCase):
    def test_cpu_proposals_use_os_labels_for_baseline_and_learned_actions(self):
        baseline = baseline_policy_configuration()
        learned = baseline_policy_configuration()
        learned['policies']['cpu'][0] = learned['policies']['cpu'][1].copy()

        for configuration in (baseline, learned):
            for attempt in range(1, MAX_ATTEMPTS + 1):
                with self.subTest(configuration=configuration['version'], attempt=attempt):
                    policy = policy_for('cpu', attempt, configuration)
                    self.assertIn('OS process', policy['description'])
                    self.assertNotIn('root-owned', policy['description'])
                    self.assertNotIn('UID', policy['description'])
                    self.assertNotIn('non-root', policy['description'])
                    self.assertTrue(policy['approval_required'])

    def test_policy_ladders_are_fixed(self):
        self.assertEqual(policy_for("disk", 1)["parameters"]["minimum_age_days"], 90)
        self.assertEqual(policy_for("disk", 3)["parameters"]["minimum_age_days"], 30)
        self.assertEqual(policy_for("memory", 1)["parameters"]["process_memory_threshold_pct"], 20.0)
        self.assertEqual(policy_for("memory", 3)["parameters"]["process_memory_threshold_pct"], 10.0)
        self.assertEqual(
            policy_for("cpu", 1)["action_id"], "temporarily_pause_high_cpu_lab_task"
        )
        self.assertEqual(
            policy_for("cpu", 1)["catalog_document_id"], "cpu_pause_process"
        )
        self.assertEqual(policy_for("cpu", 1)["parameters"]["pause_seconds"], 5)
        self.assertEqual(policy_for("cpu", 2)["action_id"], "terminate_high_cpu_lab_task")
        self.assertEqual(
            policy_for("cpu", 2)["catalog_document_id"], "cpu_kill_process"
        )
        self.assertEqual(policy_for("cpu", 2)["parameters"]["signal"], "SIGTERM")
        self.assertEqual(
            policy_for("cpu", 3)["action_id"], "force_terminate_high_cpu_lab_task"
        )
        self.assertEqual(
            policy_for("cpu", 3)["catalog_document_id"], "cpu_kill_process"
        )
        self.assertEqual(policy_for("cpu", 3)["parameters"]["signal"], "SIGKILL")
        self.assertEqual(policy_for("cpu", 3)["risk"], "high")
        self.assertTrue(policy_for("network", 2)["approval_required"])

    def test_policy_result_cannot_mutate_catalog(self):
        policy = policy_for("disk", 1)
        policy["parameters"]["minimum_age_days"] = 1

        self.assertEqual(policy_for("disk", 1)["parameters"]["minimum_age_days"], 90)

    def test_attempt_four_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "between 1 and 3"):
            policy_for("cpu", MAX_ATTEMPTS + 1)

    def test_learned_cpu_policy_cannot_reorder_actions(self):
        candidate = baseline_policy_configuration()
        candidate["policies"]["cpu"][0], candidate["policies"]["cpu"][1] = (
            candidate["policies"]["cpu"][1],
            candidate["policies"]["cpu"][0],
        )

        with self.assertRaisesRegex(ValueError, "cannot reduce risk"):
            validate_policy_configuration(candidate)

    def test_learned_cpu_policy_allows_sigterm_promotion_only(self):
        candidate = baseline_policy_configuration()
        candidate["policies"]["cpu"][0] = candidate["policies"]["cpu"][1].copy()

        validated = validate_policy_configuration(candidate)

        self.assertEqual(
            [entry["action_id"] for entry in validated["policies"]["cpu"]],
            [
                "terminate_high_cpu_lab_task",
                "terminate_high_cpu_lab_task",
                "force_terminate_high_cpu_lab_task",
            ],
        )

    def test_seed_writes_four_sops_to_both_stores(self):
        vector_db = Mock()
        graph = Mock()

        result = seed_serversense_lab_sops(
            vector_db_factory=Mock(return_value=vector_db),
            graph_factory=Mock(return_value=graph),
        )

        self.assertEqual(len(sop_documents()), 4)
        self.assertEqual(vector_db.store_knowledge.call_count, 4)
        graph.upsert_serversense_lab_sops.assert_called_once()
        graph.close.assert_called_once()
        self.assertEqual(result["policy_levels"], 12)


class AgentPolicyLearningIsolationTests(TestCase):
    def test_pending_proposal_is_visible_but_cannot_change_effective_policy(self):
        user = get_user_model().objects.create_user("pending-policy-reviewer")
        baseline = policy_for("cpu", 1)
        proposed = {
            **baseline_policy_configuration(),
            "version": "pending-learned-policy",
        }
        proposed["policies"]["cpu"][0]["process_cpu_threshold_pct"] = 18.0
        proposal = AgentPolicyProposal.objects.create(
            window_start=timezone.now() - timedelta(days=7),
            window_end=timezone.now(),
            minimum_comparable_runs=20,
            sample_size=24,
            base_policy_version=baseline["policy_version"],
            proposed_policy_version="pending-learned-policy",
            proposed_changes=[{
                "scope": "thresholds_and_durations",
                "metric": "cpu",
                "attempt": 1,
                "parameter": "process_cpu_threshold_pct",
                "old": 20.0,
                "new": 18.0,
            }],
            proposed_configuration=proposed,
            evidence={"cohorts": [{
                "metric": "cpu", "attempt": 1, "sample_size": 24,
            }]},
            shadow_evaluation={"passed": True},
            created_by=user,
        )

        effective = policy_for("cpu", 1)
        context = policy_learning_context("cpu", 1, effective["policy_version"])

        self.assertEqual(effective["parameters"]["process_cpu_threshold_pct"], 20.0)
        self.assertFalse(context["learned_policy_active"])
        self.assertEqual(
            context["pending_proposal"]["proposal_id"], str(proposal.proposal_id)
        )
        self.assertEqual(context["pending_proposal"]["sample_size"], 24)