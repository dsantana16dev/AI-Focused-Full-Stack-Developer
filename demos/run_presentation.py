"""Guided video walkthrough — teleprompter + runner in one.

Prints the narration to read on camera, pauses for Enter, then performs the
action (shows the README diagram / a source file's summary, or runs a demo).
You just read and press Enter.

    python demos/run_presentation.py            # pause between beats (recording)
    python demos/run_presentation.py --no-pause # run straight through (dry run)

The narration is in English (for the reviewer); the on-screen cues are in
Portuguese. This script is the single source of truth for the walkthrough — it
mirrors VIDEO_SCRIPT.md.
"""

from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NO_PAUSE = "--no-pause" in sys.argv


# --------------------------------------------------------------------------- #
# Presentation primitives
# --------------------------------------------------------------------------- #
def pause() -> None:
    if NO_PAUSE:
        return
    try:
        input("\n   ⏎  [Enter para continuar]\n")
    except EOFError:
        pass


def narrate(text: str) -> None:
    print("\n" + "=" * 70)
    print("  LER (narracao para a camara):")
    print("=" * 70)
    print(_indent(text.strip()))
    pause()


def show(title: str, body: str) -> None:
    print("\n" + "-" * 70)
    print(f"  MOSTRAR NO ECRA — {title}")
    print("-" * 70)
    print(body)
    pause()


def run_demo(title: str, args: list[str]) -> None:
    print("\n" + "#" * 70)
    print(f"#  CORRER — {title}")
    print("#" * 70)
    result = subprocess.run([sys.executable, *args], cwd=ROOT)
    if result.returncode != 0:
        print(f"\n[!] step failed (exit {result.returncode})")
        sys.exit(result.returncode)
    pause()


def _indent(text: str, prefix: str = "  > ") -> str:
    return "\n".join(prefix + line for line in text.splitlines())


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


# --------------------------------------------------------------------------- #
# The walkthrough
# --------------------------------------------------------------------------- #
def main() -> int:
    _clean_audit()

    # 0 — Intro
    narrate(
        "Hi, my name is Daniel Santana, and this is my walkthrough for the "
        "AI-Focused Full Stack Developer technical assessment — the AI layer I built "
        "for the residential-care CRM. I'll cover the architecture, then demonstrate the "
        "three required behaviors live: the harness handling a rate-limit, the agent swarm "
        "surviving a sub-agent failure, and the incident workflow hitting its loop guard."
    )

    # 1 — Architecture
    narrate(
        "The whole thing is built around one idea: the LLM is an unreliable network "
        "dependency, not a function call. So there's a single reusable harness, and every "
        "agent and workflow goes through it — nothing calls a provider SDK directly. "
        "Resilience and redaction are inherited, not re-implemented per caller."
    )
    show("README.md — architecture diagram", _readme_diagram())

    narrate(
        "The harness does five things on every call: it validates input and output against "
        "a Pydantic schema; it retries transient failures — 429s and 5xx — with "
        "exponential backoff and full jitter, honoring a server Retry-After; it has a "
        "circuit breaker per provider and model; a configurable timeout with a graceful "
        "fallback; and it logs everything with sensitive fields redacted. Here's the "
        "module that does it."
    )
    show("care_os/harness.py — what the harness does", _docstring("care_os/harness.py"))

    narrate(
        "One design choice I want to call out: control flow is deterministic code. The LLM "
        "is only used for the judgment steps — classification, validation, summarization. "
        "That keeps the orchestration fully testable without a live model."
    )

    narrate(
        "There are two providers behind one internal shape: a MockProvider that runs fully "
        "offline and is deterministic — that's what the demos and the 29 tests use — "
        "and an AnthropicProvider that calls Claude with forced tool use to get schema-valid "
        "JSON. The output is validated the same way regardless of which provider answered, "
        "so a fallback can't silently return a differently-shaped object."
    )
    show("care_os/providers.py — the provider abstraction", _docstring("care_os/providers.py"))

    # 2 — Demo 1
    narrate(
        "First demo: the harness handling a simulated rate-limit. I inject two 429s before "
        "the call succeeds, through a config flag — there's no special demo code path in "
        "the production logic."
    )
    run_demo("Demo #1: rate-limit retry", ["demos/demo_ratelimit.py"])
    narrate(
        "You can see the two retries — each 429 is classified as retryable, the harness "
        "backs off, and the first delay is exactly the Retry-After value because we honor "
        "the server hint as a floor. Then it recovers and returns a schema-validated result. "
        "And notice the logs are redacted — the resident's data never appears in plain text."
    )

    # 3 — Demo 2
    narrate(
        "Second demo: the intake swarm. An orchestrator coordinates three sub-agents — "
        "medical history, compliance, and family communication — each with a single "
        "responsibility and a typed contract. Crucially, only one agent writes any given "
        "field, so two agents can never produce contradictory facts. Now I'll force the "
        "compliance agent to fail."
    )
    run_demo("Demo #2: swarm with a sub-agent failure", ["demos/demo_swarm_failure.py"])
    narrate(
        "The compliance agent fails — but the orchestrator continues. The other two "
        "agents complete, and instead of aborting the whole intake, the care plan marks the "
        "compliance slice 'pending — flagged for human review'. That's graceful "
        "degradation per capability: a partial, honestly labeled result beats a hard failure "
        "on a care-facility floor."
    )

    # 4 — Demo 3
    narrate(
        "Third demo: the incident workflow. When staff file an incident, an LLM classifies "
        "it, we route it to the right regulatory path, and then we loop a validation step "
        "until all required fields are confirmed — bounded by a hard max-iteration guard. "
        "I'll force it to never converge."
    )
    run_demo("Demo #3: incident workflow loop guard", ["demos/demo_loop_guard.py"])
    narrate(
        "The validation never confirms, so the loop runs to its guard — three iterations "
        "— and then it escalates to a human reviewer instead of spinning forever. And "
        "every execution emits this structured JSON audit trail. It's hash-chained: each "
        "record references the previous record's hash, so any edit or deletion is detectable. "
        "That's both my debugging tool and the compliance artifact a care facility needs."
    )

    # 5 — Tests + close
    narrate(
        "Finally, the tests. Twenty-nine deterministic tests — sleep and the jitter RNG "
        "are injected, so there's no flakiness. Two I want to highlight: the harness rejects "
        "off-schema output rather than propagating it, and a non-retryable 400 is NOT retried "
        "— retrying a bad request is a real bug a naive 'called three times' test would "
        "have allowed. That second one is a test I had AI generate, rejected, and rewrote — "
        "it's written up in Section D."
    )
    run_demo("Test suite", ["-m", "pytest"])
    narrate(
        "To close: the security posture is schema validation on every call, PHI and secrets "
        "redacted from logs, a tamper-evident audit log, loop guards and human escalation to "
        "bound the agents. With more time I'd add full auth and rate limiting on the "
        "endpoints, a real secrets manager, and hardened prompt-injection defenses — "
        "documented in the README and Section C. The code and the written sections are all in "
        "the repo. Thanks for watching."
    )

    _clean_audit()
    print("\n" + "=" * 70)
    print("  Apresentacao concluida.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
