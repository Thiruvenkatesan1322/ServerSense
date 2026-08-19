from unittest.mock import Mock

from django.test import SimpleTestCase

from nmon_monitor.services.agent_policy_service import (
    MAX_ATTEMPTS,
    policy_for,
    seed_serversense_lab_sops,
    sop_documents,
)


class AgentPolicyServiceTests(SimpleTestCase):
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