"""Production safety guards around demonstration data.

Demo accounts share a published password and hold privileged roles.  They are
useful on a labelled review stack, but must never appear silently in a real
deployment.  These tests pin both the pure policy and the fail-closed startup.
"""

from __future__ import annotations

import pytest

from app import seed
from app.config import Settings


def _production(**overrides) -> Settings:
    values = {
        "environment": "production",
        "seed_demo_users": True,
        "allow_demo_seeding_in_production": False,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_demo_seeding_is_refused_in_production_without_opt_in():
    config = _production()

    reason = seed.demo_seeding_block_reason(config)

    assert reason is not None
    assert "ALLOW_DEMO_SEEDING_IN_PRODUCTION" in reason
    assert seed.demo_seeding_allowed(config) is False


def test_demo_seeding_can_be_explicitly_opted_in_for_a_review_stack():
    config = _production(allow_demo_seeding_in_production=True)

    assert seed.demo_seeding_block_reason(config) is None
    assert seed.demo_seeding_allowed(config) is True


def test_disabled_seeding_is_never_an_error():
    config = _production(seed_demo_users=False)

    assert seed.demo_seeding_block_reason(config) is None
    assert seed.demo_seeding_allowed(config) is False


def test_seed_users_fails_closed_in_production(monkeypatch):
    monkeypatch.setattr(seed, "settings", _production())

    with pytest.raises(RuntimeError, match="ALLOW_DEMO_SEEDING_IN_PRODUCTION"):
        seed.seed_users()


def test_demo_credentials_are_hidden_without_production_opt_in(monkeypatch):
    monkeypatch.setattr(seed, "settings", _production())

    assert seed.demo_credentials() == []
