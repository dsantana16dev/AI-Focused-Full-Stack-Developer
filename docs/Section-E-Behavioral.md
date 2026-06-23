# Section E — Behavioral Questions

> AI-Focused Full Stack Developer — Technical Assessment, Accodal
>
> Answers use the STAR shape (Situation, Task, Action, Result). Examples are real
> in pattern and kept deliberately generic — no client or vendor names.

---

## E1. Vague or Shifting Requirements

**Describe a situation where requirements were unclear or kept changing. How did you work with stakeholders to get clarity and still deliver?**

**Situation.** I was asked to build an automation that turned inbound messages into structured records in a CRM. The brief was one paragraph: "when a lead comes in, get it into the system and notify the team." What counted as a "lead," which fields mattered, and what "notify" meant were all unstated — and every stakeholder I asked described it slightly differently.

**Task.** Deliver something useful quickly without building the wrong thing three times while the definition kept moving.

**Action.** I stopped trying to gather a complete spec up front and instead made the ambiguity cheap to resolve. I built the smallest end-to-end slice — one message type, a handful of fields, one notification — on a managed automation tool where the stakeholders could *see* the flow on a canvas rather than read a document. That turned abstract debate ("what's a lead?") into concrete decisions against a working artifact ("this message should have created a record but didn't — here's the rule we're missing"). I wrote the field mapping down as a short living document and confirmed each change in writing so we had a shared source of truth. As the rules firmed up and the branching grew, I moved the parts that mattered for correctness (dedup, idempotency, validation) out of the visual tool and into code with tests.

**Result.** We shipped a working v1 in days instead of weeks, and the requirements converged *because* people were reacting to something real. The "draw the line between fast-to-change and must-be-correct" instinct from that project is the same one in this assessment's Section A3: prototype where speed-of-change dominates, harden in code where correctness does.

---

## E2. Advocating for New Technology

**Tell me about a time you pushed for adopting a new AI tool, framework, or cloud service. How did you build the case, handled objections, and measured success?**

**Situation.** A workflow involved a person reading free-text notes and copying a handful of structured fields into a system — repetitive, slow, and inconsistent between people. I believed an LLM could do the extraction reliably, but the team's prior with AI was "it makes things up," and there was real, well-founded caution about putting a non-deterministic component near important data.

**Task.** Make the case for adopting an LLM-based step without asking anyone to take "trust me, it's fine" on faith.

**Action.** I didn't pitch the technology — I built a narrow, measurable proof. I took a sample of real notes with known-correct answers and ran the extraction behind a strict output schema, so the model's output was either valid-and-checkable or rejected, never free-form. I showed the failure handling first, not last: what happens on a bad response (schema rejection, not a silent wrong write), on a provider outage (retry, then a flagged fallback), and on low confidence (escalate to a human). I addressed the "it hallucinates" objection structurally — validation + human-in-the-loop on the consequential cases — rather than with reassurance. I measured against the manual baseline: accuracy on the labeled sample, time per item, and the rate of cases that needed a human.

**Result.** The schema-plus-fallback framing was what flipped the room — the objection was never really "AI is bad," it was "an unaccountable AI is bad," and a validated, observable, human-escalating pipeline answers that. The same architecture is exactly what I built for Section B of this assessment: every LLM call goes through a harness that validates output, retries transient failures, and degrades to a flagged human-review path instead of failing silently.

---

## E3. Owning a Failure

**Share a significant technical failure or production bug you were responsible for. How did you take ownership, fix it, communicate to stakeholders, and prevent recurrence?**

**Situation.** An integration I wrote pushed records into an external system. After a transient network error, my code retried the operation — but the create call wasn't idempotent, so a handful of records got created twice. It surfaced as duplicate entries that someone downstream noticed before I did.

**Task.** Own it, stop the bleeding, clean up the damage, and make sure a retry could never double-write again.

**Action.** I flagged it myself the moment I understood it rather than waiting to see if anyone else had — I told the affected stakeholders plainly what had happened, the blast radius (which records, what window), and that no data was lost, only duplicated. I wrote a script to identify and merge the duplicates against the source of truth. Then I fixed the actual root cause: I made the write idempotent with a derived key checked before the create (upsert-by-external-id instead of blind create), so a retried operation converges to the same end state instead of duplicating. I added a test that retries a write and asserts exactly one record results.

**Result.** Duplicates cleaned, recurrence designed out, and "idempotency on every external side effect" became a default I now build in from the start rather than learn the hard way. It's a load-bearing idea in this assessment too — Section A1/A2 call it out explicitly, and the incident workflow in Section B uses idempotent, audited writes so a retried step can't double-fire a record or a regulatory notification. The broader lesson I kept: report a failure faithfully and early — the cost of a duplicate you flagged is far lower than the cost of one someone else finds.
