"""Demo #3 — the incident workflow hitting its loop guard.

Run from the care-os-ai/ directory:

    python demos/demo_loop_guard.py

FORCE_NO_CONVERGE makes the validation step never confirm all required fields, so
the loop runs to its max-iteration guard and escalates to a human reviewer. The
full structured JSON audit trail (hash-chained on disk) is printed.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from care_os.audit import AuditLog
from care_os.config import Settings
from care_os.harness import build_harness
from care_os.incident_workflow import IncidentWorkflow

REPORT = {
    "reporter": "nurse_amelia",
    "resident_name": "Mr. Okonkwo",
    "description": "Resident fell in the hallway near room 12 and has a bruise on the left arm.",
    "occurred_at": "2026-06-23T07:40",
    "severity": "medium",
}


def main() -> None:
    settings = Settings(
        use_mock_provider=True,
        force_no_converge=True,  # <-- the validation loop never converges
        max_incident_iterations=3,
        audit_log_path="demo_audit.jsonl",
    )

    print("=== Demo #3: incident workflow hitting its loop guard ===")
    print(f"Injected: FORCE_NO_CONVERGE=true, max_incident_iterations="
          f"{settings.max_incident_iterations}\n")

    harness = build_harness(settings)
    try:
        workflow = IncidentWorkflow(harness, settings, AuditLog(settings.audit_log_path))
        result = workflow.run(REPORT)
    finally:
        harness.close()

    print(f"Classification : {result['classification']['incident_type']} "
          f"(severity {result['classification']['severity']})")
    print(f"Route          : {result['route']}")
    print(f"Iterations used: {result['iterations_used']} / {result['max_iterations']}")
    print(f"Converged      : {result['converged']}")
    print(f"Escalated      : {result['escalated']}")
    print(f"Disposition    : {result['disposition']}")

    print("\nStructured JSON audit trail for this execution:")
    trail = [
        {"action": e["action"], "outcome": e["outcome"], "hash": e["hash"][:12] + "…"}
        for e in result["audit_trail"]
    ]
    print(json.dumps(trail, indent=2))

    intact = AuditLog.verify(settings.audit_log_path)
    print(f"\nOn-disk audit chain intact: {intact}")


if __name__ == "__main__":
    main()
