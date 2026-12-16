# Lead runbook

Read README.md and RULES.md once. Workers read only their packet. All files are relative to the repository. Use the actual current branch as the base, inspect intervening changes and keep unrelated user edits intact. This plan contains test specifications, not completed tests.

## Before dispatch

1. Check `git status --short --branch`, `git rev-parse HEAD` and the current implementation of the named interfaces. Preserve unrelated work. Identify any overlapping changes. Use a small local branch or isolated worktree if needed. Do not push the Render branch.
2. Freeze the signatures from RULES.md and a synthetic fixture for tests. Reuse `tests/test_jyotish.py`’s Arjun, 15 May 1990 06:15 Chennai, exact time, local calendar date 17 December 2026. Use explicit time and timezone. Use synthetic right-hand observations, a clear straight head line interpreted as practical planning and an unclear fate line. Never use a real user profile. Save a before snapshot of the decision, timing, registration inputs and fingerprint for the same chart and question.
3. Own shared files `backend/app/{main,api_extra,db,schemas,config}.py`, `backend/app/chat/{orchestrator,services}.py`, migrations, `frontend/src/lib/api.ts` and integration/credit tests. Own provider-independent feature toggles if needed. Give workers disjoint file lists and reuse the short dispatch prompt. Limit context to relevant function blocks. A separate reviewer is justified for unresolved risk, especially ledger, permissions or migration changes.
4. Convert the assigned rows of cases.tsv into executable tests, extending existing suites. Workers own unit coverage. Lead owns cases L01–L07, cross-module assertions and review of every boundary. For a focused view use `awk -F '\t' 'NR==1 || $1 ~ /^B/' docs/reading-quality/cases.tsv`.

## R1 integration order

1. In `_prepare_turn`, `_complete_turn`, `handle_message` and the failure-save path, share a single sanitized request classification. Preserve authorization and safety ordering. Run redaction before persistence, logging, memory and any external routing. Free lookups and clarifications must still work at zero balance. Preserve the existing daily grant and paid balance.
2. Route B's pure calculations to the engine and render exact fields locally. For mixed questions, bind operand IDs to computed data. Let the provider explain supplied results. Keep the model away from raw mobile digits. Disable the previous free-text keyword comparison in both ordinary and issued forecasts until D lands.
3. Thread C1’s per-attempt completion status into the final check. Validate the final rendered text after shortening, translation, optional qualification and comparison. Cover `_generate_reply`, `_pillar_detail`, `_answer_reading`, other reading paths and palm/compatibility endpoints. Preserve the deterministic forecast if only an optional sentence fails. Never release unverified deltas.
4. Allow one coordinated repair within the request budget. Recheck the entire rendered answer. If the main answer still fails, return a localized free failure with retry affordance. Keep a genuine completed abstention distinct from a failed attempt. Preserve existing fee policy. Avoid making an incomplete answer a registered forecast or a source for future memory.
5. At `_nonbillable_reply` and `_complete_turn` keep the charge decision server-side. Commit eligible reply, applicable forecast and ledger together. Retain row locking, rollback and replay. Reuse the existing turn ID on transport retries, including dropped responses after commit. Scope it to account, profile and request. New deliberate questions receive new IDs. Validate concurrent duplicates and balance exhaustion on a disposable PostgreSQL database where available. A SQLite pass alone does not verify PostgreSQL locking.
6. Extend the existing trace with bounded enums and counters for purpose, requested/used methods, invalidation cause, completion, repair count, elapsed time and billing outcome. No raw prompts. Check both normal and streaming paths. Keep legacy clients compatible. Add tests for newly introduced response metadata.

## Later releases

- **R2.** Only attach reviewed notes and profile-scoped evidence after calculation. Integrate D into regular, follow-up, issued and inconclusive answers. Revalidate additions. Compare four modes against the frozen facts and verify no additional chart calculation. Then optimize C2. Preserve known-good answers when optional components fail.
- **R3.** Agree on F/G types first. Review permissions and a reversible additive schema change in isolation. Deploy backend compatibility before clients depend on it. Confirm no route opens a paid turn. Keep email unavailable until verified. Record which Android paths require a device.
- **R4.** Integrate aggregate reporting with existing admin authorization. Check E2 against held-out queries. Use an explicit version and retained prior digest for private index changes. Never bundle source books into Git or the image.

## Local checks

From a clean local test environment, run only the relevant tests during development. Serialize backend pytest processes on this machine. `tests/test_jyotish.py` sets and deletes a fixed temporary DB and other modules override environment values. Separate Git worktrees alone do not isolate those files. Verify offline transports and fakes for external services. Do not use developer or production database URLs.

```sh
cd backend
unset JYOTISH_DATABASE_URL
export JYOTISH_LLM_PROVIDER=offline
.venv/bin/python -m pytest tests/test_claims.py tests/test_response_quality.py tests/test_numerology.py tests/test_chat_credits.py -xq --disable-warnings
```

Add each new module’s tests. Run pillar tests explicitly because conftest defaults to core for some suites. Pin actual 50/10 billing in credit cases because general testing overrides the quota. At the integrated release gate run the full suite once, then repeat affected checks after corrections. Repeat the full suite after shared logic changes.

```sh
# from backend, in the same isolated test environment
.venv/bin/python -m pytest tests/ -xq --disable-warnings
# frontend when UI, API or client-facing behaviour changes
cd ../frontend
npm run lint && npm run build && npm run e2e
```

Build in an isolated clean checkout. Check the generated `frontend/out` diff and restore only this run's artifacts as specified in AGENTS.md. Never discard existing edits. The browser suite also shares a database path. Keep one server per run. Historical baseline was 1,575 backend passes, 29 skips and 20 browser passes. Compare the identities of skips and failures. Treat counts as context, never a substitute for new tests.

## Release gates and rollback

Require all relevant cases to pass, no unreviewed new failures or skips and no production test writes. Reject changed chart snapshots, false factual claims in fixtures, raw phone leaks, duplicate debits, unsupported agreement and charged incomplete responses. Include a short review of the actual diff and unresolved device or service checks. Report failed gates honestly. No automatic deploy.

For an authorized live smoke test, use fictional data in isolation. Prioritize combined career reading, timed promotion, Lo Shu interpretation and one Hindi follow-up. Enforce a shared outbound request counter including auxiliary calls and retries. Stop at the cap and identify untested cases. A skipped live test is not a pass. Never count development smoke results as real prediction outcomes.

On separate deployment authorization, record the then-live revision and private index digests. Verify revision, four pillars, both library readiness flags, Gemini configuration, protected endpoint and client bundle after rollout. If quality degrades, disable optional comparison or retrieval first. Keep redaction and billing protections active. For a wrong charge, privacy incident or factual regression, suspend the affected feature and roll back to a known safe compatible release. Preserve the ledger, outcome registrations and prior index. Reconcile affected turns before any authorized refunds. Do not roll back data blindly.
