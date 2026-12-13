"""The only module that talks to an LLM: Gemini primary, Groq fallback, validated JSON."""

import base64
import hashlib
import json
import time
from collections.abc import Callable
from typing import TypeVar

import groq
from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

from claimshield import audit, db
from claimshield.config import get_settings
from claimshield.privacy import scrub_identifiers

T = TypeVar("T", bound=BaseModel)

RETRIES = 2
BACKOFF_SECONDS = (1, 4)
TIMEOUT_SECONDS = 45
COOLDOWN_SECONDS = 60  # after a failure, try this model last for a while

_cooldown_until: dict[str, float] = {}


class LLMError(RuntimeError):
    """No provider returned a usable answer. The message is safe to show in the UI."""


def _call_gemini(model: str, prompt: str, schema: dict, images: list[bytes]) -> str:
    client = genai.Client(
        api_key=get_settings().gemini_api_key,
        # attempts=1 turns off the SDK's hidden retries; retrying is handled below.
        http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)),
    )
    parts = [{"type": "text", "text": prompt}]
    parts += [
        {"type": "image", "data": base64.b64encode(img).decode(), "mime_type": "image/jpeg"}
        for img in images
    ]
    result = client.interactions.create(
        model=model,
        input=parts,
        store=False,
        response_format={"type": "text", "mime_type": "application/json", "schema": schema},
        generation_config={"thinking_level": "low"},
        timeout=TIMEOUT_SECONDS,
    )
    return result.output_text or ""


def _call_groq(model: str, prompt: str, schema: dict, images: list[bytes]) -> str:
    client = groq.Groq(
        api_key=get_settings().groq_api_key, max_retries=0, timeout=TIMEOUT_SECONDS
    )
    options = {"reasoning_effort": "low"} if "gpt-oss" in model else {}
    result = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        response_format={
            "type": "json_schema",
            "json_schema": {"name": "response", "strict": False, "schema": schema},
        },
        **options,
    )
    return result.choices[0].message.content or ""


def _is_retryable(error: Exception) -> bool:
    """Retry rate limits, server errors and bad JSON. Timeouts go straight to the fallback."""
    if isinstance(error, ValidationError):
        return True
    status = getattr(error, "status_code", None)
    return status == 429 or (isinstance(status, int) and status >= 500) or (
        "json_validate_failed" in str(error)
    )


def _describe(error: Exception) -> str:
    """Short error label without model output or request content."""
    status = getattr(error, "status_code", None)
    return f"{type(error).__name__} ({status})" if status else type(error).__name__


def generate_json(
    prompt: str,
    schema: type[T],
    images: list[bytes] | None = None,
    *,
    purpose: str,
    claim_id: int | None = None,
) -> T:
    """Return a validated `schema` object. `images` are JPEG bytes (Gemini only).

    Raises LLMError when every provider fails. Every attempt is written to the audit log.
    """
    images = images or []
    prompt = scrub_identifiers(prompt)
    settings = get_settings()
    providers: list[tuple[str, str, Callable[..., str]]] = []
    gemini_model = settings.gemini_vision_model if images else settings.gemini_model
    if settings.gemini_api_key and gemini_model:
        providers.append(("gemini", gemini_model, _call_gemini))
    if settings.groq_api_key and settings.groq_model and not images:
        providers.append(("groq", settings.groq_model, _call_groq))
    if not providers:
        raise LLMError("No AI provider is configured. Check the API keys and model names.")

    json_schema = schema.model_json_schema()
    digest = hashlib.sha256(prompt.encode("utf-8"))
    digest.update(json.dumps(json_schema, sort_keys=True).encode("utf-8"))
    for img in images:
        digest.update(hashlib.sha256(img).digest())
    input_sha = digest.hexdigest()

    def cache_key(model: str) -> str:
        return hashlib.sha256(f"{input_sha}:{model}".encode()).hexdigest()

    def log(provider: str, model: str, output: str, started: float, cached: bool = False) -> None:
        audit.log_event(
            purpose, claim_id=claim_id, provider=provider, model=model, input_sha256=input_sha,
            output_json=output, latency_ms=round((time.monotonic() - started) * 1000),
            fallback_used=provider != providers[0][0], cached=cached,
        )

    def loggable(text: str) -> str:
        # Image transcripts are not masked yet, so record only their size.
        return json.dumps({"chars": len(text)}) if images else text

    for provider, model, _ in providers:
        started = time.monotonic()
        if (hit := db.cache_get(cache_key(model))) is not None:
            log(provider, model, loggable(hit), started, cached=True)
            return schema.model_validate_json(hit)

    failures = []
    # Try providers that failed recently last, but never skip them: they may have recovered.
    now = time.monotonic()
    for provider, model, call in sorted(providers, key=lambda p: now < _cooldown_until.get(p[1], 0)):
        for attempt in range(RETRIES + 1):
            started = time.monotonic()
            try:
                text = call(model, prompt, json_schema, images)
                result = schema.model_validate_json(text)
            except Exception as error:  # any provider failure must reach the fallback
                reason = _describe(error)
                log(provider, model, json.dumps({"error": reason}), started)
                if attempt < RETRIES and _is_retryable(error):
                    time.sleep(BACKOFF_SECONDS[attempt])
                    continue
                failures.append(f"{provider}: {reason}")
                if not isinstance(error, ValidationError):
                    _cooldown_until[model] = time.monotonic() + COOLDOWN_SECONDS
                break
            _cooldown_until.pop(model, None)
            log(provider, model, loggable(text), started)
            db.cache_put(cache_key(model), text)
            return result
    raise LLMError("AI service unavailable. " + "; ".join(failures))
