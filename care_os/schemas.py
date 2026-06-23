"""Typed contracts and exceptions shared across the system.

The harness validates LLM *input* and *output* against the Pydantic models here.
Domain models (intake, incident) live here too so there is a single source of
truth the agents and workflows all import.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Exceptions
# --------------------------------------------------------------------------- #
class HarnessError(Exception):
    """Base class for every error the harness raises."""


class SchemaValidationError(HarnessError):
    """LLM input or output did not conform to its schema.

    Non-retryable on its own: an off-schema response is a contract violation, not
    a transient fault, so the harness surfaces it rather than burning retries.
    """

    def __init__(self, message: str, *, errors: Any | None = None) -> None:
        super().__init__(message)
        self.errors = errors


class ProviderError(HarnessError):
    """An error returned by (or while calling) an LLM provider."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class RetryableProviderError(ProviderError):
    """Transient: rate limit (429), 5xx, connection reset, read timeout."""


class NonRetryableProviderError(ProviderError):
    """Permanent: 400/401/403/404 — retrying just hides a real bug."""


class HarnessTimeoutError(HarnessError):
    """A single attempt exceeded the configured per-call timeout."""


class CircuitBreakerOpenError(HarnessError):
    """The provider+model breaker is open; the call was short-circuited."""


# --------------------------------------------------------------------------- #
# Intake domain (used by the agent swarm)
# --------------------------------------------------------------------------- #
class IntakeForm(BaseModel):
    """The untrusted new-resident intake form that triggers the swarm."""

    resident_name: str
    date_of_birth: str
    state: str = Field(description="US state code, drives compliance rules")
    clinical_notes: str
    proposed_care_plan: str
    emergency_contact_name: str = ""
    emergency_contact_phone: str = ""


class MedicalSummary(BaseModel):
    """Output of the medical-history sub-agent."""

    conditions: list[str]
    medications: list[str]
    allergies: list[str]
    summary: str


class ComplianceResult(BaseModel):
    """Output of the regulatory-compliance sub-agent."""

    compliant: bool
    missing_requirements: list[str]
    notes: str


class FamilyWelcome(BaseModel):
    """Output of the family-communication sub-agent."""

    greeting: str
    plain_language_summary: str


# --------------------------------------------------------------------------- #
# Incident domain (used by the looping workflow)
# --------------------------------------------------------------------------- #
class IncidentReport(BaseModel):
    """The incident report a staff member files."""

    reporter: str
    resident_name: str
    description: str
    occurred_at: str = ""
    severity: str = ""
    witnesses: list[str] = Field(default_factory=list)


class IncidentClassification(BaseModel):
    """LLM classification of an incident."""

    incident_type: str = Field(
        description="e.g. fall, medication_error, elopement, abuse, injury, other"
    )
    severity: str = Field(description="low | medium | high | critical")
    rationale: str


class IncidentValidation(BaseModel):
    """One pass of the validation loop: are all required fields confirmed?"""

    complete: bool
    missing_fields: list[str]
    notes: str
