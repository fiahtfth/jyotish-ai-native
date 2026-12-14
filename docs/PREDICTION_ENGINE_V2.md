# Core forecast protocol, December 2026

The default chat engine uses `core-2026-12-15.2`. Its confidence labels describe agreement between application rules. They are uncalibrated. The existing astronomy calculator, account settings, credit rules and optional outcome reminders remain in place.

## Timing and uncertainty

- A forecast covers whole calendar days. The date at the start is included. The internal end date is excluded. Chat and the scorecard both show the last included day.
- The transit scanner works in UTC. Its exact sign transitions are converted to the same fixed chart offset used by the stored Vimshottari rows. This does not model future daylight-saving changes. A day split by an ingress or a dasha boundary is omitted for that particular interval. A broader supporting subperiod can still qualify.
- Both transiting planets must contact the primary house or its ruler from the same reference on each supported day. Monthly evidence is retained separately, and adjacent spans require the same planets, signs, targets and reference. The period and transit intervals are intersected before display.
- For future readings the engine compares the reported time with samples at ±2 minutes for exact times, ±15 and ±30 minutes for approximate times, and both sides of any detected ascendant boundary within the tolerance. Only the common window survives. When shorter periods disagree for an approximate time, a broader low-confidence window may survive if every sample supports the same major and sub-period rulers and transits on those days. Unknown times, incomplete checks, conflicting verdicts and disjoint periods without shared support suppress dates. The samples do not prove birth-time accuracy.
- Event-specific house lists live in `app/astro/event_topics.py`. They are testable interpretations. An engagement and a wedding can still have overlapping dates. They have different outcome definitions.
- Chat renders the date, event and strength of the reading locally. A provider may add a short practical suggestion subject to language and content checks. A follow-up asking why uses the saved period and sensitivity result. Personal context can affect advice, never the numerical chart or the comparison results.

## Interpreting guesses

The partner-origin clue uses the seventh ruler for direction. Darakaraka, Upapada and a reliable D9 can qualify that interpretation. The map shows one example. A distance clue or a map that returns the same home state in every direction permits an explicitly labelled alternative outside that state. No user identity or previously reported partner state enters the lookup. Broad study and profession guesses weigh house rulers, occupants and reliable divisional charts. Do not use guessed biographical details for rectification.

## Outcome evaluation

The existing prediction and registration tables store one record per profile, chart fingerprint, event, protocol, disposition and window. Each eligible future event receives an issued forecast or an abstention. Abstract themes, retrospective readings and map examples stay out of event scoring. A hash freezes the criteria, dates, method, evidence and comparison result. The existing reminder preference remains opt-in.

An experimental comparison records whether the active rulers have a relevant divisional contact. Career cases use the existing career-specific D1 and D10 checks. Other events use the first two topic houses in the relevant division. Missing or unstable divisions are marked unavailable. The comparison is observational and does not influence the verdict.

Run the evaluator from the backend directory on authorised, held-out records with profile IDs that were excluded from development. Keep the export private and outside version control.

```sh
.venv/bin/python scripts/evaluate_predictions.py /path/to/export.json --cutoff 2027-01-01 --holdout-profiles 12 18
```

The date and numeric IDs are examples. The report separates unresolved outcomes and abstentions, includes timing error and confidence groups, and compares issued forecasts with development cases of the same event type, protocol and window length. A null baseline means no matching history. A positive association in the secondary comparison is insufficient evidence of an accuracy improvement. Selective reporting and repeated events can bias these counts. Use fresh, independent profiles for subsequent evaluations.

## Regression checks

```sh
.venv/bin/python -m pytest tests/test_forecast_integrity.py tests/test_core_engine.py -q
.venv/bin/python -m pytest tests/ -q
```

The synthetic check uses the seed from `tests/test_core_selectivity.py`. The 150 charts across 11 timed topics returned 593 likely windows. All 593 had daily evidence and retained their verdict when queried in isolation. This is an internal consistency check, with no observed life outcomes.

## Birth-time comparison

A separate stress test reused the same seeded dates at ten Indian city centres and moved each supplied time once, by two minutes for exact records and thirty for approximate ones. The offset was positive unless it crossed the hour, in which case it was negative. Each changed input creates a different set of nearby times to check. The two runs can therefore have different common windows.

| Change | Verdict changed | Likely vs not indicated | Non-overlapping dates among pairs both marked likely |
| --- | ---: | ---: | ---: |
| 2 minutes | 102 / 1,650 | 0 | 19 / 526 |
| 30 minutes | 323 / 1,650 | 0 | 103 / 329 |

The new engine more often moves between a specific verdict and a mixed result near a boundary. The earlier review counted 49 and 300 verdict changes respectively, including 19 and 132 direct reversals. Differences in the number of issued windows mean the counts of non-overlapping dates cannot be compared without their denominators.
