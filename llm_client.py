"""
Unified chat-LLM client for ServerSense AI.

Routes every chat completion through the provider selected by the master mode
switch (config.LLM_PROVIDER):

    'github' -> GitHub-hosted models via the OpenAI-compatible endpoint
    'groq'   -> Groq-hosted models via the OpenAI-compatible endpoint
    'local'  -> Ollama running on the local machine

The return shape mirrors the Ollama response dict:

    {'message': {'content': '...'}}

so existing call sites that read ``resp['message']['content']`` keep working
after swapping ``ollama.chat(...)`` for ``llm_client.chat(...)``.
"""
import time
from typing import Dict, List, Optional

import config

_openai_client = None
_groq_client = None


class LLMModelUnavailableError(RuntimeError):
    pass


def _is_rate_limit(error: Exception) -> bool:
    status = getattr(error, "status_code", None)
    text = str(error).lower()
    return (
        status == 429
        or type(error).__name__ == "RateLimitError"
        or "too many requests" in text
        or "rate limit" in text
    )


def _is_model_not_found(error: Exception) -> bool:
    status = getattr(error, "status_code", None)
    body = getattr(error, "body", None) or {}
    code = body.get("code") if isinstance(body, dict) else None
    text = str(error).lower()
    return status == 404 and (
        code == "model_not_found"
        or "model_not_found" in text
        or "does not exist or you do not have access" in text
    )


def _retry_after_seconds(error: Exception, retry_number: int) -> float:
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None) or getattr(error, "headers", None) or {}
    retry_after = headers.get("retry-after") or headers.get("Retry-After")
    retry_after_ms = headers.get("retry-after-ms") or headers.get("Retry-After-Ms")
    try:
        if retry_after_ms is not None:
            delay = float(retry_after_ms) / 1000
        elif retry_after is not None:
            delay = float(retry_after)
        else:
            raise ValueError
    except (TypeError, ValueError):
        delay = config.LLM_RATE_LIMIT_BACKOFF_SECONDS * (2 ** retry_number)
    return max(0.0, min(delay, config.LLM_RATE_LIMIT_MAX_WAIT_SECONDS))


def _get_openai_client():
    """Lazily build (and cache) the OpenAI-compatible GitHub Models client."""
    global _openai_client
    if _openai_client is None:
        if not config.GITHUB_TOKEN:
            raise ValueError(
                "LLM_PROVIDER=github but GITHUB_TOKEN is not set. "
                "Add a GitHub PAT (models:read scope) to your .env file."
            )
        from openai import OpenAI
        _openai_client = OpenAI(
            base_url=config.GITHUB_MODELS_ENDPOINT,
            api_key=config.GITHUB_TOKEN,
        )
    return _openai_client


def _get_groq_client():
    """Lazily build and cache the OpenAI-compatible Groq client."""
    global _groq_client
    if _groq_client is None:
        if not config.GROQ_API_KEY:
            raise ValueError(
                "LLM_PROVIDER=groq but GROQ_API_KEY is not set. "
                "Add a Groq API key to your .env file."
            )
        from openai import OpenAI
        _groq_client = OpenAI(
            base_url=config.GROQ_API_BASE,
            api_key=config.GROQ_API_KEY,
        )
    return _groq_client


def chat(
    messages: List[Dict],
    model: Optional[str] = None,
    options: Optional[Dict] = None,
) -> Dict:
    """
    Run a chat completion using the active provider.

    Args:
        messages: List of ``{'role': ..., 'content': ...}`` dicts.
        model: Optional model override. Cloud providers use their configured
            model; local mode defaults to config.OLLAMA_MODEL.
        options: Ollama-style options. ``temperature`` and ``num_predict``
            (mapped to ``max_tokens``) are honoured by cloud providers.

    Returns:
        ``{'message': {'content': str}}``
    """
    options = options or {}

    if config.LLM_PROVIDER in {"github", "groq"}:
        if config.LLM_PROVIDER == "github":
            client = _get_openai_client()
            cloud_model = config.GITHUB_MODEL
        else:
            client = _get_groq_client()
            cloud_model = config.GROQ_MODEL
        kwargs: Dict = {}
        if "temperature" in options:
            kwargs["temperature"] = options["temperature"]
        max_tokens = options.get("num_predict") or options.get("max_tokens")
        if max_tokens and max_tokens > 0:
            kwargs["max_tokens"] = max_tokens
        for retry_number in range(config.LLM_RATE_LIMIT_MAX_RETRIES + 1):
            try:
                resp = client.chat.completions.create(
                    model=cloud_model,
                    messages=messages,
                    **kwargs,
                )
                break
            except Exception as error:
                if _is_model_not_found(error):
                    raise LLMModelUnavailableError(
                        f"Configured {config.LLM_PROVIDER} model {cloud_model!r} "
                        "is unavailable or not accessible. Update the provider model "
                        "configuration to an ID returned by its models endpoint."
                    ) from error
                if (
                    not _is_rate_limit(error)
                    or retry_number >= config.LLM_RATE_LIMIT_MAX_RETRIES
                ):
                    raise
                wait = _retry_after_seconds(error, retry_number)
                print(
                    f"[LLM] Rate limited; retrying the same request in {wait:g}s "
                    f"({retry_number + 1}/{config.LLM_RATE_LIMIT_MAX_RETRIES})..."
                )
                time.sleep(wait)
        content = resp.choices[0].message.content or ""
        return {"message": {"content": content}}

    if config.LLM_PROVIDER == "local":
        import ollama
        return ollama.chat(
            model=model or config.OLLAMA_MODEL,
            messages=messages,
            options=options,
        )

    raise ValueError(
        f"Unsupported LLM_PROVIDER={config.LLM_PROVIDER!r}; "
        "use 'github', 'groq', or 'local'."
    )
