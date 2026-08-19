import json

from django.test import SimpleTestCase

from nmon_monitor.management.commands.evaluate_rag import _DEFAULT_DATASET
from nmon_monitor.services import rag_evaluation_service as rag_eval


def _fake_scorer(sample):
    return sample["mock_scores"]


class RagEvaluationServiceTests(SimpleTestCase):
    def test_metric_constants_are_consistent(self):
        self.assertEqual(set(rag_eval.METRIC_PROMPTS), set(rag_eval.ALLOWED_VALUES))
        self.assertEqual(set(rag_eval.METRIC_PROMPTS), set(rag_eval.PASS_VALUES))
        for name, allowed in rag_eval.ALLOWED_VALUES.items():
            self.assertIn(rag_eval.PASS_VALUES[name], allowed)

    def test_evaluate_dataset_uses_injected_scorer(self):
        samples = [
            {"id": "a", "surface": "x", "mock_scores": {
                "faithfulness": {"value": "grounded"},
                "metric_guard": {"value": "compliant"},
            }},
            {"id": "b", "surface": "y", "mock_scores": {
                "faithfulness": {"value": "ungrounded"},
                "metric_guard": {"value": "violation"},
            }},
        ]
        results = rag_eval.evaluate_dataset(samples, scorer=_fake_scorer)
        self.assertEqual([row["id"] for row in results], ["a", "b"])
        summary = rag_eval.summarize(results)
        self.assertEqual(summary["samples"], 2)
        self.assertEqual(summary["pass_rate"]["faithfulness"], 0.5)
        self.assertEqual(summary["pass_rate"]["metric_guard"], 0.5)

    def test_summarize_all_pass(self):
        results = [
            {"id": "a", "scores": {"faithfulness": {"value": "grounded"}}},
            {"id": "b", "scores": {"faithfulness": {"value": "grounded"}}},
        ]
        self.assertEqual(rag_eval.summarize(results)["pass_rate"]["faithfulness"], 1.0)

    def test_golden_dataset_is_well_formed(self):
        with open(_DEFAULT_DATASET, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        samples = data["samples"]
        self.assertTrue(samples)
        for sample in samples:
            for key in ("id", "surface", "question", "contexts", "answer"):
                self.assertIn(key, sample)
            self.assertIsInstance(sample["contexts"], list)

    def test_ragas_scorer_raises_clear_error_when_not_installed(self):
        try:
            import ragas  # noqa: F401
        except ImportError:
            with self.assertRaises(rag_eval.RagasNotInstalled):
                rag_eval.ragas_scorer({"question": "q", "contexts": [], "answer": "a"})
        else:
            self.skipTest("ragas is installed; not-installed guard path not exercised")
