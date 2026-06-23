"""Demo #2 — the agent swarm running end-to-end with a sub-agent failure.

Run from the care-os-ai/ directory:

    python demos/demo_swarm_failure.py

FAIL_AGENT=compliance forces the compliance sub-agent to fail. The orchestrator
continues, the other two agents complete, and the care plan marks the compliance
slice 'pending' (flagged for human review) instead of failing the whole intake.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from care_os.agents import IntakeOrchestrator
from care_os.audit import AuditLog
from care_os.config import Settings
from care_os.harness import build_harness

FORM = {
    "resident_name": "Mrs. Adeyemi",
    "date_of_birth": "1944-02-11",
    "state": "CA",
    "clinical_notes": "82F with hypertension and T2DM, on metformin and lisinopril. "
    "Penicillin allergy. Mild dementia.",
    "proposed_care_plan": "Daily vitals, fall risk assessment, medication management, "
    "weekly care conference schedule.",
    "emergency_contact_name": "Tunde Adeyemi",
    "emergency_contact_phone": "555-0142",
}


def main() -> None:
    settings = Settings(
        use_mock_provider=True,
        fail_agent="compliance",  # <-- the injected failure
        audit_log_path="demo_audit.jsonl",
    )

    print("=== Demo #2: intake swarm with a sub-agent failure ===")
    print(f"Injected failure: FAIL_AGENT={settings.fail_agent}\n")

    harness = build_harness(settings)
    try:
        orchestrator = IntakeOrchestrator(harness, settings, AuditLog(settings.audit_log_path))
        result = orchestrator.run(FORM)
    finally:
        harness.close()

    print(f"Overall status : {result['status']}")
    print(f"Completed      : {result['completed_agents']}")
    print(f"Failed         : {[f['agent'] for f in result['failed_agents']]}")
    print(f"Incomplete     : {result['incomplete']}")
    print("\nAssembled care plan (note the honestly-flagged compliance slice):")
    print(json.dumps(result["care_plan"], indent=2))


if __name__ == "__main__":
    main()
