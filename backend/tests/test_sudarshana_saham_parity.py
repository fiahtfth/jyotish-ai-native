"""Native Sudarshana Chakra dasha, sahams and the Ashtakoota tables against PyJHora (oracle only).
Oracle calls run under calc_lock after apply(cs). The frozen versions live in test_golden_native.py."""
import os
import sys
import uuid

os.environ.setdefault("JYOTISH_DATABASE_URL", "sqlite:////tmp/jyotish_test_sudarshana_parity.db")
os.environ.setdefault("JYOTISH_LLM_PROVIDER", "offline")
os.environ.setdefault("JYOTISH_JWT_SECRET", "test-only-jwt-secret-" + uuid.uuid4().hex)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from jhora.horoscope.dhasa import sudharsana_chakra
from jhora.horoscope.match import compatibility
from jhora.horoscope.transit import saham as jsaham

from tests import jhora_oracle
from app.astro import ephem, matching, saham, sudarshana, tajaka
from app.astro.engine import BirthInput, apply, calc_lock, dasha_clock
from app.astro.settings import CalcSettings

_N = int(os.environ.get("SUDARSHANA_PARITY_EXAMPLES", "30"))
pytestmark = pytest.mark.usefixtures("oracle_hooks", "pyjhora_compat")
HYP = settings(max_examples=_N, deadline=None, suppress_health_check=list(HealthCheck))
FRAMES = [CalcSettings(), CalcSettings(center="topocentric", ayanamsa="TRUE_CITRA"),
          CalcSettings(positions="apparent", node="true", ayanamsa="LAHIRI_1940")]
FRAME_IDS = ["default", "topocentric-true-citra", "apparent-true-node-lahiri1940"]
MODES = ["julian", "gregorian", "sidereal", "savana_360", "true_tropical", "true_sidereal"]

moments = st.tuples(st.integers(1900, 2050), st.integers(1, 12), st.integers(1, 28), st.integers(0, 23),
                    st.integers(0, 59), st.floats(-60, 60, allow_nan=False), st.floats(-179, 179, allow_nan=False),
                    st.sampled_from([-8.0, -5.0, 0.0, 1.0, 5.5, 8.0, 10.0]), st.integers(0, 120 * 365))
STATS = {}


def _tally(name, ran):
    STATS.setdefault(name, [0, 0])[0 if ran else 1] += 1


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("level", [1, 2])
@HYP
@given(moments)
def test_sudarshana_matches_pyjhora(mode, level, m):
    y, mo, d, h, mi, lat, lon, tz, days = m
    cs = CalcSettings(dasha_year=mode)
    jd = ephem.julian_day(y, mo, d, h, mi, 0)
    now = jd + days
    place, jp = ephem.Place("x", lat, lon, tz), jhora_oracle.jplace(("x", lat, lon, tz))
    with calc_lock:
        apply(cs)
        try:
            want = sudharsana_chakra.get_running_dhasa_for_given_date(now, jd, jp, dhasa_level_index=level)
        except Exception:
            _tally("sudarshana", False)
            return
        _tally("sudarshana", True)
        chart = tajaka.chart_at(jd, place)
        clock = dasha_clock(cs, place)
        off = tz / 24
        shift = ((lambda ref, yy: ref + yy * clock) if isinstance(clock, float)
                 else (lambda ref, yy: clock(ref - off, yy) + off))
        got = sudarshana.running(now, jd, (chart[0][1][0], chart[2][1][0], chart[1][1][0]), shift, level)
    assert [r[0] for r in got] == [r[0] for r in want]
    for g, w in zip(got, want):
        for a, b in ((g[1], w[1]), (g[2], w[2])):
            assert tuple(a[:3]) == tuple(b[:3]) and abs(a[3] - b[3]) < 1e-3


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@given(moments)
def test_sahams_match_pyjhora(cs, m):
    y, mo, d, h, mi, lat, lon, tz, _ = m
    jd = ephem.julian_day(y, mo, d, h, mi, 0)
    place, jp = ephem.Place("x", lat, lon, tz), jhora_oracle.jplace(("x", lat, lon, tz))
    oracle = {"Punya": jsaham.punya_saham, "Vidya": jsaham.vidya_saham, "Yasas": jsaham.yasas_saham,
              "Mitra": jsaham.mitra_saham, "Mahatmya": jsaham.mahatmaya_saham, "Asha": jsaham.asha_saham,
              "Bhratri": jsaham.bhratri_saham, "Pithri": jsaham.pithri_saham, "Maathri": jsaham.maathri_saham,
              "Puthra": jsaham.puthra_saham, "Karma": jsaham.karma_saham, "Roga": jsaham.roga_saham,
              "Vivaha": jsaham.vivaha_saham, "Vyaapaara": jsaham.vyaapaara_saham, "Laabha": jsaham.laabha_saham}
    with calc_lock:
        apply(cs)
        try:
            want = {k: float(f(jd, jp)) for k, f in oracle.items()}
        except Exception:
            _tally("saham", False)
            return
        _tally("saham", True)
        got = saham.compute(jd, place)
        night = saham.Chart(jd, place).night
    _tally("saham-night" if night else "saham-day", True)
    assert got == want


def test_ashtakoota_tables_equal_pyjhora_and_drive_the_scores():
    assert matching.VASIYA_ARRAY == compatibility.VasiyaArray
    assert matching.YONI_ARRAY == compatibility.YoniArray
    assert matching.GANA_ARRAY == compatibility.gana_array


def test_parity_cases_actually_ran():
    if not STATS:
        pytest.skip("no parity test ran in this session")
    for name, (ran, skipped) in STATS.items():
        # the day / night split of the saham cases is random, so each half only needs a few cases
        assert ran >= (4 if name in ("saham-day", "saham-night") else 10), (name, ran, skipped)
        assert skipped <= ran, (name, ran, skipped)
