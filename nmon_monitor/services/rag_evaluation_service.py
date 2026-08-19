"""Offline RAGAS evaluation for ServerSense RAG retrieval and answers.

Design notes for this governed system:
- The evaluator LLM reuses the app's configured provider (Groq / GitHub / local
  Ollama) through the OpenAI-compatible endpoint — no separate OpenAI key.
- RAGAS is an OPTIONAL dependency, imported lazily, so this module stays
  importable (and the app/tests keep working) even when ragas is not installed.
- Evaluation is offline / batch (regression + CI). Never score inline per request:
  each metric is an extra LLM call and would throttle live traffic.
- Custom ``metric_guard`` encodes the ServerSense STRICT RULES (no unsupported
  disk/memory claims, no cross-server attribution, no severity inflation).
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable, Dict, List, Optional

import config


class RagasNotInstalled(RuntimeError):
    """Raised when a ragas-backed operation runs without ragas installed."""


# Metric name -> (allowed values, value that counts as a pass, prompt template).
METRIC_PROMPTS: Dict[str, str] = {
    "faithfulness": (
        "You judge whether an answer is grounded in the retrieved evidence.\n"
        "Return 'grounded' only if every factual claim in the answer is supported "
        "by the evidence; otherwise 'ungrounded'.\n\n"
        "Evidence:\n{contexts}\n\nAnswer:\n{response}\n\n"
        "Reply with only 'grounded' or 'ungrounded'."
    ),
    "answer_relevancy": (
        "You judge whether an answer addresses the question.\n\n"
        "Question:\n{question}\n\nAnswer:\n{response}\n\n"
        "Reply with only 'relevant' or 'irrelevant'."
    ),
    "metric_guard": (
        "You enforce ServerSense evidence rules. Return 'violation' if the answer:\n"
        "- claims a disk or memory problem the evidence does not support, or\n"
        "- attributes an incident to a different server than the evidence shows, or\n"
        "- inflates severity beyond the measured values.\n"
        "Otherwise return 'compliant'.\n\n"
        "Evidence:\n{contexts}\n\nAnswer:\n{response}\n\n"
        "Reply with only 'compliant' or 'violation'."
    ),
}
ALLOWED_VALUES: Dict[str, List[str]] = {
    "faithfulness": ["grounded", "ungrounded"],
    "answer_relevancy": ["relevant", "irrelevant"],
    "metric_guard": ["compliant", "violation"],
}
PASS_VALUES: Dict[str, str] = {
    "faithfulness": "grounded",
    "answer_relevancy": "relevant",
    "metric_guard": "compliant",
}


def _build_async_client():
    """Build an OpenAI-compatible async client + model for the active provider."""
    from openai import AsyncOpenAI

    provider = config.LLM_PROVIDER
    if provider == "groq":
        return (
            AsyncOpenAI(base_url=config.GROQ_API_BASE, api_key=config.GROQ_API_KEY),
            config.GROQ_MODEL,
        )
    if provider == "github":
        return (
            AsyncOpenAI(
                base_url=config.GITHUB_MODELS_ENDPOINT, api_key=config.GITHUB_TOKEN
            ),
            config.GITHUB_MODEL,
        )
    return (
        AsyncOpenAI(base_url=f"{config.OLLAMA_BASE_URL}/v1", api_key="ollama"),
        config.OLLAMA_MODEL,
    )


def _evaluator_llm():
    try:
        from ragas.llms import llm_factory
    except ImportError as error:  # pragma: no cover - depends on optional install
        raise RagasNotInstalled(
            "ragas is not installed. Install eval extras: "
            "pip install -r requirements-eval.txt"
        ) from error
    client, model = _build_async_client()
    return llm_factory(model, client=client)


def _default_metrics(metric_names: Optional[List[str]] = None):
    try:
        from ragas.metrics import DiscreteMetric
    except ImportError as error:  # pragma: no cover - depends on optional install
        raise RagasNotInstalled(
            "ragas is not installed. Install eval extras: "
            "pip install -r requirements-eval.txt"
        ) from error
    names = metric_names or list(METRIC_PROMPTS)
    return [
        DiscreteMetric(
            name=name,
            allowed_values=ALLOWED_VALUES[name],
            prompt=METRIC_PROMPTS[name],
        )
        for name in names
    ]


async def _ascore_sample(sample: Dict[str, Any], llm, metrics) -> Dict[str, Any]:
    contexts = "\n".join(sample.get("contexts") or [])
    scores: Dict[str, Any] = {}
    for metric in metrics:
        result = await metric.ascore(
            llm=llm,
            question=sample.get("question", ""),
            contexts=contexts,
            response=sample.get("answer", ""),
        )
        scores[metric.name] = {
            "value": result.value,
            "reason": getattr(result, "reason", None),
        }
    return scores


def ragas_scorer(sample: Dict[str, Any]) -> Dict[str, Any]:
    """Default scorer: score one sample with ragas using the app's provider."""
    llm = _evaluator_llm()
    metrics = _default_metrics()
    return asyncio.run(_ascore_sample(sample, llm, metrics))


def evaluate_dataset(
    samples: List[Dict[str, Any]],
    scorer: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Score every sample. ``scorer`` is injectable so this is testable without ragas."""
    scorer = scorer or ragas_scorer
    return [
        {"id": sample.get("id"), "surface": sample.get("surface"), "scores": scorer(sample)}
        for sample in samples
    ]


def summarize(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate per-metric pass rates across evaluated samples."""
    totals: Dict[str, int] = {}
    passes: Dict[str, int] = {}
    for row in results:
        for metric, score in (row.get("scores") or {}).items():
            totals[metric] = totals.get(metric, 0) + 1
            if score.get("value") == PASS_VALUES.get(metric):
                passes[metric] = passes.get(metric, 0) + 1
    return {
        "samples": len(results),
        "pass_rate": {
            metric: round(passes.get(metric, 0) / totals[metric], 3)
            for metric in totals
        },
        "passed": passes,
        "total": totals,
    }
