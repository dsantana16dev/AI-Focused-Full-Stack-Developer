# Section D — AI-Assisted Testing & Developer Workflow

> AI-Focused Full Stack Developer — Technical Assessment, Accodal
>
> **Consistency note:** the examples below reference the Section B build (FastAPI service, LLM harness, intake swarm, incident workflow, Python + pytest). Once the repo is built, swap in the real file/test names so the reviewer can find them.

---

## D1. How You Test with AI

**How I used AI assistance to generate tests, review my own code, and surface edge cases for Section B — with at least one test I rejected or modified, and why.**

I use AI to *draft* tests fast and to *brainstorm* edge cases, but I treat every generated test as a proposal, not a result. The pattern I follow:

**1. Generate, then curate.** I ask Claude Code to generate a test suite for a unit (e.g. the harness retry logic) and then read every assertion. AI is good at covering the happy path and the obvious branches; it's weak at the *meaningful* assertions, so I rewrite those by hand.

**2. Use AI as an edge-case generator, not an oracle.** For the harness I explicitly prompted: *"list the failure modes of this retry function I might not have tested."* That surfaced cases worth keeping — a `Retry-After` header longer than the caller's deadline, a `429` on the very last allowed attempt, and a malformed-JSON response that passes HTTP-200 but fails schema validation. Those became real tests.

**3. Adversarial self-review.** Before I consider a module done, I paste it back and ask the model to argue *against* it: *"what's the strongest case that this code is wrong or insecure?"* That caught a redaction gap (a sensitive field nested inside a list wasn't being masked) that my own tests had missed.

### Example of a test I rejected and rewrote

**What the AI generated** (for the LLM harness): a test that called the harness against a mocked provider and asserted on the **exact response text**:

```python
# AI-generated — rejected
def test_medical_history_summary():
    result = harness.run(prompt=SAMPLE_NOTES)
    assert result == "Patient has hypertension and type 2 diabetes."
```

**Why I rejected it:** this is brittle and tests the wrong thing. LLM output is **non-deterministic** — a model/version/temperature change rephrases the sentence and the test goes red without anything actually being broken. Asserting on exact generated prose creates a flaky suite that the team learns to ignore, which is worse than no test.

**What I replaced it with:** assert on the **contract and the invariants**, not the prose. Mock the provider to return a known payload, and verify the harness *validates and shapes* it correctly:

```python
# Rewritten — tests the harness contract, deterministically
def test_medical_history_summary_conforms_to_schema(mock_provider):
    mock_provider.return_value = VALID_SUMMARY_PAYLOAD
    result = harness.run(prompt=SAMPLE_NOTES, schema=MedicalSummary)

    assert isinstance(result, MedicalSummary)        # output schema enforced
    assert result.conditions                         # required field populated
    assert "ssn" not in caplog.text                  # sensitive fields redacted in logs

def test_harness_rejects_offschema_output(mock_provider):
    mock_provider.return_value = {"unexpected": "shape"}
    with pytest.raises(SchemaValidationError):        # bad output is caught, not propagated
        harness.run(prompt=SAMPLE_NOTES, schema=MedicalSummary)
```

The deterministic, behavior-level assertions (schema enforced, required fields present, redaction working, off-schema output rejected) are what actually protect the system. The exact wording of the summary is the model's job, not the test's.

**A second one I modified:** an AI-generated retry test asserted only that the function was *called 3 times*, but it mocked away `sleep`, so it never verified the backoff grew — and it had **no negative case**. I added an assertion that a non-retryable `400` is **not** retried (it should fail immediately), because retrying a bad request is a real bug the original test would have happily allowed.

The throughline: **AI accelerates writing tests, but I own deciding what "correct" means.** I reject tests that assert on non-deterministic output, that test the mock instead of the code, or that lack the negative/failure cases — which is exactly where the value of a test for an AI system lives.

---

## D2. Your Developer Agent OS

**The AI tools I use at each stage of the lifecycle, how I chain them, and how I verify AI-generated work rather than blindly accepting it.**

My setup treats AI as a fast pair-programmer with a short leash: it drafts, I verify against something objective (a test, a type-checker, the running system) before anything lands.

| Stage | Tools | How I use them |
|---|---|---|
| **Planning** | Claude Code (plan mode) / chat | Talk through the architecture before writing code. Produce a short spec / ADR — module boundaries, the harness contract, the agent ownership map. AI is a thinking partner here, not a code generator. |
| **Scaffolding** | Claude Code | Generate the boring boilerplate fast — FastAPI app structure, Pydantic models, the harness skeleton, the test layout. High-leverage, low-risk: it's structure, easy to eyeball. |
| **Coding** | Claude Code (primary), Copilot (inline autocomplete) | Claude Code for whole functions/modules with full file context; Copilot for line-level completion while typing. I keep diffs small so each change is reviewable. |
| **Reviewing** | Claude Code adversarial self-review + `ruff`, `mypy`, `bandit`, `gitleaks` | Ask the model to argue the code is wrong/insecure (see D1). Then deterministic tools: `ruff` (lint), `mypy` (types), `bandit` (security), `gitleaks` (secrets) in pre-commit. |
| **Testing** | Claude Code to draft, me to curate, `pytest` to run | AI drafts the suite and brainstorms edge cases; I rewrite the assertions and add the negative cases. `pytest` + coverage is the source of truth. |
| **Deploying** | Claude Code for CI/Docker config; GitHub Actions | AI writes the first-pass `Dockerfile` and GitHub Actions workflow; I review and run them. CI gate: lint + types + tests + security scan must pass. |

**How the chain holds together (and why it's not a free-for-all):**

- **Plan → small diff → verify, in a loop.** I don't let AI write large multi-file changes I can't review. Each step ends at something I can check.
- **Git is the safety net.** Frequent commits on a branch; AI-generated changes are isolated so I can revert cleanly. Nothing AI wrote reaches `main` without passing CI and a human read.
- **Every AI change meets an objective gate before it's trusted:** it has to pass types (`mypy`), pass tests (`pytest`), pass the security scans, and — for anything non-trivial — survive me running it against the actual system.

**How I verify rather than blindly accept — concretely:**
1. **Read every line.** If I can't explain why a line is there, it doesn't ship. AI is great at confident, wrong-looking-right code (off-by-one in backoff, a swallowed exception, a subtly wrong default) — reading catches it.
2. **Make it prove itself with a test or a run.** Behavior claims get a deterministic test or a live execution; I don't take "this handles the rate-limit case" on faith — I trigger a simulated `429` and watch the breaker trip (which is literally what the Section B video has to demonstrate).
3. **Adversarial pass on security-sensitive code.** Anything touching secrets, PHI redaction, or auth gets the "argue this is insecure" prompt plus `bandit`/`gitleaks`, because that's where a silent AI mistake is most expensive.
4. **Type the boundaries.** Strong Pydantic/`mypy` typing turns a lot of "the AI got the shape wrong" into a compile-time error instead of a production incident.

The principle: **AI raises my throughput, not my standards.** It writes the first draft of almost everything; an objective check — a type, a test, or the running system — decides whether that draft is correct.
