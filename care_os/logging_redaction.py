"""Structured logging with redaction of sensitive fields.

This is the B1 requirement "request/response logging with redaction of sensitive
fields" and the C2 mitigation that keeps PHI/PII and secrets out of the log store.

The redactor walks dicts *and lists* recursively — the nested-in-a-list case is
exactly the redaction gap called out in Section D1 (adversarial self-review found
a sensitive field inside a list that a shallow mask would have missed).
"""

from __future__ import annotations

import json
import logging
from typing import Any

#: Field names whose values must never reach the log store. Health data + secrets.
DEFAULT_SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        # secrets
        "api_key",
        "anthropic_api_key",
        "openai_api_key",
        "authorization",
        "token",
        "password",
        "secret",
        # PHI / PII
        "ssn",
        "social_security_number",
        "date_of_birth",
        "dob",
        "phone",
        "emergency_contact_phone",
        "address",
        "clinical_notes",
        "medical_history",
    }
)

REDACTED = "***REDACTED***"


def redact(value: Any, sensitive_keys: frozenset[str] = DEFAULT_SENSITIVE_KEYS) -> Any:
    """Return a deep copy of ``value`` with sensitive fields masked.

    Recurses through both dicts and lists, so a sensitive key nested inside a list
    of objects is masked just like a top-level one.
    """
    if isinstance(value, dict):
        return {
            k: (REDACTED if k.lower() in sensitive_keys else redact(v, sensitive_keys))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(item, sensitive_keys) for item in value]
    return value


def get_logger(name: str = "care_os") -> logging.Logger:
    """Return a configured logger that emits one structured line per event."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = True  # let pytest's caplog capture it
    return logger


def log_event(logger: logging.Logger, event: str, /, **fields: Any) -> None:
    """Emit ``event`` plus a redacted JSON blob of ``fields`` at INFO level."""
    safe = redact(fields)
    logger.info("%s %s", event, json.dumps(safe, default=str, sort_keys=True))
