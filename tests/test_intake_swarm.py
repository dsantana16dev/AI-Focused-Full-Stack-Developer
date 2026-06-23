"""Intake swarm tests — full run and graceful degradation (demo #2)."""

from __future__ import annotations

import pytest

from care_os.agents import IntakeOrchestrator
from care_os.audit import AuditLog
from care_os.providers import MockProvider

FORM = {
    "resident_name": "Mrs. Adeyemi",
    "date_of_birth": "1944-02-11",
    "state": "CA",
    "clinical_notes": "82F with hypertension and T2DM, on metformin. Penicillin allergy. Mild dementia.",
    "proposed_care_plan": "Daily vitals, fall risk assessment, medication management, weekly care conference schedule.",
    "emergency_contact_phone": "555-0142",
}


@pytest.fixture
def make_orchestrator(harness_factory, settings_factory):
    def make(**over):
        settings = settings_factory(**over)
        harness = harness_factory(settings=settings, provider=MockProvider(settings))
        return IntakeOrchestrator(harness, settings, AuditLog(settings.audit_log_path))

    return make


def test_full_swarm_completes(make_orchestrator):
    result = make_orchestrator().run(FORM)
    assert result["status"] == "complete"
    assert set(result["completed_agents"]) == {
        "medical_history", "compliance", "family_communication"
    }
    assert result["care_plan"]["compliance_check"]["compliant"] is True
    assert result["care_plan"]["medical_summary"]["conditions"]
    # single-writer: identity fields come from the orchestrator, not an agent
    assert result["care_plan"]["resident_name"] == "Mrs. Adeyemi"


def test_subagent_failure_degrades_gracefully(make_orchestrator):
    result = make_orchestrator(fail_agent="compliance").run(FORM)

    assert result["status"] == "partial"
    assert result["incomplete"] == ["compliance"]
    assert result["failed_agents"][0]["agent"] == "compliance"
    # compliance slice flagged pending, the rest still produced
    assert result["care_plan"]["compliance_check"]["status"] == "pending"
    assert result["care_plan"]["medical_summary"]["conditions"]
    assert result["care_plan"]["family_welcome"]["greeting"]


def test_audit_chain_intact_after_intake(make_orchestrator, settings_factory):
    orch = make_orchestrator()
    orch.run(FORM)
    assert AuditLog.verify(orch.settings.audit_log_path) is True
