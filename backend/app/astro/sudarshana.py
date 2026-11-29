"""Sudarshana Chakra dasha, levels 1 (Maha) and 2 (Antar), ported from PyJHora.

Ported from PyJHora horoscope/dhasa/sudharsana_chakra.py (get_running_dhasa_for_given_date and its
helpers), AGPL-3.0, after P.V.R. Narasimha Rao's "Vedic Astrology: An Integrated Approach", ch. 31.
Each step is a triple (Lagna house, Moon house, Sun house) rolled one sign per step: a year is one
house; a house divides into twelve equal antardashas.

Legacy variants (docs/PENDING_OUTPUT_CHANGES.md): the period boundaries are the dasha-year clock of
the chart (fixed days or the Sun's own progression) but every end date is cross-checked against a
naive tropical-year estimate (365.24219 d) and replaced by it when more than 30 days apart (this makes
the 12-year cycle of a 360-day savana chart use 365.24219-day years); a child shorter than a day is
split proportionally. The running search starts at birth and clamps a date before birth to birth.
"""
from __future__ import annotations

import swisseph as swe

TROPICAL_YEAR = 365.24219
BACKSTOP_DAYS = 30
SUB_DAY_DAYS = 1.0
MAX_CYCLES = 200


def _bounded_end(start: float, years: float, shift) -> float:
    naive = start + years * TROPICAL_YEAR
    try:
        real = shift(start, years)
    except Exception:       # legacy: swallows any error from the clock (see PENDING_OUTPUT_CHANGES.md)
        return naive
    if real is None or real <= start:      # legacy: a missing or non-advancing result falls back too
        return naive
    if abs(real - naive) > BACKSTOP_DAYS:
        return naive
    return real


def _roll(triple: tuple, k: int) -> tuple:
    return tuple((x + k) % 12 for x in triple)


def _children(parent_triple, start, end, years, shift):
    """[(triple, start, end, years)] for the 12 children of a period."""
    child_years = years / 12.0
    span = end - start
    out = []
    cursor = start
    for idx in range(12):
        if idx == 11:
            stop = end
        elif child_years * TROPICAL_YEAR < SUB_DAY_DAYS:
            stop = start + span * (idx + 1) / 12
        else:
            stop = _bounded_end(cursor, child_years, shift)
        out.append((_roll(parent_triple, idx), cursor, stop, child_years))
        cursor = stop
    return out


def running(current_jd: float, jd_at_dob: float, base_triple: tuple, shift, level: int) -> list:
    """The running [[triples so far], start (y, m, d, hour), end (y, m, d, hour)] rows down to
    `level` (1 or 2) at the local-clock JD `current_jd`; `shift(ref_local_jd, years)` counts dasha
    years on the chart's clock."""
    if current_jd < jd_at_dob:
        current_jd = jd_at_dob
    cursor = jd_at_dob
    chosen = None
    last = None
    for _ in range(MAX_CYCLES):
        cycle_end = _bounded_end(cursor, 12.0, shift)
        mahadashas = _children(base_triple, cursor, cycle_end, 12.0, shift)
        last = mahadashas[-1]
        for child in mahadashas:
            if child[1] <= current_jd < child[2]:
                chosen = child
                break
        if chosen is not None:
            break
        cursor = cycle_end
    if chosen is None:
        # legacy: after MAX_CYCLES (200) cycles without a match, the last Mahadasha of the last
        # cycle is used (a date more than ~2,400 years after birth reads as that period)
        chosen = last
    triple, start, end, years = chosen
    path = [triple]
    ladder = [[list(path), swe.revjul(start, swe.GREG_CAL), swe.revjul(end, swe.GREG_CAL)]]
    for _ in range(2, level + 1):
        kids = _children(triple, start, end, years, shift)
        pick = next((k for k in kids if k[1] <= current_jd < k[2]), kids[-1])
        triple, start, end, years = pick
        path = path + [triple]
        ladder.append([list(path), swe.revjul(start, swe.GREG_CAL), swe.revjul(end, swe.GREG_CAL)])
    return ladder
