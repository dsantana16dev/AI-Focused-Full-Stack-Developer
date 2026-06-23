"""Family-communication sub-agent: drafts a plain-language welcome summary.

Reads the resident name + a non-clinical gist. Writes only the welcome message.
It deliberately avoids restating sensitive clinical detail — the family summary is
plain-language and reassuring, not a medical record.
"""

from __future__ import annotations

from typing import Any

from ..schemas import FamilyWelcome, IntakeForm
from .base import SubAgent


class FamilyCommunicationAgent(SubAgent):
    name = "family_communication"
    tool_name = "FamilyWelcome"
    output_schema = FamilyWelcome
    system = "You write warm, plain-language welcome notes for residents' families."

    def build_prompt(self, form: IntakeForm) -> str:
        return (
            f"Draft a short, warm welcome for the family of {form.resident_name}, "
            f"who is joining our care community in {form.state}. "
            "Use plain language; do not include clinical details or diagnoses."
        )

    def mock_response(self, form: IntakeForm) -> dict[str, Any]:
        name = form.resident_name
        return {
            "greeting": f"Welcome to our care community, {name}.",
            "plain_language_summary": (
                f"We are delighted to welcome {name}. Our team has completed the "
                "intake process and prepared an individual care plan. A care "
                "coordinator will reach out to walk you through next steps and "
                "answer any questions you may have."
            ),
        }
