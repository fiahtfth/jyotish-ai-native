"""Native panchanga code (app/astro/almanac.py) against PyJHora's drik (oracle only). Oracle calls run
under calc_lock after apply(cs); results must be identical, repr for repr, including the polar and
midnight-edge quirks recorded in docs/PENDING_OUTPUT_CHANGES.md (an error must be the same error).
"""
import os
import sys
import uuid
import warnings

os.environ.setdefault("JYOTISH_DATABASE_URL", "sqlite:////tmp/jyotish_test_almanac_parity.db")
os.environ.setdefault("JYOTISH_LLM_PROVIDER", "offline")
os.environ.setdefault("JYOTISH_JWT_SECRET", "test-only-jwt-secret-" + uuid.uuid4().hex)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import swisseph as swe
from hypothesis import example, HealthCheck, given, settings, strategies as st
from jhora import utils
from jhora.panchanga import drik

from tests import jhora_oracle
from app.astro import almanac, ephem
from app.astro.engine import apply, calc_lock
from app.astro.settings import CalcSettings

pytestmark = pytest.mark.usefixtures("pyjhora_compat")

_N = int(os.environ.get("ALMANAC_PARITY_EXAMPLES", "25"))
HYP = settings(max_examples=_N, deadline=None, suppress_health_check=list(HealthCheck))

FRAMES = [CalcSettings(), CalcSettings(center="topocentric", ayanamsa="TRUE_CITRA"),
          CalcSettings(positions="apparent", node="true", ayanamsa="LAHIRI_1940")]
FRAME_IDS = ["default", "topocentric-true-citra", "apparent-true-node-lahiri1940"]

TZS = [-10.0, -8.0, -5.0, 0.0, 1.0, 2.0, 5.5, 5.75, 8.0, 10.0, 12.0]
moments = st.tuples(st.integers(1900, 2100), st.integers(1, 12), st.integers(1, 28), st.integers(0, 23),
                    st.integers(0, 59), st.floats(-60, 60, allow_nan=False), st.floats(-179, 179, allow_nan=False),
                    st.sampled_from(TZS))
polar_moments = st.tuples(st.integers(1950, 2050), st.sampled_from([3, 6, 9, 12]), st.integers(1, 28),
                          st.integers(0, 23), st.floats(66, 80, allow_nan=False),
                          st.floats(-179, 179, allow_nan=False), st.sampled_from([-5.0, 1.0, 3.0]),
                          st.sampled_from([1, -1]))
STATS = {}


def _tally(name, ok):
    STATS.setdefault(name, [0, 0])[0 if ok else 1] += 1


def _norm(x):
    if isinstance(x, (list, tuple)):
        return [_norm(v) for v in x]
    return x


def _run(fn):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return "ok", repr(_norm(fn()))
    except Exception as e:                      # compared by type below
        return type(e).__name__, ""


def _same(name, native, oracle):
    got, want = _run(native), _run(oracle)
    _tally(name, got[0] == "ok")
    assert got == want, (name, got, want)


def _places(m):
    y, mo, d, h, mi, lat, lon, tz = m
    jd = ephem.julian_day(y, mo, d, h, mi, 0)
    return jd, ephem.Place("x", lat, lon, tz), jhora_oracle.jplace(("x", lat, lon, tz))


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@given(moments)
def test_sun_times_and_day_windows_match_pyjhora(cs, m):
    jd, place, jp = _places(m)
    with calc_lock:
        apply(cs)
        _same("sunrise", lambda: almanac.sunrise(jd, place), lambda: drik.sunrise(jd, jp))
        _same("sunset", lambda: almanac.sunset(jd, place), lambda: drik.sunset(jd, jp))
        _same("day_length", lambda: almanac.day_length(jd, place), lambda: drik.day_length(jd, jp))
        _same("night_length", lambda: almanac.night_length(jd, place), lambda: drik.night_length(jd, jp))
        _same("vaara", lambda: almanac.vaara(jd, place), lambda: drik.vaara(jd, jp))
        _same("raahu", lambda: almanac.raahu_kaalam(jd, place), lambda: drik.raahu_kaalam(jd, jp))
        _same("yama", lambda: almanac.yamaganda_kaalam(jd, place), lambda: drik.yamaganda_kaalam(jd, jp))
        _same("gulikai", lambda: almanac.gulikai_kaalam(jd, place), lambda: drik.gulikai_kaalam(jd, jp))
        _same("durmuhurtam", lambda: almanac.durmuhurtam(jd, place), lambda: drik.durmuhurtam(jd, jp))
        _same("abhijit", lambda: almanac.abhijit_muhurta(jd, place), lambda: drik.abhijit_muhurta(jd, jp))
        _same("choghadiya", lambda: almanac.gauri_choghadiya(jd, place), lambda: drik.gauri_choghadiya(jd, jp))


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@example((1950, 12, 14, 0, 66.75, 0.0, -5.0, 1))
@given(polar_moments)
def test_polar_days_match_pyjhora_including_the_garbage(cs, m):
    y, mo, d, h, lat, lon, tz, hemi = m
    jd = ephem.julian_day(y, mo, d, h, 0, 0)
    place = ephem.Place("x", lat * hemi, lon, tz)
    jp = jhora_oracle.jplace(("x", lat * hemi, lon, tz))
    with calc_lock:
        apply(cs)
        for name, nat, ora in (
                ("polar_sunrise", almanac.sunrise, drik.sunrise), ("polar_sunset", almanac.sunset, drik.sunset),
                ("polar_vaara", almanac.vaara, drik.vaara), ("polar_raahu", almanac.raahu_kaalam, drik.raahu_kaalam),
                ("polar_durm", almanac.durmuhurtam, drik.durmuhurtam),
                ("polar_chog", almanac.gauri_choghadiya, drik.gauri_choghadiya),
                ("polar_tithi", almanac.tithi, drik.tithi), ("polar_nak", almanac.nakshatra, drik.nakshatra),
                ("polar_yogam", almanac.yogam, drik.yogam), ("polar_karana", almanac.karana, drik.karana)):
            # A missing polar sunrise can send a legacy follow-up calculation
            # thousands of years backwards. Reset the Swiss cache before BOTH
            # sides so the second call cannot inherit that extreme epoch.
            def isolated(fn, location):
                if cs.center == "topocentric":
                    ephem.configure()
                    ephem.apply_frame(cs)
                return fn(jd, location)
            _same(name, lambda: isolated(nat, place), lambda: isolated(ora, jp))


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@given(moments)
def test_five_limbs_match_pyjhora(cs, m):
    jd, place, jp = _places(m)
    with calc_lock:
        apply(cs)
        sr = drik.sunrise(jd, jp)[2]
        for at in (jd, sr):
            _same("tithi", lambda: almanac.tithi(at, place), lambda: drik.tithi(at, jp))
            _same("nakshatra", lambda: almanac.nakshatra(at, place), lambda: drik.nakshatra(at, jp))
            _same("yogam", lambda: almanac.yogam(at, place), lambda: drik.yogam(at, jp))
            _same("karana", lambda: almanac.karana(at, place), lambda: drik.karana(at, jp))


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@given(moments)
def test_lunar_month_and_ascendant_match_pyjhora(cs, m):
    jd, place, jp = _places(m)
    with calc_lock:
        apply(cs)
        sr = drik.sunrise(jd, jp)[2]
        _same("lunar_month", lambda: almanac.lunar_month(sr, place), lambda: drik.lunar_month(sr, jp))
        _same("new_moon", lambda: almanac.bounding_new_moons(sr, place), lambda: drik._bounding_new_moons(sr, jp))
        _same("ascendant", lambda: almanac.ascendant(jd, place), lambda: drik.ascendant(jd, jp)[:2])


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@given(moments)
def test_gulika_and_maandi_match_pyjhora(cs, m):
    y, mo, d, h, mi, lat, lon, tz = m
    jd, place, jp = _places(m)
    dob, tob = drik.Date(y, mo, d), (h, mi, (mi * 7) % 60)
    with calc_lock:
        apply(cs)
        _same("gulika", lambda: almanac.gulika_longitude(dob, tob, place), lambda: drik.gulika_longitude(dob, tob, jp))
        _same("maandi", lambda: almanac.maandi_longitude(dob, tob, place), lambda: drik.maandi_longitude(dob, tob, jp))


def test_clock_string_matches_pyjhora_to_dms():
    for hours in (0.0, 5.5, 23.999999, 24.0, 25.5, 47.9999, -0.5, -1.25, -30.75, 0.0001, 11.99999, 59.5 / 60,
                  -5.9e7, 1e5 + 0.3, 12.0 - 1e-9):
        assert almanac.clock_string(hours) == utils.to_dms(hours), hours


def test_swe_ids_match_pyjhora_planet_ids():
    from jhora import const
    assert (swe.SUN, swe.MOON, swe.SATURN) == (const._SUN, const._MOON, const._SATURN)
    assert (swe.JUPITER, swe.VENUS) == (const._JUPITER, const._VENUS)
    assert almanac.RAHU_BODY == const._RAHU       # PyJHora's Rahu is the true node whatever the chart's node kind


def test_the_parity_tests_actually_ran():
    ran = {k: v[0] for k, v in STATS.items()}
    for name in ("sunrise", "sunset", "tithi", "nakshatra", "yogam", "karana", "lunar_month", "ascendant",
                 "gulika", "maandi", "durmuhurtam", "choghadiya"):
        assert ran.get(name, 0) >= 10, (name, STATS)
