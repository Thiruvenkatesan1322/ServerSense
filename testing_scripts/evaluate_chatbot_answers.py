"""Evaluate ServerSense chatbot questions against a versioned golden dataset.

The dataset validates routing, structured intelligence fields, answer relevance,
and forbidden sections. It uses a temporary authenticated user, unique sessions,
and clears per-question cache keys so stale answers cannot hide regressions.

Usage:
    python testing_scripts/evaluate_chatbot_answers.py
    python testing_scripts/evaluate_chatbot_answers.py --validate-dataset
    python testing_scripts/evaluate_chatbot_answers.py --category routing
    python testing_scripts/evaluate_chatbot_answers.py --output temp_exports/chatbot_eval.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "nmon_project.settings")

import django

django.setup()

from django.contrib.auth.models import User
from django.core.cache import cache
from rest_framework.test import APIClient

from nmon_monitor.managed_models import UserProfile
from nmon_monitor.services import intent_rules_service
from nmon_monitor.services.intent_rules_service import CAPABILITY_REGISTRY, UNSUPPORTED_INTENT
from nmon_monitor.views import CHATBOT_CACHE_VERSION


DEFAULT_DATASET = ROOT / "testing_scripts" / "golden_chatbot_dataset.json"
GOLDEN_SCHEMA_VERSION = 1


@dataclass
class Contract:
    name: str
    category: str
    question: str
    intents: tuple[str, ...]
    required_paths: tuple[str, ...] = ()
    forbidden_paths: tuple[str, ...] = ()
    answer_any: tuple[str, ...] = ()
    answer_all: tuple[str, ...] = ()
    forbidden_answer: tuple[str, ...] = ()
    capability: str = ""
    expected_answer: str = ""


def _string_tuple(value: Any, field_name: str, case_name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{case_name}.{field_name} must be a list of strings")
    return tuple(value)


def load_golden_dataset(path: Path) -> tuple[dict[str, Any], list[Contract]]:
    """Load and validate a complete golden chatbot dataset."""
    try:
        dataset = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ValueError(f"Golden dataset not found: {path}") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"Golden dataset is invalid JSON: {error}") from error

    if dataset.get("schema_version") != GOLDEN_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported golden schema version {dataset.get('schema_version')!r}; "
            f"expected {GOLDEN_SCHEMA_VERSION}"
        )
    minimum = dataset.get("minimum_cases_per_capability", 2)
    if not isinstance(minimum, int) or minimum < 2:
        raise ValueError("minimum_cases_per_capability must be an integer >= 2")
    raw_cases = dataset.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise ValueError("Golden dataset must contain a non-empty cases list")

    allowed_capabilities = set(CAPABILITY_REGISTRY) | {UNSUPPORTED_INTENT}
    contracts = []
    names = set()
    questions = set()
    for index, case in enumerate(raw_cases, 1):
        if not isinstance(case, dict):
            raise ValueError(f"cases[{index}] must be an object")
        name = str(case.get("id", "")).strip()
        capability = str(case.get("capability", "")).strip()
        question = str(case.get("question", "")).strip()
        expected_answer = str(case.get("expected_answer", "")).strip()
        if not name or name in names:
            raise ValueError(f"cases[{index}].id must be non-empty and unique: {name!r}")
        if capability not in allowed_capabilities:
            raise ValueError(f"{name}.capability is not registered: {capability!r}")
        if not question or question.casefold() in questions:
            raise ValueError(f"{name}.question must be non-empty and unique")
        if not expected_answer:
            raise ValueError(f"{name}.expected_answer must be non-empty")
        assertions = case.get("assertions") or {}
        if not isinstance(assertions, dict):
            raise ValueError(f"{name}.assertions must be an object")
        intents = _string_tuple(assertions.get("intents"), "assertions.intents", name)
        if not intents:
            raise ValueError(f"{name}.assertions.intents must not be empty")
        if any(intent not in allowed_capabilities for intent in intents):
            raise ValueError(f"{name}.assertions.intents contains an unregistered intent")

        contracts.append(Contract(
            name=name,
            capability=capability,
            category=str(case.get("category") or capability),
            question=question,
            expected_answer=expected_answer,
            intents=intents,
            required_paths=_string_tuple(
                assertions.get("required_paths"), "assertions.required_paths", name
            ),
            forbidden_paths=_string_tuple(
                assertions.get("forbidden_paths"), "assertions.forbidden_paths", name
            ),
            answer_any=_string_tuple(
                assertions.get("answer_any"), "assertions.answer_any", name
            ),
            answer_all=_string_tuple(
                assertions.get("answer_all"), "assertions.answer_all", name
            ),
            forbidden_answer=_string_tuple(
                assertions.get("forbidden_answer"), "assertions.forbidden_answer", name
            ),
        ))
        names.add(name)
        questions.add(question.casefold())

    coverage = Counter(contract.capability for contract in contracts)
    missing = {
        capability: minimum - coverage[capability]
        for capability in sorted(allowed_capabilities)
        if coverage[capability] < minimum
    }
    if missing:
        details = ", ".join(
            f"{capability} needs {count} more" for capability, count in missing.items()
        )
        raise ValueError(f"Golden dataset capability coverage is incomplete: {details}")
    dataset["coverage"] = dict(sorted(coverage.items()))
    return dataset, contracts


def get_path(data: Any, path: str):
    current = data
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


def present(value: Any) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def validate(contract: Contract, response: dict) -> list[str]:
    failures = []
    answer = str(response.get("answer", "")).lower()
    intent = response.get("intent")
    if intent not in contract.intents:
        failures.append(f"intent={intent!r}, expected one of {contract.intents}")
    if response.get("error"):
        failures.append(f"API error: {response.get('error')}")
    for path in contract.required_paths:
        if not present(get_path(response, path)):
            failures.append(f"missing required field: {path}")
    for path in contract.forbidden_paths:
        if present(get_path(response, path)):
            failures.append(f"forbidden field present: {path}")
    if contract.answer_any and not any(term.lower() in answer for term in contract.answer_any):
        failures.append(f"answer lacks any of: {contract.answer_any}")
    for term in contract.answer_all:
        if term.lower() not in answer:
            failures.append(f"answer lacks: {term!r}")
    for term in contract.forbidden_answer:
        if term.lower() in answer:
            failures.append(f"answer contains forbidden text: {term!r}")
    return failures


def clear_question_cache(question: str):
    key = hashlib.md5(question.lower().strip().encode()).hexdigest()
    cache.delete(f"chatbot_response_{key}")
    cache.delete(f"chatbot_response_{CHATBOT_CACHE_VERSION}_{key}")


def run(
    contracts: Sequence[Contract],
    output: Path,
    dataset_path: Path,
    dataset: dict[str, Any],
) -> int:
    user, _ = User.objects.get_or_create(username="chatbot_evaluator")
    user.set_unusable_password()
    user.save(update_fields=["password"])
    profile, _ = UserProfile.objects.get_or_create(user=user)
    profile.approved = True
    profile.role = UserProfile.ROLE_ADMIN
    profile.save(update_fields=["approved", "role"])
    client = APIClient()
    client.force_authenticate(user=user)
    report = {
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "dataset": {
            "path": str(dataset_path),
            "name": dataset.get("name"),
            "schema_version": dataset.get("schema_version"),
        },
        "results": [],
    }
    output.parent.mkdir(parents=True, exist_ok=True)

    def checkpoint():
        report["passed"] = sum(item["passed"] for item in report["results"])
        report["failed"] = len(report["results"]) - report["passed"]
        report["completed"] = len(report["results"])
        report["total"] = len(contracts)
        by_capability = {}
        for capability in sorted({contract.capability for contract in contracts}):
            results = [
                item for item in report["results"]
                if item["capability"] == capability
            ]
            by_capability[capability] = {
                "completed": len(results),
                "total": sum(
                    contract.capability == capability for contract in contracts
                ),
                "passed": sum(item["passed"] for item in results),
                "failed": sum(not item["passed"] for item in results),
            }
        report["by_capability"] = by_capability
        output.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    checkpoint()
    try:
        for index, contract in enumerate(contracts, 1):
            started = time.perf_counter()
            try:
                clear_question_cache(contract.question)
                response = client.post("/api/chatbot/ask/", {
                    "question": contract.question,
                    "session_id": f"eval-{uuid.uuid4().hex}",
                    "request_id": f"eval-request-{uuid.uuid4().hex}",
                }, format="json")
                payload = response.data if hasattr(response, "data") else {}
                failures = [] if response.status_code == 200 else [f"HTTP {response.status_code}"]
                failures.extend(validate(contract, payload))
                status_code = response.status_code
            except Exception as exc:
                payload = {}
                status_code = None
                failures = [f"Unhandled exception: {type(exc).__name__}: {exc}"]
            elapsed = round(time.perf_counter() - started, 3)
            passed = not failures
            print(f"[{index:02d}] {'PASS' if passed else 'FAIL'} {contract.name} ({elapsed}s) intent={payload.get('intent')}")
            for failure in failures:
                print(f"     - {failure}")
            report["results"].append({
                "name": contract.name, "capability": contract.capability,
                "category": contract.category,
                "question": contract.question, "status_code": status_code,
                "intent": payload.get("intent"), "passed": passed,
                "failures": failures, "elapsed_seconds": elapsed,
                "expected_answer": contract.expected_answer,
                "answer": payload.get("answer", ""),
                "metadata_keys": sorted(key for key in payload if key != "answer"),
            })
            checkpoint()
    finally:
        user.delete()
    checkpoint()
    print(f"\nResult: {report['passed']}/{report['total']} passed; {report['failed']} failed")
    print(f"Report: {output}")
    return 1 if report["failed"] else 0


def run_intent_only(contracts: Sequence[Contract], output: Path) -> int:
    """Evaluate LLM semantic intent routing without running answer generation."""
    results = []
    for contract in contracts:
        started = time.perf_counter()
        classification = intent_rules_service.classify_semantic_intent(contract.question)
        passed = classification["intent"] in contract.intents
        results.append({
            "name": contract.name,
            "capability": contract.capability,
            "question": contract.question,
            "expected_intents": list(contract.intents),
            "intent": classification["intent"],
            "confidence": classification["confidence"],
            "source": classification["source"],
            "passed": passed,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        })
        print(
            f"{'PASS' if passed else 'FAIL'} {contract.name}: "
            f"{classification['intent']} "
            f"(confidence={classification['confidence']:.3f})"
        )
    report = {
        "mode": "semantic_intent_only",
        "results": results,
        "passed": sum(item["passed"] for item in results),
        "failed": sum(not item["passed"] for item in results),
        "total": len(results),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nResult: {report['passed']}/{report['total']} intents passed")
    print(f"Report: {output}")
    return 1 if report["failed"] else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset", type=Path, default=DEFAULT_DATASET,
        help="Path to the golden dataset JSON",
    )
    parser.add_argument(
        "--validate-dataset", action="store_true",
        help="Validate schema and capability coverage without calling the API",
    )
    parser.add_argument(
        "--list", action="store_true",
        help="List golden case names and capabilities without calling the API",
    )
    parser.add_argument(
        "--intent-only", action="store_true",
        help="Evaluate LLM semantic intent routing without answer generation",
    )
    parser.add_argument("--category", help="Run one category only")
    parser.add_argument("--name", action="append", help="Run a named contract (repeatable)")
    parser.add_argument("--limit", type=int, help="Limit number of contracts")
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "temp_exports" / "chatbot_evaluation.json",
    )
    args = parser.parse_args()
    try:
        dataset, contracts = load_golden_dataset(args.dataset)
    except ValueError as error:
        parser.error(str(error))

    if args.validate_dataset:
        print(
            f"Golden dataset valid: {len(contracts)} cases, "
            f"{len(dataset['coverage'])} capabilities"
        )
        for capability, count in dataset["coverage"].items():
            print(f"- {capability}: {count}")
        return
    if args.list:
        for contract in contracts:
            print(f"{contract.name}\t{contract.capability}\t{contract.question}")
        return

    contracts = [
        item for item in contracts
        if not args.category or item.category == args.category
    ]
    if args.category and not contracts:
        parser.error(f"No golden cases found for category {args.category!r}")
    if args.name:
        requested = set(args.name)
        unknown = requested - {item.name for item in contracts}
        if unknown:
            parser.error(f"Unknown golden case name(s): {', '.join(sorted(unknown))}")
        contracts = [item for item in contracts if item.name in requested]
    if args.limit:
        contracts = contracts[:args.limit]
    if args.intent_only:
        raise SystemExit(run_intent_only(contracts, args.output))
    raise SystemExit(run(contracts, args.output, args.dataset, dataset))


if __name__ == "__main__":
    main()