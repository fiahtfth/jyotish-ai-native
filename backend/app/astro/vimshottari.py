"""Exact Moon-arc balance and proportional Vimshottari periods in UT."""
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from .constants import NAK_LORD_SEQUENCE

YEARS = {8: 7, 5: 20, 0: 6, 1: 10, 2: 7, 7: 18, 4: 16, 6: 19, 3: 17}
Period = tuple[tuple[int, ...], float, float]


def _sequence(first: int) -> list[int]:
    order: list[int] = NAK_LORD_SEQUENCE
    i = order.index(first)
    return order[i:] + order[:i]


def birth_balance(moon_longitude: float) -> tuple[int, float, float]:
    """Return the first lord, fractional elapsed arc, and remaining dasha years."""
    nakshatra, fraction = divmod((moon_longitude % 360) * 27 / 360, 1.0)
    lord = NAK_LORD_SEQUENCE[int(nakshatra) % 9]
    return lord, fraction, YEARS[lord] * (1 - fraction)


def _children(lords: tuple[int, ...], start: float, end: float) -> Iterator[Period]:
    elapsed = 0
    first = start
    length = end - start
    for lord in _sequence(lords[-1]):
        elapsed += YEARS[lord]
        boundary = end if elapsed == 120 else start + length * elapsed / 120
        yield (*lords, lord), first, boundary
        first = boundary


# A dasha "clock" maps (reference UT JD, elapsed dasha years) -> UT JD. A float year
# length is the constant-day clock; true tropical / sidereal years pass a callable that
# follows the Sun's own progression (see ephem.solar_arc_shift).
Clock = Callable[[float, float], float]


def _is_clock(year_days) -> bool:
    return callable(year_days)


def maha_periods(moon_longitude: float, birth_ut: float, year_days: "float | Clock") -> Iterator[Period]:
    first, fraction, _ = birth_balance(moon_longitude)
    if _is_clock(year_days):
        start = year_days(birth_ut, -fraction * YEARS[first])
        cursor, years = start, 0
        for lord in _sequence(first):
            years += YEARS[lord]
            end = year_days(start, years)
            yield (lord,), cursor, end
            cursor = end
        return
    start = birth_ut - fraction * YEARS[first] * year_days
    cursor = start
    years = 0
    for lord in _sequence(first):
        years += YEARS[lord]
        end = start + years * year_days
        yield (lord,), cursor, end
        cursor = end


def clock_children(lords: tuple[int, ...], start: float, end: float, clock: Clock) -> Iterator[Period]:
    """Sub-periods of (start, end) whose boundaries sit where the clock has run each
    lord's proportional share (lord years x parent years / 120); the last child ends at `end`."""
    parent_years = YEARS[lords[-1]] * _parent_scale(lords)
    seq = _sequence(lords[-1])
    cursor, elapsed = start, 0.0
    for i, lord in enumerate(seq):
        elapsed += YEARS[lord] * parent_years / 120
        boundary = end if i == len(seq) - 1 else clock(start, elapsed)
        yield (*lords, lord), cursor, boundary
        cursor = boundary


def _parent_scale(lords: tuple[int, ...]) -> float:
    """Years of the period `lords` = last lord's years scaled by every ancestor's share."""
    scale = 1.0
    for lord in lords[:-1]:
        scale *= YEARS[lord] / 120
    return scale


def antar_periods(moon_longitude: float, birth_ut: float, year_days: "float | Clock") -> Iterator[Period]:
    for lords, start, end in maha_periods(moon_longitude, birth_ut, year_days):
        if _is_clock(year_days):
            yield from clock_children(lords, start, end, year_days)
        else:
            yield from _children(lords, start, end)


def active_periods(moon_longitude: float, birth_ut: float, year_days: "float | Clock",
                   when_ut: float) -> list[Period]:
    expand = (lambda *r: clock_children(*r, year_days)) if _is_clock(year_days) else _children
    for row in maha_periods(moon_longitude, birth_ut, year_days):
        if row[1] <= when_ut < row[2]:
            periods = [row]
            for _ in range(2):
                periods.append(next(child for child in expand(*periods[-1])
                                    if child[1] <= when_ut < child[2]))
            return periods
    return []


def pd_periods(antar_rows: Iterable[dict[str, Any]], start_jd: float, end_jd: float) -> list[dict[str, Any]]:
    """Pratyantar (level-3) periods overlapping [start_jd, end_jd] (local-JD, same frame as the rows).

    `antar_rows` are facts["vimshottari"]["periods"] entries ({"lords": [names], "start_jd", "end_jd"}).
    Children are the proportional subdivision used by the engine itself (`_children`), so PDs tile
    each AD exactly. Returns [{"lords": [MD, AD, PD names], "start_jd", "end_jd"}] in time order.
    """
    from .constants import PLANET_NAMES
    pid = {name: i for i, name in PLANET_NAMES.items()}
    out = []
    for row in antar_rows:
        if row["end_jd"] <= start_jd or row["start_jd"] >= end_jd:
            continue
        lords = tuple(pid[n] for n in row["lords"][:2])
        for pl, s, e in _children(lords, row["start_jd"], row["end_jd"]):
            if e > start_jd and s < end_jd:
                out.append({"lords": [PLANET_NAMES[x] for x in pl], "start_jd": s, "end_jd": e})
    return out



def chart_pd_periods(row, birth):
    """Subdivide the AD using the same clock as its parent. Input/output are chart-local JD."""
    from . import dasha_years, ephem
    from .constants import PLANET_NAMES
    from .engine import apply, calc_lock
    start, end = row["start_jd"], row["end_jd"]
    if birth.settings.dasha_year not in dasha_years.TRUE_YEARS:
        return pd_periods([row], start, end)
    ids = {name: i for i, name in PLANET_NAMES.items()}
    lords = tuple(ids[n] for n in row["lords"][:2])
    offset = birth.tz_offset / 24
    place = ephem.Place(birth.place_label, birth.lat, birth.lon, birth.tz_offset)
    with calc_lock:
        apply(birth.settings)
        clock = dasha_years.solar_clock(birth.settings, place)
        return [{"lords": [PLANET_NAMES[l] for l in names], "start_jd": a + offset, "end_jd": b + offset}
                for names, a, b in clock_children(lords, start - offset, end - offset, clock)]
