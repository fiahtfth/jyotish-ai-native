"""Native Narayana dasha against PyJHora (oracle only); the frozen version is in test_golden_native.py.
Oracle calls run under calc_lock after apply(cs)."""
import os
import sys
import uuid

os.environ.setdefault("JYOTISH_DATABASE_URL", "sqlite:////tmp/jyotish_test_narayana_parity.db")
os.environ.setdefault("JYOTISH_LLM_PROVIDER", "offline")
os.environ.setdefault("JYOTISH_JWT_SECRET", "test-only-jwt-secret-" + uuid.uuid4().hex)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import swisseph as swe
from hypothesis import HealthCheck, given, settings, strategies as st
from jhora.horoscope.dhasa.raasi import narayana as jnarayana
from jhora.panchanga import drik

from tests import jhora_oracle
from app.astro import ephem, jaimini, narayana, tajaka
from app.astro.engine import apply, calc_lock, dasha_clock, dasha_year_days
from app.astro.settings import CalcSettings

_N = int(os.environ.get("NARAYANA_PARITY_EXAMPLES", "25"))
pytestmark = pytest.mark.usefixtures("oracle_hooks", "pyjhora_compat")
HYP = settings(max_examples=_N, deadline=None, suppress_health_check=list(HealthCheck))
MODES = ["julian", "gregorian", "sidereal", "savana_360", "true_tropical", "true_sidereal"]
FRAMES = [dict(), dict(center="topocentric", ayanamsa="TRUE_CITRA"), dict(positions="apparent", node="true")]
moments = st.tuples(st.integers(1900, 2100), st.integers(1, 12), st.integers(1, 28), st.integers(0, 23),
                    st.integers(0, 59), st.floats(-60, 60, allow_nan=False), st.floats(-179, 179, allow_nan=False),
                    st.sampled_from([-8.0, -5.0, 0.0, 1.0, 5.5, 8.0, 10.0]))
RAN = [0]


@pytest.mark.parametrize("frame", range(len(FRAMES)))
@pytest.mark.parametrize("mode", MODES)
@HYP
@given(moments)
def test_narayana_matches_pyjhora(mode, frame, m):
    y, mo, d, h, mi, lat, lon, tz = m
    cs = CalcSettings(dasha_year=mode, **FRAMES[frame])
    jd = ephem.julian_day(y, mo, d, h, mi, 0)
    place, jp = ephem.Place("x", lat, lon, tz), jhora_oracle.jplace(("x", lat, lon, tz))
    with calc_lock:
        apply(cs)
        try:
            want = jnarayana.narayana_dhasa_for_rasi_chart(drik.Date(y, mo, d), (h, mi, 0), jp, dhasa_level_index=2)
        except Exception:
            return
        RAN[0] += 1
        clock = dasha_clock(cs, place)
        off = tz / 24
        shift = ((lambda ref, yy: ref + yy * clock) if isinstance(clock, float)
                 else (lambda ref, yy: clock(ref - off, yy) + off))
        got = narayana.periods(tajaka.chart_at(jd, place), jd, dasha_year_days(cs, jd, place), shift)
    assert len(got) == len(want) == 288
    for (gl, gs, gd), (wl, ws, wd) in zip(got, want):
        assert tuple(gl) == tuple(wl) and gd == wd
        assert tuple(gs[:3]) == tuple(ws[:3]) and abs(gs[3] - ws[3]) < 1e-3
    assert jaimini.narayana_rows(got) == jaimini.narayana_rows(want)


def test_parity_cases_actually_ran():
    """Must run after the parity tests above (file order): zero oracle runs is a failure, not a skip."""
    assert RAN[0] >= 50, RAN[0]
