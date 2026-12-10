"""Phase 3: model reliability (timeout, retry, rate-limit pacing, fallback).

The real Gemini API is never called here.  A fake SDK client proves that the
client honours provider retry hints, switches to the fallback model when the
primary is unavailable, and surfaces a bounded, user-safe error instead of
hanging or silently pretending the model answered.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from app.agents import llm as llm_module
from app.agents.llm import LLMClient, LLMUnavailable, _suggested_delay
from app.config import settings


class Answer(BaseModel):
    verdict: str
    confidence: float


class FakeModels:
    def __init__(self, responses: list[object]) -> None:
        self.responses = responses
        self.calls: list[str] = []

    def generate_content(self, *, model: str, contents: str, config: object):
        self.calls.append(model)
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def _ok(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        parsed=None,
        text=text,
        usage_metadata=SimpleNamespace(prompt_token_count=11, candidates_token_count=7),
    )


def test_retry_hint_is_parsed_from_provider_message() -> None:
    assert _suggested_delay(RuntimeError("Please retry in 22.510354735s.")) == pytest.approx(22.510354735)
    assert _suggested_delay(RuntimeError("{'retryDelay': '18s'}")) == 18
    assert _suggested_delay(RuntimeError("503 unavailable")) is None


def test_rate_limit_is_honoured_and_pacing_enabled(monkeypatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(llm_module.time, "sleep", sleeps.append)
    monkeypatch.setattr(settings, "llm_max_retries", 1)
    monkeypatch.setattr(settings, "llm_rate_limit_interval_seconds", 4.5)
    monkeypatch.setattr(settings, "llm_retry_max_sleep_seconds", 30.0)
    monkeypatch.setattr(settings, "llm_min_interval_seconds", 0.0)

    client = LLMClient(model="primary-model")
    client._client = SimpleNamespace(
        models=FakeModels(
            [
                RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 20s."),
                _ok('{"verdict": "ok", "confidence": 0.8}'),
            ]
        )
    )

    answer = client.generate_json(system="s", prompt="p", schema=Answer)

    assert answer.verdict == "ok"
    assert any(wait >= 20 for wait in sleeps), sleeps
    assert client._min_interval == pytest.approx(4.5)


def test_retired_primary_falls_back_and_reports_the_model(monkeypatch) -> None:
    monkeypatch.setattr(llm_module.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(settings, "llm_max_retries", 0)
    monkeypatch.setattr(settings, "llm_fallback_model", "fallback-model")

    client = LLMClient(model="retired-model")
    client._client = SimpleNamespace(
        models=FakeModels(
            [
                RuntimeError("404 NOT_FOUND: model is no longer available"),
                _ok('{"verdict": "ok", "confidence": 0.9}'),
            ]
        )
    )

    answer = client.generate_json(system="s", prompt="p", schema=Answer)

    assert answer.confidence == pytest.approx(0.9)
    assert client.stats.models_used == {"fallback-model"}
    assert client.stats.total_tokens == 18


def test_exhausted_retries_raise_a_bounded_safe_error(monkeypatch) -> None:
    monkeypatch.setattr(llm_module.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(settings, "llm_max_retries", 1)
    monkeypatch.setattr(settings, "llm_fallback_model", "")

    client = LLMClient(model="primary-model")
    client._client = SimpleNamespace(
        models=FakeModels(
            [
                RuntimeError("503 UNAVAILABLE"),
                RuntimeError("503 UNAVAILABLE"),
            ]
        )
    )

    with pytest.raises(LLMUnavailable) as excinfo:
        client.generate_json(system="s", prompt="p", schema=Answer)

    assert "Gemini request failed" in str(excinfo.value)
    assert client.stats.failures == 2
    assert client.stats.calls == 2
