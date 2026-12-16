# Jyotish AI — a human-like Vedic astrologer

A conversational Vedic astrology app — **not** a chart dashboard. You sign in, enter birth details, and talk to an astrologer who first verifies its timing method against **three past-life periods** from your own history before it says anything about your future.

## What it does

- **Optional birth-time checks.** Answer three questions about past events or go straight to a reading. When the checks are inconclusive, the chat uses the recorded time and explains that dates may be less accurate. Clients can share dated milestones to explore an adjustment and choose whether to use it.
- **Locked chart facts**: the app's own engine on Swiss Ephemeris computes everything (signs, degrees, nakshatras, dignity, combustion, retrograde, gandanta, house lords, yogakaraka/maraka/badhaka, Vimshottari, Jaimini 7-karakas + arudhas + Chara dasha, divisional charts D1/D2/D7/D9/D10/D24/D60…, Sarvashtakavarga, Binnashtakavarga, Shadbala, Bhava Chalit, Muntha, full Varshaphala — solar return, Varsha Lagna, five office-bearers, Pancha-vargiya bala, Mudda dasha, Tajika yogas). Every calculation convention is an explicit `CalcSettings` field (ayanamsa, mean/true node, true/apparent positions, geocentric/topocentric, dasha year, Jaimini school, combustion orbs) folded into a per-chart fingerprint; presets `default`/`drik`/`jh`/`iae` approximate external programs and are labeled unverified. The LLM receives these as authoritative facts and is forbidden from computing or stating degrees — enforced by a deterministic verifier on every reply.
- **Four-pillar convergence** for forward-looking questions: Parashari (dasha lordship + varga dignity + bhava-chalit + Shadbala strength), Jaimini (Chara dasha + rashi drishti vs karaka and domain arudhas), Tajika (Varshaphala: Muntha house, Muntha-lord and Varsheshwara dignity, Mudda dasha, Tajika yogas), and micro-timing (Jupiter–Saturn double transit, Sun/Mars fast transits, SAV/BAV bindus, nakshatra sub-period lord). Each window is badged `N/4 Confirmed` or `N/4 Conditional` — support / conflict counts only, never numerical probabilities. A `health` domain exists (houses 1/6/8/12, D30, Gnatikaraka) and always appends a not-medical-diagnosis disclaimer.
- **Historical time-zone handling**: offline IANA tzdb + timezonefinder resolve the UTC offset; ambiguous (clocks fall back) and nonexistent (spring forward) local times are detected and the user is asked which occurrence, LMT and manual-offset modes are supported, and the resolved offset + warnings are confirmed before the chart is drawn.
- **Chat-first UI**: plain conversation, quick-reply buttons for calibration, inline North-Indian chart cards on request, "why do you say that?" reveals the pillar evidence. Light/dark theme, mobile-friendly.

## Stack

- **Backend** `backend/`: FastAPI, SQLAlchemy (SQLite default, Postgres via env), JWT auth, pyswisseph with native Jyotish modules (PyJHora 5 is a test-only parity oracle), offline geocoding (bundled ~68k-city database + timezonefinder).
- **Frontend** `frontend/`: Next.js 16 (App Router), Tailwind 4, React 19.
- **LLM providers** (`JYOTISH_LLM_PROVIDER`):
  - `offline` — built-in deterministic responder from locked facts; zero keys, zero cost.
  - `gemini` — Gemini API free tier. Requires `GEMINI_API_KEY` and `JYOTISH_LLM_EXTERNAL_CONSENT=true`. External AI replies are included in the required service terms accepted at signup; existing accounts accept the updated terms once before chatting.
  - `groq` — Groq OpenAI-compatible API. Requires `GROQ_API_KEY` and the same external-consent flag; also used automatically as a fallback when configured and available.
  - `openrouter` — OpenRouter API, restricted to free models (`openrouter/free` or any `:free` model id). Requires `OPENROUTER_API_KEY` and server-level external processing enabled; used as a later fallback when configured.
  - `ollama` / `lmstudio` — local servers (`JYOTISH_OLLAMA_URL`, `JYOTISH_LMSTUDIO_URL`).

## Run it

```bash
# backend (Python 3.10+)
cd backend && pip install -r requirements.txt
export JYOTISH_DEV_INSECURE_JWT=true   # or set JYOTISH_JWT_SECRET (>= 32 bytes) in backend/.env
uvicorn app.main:app --host 127.0.0.1 --port 8000

# frontend (Node 20+)
cd frontend && npm install && npm run build && npm run start -- --port 3000
```

Open http://localhost:3000 — create an account, enter birth details (place autocomplete is offline), chat.

### Book retrieval for four-pillar chat

Production uses the four-pillar engine with a private compressed index in Neon. At startup the worker restores an owner-only temporary SQLite copy and checks the release SHA-256 and full-text search availability. Check `engine` and `books_ready` at `/api/health`. If the index is unavailable the prediction engine continues without book excerpts.

For a corpus update, verify the new local index, update `DIGEST` in `backend/app/astro/book_store.py`, then run `scripts/publish_book_index.py` from the backend environment with the intended PostgreSQL database configured before releasing the new code. Previous digests remain available for rollback. Keep the index and original PDFs out of Git and the image.

To try it locally, set `JYOTISH_ENGINE=pillars` and leave `JYOTISH_CONVERGENCE_V2=false` in the backend environment. Without an engine override the application defaults to `core`. Build the private SQLite FTS5 index from the project root with Python 3.11+, Poppler and Tesseract installed.

```bash
cd backend
.venv/bin/python scripts/index_astrology_books.py "$HOME/Downloads/Astrology Books"
```

Use `--tessdata PATH` with English, Hindi and Sanskrit language data for multilingual scans. Reuse the complete library folder on each run. The indexer removes entries for PDFs absent from that folder. The PDFs and `backend/data/astrology_books.db` stay outside version control.

After the four-pillar decision, the chat service searches by topic, event and available method evidence. With consent, the configured model receives matching excerpts for interpretation. Only the original engine supplies the decision and timing. Health questions skip retrieval. If no passage matches, the existing reading path handles the question. The optional `book_context_used` message flag records when a reply used the additional context. It does not measure prediction accuracy.

### Numerology and combined readings

Open **Settings → Numerology** on a saved profile or ask “What is my Mulank?” in chat. Calculations and supported number lookups cost no credits. A regular forecast uses the existing credit rules. For a combined reading, save a palm scan on the same profile and ask “Where do my Kundali, palm and numerology agree about my career?” With AI processing enabled, eligible adult readings compare the available themes and explain differences. The four pillars retain control of event outcomes, confidence and timing. Health questions skip this comparison.

Mulank starts from the day of birth. Bhagyank sums all birth date digits. The report shows intermediate totals, flags 11, 22 and 33 as master numbers and 13, 14, 16 and 19 as traditional karmic debt numbers, then reduces to one digit. The Lo Shu grid uses nonzero birth digits only. Personal years start in January and sum the birth day and month digits with the selected year's digits. Each shorter cycle adds the calendar month or day to the preceding root.

Use a Roman spelling for Chaldean and Pythagorean name totals. Spelling ideas repeat a letter or remove one doubled letter to reach a selected Chaldean root, which defaults to Bhagyank. The profile stays unchanged. Compatibility compares the birth roots and digit grids of two permitted profiles. These comparisons are symbolic and provide no measure of relationship success.

The calculator sends only digit counts for a mobile number. Enter the local number without a country code. Optional business names, alternate spellings and calculator inputs stay out of chat and are discarded after the calculation. Combined chat uses the saved profile's birth date and usable name, plus relevant written palm observations when available.

The portable retrieval catalogue in `backend/app/astro/number_library.py` maps roots and topics to reviewed paraphrases with source IDs and line ranges. The optional private SQLite FTS5 index searches the source texts for related passages. Only reviewed notes can reach a model. Contemporary calculation rules are separate from historical material. To rebuild the private index from the repository root, run

```bash
cd backend
.venv/bin/python scripts/index_numerology.py "$HOME/Downloads/Numerology Books"
```

The script reuses local text files and downloads missing editions from Project Gutenberg or the Internet Archive. It records their URLs and SHA-256 hashes. Check line ranges when an edition changes. To extend the library, add an accessible edition to `SOURCES`, review the relevant passages, add tagged summaries to `NOTES` and rebuild. Keep the texts and database out of Git and Docker. For a release, verify the rebuilt SHA-256, update `NUMBER_DIGEST` in `book_store.py` if it changed, then run `scripts/publish_book_index.py --numerology` with the intended PostgreSQL database configured. Check `numerology_books_ready` at `/api/health`. A deployment without this private index uses the portable catalogue.

### Palmistry

Optional palm scanning in chat (the hand button by the input). The photo is resized, stripped of metadata and sent once to Google (Gemini) for the reading; it is never stored. The written reading is kept on the birth profile and woven into later chart readings as tentative, interpretive context — never as planetary facts. Palm impressions are excluded from health answers. The first scan per profile is free, re-scans cost credits. A compatibility reading compares two scanned palms with the ashtakoota as the primary frame.

Production runs vision-only. The vendored CV pipeline (`backend/app/astro/palm`, line tracing and measurements) needs the 53 MB weights checkpoint (gitignored) and the `.venv-palm` sidecar (mediapipe has no Python 3.13 wheels); neither exists on Render, so it degrades gracefully to the vision reading without annotated overlay or measurements. To enable it locally, create `backend/.venv-palm` with Python 3.11/3.12, `pip install mediapipe torch opencv-contrib-python pillow scikit-image`, and place `checkpoint_aug_epoch70.pth` under `backend/app/astro/palm/weights/`.

### Environment

| Var | Default | Purpose |
|---|---|---|
| `JYOTISH_DATABASE_URL` | sqlite at `backend/jyotish.db` | swap to `postgresql+psycopg2://…` for Postgres |
| `JYOTISH_JWT_SECRET` | — (required) | random value, at least 32 bytes; the app refuses to start without it |
| `JYOTISH_DEV_INSECURE_JWT` | `false` | local dev only: `true` uses a random per-process secret when `JYOTISH_JWT_SECRET` is missing; ignored when `JYOTISH_ENV=prod` |
| `JYOTISH_LLM_PROVIDER` | `offline` | `offline` \| `gemini` \| `groq` \| `openrouter` \| `ollama` \| `lmstudio` |
| `GEMINI_API_KEY` | — | free key from ai.google.dev |
| `JYOTISH_GEMINI_MODEL` | `gemini-3.5-flash` | note: 2.0/2.5 flash are retired for new API users |
| `GROQ_API_KEY` | — | optional Groq key; enables fallback when external consent is on |
| `JYOTISH_GROQ_MODEL` | `openai/gpt-oss-120b` | Groq model id |
| `OPENROUTER_API_KEY` | — | optional OpenRouter key; free models only |
| `JYOTISH_OPENROUTER_MODEL` | `openrouter/free` | must be `openrouter/free` or end with `:free` |
| `JYOTISH_DECIDER_ENABLED` | `false` | opt in to Perplexity Decider Flash for ambiguous chat routing via the OpenRouter Decisions API. Uses the existing OpenRouter key and external AI consent. The current topic classifier remains the fallback. |
| `JYOTISH_LLM_EXTERNAL_CONSENT` | `false` | must be `true` before any external LLM call |
| `JYOTISH_LLM_TURN_DEADLINE` | `30` | max seconds a chat turn spends on LLM calls (all providers/retries) before the offline reply |
| `JYOTISH_LLM_MAX_CONCURRENCY` | `4` | max chat turns calling an LLM at once; extra turns get the offline reply |

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && python3 -m pytest tests/ -q   # dev deps: pytest, hypothesis, PyJHora (test oracle)
```

The backend suite covers chart calculations, optional birth-time checks, readings after a mismatch, time refinement, access controls, and chat delivery.

See `docs/CALCULATION_VALIDATION.md` for calculation choices and caveats, and `docs/LICENSING.md` for the AGPL/GPL licensing situation before you deploy this anywhere public.

## Known limitations (honest list)

- Tajika pillar is a simplified Muntha progression + Muntha-lord dignity (no full Varshaphala chart / sahams / Tajika yogas).
- Jaimini: 7-karaka scheme + arudhas + Chara dasha sign aspects; no pada-specific dashas, no Narayana dasha variants.
- KP pillar is approximated by transit + SAV/BAV + nakshatra sub-period micro-timing (no cuspal sub-lords).
- Birth-time rectification is bounded search (±30–120 min, ~5 candidates) — a conservative hint, not full event-archive rectification.
- Retrograde-aware varga counting, ayanamsa choice (Lahiri), and mean nodes are the recorded fingerprint choices — see CALCULATION_VALIDATION.md.

## Deploy (Render free tier)

The app ships as **one service**: `frontend/` builds to a static export committed at `frontend/out/`, and FastAPI serves it at `/` plus the API at `/api/*`. `render.yaml` is included.

- Build: `pip install -r backend/requirements.txt` · Start: `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT` · Health: `/api/health`
- Set env vars on the service: `JYOTISH_LLM_PROVIDER=gemini`, `GEMINI_API_KEY`, optional `GROQ_API_KEY` / `OPENROUTER_API_KEY` fallbacks, `JYOTISH_LLM_EXTERNAL_CONSENT=true`, `JYOTISH_JWT_SECRET`, and optionally `JYOTISH_DATABASE_URL`.
- **Free-tier caveats**: sleeps after ~15 min idle (~30s cold start); without `JYOTISH_DATABASE_URL` the SQLite file lives on ephemeral disk — **accounts reset on every redeploy**. Point `JYOTISH_DATABASE_URL` at a free Postgres (e.g. Neon: `postgresql+psycopg2://…`) to make accounts permanent.
- After editing the frontend, rebuild the export (`npm run build`) and force-add it (`git add -f frontend/out`) — the directory is git-ignored; auto-deploy pulls from `main`.
- Google sign-in not implemented (email/password only).
- Gemini free tier can return transient 503s; the app retries, then falls back to Groq and OpenRouter free models when their keys are set, and finally to the offline responder.

### AI replies and service terms

Signup has one required agreement linking `/terms` and `/privacy` and explaining that chart summaries and recent messages are processed by Gemini, Groq or OpenRouter. There is no separate AI checkbox or chat-menu toggle. The API requires `terms_accepted: true` at registration and records the terms version and acceptance timestamp. Existing accounts must accept the current terms once via `POST /api/auth/terms` before sending chat messages. Migration 0008 leaves their historical consent records unchanged and does not fabricate acceptance. Account exports include the acceptance record. The server-level `JYOTISH_LLM_EXTERNAL_CONSENT` switch and provider credentials still control provider availability.
