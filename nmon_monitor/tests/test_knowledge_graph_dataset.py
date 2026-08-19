from django.test import SimpleTestCase

from nmon_monitor.services.knowledge_graph_dataset_service import (
    KnowledgeGraphDatasetBuilder,
)


class KnowledgeGraphDatasetTests(SimpleTestCase):
    def test_core_topology_is_complete_and_has_no_raw_samples(self):
        dataset = KnowledgeGraphDatasetBuilder().build(include_operational=False)
        summary = dataset.validate()

        self.assertEqual(len(dataset.nodes["Team"]), 4)
        self.assertEqual(len(dataset.nodes["Person"]), 8)
        self.assertEqual(len(dataset.nodes["Server"]), 10)
        self.assertEqual(len(dataset.nodes["ServerMetric"]), 40)
        self.assertEqual(len(dataset.nodes["OpsAgent"]), 4)
        self.assertEqual(len(dataset.nodes["BusinessService"]), 2)
        self.assertGreater(summary["relationships"], 100)
        self.assertNotIn("MetricSample", dataset.nodes)
        self.assertEqual(
            sum(item["type"] == "OWNS" for item in dataset.relationships),
            4,
        )
        self.assertFalse(any(
            item["type"] == "OWNERS" for item in dataset.relationships
        ))

    def test_each_server_has_team_workload_agents_and_four_metrics(self):
        dataset = KnowledgeGraphDatasetBuilder().build(include_operational=False)

        for number in range(1, 11):
            hostname = f"prod-server-{number:02d}"
            relationships = [
                item for item in dataset.relationships
                if item["source_id"] == hostname or item["target_id"] == hostname
            ]
            self.assertEqual(sum(item["type"] == "MANAGES" for item in relationships), 1)
            self.assertEqual(sum(item["type"] == "HOSTS" for item in relationships), 1)
            self.assertEqual(sum(item["type"] == "HAS_AGENT" for item in relationships), 3)
            self.assertEqual(sum(item["type"] == "HAS_METRIC" for item in relationships), 4)