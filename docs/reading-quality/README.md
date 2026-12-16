# Jyotish AI implementation plan

**17 December 2026 · Planning baseline `a625afaa` · No implementation or release implied**

Start with correctness, privacy and charging. The first release must stop a wrong, unsupported or incomplete answer from reaching a user as a paid reading. Keep the existing four pillars and five free daily readings. The older simplification plan concerns another branch and is not the brief for this work.

## How to start

Copy the following into a fresh implementation session in the repository. The default scope is **R1 only**. The owner can explicitly name more releases. Each release leaves a testable stopping point.

> Implement R1 from docs/reading-quality/README.md. Act as lead. You may use the named sub-agents for independent work. Read RULES.md and LEAD.md in that directory, own integration, and check the actual diff against the release gates. Give each worker only its packet, RULES.md and its case IDs. Keep tests local with synthetic data. No paid provider calls, publishing, production writes or deployment. Finish with test evidence, any unresolved failures and a concise change summary.

The lead should be the existing coding session. Do not start an extra coordinator. A worker is a scope of work, not a requirement to open a new session. When a change is small, implement it directly. Use fresh, short context for independent work where supported. Avoid copying the previous conversation, screenshots or unrelated code.

## Work order and handoffs

| Release | First independent work | Lead work and dependencies | Exit gate |
|---|---|---|---|
| **R1 · Correctness** | [A](A-verification.md) factual and completeness checks, [B](B-numerology.md) calculation routing and redaction, [C1](C-providers.md) provider completion signals | Freeze interfaces and red tests first. Wire B before storing a message, C1 at provider exit, A after final rendering. Disable speculative keyword agreement until D. Connect retry IDs and charging. | Wrong placements and totals blocked, no fragments billed, no raw phone retained, no change to timing. |
| **R2 · Combined readings** | [D](D-concurrence.md) evidence comparison, [E1](E-knowledge.md) reviewed retrieval, C2 provider efficiency | D and E1 agree on topic and source IDs first. Lead connects prompts, follow-ups, memory, trace and cost controls. | No unsupported agreement, no extra timing votes, answer the requested method, no routine second writing pass. |
| **R3 · User control and mobile** | [F](F-mobile.md) navigation, language and accessibility, [G](G-controls.md) saved palms and recovery | Freeze API shape first. Lead connects backend endpoints and client, then tests devices. Keep mail activation separate. | Users can find and control readings, understand charges and recover from failures. |
| **R4 · Evaluation and expansion** | [H](H-measurement.md) evaluation and dashboard, E2 targeted knowledge expansion | Start collecting safe counts in R1. Use measured misses to choose E2 topics. Extend the existing reporting tools. | Reproducible quality report, separate correctness, coverage and outcomes, no unsupported accuracy claims. |

**Scheduling.** Up to three workers in R1 only when independent. Two in later releases usually suffice. C2 can be done by the lead after R2 integration. H can design the report from R1 counters while R3 is being tested. Keep a single writer per file. Avoid merging untested partial releases. A failing gate goes back to the owner of that specific failure.

## Credit policy

| Budget | Default | What must be measured |
|---|---|---|
| Codex work | One author per task, one integration review per release. No duplicate full reviews. Reuse the author for fixes when useful. | Record sessions, repeated work and actual usage where visible. A session count is not a price estimate. |
| External AI | Zero live calls in development and CI. Use recorded synthetic responses and local arithmetic. If separately authorized, one shared smoke set of up to four outbound text requests for a release candidate, retries included. | Requests by purpose, tokens where reported, timeouts, fallbacks, p50/p95 time per complete turn. Mark unknown usage as unknown. |
| App users | Preserve 50 free credits per day at 10 per eligible reading. Keep existing free services, first palm scan per profile and paid balance rules. | Ledger delta per logical turn, failures, replays, clarifications and rescan behaviour. |

A smaller prompt only counts as an improvement if it passes the same evidence and quality checks. Do not change models, omit safety rules, reduce test coverage or force a positive prediction to save credits.

## Worker dispatch

> Implement **[packet/phase]** only in this Jyotish AI checkout. Read `docs/reading-quality/RULES.md`, your assigned packet and only your IDs from `cases.tsv`. Follow the lead’s interface contract and file ownership. Start with a failing test, fix within scope, then run the assigned checks in the test slot. Return changed paths, checks and results, remaining risks, and one precise integration instruction. No delegation or deployment.

Use [LEAD.md](LEAD.md) for the integration sequence, tests and rollout. [cases.tsv](cases.tsv) contains regression specifications for conversion to tests. No case is marked as passed until its test runs.

## Release record

Copy one line into the implementation PR or local handoff per release. This avoids a shared status file edited by multiple workers.

```text
Release | base → candidate | owner | case IDs passed/failed | suite results + skips | outbound calls | remaining risks | rollback revision
```
