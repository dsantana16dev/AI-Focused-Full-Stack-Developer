"""Harness tests — schema validation, retry/backoff classification, redaction.

The first two test names are referenced verbatim in Section D1; the retry tests
encode the points made there: backoff must actually grow, and a non-retryable 400
must NOT be retried (a bug an "asserts called 3 times" test would have allowed).
"""

from __future__ import annotations

import logging
import time

import pytest

from care_os.providers import MockProvider
from care_os.schemas import (
    CircuitBreakerOpenError,
    IntakeForm,
    MedicalSummary,
    NonRetryableProviderError,
    RetryableProviderError,
    SchemaValidationError,
)

VALID_SUMMARY_PAYLOAD = {
    "conditions": ["hypertension"],
    "medications": ["metformin"],
    "allergies": [],
    "summary": "Stable; monitored.",
}


# --- helper providers ------------------------------------------------------ #
class _Provider:
    name = "test"
    model = "x"

    @property
    def key(self) -> str:
        return f"{self.name}+{self.model}"


class FlakyProvider(_Provider):
    """Always raises the given exception; counts calls."""

    def __init__(self, exc: Exception) -> None:
        self.exc = exc
        self.calls = 0

    def complete(self, **_kwargs):
        self.calls += 1
        raise self.exc


class RecoveringProvider(_Provider):
    """Raises a retryable error N times, then returns the payload."""

    def __init__(self, fails: int, payload: dict) -> None:
        self.fails = fails
        self.payload = payload
        self.calls = 0

    def complete(self, **_kwargs):
        self.calls += 1
        if self.calls <= self.fails:
            raise RetryableProviderError("429", status_code=429)
        return self.payload


class SlowProvider(_Provider):
    """Blocks longer than the harness timeout."""

    def complete(self, **_kwargs):
        time.sleep(0.3)
        return VALID_SUMMARY_PAYLOAD


# --- the D1-named tests ---------------------------------------------------- #
def test_medical_history_summary_conforms_to_schema(harness_factory, settings_factory, caplog):
    caplog.set_level(logging.INFO)
    settings = settings_factory()
    provider = MockProvider(settings)
    provider.set_response("MedicalSummary", VALID_SUMMARY_PAYLOAD)
    harness = harness_factory(settings=settings, provider=provider)

    secret_ssn = "123-45-6789"
    result = harness.run(
        prompt=f"Summarize notes; resident SSN {secret_ssn}.",
        output_schema=MedicalSummary,
        tool_name="MedicalSummary",
    )

    assert isinstance(result, MedicalSummary)   # output schema enforced
    assert result.conditions                    # required field populated
    assert secret_ssn not in caplog.text        # raw-prompt PHI never logged


def test_harness_rejects_offschema_output(harness_factory, settings_factory):
    settings = settings_factory()
    provider = MockProvider(settings)
    provider.set_response("MedicalSummary", {"unexpected": "shape"})
    harness = harness_factory(settings=settings, provider=provider)

    with pytest.raises(SchemaValidationError):
        harness.run(prompt="x", output_schema=MedicalSummary, tool_name="MedicalSummary")


def test_harness_validates_input_before_calling_provider(harness_factory):
    # Bad input must fail fast — the provider should never be called.
    provider = FlakyProvider(RetryableProviderError("must not be called", status_code=429))
    harness = harness_factory(provider=provider)

    with pytest.raises(SchemaValidationError):
        harness.run(
            prompt="x",
            output_schema=MedicalSummary,
            tool_name="MedicalSummary",
            input_model=IntakeForm,
            input_payload={"resident_name": "only-this-field"},  # missing required fields
        )
    assert provider.calls == 0


def test_emits_request_and_response_log_events(harness_factory, settings_factory, caplog):
    caplog.set_level(logging.INFO)
    settings = settings_factory()
    provider = MockProvider(settings)
    provider.set_response("MedicalSummary", VALID_SUMMARY_PAYLOAD)
    harness = harness_factory(settings=settings, provider=provider)

    harness.run(prompt="x", output_schema=MedicalSummary, tool_name="MedicalSummary")

    assert "llm_request" in caplog.text   # request logged
    assert "llm_success" in caplog.text   # response logged


# --- retry / backoff classification --------------------------------------- #
def test_retries_with_growing_backoff_then_raises(harness_factory, settings_factory):
    settings = settings_factory(max_retry_attempts=4)
    provider = FlakyProvider(RetryableProviderError("429", status_code=429))
    slept: list[float] = []
    harness = harness_factory(settings=settings, provider=provider, slept=slept)

    with pytest.raises(RetryableProviderError):
        harness.run(prompt="x", output_schema=MedicalSummary, tool_name="MedicalSummary")

    assert provider.calls == 4              # all attempts used
    assert slept == [0.5, 1.0, 2.0]         # backoff grows (jitter off, 3 sleeps)


def test_non_retryable_400_is_not_retried(harness_factory, settings_factory):
    settings = settings_factory()
    provider = FlakyProvider(NonRetryableProviderError("bad request", status_code=400))
    slept: list[float] = []
    harness = harness_factory(settings=settings, provider=provider, slept=slept)

    with pytest.raises(NonRetryableProviderError):
        harness.run(prompt="x", output_schema=MedicalSummary, tool_name="MedicalSummary")

    assert provider.calls == 1   # failed fast — a 400 must not burn retries
    assert slept == []


def test_retry_then_success(harness_factory, settings_factory):
    settings = settings_factory()
    provider = RecoveringProvider(fails=2, payload=VALID_SUMMARY_PAYLOAD)
    harness = harness_factory(settings=settings, provider=provider)

    result = harness.run(prompt="x", output_schema=MedicalSummary, tool_name="MedicalSummary")

    assert isinstance(result, MedicalSummary)
    assert provider.calls == 3   # 2 failures + 1 success


def test_retry_after_is_honored_as_a_floor(harness_factory, settings_factory):
    settings = settings_factory(max_retry_attempts=2, retry_base_delay=0.1, retry_max_delay=0.2)
    provider = FlakyProvider(RetryableProviderError("429", status_code=429, retry_after=5.0))
    slept: list[float] = []
    harness = harness_factory(settings=settings, provider=provider, slept=slept)

    with pytest.raises(RetryableProviderError):
        harness.run(prompt="x", output_schema=MedicalSummary, tool_name="MedicalSummary")

    assert slept and all(s >= 5.0 for s in slept)   # server Retry-After wins


# --- timeout + breaker ----------------------------------------------------- #
def test_timeout_falls_back_gracefully(harness_factory, settings_factory):
    settings = settings_factory(request_timeout_seconds=0.05, max_retry_attempts=2, retry_base_delay=0.001)
    harness = harness_factory(settings=settings, provider=SlowProvider())
    fallback = MedicalSummary(conditions=[], medications=[], allergies=[], summary="fallback")

    result = harness.run(
        prompt="x", output_schema=MedicalSummary, tool_name="MedicalSummary", fallback=fallback
    )

    assert result is fallback   # timed out every attempt, returned the fallback


def test_open_breaker_short_circuits(harness_factory, settings_factory):
    settings = settings_factory(max_retry_attempts=2, breaker_failure_threshold=2)
    provider = FlakyProvider(RetryableProviderError("429", status_code=429))
    harness = harness_factory(settings=settings, provider=provider)

    with pytest.raises(RetryableProviderError):       # first run trips the breaker
        harness.run(prompt="x", output_schema=MedicalSummary, tool_name="MedicalSummary")
    calls_after_first = provider.calls

    with pytest.raises(CircuitBreakerOpenError):      # now short-circuited
        harness.run(prompt="x", output_schema=MedicalSummary, tool_name="MedicalSummary")
    assert provider.calls == calls_after_first        # provider not called again

    fallback = MedicalSummary(conditions=[], medications=[], allergies=[], summary="fb")
    result = harness.run(
        prompt="x", output_schema=MedicalSummary, tool_name="MedicalSummary", fallback=fallback
    )
    assert result is fallback                         # open breaker degrades gracefully
