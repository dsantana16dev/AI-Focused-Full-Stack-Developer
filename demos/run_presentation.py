"""Presentation runner — shows everything that gets demonstrated, in order.

No narration here (read that from VIDEO_SCRIPT.md). This script only puts the
demonstrated artifacts on screen and pauses for Enter between them: the README
architecture diagram, the harness.py and providers.py summaries (read live from
the files), then the three demos and the test suite.

    python demos/run_presentation.py            # pause between steps (recording)
    python demos/run_presentation.py --no-pause # run straight through (dry run)
"""

from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_PAUSE = "--no-pause" in sys.argv


def pause() -> None:
    if NO_PAUSE:
        return
    try:
        input("\n   [Enter para continuar]\n")
    except EOFError:
        pass


def show(title: str, body: str) -> None:
    print("\n" + "-" * 70)
    print(f"  {title}")
    print("-" * 70)
    print(body)
    pause()


def run_demo(title: str, args: list[str]) -> None:
    print("\n" + "#" * 70)
    print(f"#  {title}")
    print("#" * 70)
    result = subprocess.run([sys.executable, *args], cwd=ROOT)
    if result.returncode != 0:
        print(f"\n[!] step failed (exit {result.returncode})")
        sys.exit(result.returncode)
    pause()


def _clean_audit() -> None:
    for name in ("audit_log.jsonl", "demo_audit.jsonl"):
        path = os.path.join(ROOT, name)
        if os.path.exists(path):
            os.remove(path)


def _docstring(rel_path: str) -> str:
    """Return the top module docstring of a source file (stays in sync)."""
    text = open(os.path.join(ROOT, rel_path), encoding="utf-8").read()
    i = text.find('"""')
    if i == -1:
        return f"(no docstring found in {rel_path})"
    j = text.find('"""', i + 3)
    return text[i + 3 : j].strip()


def _readme_diagram() -> str:
    """Return the fenced architecture diagram from the README."""
    text = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    k = text.find("## Architecture")
    if k == -1:
        return "(architecture section not found)"
    start = text.find("```", k)
    end = text.find("```", start + 3)
    return text[start + 3 : end].strip("\n")


def main() -> int:
    _clean_audit()

    # Architecture — show the diagram and the two key modules' summaries.
    show("ARQUITETURA — README.md (diagrama)", _readme_diagram())
    show("ARQUITETURA — care_os/harness.py", _docstring("care_os/harness.py"))
    show("ARQUITETURA — care_os/providers.py", _docstring("care_os/providers.py"))

    # Demos — the three required video moments.
    run_demo("DEMO 1 — harness retrying a simulated rate-limit (429)", ["demos/demo_ratelimit.py"])
    run_demo("DEMO 2 — intake swarm with a sub-agent failure", ["demos/demo_swarm_failure.py"])
    run_demo("DEMO 3 — incident workflow hitting its loop guard", ["demos/demo_loop_guard.py"])

    # Tests.
    run_demo("TESTES — full deterministic suite", ["-m", "pytest"])

    _clean_audit()
    print("\n" + "=" * 70)
    print("  Apresentacao concluida.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
