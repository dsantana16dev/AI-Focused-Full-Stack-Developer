# Section C — Authentication & Security Audit

> AI-Focused Full Stack Developer — Technical Assessment, Accodal
>
> **Consistency note:** this section describes the auth/security design of the Section B build (a FastAPI service wrapping the Anthropic API, with an LLM harness, an intake agent swarm, and an incident workflow). Keep the wording here in sync with what actually ships in the repo — the reviewer will cross-check.

---

## C1. Your Auth Architecture

**How API keys and secrets are stored, accessed, and rotated; how permissions are scoped to the minimum per service.**

**Storage — secrets never touch the repo.**
- No secret is ever committed. `.env` is git-ignored, and the repo ships a `.env.example` with key *names* only. A pre-commit secret scanner (e.g. `gitleaks` / `detect-secrets`) blocks accidental commits.
- **Local dev:** values live in a git-ignored `.env`.
- **Production:** values live in a managed secrets store (cloud provider Secret Manager, or Doppler/Vault) and are **injected as environment variables at runtime** — they're never baked into the image or the codebase.
- Secrets in scope: the **Anthropic API key** (plus a fallback **OpenAI key**), the database credentials, and any outbound integration credentials.

**Access — one typed config boundary, never logged.**
- All secrets are read through a single typed configuration object (Pydantic `BaseSettings`). Nothing in the code reads `os.environ` directly, so there's exactly one place secrets enter the system.
- Secrets are **never logged and never serialized into responses or error messages.** The structured logger has a redaction filter that masks known secret keys and sensitive fields, so a stack trace or a debug log can't leak a key.

**Rotation.**
- Keys live in the secrets manager precisely so they can be **rotated without a code change or redeploy** — update the secret, restart/roll the service, done.
- **Separate keys per environment** (dev / staging / prod) so a leaked dev key can't touch production data.
- Rotation policy: on a schedule, and immediately on any suspected compromise. Provider keys (Anthropic/OpenAI) are revoked-and-reissued from the provider console; the only change on our side is the secret value.

**Least-privilege scoping per service.**
- **Database:** the service connects with a DB user that has only the privileges it needs — write to the `results`/`audit` tables, read only the tables it consumes. No superuser, no broad `GRANT ALL`.
- **LLM provider:** a dedicated API key for this service only (not shared with other apps), so usage is attributable and revocable in isolation.
- **Internal API:** the endpoints that trigger intake/incident workflows require authentication (API key or signed token), and the agent swarm runs server-side with no client-exposed provider credentials — the browser/form never sees a provider key.
- **Network:** outbound egress is limited to the provider/integration endpoints actually needed, which also shrinks the SSRF blast radius.

---

## C2. Self-Conducted Security Audit

**Attack surfaces, what I mitigated, what I'd address first with more time, and audit logging for a compliance review.**

### Attack surfaces in this system

1. **Prompt injection (the #1 risk for an agentic build).** Intake forms and clinical notes are *untrusted input* that flows straight into LLM prompts. A crafted note could try to hijack a sub-agent, exfiltrate other residents' data, or push a contradictory care-plan decision.
2. **PHI/PII exposure.** This is health data. It can leak into logs, traces, error messages, the audit trail, or out to the LLM provider.
3. **Secret exposure** via logs, stack traces, or a committed `.env`.
4. **Excessive agency.** Agents can draft regulatory notifications and care-plan validations — actions with real-world consequences if fired without a human gate.
5. **Denial of wallet / runaway cost.** Unbounded loops or fan-out could exhaust tokens/budget — a financial DoS unique to LLM systems.
6. **Injection at integration boundaries** (SQL / command / SSRF) where agent output reaches a database or an outbound call.
7. **AuthN/AuthZ gaps** on the trigger endpoints — who is allowed to submit an intake or file an incident.
8. **Untrusted LLM output handled as trusted** — output rendered, executed, or written downstream without validation.

### What I mitigated in the build

- **Schema validation on every LLM call, input and output** (the harness enforces it). Malformed or unexpected output is rejected, not propagated — this also blunts a class of injection where the model is coaxed off-format.
- **Redaction in logs and traces** — sensitive fields are masked before anything is written (B1 requirement), keeping PHI and secrets out of the log store.
- **Secrets read through a single typed config boundary** (Pydantic `BaseSettings`), git-ignored and never logged; in production they live in a secrets manager injected as environment variables (see C1).
- **Loop guard** — the incident workflow's max-iteration guard directly mitigates runaway validation loops. The intake swarm has a fixed, non-recursive set of sub-agents (no unbounded fan-out). An explicit per-run token/cost budget cap is listed under "with more time" below.
- **Human escalation on low confidence / non-convergence** — bounds excessive agency: consequential actions don't auto-fire when the system is uncertain.

### What I'd address first with more time (honest prioritization)

1. **Hardened prompt-injection defenses.** Clearly delimit and label untrusted content in prompts, treat all LLM output as untrusted, constrain agents to an **allow-list of actions** rather than free-form tool use, and add an output-validation/guard pass. Explore a dual-LLM pattern (a privileged planner that never sees raw untrusted text, a quarantined worker that does).
2. **PII minimization before the provider call.** Redact or tokenize identifiers *before* sending to the LLM where the task allows, and use the provider's zero-retention / enterprise data terms so PHI isn't retained for training.
3. **Full AuthN/AuthZ + per-tenant rate limiting** on the trigger endpoints (a take-home typically ships this minimal).
4. **A written threat model + a dependency/SAST scan in CI** (e.g. `pip-audit`, `bandit`, Dependabot) to catch the surfaces this manual pass missed.
5. **Idempotency + durable persistence.** Idempotency keys on every side-effecting write — so a retried intake or incident can't double-create a record or double-send a regulatory notification — backed by a datastore accessed through a least-privilege DB user with parameterized queries at the persistence boundary. (This build keeps results in the response plus the append-only audit log; the typed config boundary is the seam where the datastore plugs in.)
6. **Per-run token / cost budget caps** to bound denial-of-wallet beyond the existing loop guard.

### Audit logging to satisfy a compliance review

A care-facility platform needs *who did what, to whom, when, and why* — reconstructable after the fact:

- **Structured, append-only event log.** One JSON record per meaningful event (intake processed, sub-agent decision, incident classified, regulatory route chosen, human escalation, final disposition).
- **Each record carries:** `timestamp`, `trace_id` (correlates the whole workflow), `actor` (user or agent id), `action`, `resource` (which resident/incident), `inputs`/`outputs` **with PHI redacted to the minimum needed**, `decision` + confidence, retries, and outcome.
- **Tamper-evidence:** an append-only store with a **hash chain** (each record references the previous record's hash) so deletion or edit is detectable.
- **Separation & access control:** the audit log lives separate from the application database, is write-only for the app, and read-restricted to compliance roles.
- **Retention policy** aligned to the relevant regulation, with the audit store itself covered by the same redaction and least-privilege rules as everything else.
- This is the same structured JSON audit trail the incident workflow already emits (B3) — the compliance artifact and the operational debugging tool are one and the same.
