"""Per-provider+model circuit breaker (closed -> open -> half-open).

A sustained provider outage trips the breaker to *open*, which short-circuits
calls during a cooldown instead of piling up requests on a dead provider. After
the cooldown one *half-open* probe is allowed; success closes the breaker, failure
re-opens it. Keying by ``provider+model`` means one bad model can't take down the
whole system (Section A1 / A2).

``time_fn`` is injectable so tests can drive the cooldown deterministically.
"""

from __future__ import annotations

import time
from typing import Callable

CLOSED = "closed"
OPEN = "open"
HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(
        self,
        *,
        failure_threshold: int,
        reset_timeout: float,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout
        self._time = time_fn
        self._state = CLOSED
        self._failures = 0
        self._opened_at: float | None = None

    @property
    def state(self) -> str:
        """Current state, transitioning open -> half_open once the cooldown elapses."""
        if self._state == OPEN and self._opened_at is not None:
            if self._time() - self._opened_at >= self.reset_timeout:
                self._state = HALF_OPEN
        return self._state

    def allow(self) -> bool:
        """Whether a call may proceed right now."""
        return self.state in (CLOSED, HALF_OPEN)

    def record_success(self) -> None:
        self._failures = 0
        self._state = CLOSED
        self._opened_at = None

    def record_failure(self) -> None:
        # A failure during a half-open probe re-opens immediately.
        if self.state == HALF_OPEN:
            self._trip()
            return
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._trip()

    def _trip(self) -> None:
        self._state = OPEN
        self._opened_at = self._time()


class BreakerRegistry:
    """Lazily creates and reuses one breaker per ``provider+model`` key."""

    def __init__(
        self,
        *,
        failure_threshold: int,
        reset_timeout: float,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._reset_timeout = reset_timeout
        self._time = time_fn
        self._breakers: dict[str, CircuitBreaker] = {}

    def get(self, key: str) -> CircuitBreaker:
        breaker = self._breakers.get(key)
        if breaker is None:
            breaker = CircuitBreaker(
                failure_threshold=self._failure_threshold,
                reset_timeout=self._reset_timeout,
                time_fn=self._time,
            )
            self._breakers[key] = breaker
        return breaker
