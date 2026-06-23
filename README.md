# Care-OS AI Layer

The AI layer of a CRM / operating system for residential care facilities. Built for
the Accodal AI-Focused Full Stack Developer technical assessment (Section B).

It is three things:

1. **A reusable LLM harness** every agent calls — schema validation, retry with
   backoff, a circuit breaker, a timeout with graceful fallback, and redacted logging.
2. **A resident-intake agent swarm** — an orchestrator coordinating three sub-agents
   that tolerates partial failure.
3. **A dynamic incident-reporting workflow** — classify → route → a bounded validation
   loop → human escalation, emitting a hash-chained JSON audit trail.

Everything runs **offline by default** on a deterministic `MockProvider` — no API key
needed to run the app, the demos, or the tests. The real `AnthropicProvider` (Claude
via forced tool use) is one config flag away.

---

## Quick start

```bash
cd care-os-ai
python -m pip install -r requirements.txt

# Run the three demos (each reproduces one required video moment):
python demos/demo_ratelimit.py        # harness retrying a simulated rate-limit (429)
python demos/demo_swarm_failure.py    # swarm running with a sub-agent failure
python demos/demo_loop_guard.py       # incident workflow hitting its loop guard

# …or run all three demos + the test suite in one go (used for the walkthrough):
python demos/run_presentation.py --no-pause   # omit the flag to pause between sections

# Run the API:
uvicorn care_os.api:app --reload      # then POST /intake, POST /incident

# Run the tests:
python -m pytest
```

No `.env` is required. To use real Claude calls instead of the mock, copy
`.env.example` to `.env`, set `CARE_OS_ANTHROPIC_API_KEY`, and set
`CARE_OS_USE_MOCK_PROVIDER=false`.

---

## The three required video moments → one command each

| Required demonstration | Command | What you see |
|---|---|---|
| Harness handling a simulated rate-limit | `python demos/demo_ratelimit.py` | Two `429`s classified as retryable, exponential backoff with jitter (honoring `Retry-After`), then `llm_success` |
| Agent swarm with a sub-agent failure | `python demos/demo_swarm_failure.py` | Compliance agent fails; orchestrator continues, other agents complete, care plan marks compliance `pending` |
| Incident workflow hitting its loop guard | `python demos/demo_loop_guard.py` | Validation never converges → stops at `max_incident_iterations` → escalates to human; prints the hash-chained audit trail |

Each demo injects its fault through configuration (`CARE_OS_SIMULATE_RATELIMIT`,
`CARE_OS_FAIL_AGENT`, `CARE_OS_FORCE_NO_CONVERGE`) — there are no special "demo-only"
code paths in the production logic. The same flags work on the API.

---

## Architecture

```
                          ┌──────────────────────────────┐
   POST /intake  ───────► │      IntakeOrchestrator       │
                          │  (hub-and-spoke, single-writer)│
                          └───┬──────────┬──────────┬──────┘
                              │          │          │
                     medical_history  compliance  family_communication   (sub-agents)
                              │          │          │
                              └──────────┴──────────┘
                                         │  every call goes through…
                                         ▼
   POST /incident ──► IncidentWorkflow ──► ┌──────────────────────────┐
        classify→route→validate-loop→     │        LLMHarness         │
        escalate                          │  validate in/out · retry  │
                                          │  + backoff · breaker ·    │
                                          │  timeout+fallback · redact│
                                          └────────────┬─────────────┘
                                                       │
                                            ┌──────────┴──────────┐
                                            │   Provider (one      │
                                            │   internal shape)    │
                                            │  Mock  |  Anthropic  │
                                            └─────────────────────┘

   Every meaningful event ─────────────────► AuditLog (append-only JSONL, hash-chained)
```

### Modules (`care_os/`)

| File | Responsibility |
|---|---|
| `config.py` | Single typed config boundary (Pydantic `BaseSettings`, `CARE_OS_*`). The only place env/secrets are read. |
| `schemas.py` | Typed input/output contracts + the harness exception hierarchy. |
| `logging_redaction.py` | Structured logging + recursive redaction of sensitive fields (incl. nested-in-list). |
| `breaker.py` | Circuit breaker per `provider+model` (closed → open → half-open) with an injectable clock. |
| `providers.py` | `Provider` interface · `MockProvider` (offline + fault injection) · `AnthropicProvider` (forced tool use). |
| `harness.py` | **The reusable harness (B1).** Validation, retry/backoff/jitter, breaker, timeout+fallback, redacted logging. |
| `audit.py` | Append-only, hash-chained JSONL audit log with tamper-evident `verify()`. |
| `incident_workflow.py` | **The incident workflow (B3).** classify → route → bounded validation loop → escalation → audit trail. |
| `agents/` | **The intake swarm (B2).** `orchestrator.py` + `medical_history.py`, `compliance.py`, `family_comm.py`, `base.py`. |
| `api.py` | FastAPI surface: `POST /intake`, `POST /incident`, `GET /health`, `GET /audit/verify`. |

### Key design decisions

- **The harness is the only way to talk to an LLM.** Every agent and workflow calls
  `LLMHarness.run(...)`; nothing calls a provider SDK directly. Resilience and redaction
  are inherited, not re-implemented per caller.
- **Control flow is deterministic code; the LLM is used only for judgment steps**
  (classification, validation, summarization). This keeps the orchestration testable
  without a live model.
- **One internal request/response shape, validated regardless of provider**, so a
  fallback provider can't silently return a differently-shaped object.
- **Single writer per field.** Each intake sub-agent owns one slice of the care plan;
  the orchestrator owns identity. Two agents never author the same fact — that designs
  out the most common source of contradictory multi-agent output.
- **Graceful degradation per capability.** A failed sub-agent doesn't abort intake; its
  slice is flagged `pending` for human review.
- **Loop guard + escalation, not just a cap.** The incident validation loop is bounded
  by `max_incident_iterations`; non-convergence escalates to a human and is audited.
- **The audit trail is both the debugging tool and the compliance artifact** — one
  hash-chained JSON record per event, PHI redacted before write.

---

## Resilience details (Section B1)

- **Error classification before retry.** `429` / `5xx` / connection / read-timeout →
  retryable; `400/401/403/404` → fail fast (retrying hides a real bug).
- **Exponential backoff with full jitter**, capped, and honoring a server `Retry-After`
  as a floor.
- **Circuit breaker per provider+model** — sustained failures trip it open and
  short-circuit calls during a cooldown instead of piling onto a dead provider.
- **Configurable per-call timeout** with an optional `fallback` for graceful degradation.
- **Redacted logging** — sensitive fields are masked before anything is written; raw
  prompts (which carry PHI) are never logged.

---

## Testing

```bash
python -m pytest      # 29 tests
```

Tests are deterministic — `sleep` and the jitter RNG are injected, and the audit log
writes to a tmp dir. Highlights: the harness rejects off-schema output, does **not**
retry a `400`, grows its backoff, honors `Retry-After`, falls back on timeout, and
short-circuits on an open breaker; redaction masks a field nested inside a list; the
audit chain detects tampering; the swarm degrades gracefully; the incident loop escalates
at its guard. See `Section-D-Testing-DevWorkflow.md` for how AI was used to generate and
critique these (including a generated test that was rejected and rewritten).

---

## Written deliverables

The assessment's written sections accompany this repo (in `docs/`):

- `Section-A-Conceptual.md` — provider resilience, agent design, n8n vs custom code.
- `Section-C-Security.md` — auth architecture + self-audit (matches this build).
- `Section-D-Testing-DevWorkflow.md` — AI-assisted testing + developer workflow.
- `Section-E-Behavioral.md` — behavioral answers.

---

## Out of scope (and why)

Deliberately not built for a time-boxed take-home, documented here and in Section C as
"what I'd add with more time":

- Full AuthN/AuthZ + per-tenant rate limiting on the trigger endpoints.
- A real secrets manager (the typed config boundary is the seam where it plugs in).
- Hardened prompt-injection defenses (dual-LLM / allow-listed actions) and PII
  minimization before the provider call.
- A persistent datastore (results live in the response + the audit log here).
- SAST / dependency scanning in CI.

---

## Configuration reference

All settings are `CARE_OS_*` env vars (see `.env.example`). The resilience knobs
(`MAX_RETRY_ATTEMPTS`, `RETRY_BASE_DELAY`, `BREAKER_FAILURE_THRESHOLD`,
`REQUEST_TIMEOUT_SECONDS`, …) and the fault-injection flags
(`SIMULATE_RATELIMIT`, `FAIL_AGENT`, `FORCE_NO_CONVERGE`) are all documented there.
