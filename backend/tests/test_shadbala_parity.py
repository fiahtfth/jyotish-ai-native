"""Native Shadbala, Bhava Bala and bhava chalit against PyJHora (oracle only).

Oracle calls and the native calls that read swisseph state run under calc_lock after apply(cs).
Chesta bala (and PyJHora's Ishta phala) stay on PyJHora (see tests/jhora_oracle.py), so the native total
is fed the oracle's own Chesta row.

Where the app deliberately keeps a PyJHora reading (documented as "legacy variant" in
app/astro/shadbala.py) the oracle comparison is exact; no correction is needed.
"""
import json
import os
import sys
import uuid

os.environ.setdefault("JYOTISH_DATABASE_URL", "sqlite:////tmp/jyotish_test_shadbala_parity.db")
os.environ.setdefault("JYOTISH_LLM_PROVIDER", "offline")
os.environ.setdefault("JYOTISH_JWT_SECRET", "test-only-jwt-secret-" + uuid.uuid4().hex)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import swisseph as swe
from hypothesis import HealthCheck, example, given, settings, strategies as st
from jhora.horoscope.chart import charts
from jhora.horoscope.chart import strength as jstrength

from tests import jhora_oracle
from app.astro import ephem, shadbala, strength as app_strength
from app.astro.ephem import EphemerisError
from app.astro.engine import _rasi_positions, apply, calc_lock
from app.astro.settings import CalcSettings

pytestmark = pytest.mark.usefixtures("pyjhora_compat")

_N = int(os.environ.get("SHADBALA_PARITY_EXAMPLES", "40"))
HYP = settings(max_examples=_N, deadline=None, suppress_health_check=list(HealthCheck))

FRAMES = [CalcSettings(), CalcSettings(ayanamsa="TRUE_CITRA", center="topocentric"),
          CalcSettings(positions="apparent", node="true", ayanamsa="LAHIRI_1940")]
FRAME_IDS = ["default", "true-citra-topocentric", "apparent-true-node-lahiri1940"]

moments = st.tuples(st.integers(1900, 2100), st.integers(1, 12), st.integers(1, 28),
                    st.floats(0, 23.99, allow_nan=False),
                    st.floats(-66.5, 66.5, allow_nan=False), st.floats(-179, 179, allow_nan=False),
                    st.sampled_from([-8.0, -5.0, -3.0, 0.0, 1.0, 5.5, 8.0, 10.0]))


STATS = {}          # test name -> [cases that ran, cases skipped for polar / Placidus failures]
NO_CHART = (swe.Error, EphemerisError)


def _tally(name, skipped):
    STATS.setdefault(name, [0, 0])[1 if skipped else 0] += 1


# The accepted TRUE_CITRA deviation (Phase 1): PyJHora asks swisseph for the Lagna with FLG_TRUEPOS,
# which moves that star-derived ayanamsa by up to ~0.01 deg, so a Lagna within 0.01 deg of a sign
# boundary can land in the neighbouring sign. Everything keyed to the Lagna sign (Kendradi, the
# bhava lords, the bhava aspects) then differs by whole steps of 15 / 30 virupas. Such a case is
# skipped, and only for TRUE_CITRA; any other frame with differing Lagna signs is a real failure.
LAGNA_FLIP_EXAMPLE = (1900, 4, 4, 0.0, -20.671875, 15.0703125, -8.0)


def _lagna_flip(cs, jd, jp, rasi) -> bool:
    oracle = charts.rasi_chart(jd, jp)[0][1]
    if oracle[0] == rasi[0][1][0]:
        return False
    assert cs.ayanamsa == "TRUE_CITRA", "Lagna sign differs outside the TRUE_CITRA deviation"
    assert _circ(shadbala._long(oracle), shadbala._long(rasi[0][1])) < 1.5e-2
    _tally("lagna-flip", True)
    return True


def _circ(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def _case(m, cs):
    y, mo, d, hour, lat, lon, tz = m
    jd = ephem.julian_day(y, mo, d) + hour / 24.0
    place = ephem.Place("x", lat, lon, tz)
    jp = jhora_oracle.jplace(("x", lat, lon, tz))
    return jd, place, jp


# ------------------------------------------------------------------ parity with PyJHora

@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@example(LAGNA_FLIP_EXAMPLE)
@given(moments)
def test_shadbala_matches_pyjhora(cs, m):
    jd, place, jp = _case(m, cs)
    with calc_lock:
        apply(cs)
        try:
            want = jstrength.shad_bala(jd, jp)
        except NO_CHART:
            _tally("shadbala", True)
            return                                   # no Placidus cusps / polar day at this latitude
        _tally("shadbala", False)
        chesta = jstrength._cheshta_bala_new(jd, jp, use_epoch_table=True)
        rasi = shadbala.snapped(_rasi_positions(jd - place.timezone / 24.0, place, cs)[0])
        if _lagna_flip(cs, jd, jp, rasi):
            return
        got = shadbala.shadbala(rasi, jd, place, chesta)
    assert json.dumps(got) == json.dumps(want)       # values and int/float types


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@example(LAGNA_FLIP_EXAMPLE)
@example((2091, 10, 26, 2.3490006327133313, 2.359375, 0.0, -5.0))
@given(moments)
def test_components_match_pyjhora(cs, m):
    jd, place, jp = _case(m, cs)
    with calc_lock:
        apply(cs)
        try:
            want = {"dig": jstrength._dig_bala(jd, jp)}
        except NO_CHART:
            _tally("components", True)
            return
        _tally("components", False)
        want.update(sthana=jstrength._sthana_bala(jd, jp), drik=jstrength._drik_bala(jd, jp),
                    nath=jstrength._nathonnath_bala(jd, jp), paksha=jstrength._paksha_bala(jd, jp),
                    tri=jstrength._tribhaga_bala(jd, jp), hora=jstrength._hora_bala(jd, jp),
                    abda=jstrength._abdadhipathi(jd, jp), masa=jstrength._masadhipathi(jd, jp),
                    vara=jstrength._vaaradhipathi(jd, jp), ayana=jstrength._ayana_bala(jd, jp),
                    naisargika=jstrength._naisargika_bala())
        rasi = shadbala.snapped(_rasi_positions(jd - place.timezone / 24.0, place, cs)[0])
        if _lagna_flip(cs, jd, jp, rasi):
            return
        planets = shadbala._planets(rasi)
        cusps = shadbala.placidus_cusps(jd - place.timezone / 24.0, place.latitude, place.longitude)
        abda, masa, vara = shadbala.abda_masa_vara(jd, place)
        got = {"dig": shadbala.dig(planets, cusps), "sthana": shadbala.sthana(rasi),
               "drik": shadbala.drik(planets, rasi[0][1]), "nath": shadbala.nathonnatha(jd, place),
               "paksha": shadbala.paksha(planets, rasi[0][1]), "tri": shadbala.tribhaga(jd, place),
               "hora": shadbala.hora(jd, place), "abda": abda, "masa": masa, "vara": vara,
               "ayana": shadbala.ayana(planets, swe.get_ayanamsa(jd)), "naisargika": shadbala.naisargika()}
    for key in got:
        assert json.dumps(got[key]) == json.dumps(list(want[key])), key


@HYP
@given(moments)
def test_yuddha_matches_pyjhora(m):
    cs = CalcSettings()
    jd, place, jp = _case(m, cs)
    with calc_lock:
        apply(cs)
        try:
            want = jstrength._yuddha_bala(jd, jp)
        except NO_CHART:
            _tally("yuddha", True)
            return
        _tally("yuddha", False)
        rasi = shadbala.snapped(_rasi_positions(jd - place.timezone / 24.0, place, cs)[0])
        planets = shadbala._planets(rasi)
        cusps = shadbala.placidus_cusps(jd - place.timezone / 24.0, place.latitude, place.longitude)
        st_, dg = shadbala.sthana(rasi), shadbala.dig(planets, cusps)
        parts = (st_, dg, shadbala.nathonnatha(jd, place), shadbala.paksha(planets, rasi[0][1]),
                 shadbala.tribhaga(jd, place), shadbala.hora(jd, place))
        other = [0] * 7
        for p in range(7):
            for part in parts:                         # plain left-to-right addition, as the war rule has it
                other[p] += part[p]
        got = shadbala.yuddha(planets, other)
    assert got == want


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@example(LAGNA_FLIP_EXAMPLE)
@given(moments)
def test_bhava_bala_and_chalit_match_pyjhora(cs, m):
    jd, place, jp = _case(m, cs)
    with calc_lock:
        apply(cs)
        try:
            want = jstrength.bhava_bala(jd, jp)
        except NO_CHART:
            _tally("bhava", True)
            return
        _tally("bhava", False)
        want_chalit = charts.bhava_chart(jd, jp)
        chesta = jstrength._cheshta_bala_new(jd, jp, use_epoch_table=True)
        rasi = shadbala.snapped(_rasi_positions(jd - place.timezone / 24.0, place, cs)[0])
        if _lagna_flip(cs, jd, jp, rasi):
            return
        sb = shadbala.shadbala(rasi, jd, place, chesta)
        got = shadbala.bhava_bala(rasi, place, jd, sb[6])
    assert [[float(x) for x in r] for r in got] == [[float(x) for x in r] for r in want]
    chalit = shadbala.bhava_chalit(rasi)
    if cs.ayanamsa == "TRUE_CITRA":
        # PyJHora's Lagna carries FLG_TRUEPOS, which moves a star-derived ayanamsa by up to
        # ~0.01 deg: boundaries agree to 0.02 deg (circular), and a planet may sit in a different
        # bhava only if it is within 0.02 deg of a boundary of either version.
        for a, b in zip(want_chalit, chalit):
            assert a[0] == b[0]
            assert all(_circ(x, y) < 2e-2 for x, y in zip(a[1], b[1]))
            planets = shadbala._planets(rasi)
            for pid in set(p for p in a[2] if isinstance(p, int)) ^ set(b[2]):
                lon = shadbala._long(planets[pid])
                assert min(_circ(lon, edge) for edge in (a[1][0], a[1][2], b[1][0], b[1][2])) < 2e-2
    else:
        # the Lagna differs by ~1e-10 deg (PyJHora passes extra flags to houses_ex)
        for a, b in zip(want_chalit, chalit):
            assert a[0] == b[0]
            assert all(abs(x - y) < 1e-6 for x, y in zip(a[1], b[1]))
            assert sorted(p for p in a[2] if isinstance(p, int)) == sorted(b[2])


@HYP
@given(moments)
def test_sun_ayana_cheshta_matches_pyjhora(m):
    cs = CalcSettings()
    jd, place, jp = _case(m, cs)
    with calc_lock:
        apply(cs)
        want = round(min(60.0, float(jstrength._ayana_bala(jd, jp)[0]) / 2.0), 2)
        rasi = _rasi_positions(jd - place.timezone / 24.0, place, cs)[0]
        got = app_strength._sun_ayana_cheshta(jd, place, rasi)
    assert got == want


# ------------------------------------------------------------------ properties (no oracle)

def test_naisargika_is_constant_and_ordered():
    row = shadbala.naisargika()
    assert row == [60.0, 51.43, 17.14, 25.71, 34.29, 42.86, 8.57]
    assert shadbala.naisargika() == row


@given(st.floats(0, 60, allow_nan=False), st.floats(0, 60, allow_nan=False))
def test_ishta_kashta_bounds(u, c):
    ishta, kashta = app_strength.ishta_kashta(u, c)
    assert 0 <= ishta <= 60 and 0 <= kashta <= 60
    assert ishta + kashta <= 60.01                      # Cauchy-Schwarz: sqrt(uc) + sqrt((60-u)(60-c)) <= 60
    assert app_strength.ishta_kashta(60, 60) == (60.0, 0.0)
    assert app_strength.ishta_kashta(0, 0) == (0.0, 60.0)


@HYP
@given(moments)
def test_structural_properties(m):
    cs = CalcSettings()
    jd, place, jp = _case(m, cs)
    with calc_lock:
        apply(cs)
        rasi = _rasi_positions(jd - place.timezone / 24.0, place, cs)[0]
        try:
            sb = shadbala.shadbala(rasi, jd, place, [0, 0, 20.0, 20.0, 20.0, 20.0, 20.0])
        except NO_CHART:
            _tally("structure", True)
            return
        _tally("structure", False)
        abda, masa, vara = shadbala.abda_masa_vara(jd, place)
    assert sum(1 for v in abda if v) == 1 and max(abda) == 15
    assert sum(1 for v in masa if v) == 1 and max(masa) == 30
    assert sum(1 for v in vara if v) == 1 and max(vara) == 45
    assert sum(1 for v in shadbala.hora(jd, place) if v) == 1
    assert shadbala.tribhaga(jd, place)[4] == 60
    assert shadbala.nathonnatha(jd, place)[3] == 60.0
    for p in range(7):
        assert sb[6][p] == pytest.approx(sum(sb[i][p] for i in range(6)), abs=0.02)
        assert sb[7][p] == pytest.approx(sb[6][p] / 60, abs=0.006)
    assert len(shadbala.bhava_chalit(rasi)) == 12
    assert sorted(p for row in shadbala.bhava_chalit(rasi) for p in row[2]) == list(range(9))


def _snap_cases():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "snap_golden.json")
    with open(path) as fh:
        return json.load(fh)


@pytest.mark.parametrize("case", _snap_cases(), ids=lambda g: g["name"])
def test_unsnapped_engine_positions_match_pyjhora(case):
    """Deterministic: a planet 0.0001 deg below a sign end / a Lagna 1e-8 deg below one, handed to
    the native code as the engine's raw (unsnapped) positions, against PyJHora itself."""
    from app.astro import vimshopaka
    cs = CalcSettings()
    jd, lat, lon, tz = case["birth"]
    place, jp = ephem.Place("x", lat, lon, tz), jhora_oracle.jplace(("x", lat, lon, tz))
    with calc_lock:
        apply(cs)
        rasi = _rasi_positions(jd - tz / 24.0, place, cs)[0]
        assert rasi == [[b, tuple(p)] for b, p in case["rasi"]]        # raw, unsnapped
        want_sb = jstrength.shad_bala(jd, jp)
        want_bb = jstrength.bhava_bala(jd, jp)
        want_chalit = charts.bhava_chart(jd, jp)
        want_vim = charts.vimsopaka_shodhasavarga_of_planets(jd, jp)
        want_sun = round(min(60.0, float(jstrength._ayana_bala(jd, jp)[0]) / 2.0), 2)
        chesta = jstrength._cheshta_bala_new(jd, jp, use_epoch_table=True)
        got_sb = shadbala.shadbala(rasi, jd, place, chesta)
        got_bb = shadbala.bhava_bala(rasi, place, jd, got_sb[6])
        got_vim = vimshopaka.compute(rasi)
        got_sun = app_strength._sun_ayana_cheshta(jd, place, rasi)
    assert json.dumps(got_sb) == json.dumps(want_sb)
    assert [[float(x) for x in r] for r in got_bb] == [[float(x) for x in r] for r in want_bb]
    assert [sorted(r[2]) for r in shadbala.bhava_chalit(rasi)] == \
        [sorted(p for p in e[2] if isinstance(p, int)) for e in want_chalit]
    assert all(abs(got_vim[p] - want_vim[p][2]) < 1e-9 for p in range(9))
    assert got_sun == want_sun


def test_parity_cases_actually_ran():
    """Every Hypothesis test above must have compared real charts, with skips (polar day, no
    Placidus cusps) the exception. Skipped when this file ran only in part."""
    if not STATS:
        pytest.skip("no parity test ran in this session")
    flips = STATS.pop("lagna-flip", [0, 0])[1]
    for name, (ran, skipped) in STATS.items():
        assert ran >= 10, (name, ran, skipped)
        assert skipped <= ran, (name, ran, skipped)
    assert flips <= 0.05 * sum(ran for ran, _ in STATS.values()), flips      # a rare boundary case only


def test_true_citra_lagna_flip_is_the_only_difference(monkeypatch):
    """The pinned failing case: the Lagna is 29.995 deg Aries natively and 0.0008 deg Taurus in
    PyJHora; every planet agrees, and giving the native code PyJHora's Lagna reproduces PyJHora's
    Sthana row exactly. The parity tests skip such cases (TRUE_CITRA only)."""
    cs = CalcSettings(ayanamsa="TRUE_CITRA", center="topocentric")
    from app.astro import legacy
    monkeypatch.setattr(legacy, "TRUEPOS_LAGNA", False)  # exercise the production ascendant
    jd, place, jp = _case(LAGNA_FLIP_EXAMPLE, cs)
    with calc_lock:
        apply(cs)
        rasi = _rasi_positions(jd - place.timezone / 24.0, place, cs)[0]
        oracle = charts.rasi_chart(jd, jp)
        want = jstrength._sthana_bala(jd, jp)
    assert rasi[0][1][0] == 0 and oracle[0][1][0] == 1               # different Lagna signs
    assert abs(rasi[0][1][1] - 30.0) < 1e-2 and oracle[0][1][1] < 1e-2  # within 0.01 deg of the boundary
    assert all(abs((a[1][0] * 30 + a[1][1]) - (b[1][0] * 30 + b[1][1])) < 1e-9
               for a, b in zip(rasi[1:], oracle[1:]))                 # no planet differs
    assert shadbala.sthana(rasi) != want
    assert shadbala.sthana([["L", tuple(oracle[0][1])]] + rasi[1:]) == want
    assert _lagna_flip(cs, jd, jp, rasi) is True
