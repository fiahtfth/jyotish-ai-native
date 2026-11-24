"""PyJHora's Ishta phala row (Sun..Saturn), ported for the precision layer's magnitude basis.

Ported from PyJHora horoscope/chart/strength.py (_ishta_phala) and const.py
(compound_planet_relations), AGPL-3.0.

Legacy variant (see docs/PENDING_OUTPUT_CHANGES.md): planets that are neither exalted nor in a
Moolatrikona or own sign are scored from a *fixed* nine-by-nine compound-relationship table, not
from the chart's own natural + temporal relationships, so the number is not BPHS. The app's own
Ishta/Kashta (strength.compute: sqrt(Uchcha x Cheshta)) is separate and unaffected.
"""
from __future__ import annotations

from . import tajaka, vimshopaka

# compound relation of the row planet to the column planet, 5 adhimitra .. 1 adhishatru (-1 = itself)
# (ported from PyJHora const.compound_planet_relations, AGPL-3.0)
COMPOUND_PLANET_RELATIONS = [
    [-1, 5, 5, 4, 3, 3, 3, 3, 3], [5, -1, 2, 5, 2, 2, 4, 1, 1], [5, 3, -1, 3, 3, 2, 4, 1, 5],
    [5, 3, 4, -1, 2, 5, 2, 4, 2], [3, 3, 3, 1, -1, 1, 2, 3, 4], [3, 1, 2, 5, 2, -1, 5, 3, 5],
    [3, 3, 3, 3, 2, 5, -1, 5, 1], [3, 1, 1, 4, 2, 3, 5, -1, 1], [3, 1, 5, 2, 4, 5, 1, 1, -1]]
SCORE = {5: 22, 4: 15, 3: 8, 1: 4, 2: 2}
MOOLATRIKONA_SIGN = (4, 1, 0, 5, 8, 6, 10)


def ishta_phala(jd_local: float, place) -> list:
    positions = tajaka.chart_at(jd_local, place)
    chart = {body: pos for body, pos in positions}
    out = [0] * 7
    for p in range(7):
        sign = chart[p][0]
        if tajaka.HOUSE_STRENGTHS[p][sign] == tajaka.EXALTED:
            out[p] = 60
        elif sign == MOOLATRIKONA_SIGN[p]:
            out[p] = 45
        elif tajaka.HOUSE_STRENGTHS[p][sign] == tajaka.OWNER:
            out[p] = 30
        else:
            owner = vimshopaka.sign_lord(chart, sign)
            out[p] = SCORE[COMPOUND_PLANET_RELATIONS[p][owner]]
    return out
