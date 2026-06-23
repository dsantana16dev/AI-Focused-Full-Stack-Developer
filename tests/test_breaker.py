"""Circuit-breaker state-machine tests with an injectable clock."""

from __future__ import annotations

from care_os.breaker import CLOSED, HALF_OPEN, OPEN, BreakerRegistry, CircuitBreaker


def test_trips_open_after_threshold():
    b = CircuitBreaker(failure_threshold=2, reset_timeout=10, time_fn=lambda: 0.0)
    b.record_failure()
    assert b.state == CLOSED and b.allow()
    b.record_failure()
    assert b.state == OPEN and not b.allow()


def test_half_open_after_cooldown_then_closes_on_success():
    clock = {"t": 0.0}
    b = CircuitBreaker(failure_threshold=1, reset_timeout=10, time_fn=lambda: clock["t"])
    b.record_failure()
    assert b.state == OPEN
    clock["t"] = 11
    assert b.state == HALF_OPEN and b.allow()
    b.record_success()
    assert b.state == CLOSED


def test_half_open_failure_reopens():
    clock = {"t": 0.0}
    b = CircuitBreaker(failure_threshold=1, reset_timeout=10, time_fn=lambda: clock["t"])
    b.record_failure()
    clock["t"] = 11
    assert b.state == HALF_OPEN
    b.record_failure()
    assert b.state == OPEN


def test_registry_reuses_breaker_per_key():
    reg = BreakerRegistry(failure_threshold=1, reset_timeout=10, time_fn=lambda: 0.0)
    assert reg.get("anthropic+claude-opus-4-8") is reg.get("anthropic+claude-opus-4-8")
    assert reg.get("anthropic+claude-opus-4-8") is not reg.get("mock+mock-1")
