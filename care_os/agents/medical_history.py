"""Medical-history sub-agent: parses and summarizes clinical notes.

Reads only the clinical notes. Writes only the medical summary.
"""

from __future__ import annotations

from typing import Any

from ..schemas import IntakeForm, MedicalSummary
from .base import SubAgent

_CONDITIONS = {
    "diabetes": ["diabetes", "t2dm", "t1dm"],
    "hypertension": ["hypertension", "htn", "high blood pressure"],
    "dementia": ["dementia", "alzheimer"],
    "COPD": ["copd", "emphysema"],
    "congestive heart failure": ["chf", "heart failure"],
    "osteoarthritis": ["arthritis", "osteoarthritis"],
    "atrial fibrillation": ["afib", "atrial fibrillation"],
}
_MEDS = ["metformin", "insulin", "lisinopril", "donepezil", "warfarin", "furosemide"]
_ALLERGENS = ["penicillin", "sulfa", "peanut", "latex", "aspirin"]


class MedicalHistoryAgent(SubAgent):
    name = "medical_history"
    tool_name = "MedicalSummary"
    output_schema = MedicalSummary
    system = "You are a clinical note summarizer for a residential care facility."

    def build_prompt(self, form: IntakeForm) -> str:
        return (
            "Summarize the resident's clinical notes into structured fields.\n"
            f"Clinical notes:\n{form.clinical_notes}\n"
            "Return conditions, medications, allergies, and a short plain summary."
        )

    def mock_response(self, form: IntakeForm) -> dict[str, Any]:
        text = form.clinical_notes.lower()
        conditions = [
            label for label, kws in _CONDITIONS.items() if any(k in text for k in kws)
        ]
        medications = [m for m in _MEDS if m in text]
        allergies = [a for a in _ALLERGENS if a in text]
        summary = (
            f"Resident presents with {', '.join(conditions) or 'no charted chronic conditions'}."
            + (f" Allergies: {', '.join(allergies)}." if allergies else "")
        )
        return {
            "conditions": conditions,
            "medications": medications,
            "allergies": allergies,
            "summary": summary,
        }
