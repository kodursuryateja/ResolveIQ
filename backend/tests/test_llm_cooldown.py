"""Model quota circuit breaker.

A free-tier daily quota reports a retry delay measured in hours. Retrying the
same model for every agent used to add roughly a minute per node before the
configured fallback was tried. These tests pin the fast path: one attempt on an
exhausted model, then the fallback, and no repeat attempts in the process.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from app.agents import llm as llm_module
from app.agents.llm import LLMClient, reset_model_cooldowns


class _Out(BaseModel):
    value: str


class _Models:
    def __init__(self, owner: "_Client") -> None:
        self.owner = owner

    def generate_content(self, *, model, contents, config):  # noqa: ARG002
        self.owner.calls.append(model)
        behaviour = self.owner.behaviour.get(model, "ok")
        if behaviour == "daily-quota":
            raise RuntimeError(
                "429 RESOURCE_EXHAUSTED. Quota exceeded for metric: "
                "generate_content_free_tier_requests, limit: 20, per day. "
                "Please retry in 67000s."
            )
        if behaviour == "short-rate-limit":
            self.owner.behaviour[model] = "ok"
            raise RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 2s.")
        if behaviour == "deadline":
            raise RuntimeError(
                "504 DEADLINE_EXCEEDED. Deadline expired before operation could complete."
            )
        return SimpleNamespace(parsed=_Out(value="ok"), usage_metadata=None)


class _Client:
    def __init__(self, behaviour: dict[str, str]) -> None:
        self.behaviour = behaviour
        self.calls: list[str] = []
        self.models = _Models(self)


@pytest.fixture(autouse=True)
def _cooldowns():
    reset_model_cooldowns()
    yield
    reset_model_cooldowns()


@pytest.fixture
def client(monkeypatch):
    def install(behaviour: dict[str, str], *, fallback: str = "fallback-model") -> _Client:
        fake = _Client(behaviour)
        monkeypatch.setattr(llm_module.settings, "llm_fallback_model", fallback)
        monkeypatch.setattr(llm_module.settings, "llm_max_retries", 2)
        monkeypatch.setattr(llm_module.settings, "llm_min_interval_seconds", 0.0)
        monkeypatch.setattr(llm_module.time, "sleep", lambda _seconds: None)

        def ensure(_self):
            return fake

        monkeypatch.setattr(LLMClient, "_ensure_client", ensure)
        return fake

    return install


def test_daily_quota_skips_primary_after_one_attempt(client):
    fake = client({"primary-model": "daily-quota"})
    llm = LLMClient(model="primary-model")
    llm.api_key = "test-key"

    first = llm.generate_json(system="s", prompt="p", schema=_Out)
    second = llm.generate_json(system="s", prompt="p", schema=_Out)

    assert first.value == second.value == "ok"
    # One failed primary attempt, then the fallback; the second call goes
    # straight to the fallback because the primary is under a quota cooldown.
    assert fake.calls == ["primary-model", "fallback-model", "fallback-model"]


def test_short_rate_limit_still_retries_the_same_model(client):
    fake = client({"primary-model": "short-rate-limit"})
    llm = LLMClient(model="primary-model")
    llm.api_key = "test-key"

    result = llm.generate_json(system="s", prompt="p", schema=_Out)

    assert result.value == "ok"
    assert fake.calls == ["primary-model", "primary-model"]


def test_all_models_blocked_fails_fast(client):
    fake = client({"primary-model": "daily-quota", "fallback-model": "daily-quota"})
    llm = LLMClient(model="primary-model")
    llm.api_key = "test-key"

    with pytest.raises(llm_module.LLMUnavailable):
        llm.generate_json(system="s", prompt="p", schema=_Out)

    # Both models were tried exactly once, with no repeated retries/sleeps.
    assert fake.calls == ["primary-model", "fallback-model"]


def test_deadline_fails_over_without_repeating_the_wait(client):
    fake = client({"primary-model": "deadline"})
    llm = LLMClient(model="primary-model")
    llm.api_key = "test-key"

    result = llm.generate_json(system="s", prompt="p", schema=_Out)

    assert result.value == "ok"
    # A stalled model must not be retried at the full deadline: one attempt on
    # the primary, then the fallback.
    assert fake.calls == ["primary-model", "fallback-model"]


def test_deadline_cools_the_model_for_following_calls(client):
    fake = client({"primary-model": "deadline"})
    llm = LLMClient(model="primary-model")
    llm.api_key = "test-key"

    first = llm.generate_json(system="s", prompt="p", schema=_Out)
    second = llm.generate_json(system="s", prompt="p", schema=_Out)

    assert first.value == second.value == "ok"
    # Later agent nodes skip the model that already missed its deadline.
    assert fake.calls == ["primary-model", "fallback-model", "fallback-model"]


def test_all_models_stalling_fails_fast(client):
    fake = client({"primary-model": "deadline", "fallback-model": "deadline"})
    llm = LLMClient(model="primary-model")
    llm.api_key = "test-key"

    with pytest.raises(llm_module.LLMUnavailable):
        llm.generate_json(system="s", prompt="p", schema=_Out)

    assert fake.calls == ["primary-model", "fallback-model"]
