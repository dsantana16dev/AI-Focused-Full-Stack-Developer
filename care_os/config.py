"""Single typed configuration boundary.

Every secret and every tunable enters the system here and nowhere else — no code
reads ``os.environ`` directly. This is what Section C (auth) refers to as "one
typed config boundary": there is exactly one place secrets are read, which makes
them easy to audit, redact, and rotate.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration, sourced from ``CARE_OS_*`` env vars / ``.env``.

    Defaults are chosen so the system runs fully offline on the MockProvider with
    no API key — good for the demo, the tests, and a reviewer cloning the repo.
    """

    model_config = SettingsConfigDict(
        env_prefix="CARE_OS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- LLM providers ---
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-4-8"
    openai_api_key: str = ""

    # true  -> always use the offline MockProvider (default)
    # false -> use Anthropic when a key is present, else fall back to MockProvider
    use_mock_provider: bool = True

    # --- Harness resilience ---
    request_timeout_seconds: float = 30.0
    max_retry_attempts: int = 4
    retry_base_delay: float = 0.5
    retry_max_delay: float = 8.0
    retry_jitter: bool = True
    breaker_failure_threshold: int = 5
    breaker_reset_timeout: float = 30.0

    # --- Workflows ---
    max_incident_iterations: int = 3

    # --- Audit ---
    audit_log_path: str = "audit_log.jsonl"

    # --- Fault injection (demo + tests; all default off) ---
    simulate_ratelimit: bool = False
    simulate_ratelimit_failures: int = 2
    fail_agent: str = ""
    force_no_converge: bool = False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()
