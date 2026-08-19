"""Run the offline RAGAS evaluation over the golden dataset.

Usage:
    python manage.py evaluate_rag
    python manage.py evaluate_rag --dataset path/to/set.json

Requires the eval extras (pip install -r requirements-eval.txt). The evaluator
LLM reuses the app's configured provider (Groq / GitHub / local).
"""
import json
import os

from django.core.management.base import BaseCommand

from nmon_monitor.services import rag_evaluation_service as rag_eval

_DEFAULT_DATASET = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "eval", "rag_golden.json"
)


class Command(BaseCommand):
    help = "Evaluate ServerSense RAG retrieval/answers with RAGAS over a golden set."

    def add_arguments(self, parser):
        parser.add_argument("--dataset", default=_DEFAULT_DATASET)

    def handle(self, *args, **options):
        dataset_path = options["dataset"]
        try:
            with open(dataset_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except OSError as error:
            self.stderr.write(f"Cannot read dataset: {error}")
            return
        samples = data.get("samples") if isinstance(data, dict) else data
        if not samples:
            self.stderr.write("Dataset has no samples.")
            return

        try:
            results = rag_eval.evaluate_dataset(samples)
        except rag_eval.RagasNotInstalled as error:
            self.stderr.write(str(error))
            return

        summary = rag_eval.summarize(results)
        self.stdout.write(f"Evaluated {summary['samples']} sample(s).")
        for metric, rate in summary["pass_rate"].items():
            self.stdout.write(
                f"  {metric}: {rate:.0%} pass "
                f"({summary['passed'].get(metric, 0)}/{summary['total'][metric]})"
            )
        for row in results:
            flagged = [
                metric for metric, score in (row["scores"] or {}).items()
                if score.get("value") != rag_eval.PASS_VALUES.get(metric)
            ]
            if flagged:
                self.stdout.write(f"  FLAG {row['id']}: {', '.join(flagged)}")
