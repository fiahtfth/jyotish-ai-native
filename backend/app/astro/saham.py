"""Sahams (Arabic parts) of the annual chart, ported from PyJHora for byte-identical output.

Ported from PyJHora horoscope/transit/saham.py (the fifteen sahams the Varsha view shows),
AGPL-3.0. Every saham is A - B + C taken in the day or the night order; when C does not lie between
B and A (going forward from B) 30 degrees are added. Legacy variants (docs/PENDING_OUTPUT_CHANGES.md):
night is "before sunrise or after sunset" at the local clock hour of the chart's own Julian day;
Laabha uses the fixed sign owners; Roga and Vyaapaara take one order by day and by night; the
Lagna is the Tajika-style Lagna (`tajaka.legacy_ascendant`) and the planets are the snapped D1.
"""
from __future__ import annotations

from . import constants as K
from . import ephem, tajaka


def _between(a: float, b: float, c: float) -> bool:
    """True when c lies between b and a, going forward from b."""
    return (c - b) % 360 <= (a - b) % 360


def _formula(a: float, b: float, c: float) -> float:
    value = a - b + c
    if not _between(a, b, c):
        value += 30
    return value


class Chart:
    def __init__(self, jd_local: float, place):
        ephem._observer(place)
        chart = tajaka.chart_at(jd_local, place)
        self.long = {p: pos[0] * 30 + pos[1] for p, pos in chart if p != "L"}
        self.sign = {p: pos[0] for p, pos in chart if p != "L"}
        self.lagna_sign = chart[0][1][0]
        self.lagna = chart[0][1][0] * 30 + chart[0][1][1]
        hour = ephem.jd_to_ymdh(jd_local)[3]
        self.night = hour < ephem.sunrise_hours(jd_local, place) or hour > ephem.sunset_hours(jd_local, place)


def _by_night(c: Chart, day: tuple, night: tuple) -> float:
    return _formula(*(night if c.night else day)) % 360


SUN, MOON, MARS, MERCURY, JUPITER, VENUS, SATURN = range(7)


def punya(c: Chart):
    L = c.long
    return _by_night(c, (L[MOON], L[SUN], c.lagna), (L[SUN], L[MOON], c.lagna))


def vidya(c: Chart):
    L = c.long
    return _by_night(c, (L[SUN], L[MOON], c.lagna), (L[MOON], L[SUN], c.lagna))


def yasas(c: Chart):
    L, P = c.long, punya(c)
    return _by_night(c, (L[JUPITER], P, c.lagna), (P, L[JUPITER], c.lagna))


def mitra(c: Chart):
    L, P = c.long, punya(c)
    return _by_night(c, (L[JUPITER], P, L[VENUS]), (P, L[JUPITER], L[VENUS]))


def mahatmaya(c: Chart):
    L, P = c.long, punya(c)
    return _by_night(c, (P, L[MARS], c.lagna), (L[MARS], P, c.lagna))


def asha(c: Chart):
    L = c.long
    return _by_night(c, (L[SATURN], L[MARS], c.lagna), (L[MARS], L[SATURN], c.lagna))


def bhratri(c: Chart):
    L = c.long
    return _formula(L[JUPITER], L[SATURN], c.lagna) % 360


def pithri(c: Chart):
    L = c.long
    return _by_night(c, (L[SATURN], L[SUN], c.lagna), (L[SUN], L[SATURN], c.lagna))


def maathri(c: Chart):
    L = c.long
    return _by_night(c, (L[MOON], L[VENUS], c.lagna), (L[VENUS], L[MOON], c.lagna))


def puthra(c: Chart):
    L = c.long
    return _by_night(c, (L[JUPITER], L[MOON], c.lagna), (L[MOON], L[JUPITER], c.lagna))


def karma(c: Chart):
    L = c.long
    return _by_night(c, (L[MARS], L[MERCURY], c.lagna), (L[MERCURY], L[MARS], c.lagna))


def roga(c: Chart):
    return (c.lagna - c.long[MOON] + c.lagna) % 360


def vivaha(c: Chart):
    L = c.long
    return _by_night(c, (L[VENUS], L[SATURN], c.lagna), (L[SATURN], L[VENUS], c.lagna))


def vyaapaara(c: Chart):
    L = c.long
    return _formula(L[MARS], L[SATURN], c.lagna) % 360


def laabha(c: Chart):
    eleventh = (c.lagna_sign + 10) % 12
    lord = K.SIGN_LORD[eleventh]            # fixed owners (Scorpio Mars, Aquarius Saturn)
    return _formula(c.lagna + 10 * 30.0, c.long[lord], c.lagna) % 360


SAHAMS = [("Punya", punya), ("Vidya", vidya), ("Yasas", yasas), ("Mitra", mitra), ("Mahatmya", mahatmaya),
          ("Asha", asha), ("Bhratri", bhratri), ("Pithri", pithri), ("Maathri", maathri),
          ("Puthra", puthra), ("Karma", karma), ("Roga", roga), ("Vivaha", vivaha),
          ("Vyaapaara", vyaapaara), ("Laabha", laabha)]


def compute(jd_local: float, place) -> dict:
    """{name: longitude} for the fifteen sahams at a local-clock JD."""
    chart = Chart(jd_local, place)
    return {name: fn(chart) for name, fn in SAHAMS}
