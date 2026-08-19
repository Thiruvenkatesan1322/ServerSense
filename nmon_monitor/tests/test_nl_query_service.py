from django.test import SimpleTestCase

from nmon_monitor.services import nl_query_service


class DeterministicNLQuerySpecTests(SimpleTestCase):
    def setUp(self):
        self.hosts = ["prod-server-02", "prod-server-04"]

    def test_average_cpu_for_one_server(self):
        spec = nl_query_service._deterministic_spec(
            "average CPU for prod-server-02", self.hosts
        )

        self.assertEqual(spec["table"], "cpu_analytics")
        self.assertEqual(spec["metric"], "cpu")
        self.assertEqual(spec["aggregate"], "avg")
        self.assertEqual(spec["hostname"], "prod-server-02")
        self.assertFalse(spec["group_by_host"])

    def test_count_memory_pressure_events(self):
        spec = nl_query_service._deterministic_spec(
            "count memory pressure events for prod-server-04", self.hosts
        )

        self.assertEqual(spec["table"], "memory_analytics")
        self.assertEqual(spec["metric"], "memory_pressure_events")
        self.assertEqual(spec["aggregate"], "count")
        self.assertEqual(spec["hostname"], "prod-server-04")

    def test_unstructured_question_uses_semantic_fallback(self):
        self.assertIsNone(
            nl_query_service._deterministic_spec(
                "show an operational summary", self.hosts
            )
        )