# E · Improve retrieval before buying embeddings

**R2 E1, R4 E2 · Own** `backend/app/astro/number_library.py`, `book_library.py` and `book_store.py` in that directory, optional `palm_library.py`, index scripts under `backend/scripts/`, new `backend/tests/test_reviewed_retrieval.py`. Cases E01–E05. No index publishing or production credentials.

## E1 · Establish what the current books actually supply

- Inventory current catalogues and application call paths. Separate indexed passages, reviewed entries, method rules and the subset actually selected for each test question. The review counted nine numerology works, 4,400 indexed passages and 24 reviewed summaries. Raw passage count is a poor measure of usable coverage.
- Create a small labelled set of questions spanning nine roots, master numbers, compounds, Lo Shu, spelling, mobile, business, compatibility, conflicting systems and irrelevant topics. Include an expected source/method and a forbidden source or claim for each. Keep a holdout set separate.
- Retrieve by method, topic, calculation keys and language. Use existing SQLite search as a supplement. Rank exact supported matches first, filter irrelevant, contradictory or duplicate excerpts, cap the selected text, and keep edition and passage provenance internal. A missing match must never become a fabricated source. Keep raw OCR out of numerology prompts.
- Retain private digest checks and independent fallback for unavailable, corrupt or stale indexes. Add tests with tiny generated SQLite fixtures, no production books needed. Report top-three retrieval hits, wrong-method selections and context size against baseline.

## E2 · Expand only demonstrated gaps

Prioritize missed questions from E1. Review compound-number interpretations, grid repetitions and missing digits, cycles, name differences and comparisons. Test all 81 birth-root pairs mechanically without claiming there are 81 authoritative book interpretations. Build a palm catalogue from permitted editions with verified source spans and observation-specific notes. Keep tradition-specific differences explicit, cover Hindi and Hinglish aliases, and exclude harmful or deterministic claims. Track title, edition, permitted use, digest, span, reviewer and revision. Never import unverified copyrighted material or unreviewed scraped text.

**Acceptance.** Every added note has a traceable source or an explicit product-rule label. Zero forbidden matches on the critical suite. Demonstrate improvement on held-out queries without exceeding the context budget or moving any pillar result. Only consider a semantic search experiment if a measured gap remains and its cost is authorized. Give the lead a versioned index release and rollback recipe. Do not run it.
