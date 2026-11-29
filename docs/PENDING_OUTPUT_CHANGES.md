# Pending output changes (deferred during the PyJHora runtime removal)

The removal is a pure refactor: no stored or displayed output may change. Anything that would
change an output string or number is recorded here for a deliberate output-version decision.

This file is the list of deferred output changes. They will be applied together as one versioned
output change (a new calculation-engine version in `engine.fingerprint()`, with stored charts keeping
their old fingerprint), after which the entries are removed from here. Until then the native code keeps
every PyJHora result byte for byte, quirks included; the parity tests (against PyJHora as a test-only
oracle) and the frozen fixtures in `backend/tests/fixtures` hold it there.

## Output text

- `backend/app/astro/engine.py:344` (`_ashtakavarga_extras`, `facts.ashtakavarga.shodhana.source`)
  - Current: `"PyJHora trikona/ekadhipatya shodhana (PVR rasimana multipliers)"`
  - Proposed: `"Trikona and Ekadhipatya shodhana; Rasi multipliers 7,10,8,4,10,5,7,8,9,5,11,12 (Virgo 5), Graha multipliers 5,5,8,5,10,7,5"`
  - Why: it is no longer PyJHora code, and the multipliers are the alternate set (Virgo 5), not the PVR set (Virgo 6), so the text is wrong twice over.
- `backend/app/astro/strength.py:41` (`SOURCES["vimshopaka"]`, shown in `strength.*.sources`)
  - Current: `"BPHS ch.7 (Vimshopaka, Shodasha-varga scheme) via PyJHora"`
  - Proposed: `"BPHS ch.7 (Vimshopaka, Shodasha-varga scheme)"`
  - Why: computed natively by `app/astro/vimshopaka.py`.
- `backend/app/astro/strength.py:11-12` (module docstring, not output)
  - Current: `STR.VIMSHOPAKA (BPHS ch.7): Shodasha-varga scheme via PyJHora charts.vimsopaka_shodhasavarga_of_planets (out of 20).`
  - Proposed: `... computed by app/astro/vimshopaka.py (out of 20).`
- `backend/app/astro/engine.py:684` (`facts.vimshottari.basis`)
  - Current: `"PyJHora variable solar-year convention"` (true_tropical / true_sidereal modes)
  - Proposed: `"solar-arc variable-year convention"`
  - Why: now native; deferred because the label is stored with charts.
- `backend/app/astro/engine.py:365` (`facts.bhava_bala.note`, still PyJHora until phase 3b)
  - Current: `"index 0 = house 1; ratio = rupas / PyJHora minimum_bhava_bala_rupa"`
  - Proposed: decide when Bhava Bala is native.

## Vimshopaka decisions (numbers)

- **D2 and D30 conventions.** Vimshopaka uses the parivritti hora with even-sign reversal for D2 and
  `(longitude x 30) mod 30` as the D30 tie-break degree (PyJHora's), not the Leo/Cancer hora and the
  linear-in-part D30 degree that the app displays in `facts.vargas`. Decision: switch Vimshopaka to the
  displayed D2/D30 (changes Vimshopaka values) or keep the split.
- **`LEGACY_RULE2_DISPOSITOR` in `app/astro/vimshopaka.py`.** PyJHora's co-lord Rule 2 compares the
  dispositor's planet number with a sign number. Kept so output is identical. Flipping it to the
  corrected reading changes Vimshopaka in about 13% of charts (192 of 1500 sampled).
- **Always-forward D24.** Vimshopaka ignores `CalcSettings.d24 == "reverse"`. Decision: honour it (changes
  Vimshopaka for reverse-D24 charts) or keep.

## Shadbala / Bhava Bala (phase 3b): PyJHora readings kept so stored charts do not move

Native in `backend/app/astro/shadbala.py`, byte-identical to PyJHora 5.0 on 900+ random charts across
frames. Each item below is a deliberate legacy variant (named in a code comment) that a BPHS
implementation would not have; correcting any of them changes stored numbers.

- **Dig bala** is not folded to 0..180: `|cusp - longitude| / 3` can exceed 60 virupas.
- **Paksha bala** uses `|Sun - Moon| / 3` without folding: above 180 degrees it passes 60.
- **Yuddha bala**: closeness ignores the 360-degree wrap; the positive share goes to the planet
  with the lower longitude, not to the winner.
- **Abda / Masa / Vara lords**: the Ahargana count adds leap days only after the base year
  (1951 / 1827), so earlier years are counted as 365-day years.
- **Ayana bala**: the ayanamsa is read at the *local* Julian day, not UT; the declination comes
  from a 7-point Surya Siddhanta table interpolation, not the ephemeris.
- **Bhava Dig bala**: the sign-group cusp ranges are inclusive and the later group wins on an edge.
- **Bhava Drik bala**: a planet counts as aspecting bhava h when house h+1 (0-based from the Lagna)
  is aspected (off by one); the malefic sum is taken for bhava numbers 1, 3 and 7 instead of per
  malefic planet; the aspect bands leave 0.01-degree gaps; Saturn's +45 is applied in the 60-90 band.
- **Bhava Adhipathi bala**: the Lagna bhava is taken to start in the previous sign when the Lagna is
  within the first 15 degrees of its sign.
- **Saptavargaja bala**: the Moolatrikona score (45) is given for the Moolatrikona *sign* in the Rasi
  whatever the degree; Scorpio and Aquarius are always owned by Mars and Saturn here.

## Former PyJHora components (now native ports; behaviour deliberately unchanged)

- **Chesta bala** (`chesta.cheshta_bala`): PyJHora sums per-digit table entries (Ujjain 1900
  epoch, rounded to 2-4 decimals, one entry with a typo) for the mean longitudes. A native mean-motion
  computation differs by hundredths of a virupa, so the row cannot be reproduced without copying the
  tables. Decision needed: keep the ported table-sum (current), or switch to a native mean-motion computation (changes hundredths of a virupa).
- **Ishta phala in the precision layer** (`ishta.ishta_phala`, `precision.py` magnitude basis):
  PyJHora scores non-exalted planets from `const.compound_planet_relations`, a fixed 9x9 table that
  looks like the relations of one sample chart rather than the chart's own five-fold relationships,
  so the stored "ishta phala X/60" values are not BPHS. The app's own `strength.compute` Ishta/Kashta
  (sqrt(Uchcha x Cheshta)) is native and unchanged. Decision needed: switch the precision basis to
  the BPHS formula (changes the number shown) or keep the ported table (current).
- **Lagna under TRUE_CITRA** (not a legacy reading, an existing difference): chalit longitudes use
  the engine Lagna, which differs from PyJHora's by up to ~0.01 degrees for that ayanamsa.

## Shadbala legacy defects found in review (kept; each changes stored numbers if corrected)

- **Hora bala weekday flips at noon (significant).** `shadbala.hora` takes the weekday from
  `ceil(jd_local + 1) % 7`, which changes at local noon, not at sunrise. A birth between local noon
  and midnight (about 40% of charts) gets the wrong hora lord. The hora lord also feeds the war
  totals in Yuddha bala. Correct: the sunrise-to-sunrise weekday (`ephem.weekday`). Impact: 60
  virupas of Kala bala moves from one planet to another for roughly four charts in ten.
- **Nathonnata bala midnight mirrored.** `ephem.midnight_hours` returns `12 - mid` when the midpoint of
  the previous sunset and this sunrise is before noon (`mid + 12` mod 24 is correct). Kolkata,
  1 March 2000: 0.19 instead of 23.81. Impact: up to about 1.9 virupa of Nathonnata bala, wherever the
  midpoint is before noon (much of eastern India).
- **Yuddha bala has no war threshold and stops at the first pair.** BPHS needs two planets within 1
  degree. Here the nearest pair at any distance is "at war", and if that pair includes the Sun or Moon
  the score is zero without trying the next pair. Impact: small values for planets far apart; missed
  real wars when the Sun or Moon is the nearest planet to another.
- **Mercury's tie-break counts the Lagna as a candidate** (`shadbala.benefics_and_malefics`): when
  Mercury shares a sign with equal numbers of benefics and malefics, the nearest of the planets and
  the Lagna decides, and the Lagna makes Mercury malefic. It feeds Paksha and Drik bala. BPHS has no
  such rule. Impact: Mercury's classification changes for charts with a Lagna conjunct Mercury at a tie.
- **Polar rise/set** (not a legacy reading): at latitudes where the Sun does not rise or set,
  `ephem.sunrise_hours` now raises `EphemerisError` (PyJHora returned a garbage number such as
  -58841194.0), so Shadbala and Bhava Bala become unavailable for that chart.

## Tajika / Varsha / Mudda / Chesta / Ishta (phase 4a): ported from PyJHora, byte-identical

Native in `app/astro/tajaka.py`, `chesta.py`, `chesta_tables.py`, `ishta.py`; ported tables carry an
"ported from PyJHora ..., AGPL-3.0" comment. Each item is a legacy variant that a correct
implementation would change.

- **Annual chart cast a year late (significant, rare).** `tajaka.next_solar_date` steps day by day for
  a day whose Sun lies in (target, target + 1 degree). When the Sun moves more than 1 degree a day
  (December to January births, about 2% of those) it steps over the window and returns the return a
  whole year late. The annual chart (and, for topocentric charts, the return date) uses it. The
  geocentric `return_jd` already uses the exact Newton return, so for those charts the annual chart
  and the return instant disagree. The search also treats local-clock Julian days as UT.
- **Topocentric solar return** is interpolated from the Sun over one day and can be about 7 minutes
  from the exact return.
- **Annual-chart Lagna** is computed with the rise-time flags (including FLG_TRUEPOS) and the
  Placidus call, so under TRUE_CITRA it differs by up to ~0.01 degree from the engine's natal Lagna;
  planets roll into the next sign when within one arc second of a sign end.
- **Pancha Vargeeya bala adds the planet's number (0..6) twice instead of Drekkana and Navamsa bala**
  (a dict is zipped as its keys). Correct: Drekkana own/friend/enemy 10 / 5 / 2.5, Navamsa 5 / 2.5 /
  1.25. The app's x0.8 rescale is kept on top. Impact: the year-lord ranking (Varsheshwara) and the
  Tajika yoga strength gates use these values.
- **Tajika aspects**: the ported aspect test includes the semi-sextile (2nd/12th) as a "neutral aspect"
  and detects a conjunction by removing the first planet in the sign from the list (not the aspecting
  planet), so conjunction is asymmetric between the two planets. `varsha.tajika_yogas` uses its own
  aspect rule (no 2nd/12th); the precision layer's ithasala watch uses the ported one.
- **Mudda seed lord**: the natal Moon-nakshatra lord's planet *number* plus the completed years indexes
  the Mudda order (mod 9) instead of its position in that order.
- **Chesta bala**: mean longitudes are assembled from rounded per-digit table entries (Raman's
  Ujjain-1900 tables, one typo in the Moon's last row, unused) using the decimal text of the day count;
  the Sun's mean position is linear. True mean-motion would change the row by hundredths of a virupa.
- **Ishta phala (precision layer)** scores from a fixed compound-relationship table (a sample chart's),
  not the chart's own relationships.
- **True-year Mudda hours** differ from PyJHora by up to a few seconds over 60 years (the true
  sidereal year length differs by ~5e-8 day); dates match unless a boundary is within seconds of
  midnight.

## Error text at polar latitudes (phase 4a)

Where the Sun neither rises nor sets (e.g. latitude 70 in June), the Varsha / ithasala / Shadbala
code now raises `EphemerisError: the Sun does not rise or set on this date at this latitude`. PyJHora
returned a garbage number (-58841194.0) or failed with `swisseph.houses_ex: error`. The new text
reaches `precision.fast_triggers(...)["ithasala"]["errors"][].reason` and the Varsha year-lord section's
`errors[].reason`; Shadbala and Bhava Bala become unavailable for such a chart. The new error is kept.

## Dasha-year helpers moved (phase 4a, no output change)

`dasha_year_days`, `dasha_clock` and the fixed-year table live in `app/astro/dasha_years.py` (no engine
or PyJHora dependency); `engine` re-exports them.

## Sudarshana Chakra, sahams, Ashtakoota tables (phase 4b): ported from PyJHora, byte-identical

Native in `app/astro/sudarshana.py`, `saham.py` and the tables in `matching.py` (each with an
"ported from PyJHora ..., AGPL-3.0" comment). Legacy variants a correct implementation would change:

- **Sudarshana period ends are cross-checked against a tropical-year estimate.** Every end date is
  replaced by `start + years x 365.24219` when it is more than 30 days away from the chart's own
  dasha-year result. For a savana_360 chart the 12-year cycle therefore uses 365.24219-day years (the
  cycle of 12 x 360 days is 63 days short) while its one-year children keep the 360-day year. A child
  under a day is split proportionally. A date before birth is clamped to birth.
- **Sudarshana base triple** takes the Lagna from the Tajika-style Placidus call (FLG_TRUEPOS), so under
  TRUE_CITRA it can differ from the engine's natal Lagna by up to ~0.01 degree, and the Sun and Moon
  from snapped D1 positions.
- **Saham night test**: night is "before sunrise or after sunset" on the local clock hour of the chart's
  own Julian day (a return after midnight is read on the new date's sunrise).
- **Saham owners** are the fixed sign owners (Scorpio Mars, Aquarius Saturn); Roga uses
  Lagna - Moon + Lagna by day and night; Vyaapaara and Bhratri have one order for both; the 30-degree
  rule uses the Lagna as C even where the formula's C is a planet.
- **Ashtakoota Vashya / Yoni / Gana tables** are PyJHora's, rows = bride class, columns = groom class;
  the Yoni cells between 1 and 3 vary by source. Unchanged: the file's own docstring lists where the
  app already departs from PyJHora (Varna, Tara, Bhakoot).

## Phase 4b review follow-ups

- **Sudarshana `_bounded_end` swallows every error and the cycle search has a fallback.** Any exception
  from the dasha clock (for example a swisseph error in a true_sidereal chart) is silently replaced by
  the naive `start + years x 365.24219` end, so such a chart quietly gets tropical years; a result that
  is `None` or not after the start does the same. After `MAX_CYCLES` (200) cycles without a match the
  last Mahadasha of the last cycle is returned (`chosen = last`), so a date more than about 2,400 years
  after birth reads as that period. Both are kept as commented legacy behaviour.
- **Sahams wording** (`api_extra.py:203-204`, `sahams_note`): "Sahams (Arabic parts) per Tajika
  Neelakanthi as implemented in PyJHora; ..." still names PyJHora. Future wording change once the
  package is removed (text unchanged for now).

## Narayana dasha (phase 5): ported from PyJHora, byte-identical

Native in `app/astro/narayana.py` (progression tables, period lengths, antardasha order, stronger-sign
rules; AGPL-3.0 provenance comments). `facts["narayana"]` is built from it via `jaimini.narayana_rows`.

- **Last Narayana period end uses a fixed year (known defect, NOT fixed).** `jaimini.narayana_rows` ends
  the final Mahadasha at `start + years x 365.2425 days` whatever the chart's `dasha_year` setting
  (julian, sidereal, savana_360, true years ...). The other period ends follow the chart's clock. Correct:
  end it on the chart's own clock. Impact: the last period's reported end date can be off by up to about
  two months for a 360-day savana chart (12-year period) and by days for the other modes.
- **Every end is cross-checked against `start + years x year length`** and replaced by it when more than 30
  days apart; a child under a day is split proportionally; a swisseph or convergence error in the
  clock silently falls back to the naive end (PyJHora caught every exception; the port catches only
  `swisseph.Error` and `EphemerisError`).
- **Stronger-sign rules** keep PyJHora's: rule 1 counts planets (nodes included, the Lagna not), rule 2
  counts Mercury, Jupiter and the lord (the lord's sign, not its number) in or aspecting the sign, rule 3
  exalted planets, rule 4 the lord's odd/even placement, rule 5 dual > fixed > movable, rule 6 the
  lords' degrees (a node counts 30 - degree). The co-lord of Scorpio and Aquarius (Mars/Ketu, Saturn/Rahu)
  is chosen by `vimshopaka.stronger_colord` including its legacy Rule 2 (dispositor number against
  sign number) and, inside the antardasha seed, the longer Narayana period before the degree rule.
- **Seed and chart**: the seed sign is the stronger of the Lagna sign and its 7th, from the Tajika-style
  chart (legacy Lagna, snapped planets); Ketu or Saturn in the seed sign selects the exception
  progressions; Saturn in the antardasha seed sign forces forward counting and Ketu reverses it
  (PVR method; the Sanjay Rath method is not offered).
- **Second cycle** takes `12 - n` years (never negative) for each sign; periods of zero years are kept
  as twelve zero-length antardashas.

## PyJHora dasha-year hooks removed from the runtime (phase 5, no output change)

The runtime no longer patches PyJHora's dasha-year helpers (`dhasa_year_duration`, `_get_dhasa_end_jd`,
`_get_dhasa_start_jd`) or sets `const.dhasa_year_duration_default`: nothing in the runtime reads them.
The parity tests that still use PyJHora's dasha functions as oracles install the same hooks from
`tests/jhora_oracle.py` (installed by the `oracle_hooks` fixture in `tests/conftest.py`; a no-op without PyJHora).

## Phase 5 review follow-ups

- **`jaimini.narayana_rows` source string** (`facts["narayana"]["source"]`): currently
  `"PyJHora Narayana dasa (rasi chart, default method)"`; future wording once PyJHora is gone, for
  example `"Narayana dasa (rasi chart, PVR method)"`. Unchanged for now (stored with charts).

## Panchang, muhurta, Gulika / Maandi (phase 6): ported from PyJHora, byte-identical

Native in `app/astro/almanac.py` (AGPL-3.0 provenance comments); `panchang.py`, `muhurta.py` and
`special_points.py` no longer import PyJHora. Quirks kept as they were:

- **Polar day / night**: where the Sun does not rise or set Swiss Ephemeris reports status -2 and time 0.0;
  sunrise / sunset take that as a real time, giving a huge negative clock reading (about -5.9e7 hours).
  Every window and the five limbs built on it are meaningless there, and some paths raise (Placidus Lagna
  above the polar circle: `swisseph.houses_ex: error`). Correct: report "no sunrise" instead.
  (`ephem.sunrise_hours` used by the strength code raises instead; the two are deliberately not shared.)
- **Clock strings (`to_dms`)**: a negative time under one hour prints with a signed minute ('00:-30:00');
  a seconds / minutes carry can print hour 24 without a day suffix; hours outside 0..23 get ' (+n)' / ' (-n)'.
- **Nakshatra** looks sunrise up for the civil date of the *UT* instant and then feeds the sunrise instant
  (a local JD) to the ephemeris as if it were UT: wrong by the timezone offset, and for sunrise before the
  offset (Kolkata in summer) the previous day's sunrise is used. The start time is the previous day's end
  negated (when it is before 24:00).
- **Tithi / yoga** end times use the Moon's and Sun's daily speeds at the instant (not the day's span), a
  follow-up tithi / yoga after midnight reuses the first instant's clock hour, and a phase exactly on a
  boundary divides by zero (ZeroDivisionError). The panchang then wraps tithi / nakshatra / yoga / karana
  index 0 to the last.
- **Dur muhurta**: Tuesday's second slot is the 5th night muhurta from sunset, other weekdays use the
  daytime muhurtas; Saturday's single slot spans two.
- **Lunar month** (adhika / nija / kshaya) is derived from the Sun's sign at the bounding new moons found
  by 17-point Lagrange interpolation; muhurta treats any exception as "not adhika" (pre-existing handler),
  and `almanac.lunar_month` warns on an unexpected sankranti count.
- **Rahu in the muhurta scan** is always the true node (PyJHora's `const._RAHU`), even for charts using
  the mean node; the Lagna there is the Placidus-with-true-position call (differs from the engine's Lagna
  by up to ~0.01 degree for TRUE_CITRA).
- **Gulika / Maandi** use the weekday ruler's eighth of the day (night eighths before sunrise or after
  sunset), snapped to the next sign within one arc second of a sign end. The output `source` string still
  says "via PyJHora"; reword it together with the other source strings in the final output change.
- **Tithi before the Mahabharata date** (JD < 588465) shifts the count by one; kept, unreachable in practice.

## Phase 6 review follow-ups

- **`almanac.karana`** compares the *civil clock hour* of the instant asked about with the tithi's
  mid-time, which is measured from local midnight of the tithi's own start day; across midnight (a tithi
  ending after 24:00, or a sunrise before the UT offset) the half of the tithi can be picked wrongly.
  Kept as PyJHora has it.
- **`almanac.yogam`** computes the follow-up yoga's fraction left from the *first* instant's clock hour
  (PyJHora's closure), not from the follow-up instant; the fraction is not displayed but is part of the
  returned list.
- **`daily_panchang` frame**: it now takes `calc_lock` and applies the chart's calculation settings
  (from `facts.meta.calc_settings`, or an explicit `settings`) instead of using whatever frame was
  applied last; identical output whenever the chart's frame was the last applied, which is the normal flow.
