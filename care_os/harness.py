"""The reusable LLM harness every agent and workflow calls (Section B1).

Responsibilities, all in one place so every caller inherits them for free:

  * input and output schema validation (Pydantic),
  * automatic retry with exponential backoff + full jitter on rate-limit / 5xx,
    honoring a server ``Retry-After`` when present,
  * a per-provider+model circuit breaker,
  * a configurable per-attempt timeout with an optional graceful fallback,
  * request/response logging with redaction of sensitive fields.

The harness treats the LLM as an unreliable network dependency, not a function
call. Error *classification* decides retry: only RetryableProviderError and a
timeout are retried; SchemaValidationError and NonRetryableProviderError fail fast.
"""

from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from random import Random
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from .breaker import BreakerRegistry
from .config import Settings, get_settings
from .logging_redaction import get_logger, log_event
from .providers import Provider, build_provider
from .schemas import (
    CircuitBreakerOpenError,
    HarnessTimeoutError,
    NonRetryableProviderError,
    RetryableProviderError,
    SchemaValidationError,
)


def to_strict_tool_schema(
    model: type[BaseModel], *, name: str, description: str
) -> dict[str, Any]:
    """Build a strict tool definition from a Pydantic model.

    Strict tool use requires ``additionalProperties: false`` and every property in
    ``required`` — so we force both, recursively, on the generated JSON schema.
    """
    schema = model.model_json_schema()
    _make_strict(schema)
    for definition in schema.get("$defs", {}).values():
        _make_strict(definition)
    return {"name": name, "description": description, "input_schema": schema}


def _make_strict(schema: dict[str, Any]) -> None:
    if schema.get("type") == "object" and "properties" in schema:
        schema["additionalProperties"] = False
        schema["required"] = list(schema["properties"].keys())


class LLMHarness:
    def __init__(
        self,
        provider: Provider,
        settings: Settings | None = None,
        *,
        breaker_registry: BreakerRegistry | None = None,
        logger: Any | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        rng: Random | None = None,
    ) -> None:
        self.provider = provider
        self.settings = settings or get_settings()
        self.logger = logger or get_logger()
        self._sleep = sleep_fn
        self._rng = rng or Random()
        self._breakers = breaker_registry or BreakerRegistry(
            failure_threshold=self.settings.breaker_failure_threshold,
            reset_timeout=self.settings.breaker_reset_timeout,
        )
        self._executor = ThreadPoolExecutor(max_workers=4)

    def close(self) -> None:
        """Release the timeout executor's threads."""
        self._executor.shutdown(wait=False, cancel_futures=True)

    def __enter__(self) -> "LLMHarness":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def run(
        self,
        *,
        prompt: str,
        output_schema: type[BaseModel],
        system: str = "",
        tool_name: str | None = None,
        tool_description: str = "",
        input_model: type[BaseModel] | None = None,
        input_payload: Any | None = None,
        fallback: BaseModel | None = None,
        request_id: str | None = None,
    ) -> BaseModel:
        """Call the LLM and return a validated ``output_schema`` instance.

        On exhausted retries or an open breaker, returns ``fallback`` if one was
        given (graceful degradation), otherwise raises.
        """
        request_id = request_id or uuid.uuid4().hex
        name = tool_name or output_schema.__name__

        # 1. Input schema validation (fail fast, before spending a call).
        if input_model is not None:
            try:
                input_model.model_validate(input_payload)
            except ValidationError as exc:
                raise SchemaValidationError(
                    "input failed schema validation", errors=exc.errors()
                ) from exc

        # Request logging (response is logged on success/retry/failure below).
        # The raw prompt is deliberately NOT logged — it carries PHI; we log the
        # request's metadata only, redacted like everything else.
        log_event(
            self.logger, "llm_request",
            request_id=request_id, tool=name, provider=self.provider.key, system=system,
        )

        tool_schema = to_strict_tool_schema(
            output_schema, name=name, description=tool_description or output_schema.__doc__ or name
        )
        breaker = self._breakers.get(self.provider.key)

        # 2. Breaker open -> short-circuit (don't pile onto a dead provider).
        if not breaker.allow():
            log_event(
                self.logger, "breaker_open",
                request_id=request_id, tool=name, provider=self.provider.key,
            )
            if fallback is not None:
                return fallback
            raise CircuitBreakerOpenError(f"breaker open for {self.provider.key}")

        last_error: Exception | None = None
        for attempt in range(self.settings.max_retry_attempts):
            started = time.monotonic()
            try:
                raw = self._call_with_timeout(system=system, prompt=prompt, tool_schema=tool_schema)
                result = self._validate_output(output_schema, raw)
                breaker.record_success()
                log_event(
                    self.logger, "llm_success",
                    request_id=request_id, tool=name, attempt=attempt,
                    latency_ms=round((time.monotonic() - started) * 1000),
                    breaker_state=breaker.state, output=result.model_dump(),
                )
                return result

            except (RetryableProviderError, HarnessTimeoutError) as exc:
                last_error = exc
                breaker.record_failure()
                delay = self._backoff(attempt, getattr(exc, "retry_after", None))
                log_event(
                    self.logger, "llm_retry",
                    request_id=request_id, tool=name, attempt=attempt,
                    error=str(exc), breaker_state=breaker.state,
                    sleep_s=round(delay, 3),
                )
                if attempt < self.settings.max_retry_attempts - 1:
                    self._sleep(delay)

            except (NonRetryableProviderError, SchemaValidationError) as exc:
                # Permanent: surface immediately, don't burn the retry budget.
                breaker.record_failure()
                log_event(
                    self.logger, "llm_failed",
                    request_id=request_id, tool=name, attempt=attempt, error=str(exc),
                )
                if fallback is not None:
                    return fallback
                raise

        # Retries exhausted.
        log_event(
            self.logger, "llm_exhausted",
            request_id=request_id, tool=name, error=str(last_error),
        )
        if fallback is not None:
            return fallback
        assert last_error is not None
        raise last_error

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def _call_with_timeout(
        self, *, system: str, prompt: str, tool_schema: dict[str, Any]
    ) -> dict[str, Any]:
        future = self._executor.submit(
            self.provider.complete, system=system, prompt=prompt, tool_schema=tool_schema
        )
        try:
            return future.result(timeout=self.settings.request_timeout_seconds)
        except FutureTimeout as exc:
            raise HarnessTimeoutError(
                f"call exceeded {self.settings.request_timeout_seconds}s"
            ) from exc

    def _validate_output(
        self, output_schema: type[BaseModel], raw: dict[str, Any]
    ) -> BaseModel:
        try:
            return output_schema.model_validate(raw)
        except ValidationError as exc:
            raise SchemaValidationError(
                "output failed schema validation", errors=exc.errors()
            ) from exc

    def _backoff(self, attempt: int, retry_after: float | None) -> float:
        """Exponential backoff with full jitter, honoring Retry-After as a floor."""
        ceiling = min(
            self.settings.retry_base_delay * (2 ** attempt),
            self.settings.retry_max_delay,
        )
        delay = self._rng.uniform(0, ceiling) if self.settings.retry_jitter else ceiling
        if retry_after is not None:
            delay = max(delay, retry_after)
        return delay


def build_harness(settings: Settings | None = None, **kwargs: Any) -> LLMHarness:
    """Construct a harness with the configured provider."""
    settings = settings or get_settings()
    return LLMHarness(build_provider(settings), settings, **kwargs)
