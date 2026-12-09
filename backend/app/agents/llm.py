"""Gemini client with budget accounting, bounded retries and honest failure.

The LLM is used only where genuine language reasoning is required.  Everything
deterministic (permissions, state transitions, citation checks, metrics) is
ordinary code.
"""

from __future__ import annotations

import json
import logging
import random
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
        )

        attempts = settings.llm_max_retries + 1
        last_exc: Exception | None = None
        for attempt in range(1, attempts + 1):
            started = time.perf_counter()
            try:
                self.stats.calls += 1
                response = client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=config,
                )
                elapsed = int((time.perf_counter() - started) * 1000)
                self.stats.total_latency_ms += elapsed
                self.stats.models_used.add(self.model)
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
                self.stats.failures += 1
                self.stats.last_error = str(exc)[:300]
                logger.warning("invalid structured output (attempt %s/%s): %s", attempt, attempts, exc)
                if attempt == attempts:
                    raise LLMInvalidOutput(
                        "The model repeatedly returned an invalid structured response."
                    ) from exc
                time.sleep(min(2 ** attempt * 0.4, 2.5))
            except Exception as exc:  # provider/transport errors
                last_exc = exc
                self.stats.failures += 1
                self.stats.last_error = _user_facing(exc)
                logger.warning("gemini error (attempt %s/%s): %s", attempt, attempts, exc)
                if not _is_retryable(exc) or attempt == attempts:
                    raise LLMUnavailable(_user_facing(exc)) from exc
                backoff = min(2 ** attempt * 0.5, 6.0) + random.uniform(0, 0.4)
                time.sleep(backoff)
        raise LLMUnavailable(_user_facing(last_exc or Exception("unknown model error")))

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
                    time.sleep(min(2 ** attempt * 0.4, 4.0))
            if last_exc and len(out) < i + len(window):
                raise LLMUnavailable(_user_facing(last_exc))
        return out
