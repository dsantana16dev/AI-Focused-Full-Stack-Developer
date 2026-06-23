"""LLM provider abstraction.

One internal request/response shape, adapters behind it. Every provider returns a
plain ``dict`` (the structured tool output); the harness — not the provider —
validates that dict against a Pydantic schema, so a fallback provider can never
silently return a differently-shaped object (Section A1).

- ``MockProvider``: offline, deterministic. Default everywhere. Carries the fault
  injection used by the demo video (simulated rate-limit) and the test suite.
- ``AnthropicProvider``: real calls via the Anthropic SDK, using forced tool use
  to obtain schema-valid JSON. Errors are normalized to Retryable/NonRetryable.
"""

from __future__ import annotations

from typing import Any, Callable, Protocol

from .config import Settings
from .schemas import NonRetryableProviderError, RetryableProviderError


class Provider(Protocol):
    """What the harness needs from any LLM backend."""

    name: str
    model: str

    def complete(
        self, *, system: str, prompt: str, tool_schema: dict[str, Any]
    ) -> dict[str, Any]:
        """Return the structured tool output as a dict, or raise a ProviderError."""
        ...

    @property
    def key(self) -> str:
        """Breaker key, ``provider+model``."""
        ...


# Type of a scripted mock response: a dict, or a callable taking the prompt.
MockResponse = "dict[str, Any] | Callable[[str], dict[str, Any]]"


class MockProvider:
    """Offline provider with deterministic, registerable responses.

    Responses are keyed by tool name (which the harness derives from the output
    schema). Register them with :meth:`set_response`. When
    ``settings.simulate_ratelimit`` is on, the first N calls raise a synthetic
    429 so the harness's backoff can be demonstrated, then calls succeed.
    """

    name = "mock"

    def __init__(
        self,
        settings: Settings,
        responses: dict[str, Any] | None = None,
    ) -> None:
        self._settings = settings
        self.model = "mock-1"
        self._responses: dict[str, Any] = dict(responses or {})
        self._ratelimit_calls = 0

    @property
    def key(self) -> str:
        return f"{self.name}+{self.model}"

    def set_response(
        self, tool_name: str, response: dict[str, Any] | Callable[[str], dict[str, Any]]
    ) -> None:
        self._responses[tool_name] = response

    def complete(
        self, *, system: str, prompt: str, tool_schema: dict[str, Any]
    ) -> dict[str, Any]:
        # Fault injection: synthetic rate-limit for the first N calls (demo #1).
        if (
            self._settings.simulate_ratelimit
            and self._ratelimit_calls < self._settings.simulate_ratelimit_failures
        ):
            self._ratelimit_calls += 1
            raise RetryableProviderError(
                "simulated rate limit",
                status_code=429,
                retry_after=self._settings.retry_base_delay,
            )

        name = tool_schema.get("name", "")
        response = self._responses.get(name)
        if response is None:
            raise NonRetryableProviderError(
                f"MockProvider has no scripted response for tool {name!r}",
                status_code=400,
            )
        return response(prompt) if callable(response) else dict(response)


class AnthropicProvider:
    """Real provider. Forced tool use yields schema-valid JSON from Claude."""

    name = "anthropic"

    def __init__(self, settings: Settings) -> None:
        import anthropic  # imported lazily so the mock path needs no SDK/key

        self._anthropic = anthropic
        self._client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key,
            timeout=settings.request_timeout_seconds,
            max_retries=0,  # the harness owns retry/backoff, not the SDK
        )
        self.model = settings.anthropic_model

    @property
    def key(self) -> str:
        return f"{self.name}+{self.model}"

    def complete(
        self, *, system: str, prompt: str, tool_schema: dict[str, Any]
    ) -> dict[str, Any]:
        anthropic = self._anthropic
        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=4096,
                system=system or "You are a careful assistant for a care facility.",
                tools=[{**tool_schema, "strict": True}],
                tool_choice={"type": "tool", "name": tool_schema["name"]},
                messages=[{"role": "user", "content": prompt}],
            )
        except anthropic.RateLimitError as exc:  # 429
            raise RetryableProviderError(
                "rate limited", status_code=429, retry_after=_retry_after(exc)
            ) from exc
        except anthropic.APIStatusError as exc:  # any other non-2xx
            if exc.status_code >= 500:
                raise RetryableProviderError(
                    f"server error {exc.status_code}", status_code=exc.status_code
                ) from exc
            raise NonRetryableProviderError(
                f"client error {exc.status_code}", status_code=exc.status_code
            ) from exc
        except anthropic.APIConnectionError as exc:  # network blip
            raise RetryableProviderError("connection error") from exc

        for block in response.content:
            if block.type == "tool_use":
                return dict(block.input)
        raise NonRetryableProviderError("model returned no tool_use block")


def _retry_after(exc: Any) -> float | None:
    """Pull the ``retry-after`` header off a RateLimitError, if present."""
    try:
        value = exc.response.headers.get("retry-after")
        return float(value) if value is not None else None
    except (AttributeError, TypeError, ValueError):
        return None


def build_provider(settings: Settings) -> Provider:
    """Pick a provider: MockProvider unless real Anthropic use is configured."""
    if settings.use_mock_provider or not settings.anthropic_api_key:
        return MockProvider(settings)
    return AnthropicProvider(settings)
