"""FastAPI surface for the Care-OS AI layer.

Thin async endpoints that validate the request body against the typed schemas and
delegate to the synchronous orchestration logic. Two triggers, mirroring the brief:

  POST /intake   -> run the resident-intake agent swarm
  POST /incident -> run the dynamic incident-reporting workflow

Fault-injection flags live in configuration (env / .env), so the same endpoints
demonstrate the resilience behaviors without any special demo routes. Auth, rate
limiting, and per-tenant scoping are intentionally out of scope for this build and
documented as such in the README / Section C.
"""

from __future__ import annotations

from fastapi import FastAPI

from .audit import AuditLog
from .config import get_settings
from .agents import IntakeOrchestrator
from .harness import build_harness
from .incident_workflow import IncidentWorkflow
from .schemas import IncidentReport, IntakeForm

app = FastAPI(title="Care-OS AI Layer", version="0.1.0")


@app.get("/health")
def health() -> dict[str, object]:
    settings = get_settings()
    return {
        "status": "ok",
        "provider": "mock" if settings.use_mock_provider or not settings.anthropic_api_key else "anthropic",
        "model": settings.anthropic_model,
    }


@app.post("/intake")
def intake(form: IntakeForm) -> dict[str, object]:
    settings = get_settings()
    harness = build_harness(settings)
    try:
        orchestrator = IntakeOrchestrator(harness, settings, AuditLog(settings.audit_log_path))
        return orchestrator.run(form)
    finally:
        harness.close()


@app.post("/incident")
def incident(report: IncidentReport) -> dict[str, object]:
    settings = get_settings()
    harness = build_harness(settings)
    try:
        workflow = IncidentWorkflow(harness, settings, AuditLog(settings.audit_log_path))
        return workflow.run(report)
    finally:
        harness.close()


@app.get("/audit/verify")
def audit_verify() -> dict[str, object]:
    """Confirm the on-disk audit chain has not been tampered with."""
    settings = get_settings()
    import os

    path = settings.audit_log_path
    if not os.path.exists(path):
        return {"path": path, "exists": False, "intact": True}
    return {"path": path, "exists": True, "intact": AuditLog.verify(path)}
