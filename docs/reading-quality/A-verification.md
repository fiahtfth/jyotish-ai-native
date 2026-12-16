# A · Verify the answer users actually receive

**R1 · Own** `backend/app/astro/verify.py`, `backend/app/chat/quality.py`, `backend/tests/test_claims.py`, `backend/tests/test_response_quality.py`. Cases A01–A08. Existing entry points are `_claims_house`, `verify_response`, `repair_response` and `quality.issues`.

1. Reproduce the missed written ordinal and incomplete response using the existing fictional Arjun fixture. Preserve valid short answers. Include a negative test for the difference between a planet ruling a house and occupying it.
2. Normalize supported ordinal forms 1–12, Devanagari digits, Hindi inflections and common Hinglish equivalents. Associate each planet in a list with its predicate. Keep placement, aspect, lordship, transit, D1, Bhava Chalit and divisional chart statements distinct. Handle negated claims, corrections and questions without treating quoted user beliefs as fresh evidence.
3. Check signs, dignity, dasha, date windows and divisions against their own existing fact sets. Bind numbers to the right field and operand ID. For unsupported or ambiguous contexts, omit that detail or use verified templates. Never infer a placement from a matching word elsewhere in the history.
4. Extend the final prose check to reject dangling introductions, incomplete lists, dropped comparison operands, wrong target and missing requested outputs. Require explicit data for a numerical answer. Include truncated responses ending in punctuation and valid terse responses without punctuation. Use C’s completion signal when available.
5. Return machine-readable issues through a backward-compatible adapter. Never silently accept a reply reduced to a fragment by sentence removal. Ensure the lead can run the same validation after repair, shortening, translation and comparison.

**Acceptance.** Pass positive and negative pairs across the three languages, existing claims, verification and response-quality fixtures. A syntactically fluent contradiction must fail. A correct sentence about a different chart frame must pass. Give the lead the precise mapping of issue codes to repair or failure and note any unsupported forms. No model-based judge.
