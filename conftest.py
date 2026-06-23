"""Shared pytest fixtures.

Living at the repo root, this also puts ``care_os`` on the import path for the
test session (alongside ``pythonpath = .`` in pytest.ini).
"""

from __future__ import annotations

from random import Random
from typing import Any, Callable

import pytest

from care_os.config import Settings
from care_os.harness import LLMHarness
from care_os.providers import MockProvider


@pytest.fixture
def settings_factory(tmp_path) -> Callable[..., Settings]:
    """Build deterministic Settings (no jitter, audit log in a tmp dir)."""

    def make(**overrides: Any) -> Settings:
        defaults: dict[str, Any] = dict(
            use_mock_provider=True,
            audit_log_path=str(tmp_path / "audit.jsonl"),
            retry_jitter=False,
            max_retry_attempts=4,
            retry_base_delay=0.5,
            retry_max_delay=8.0,
            breaker_failure_threshold=5,
            breaker_reset_timeout=30.0,
            max_incident_iterations=3,
        )
        defaults.update(overrides)
        return Settings(**defaults)

    return make


@pytest.fixture
def harness_factory(settings_factory):
    """Build harnesses with a no-op (or recording) sleep and a fixed RNG."""
    created: list[LLMHarness] = []

    def make(
        *,
        settings: Settings | None = None,
        provider: Any | None = None,
        slept: list[float] | None = None,
    ) -> LLMHarness:
        settings = settings or settings_factory()
        provider = provider if provider is not None else MockProvider(settings)
        sleep_fn = slept.append if slept is not None else (lambda _d: None)
        harness = LLMHarness(provider, settings, sleep_fn=sleep_fn, rng=Random(0))
        created.append(harness)
        return harness

    yield make
    for harness in created:
        harness.close()
