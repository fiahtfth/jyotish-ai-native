# Pending output changes (deferred during the PyJHora runtime removal)

The removal is a pure refactor: no stored or displayed output may change. Anything that would
change an output string or number is recorded here for a deliberate output-version decision.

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
- `backend/app/astro/engine.py:366` (`facts.bhava_bala.note`, still PyJHora until phase 3b)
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
