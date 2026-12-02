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


ONE_ARC_SECOND = 1 / 3600.0


def snap_sign(longitude: float) -> tuple:
    """(sign, degree in sign); a longitude within one arc second below a sign end rolls into the
    next sign at 0 degrees (the rule PyJHora's divisional-chart code applies to every planet)."""
    sign = int(((longitude / 360.0) % 1) * 12)
    deg = (longitude - sign * 30) % 30
    if int(deg + ONE_ARC_SECOND) == 30:
        return (sign + 1) % 12, 0
    return sign, deg


def snap_position(pos) -> tuple:
    """`snap_sign` for a (sign, degree) pair."""
    sign, deg = pos
    if int(deg + ONE_ARC_SECOND) == 30:
        return (int(sign) + 1) % 12, 0
    return pos[0], pos[1]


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


# ------------------------------------------------------------------ solar-arc time

TROPICAL_YEAR = 365.242190
SIDEREAL_YEAR = 365.256363
_TROPICAL_FLAGS = swe.FLG_SWIEPH | swe.FLG_TROPICAL | swe.FLG_SPEED


def _sun_flags(tropical: bool) -> int:
    # tropical solar years are geocentric, apparent, and ignore the ayanamsa
    return _TROPICAL_FLAGS if tropical else _FLAGS


def solar_arc_shift(ref_ut, years, tropical=False, place=None, tol=1e-8) -> float:
    """UT JD at which the Sun has travelled `years` x 360 degrees from where it was at `ref_ut`.

    Negative `years` look backwards. This measures dasha years by the Sun's own
    progression (true tropical / true sidereal years) instead of a fixed day count.
    """
    if years == 0:
        return ref_ut
    flags = _sun_flags(tropical)
    if not tropical:
        _observer(place)
    lon0 = swe.calc_ut(ref_ut, swe.SUN, flags)[0][0]
    target = lon0 + years * 360.0
    jd = ref_ut + years * (TROPICAL_YEAR if tropical else SIDEREAL_YEAR)
    for _ in range(60):
        values = swe.calc_ut(jd, swe.SUN, flags)[0]
        diff = _signed(values[0] - target)
        if abs(diff) < tol:
            return jd
        jd -= diff / values[3]
    raise EphemerisError("solar arc did not converge")


def sun_crossing_after(longitude, jd_ut_, tropical=False, place=None, tol=1e-8) -> float:
    """First UT JD >= `jd_ut_` at which the Sun reaches `longitude` (degrees)."""
    flags = _sun_flags(tropical)
    if not tropical:
        _observer(place)
    values = swe.calc_ut(jd_ut_, swe.SUN, flags)[0]
    jd = jd_ut_ + ((longitude - values[0]) % 360.0) / values[3]
    for _ in range(60):
        values = swe.calc_ut(jd, swe.SUN, flags)[0]
        diff = _signed(values[0] - longitude)
        if abs(diff) < tol:
            return jd
        jd -= diff / values[3]
    raise EphemerisError("solar crossing did not converge")


def solar_year_length(jd_ut_, tropical=False, place=None) -> float:
    """Length in days of the Sun's revolution that frames `jd_ut_`.

    Tropical: one revolution starting at `jd_ut_`. Sidereal: the span between the
    sidereal Aries ingresses on either side of `jd_ut_`.
    """
    if tropical:
        return solar_arc_shift(jd_ut_, 1, True) - jd_ut_
    nxt = sun_crossing_after(0.0, jd_ut_, False, place)
    return nxt - solar_arc_shift(nxt, -1, False, place)


# ------------------------------------------------------------------ sunrise / sunset

SET_FLAGS = swe.CALC_SET | swe.BIT_HINDU_RISING | swe.BIT_NO_REFRACTION | swe.BIT_DISC_CENTER


def _rise_set_hours(jd_local_, place, flag) -> float:
    """Local clock hours (of the civil date of `jd_local_`) of sunrise / sunset, centre of disc,
    no refraction, Hindu rising; the transit search starts at local midnight."""
    y, m, d, _ = swe.revjul(jd_local_, swe.GREG_CAL)
    midnight = swe.julday(y, m, d, 0.0)
    tz = place.timezone
    _observer(place)
    status, times = swe.rise_trans(midnight - tz / 24, swe.SUN,
                                   geopos=(place.longitude, place.latitude,
                                           getattr(place, "elevation", 0.0) or 0.0),
                                   rsmi=flag, flags=_FLAGS)
    if status < 0:
        raise EphemerisError("the Sun does not rise or set on this date at this latitude")
    return (times[0] - midnight) * 24 + tz


def sunrise_hours(jd_local_, place) -> float:
    return _rise_set_hours(jd_local_, place, RISE_FLAGS)


def sunset_hours(jd_local_, place) -> float:
    return _rise_set_hours(jd_local_, place, SET_FLAGS)


def clock_jd(jd_local_, hours: float) -> float:
    """Local-clock Julian day of the civil date of `jd_local_` at clock time `hours`, after the
    time is cut to hours, minutes and whole (rounded) seconds."""
    y, m, d, _ = swe.revjul(jd_local_, swe.GREG_CAL)
    h = int(hours)
    minutes = (hours - h) * 60
    mi = int(minutes)
    sec = round((minutes - mi) * 60)
    # the clock-time carry rules of PyJHora's to_dms: an hour outside 0..23 wraps (the date stays),
    # 60 seconds carry into the minute, 60 minutes into the hour
    if h > 23:
        h %= 24
    elif h < 0:
        h, mi, sec = abs(h) % 24, abs(mi), abs(sec)
    if sec == 60:
        mi += 1
        sec = 0
    if mi == 60:
        h += 1
        mi = 0
    return swe.julday(y, m, d, h + mi / 60.0 + sec / 3600.0)


def clock_hours(jd_local_, hours: float) -> float:
    """Hour-of-day read back from `clock_jd`: the resolution at which sunrise / sunset times feed
    the strength rules."""
    return swe.revjul(clock_jd(jd_local_, hours), swe.GREG_CAL)[3]


def sunrise_jd(jd_local_, place) -> float:
    """Local-clock Julian day of the day's sunrise to whole-second resolution."""
    return clock_jd(jd_local_, sunrise_hours(jd_local_, place))


def midnight_hours(jd_local_, place, legacy: bool = False) -> float:
    """Clock hour of midnight: 12 hours after half the sum of this day's sunrise and the previous
    sunset (both as clock hours), modulo 24 (Kolkata, 1 March 2000: 23.81).

    `legacy` (the caller passes legacy.A2_MIDNIGHT; this module imports nothing of the app): the old
    mirrored reading, 12 - mid when that half-sum is before noon and mid - 12 otherwise, which gives
    0.19 for the Kolkata date."""
    rise = clock_hours(jd_local_, sunrise_hours(jd_local_, place))
    prev = jd_local_ - 1
    prev_set = clock_hours(prev, sunset_hours(prev, place))
    mid = 0.5 * (rise + prev_set)
    if legacy:
        return 12 - mid if mid < 12 else mid - 12
    return (mid + 12) % 24


def day_hours(jd_local_, place) -> tuple:
    """(sunrise, sunset) local hours of the civil date."""
    return sunrise_hours(jd_local_, place), sunset_hours(jd_local_, place)
