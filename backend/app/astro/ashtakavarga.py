"""Ashtakavarga (BPHS ch.66-72): bindus, Sarvashtakavarga and Shodhana.

Planets 0..6 are Sun..Saturn; the eighth contributor (index 7) is the Lagna.
`CONTRIBUTIONS[target][contributor]` lists the houses (counted from the
contributor, 1 = its own sign) in which the contributor gives `target` a bindu.
Base tables follow BPHS. The Moon and Venus rows then carry the named deltas
MOON_VARIANT / VENUS_VARIANT, a PyJHora-default variant preserved for output
compatibility (not BPHS); they keep every row total classical (Sun 48, Moon 49,
Mars 39, Mercury 54, Jupiter 56, Venus 52, Saturn 39).

Shodhana: Trikona (trine reduction), then Ekadhipatya (co-owned signs), then the
Rasi and Graha multipliers give the Shodhya Pinda. Two Ekadhipatya readings are
legacy variants kept for output compatibility, not BPHS: a sign counts as occupied
when any planet, a node, or the Lagna is in it; and when one sign of a pair is
occupied and the empty one holds an equal value, the empty one is set to 0.
"""
from __future__ import annotations

SIGNS = 12
PLANETS = range(7)

# BPHS bindu-giving houses: BASE[target][contributor] = houses counted from the contributor.
# Contributors in the order Sun, Moon, Mars, Mercury, Jupiter, Venus, Saturn, Lagna.
_ORDER = ("Su", "Mo", "Ma", "Me", "Ju", "Ve", "Sa", "La")
_BASE = {
    "Su": {"Su": "1 2 4 7 8 9 10 11", "Mo": "3 6 10 11", "Ma": "1 2 4 7 8 9 10 11",
           "Me": "3 5 6 9 10 11 12", "Ju": "5 6 9 11", "Ve": "6 7 12",
           "Sa": "1 2 4 7 8 9 10 11", "La": "3 4 6 10 11 12"},
    "Mo": {"Su": "3 6 7 8 10 11", "Mo": "1 3 6 7 10 11", "Ma": "2 3 5 6 9 10 11",
           "Me": "1 3 4 5 7 8 10 11", "Ju": "1 4 7 8 10 11 12", "Ve": "3 4 5 7 9 10 11",
           "Sa": "3 5 6 11", "La": "3 6 10 11"},
    "Ma": {"Su": "3 5 6 10 11", "Mo": "3 6 11", "Ma": "1 2 4 7 8 10 11", "Me": "3 5 6 11",
           "Ju": "6 10 11 12", "Ve": "6 8 11 12", "Sa": "1 4 7 8 9 10 11", "La": "1 3 6 10 11"},
    "Me": {"Su": "5 6 9 11 12", "Mo": "2 4 6 8 10 11", "Ma": "1 2 4 7 8 9 10 11",
           "Me": "1 3 5 6 9 10 11 12", "Ju": "6 8 11 12", "Ve": "1 2 3 4 5 8 9 11",
           "Sa": "1 2 4 7 8 9 10 11", "La": "1 2 4 6 8 10 11"},
    "Ju": {"Su": "1 2 3 4 7 8 9 10 11", "Mo": "2 5 7 9 11", "Ma": "1 2 4 7 8 10 11",
           "Me": "1 2 4 5 6 9 10 11", "Ju": "1 2 3 4 7 8 10 11", "Ve": "2 5 6 9 10 11",
           "Sa": "3 5 6 12", "La": "1 2 4 5 6 7 9 10 11"},
    "Ve": {"Su": "8 11 12", "Mo": "1 2 3 4 5 8 9 11 12", "Ma": "3 5 6 9 11 12", "Me": "3 5 6 9 11",
           "Ju": "5 8 9 10 11", "Ve": "1 2 3 4 5 8 9 10 11", "Sa": "3 4 5 8 9 10 11",
           "La": "1 2 3 4 5 8 9 11"},
    "Sa": {"Su": "1 2 4 7 8 10 11", "Mo": "3 6 11", "Ma": "3 5 6 10 11 12",
           "Me": "6 8 9 10 11 12", "Ju": "5 6 11 12", "Ve": "6 11 12", "Sa": "3 5 6 11",
           "La": "1 3 4 6 10 11"},
    "La": {"Su": "3 4 6 10 11 12", "Mo": "3 6 10 11 12", "Ma": "1 3 6 10 11",
           "Me": "1 2 4 6 8 10 11", "Ju": "1 2 4 5 6 7 9 10 11", "Ve": "1 2 3 4 5 8 9",
           "Sa": "1 3 4 6 10 11", "La": "3 6 10 11"},
}

# PyJHora-default variant preserved for output compatibility (not BPHS): these deltas turn
# the Moon and Venus tables into the readings every stored chart was computed with.
# Each is (houses added, houses removed) for one (target, contributor).
MOON_VARIANT = {("Mo", "Mo"): ({9}, set()),        # Moon counts the 9th from itself
                ("Mo", "Ma"): (set(), {9}),        # Mars no longer gives from the 9th
                ("Mo", "Ju"): ({2}, {12})}         # Jupiter gives from the 2nd, not the 12th
VENUS_VARIANT = {("Ve", "Ma"): ({4}, {5})}         # Mars gives Venus from the 4th, not the 5th


def _build() -> dict:
    out = {}
    for t, target in enumerate(_ORDER[:8]):
        rows = []
        for contributor in _ORDER:
            houses = {int(h) for h in _BASE[target][contributor].split()}
            for variant in (MOON_VARIANT, VENUS_VARIANT):
                add, drop = variant.get((target, contributor), (set(), set()))
                houses = (houses | add) - drop
            rows.append(sorted(houses))
        out[t] = rows
    return out


CONTRIBUTIONS = _build()

# Signs owned by one planet only are not reduced by Ekadhipatya; these are the
# five co-owned pairs, in the order Aries/Scorpio ... Capricorn/Aquarius.
CO_OWNED = ((0, 7), (1, 6), (2, 5), (8, 11), (9, 10))
RASIMANA = (7, 10, 8, 4, 10, 5, 7, 8, 9, 5, 11, 12)
GRAHAMANA = (5, 5, 8, 5, 10, 7, 5)


def bhinna(planet_signs: list[int], lagna_sign: int):
    """(BAV[8][12], SAV[12], prastara[8][10][12]).

    `planet_signs` = signs of Sun..Saturn. SAV sums Sun..Saturn only (337).
    prastara[t][c][sign] is 1 when contributor c gives target t a bindu in `sign`;
    row 8 stays empty and row 9 holds the per-sign totals.
    """
    where = [*planet_signs[:7], lagna_sign]
    bav = [[0] * SIGNS for _ in range(8)]
    prastara = [[[0] * SIGNS for _ in range(10)] for _ in range(8)]
    for target, rows in CONTRIBUTIONS.items():
        for contributor, houses in enumerate(rows):
            for house in houses:
                sign = (house - 1 + where[contributor]) % SIGNS
                bav[target][sign] += 1
                prastara[target][contributor][sign] = 1
                prastara[target][9][sign] += 1
    sav = [sum(bav[t][s] for t in PLANETS) for s in range(SIGNS)]
    return bav, sav, prastara


def trikona(bav: list[list[int]]) -> list[list[int]]:
    """Trikona Shodhana of rows 0..6: per trine, take away the smallest bindu count
    (all three become 0 when equal); a trine containing a zero is left as is."""
    out = [row[:] for row in bav]
    for p in PLANETS:
        for r in range(4):
            trio = (r, r + 4, r + 8)
            vals = [out[p][s] for s in trio]
            if 0 in vals:
                continue
            low = min(vals)
            for s in trio:
                out[p][s] -= low
    return out


def ekadhipatya(bav: list[list[int]], occupied: set[int]) -> list[list[int]]:
    """Ekadhipatya Shodhana of rows 0..6 over the five co-owned sign pairs."""
    out = [row[:] for row in bav]
    for p in PLANETS:
        for a, b in CO_OWNED:
            va, vb = out[p][a], out[p][b]
            in_a, in_b = a in occupied, b in occupied
            if va == 0 or vb == 0 or (in_a and in_b):
                continue
            if not in_a and not in_b:
                out[p][a] = out[p][b] = 0 if va == vb else min(va, vb)
            elif in_a:
                out[p][b] = 0 if vb <= va else va
            else:
                out[p][a] = 0 if va <= vb else vb
    return out


def pindas(sodhita: list[list[int]], planet_signs: list[int]):
    """(rasi pindas, graha pindas, shodhya pindas) for Sun..Saturn."""
    rasi = [int(sum(m * v for m, v in zip(RASIMANA, sodhita[p]))) for p in PLANETS]
    graha = [sum(GRAHAMANA[q] * sodhita[p][planet_signs[q]] for q in PLANETS) for p in PLANETS]
    return rasi, graha, [r + g for r, g in zip(rasi, graha)]


def shodhana(bav: list[list[int]], planet_signs: list[int], occupied: set[int]):
    """(trikona, ekadhipatya, rasi pindas, graha pindas, shodhya pindas)."""
    tri = trikona(bav)
    eka = ekadhipatya(tri, occupied)
    rasi, graha, sodhya = pindas(eka, planet_signs)
    return tri, eka, rasi, graha, sodhya
