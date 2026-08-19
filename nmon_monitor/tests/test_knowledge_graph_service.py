from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase
from openpyxl import load_workbook

from nmon_monitor.services.knowledge_graph_dataset_service import (
    KnowledgeGraphDatasetBuilder,
)
from nmon_monitor.services.knowledge_graph_service import (
    KnowledgeGraphQuestionService,
    Neo4jKnowledgeGraphService,
    _safe_token,
    export_dataset_to_excel,
)


class KnowledgeGraphServiceTests(SimpleTestCase):
    class FakeGraph:
        def __init__(self, rows):
            self.rows = rows
            self.query = None
            self.parameters = None

        def run_read(self, query, **parameters):
            self.query = query
            self.parameters = parameters
            return self.rows

    def test_ownership_question_uses_server_scoped_read_query(self):
        graph = self.FakeGraph([{
            "team": "Database Team",
            "servers": ["prod-server-07", "prod-server-08"],
            "owners": ["Database Team Owner"],
            "admins": ["Database Team Admin"],
        }])

        result = KnowledgeGraphQuestionService(graph).answer(
            "Who owns prod server 7?"
        )

        self.assertEqual(result["query_type"], "ownership")
        self.assertEqual(result["entities"]["server"], "prod-server-07")
        self.assertIn("Database Team", result["answer"])
        self.assertIn("placeholders", result["answer"])
        self.assertEqual(result["evidence"][0]["source"], "neo4j")
        self.assertIn("MATCH", graph.query)

    def test_business_impact_question_formats_dependency_result(self):
        graph = self.FakeGraph([{
            "server": "prod-server-07",
            "failed_workload": "Payment Database",
            "affected_workloads": ["Payment Fraud AI", "Payment API"],
            "business_services": ["Payments"],
            "customer_impacts": ["Customers may be unable to complete payments."],
        }])

        result = KnowledgeGraphQuestionService(graph).answer(
            "What is the business impact if prod-server-07 fails?"
        )

        self.assertEqual(result["query_type"], "impact")
        self.assertIn("Payments", result["answer"])
        self.assertIn("Customers may be unable", result["answer"])

    def test_no_missing_agent_is_reported_as_complete_coverage(self):
        result = KnowledgeGraphQuestionService(self.FakeGraph([])).answer(
            "Which servers are missing Qualys?"
        )

        self.assertEqual(result["query_type"], "missing_agent")
        self.assertIn("No servers are missing Qualys", result["answer"])
        self.assertIn("all mapped servers", result["answer"])

    def test_correlation_answer_names_the_measure(self):
        graph = self.FakeGraph([{
            "server": "prod-server-01",
            "metric_a": "cpu",
            "metric_b": "disk",
            "correlation": 0.91,
            "strength": "very strong",
            "lead": None,
            "lead_hours": 0,
        }])

        result = KnowledgeGraphQuestionService(graph).answer(
            "Which metric correlations affect Payments?"
        )

        self.assertIn("correlation r=0.91", result["answer"])

    def test_excel_contains_every_node_label_and_relationships(self):
        dataset = KnowledgeGraphDatasetBuilder().build(include_operational=False)
        with TemporaryDirectory() as directory:
            path = export_dataset_to_excel(
                dataset, Path(directory) / "knowledge_graph.xlsx"
            )
            workbook = load_workbook(path, read_only=True)
            try:
                self.assertIn("Overview", workbook.sheetnames)
                self.assertIn("Server", workbook.sheetnames)
                self.assertIn("ServerMetric", workbook.sheetnames)
                self.assertIn("Relationships", workbook.sheetnames)
                self.assertEqual(
                    workbook["Server"].max_row - 1,
                    len(dataset.nodes["Server"]),
                )
                self.assertEqual(
                    workbook["Relationships"].max_row - 1,
                    len(dataset.relationships),
                )
            finally:
                workbook.close()

    def test_cypher_tokens_are_restricted(self):
        self.assertEqual(_safe_token("CORRELATED_WITH"), "CORRELATED_WITH")
        with self.assertRaises(ValueError):
            _safe_token("Server`) MATCH (n) DETACH DELETE n //")

    def test_arbitrary_read_query_is_rejected(self):
        service = object.__new__(Neo4jKnowledgeGraphService)
        with self.assertRaisesRegex(ValueError, "approved read template"):
            service.run_read("MATCH (n) DETACH DELETE n")

    def test_server_entity_is_limited_to_seeded_fleet(self):
        self.assertEqual(
            KnowledgeGraphQuestionService._server("server 10"),
            "prod-server-10",
        )
        self.assertIsNone(KnowledgeGraphQuestionService._server("server 99"))