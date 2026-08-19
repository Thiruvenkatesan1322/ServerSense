"""
Unified embedding client for ServerSense AI.

Routes embedding generation through the provider selected by the master mode
switch (config.EMBED_PROVIDER):

    'github' -> GitHub-hosted embedding model (e.g. text-embedding-3-small,
                1536 dims) via the OpenAI-compatible endpoint
    'local'  -> Ollama embedding model (e.g. nomic-embed-text, 768 dims)

Vector size differs between providers, so Qdrant/Chroma collections are always
created with config.EMBEDDING_DIM which follows the active provider.

GitHub Models enforces per-minute rate limits; calls transparently retry with
exponential backoff when throttled so long-running seeding jobs don't crash.
"""
import time
from typing import List

import config

_openai_client = None
_compat_client = None

# Retry policy for rate-limited GitHub embedding calls.
_MAX_RETRIES = 6
_BACKOFF_SCHEDULE = [5, 10, 20, 40, 60, 60]  # seconds per attempt


def _get_openai_client():
    """Lazily build (and cache) the OpenAI-compatible GitHub Models client."""
    global _openai_client
    if _openai_client is None:
        if not config.GITHUB_TOKEN:
            raise ValueError(
                "EMBED_PROVIDER=github but GITHUB_TOKEN is not set. "
                "Add a GitHub PAT (models:read scope) to your .env file."
            )
        from openai import OpenAI
        _openai_client = OpenAI(
            base_url=config.GITHUB_MODELS_ENDPOINT,
            api_key=config.GITHUB_TOKEN,
        )
    return _openai_client


def _get_compat_client():
    """Lazily build (and cache) a client for a self-hosted OpenAI-compatible
    embeddings server (Docker Model Runner / TEI / vLLM / LocalAI)."""
    global _compat_client
    if _compat_client is None:
        from openai import OpenAI
        _compat_client = OpenAI(
            base_url=config.EMBED_OPENAI_BASE_URL,
            api_key=config.EMBED_OPENAI_API_KEY or "not-needed",
        )
    return _compat_client


def _is_rate_limit(exc: Exception) -> bool:
    """Detect a rate-limit / throttling error across openai client versions."""
    name = type(exc).__name__
    if name in ("RateLimitError", "APIStatusError"):
        status = getattr(exc, "status_code", None)
        if status is None or status == 429:
            return True
    return "too many requests" in str(exc).lower() or "rate limit" in str(exc).lower()


def _openai_embed(client, model: str, texts: List[str]) -> List[List[float]]:
    """Call an OpenAI-compatible embeddings endpoint with backoff retry on 429."""
    last_exc = None
    for attempt in range(_MAX_RETRIES):
        try:
            resp = client.embeddings.create(model=model, input=texts)
            ordered = sorted(resp.data, key=lambda d: d.index)
            return [d.embedding for d in ordered]
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if _is_rate_limit(exc) and attempt < _MAX_RETRIES - 1:
                wait = _BACKOFF_SCHEDULE[min(attempt, len(_BACKOFF_SCHEDULE) - 1)]
                print(f"[EMBED] Rate limited; retrying in {wait}s "
                      f"(attempt {attempt + 1}/{_MAX_RETRIES})...")
                time.sleep(wait)
                continue
            raise
    raise last_exc


def get_embeddings(texts: List[str]) -> List[List[float]]:
    """
    Embed a batch of texts with the active provider.

    Returns a list of vectors, one per input text.
    """
    if not texts:
        return []

    if config.EMBED_PROVIDER == "github":
        return _openai_embed(_get_openai_client(), config.GITHUB_EMBED_MODEL, texts)

    if config.EMBED_PROVIDER == "openai_compat":
        return _openai_embed(_get_compat_client(), config.EMBED_OPENAI_MODEL, texts)

    # Local Ollama — embed one at a time (Ollama has no batch endpoint).
    import ollama
    vectors = []
    for text in texts:
        resp = ollama.embeddings(model=config.OLLAMA_EMBED_MODEL, prompt=text)
        vectors.append(resp["embedding"])
    return vectors


def get_embedding(text: str) -> List[float]:
    """Embed a single text and return its vector."""
    return get_embeddings([text])[0]


def embedding_dim() -> int:
    """Vector size for the active embedding provider."""
    return config.EMBEDDING_DIM
