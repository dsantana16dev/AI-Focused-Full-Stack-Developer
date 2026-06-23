"""Demo #1 — the harness handling a simulated rate-limit error.

Run from the care-os-ai/ directory:

    python demos/demo_ratelimit.py

The MockProvider raises N synthetic 429s before succeeding. Watch the harness
classify them as retryable, back off with jitter (honoring Retry-After as a
floor), and finally return a schema-validated result.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from care_os.config import Settings
from care_os.harness import LLMHarness
from care_os.providers import MockProvider
from care_os.schemas import MedicalSummary

SAMPLE = "82F with hypertension and T2DM, on metformin. Penicillin allergy."


def main() -> None:
    settings = Settings(
        use_mock_provider=True,
        simulate_ratelimit=True,
        simulate_ratelimit_failures=2,  # two 429s, then success
        max_retry_attempts=4,
        retry_base_delay=0.4,
        retry_max_delay=4.0,
    )

    provider = MockProvider(settings)
    provider.set_response(
        "MedicalSummary",
        {
            "conditions": ["hypertension", "type 2 diabetes"],
            "medications": ["metformin"],
            "allergies": ["penicillin"],
            "summary": "Stable; monitored for HTN and T2DM.",
        },
    )

    print("=== Demo #1: harness retry under simulated rate-limit (429) ===")
    print(f"Configured: {settings.simulate_ratelimit_failures} forced 429s, "
          f"max {settings.max_retry_attempts} attempts, base delay {settings.retry_base_delay}s\n")

    with LLMHarness(provider, settings) as harness:
        result = harness.run(
            prompt=f"Summarize these clinical notes: {SAMPLE}",
            output_schema=MedicalSummary,
            tool_name="MedicalSummary",
            system="Summarize clinical notes.",
        )

    print("\nFinal validated result:")
    print(f"  conditions : {result.conditions}")
    print(f"  medications: {result.medications}")
    print(f"  allergies  : {result.allergies}")
    print("\nThe two llm_retry lines above show backoff; llm_success shows recovery.")


if __name__ == "__main__":
    main()
