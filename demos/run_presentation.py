"""Run the full presentation in one command — for the video walkthrough.

Runs the three demos and the test suite in order, with banners. By default it
pauses between sections so you can narrate; pass --no-pause for a continuous take.

    python demos/run_presentation.py            # pause between sections
    python demos/run_presentation.py --no-pause # run straight through
"""

from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

STEPS = [
    ("DEMO 1 — harness retrying a simulated rate-limit (429)", ["demos/demo_ratelimit.py"]),
    ("DEMO 2 — intake swarm with a sub-agent failure", ["demos/demo_swarm_failure.py"]),
    ("DEMO 3 — incident workflow hitting its loop guard", ["demos/demo_loop_guard.py"]),
    ("TESTS — full deterministic suite", ["-m", "pytest"]),
]


def banner(title: str) -> None:
    line = "#" * 64
    print(f"\n{line}\n#  {title:<58}#\n{line}")


def clean_audit() -> None:
    for name in ("audit_log.jsonl", "demo_audit.jsonl"):
        path = os.path.join(ROOT, name)
        if os.path.exists(path):
            os.remove(path)


def main() -> int:
    pause = "--no-pause" not in sys.argv
    clean_audit()

    for i, (title, args) in enumerate(STEPS):
        banner(title)
        result = subprocess.run([sys.executable, *args], cwd=ROOT)
        if result.returncode != 0:
            print(f"\n[!] step failed: {title} (exit {result.returncode})")
            return result.returncode
        if pause and i < len(STEPS) - 1:
            try:
                input("\n[Press Enter to continue to the next section...]")
            except EOFError:
                pass

    clean_audit()
    print("\nPresentation complete — all demos ran and the suite passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
