"""Regulatory-compliance sub-agent: validates the care plan against state rules.

Reads only the proposed care plan + state. Writes only the compliance result.
The per-state requirement set is intentionally simple here (a real build would
load it from a rules service); the point is the contract and the wiring.
"""

from __future__ import annotations

from typing import Any

from ..schemas import ComplianceResult, IntakeForm
from .base import SubAgent

#: Minimum care-plan elements each state requires the plan to address.
_STATE_REQUIREMENTS: dict[str, list[str]] = {
    "CA": ["fall risk assessment", "medication management", "care conference schedule"],
    "NY": ["fall risk assessment", "medication management", "advance directive"],
    "TX": ["fall risk assessment", "medication management"],
}
_DEFAULT_REQUIREMENTS = ["fall risk assessment", "medication management"]


class ComplianceAgent(SubAgent):
    name = "compliance"
    tool_name = "ComplianceResult"
    output_schema = ComplianceResult
    system = "You validate residential-care plans against state regulatory requirements."

    def _requirements(self, state: str) -> list[str]:
        return _STATE_REQUIREMENTS.get(state.upper(), _DEFAULT_REQUIREMENTS)

    def build_prompt(self, form: IntakeForm) -> str:
        reqs = self._requirements(form.state)
        return (
            f"State: {form.state}. Required care-plan elements: {', '.join(reqs)}.\n"
            f"Proposed care plan:\n{form.proposed_care_plan}\n"
            "Return whether it is compliant and any missing requirements."
        )

    def mock_response(self, form: IntakeForm) -> dict[str, Any]:
        plan = form.proposed_care_plan.lower()
        missing = [r for r in self._requirements(form.state) if r not in plan]
        return {
            "compliant": not missing,
            "missing_requirements": missing,
            "notes": (
                "Care plan meets state requirements."
                if not missing
                else f"Care plan missing: {', '.join(missing)}."
            ),
        }
