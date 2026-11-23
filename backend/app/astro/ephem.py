"""Swiss Ephemeris primitives used by every runtime calculation.

Imports only `swisseph` and the standard library. Swiss Ephemeris keeps its
sidereal mode and topocentric observer in process globals, so every caller
must hold `engine.calc_lock` after `engine.apply(cs)`; this module keeps the
frame it was last given (`apply_frame`) in module state.

Time conventions (same as the rest of the engine):
  * "local JD" = Julian day of the civil clock reading (what PyJHora calls jd);
  * "UT JD"    = local JD - timezone/24 (what Swiss Ephemeris consumes).
"""
import math
import os
from typing import NamedTuple

import swisseph as swe

# data/ephe ships the .se1 files plus sefstars.txt (TRUE_CITRA needs the
# fixed-star file) and seleapsec.txt.
EPHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data", "ephe"))

AYANAMSA_IDS = {
    "LAHIRI": swe.SIDM_LAHIRI,
    "LAHIRI_ICRC": swe.SIDM_LAHIRI_ICRC,
    "LAHIRI_1940": swe.SIDM_LAHIRI_1940,
    "LAHIRI_VP285": swe.SIDM_LAHIRI_VP285,
    "TRUE_CITRA": swe.SIDM_TRUE_CITRA,
}

# Planet ids used across the app: 0..6 = Sun..Saturn, 7 = Rahu, 8 = Ketu.
CLASSICAL_BODIES = (swe.SUN, swe.MOON, swe.MARS, swe.MERCURY, swe.JUPITER, swe.VENUS, swe.SATURN)
# Sunrise: centre of disc, no refraction, Hindu rising (PyJHora RISE_FLAGS).
RISE_FLAGS = swe.CALC_RISE | swe.BIT_HINDU_RISING | swe.BIT_NO_REFRACTION | swe.BIT_DISC_CENTER

_FLAGS = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_TRUEPOS | swe.FLG_SPEED
_NODE = swe.MEAN_NODE
_configured = False


class Place(NamedTuple):
    name: str
    latitude: float
    longitude: float
    timezone: float

    @property
    def elevation(self) -> float:
        return 0.0


class EphemerisError(ValueError):
    pass


# ------------------------------------------------------------------ setup

def configure(*extra_paths: str) -> None:
    """Point Swiss Ephemeris at data/ephe (plus optional fallback directories)."""
    global _configured
    swe.set_ephe_path(os.pathsep.join([EPHE_DIR, *extra_paths]))
    _configured = True


def set_ayanamsa(name: str) -> None:
    swe.set_sid_mode(AYANAMSA_IDS[name])


def planet_flags(cs) -> int:
    """Swiss flags for planet longitudes under `cs` (PyJHora's default build)."""
    flags = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED
    if cs.positions == "true":
        flags |= swe.FLG_TRUEPOS
    if cs.center == "topocentric":
        flags |= swe.FLG_TOPOCTR
    return flags


def apply_frame(cs) -> None:
    """Set the ayanamsa, planet flags and node kind for `cs` (swe + module state)."""
    global _FLAGS, _NODE
    set_ayanamsa(cs.ayanamsa)
    _FLAGS = planet_flags(cs)
    _NODE = swe.TRUE_NODE if cs.node == "true" else swe.MEAN_NODE


def flags() -> int:
    return _FLAGS


def node_body() -> int:
    return _NODE


def _observer(place) -> None:
    """Topocentric positions need swe.set_topo before every place-aware call."""
    if place is not None and _FLAGS & swe.FLG_TOPOCTR:
        swe.set_topo(place.longitude, place.latitude, getattr(place, "elevation", 0.0) or 0.0)


# ------------------------------------------------------------------ time

def julian_day(y, m, d, h=0, mi=0, s=0) -> float:
    """Local-clock Julian day (identical to PyJHora utils.julian_day_number)."""
    return swe.julday(y, m, d, h + mi / 60.0 + s / 3600.0)


def jd_local(birth) -> float:
    return julian_day(birth.year, birth.month, birth.day, birth.hour, birth.minute, birth.second)


def jd_ut(birth) -> float:
    return jd_local(birth) - birth.tz_offset / 24.0


def jd_to_ymdh(jd) -> tuple:
    """(year, month, day, fractional hour) of a Julian day (Gregorian calendar)."""
    return swe.revjul(jd, swe.GREG_CAL)


# ------------------------------------------------------------------ positions

def sidereal_longitude(jd_ut_, body, place=None) -> float:
    _observer(place)
    return swe.calc_ut(jd_ut_, body, _FLAGS)[0][0] % 360


def ascendant(jd_ut_, lat, lon) -> tuple:
    """(sign, degree-in-sign) of the sidereal ascendant."""
    asc = swe.houses_ex(jd_ut_, lat, lon, b"W", swe.FLG_SIDEREAL)[1][0]
    sign, degree = divmod(asc % 360, 30)
    return int(sign), degree


def speeds(jd_ut_, place=None) -> dict:
    """{planet id: longitude speed in deg/day}; Ketu carries Rahu's speed."""
    _observer(place)
    out = {pid: float(swe.calc_ut(jd_ut_, body, _FLAGS)[0][3])
           for pid, body in enumerate(CLASSICAL_BODIES)}
    out[7] = out[8] = float(swe.calc_ut(jd_ut_, _NODE, _FLAGS)[0][3])
    return out


def retrograde(jd_ut_, place=None) -> set:
    """Retrograde planet ids (Mars..Saturn by speed; Rahu/Ketu by node speed)."""
    sp = speeds(jd_ut_, place)
    return {pid for pid in range(2, 9) if sp[pid] < 0}


# ------------------------------------------------------------------ events

def _signed(d: float) -> float:
    return (d + 180.0) % 360.0 - 180.0


def solar_return(jd_ut_birth, k, place=None, tol=1e-7) -> float:
    """UT JD of the k-th return of the Sun to its natal sidereal longitude (k >= 1)."""
    target = sidereal_longitude(jd_ut_birth, swe.SUN, place)
    jd = jd_ut_birth + k * 365.256363
    for _ in range(50):
        values = swe.calc_ut(jd, swe.SUN, _FLAGS)[0]
        diff = _signed(values[0] - target)
        if abs(diff) < tol:
            return jd
        jd -= diff / values[3]
    raise EphemerisError("solar return did not converge")


def next_eclipse(kind, jd_ut_, place) -> float:
    """UT JD of maximum of the next solar/lunar eclipse visible-search from `jd_ut_`."""
    geopos = (place.longitude, place.latitude, getattr(place, "elevation", 0.0) or 0.0)
    fn = swe.sol_eclipse_when_loc if kind == "solar" else swe.lun_eclipse_when_loc
    retflag, tret, _ = fn(jd_ut_, geopos)
    if retflag == -1:
        raise EphemerisError(f"{kind} eclipse search failed")
    return tret[0]


def weekday(jd_local_, place) -> int:
    """Vedic weekday (sunrise to sunrise), 0 = Sunday .. 6 = Saturday."""
    civil = math.floor(jd_local_ + 1.5) % 7
    y, m, d, hour = swe.revjul(jd_local_, swe.GREG_CAL)
    tz = place.timezone
    midnight = swe.julday(y, m, d, 0.0)
    _observer(place)
    rise = swe.rise_trans(midnight - tz / 24, swe.SUN,
                          geopos=(place.longitude, place.latitude, getattr(place, "elevation", 0.0) or 0.0),
                          rsmi=RISE_FLAGS, flags=_FLAGS)[1][0]
    sunrise_local_hour = (rise - midnight) * 24 + tz
    return (civil - 1) % 7 if hour < sunrise_local_hour else civil
