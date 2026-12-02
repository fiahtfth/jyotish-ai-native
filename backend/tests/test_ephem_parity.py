"""app.astro.ephem / kp.lords against PyJHora, used here only as a test oracle.

Every runtime primitive that replaced a PyJHora call must agree with it over
1900-2100 and |lat| <= 60 for each ayanamsa x node x positions x center frame.
"""
import itertools
import os
import sys
import uuid
from bisect import bisect_right

os.environ.setdefault("JYOTISH_DATABASE_URL", "sqlite:////tmp/jyotish_test_ephem_parity.db")
os.environ.setdefault("JYOTISH_LLM_PROVIDER", "offline")
os.environ.setdefault("JYOTISH_JWT_SECRET", "test-only-jwt-secret-" + uuid.uuid4().hex)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import swisseph as swe
from hypothesis import HealthCheck, assume, given, settings, strategies as st
from jhora import utils
from jhora.horoscope.chart import charts
from jhora.panchanga import drik

from tests import jhora_oracle
from app.astro import ephem, kp
from app.astro.engine import _rasi_positions, apply, calc_lock
from app.astro.settings import AYANAMSAS, CalcSettings, NODES, POSITIONS, CENTERS

FRAMES = [CalcSettings(ayanamsa=a, node=n, positions=p, center=c)
          for a, n, p, c in itertools.product(AYANAMSAS, NODES, POSITIONS, CENTERS)]
FRAME_IDS = [f"{c.ayanamsa}-{c.node}-{c.positions}-{c.center}" for c in FRAMES]

_N = int(os.environ.get("EPHEM_PARITY_EXAMPLES", "25"))
HYP = settings(max_examples=_N, deadline=None, suppress_health_check=list(HealthCheck))

frames = st.sampled_from(FRAMES)
moments = st.tuples(st.integers(1900, 2100), st.integers(1, 12), st.integers(1, 28),
                    st.integers(0, 23), st.integers(0, 59), st.integers(0, 59))
latitudes = st.floats(-60, 60, allow_nan=False)
longitudes = st.floats(-179, 179, allow_nan=False)
zones = st.sampled_from([-8.0, -5.0, 0.0, 1.0, 5.5, 5.75, 8.0, 9.5])


def _places(lat, lon, tz):
    return ephem.Place("t", lat, lon, tz), jhora_oracle.jplace(("t", lat, lon, tz))


def _lagna_tol(cs):
    """TRUE_CITRA is star-derived: PyJHora's houses_ex call also carries FLG_TRUEPOS,
    which shifts that ayanamsa (and so the Lagna) by a few arc-seconds (< 0.01 deg). The engine's
    Lagna has never used it, so ephem.ascendant keeps the engine's behaviour."""
    return 1e-2 if cs.ayanamsa == "TRUE_CITRA" else 1e-6


def _circ(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
def test_planet_flags_match_pyjhora(cs):
    with calc_lock:
        apply(cs)
        assert ephem.planet_flags(cs) == drik.PLANET_FLAGS
        assert ephem.flags() == drik.PLANET_FLAGS


@HYP
@given(frames, moments, latitudes, longitudes, zones)
def test_rasi_positions_match_rasi_chart(cs, m, lat, lon, tz):
    place, jp = _places(lat, lon, tz)
    jd = ephem.julian_day(*m)
    with calc_lock:
        apply(cs)
        want = charts.rasi_chart(jd, jp)
        got = _rasi_positions(jd - tz / 24.0, place, cs)[0]
    assert [p for p, _ in got] == [p for p, _ in want]
    for (pid, (gs, gd)), (_, (ws, wd)) in zip(got, want):
        # PyJHora rolls a longitude within one arc-second of 30 into the next sign
        assume(30 - gd > 2e-2 and gd > 2e-2 and 30 - wd > 2e-2 and wd > 2e-2)
        assert _circ(gs * 30 + gd, ws * 30 + wd) < (_lagna_tol(cs) if pid == "L" else 1e-6), pid


@HYP
@given(frames, moments, latitudes, longitudes, zones)
def test_ascendant_matches_drik(cs, m, lat, lon, tz):
    _, jp = _places(lat, lon, tz)
    jd = ephem.julian_day(*m)
    with calc_lock:
        apply(cs)
        want = drik.ascendant(jd, jp)
        sign, deg = ephem.ascendant(jd - tz / 24.0, lat, lon)
    assume(deg > 2e-2 and 30 - deg > 2e-2)
    assert (sign, deg) == (want[0], pytest.approx(want[1], abs=_lagna_tol(cs)))


@HYP
@given(frames, moments, latitudes, longitudes, zones)
def test_speeds_and_retrograde_match_drik(cs, m, lat, lon, tz):
    place, jp = _places(lat, lon, tz)
    jd = ephem.julian_day(*m)
    with calc_lock:
        apply(cs)
        want_speeds = {p: float(v[3]) for p, v in drik.planets_speed_info(jd, jp).items()}
        want_retro = set(drik.planets_in_retrograde(jd, jp))
        got_speeds = ephem.speeds(jd - tz / 24.0, place)
        got_retro = ephem.retrograde(jd - tz / 24.0, place)
    # Ketu is left out: with mean nodes PyJHora derives Ketu's speed / retrogression from
    # const._RAHU (still the true node), a quirk nothing downstream reads (only Sun..Saturn
    # and the ids that rule signs are consulted). ephem gives Ketu Rahu's speed.
    assert {p: v for p, v in got_speeds.items() if p != 8} == pytest.approx(
        {p: v for p, v in want_speeds.items() if p != 8}, abs=1e-9)
    assert got_speeds[8] == got_speeds[7]
    assert {p for p in got_retro if p != 8} == {p for p in want_retro if p != 8}
    assert (8 in got_retro) == (7 in got_retro)


GEOCENTRIC = [c for c in FRAMES if c.center == "geocentric"]


@settings(max_examples=max(12, _N // 2), deadline=None, suppress_health_check=list(HealthCheck))
@given(st.sampled_from(GEOCENTRIC), moments, latitudes, longitudes, zones, st.integers(1, 6))
def test_solar_return_matches_next_solar_date(cs, m, lat, lon, tz, k):
    place, jp = _places(lat, lon, tz)
    jd = ephem.julian_day(*m)
    with calc_lock:
        apply(cs)
        want = drik.next_solar_date(jd, jp, years=k + 1)
        got = ephem.solar_return(jd - tz / 24.0, k, place) + tz / 24.0
    if abs(got - want) >= 1e-5:
        # PyJHora's day-stepping search looks for a day whose Sun longitude lies in
        # (target, target + 1 deg); when the Sun moves > 1 deg/day (Dec-Jan) it can step
        # over that window and returns the return a whole year late. ephem is right there.
        assert want - got > 300 and abs(got - (jd + k * 365.256363)) < 2


@pytest.mark.parametrize("cs", [c for c in FRAMES if c.center == "topocentric"][:2])
def test_topocentric_solar_return_is_exact(cs):
    """PyJHora interpolates the topocentric Sun and can be minutes off, so topocentric
    frames keep calling it (varsha._return_jd); ephem's own return is exact."""
    place = ephem.Place("t", 0.0, 0.0, -8.0)
    jd_ut = ephem.julian_day(1990, 3, 4, 5) + 8 / 24
    with calc_lock:
        apply(cs)
        back = ephem.solar_return(jd_ut, 3, place)
        assert _circ(ephem.sidereal_longitude(back, swe.SUN, place),
                     ephem.sidereal_longitude(jd_ut, swe.SUN, place)) < 1e-6


@settings(max_examples=max(12, _N // 2), deadline=None, suppress_health_check=list(HealthCheck))
@given(moments, latitudes, longitudes, zones)
def test_eclipses_match_drik(m, lat, lon, tz):
    place, jp = _places(lat, lon, tz)
    jd = ephem.julian_day(*m) - tz / 24.0
    assert abs(ephem.next_eclipse("solar", jd, place) - drik.next_solar_eclipse(jd, jp)[1][0]) < 1e-6
    assert abs(ephem.next_eclipse("lunar", jd, place) - drik.next_lunar_eclipse(jd, jp)[1][0]) < 1e-6


@HYP
@given(frames, moments, latitudes, longitudes, zones)
def test_weekday_matches_vaara(cs, m, lat, lon, tz):
    place, jp = _places(lat, lon, tz)
    jd = ephem.julian_day(*m)
    with calc_lock:
        apply(cs)
        assert ephem.weekday(jd, place) == drik.vaara(jd, jp)


@given(moments)
def test_julian_day_helpers_match_utils(m):
    y, mo, d, h, mi, s = m
    jd = ephem.julian_day(y, mo, d, h, mi, s)
    assert jd == utils.julian_day_number((y, mo, d), (h, mi, s))
    assert ephem.julian_day(y, mo, d) == utils.julian_day_number((y, mo, d), (0, 0, 0))
    assert tuple(ephem.jd_to_ymdh(jd)) == tuple(utils.jd_to_gregorian(jd))


def test_jd_local_and_ut_follow_birth_offset():
    from app.astro.engine import BirthInput
    b = BirthInput("x", 1984, 7, 13, 9, 14, 30, 25.4, 82.57, 5.5, "x")
    assert ephem.jd_local(b) == utils.julian_day_number((1984, 7, 13), (9, 14, 30))
    assert ephem.jd_ut(b) == pytest.approx(ephem.jd_local(b) - 5.5 / 24, abs=0)


def test_place_is_a_four_tuple_with_zero_elevation():
    p = ephem.Place("n", 1.0, 2.0, 3.0)
    assert tuple(p) == ("n", 1.0, 2.0, 3.0) and p.elevation == 0.0
    assert isinstance(jhora_oracle.jplace(p), drik.Place)


@given(st.floats(0, 360, exclude_max=True, allow_nan=False))
def test_kp_lords_match_pyjhora_away_from_boundaries(lon):
    starts = kp._sub_sub_segments()
    arc = lon * 10800.0
    i = bisect_right(starts, arc, key=lambda r: r[0]) - 1
    nxt = starts[i + 1][0] if i + 1 < len(starts) else 3_888_000
    # half-open boundaries are an intended difference from PyJHora's eps-inclusive ones
    assume(arc - starts[i][0] > 1e-3 and nxt - arc > 1e-3)
    row = list(utils.kp_lords_for_longitude(0, lon, include_kp_index=False, levels=2).values())[0]
    assert kp.lords(lon) == (row[0], row[1], row[2])


def test_kp_lords_boundary_is_half_open():
    # 0 deg Aries starts Ketu/Ketu/Ketu; the next sub-sub starts exactly on its boundary
    assert kp.lords(0.0) == (8, 8, 8)
    start = kp._sub_sub_segments()[1][0]
    assert kp.lords(start / 10800.0) == tuple(kp._sub_sub_segments()[1][1:])


# ---- varsha.return_jd goldens -------------------------------------------------

def _birth(y, mo, d, settings, lat=25.4, lon=82.57, tz=5.5):
    from app.astro.engine import BirthInput
    return BirthInput("x", y, mo, d, 9, 14, 0, lat, lon, tz, "x", settings=settings)


def test_return_jd_geocentric_matches_ephem():
    from app.astro import varsha
    b = _birth(1984, 7, 13, CalcSettings())
    for k in (1, 2, 5):
        with calc_lock:
            apply(b.settings)
            want = ephem.solar_return(ephem.jd_ut(b), k, ephem.Place("x", b.lat, b.lon, b.tz_offset)) + b.tz_offset / 24
        assert abs(varsha.return_jd(b, k) - want) < 1e-6


@pytest.mark.usefixtures("pyjhora_compat")
def test_return_jd_topocentric_equals_pyjhora_path():
    from app.astro import varsha
    b = _birth(1984, 7, 13, CalcSettings(center="topocentric"))
    for k in (1, 3):
        with calc_lock:
            apply(b.settings)
            want = drik.next_solar_date(ephem.jd_local(b), jhora_oracle.jplace(("x", b.lat, b.lon, b.tz_offset)),
                                        years=k + 1)
        assert varsha.return_jd(b, k) == want


def test_december_january_birth_returns_first_return():
    """PyJHora can skip a year when the Sun moves > 1 deg/day; the first return is right."""
    from datetime import date
    from app.astro import varsha
    b = _birth(1900, 1, 1, CalcSettings(), lat=0.0, lon=0.0, tz=0.0)
    for k in (1, 2, 3):
        jd = varsha.return_jd(b, k)
        with calc_lock:
            apply(b.settings)
            now = ephem.sidereal_longitude(jd - b.tz_offset / 24, swe.SUN)
            natal = ephem.sidereal_longitude(ephem.jd_ut(b), swe.SUN)
        assert _circ(now, natal) < 1e-6
        y, m, d, _ = ephem.jd_to_ymdh(jd)
        assert abs((date(y, m, d) - date(1900 + k, 1, 1)).days) <= 2


def test_kp_lords_tiny_negative_wraps_to_zero():
    assert kp.lords(-1e-20) == kp.lords(0.0)
