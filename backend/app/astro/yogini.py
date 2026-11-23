"""Yogini dasha (nakshatra based, eight lords, 36-year cycle).

Classical rule (Parashari tradition): the dasha lord at birth is found from the
Moon's nakshatra number n (1..27) as (n + 3) mod 8, with 0 meaning the eighth
Yogini, Sankata. The order and years are Mangala 1, Pingala 2, Dhanya 3,
Bhramari 4, Bhadrika 5, Ulka 6, Siddha 7, Sankata 8 (36 years), repeating. The
balance at birth is the part of the first period that matches the arc of the
Moon's nakshatra still to run. Each antardasha sequence starts from its
mahadasha lord and runs in the same order; an antardasha is the mahadasha's
length times its own years / 36.

All times are UT JDs. Durations are converted to dates by a "clock"
(`vimshottari.Clock`, or a plain float number of days per year), so the chart's
dasha-year setting decides the year length exactly as it does for Vimshottari.
"""
from collections.abc import Iterator

from .vimshottari import Clock, _is_clock

# Planet ids (Sun 0, Moon 1, Mars 2, Mercury 3, Jupiter 4, Venus 5, Saturn 6, Rahu 7)
# in Yogini order: Mangala, Pingala, Dhanya, Bhramari, Bhadrika, Ulka, Siddha, Sankata.
ORDER = (1, 0, 4, 2, 3, 6, 5, 7)
YEARS = {lord: i + 1 for i, lord in enumerate(ORDER)}
CYCLE_YEARS = 36
CYCLES = 3                      # 108 years, as the other dasha systems show

Period = tuple[tuple[int, ...], float, float]


def _shift(year_days: "float | Clock") -> Clock:
    if _is_clock(year_days):
        return year_days
    return lambda ref, years: ref + years * year_days


def start_lord(nakshatra: int) -> int:
    """Planet id of the Yogini running at birth for Moon nakshatra 1..27."""
    return ORDER[((nakshatra + 3) % 8 or 8) - 1]


def _sequence(first: int) -> list[int]:
    i = ORDER.index(first)
    return list(ORDER[i:] + ORDER[:i])


def birth_balance(moon_longitude: float) -> tuple[int, float, float]:
    """(first lord, fraction of its period already elapsed, years remaining)."""
    index, fraction = divmod((moon_longitude % 360) * 27 / 360, 1.0)
    lord = start_lord(int(index) + 1)
    return lord, fraction, YEARS[lord] * (1 - fraction)


def maha_periods(moon_longitude: float, birth_ut: float, year_days: "float | Clock") -> Iterator[Period]:
    """Mahadasas for three 36-year cycles; the first begins before birth by the elapsed share."""
    shift = _shift(year_days)
    first, fraction, _ = birth_balance(moon_longitude)
    start = shift(birth_ut, -fraction * YEARS[first])
    cursor, years = start, 0
    for _ in range(CYCLES):
        for lord in _sequence(first):
            years += YEARS[lord]
            end = shift(start, years)
            yield (lord,), cursor, end
            cursor = end


def children(lords: tuple[int, ...], start: float, end: float, year_days: "float | Clock") -> Iterator[Period]:
    """Antardasas of the mahadasa (lords,) over (start, end); the last ends at `end`."""
    shift = _shift(year_days)
    md = lords[0]
    seq = _sequence(md)
    cursor, elapsed = start, 0.0
    for i, lord in enumerate(seq):
        elapsed += YEARS[md] * YEARS[lord] / CYCLE_YEARS
        boundary = end if i == len(seq) - 1 else shift(start, elapsed)
        yield (md, lord), cursor, boundary
        cursor = boundary


def antar_periods(moon_longitude: float, birth_ut: float, year_days: "float | Clock") -> Iterator[Period]:
    for lords, start, end in maha_periods(moon_longitude, birth_ut, year_days):
        yield from children(lords, start, end, year_days)


def active_periods(moon_longitude: float, birth_ut: float, year_days: "float | Clock",
                   when_ut: float) -> list[Period]:
    """[mahadasa, antardasa] containing `when_ut` (start inclusive, end exclusive)."""
    for row in maha_periods(moon_longitude, birth_ut, year_days):
        if row[1] <= when_ut < row[2]:
            ad = next((c for c in children(*row, year_days) if c[1] <= when_ut < c[2]), None)
            return [row, ad] if ad else [row]
    return []
