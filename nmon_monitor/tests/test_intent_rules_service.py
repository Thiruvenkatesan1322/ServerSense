from django.test import SimpleTestCase

from nmon_monitor.services.intent_rules_service import (
    CAPABILITY_REGISTRY,
    INTENT_TAXONOMY,
    UNSUPPORTED_INTENT,
    build_semantic_intent_messages,
    classify_question_intent,
    classify_semantic_intent,
    detect_high_signal_intent,
    deterministic_parse,
    extract_metric,
    extract_server,
    parse_semantic_intent_response,
    unsupported_capability_answer,
)


class HighSignalIntentRulesTests(SimpleTestCase):
    def test_operational_taxonomy_is_unique_and_complete(self):
        self.assertEqual(len(INTENT_TAXONOMY), len(set(INTENT_TAXONOMY)))
        self.assertEqual(len(INTENT_TAXONOMY), 20)
        self.assertEqual(set(INTENT_TAXONOMY), set(CAPABILITY_REGISTRY))

    def test_semantic_response_accepts_only_registered_confident_labels(self):
        accepted = parse_semantic_intent_response(
            '{"intent":"metric","confidence":0.98}'
        )
        unknown = parse_semantic_intent_response(
            '{"intent":"restart_service","confidence":0.99}'
        )
        low_confidence = parse_semantic_intent_response(
            '{"intent":"metric","confidence":0.30}'
        )
        malformed = parse_semantic_intent_response("metric")

        self.assertTrue(accepted["supported"])
        self.assertEqual(accepted["intent"], "metric")
        for result in (unknown, low_confidence, malformed):
            self.assertFalse(result["supported"])
            self.assertEqual(result["intent"], UNSUPPORTED_INTENT)

    def test_semantic_classifier_uses_llm_closed_world_prompt(self):
        captured = {}

        def fake_chat(**kwargs):
            captured.update(kwargs)
            return {
                "message": {
                    "content": '{"intent":"metric","confidence":0.98}'
                }
            }

        result = classify_semantic_intent(
            "What is the CPU of prod server 7 on June 16?", fake_chat
        )

        self.assertTrue(result["supported"])
        self.assertEqual(result["intent"], "metric")
        self.assertEqual(result["source"], "semantic_llm")
        self.assertEqual(captured["options"]["temperature"], 0.0)
        prompt = build_semantic_intent_messages("question")[0]["content"]
        self.assertIn("closed ServerSense capability list", prompt)
        self.assertIn("direct CPU, memory, disk, or network value", prompt)
        self.assertIn("plot, graph, chart", prompt)
        self.assertIn("spike is happening again", prompt)
        self.assertIn("Exact process/query/log/deployment attribution", prompt)
        self.assertIn("missing Qualys, Control-M, ITM, or SCOM", prompt)

    def test_semantic_classifier_fails_closed_when_llm_is_unavailable(self):
        def unavailable_chat(**_kwargs):
            raise RuntimeError("429 Too Many Requests")

        result = classify_semantic_intent(
            "Could you help me with this?", unavailable_chat
        )

        self.assertFalse(result["supported"])
        self.assertEqual(result["intent"], UNSUPPORTED_INTENT)
        self.assertEqual(result["source"], "semantic_llm_unavailable")
        self.assertIn("not available", unsupported_capability_answer())

    def test_central_classifier_covers_common_question_families(self):
        examples = {
            "Show CPU performance for prod-server-02.": "metric",
            "Compare CPU across all servers.": "comparison",
            "Generate a PDF report for prod-server-04.": "pdf_report",
            "Export memory data for prod-server-04.": "csv_data",
            "What is the health score of prod-server-08?": "health",
            "Show CPU trend for prod-server-03.": "trend",
            "Give recommendations for prod-server-02.": "recommendation",
            "Who owns prod-server-07?": "knowledge_graph",
            "What is the RTO for Payments?": "knowledge_graph",
        }
        for question, expected in examples.items():
            with self.subTest(question=question):
                self.assertEqual(classify_question_intent(question), expected)

    def test_baseline_phrases(self):
        questions = [
            "Is 60% CPU normal for prod-server-02 in the afternoon?",
            "Is 80% memory typical for prod-server-04?",
            "What is the normal range for disk at night on prod-server-09?",
            "Is the CPU spike in the morning for prod-server-06 normal or abnormal?",
        ]
        for question in questions:
            with self.subTest(question=question):
                self.assertEqual(detect_high_signal_intent(question), "baseline")

    def test_root_cause_phrases(self):
        questions = [
            "What is driving CPU pressure on prod-server-02?",
            "What caused the memory spike on prod-server-05?",
            "What is the source of disk wait on prod-server-09?",
            "Did disk pressure lead CPU wait on prod-server-09?",
            "Are CPU and memory increasing together on prod servef 7?",
        ]
        for question in questions:
            with self.subTest(question=question):
                self.assertEqual(detect_high_signal_intent(question), "root_cause")

    def test_forecast_phrases(self):
        questions = [
            "When will prod-server-04 memory reach 90%?",
            "Forecast CPU for prod-server-03.",
            "What is the ETA to memory saturation on prod-server-04?",
        ]
        for question in questions:
            with self.subTest(question=question):
                self.assertEqual(detect_high_signal_intent(question), "forecast")

    def test_recurrence_and_episode_phrases(self):
        self.assertEqual(
            detect_high_signal_intent("Is the afternoon CPU spike happening again?"),
            "recurrence",
        )
        self.assertEqual(
            detect_high_signal_intent("Show incident episodes for prod-server-04."),
            "episodes",
        )
        self.assertEqual(
            classify_question_intent(
                "How often did prod-server-09 have nightly disk spikes?"
            ),
            "recurrence",
        )

    def test_historical_multi_metric_search(self):
        self.assertEqual(
            classify_question_intent(
                "Find stable CPU with increasing memory on prod server 4"
            ),
            "historical_search",
        )

    def test_alert_and_anomaly_phrases(self):
        questions = [
            "Were there unusual network spikes on prod-server-06?",
            "Were there CPU anomalies on prod-server-02 in June?",
            "Are there any alerts for prod-server-04?",
            "Did prod-server-10 experience disk saturation?",
        ]
        for question in questions:
            with self.subTest(question=question):
                self.assertEqual(detect_high_signal_intent(question), "alerts")

    def test_action_language_wins_over_recurrence(self):
        self.assertEqual(
            detect_high_signal_intent(
                "What should I do about recurring CPU spikes on prod-server-02?"
            ),
            "recommendation",
        )

    def test_plain_metric_question_has_no_high_signal_override(self):
        self.assertIsNone(
            detect_high_signal_intent("Show CPU performance for prod-server-02 on June 13.")
        )

    def test_deterministic_entity_extraction(self):
        servers = [f"prod-server-{index:02d}" for index in range(1, 11)]
        self.assertEqual(
            extract_server("What is driving CPU pressure on server 2?", servers),
            "prod-server-02",
        )
        self.assertEqual(extract_metric("When will server 4 memory reach 90%?"), "memory")
        self.assertEqual(
            deterministic_parse("When will prod-server-04 memory reach 90%?", servers),
            ("prod-server-04", "memory", "forecast"),
        )
        self.assertEqual(
            extract_server("Are CPU and memory increasing together on prod servef 7?", servers),
            "prod-server-07",
        )
        self.assertEqual(
            extract_server(
                "Show all metric trends for prod sever5 from Jun 1 to Jun 9.",
                servers,
            ),
            "prod-server-05",
        )

    def test_all_server_comparison_extraction(self):
        servers = ["prod-server-01", "prod-server-02"]
        self.assertEqual(extract_server("Compare CPU across all servers", servers), "comparison")
