from collections import Counter
from pathlib import Path

from django.test import SimpleTestCase

from nmon_monitor.services.intent_rules_service import (
    CAPABILITY_REGISTRY,
    UNSUPPORTED_INTENT,
)
from testing_scripts.evaluate_chatbot_answers import load_golden_dataset


DATASET = (
    Path(__file__).resolve().parents[2]
    / "testing_scripts"
    / "golden_chatbot_dataset.json"
)


class GoldenChatbotDatasetTests(SimpleTestCase):
    def test_every_capability_has_two_answer_contracts(self):
        dataset, contracts = load_golden_dataset(DATASET)
        coverage = Counter(contract.capability for contract in contracts)
        expected = set(CAPABILITY_REGISTRY) | {UNSUPPORTED_INTENT}

        self.assertEqual(set(coverage), expected)
        self.assertTrue(all(count >= 2 for count in coverage.values()))
        self.assertEqual(dataset["coverage"], dict(sorted(coverage.items())))

    def test_questions_and_expected_answers_are_reviewable(self):
        _dataset, contracts = load_golden_dataset(DATASET)

        self.assertEqual(len(contracts), len({item.name for item in contracts}))
        self.assertEqual(
            len(contracts), len({item.question.casefold() for item in contracts})
        )
        self.assertTrue(all(item.expected_answer for item in contracts))
        self.assertTrue(all(item.intents for item in contracts))