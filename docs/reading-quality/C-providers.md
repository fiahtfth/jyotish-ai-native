# C · Provider completion and request budgets

**R1 C1, R2 C2 · Own** `backend/app/llm/providers.py` and new `backend/tests/test_provider_completion.py`. Cases C01–C06. Retain public call signatures and test doubles where possible. The lead owns orchestration and billing.

## C1 · Finish handling

- Test synthetic Gemini JSON containing multiple visible text parts, no text, non-answer parts, truncation and safety stops. Retain only user-facing answer text. Apply equivalent checks to configured fallback providers and streaming endings. Support Flash Lite's non-streaming fallback. Do not expose internal reasoning or raw API payloads.
- Preserve completion state per candidate, including a failed first candidate followed by a complete second response. Do not accidentally attribute a routing failure to the delivered answer. Preserve existing per-turn traces. Never bypass a safety refusal through another provider.
- Return normalized state to A and the lead. Buffer the candidate until validated. Ensure no partial text appears in client events or persists in history. Missing finish markers require content validation. A failed optional qualification must not discard a valid deterministic forecast.

## C2 · Efficiency after correctness

1. Measure attempts separately for routing, writing, rewriting, extraction and fallback. Track request size and provider-reported usage in aggregate. Keep unknown token counts explicitly missing.
2. Build a prompt by question domain. Retain current question, language, safety rules, immutable evidence and relevant prior commitments. Drop duplicate history, weak notes and unrelated divisions first. Reuse the existing digest cache only with correct profile, calculation version, time and domain isolation. Never cache complete private responses across accounts.
3. Use one shared turn deadline. Target zero provider calls for deterministic operations and one writing call on the normal path. Allow one additional writing attempt for recoverable errors within budget. Account for auxiliary calls separately and cap them too. Avoid stacking retries in provider, shortening and final validation. Shrink oversized requests safely before a 413 retry. Bound 429, 503 and timeout recovery. If required evidence cannot fit, render verified facts or a free retry message.
4. Compare before and after on identical mocked workloads plus the authorized smoke set if available. Report unknown cost data honestly. No change to default model or safety filters.

**Acceptance.** Each failure mode has a deterministic fixture. Include stream disconnect and malformed provider results. Prove bounded attempts, retained evidence, no premature answer and no privacy regressions. Coordinate any changes to D's prompt fields with the lead.
