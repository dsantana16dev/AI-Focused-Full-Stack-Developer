"""Intake orchestrator: coordinates the swarm and degrades gracefully.

Topology is hub-and-spoke: the orchestrator holds the shared state and calls each
worker; workers return typed JSON and never talk to each other. If any sub-agent
fails, the orchestrator continues and records exactly what is incomplete, then
assembles the care plan with a single writer per field — the compliance slice is
marked ``pending`` rather than blocking the whole intake (Section A1/A2/B2).
"""

from __future__ import annotations

import uuid
from typing import Any

from ..audit import AuditLog
from ..config import Settings, get_settings
from ..harness import LLMHarness, build_harness
from ..providers import MockProvider
from ..schemas import IntakeForm, NonRetryableProviderError
from .base import SubAgent
from .compliance import ComplianceAgent
from .family_comm import FamilyCommunicationAgent
from .medical_history import MedicalHistoryAgent


class IntakeOrchestrator:
    def __init__(
        self,
        harness: LLMHarness | None = None,
        settings: Settings | None = None,
        audit: AuditLog | None = None,
        agents: list[SubAgent] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.harness = harness or build_harness(self.settings)
        self.audit = audit or AuditLog(self.settings.audit_log_path)
        self.agents = agents or [
            MedicalHistoryAgent(),
            ComplianceAgent(),
            FamilyCommunicationAgent(),
        ]

    def run(self, form: IntakeForm | dict[str, Any]) -> dict[str, Any]:
        form = IntakeForm.model_validate(form)
        trace_id = uuid.uuid4().hex
        resource = form.resident_name

        def record(action: str, *, payload: Any = None, outcome: str | None = None) -> None:
            self.audit.append(
                trace_id=trace_id, action=action, resource=resource,
                actor="intake_orchestrator", payload=payload, outcome=outcome,
            )

        record("intake_received", payload=form.model_dump(), outcome="received")

        if isinstance(self.harness.provider, MockProvider):
            _seed_mock(self.harness.provider, self.agents, form, self.settings)

        results: dict[str, dict[str, Any] | None] = {}
        completed: list[str] = []
        failed: list[dict[str, str]] = []

        # Run each worker; one worker's failure never aborts the others.
        for agent in self.agents:
            record("subagent_started", outcome=agent.name)
            try:
                output = agent.run(self.harness, form, request_id=trace_id)
                results[agent.name] = output.model_dump()
                completed.append(agent.name)
                record("subagent_succeeded", payload=results[agent.name], outcome=agent.name)
            except Exception as exc:  # graceful degradation
                results[agent.name] = None
                failed.append({"agent": agent.name, "error": str(exc)})
                record("subagent_failed", payload={"error": str(exc)}, outcome=agent.name)

        incomplete = [name for name, value in results.items() if value is None]
        status = "complete" if not failed else "partial"
        care_plan = self._assemble(form, results)

        record(
            "intake_complete",
            payload={"status": status, "incomplete": incomplete},
            outcome=status,
        )

        return {
            "trace_id": trace_id,
            "resident": resource,
            "status": status,
            "completed_agents": completed,
            "failed_agents": failed,
            "incomplete": incomplete,
            "results": results,
            "care_plan": care_plan,
        }

    def _assemble(
        self, form: IntakeForm, results: dict[str, dict[str, Any] | None]
    ) -> dict[str, Any]:
        """Single writer per field. Missing slices are honestly flagged, not faked."""
        compliance = results.get("compliance")
        return {
            # orchestrator-owned identity fields
            "resident_name": form.resident_name,
            "state": form.state,
            # medical-history-owned
            "medical_summary": results.get("medical_history")
            or {"status": "pending", "reason": "medical-history agent unavailable"},
            # compliance-owned (degrade per-capability, don't block intake)
            "compliance_check": compliance
            or {"status": "pending", "reason": "compliance agent unavailable — flagged for human review"},
            # family-communication-owned
            "family_welcome": results.get("family_communication")
            or {"status": "pending", "reason": "family-communication agent unavailable"},
        }


def _seed_mock(
    provider: MockProvider,
    agents: list[SubAgent],
    form: IntakeForm,
    settings: Settings,
) -> None:
    """Register each agent's deterministic output, or a failure for FAIL_AGENT."""
    for agent in agents:
        if settings.fail_agent and _matches(agent.name, settings.fail_agent):
            provider.set_response(agent.tool_name, _make_raiser(agent.name))
        else:
            provider.set_response(agent.tool_name, _bind(agent, form))


def _bind(agent: SubAgent, form: IntakeForm):
    def respond(_prompt: str) -> dict[str, Any]:
        return agent.mock_response(form)

    return respond


def _make_raiser(agent_name: str):
    def raise_failure(_prompt: str) -> dict[str, Any]:
        raise NonRetryableProviderError(
            f"injected failure for {agent_name} sub-agent (demo)", status_code=500
        )

    return raise_failure


def _matches(agent_name: str, fail_token: str) -> bool:
    token = fail_token.strip().lower()
    return bool(token) and token in agent_name.lower()


def build_intake_orchestrator(settings: Settings | None = None) -> IntakeOrchestrator:
    return IntakeOrchestrator(settings=settings)
