"""Narayana dasha (rasi chart, Parashari/PVR method), ported from PyJHora for byte-identical output.

Ported from PyJHora horoscope/dhasa/raasi/narayana.py and horoscope/chart/house.py
(stronger_rasi, stronger_rasi_from_planet_positions, house_owner_from_planet_positions) and the
progression tables of const.py, AGPL-3.0, after P.V.R. Narasimha Rao, "Vedic Astrology: An Integrated
Approach", ch. 18 (Narayana dasha). Mahadasha signs follow the progression of the seed sign (the
stronger of the Lagna sign and its 7th); each period's length comes from the lord's distance from the
sign; every period splits into twelve equal antardashas.

Legacy variants (docs/PENDING_OUTPUT_CHANGES.md): the whole 24-period table (two 12-sign cycles, the
second taking the 12 - n years left over) is built from the Tajika-style chart (legacy Lagna, snapped
planets); dates come from the chart's dasha-year clock but every end is cross-checked against
`start + years x year length` and replaced by it when more than 30 days apart; a child under a day is
split proportionally; the co-lord comparison of Scorpio and Aquarius and the stronger-sign rules keep
PyJHora's readings (see vimshopaka.stronger_colord).
"""
from __future__ import annotations

import swisseph as swe

from . import constants as K
from . import ephem, tajaka, vimshopaka

# ported from PyJHora const.py (narayana_dhasa_*_progression), AGPL-3.0: the order of the twelve
# Mahadasha signs by seed sign; the exception tables apply when Ketu (resp. Saturn) is in the seed sign.
NORMAL_PROGRESSION = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], [1, 8, 3, 10, 5, 0, 7, 2, 9, 4, 11, 6],
    [2, 10, 6, 5, 1, 9, 8, 4, 0, 11, 7, 3], [3, 2, 1, 0, 11, 10, 9, 8, 7, 6, 5, 4],
    [4, 9, 2, 7, 0, 5, 10, 3, 8, 1, 6, 11], [5, 9, 1, 2, 6, 10, 11, 3, 7, 8, 0, 4],
    [6, 7, 8, 9, 10, 11, 0, 1, 2, 3, 4, 5], [7, 2, 9, 4, 11, 6, 1, 8, 3, 10, 5, 0],
    [8, 4, 0, 11, 7, 3, 2, 10, 6, 5, 1, 9], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0, 11, 10],
    [10, 3, 8, 1, 6, 11, 4, 9, 2, 7, 0, 5], [11, 3, 7, 8, 0, 4, 5, 9, 1, 2, 6, 10]]
SATURN_EXCEPTION_PROGRESSION = [[(s + i) % 12 for i in range(12)] for s in range(12)]
KETU_EXCEPTION_PROGRESSION = [
    [0, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1], [1, 6, 11, 4, 9, 2, 7, 0, 5, 10, 3, 8],
    [2, 6, 10, 11, 3, 7, 8, 0, 4, 5, 9, 1], [3, 4, 5, 6, 7, 8, 9, 10, 11, 0, 1, 2],
    [4, 11, 6, 1, 8, 3, 10, 5, 0, 7, 2, 9], [5, 1, 9, 8, 4, 0, 11, 7, 3, 2, 10, 6],
    [6, 5, 4, 3, 2, 1, 0, 11, 10, 9, 8, 7], [7, 0, 5, 10, 3, 8, 1, 6, 11, 4, 9, 2],
    [8, 0, 4, 5, 9, 1, 2, 6, 10, 11, 3, 7], [9, 10, 11, 0, 1, 2, 3, 4, 5, 6, 7, 8],
    [10, 5, 0, 7, 2, 9, 4, 11, 6, 1, 8, 3], [11, 7, 3, 2, 10, 6, 5, 1, 9, 8, 4, 0]]
EVEN_FOOTED = (3, 4, 5, 9, 10, 11)
BACKSTOP_DAYS = 30
SUB_DAY_DAYS = 1.0
SATURN, KETU = 6, 8
_MODALITY_RANK = {"dual": 3, "fixed": 2, "movable": 1}


def _count_rasis(a: int, b: int) -> int:
    return ((12 + (b - a)) % 12) + 1


# ---- strength of a sign (house.stronger_rasi and friends, ported) --------------------------------

def _planet_signs(chart: dict) -> dict:
    return {p: pos[0] for p, pos in chart.items() if p != "L"}


def stronger_rasi(chart: dict, rasi1: int, rasi2: int):
    """Stronger of two signs by PyJHora's rules 1-5, or None when they tie."""
    signs = _planet_signs(chart)

    def occupants(r):
        return sum(1 for v in signs.values() if v == r)

    if occupants(rasi1) != occupants(rasi2):
        return rasi1 if occupants(rasi1) > occupants(rasi2) else rasi2

    def helpers(r):
        lord = K.SIGN_LORD[r]
        together = [signs[3], signs[4], signs[lord]].count(r)
        aspecting = [p for p, s in signs.items() if vimshopaka._aspects(s, r)]
        return together + sum(aspecting.count(p) for p in (3, 4, lord))

    if helpers(rasi1) != helpers(rasi2):
        return rasi1 if helpers(rasi1) > helpers(rasi2) else rasi2

    def exalted(r):
        return sum(1 for p, s in signs.items() if s == r and tajaka.HOUSE_STRENGTHS[p][r] == tajaka.EXALTED)

    e1, e2 = exalted(rasi1), exalted(rasi2)
    if e1 > 0 and e2 == 0:
        return rasi1
    if e2 > 0 and e1 == 0:
        return rasi2

    def has_oddity(r):
        return (r % 2 == 0) != (signs[K.SIGN_LORD[r]] % 2 == 0)

    if has_oddity(rasi1) and not has_oddity(rasi2):
        return rasi1
    if has_oddity(rasi2) and not has_oddity(rasi1):
        return rasi2
    m1, m2 = _MODALITY_RANK[K.SIGN_MODALITY[rasi1]], _MODALITY_RANK[K.SIGN_MODALITY[rasi2]]
    if m1 != m2:
        return rasi1 if m1 > m2 else rasi2
    return None


def dhasa_duration(chart: dict, sign: int) -> int:
    """Years of the Narayana period of `sign`: the count from the sign to its lord (backwards for
    even-footed signs) less one, 12 when the lord is in the sign, +1 exalted, -1 debilitated."""
    lord = vimshopaka.sign_lord(chart, sign)
    lord_sign = chart[lord][0]
    period = _count_rasis(lord_sign, sign) if sign in EVEN_FOOTED else _count_rasis(sign, lord_sign)
    period -= 1
    if period <= 0:
        period = 12
    strength = tajaka.HOUSE_STRENGTHS[lord][lord_sign]
    if strength == tajaka.EXALTED:
        period += 1
    elif strength == tajaka.DEBILITATED:
        period -= 1
    return period


def stronger_rasi_from_chart(chart: dict, rasi1: int, rasi2: int) -> int:
    winner = stronger_rasi(chart, rasi1, rasi2)
    if winner is not None:
        return winner
    lord1, lord2 = vimshopaka.sign_lord(chart, rasi1), vimshopaka.sign_lord(chart, rasi2)
    d1 = 30.0 - chart[lord1][1] if lord1 in (7, 8) else chart[lord1][1]
    d2 = 30.0 - chart[lord2][1] if lord2 in (7, 8) else chart[lord2][1]
    return rasi1 if d1 > d2 else rasi2


def mahadasha_progression(chart: dict) -> tuple:
    """(seed sign, the twelve Mahadasha signs in order): the seed is the stronger of the Lagna sign and
    its 7th; Ketu in the seed sign selects the Ketu progression, else Saturn there the Saturn one."""
    signs = _planet_signs(chart)
    lagna = chart["L"][0]
    seed = stronger_rasi_from_chart(chart, lagna, (lagna + 6) % 12)
    table = NORMAL_PROGRESSION[seed]
    if signs.get(KETU, -1) == seed:
        table = KETU_EXCEPTION_PROGRESSION[seed]
    elif signs.get(SATURN, -1) == seed:
        table = SATURN_EXCEPTION_PROGRESSION[seed]
    return seed, table


def antardhasa_order(chart: dict, dhasa_rasi: int) -> list:
    """The twelve antardasha signs of a Mahadasha sign (PVR method): start at the sign holding the
    lord of the stronger of the sign and its 7th; forward from an odd start sign, backward from an
    even one; Saturn in the seed sign forces forward, Ketu there reverses."""
    signs = _planet_signs(chart)
    seed = stronger_rasi_from_chart(chart, dhasa_rasi, (dhasa_rasi + 6) % 12)
    saturn_exception = signs.get(SATURN, -1) == seed
    lord = vimshopaka.sign_lord(chart, seed, lambda sign: dhasa_duration(chart, sign))
    start = chart[lord][0]
    direction = 1 if start % 2 == 0 else -1
    if saturn_exception:
        direction = 1
    if signs.get(KETU, -1) == seed:
        direction *= -1
    return [(start + direction * i) % 12 for i in range(12)]


# ---- dates ------------------------------------------------------------------------------------

def _bounded_end(start: float, years: float, year_days: float, shift) -> float:
    naive = start + years * year_days
    try:
        real = shift(start, years)
    except (swe.Error, ephem.EphemerisError):
        # legacy: a swisseph or convergence error in the dasha clock silently falls back to the naive
        # end (PyJHora caught every exception); see docs/PENDING_OUTPUT_CHANGES.md
        return naive
    if real is None or abs(real - naive) > BACKSTOP_DAYS:
        return naive
    return real


def _children(parent_sign, start, end, years, orders, year_days, shift):
    order = orders[parent_sign]
    span = end - start
    base = years / 12.0
    out = []
    cursor = start
    for idx in range(12):
        child_years = (years - base * 11.0) if idx == 11 else base
        if idx == 11:
            stop = end
        elif child_years * year_days < SUB_DAY_DAYS:
            stop = start + span * (idx + 1) / 12.0
        else:
            stop = _bounded_end(cursor, child_years, year_days, shift)
        out.append((order[idx], cursor, stop, child_years))
        cursor = stop
    return out


def periods(positions, jd_local: float, year_days: float, shift) -> list:
    """The rows of `periods_with_end`."""
    return periods_with_end(positions, jd_local, year_days, shift)[0]


def periods_with_end(positions, jd_local: float, year_days: float, shift) -> tuple:
    """(rows, local Julian day on which the last Mahadasha ends on the chart's clock): Mahadasha /
    antardasha rows [((md, ad), (y, m, d, hour), years), ...] over two 12-sign cycles for a chart [['L', (s, d)], [0, (s, d)] ... [8, ...]] born at `jd_local`; `year_days` = the chart's
    dasha-year length and `shift(ref_local_jd, years)` its clock."""
    chart = {p: pos for p, pos in positions}
    seed, progression = mahadasha_progression(chart)
    orders = {r: tuple(antardhasa_order(chart, r)) for r in range(12)}
    first = [float(dhasa_duration(chart, sign)) for sign in progression]
    rows = []
    cursor = jd_local
    for cycle in range(2):
        for idx, sign in enumerate(progression):
            years = first[idx] if cycle == 0 else max(12.0 - first[idx], 0.0)
            end = _bounded_end(cursor, years, year_days, shift)
            for child, c_start, _c_end, c_years in _children(sign, cursor, end, years, orders, year_days, shift):
                rows.append(((sign, child), swe.revjul(c_start, swe.GREG_CAL), round(c_years, 3)))
            cursor = end
    return rows, cursor
