"""Native Tajika code (annual chart, solar return, ithasala, pancha vargeeya, Mudda, Chesta, Ishta)
against PyJHora (oracle only). Oracle calls run under calc_lock after apply(cs).

The ports are exact, including the quirks recorded in docs/PENDING_OUTPUT_CHANGES.md: the year-late
solar return, the planet-number terms in Pancha Vargeeya bala, the planet-number seed of Mudda.
"""
import json
import os
import sys
import uuid

os.environ.setdefault("JYOTISH_DATABASE_URL", "sqlite:////tmp/jyotish_test_tajika_parity.db")
os.environ.setdefault("JYOTISH_LLM_PROVIDER", "offline")
os.environ.setdefault("JYOTISH_JWT_SECRET", "test-only-jwt-secret-" + uuid.uuid4().hex)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import swisseph as swe
from hypothesis import HealthCheck, given, settings, strategies as st
from jhora import utils
from jhora.horoscope.chart import strength as jstrength
from jhora.horoscope.dhasa.annual import mudda
from jhora.horoscope.transit import tajaka as jtajaka, tajaka_yoga
from jhora.panchanga import drik

from tests import jhora_oracle
from app.astro import chesta, ephem, ishta, tajaka
from app.astro.engine import apply, calc_lock, dasha_clock, dasha_year_days
from app.astro.settings import CalcSettings

_N = int(os.environ.get("TAJIKA_PARITY_EXAMPLES", "25"))
pytestmark = pytest.mark.usefixtures("oracle_hooks", "pyjhora_compat")
HYP = settings(max_examples=_N, deadline=None, suppress_health_check=list(HealthCheck))

FRAMES = [CalcSettings(), CalcSettings(center="topocentric", ayanamsa="TRUE_CITRA"),
          CalcSettings(positions="apparent", node="true", ayanamsa="LAHIRI_1940")]
FRAME_IDS = ["default", "topocentric-true-citra", "apparent-true-node-lahiri1940"]
MODES = ["julian", "gregorian", "sidereal", "savana_360", "true_tropical", "true_sidereal"]

moments = st.tuples(st.integers(1900, 2100), st.integers(1, 12), st.integers(1, 28), st.integers(0, 23),
                    st.integers(0, 59), st.floats(-66, 66, allow_nan=False), st.floats(-179, 179, allow_nan=False),
                    st.sampled_from([-8.0, -5.0, 0.0, 1.0, 5.5, 8.0, 10.0]), st.integers(2, 60))
STATS = {}


def _tally(name, ran):
    STATS.setdefault(name, [0, 0])[0 if ran else 1] += 1


def _case(m):
    y, mo, d, h, mi, lat, lon, tz, years = m
    jd = ephem.julian_day(y, mo, d, h, mi, 0)
    return (jd, ephem.Place("x", lat, lon, tz), jhora_oracle.jplace(("x", lat, lon, tz)), years,
            drik.Date(y, mo, d), (h, mi, 0))


def _pos(chart):
    return json.dumps([[a, list(b)] for a, b in chart])


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@given(moments)
def test_solar_return_and_annual_chart_match_pyjhora(cs, m):
    jd, place, jp, years, _, _ = _case(m)
    with calc_lock:
        apply(cs)
        try:
            want_jd = drik.next_solar_date(jd, jp, years=years)
            want_chart, _ = jtajaka.annual_chart(jd, jp, years=years)
        except Exception:
            _tally("annual", False)
            return
        _tally("annual", True)
        got_chart, got_jd = tajaka.annual_chart(jd, place, years)
    assert got_jd == want_jd                                 # includes the year-late cases
    assert _pos(got_chart) == _pos(want_chart)


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@given(moments)
def test_tajika_yogas_aspects_and_pancha_vargeeya_match_pyjhora(cs, m):
    jd, place, jp, years, _, _ = _case(m)
    with calc_lock:
        apply(cs)
        try:
            jd_r = drik.next_solar_date(jd, jp, years=years)
        except Exception:
            _tally("yogas", False)
            return
        _tally("yogas", True)
        want_chart, _ = jtajaka.annual_chart(jd, jp, years=years)
        want_pvb = jstrength.pancha_vargeeya_bala(jd_r, jp)
        got_chart, _ = tajaka.annual_chart(jd, place, years)
        hw = utils.get_house_planet_list_from_planet_positions(want_chart)
        hp = tajaka.house_planet_list(got_chart)
        asc = got_chart[0][1][0]
        for a in range(7):
            assert tajaka.planet_has_benefic_aspect_on_house(hp, a, asc) == \
                jtajaka.planet_has_benefic_aspect_on_house(hw, a, asc)
            assert tajaka.planet_has_malefic_aspect_on_house(hp, a, asc) == \
                jtajaka.planet_has_malefic_aspect_on_house(hw, a, asc)
            for b in range(7):
                if a != b:
                    assert tajaka.ithasala_yoga(got_chart, a, b) == tajika_oracle(want_chart, a, b)
    assert tajaka.pancha_vargeeya_bala(got_chart) == want_pvb


def tajika_oracle(chart, a, b):
    return tajaka_yoga.ithasala_yoga(chart, a, b)


@pytest.mark.parametrize("mode", MODES)
@HYP
@given(moments)
def test_mudda_matches_pyjhora(mode, m):
    cs = CalcSettings(dasha_year=mode)
    jd, place, jp, years, dob, tob = _case(m)
    with calc_lock:
        apply(cs)
        try:
            want = mudda.get_dhasa_antardhasa(dob, tob, jp, years, dhasa_level_index=2)
        except Exception:
            _tally("mudda", False)
            return
        _tally("mudda", True)
        natal = tajaka.chart_at(jd, place)
        clock = dasha_clock(cs, place)
        off = place.timezone / 24
        shift = ((lambda ref, yy: ref + yy * clock) if isinstance(clock, float)
                 else (lambda ref, yy: clock(ref - off, yy) + off))
        got = tajaka.mudda_rows(jd, years, natal[2][1][0] * 30 + natal[2][1][1],
                                dasha_year_days(cs, jd, place), shift)
    assert len(got) == len(want) == 81
    for (gl, gs, gd), (wl, ws, wd) in zip(got, want):
        assert tuple(gl) == tuple(wl) and gd == wd
        assert tuple(gs[:3]) == tuple(ws[:3])                 # the date a stored chart shows
        # hour: fixed years agree exactly; true years inherit the ~5e-8 day/year difference of the
        # true sidereal year length (Phase 2), at most a few seconds over 60 years
        assert abs(gs[3] - ws[3]) < (1e-3 if mode.startswith("true") else 1e-9)


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@given(moments)
def test_chesta_and_ishta_match_pyjhora(cs, m):
    jd, place, jp, _, _, _ = _case(m)
    with calc_lock:
        apply(cs)
        want_c = jstrength._cheshta_bala_new(jd, jp, use_epoch_table=True)
        want_i = jstrength._ishta_phala(jd, jp)
        got_c, got_i = chesta.cheshta_bala(jd, place), ishta.ishta_phala(jd, place)
    assert json.dumps(got_c) == json.dumps(want_c)
    assert got_i == want_i


def test_known_year_late_solar_return():
    """1 Jan 1900 00:00 UT, Sun at 1.0 deg/day or more: PyJHora (and the port) step over the
    one-degree window and return the *second* return, about 730 days on."""
    place = ephem.Place("x", 0.0, 0.0, 0.0)
    jd = ephem.julian_day(1900, 1, 1)
    with calc_lock:
        apply(CalcSettings())
        late = tajaka.next_solar_date(jd, place, 2)
        want = drik.next_solar_date(jd, jhora_oracle.jplace(("x", 0.0, 0.0, 0.0)), years=2)
    assert late == want and late - jd > 700


def test_pancha_vargeeya_uses_planet_numbers_for_drekkana_and_navamsa():
    """Legacy variant pinned: the Drekkana and Navamsa terms are the planet numbers 0..6."""
    chart = [["L", (0, 1.0)]] + [[p, (3, 10.0 + p)] for p in range(9)]
    got = tajaka.pancha_vargeeya_bala(chart)
    planets = {p: pos for p, pos in chart if p != "L"}
    ub = shadbala_uchcha(planets)
    for p in range(7):
        s = tajaka.HOUSE_STRENGTHS[p][3]
        kshetra = 30 if s > tajaka.FRIEND else 15 if s == tajaka.FRIEND else 7.5 if s == tajaka.ENEMY else 0
        hadda = tajaka._hadda_points(3, planets[p][1], p)
        assert got[p] == round((kshetra + ub[p] + hadda + 2 * p) / 4.0, 2)


def shadbala_uchcha(planets):
    from app.astro import shadbala
    return shadbala.uchcha(planets)


def test_parity_cases_actually_ran():
    if not STATS:
        pytest.skip("no parity test ran in this session")
    for name, (ran, skipped) in STATS.items():
        assert ran >= 10, (name, ran, skipped)
        assert skipped <= ran, (name, ran, skipped)
