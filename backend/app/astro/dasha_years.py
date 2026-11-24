"""Length of a dasha year for the chart's `dasha_year` setting, and the clock that counts it.

No PyJHora and no engine state: callers hold the engine lock with the frame applied (the true
tropical / true sidereal years read the Sun from swisseph).
"""
from __future__ import annotations

from . import ephem
from .settings import CalcSettings

# Constant-length dasha years (days). These equal the values PyJHora applies for the same modes (its
# `sidereal_year` constant is 365.256364, which is what the reported dasha-year length has always
# shown; settings.DASHA_YEAR_DAYS carries the 365.256363 used by the native Vimshottari arithmetic).
TRUE_YEARS = ("true_tropical", "true_sidereal")
FIXED_YEAR_DAYS = {"julian": 365.25, "gregorian": 365.2425,
                   "sidereal": 365.256364, "savana_360": 360.0}


def dasha_year_days(cs: CalcSettings, jd, place) -> float:
    fixed = FIXED_YEAR_DAYS.get(cs.dasha_year)
    if fixed is not None:
        return fixed
    return ephem.solar_year_length(jd - place.timezone / 24.0, cs.dasha_year == "true_tropical", place)


def solar_clock(cs: CalcSettings, place):
    """Dasha clock for true_tropical / true_sidereal: years counted by the Sun's progression."""
    tropical = cs.dasha_year == "true_tropical"
    return lambda ref_ut, years: ephem.solar_arc_shift(ref_ut, years, tropical, place)


def dasha_clock(cs: CalcSettings, place):
    """Constant days per dasha year (fixed modes) or the Sun-progression clock."""
    fixed = FIXED_YEAR_DAYS.get(cs.dasha_year)
    return fixed if fixed is not None else solar_clock(cs, place)
