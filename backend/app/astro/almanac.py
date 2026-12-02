"""Panchanga primitives: sunrise/sunset, tithi, nakshatra, yoga, karana, vaara, the kaalams,
choghadiya, lunar month and the Gulika / Maandi upagrahas.

Ported from PyJHora (jhora.panchanga.drik and jhora.utils), AGPL-3.0, so the app's daily panchang,
muhurta scan and special points no longer import PyJHora at runtime. This is a parity-first port:
every formula, rounding step and quirk is kept (tests/test_almanac_parity.py compares each function
with PyJHora as an oracle and tests/test_golden_native.py freezes the results). Quirks that look
like defects are marked `legacy:` and listed in docs/PENDING_OUTPUT_CHANGES.md.

Time conventions as in `ephem`: a "local JD" is the Julian day of the civil clock reading, a "UT JD"
is the local JD minus timezone/24. Swiss Ephemeris state is process-global, so callers hold
`engine.calc_lock` after `engine.apply(cs)` (or `ephem.apply_frame(cs)` in tests).
"""
import math
import warnings

import swisseph as swe

from . import ephem, legacy
from .tajaka import legacy_ascendant

# PyJHora const.mahabharatha_tithi_julian_day: before this date the tithi count is shifted by one
# (Dr. Jayasree Saranatha's Mahabharata date validation). No modern date reaches it.
MAHABHARATA_TITHI_JD = 588465.0

# const.day_rulers / const.night_rulers: planet id (0 Sun .. 6 Saturn, -1 = Rahu's part) of each
# eighth of the day / night by weekday; const.gauri_choghadiya_*_table: choghadiya type by weekday.
DAY_RULERS = [[0, 1, 2, 3, 4, 5, 6, -1], [1, 2, 3, 4, 5, 6, -1, 0], [2, 3, 4, 5, 6, -1, 0, 1],
              [3, 4, 5, 6, -1, 0, 1, 2], [4, 5, 6, -1, 0, 1, 2, 3], [5, 6, -1, 0, 1, 2, 3, 4],
              [6, -1, 0, 1, 2, 3, 4, 5]]
NIGHT_RULERS = [[4, 5, 6, -1, 0, 1, 2, 3], [5, 6, -1, 0, 1, 2, 3, 4], [6, -1, 0, 1, 2, 3, 4, 5],
                [0, 1, 2, 3, 4, 5, 6, -1], [1, 2, 3, 4, 5, 6, -1, 0], [2, 3, 4, 5, 6, -1, 0, 1],
                [3, 4, 5, 6, -1, 0, 1, 2]]
GAURI_DAY = [[0, 1, 2, 3, 4, 5, 6, 0], [3, 4, 5, 6, 0, 1, 2, 3], [6, 0, 1, 2, 3, 4, 5, 6],
             [2, 3, 4, 5, 6, 0, 1, 2], [5, 6, 0, 1, 2, 3, 4, 5], [1, 2, 3, 4, 5, 6, 0, 1],
             [4, 5, 6, 0, 1, 2, 3, 4]]
GAURI_NIGHT = [[5, 3, 1, 6, 4, 2, 0, 5], [1, 6, 4, 2, 0, 5, 3, 1], [4, 2, 0, 5, 3, 1, 6, 4],
               [0, 5, 3, 1, 6, 4, 2, 0], [3, 1, 6, 4, 2, 0, 5, 3], [6, 4, 2, 0, 5, 3, 1, 6],
               [2, 0, 5, 3, 1, 6, 4, 2]]

# Offsets (fractions of the day) at which each kaalam starts, by weekday Sunday .. Saturday.
KAALAM_OFFSETS = {"raahu": [0.875, 0.125, 0.75, 0.5, 0.625, 0.375, 0.25],
                  "gulikai": [0.75, 0.625, 0.5, 0.375, 0.25, 0.125, 0.0],
                  "yamagandam": [0.5, 0.375, 0.25, 0.125, 0.0, 0.75, 0.625]}

# Rahu as the muhurta scan reads it: PyJHora's const._RAHU is always swe.TRUE_NODE, whatever node
# kind the chart uses (the other bodies are swisseph's own ids: Sun 0, Moon 1, ...).
RAHU_BODY = swe.TRUE_NODE


# ------------------------------------------------------------------ helpers (jhora.utils)

def clock_string(hours: float) -> str:
    """'HH:MM:SS' for decimal hours (jhora.utils.to_dms, 24-hour format); hours outside 0..23 wrap
    with a ' (+n)' / ' (-n)' day suffix. Legacy: a negative time under one hour reads '00:-30:00'
    (the minutes keep their sign) and a carry can print hour 24 with no suffix."""
    d = int(hours)
    mins = (hours - d) * 60
    m = int(mins)
    s = round((mins - m) * 60)
    suffix = ""
    if d > 23:
        q = d // 24
        d = d % 24
        suffix = f" (+{q})" if q > 0 else ""
    elif d < 0:
        q = abs(d) // 24 + 1
        d = abs(d) % 24
        m = abs(m)
        s = abs(s)
        suffix = f" (-{q})" if q > 0 else ""
    if s == 60:
        m += 1
        s = 0
    if m == 60:
        d += 1
        m = 0
    return str(d).zfill(2) + ":" + str(m).zfill(2) + ":" + str(s).zfill(2) + suffix


def unwrap_angles(angles: list) -> list:
    """Make a series of angles continuous across 360 -> 0 (jhora.utils.unwrap_angles)."""
    result = [angles[0]]
    for i in range(1, len(angles)):
        angle = angles[i]
        if angle < result[i - 1]:
            angle += 360
        result.append(angle)
    return result


def extend_angle_range(angles: list, target: float) -> list:
    extended = angles[:]
    while max(extended) - min(extended) < target:
        extended = extended + [angle + 360 for angle in angles]
    return extended


def normalize_angle(angle: float, start: float = 0) -> float:
    while angle >= start + 360:
        angle -= 360
    while angle < start:
        angle += 360
    return angle


def inverse_lagrange(x: list, y: list, ya: float) -> float:
    """x at which the Lagrange polynomial through (x, y) equals ya (jhora.utils.inverse_lagrange)."""
    assert len(x) == len(y)
    total = 0
    for i in range(len(x)):
        numer = 1
        denom = 1
        for j in range(len(x)):
            if j != i:
                numer *= (ya - y[j])
                denom *= (y[i] - y[j])
        total += numer * x[i] / denom
    return total


def get_fraction(start_hours: float, end_hours: float, at_hours: float) -> float:
    length = end_hours - start_hours
    return min((end_hours - at_hours) / length, 1.0)


def nakshatra_pada(longitude: float) -> list:
    """[nakshatra 1..27, pada 1..4, degrees into the nakshatra]."""
    one_star = 360 / 27
    one_pada = 360 / 108
    quotient = int(longitude / one_star)
    remainder = longitude % one_star
    pada = int(remainder / one_pada)
    return [1 + quotient, 1 + pada, remainder]


# ------------------------------------------------------------------ sunrise / sunset

def _rise_set(jd_local, place, flag) -> list:
    """[local hours, 'HH:MM:SS', local JD at whole-second resolution] of the Sun's rise or set on
    the civil date of `jd_local` (centre of disc, no refraction, Hindu rising).

    Legacy: where the Sun does not rise or set (polar day / night) Swiss Ephemeris reports status -2
    and time 0.0; PyJHora uses that time anyway, so the result is a meaningless huge negative clock
    time rather than an error. Kept as is."""
    y, m, d, _ = swe.revjul(jd_local, swe.GREG_CAL)
    midnight = swe.julday(y, m, d, 0.0)
    tz = place.timezone
    ephem._observer(place)
    result = swe.rise_trans(midnight - tz / 24, swe.SUN,
                            geopos=(place.longitude, place.latitude,
                                    getattr(place, "elevation", 0.0) or 0.0),
                            rsmi=flag, flags=ephem.flags())
    hours = (result[1][0] - midnight) * 24 + tz
    return [hours, clock_string(hours), ephem.clock_jd(jd_local, hours)]


def sunrise(jd_local, place) -> list:
    return _rise_set(jd_local, place, ephem.RISE_FLAGS)


def sunset(jd_local, place) -> list:
    return _rise_set(jd_local, place, ephem.SET_FLAGS)


def day_length(jd_local, place) -> float:
    return sunset(jd_local, place)[0] - sunrise(jd_local, place)[0]


def night_length(jd_local, place) -> float:
    return 24.0 + sunrise(jd_local + 1, place)[0] - sunset(jd_local, place)[0]


def vaara(jd_local, place) -> int:
    """Vedic weekday (sunrise to sunrise), 0 = Sunday."""
    return ephem.weekday(jd_local, place)


# ------------------------------------------------------------------ longitudes and speeds

def _longitude(jd_ut, body, place) -> float:
    return ephem.sidereal_longitude(jd_ut, body, place)


def _speed(jd_local, body, place) -> float:
    """Longitude speed (deg/day) of `body` at a local-clock JD."""
    ephem._observer(place)
    return swe.calc_ut(jd_local - place.timezone / 24., body, ephem.flags())[0][3]


# ------------------------------------------------------------------ tithi

def _tithi_at(jd_local, place, jd_hours) -> list:
    """[tithi, start hours, end hours] with the end time from the Moon's and Sun's daily speeds.
    `jd_hours` is the clock hour of the *first* instant asked about, also for the follow-up call
    (PyJHora's closure keeps it)."""
    jd_ut = jd_local - place.timezone / 24.
    total = (_longitude(jd_ut, swe.MOON, place) - _longitude(jd_ut, swe.SUN, place)) % 360
    one_tithi = 360 / 30
    tit = math.ceil(total / one_tithi)
    tithi_no = int(tit)
    degrees_left = tit * one_tithi - total
    one_day_hours = day_length(jd_local, place) + night_length(jd_local, place)
    moon_speed = _speed(jd_local, swe.MOON, place)
    sun_speed = _speed(jd_local, swe.SUN, place)
    end_time = jd_hours + (degrees_left / (1 * (moon_speed - sun_speed)) * one_day_hours)
    frac_left = degrees_left / one_tithi
    start_time = end_time - (end_time - jd_hours) / frac_left   # legacy: ZeroDivisionError when frac_left == 0
    if jd_local < MAHABHARATA_TITHI_JD:
        tithi_no = tithi_no % 30 + 1
    return [tithi_no, start_time, end_time]


def tithi(jd_local, place) -> list:
    """[tithi 1..30, start, end] and, if the tithi ends before midnight, [next tithi, start, end];
    times are float hours from the local midnight of the date of `jd_local`."""
    jd_hours = swe.revjul(jd_local, swe.GREG_CAL)[3]
    ret = _tithi_at(jd_local, place, jd_hours)
    if ret[2] < 24:
        nxt = _tithi_at(jd_local + ret[2] / 24, place, jd_hours)
        ret += [ret[0] % 30 + 1, ret[2], ret[2] + nxt[2]]
    return ret


# ------------------------------------------------------------------ nakshatra

def _nakshatra_ending(jd_local, place) -> list:
    """[nakshatra, pada, end hours, next nakshatra, pada, next end hours] from the Moon's longitude
    at sunrise (5-point inverse Lagrange). Legacy: sunrise is looked up for the civil date of the
    *UT* instant and the sunrise instant is then treated as UT."""
    tz = place.timezone
    jd_midnight = swe.julday(*swe.revjul(jd_local, swe.GREG_CAL)[:3], 0.0)
    jd_ut = jd_local - tz / 24.
    rise = sunrise(jd_ut, place)[2]
    offsets = [0.0, 0.25, 0.5, 0.75, 1.0]
    longitudes = [_longitude(rise + t, swe.MOON, place) for t in offsets]
    unwrapped = unwrap_angles(longitudes)
    extended = extend_angle_range(unwrapped, 360)
    x = offsets * (len(extended) // len(unwrapped))
    nak_no, padam_no, _ = nakshatra_pada(_longitude(jd_ut, swe.MOON, place))
    y_check = normalize_angle(nak_no * 360 / 27, start=min(extended))
    approx_end = inverse_lagrange(x, extended, y_check)
    ends = (rise - jd_midnight + approx_end) * 24 + tz
    answer = [nak_no, padam_no, ends]
    leap_nak = nak_no + 1
    y_check = normalize_angle(leap_nak * 360 / 27, start=min(extended))
    approx_end = inverse_lagrange(x, extended, y_check)
    ends = (rise - jd_midnight + approx_end) * 24 + tz
    leap_nak = 1 if nak_no == 27 else leap_nak
    answer += [int(leap_nak), padam_no, ends]
    return answer


def nakshatra(jd_local, place) -> list:
    """[nakshatra 1..27, pada, start, end, next nakshatra, pada, next end]; the start is the end of
    the previous day's nakshatra (negated when that is before 24:00, else reduced by 24)."""
    nak = _nakshatra_ending(jd_local, place)
    prev = _nakshatra_ending(jd_local - 1, place)
    start = prev[2]
    if start < 24.0:
        start = -start
    elif start > 24:
        start -= 24.0
    return [nak[0], nak[1], start, nak[2]] + nak[3:]


# ------------------------------------------------------------------ yogam, karana

def _yogam_at(jd_local, place, jd_hours) -> list:
    jd_ut = jd_local - place.timezone / 24.
    total = (_longitude(jd_ut, swe.MOON, place) + _longitude(jd_ut, swe.SUN, place)) % 360
    one_yoga = 360 / 27
    yog = math.ceil(total / one_yoga)
    degrees_left = yog * one_yoga - total
    end_time = jd_hours + degrees_left / (_speed(jd_local, swe.MOON, place)
                                          + _speed(jd_local, swe.SUN, place)) * 24
    frac_left = degrees_left / one_yoga
    start_time = end_time - (end_time - jd_hours) / frac_left   # legacy: ZeroDivisionError when frac_left == 0
    return [int(yog), start_time, end_time, frac_left]


def yogam(jd_local, place) -> list:
    """[yogam 1..27, start, end, fraction left] and, when it ends before midnight, the next yogam's
    [number, start, end, fraction left]; times are float hours from local midnight."""
    jd_hours = swe.revjul(jd_local, swe.GREG_CAL)[3]
    result = _yogam_at(jd_local, place, jd_hours)
    if result[2] < 24:
        y, m, d, _ = swe.revjul(jd_local, swe.GREG_CAL)
        jd_next = swe.julday(y, m, d, 0.0) + result[2] / 24.0
        one_yoga = 360 / 27
        duration = one_yoga / (_speed(jd_next, swe.MOON, place) + _speed(jd_next, swe.SUN, place)) * 24
        nxt = [result[0] % 27 + 1, result[2], result[2] + duration, 0.0]
        nxt[3] = get_fraction(nxt[1], nxt[2], jd_hours)
        result += nxt
    return result


def karana(jd_local, place) -> tuple:
    """(karana 1..60, start, end): each tithi holds two karanas of 6 degrees of elongation, so the
    karana is floor(elongation / 6) + 1 (the first or second half of the tithi, whose start and end
    come from `tithi`). Legacy (legacy.A14_KARANA): the half was chosen by comparing the civil clock
    hour of the instant with the tithi's mid-time, which is wrong across midnight."""
    hours = swe.revjul(jd_local, swe.GREG_CAL)[3]
    t = tithi(jd_local, place)
    t_start, t_end = t[1], t[2]
    t_mid = 0.5 * (t_start + t_end)
    k = t[0] * 2 - 1
    if not legacy.A14_KARANA:
        jd_ut = jd_local - place.timezone / 24.
        elongation = (_longitude(jd_ut, swe.MOON, place) - _longitude(jd_ut, swe.SUN, place)) % 360
        second = int(elongation // 6) % 2 == 1
    else:
        second = hours > t_mid
    if second:
        k += 1
        return k, t_mid, t_end
    return k, t_start, t_mid


# ------------------------------------------------------------------ day windows

def kaalam(jd_local, place, option) -> list:
    """[start, end] 'HH:MM:SS' strings of the raahu / gulikai / yamagandam kaalam."""
    srise = sunrise(jd_local, place)[0]
    day_dur = day_length(jd_local, place)
    weekday = vaara(jd_local, place)
    start = srise + day_dur * KAALAM_OFFSETS[option][weekday]
    end = start + 0.125 * day_dur
    return [clock_string(start), clock_string(end)]


def raahu_kaalam(jd_local, place) -> list:
    return kaalam(jd_local, place, "raahu")


def yamaganda_kaalam(jd_local, place) -> list:
    return kaalam(jd_local, place, "yamagandam")


def gulikai_kaalam(jd_local, place) -> list:
    return kaalam(jd_local, place, "gulikai")


# Dur muhurta: (day slot, second slot) of the 15 muhurtas of the day (night for Tuesday), by weekday.
_DURM_SLOTS = [[13, None], [8, 11], [3, 4], [7, None], [3, 6], [1, 8], [0, None]]


def durmuhurtam(jd_local, place) -> list:
    """Flat [start1, end1, (start2, end2)] 'HH:MM:SS' strings of the dur muhurta. Legacy: on Tuesday
    the second slot is measured from sunset with night-muhurta length; on every other weekday it
    comes from the daytime muhurtas, and Saturday's single slot spans two muhurtas."""
    srise = sunrise(jd_local, place)[0]
    sset = sunset(jd_local, place)[0]
    day_dur = day_length(jd_local, place)
    night_dur = night_length(jd_local, place)
    weekday = vaara(jd_local, place)
    dur = [day_dur, day_dur]
    base = [srise, srise]
    if weekday == 2:
        dur[1] = night_dur
        base[1] = sset
    answer = []
    day_m_len = day_dur / 15.0
    night_m_len = night_dur / 15.0
    for i in range(0, 2):
        slot_idx = _DURM_SLOTS[weekday][i]
        if slot_idx is not None:
            m_len = day_m_len if i == 0 or weekday != 2 else night_m_len
            b_time = base[i]
            span_count = 2.0 if (weekday == 6 and i == 0) else 1.0
            start = b_time + slot_idx * day_m_len if i == 0 else b_time + slot_idx * night_m_len
            end = start + span_count * m_len
            answer += [clock_string(start), clock_string(end)]
    return answer


def abhijit_muhurta(jd_local, place) -> list:
    """[start, end] of the eighth of fifteen day muhurtas."""
    srise = sunrise(jd_local, place)[0]
    day_dur = day_length(jd_local, place)
    return [clock_string(srise + 7 / 15 * day_dur), clock_string(srise + 8 / 15 * day_dur)]


def gauri_choghadiya(jd_local, place) -> list:
    """[(type, start 'HH:MM:SS', end 'HH:MM:SS')] for the 8 day and 8 night slots."""
    srise = sunrise(jd_local, place)
    sset = sunset(jd_local, place)
    day_dur = (sset[0] - srise[0]) / 24
    out = []
    start = srise[1]
    weekday = vaara(jd_local, place)
    for i in range(1, 9):
        gt = srise[2] + (i * day_dur) / 8
        end = clock_string(swe.revjul(gt, swe.GREG_CAL)[3])
        out.append((GAURI_DAY[weekday][i - 1], start, end))
        start = end
    next_rise = sunrise(jd_local + 1, place)
    night_dur = (24 + next_rise[0] - sset[0]) / 24
    for i in range(1, 9):
        gt = sset[2] + (i * night_dur) / 8
        end = clock_string(swe.revjul(gt, swe.GREG_CAL)[3])
        out.append((GAURI_NIGHT[weekday][i - 1], start, end))
        start = end
    return out


# ------------------------------------------------------------------ lunar month

def lunar_phase(jd_local, place) -> float:
    """Moon - Sun elongation (0..360) at a local-clock JD."""
    jd_ut = jd_local - place.timezone / 24.0
    solar = _longitude(jd_ut, swe.SUN, place)
    lunar = _longitude(jd_ut, swe.MOON, place)
    return 1 * (lunar - solar) % 360


def new_moon(jd_local, place, tithi_no, direction=-1) -> float:
    """Local JD of the new moon before (-1) or at/after (+1) `jd_local`, found by 17-point inverse
    Lagrange interpolation of the lunar phase around a window seeded by the current tithi."""
    start = jd_local - tithi_no if direction == -1 else jd_local + (30 - tithi_no)
    x = [-2 + offset / 4 for offset in range(17)]
    y = unwrap_angles([lunar_phase(start + i, place) for i in x])
    return start + inverse_lagrange(x, y, 360)


def solar_sign(jd_local, place) -> int:
    """The Sun's sidereal sign 1..12 at a local-clock JD."""
    sun_long = _longitude(jd_local - place.timezone / 24.0, swe.SUN, place) % 360.0
    return int(sun_long // 30) % 12 + 1


def bounding_new_moons(jd_local, place) -> tuple:
    critical = sunrise(jd_local, place)[2]
    ti = tithi(critical, place)[0]
    return new_moon(critical, place, ti, -1), new_moon(critical, place, ti, +1)


def lunar_month(jd_local, place) -> list:
    """[month 1..12 (1 = Chaitra), is_adhika, is_nija, is_kshaya] from the Sun's sign at the bounding
    new moons: no sankranti in the month = adhika, two = kshaya."""
    last_nm, next_nm = bounding_new_moons(jd_local, place)
    this_sign = solar_sign(last_nm, place)
    next_sign = solar_sign(next_nm, place)
    count = (next_sign - this_sign) % 12
    if count not in (0, 1, 2):
        warnings.warn(f"lunar_month(): unexpected sankranti count {count} "
                      "(expected 0, 1, or 2) -- check solar sign / new_moon() near a rashi boundary.")
    is_adhika = count == 0
    is_kshaya = count == 2
    month = this_sign % 12 + 1
    is_nija = False
    if count in (1, 2):
        prev_nm, _ = bounding_new_moons(last_nm - 2, place)
        is_nija = solar_sign(prev_nm, place) == this_sign
    return [month, is_adhika, is_nija, is_kshaya]


# ------------------------------------------------------------------ ascendant, upagrahas

def ascendant(jd_local, place) -> tuple:
    """(sign, degree in sign) of the Lagna as PyJHora takes it (Placidus call with the rise-time
    flags, i.e. true-position flag on)."""
    return legacy_ascendant(jd_local - place.timezone / 24., place.latitude, place.longitude)


def _upagraha_longitude(dob, tob, place, planet_index, part) -> float:
    """Longitude of the upagraha that rises at the start ('begin') or middle of the weekday-ruler
    `planet_index`'s eighth of the day (or night, for births before sunrise / after sunset)."""
    jd_midnight = swe.julday(dob.year, dob.month, dob.day, 0.0)
    srise = sunrise(jd_midnight, place)[0]
    sset = sunset(jd_midnight, place)[0]
    tob_hours = tob[0] + tob[1] / 60.0 + tob[2] / 3600.0
    birth_jd = swe.julday(dob.year, dob.month, dob.day, tob_hours)
    weekday = vaara(birth_jd, place)
    planet_part = DAY_RULERS[weekday].index(planet_index)
    if tob_hours < srise:
        sset = sunset(jd_midnight - 1, place)[0]
        planet_part = NIGHT_RULERS[weekday].index(planet_index)
    if tob_hours > sset:
        srise = sunrise(jd_midnight + 1, place)[0]
        planet_part = NIGHT_RULERS[weekday].index(planet_index)
    one_part = abs(sset - srise) / 8.0
    start = srise + planet_part * one_part
    at = start + 0.5 * one_part if part == "middle" else start
    sign, degree = ascendant(swe.julday(dob.year, dob.month, dob.day, at), place)
    return (sign * 30 + degree + 0.0) % 360.0


def gulika_longitude(dob, tob, place) -> tuple:
    """(sign, degree) of Gulika (start of Saturn's part). `dob` has year/month/day, `tob` is
    (hour, minute, second), `place` has latitude/longitude/timezone."""
    return ephem.snap_sign(_upagraha_longitude(dob, tob, place, 6, "begin"))


def maandi_longitude(dob, tob, place) -> tuple:
    """(sign, degree) of Maandi (middle of Saturn's part)."""
    return ephem.snap_sign(_upagraha_longitude(dob, tob, place, 6, "middle"))
