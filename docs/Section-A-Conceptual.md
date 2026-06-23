# Section A — Conceptual Questions

> AI-Focused Full Stack Developer — Technical Assessment, Accodal

---

## A1. AI Provider Resilience

**How I design fallback and retry logic when an LLM provider (Anthropic, OpenAI) goes down or hits severe rate limits in production.**

I treat the LLM provider as an unreliable network dependency, not a function call. The resilience lives in three layers, all inside the reusable harness so every agent inherits it for free.

**1. Retry layer (transient failures).**
I classify the error before deciding to retry:

- **Retryable:** `429` (rate limit), `500/502/503/504`, connection resets, and read timeouts.
- **Non-retryable:** `400/422` (bad request / schema), `401/403` (auth/permission). Retrying these just burns budget and hides a real bug — they fail fast and surface.

For retryable errors I use **exponential backoff with full jitter** (`base * 2^attempt`, randomized) to avoid a thundering herd when a provider recovers, and I **honor the `Retry-After` / `anthropic-ratelimit-*` headers** when present instead of guessing. Retries are capped (3–5) and bounded by a total deadline, so a request can't retry past the caller's timeout.

**2. Circuit breaker (sustained failures).**
Per-provider **and per-model** breaker with three states — *closed → open → half-open*. It trips to *open* when the failure rate over a sliding window crosses a threshold, short-circuits calls during a cooldown (failing fast instead of piling up requests on a dead provider), then sends a few *half-open* probes before closing again. This is what stops a provider outage from cascading into thread/connection exhaustion across the whole system. (`pybreaker`-style, but I usually wrap it myself so I can key the breaker by `provider+model` and emit metrics on every state change.)

**3. Fallback / routing (provider down).**
When the primary breaker is open, the harness routes to a fallback chain:

1. **Same task, different provider** — Anthropic → OpenAI. This requires a provider-abstraction layer: one internal request/response schema, adapters that translate tool-calling formats, and **output-schema validation applied regardless of which provider answered**, so a fallback can't silently return a differently-shaped object.
2. **Degrade the model** — drop to a smaller/cheaper model for the same provider if it's a capacity issue, not a full outage.
3. **Deterministic fallback** — a templated or cached response for the steps where that's acceptable.

**User-facing degradation plan (the care-CRM context).**
The rule is *never block the human and never silently drop work*. Concretely:

- Switch from synchronous to **queued/async**: accept the intake, return "processing", and complete when the provider recovers — backed by **idempotency keys** so retries never duplicate a resident record or a regulatory notification.
- **Degrade per capability, not all-or-nothing.** If the compliance sub-agent is unavailable, I still complete intake and mark the care plan `compliance_check: pending`, flagged for a human. A partial, honestly-labeled result beats a hard failure on a care-facility floor.
- Surface **honest status** in the UI ("AI summary delayed — provider issue") rather than a spinner or a fake success.

**Observability tie-in:** every retry, breaker trip, and fallback hop is a metric + structured log, so degradation is visible on a dashboard and alertable before a user reports it.

---

## A2. Agent & Sub-Agent Design Principles

**How I decide what each sub-agent owns, how agents communicate, and how I prevent runaway loops or contradicting outputs — plus observability.**

**Ownership — single responsibility, bounded by data and permissions.**
Each sub-agent owns exactly one task with an explicit typed input/output contract. I decompose along two lines: the **domain boundary** (medical-history vs compliance vs family-communication) and the **data/permission it needs** (least privilege). In the intake swarm: the medical-history agent only *reads* clinical notes; the compliance agent only reads the care plan + state rules. Crucially, **only one agent writes a given piece of state** — a single writer per field. Most contradictions in multi-agent systems come from two agents being allowed to author the same fact, so I design that out structurally.

**Communication — orchestrator/worker, structured messages.**
I use a **hub-and-spoke (orchestrator → workers)** topology, not free peer-to-peer chatter. Peer-to-peer NL conversation between agents is the main source of runaway loops and drift. Sub-agents return **typed JSON** to the orchestrator, which holds the shared state (a blackboard) and reconciles. **Control flow lives in deterministic code; the LLM is used only for the judgment steps inside each node.** That keeps the system debuggable and testable — I can unit-test the orchestration without calling a model.

**Preventing runaway loops and contradictions.**

- **Hard guards in code, not in the prompt:** max-iteration counter, max sub-agent depth/fan-out, and a per-run **budget cap** (tokens / cost / wall-clock). The terminating condition is checked in code, never left to the model to "decide it's done."
- **No unbounded spawning** — an agent cannot recursively create children without a depth limit.
- **Idempotency** on every external side effect so a retried step doesn't double-fire.
- **Contradiction handling:** single source of truth + schema validation, then an **arbitration step** — the orchestrator (or a dedicated judge agent) reconciles conflicting outputs, using confidence scores, and **escalates to a human when confidence is low or two agents genuinely disagree.** This is exactly the "escalate if the loop doesn't converge" requirement in the incident workflow.
- **Partial-failure tolerance:** if a sub-agent fails, the orchestrator continues and records *what is incomplete* rather than aborting the whole run.

**Observability.**
Distributed tracing is the backbone. Every agent invocation is a **span** under one `trace_id` that correlates the entire workflow (OpenTelemetry-style; Langfuse/LangSmith are good drop-ins for LLM-specific traces). For each call I capture: inputs/outputs (**with sensitive fields redacted**), token usage and cost, latency, retry count, breaker state, the decision taken, and final disposition. Each run emits a **structured JSON audit trail** — which doubles as the compliance artifact the care domain needs (and the deliverable in Section B3). Runs are **replayable** from the logged inputs, and I keep an offline eval set to score quality regressions rather than only watching production.

---

## A3. Workflow Automation vs Custom Code

**When I reach for a managed tool (n8n / Make) vs writing a custom orchestration service, and the signals to switch.**

My default is: **start on a managed tool to find the shape of the workflow, move the hard logic to code once the constraints become real.** They're not mutually exclusive — the best setup is usually hybrid.

**Reach for n8n / Make when:**

- It's **glue work** over standard connectors (Gmail, Sheets, Slack, webhooks, a CRM).
- Logic is **mostly linear**, low branching, low volume.
- **Non-engineers need to see or tweak it** — a marketing or ops person can read the canvas.
- You want to **prototype fast** and the cost of an occasional failure is low.

**Switch to a custom orchestration service when these signals appear:**

- **Complex control flow** — loops with guards, fan-out concurrency, conditional branching that turns the visual graph into unreadable spaghetti.
- **Testability** — you need unit/integration tests, CI, version control, and code review on the logic. You can't meaningfully diff or test a SaaS node graph.
- **Reliability guarantees** — idempotency, transactions, fine-grained error handling and retries you control.
- **Security & compliance** — PII redaction, audit logging, least-privilege secret handling. Hard to enforce inside a hosted node editor, and critical in a care/health context.
- **Reuse** — when the same LLM harness (retry, schema validation, observability) must behave identically across many flows, it belongs in a shared library, not copy-pasted into nodes.
- **Cost / lock-in at scale**, and latency/throughput requirements the platform can't meet.

**Real tradeoff from my own work.**
I've built a **lead-intake pipeline on n8n** — an inbound messaging/webhook channel feeding a CRM, with light enrichment and a notification step. Connectors plus a visual canvas that non-engineers can adjust themselves is exactly the right call there; rewriting it in code would be pure overhead. But for a **back-office orchestration service** — coordinating automations across several downstream systems with retries, typed contracts, idempotency, and an audit trail — I moved the logic into a **FastAPI service**, because it needed tests, reliability guarantees, and security controls that don't fit cleanly in a node editor. The pattern I keep landing on is **hybrid: n8n stays at the trigger/IO edge (it's great at events and connectors), and it calls the custom service for the hard, testable, auditable logic.** The signal to switch is simple — the moment correctness and compliance start to matter more than speed-of-change, the logic earns its place in code.
