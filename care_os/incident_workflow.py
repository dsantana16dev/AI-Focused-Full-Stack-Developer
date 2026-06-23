"""Dynamic incident-reporting workflow (Section B3).

Triggered when a staff member files an incident report:

  1. Classify the incident type with an LLM (via the harness).
  2. Route to the correct regulatory notification path based on classification.
  3. Loop a validation step until all required fields are confirmed — bounded by a
     max-iteration guard so the loop can never run away.
  4. Escalate to a human reviewer if the loop does not converge.
  5. Emit a structured JSON audit trail for every execution (hash-chained on disk).

Control flow is deterministic code; the LLM is used only for the classification
and validation judgments. With the MockProvider the judgments are seeded with
deterministic rules so the whole workflow runs offline for the demo and tests.
"""

from __future__ import annotations

import uuid
from typing import Any

from .audit import AuditLog
from .config import Settings, get_settings
from .harness import LLMHarness, build_harness
from .providers import MockProvider
from .schemas import (
    IncidentClassification,
    IncidentReport,
    IncidentValidation,
)

#: Fields a complete, actionable incident report must confirm.
REQUIRED_FIELDS = ["resident_name", "reporter", "description", "occurred_at", "severity"]

#: Classification -> regulatory notification path.
ROUTING_MAP: dict[str, str] = {
    "fall": "state_health_dept_72h",
    "injury": "state_health_dept_72h",
    "medication_error": "pharmacy_board_notification",
    "elopement": "state_health_dept_immediate",
    "abuse": "adult_protective_services_immediate",
    "neglect": "adult_protective_services_immediate",
    "death": "coroner_and_state_immediate",
    "other": "internal_review_only",
    "unknown": "human_triage_required",
}


class IncidentWorkflow:
    def __init__(
        self,
        harness: LLMHarness | None = None,
        settings: Settings | None = None,
        audit: AuditLog | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.harness = harness or build_harness(self.settings)
        self.audit = audit or AuditLog(self.settings.audit_log_path)

    def run(self, report: IncidentReport | dict[str, Any]) -> dict[str, Any]:
        report = IncidentReport.model_validate(report)
        trace_id = uuid.uuid4().hex
        resource = report.resident_name
        trail: list[dict[str, Any]] = []

        def record(action: str, *, payload: Any = None, outcome: str | None = None) -> None:
            trail.append(
                self.audit.append(
                    trace_id=trace_id, action=action, resource=resource,
                    actor=report.reporter, payload=payload, outcome=outcome,
                )
            )

        record("incident_received", payload=report.model_dump(), outcome="received")

        # Offline determinism: seed the mock's classification/validation judgments.
        if isinstance(self.harness.provider, MockProvider):
            _seed_mock(self.harness.provider, report, self.settings)

        # 1. Classify (LLM). A safe fallback keeps a provider outage from aborting.
        classification = self.harness.run(
            prompt=_classify_prompt(report),
            output_schema=IncidentClassification,
            tool_name="IncidentClassification",
            system="Classify the incident for a residential care facility.",
            input_model=IncidentReport,
            input_payload=report.model_dump(),
            fallback=IncidentClassification(
                incident_type="unknown", severity="unknown",
                rationale="classifier unavailable; routing to human triage",
            ),
            request_id=trace_id,
        )
        record("incident_classified", payload=classification.model_dump(),
               outcome=classification.incident_type)

        # 2. Route.
        route = ROUTING_MAP.get(classification.incident_type, "human_triage_required")
        record("routed", outcome=route)

        # 3. Validation loop with a hard max-iteration guard.
        converged = False
        last_validation: IncidentValidation | None = None
        for iteration in range(self.settings.max_incident_iterations):
            validation = self.harness.run(
                prompt=_validate_prompt(report, last_validation),
                output_schema=IncidentValidation,
                tool_name="IncidentValidation",
                system="Confirm every required field on the incident report is present.",
                input_model=IncidentReport,
                input_payload=report.model_dump(),
                request_id=trace_id,
            )
            last_validation = validation
            record(
                "validation_attempt",
                payload={"iteration": iteration, **validation.model_dump()},
                outcome="complete" if validation.complete else "incomplete",
            )
            if validation.complete:
                converged = True
                break

        # 4. Escalate if the loop did not converge within the guard.
        escalated = not converged
        if escalated:
            record(
                "escalated_to_human",
                payload={
                    "reason": "validation did not converge within "
                    f"{self.settings.max_incident_iterations} iterations",
                    "missing_fields": last_validation.missing_fields if last_validation else [],
                },
                outcome="human_review_required",
            )

        disposition = "auto_processed" if converged else "escalated_human_review"
        record("execution_complete", outcome=disposition)

        # 5. Structured JSON audit trail for this execution.
        return {
            "trace_id": trace_id,
            "classification": classification.model_dump(),
            "route": route,
            "iterations_used": len([e for e in trail if e["action"] == "validation_attempt"]),
            "max_iterations": self.settings.max_incident_iterations,
            "converged": converged,
            "escalated": escalated,
            "disposition": disposition,
            "audit_trail": trail,
        }


# --------------------------------------------------------------------------- #
# Prompts
# --------------------------------------------------------------------------- #
def _classify_prompt(report: IncidentReport) -> str:
    return (
        "Classify this incident.\n"
        f"Description: {report.description}\n"
        f"Reporter-stated severity: {report.severity or 'unspecified'}\n"
        "Return incident_type, severity, and a short rationale."
    )


def _validate_prompt(report: IncidentReport, last: IncidentValidation | None) -> str:
    base = (
        "Confirm all required fields are present and non-empty: "
        f"{', '.join(REQUIRED_FIELDS)}.\n"
        f"Report: {report.model_dump()}"
    )
    if last is not None and not last.complete:
        base += f"\nPreviously missing: {last.missing_fields}"
    return base


# --------------------------------------------------------------------------- #
# Mock brains (offline determinism)
# --------------------------------------------------------------------------- #
def _seed_mock(provider: MockProvider, report: IncidentReport, settings: Settings) -> None:
    def classify(_prompt: str) -> dict[str, Any]:
        text = report.description.lower()
        if any(w in text for w in ("fall", "fell", "slipped")):
            itype = "fall"
        elif any(w in text for w in ("medication", "med error", "dose", "wrong pill")):
            itype = "medication_error"
        elif any(w in text for w in ("wander", "elope", "left the", "missing")):
            itype = "elopement"
        elif any(w in text for w in ("abuse", "struck", "hit")):
            itype = "abuse"
        elif any(w in text for w in ("injur", "wound", "bruise", "fracture")):
            itype = "injury"
        elif "death" in text or "deceased" in text:
            itype = "death"
        else:
            itype = "other"
        severity = report.severity or (
            "critical" if any(w in text for w in ("hospital", "unconscious", "death")) else "medium"
        )
        return {"incident_type": itype, "severity": severity,
                "rationale": f"matched keywords for {itype}"}

    def validate(_prompt: str) -> dict[str, Any]:
        if settings.force_no_converge:
            return {"complete": False, "missing_fields": ["human_confirmation"],
                    "notes": "forced non-convergence (demo of the loop guard)"}
        missing = [f for f in REQUIRED_FIELDS if not getattr(report, f, None)]
        return {"complete": not missing, "missing_fields": missing,
                "notes": "all required fields present" if not missing else "fields missing"}

    provider.set_response("IncidentClassification", classify)
    provider.set_response("IncidentValidation", validate)


def build_incident_workflow(settings: Settings | None = None) -> IncidentWorkflow:
    return IncidentWorkflow(settings=settings)
