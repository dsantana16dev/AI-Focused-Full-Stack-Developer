"""Live smoke test — one real Claude call through the harness.

Verifies the AnthropicProvider path end to end: forced tool use returns JSON that
passes the MedicalSummary schema, input validation runs, and the result is a typed
object. Requires a real key — set it in care-os-ai/.env (git-ignored):

    CARE_OS_ANTHROPIC_API_KEY=sk-ant-...
    CARE_OS_USE_MOCK_PROVIDER=false

Then run from the care-os-ai/ directory:

    python scripts/anthropic_smoke.py
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from care_os.config import Settings
from care_os.harness import LLMHarness
from care_os.providers import AnthropicProvider, build_provider
from care_os.schemas import IntakeForm, MedicalSummary

FORM = {
    "resident_name": "Mrs. Adeyemi",
    "date_of_birth": "1944-02-11",
    "state": "CA",
    "clinical_notes": (
        "82F with hypertension and type 2 diabetes, on metformin and lisinopril. "
        "Penicillin allergy. Mild dementia. Uses a walker; fall risk."
    ),
    "proposed_care_plan": "Daily vitals, fall risk assessment, medication management.",
    "emergency_contact_phone": "555-0142",
}


def main() -> int:
    settings = Settings()  # reads .env
    if not settings.anthropic_api_key:
        print("No CARE_OS_ANTHROPIC_API_KEY set. Add it to care-os-ai/.env first.")
        return 2

    # Force the real provider regardless of CARE_OS_USE_MOCK_PROVIDER.
    settings = settings.model_copy(update={"use_mock_provider": False})
    provider = build_provider(settings)
    if not isinstance(provider, AnthropicProvider):
        print(f"Expected AnthropicProvider, got {type(provider).__name__}")
        return 2

    print("=== Live Anthropic smoke test ===")
    print(f"Provider: {provider.key}\n")

    with LLMHarness(provider, settings) as harness:
        result = harness.run(
            prompt=(
                "Summarize these clinical notes into structured fields:\n"
                f"{FORM['clinical_notes']}"
            ),
            output_schema=MedicalSummary,
            tool_name="MedicalSummary",
            system="You summarize clinical notes for a residential care facility.",
            input_model=IntakeForm,
            input_payload=FORM,
        )

    assert isinstance(result, MedicalSummary)
    print("conditions :", result.conditions)
    print("medications:", result.medications)
    print("allergies  :", result.allergies)
    print("summary    :", result.summary)
    print("\nLIVE ANTHROPIC SMOKE TEST: PASS (schema-valid output from a real call)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
