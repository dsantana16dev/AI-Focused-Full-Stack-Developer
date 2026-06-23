"""Incident workflow tests — convergence, loop guard + escalation (demo #3)."""

from __future__ import annotations

import pytest

from care_os.audit import AuditLog
from care_os.incident_workflow import IncidentWorkflow
from care_os.providers import MockProvider

REPORT = {
    "reporter": "nurse_amelia",
    "resident_name": "Mr. Okonkwo",
    "description": "Resident fell in the hallway near room 12 and has a bruise.",
    "occurred_at": "2026-06-23T07:40",
    "severity": "medium",
}


@pytest.fixture
def make_workflow(harness_factory, settings_factory):
    def make(**over):
        settings = settings_factory(**over)
        harness = harness_factory(settings=settings, provider=MockProvider(settings))
        return IncidentWorkflow(harness, settings, AuditLog(settings.audit_log_path))

    return make


def test_happy_path_classifies_routes_and_converges(make_workflow):
    result = make_workflow().run(REPORT)
    assert result["classification"]["incident_type"] == "fall"
    assert result["route"] == "state_health_dept_72h"
    assert result["converged"] is True
    assert result["escalated"] is False
    assert result["iterations_used"] == 1
    assert result["disposition"] == "auto_processed"


def test_loop_guard_escalates_on_non_convergence(make_workflow):
    result = make_workflow(force_no_converge=True, max_incident_iterations=3).run(REPORT)
    assert result["converged"] is False
    assert result["escalated"] is True
    assert result["iterations_used"] == 3                 # stopped at the guard
    assert result["disposition"] == "escalated_human_review"
    assert any(e["action"] == "escalated_to_human" for e in result["audit_trail"])


def test_incomplete_report_also_escalates(make_workflow):
    incomplete = {**REPORT, "occurred_at": "", "severity": ""}
    result = make_workflow().run(incomplete)
    assert result["escalated"] is True   # required fields unconfirmable -> human


def test_audit_trail_emitted_and_chained(make_workflow):
    wf = make_workflow()
    result = wf.run(REPORT)
    assert result["audit_trail"]                         # structured trail returned
    assert AuditLog.verify(wf.settings.audit_log_path) is True
