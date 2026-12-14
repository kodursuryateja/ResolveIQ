"""Gemini client with budget accounting, bounded retries and honest failure.

The LLM is used only where genuine language reasoning is required.  Everything
deterministic (permissions, state transitions, citation checks, metrics) is
ordinary code.
"""

from __future__ import annotations

import json
import logging
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from ..config import settings

logger = logging.getLogger("resolveiq.llm")

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """Base class for model failures (message is safe to show to users)."""


class LLMNotConfigured(LLMError):
    pass


class LLMBudgetExceeded(LLMError):
    pass


class LLMUnavailable(LLMError):
    pass


class LLMInvalidOutput(LLMError):
    pass


@dataclass
class LLMStats:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    failures: int = 0
    models_used: set[str] = field(default_factory=set)
    total_latency_ms: int = 0
    last_error: str | None = None

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def snapshot(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "failures": self.failures,
            "models": sorted(self.models_used),
            "latency_ms": self.total_latency_ms,
            "last_error": self.last_error,
        }


_RETRYABLE_HINTS = (
    "429",
    "rate limit",
    "resource_exhausted",
    "quota",
    "500",
    "502",
    "503",
    "504",
    "deadline",
    "timeout",
    "temporarily",
    "unavailable",
    "internal",
)


def _is_retryable(exc: Exception) -> bool:
    text = f"{exc.__class__.__name__}: {exc}".lower()
    return any(h in text for h in _RETRYABLE_HINTS)


_RETRY_DELAY_RE = re.compile(
    r"(?:retry in\s*|retrydelay['\"]?\s*[:=]\s*['\"]?)([\d.]+)\s*s", re.IGNORECASE
)


def _suggested_delay(exc: Exception) -> float | None:
    """Extract the provider's suggested retry delay when it supplies one."""
    match = _RETRY_DELAY_RE.search(str(exc))
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:  # pragma: no cover - defensive
        return None


def _is_rate_limited(exc: Exception) -> bool:
    text = f"{exc.__class__.__name__}: {exc}".lower()
    return "429" in text or "resource_exhausted" in text or "quota" in text


_DEADLINE_HINTS = ("504", "deadline", "timeout", "timed out")


def _is_deadline_error(exc: Exception) -> bool:
    """True when the provider gave up on its own deadline.

    A 504/``DEADLINE_EXCEEDED`` means the model never answered within the
    request deadline. Retrying the same model repeats that full wait, which is
    what made investigations appear to hang; treat it as terminal for this
    model and fail over to the fallback immediately.
    """
    if _is_rate_limited(exc) or isinstance(exc, (ValidationError, LLMInvalidOutput)):
        return False
    text = f"{exc.__class__.__name__}: {exc}".lower()
    return any(hint in text for hint in _DEADLINE_HINTS)


def _user_facing(exc: Exception) -> str:
    text = str(exc)
    lowered = text.lower()
    if "api key" in lowered or "permission" in lowered or "401" in lowered or "403" in lowered:
        return "Gemini rejected the API key or the key lacks access to the configured model."
    if "quota" in lowered or "resource_exhausted" in lowered or "429" in lowered:
        return "Gemini quota exhausted or rate limited for this project."
    if "not found" in lowered or "404" in lowered:
        return "The configured Gemini model is not available for this API key."
    if "timeout" in lowered or "deadline" in lowered:
        return "Gemini request timed out."
    return "Gemini request failed: " + text[:220]


# Process-wide model cooldowns. A free-tier daily quota reports a retry delay
# measured in hours; retrying the same model for every agent would add minutes
# to an investigation for no benefit. When a model is known to be exhausted the
# client goes straight to the fallback instead.
_MODEL_DISABLED_UNTIL: dict[str, float] = {}
_COOLDOWN_MIN_SECONDS = 60.0
_COOLDOWN_MAX_SECONDS = 6 * 60 * 60


def _model_available(model: str) -> bool:
    until = _MODEL_DISABLED_UNTIL.get(model)
    if until is None:
        return True
    if until <= time.monotonic():
        _MODEL_DISABLED_UNTIL.pop(model, None)
        return True
    return False


def _disable_model(model: str, seconds: float, exc: Exception, *, reason: str = "quota") -> None:
    cooldown = min(max(seconds, _COOLDOWN_MIN_SECONDS), _COOLDOWN_MAX_SECONDS)
    until = time.monotonic() + cooldown
    _MODEL_DISABLED_UNTIL[model] = max(until, _MODEL_DISABLED_UNTIL.get(model, 0.0))
    logger.warning(
        "skipping %s for %.0fs after a terminal %s response: %s",
        model,
        cooldown,
        reason,
        _user_facing(exc),
    )


def reset_model_cooldowns() -> None:
    """Clear process-wide model cooldowns (used by tests and by operators)."""
    _MODEL_DISABLED_UNTIL.clear()


def _quota_cooldown(exc: Exception) -> float | None:
    """Return a cooldown when retrying this model cannot succeed soon.

    Daily quotas and multi-minute retry hints are terminal for the current run:
    every further attempt adds latency before the configured fallback is tried.
    Per-minute rate limits (small retry hints) still receive normal backoff.
    """
    if not _is_rate_limited(exc):
        return None
    text = str(exc).lower()
    daily = "per day" in text or "perday" in text or "daily" in text
    suggested = _suggested_delay(exc)
    if daily:
        return suggested if suggested is not None else _COOLDOWN_MIN_SECONDS
    if suggested is not None and suggested > settings.llm_retry_max_sleep_seconds:
        return suggested
    return None


class LLMClient:
    """One instance per investigation so budget accounting is exact."""

    def __init__(
        self,
        *,
        max_calls: int | None = None,
        token_budget: int | None = None,
        model: str | None = None,
    ) -> None:
        self.api_key = settings.gemini_api_key.strip()
        self.model = model or settings.llm_model
        self.max_calls = max_calls or settings.llm_max_calls_per_investigation
        self.token_budget = token_budget or settings.llm_token_budget_per_investigation
        self.stats = LLMStats()
        self._client = None
        self._last_call_at = 0.0
        self._min_interval = max(0.0, settings.llm_min_interval_seconds)

    def _pace(self) -> None:
        """Space calls out when the project is on a low requests-per-minute tier.

        The interval starts at the configured value (zero by default).  Once a
        429 is observed it is raised for the rest of the investigation so the
        workflow stops hammering the provider and a live run can still finish.
        """
        if self._min_interval <= 0:
            return
        wait = self._min_interval - (time.monotonic() - self._last_call_at)
        if wait > 0:
            time.sleep(wait)

    def _note_rate_limit(self) -> None:
        interval = max(0.0, settings.llm_rate_limit_interval_seconds)
        if interval > self._min_interval:
            self._min_interval = interval
            logger.warning("rate limited; spacing Gemini calls %.1fs apart", interval)

    # ------------------------------------------------------------------ #
    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _ensure_client(self):
        if self._client is not None:
            return self._client
        if not self.configured:
            raise LLMNotConfigured(
                "GEMINI_API_KEY is not configured on the server. "
                "Add it to backend/.env and restart the API."
            )
        from google import genai  # imported lazily so the app boots without the SDK

        self._client = genai.Client(api_key=self.api_key)
        return self._client

    def _guard_budget(self) -> None:
        if self.stats.calls >= self.max_calls:
            raise LLMBudgetExceeded(
                f"Model call budget reached ({self.max_calls} calls for this investigation). "
                "The workflow stopped instead of looping."
            )
        if self.stats.total_tokens >= self.token_budget:
            raise LLMBudgetExceeded(
                f"Token budget reached ({self.token_budget} tokens). "
                "The workflow stopped to prevent uncontrolled model spending."
            )

    # ------------------------------------------------------------------ #
    def generate_json(
        self,
        *,
        system: str,
        prompt: str,
        schema: type[T],
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> T:
        """Structured generation validated against ``schema``."""
        self._guard_budget()
        from google import genai  # noqa: F401
        from google.genai import types

        client = self._ensure_client()
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_schema=schema,
            temperature=settings.llm_temperature if temperature is None else temperature,
            max_output_tokens=max_output_tokens or settings.llm_max_output_tokens,
            # Without an explicit deadline a stalled provider call can hang the
            # worker thread indefinitely; the workflow must fail fast instead.
            http_options=types.HttpOptions(timeout=int(settings.llm_timeout_seconds * 1000)),
        )

        # A retired, exhausted or saturated primary model must not silently
        # downgrade the whole investigation to deterministic reasoning: try the
        # configured fallback model before giving up.  The call budget is shared.
        models = [self.model]
        fallback = (settings.llm_fallback_model or "").strip()
        if fallback and fallback != self.model:
            models.append(fallback)
        # Skip models that recently reported a long quota block. Without this,
        # every agent pays the retry delays again before reaching the fallback.
        candidates = [name for name in models if _model_available(name)]
        if not candidates:
            raise LLMUnavailable(
                "Gemini quota is exhausted for every configured model. "
                "Retrying immediately would only delay the workflow."
            )
        if len(candidates) != len(models):
            logger.warning(
                "using %s; skipping model(s) still under a cooldown",
                ", ".join(candidates),
            )

        last_exc: Exception | None = None
        last_error: str | None = None
        for model_index, model_name in enumerate(candidates):
            attempts = settings.llm_max_retries + 1
            for attempt in range(1, attempts + 1):
                self._pace()
                started = time.perf_counter()
                self._last_call_at = time.monotonic()
                try:
                    self.stats.calls += 1
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=config,
                    )
                    elapsed = int((time.perf_counter() - started) * 1000)
                    self.stats.total_latency_ms += elapsed
                    self.stats.models_used.add(model_name)
                    if model_name != self.model:
                        logger.warning("served model call with fallback model %s", model_name)
                    usage = getattr(response, "usage_metadata", None)
                    if usage is not None:
                        self.stats.prompt_tokens += int(getattr(usage, "prompt_token_count", 0) or 0)
                        self.stats.completion_tokens += int(
                            getattr(usage, "candidates_token_count", 0) or 0
                        )
                    return self._parse(response, schema)
                except (LLMNotConfigured, LLMBudgetExceeded):
                    raise
                except (ValidationError, LLMInvalidOutput) as exc:
                    last_exc = exc
                    last_error = "The model repeatedly returned an invalid structured response."
                    self.stats.failures += 1
                    self.stats.last_error = str(exc)[:300]
                    logger.warning(
                        "invalid structured output from %s (attempt %s/%s): %s",
                        model_name, attempt, attempts, exc,
                    )
                    if attempt == attempts:
                        break
                    time.sleep(min(2 ** attempt * 0.4, 2.5))
                except Exception as exc:  # provider/transport errors
                    last_exc = exc
                    last_error = _user_facing(exc)
                    self.stats.failures += 1
                    self.stats.last_error = last_error
                    logger.warning(
                        "gemini error from %s (attempt %s/%s): %s",
                        model_name, attempt, attempts, exc,
                    )
                    if _is_rate_limited(exc):
                        cooldown = _quota_cooldown(exc)
                        if cooldown is not None:
                            # Terminal for this model: move to the fallback now
                            # instead of sleeping through the remaining attempts.
                            _disable_model(model_name, cooldown, exc)
                            break
                        self._note_rate_limit()
                    elif _is_deadline_error(exc):
                        # The model never answered within the deadline. Retrying
                        # repeats the full wait, so cool it down and fail over.
                        _disable_model(
                            model_name,
                            settings.llm_timeout_cooldown_seconds,
                            exc,
                            reason="deadline",
                        )
                        break
                    if not _is_retryable(exc) or attempt == attempts:
                        break
                    # Provider "high demand" 503s can last several seconds;
                    # bounded exponential backoff with jitter avoids a retry storm.
                    backoff = min(2 ** attempt * 0.75, settings.llm_retry_max_sleep_seconds)
                    suggested = _suggested_delay(exc)
                    if suggested is not None:
                        if suggested > settings.llm_retry_max_sleep_seconds:
                            # Waiting minutes inside a request is worse than
                            # trying the fallback model immediately.
                            break
                        # Quota responses carry an accurate retry delay; honour
                        # it (capped) instead of retrying too early and burning
                        # the remaining attempts.
                        backoff = max(backoff, min(suggested + 1.0, settings.llm_retry_max_sleep_seconds))
                    time.sleep(backoff + random.uniform(0, 0.5))
            else:  # pragma: no cover - loop always breaks or returns
                continue
            if model_index + 1 < len(candidates):
                logger.warning("retrying structured generation with fallback model %s", candidates[model_index + 1])
                continue
        raise LLMUnavailable(last_error or _user_facing(last_exc or Exception("unknown model error")))

    def _parse(self, response, schema: type[T]) -> T:
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, schema):
            return parsed
        text = getattr(response, "text", None)
        if not text:
            # Some SDK versions expose parts rather than .text
            try:
                parts = response.candidates[0].content.parts
                text = "".join(p.text for p in parts if getattr(p, "text", None))
            except Exception:
                text = None
        if not text:
            raise LLMInvalidOutput("The model returned an empty response.")
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("```")[1] if "```" in cleaned[3:] else cleaned
            cleaned = cleaned.removeprefix("json").strip()
        try:
            payload = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise LLMInvalidOutput("The model response was not valid JSON.") from exc
        return schema.model_validate(payload)

    # ------------------------------------------------------------------ #
    def embed(self, texts: list[str], *, task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
        if not texts:
            return []
        if not self.configured:
            raise LLMNotConfigured("Embedding model requires GEMINI_API_KEY.")
        from google.genai import types

        client = self._ensure_client()
        out: list[list[float]] = []
        batch = 32
        for i in range(0, len(texts), batch):
            window = texts[i : i + batch]
            last_exc: Exception | None = None
            for attempt in range(1, settings.llm_max_retries + 2):
                try:
                    response = client.models.embed_content(
                        model=settings.llm_embedding_model,
                        contents=window,
                        config=types.EmbedContentConfig(task_type=task_type),
                    )
                    embeddings = getattr(response, "embeddings", None) or []
                    if len(embeddings) != len(window):
                        raise LLMInvalidOutput("Embedding count mismatch.")
                    out.extend([list(e.values) for e in embeddings])
                    self.stats.models_used.add(settings.llm_embedding_model)
                    break
                except Exception as exc:
                    last_exc = exc
                    if not _is_retryable(exc) or attempt == settings.llm_max_retries + 1:
                        raise LLMUnavailable(_user_facing(exc)) from exc
                    # Embedding quotas often report the exact number of seconds
                    # to wait; honouring it avoids burning every retry instantly.
                    delay = min(2 ** attempt * 0.8, 4.0)
                    suggested = _suggested_delay(exc)
                    if suggested is not None:
                        delay = min(suggested + 1.0, settings.llm_retry_max_sleep_seconds)
                    time.sleep(delay)
            if last_exc and len(out) < i + len(window):
                raise LLMUnavailable(_user_facing(last_exc))
        return out
