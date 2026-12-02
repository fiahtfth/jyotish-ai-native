"""Native Ashtakavarga, compound relationships and Vimshopaka against PyJHora (oracle only).

Oracle calls run under calc_lock after apply(cs): PyJHora reads process-wide state.
"""
import os
import sys
import uuid

os.environ.setdefault("JYOTISH_DATABASE_URL", "sqlite:////tmp/jyotish_test_strength_parity.db")
os.environ.setdefault("JYOTISH_LLM_PROVIDER", "offline")
os.environ.setdefault("JYOTISH_JWT_SECRET", "test-only-jwt-secret-" + uuid.uuid4().hex)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from jhora import utils
from jhora.horoscope.chart import ashtakavarga as jav, charts, house

from tests import jhora_oracle
from app.astro import ashtakavarga as av, ephem, relations, vimshopaka
from app.astro.engine import _rasi_positions, apply, calc_lock
from app.astro.settings import CalcSettings

pytestmark = pytest.mark.usefixtures("pyjhora_compat")

_N = int(os.environ.get("STRENGTH_PARITY_EXAMPLES", "60"))
HYP = settings(max_examples=_N, deadline=None, suppress_health_check=list(HealthCheck))

sign = st.integers(0, 11)
degree = st.floats(0, 29.999, allow_nan=False)
charts_st = st.tuples(st.tuples(sign, degree), st.lists(st.tuples(sign, degree), min_size=9, max_size=9))


def _positions(raw):
    """[['L',(s,d)],[0,(s,d)],...[8,(s,d)]] with Ketu opposite Rahu, as in real charts."""
    lagna, planets = raw
    pp = [["L", lagna]] + [[i, p] for i, p in enumerate(planets)]
    pp[9] = [8, ((pp[8][1][0] + 6) % 12, pp[8][1][1])]
    return pp


# ------------------------------------------------------------------ Ashtakavarga

BAV_TOTALS = [48, 49, 39, 54, 56, 52, 39, 49]       # Sun..Saturn, Lagna


@HYP
@given(charts_st)
def test_ashtakavarga_matches_pyjhora(raw):
    pp = _positions(raw)
    h2p = utils.get_house_planet_list_from_planet_positions(pp)
    with calc_lock:
        apply(CalcSettings())
        wb, ws, wp = jav.get_ashtaka_varga(h2p)
        planets7 = [r[:] for r in wb[:7]]
        tri = jav._trikona_sodhana([r[:] for r in planets7])
        eka = jav._ekadhipatya_sodhana([r[:] for r in tri], h2p)
        want = jav.sodhaya_pindas([r[:] for r in planets7], h2p)
    signs = [s for _, (s, _d) in pp[1:8]]
    gb, gs, gp = av.bhinna(signs, pp[0][1][0])
    assert gb == wb and gs == list(ws) and gp == wp
    n_tri, n_eka, *n_pind = av.shodhana(wb, signs, {s for _, (s, _d) in pp})
    assert n_tri[:7] == tri and n_eka[:7] == eka
    assert n_pind == [list(x) for x in want]


@HYP
@given(charts_st)
def test_ashtakavarga_properties(raw):
    pp = _positions(raw)
    bav, sav, prastara = av.bhinna([s for _, (s, _d) in pp[1:8]], pp[0][1][0])
    assert [sum(r) for r in bav] == BAV_TOTALS
    assert sum(sav) == 337 and len(sav) == 12
    assert all(0 <= v <= 8 for row in bav for v in row)
    assert all(0 <= v <= 56 for v in sav)
    for t in range(8):
        assert [sum(prastara[t][c][s] for c in range(8)) for s in range(12)] == bav[t] == prastara[t][9]
        assert not any(prastara[t][8])


@HYP
@given(charts_st)
def test_shodhana_never_adds_bindus(raw):
    pp = _positions(raw)
    signs = [s for _, (s, _d) in pp[1:8]]
    bav, _, _ = av.bhinna(signs, pp[0][1][0])
    tri, eka, *_ = av.shodhana(bav, signs, {s for _, (s, _d) in pp})
    for p in range(7):
        assert all(0 <= e <= t <= b for e, t, b in zip(eka[p], tri[p], bav[p]))


# ------------------------------------------------------------------ compound relationships

@HYP
@given(charts_st)
def test_compound_relationships_match_pyjhora(raw):
    pp = _positions(raw)
    h2p = utils.get_house_planet_list_from_planet_positions(pp)
    with calc_lock:
        apply(CalcSettings())
        want = house._get_compound_relationships_of_planets(h2p)
    assert relations.compound_matrix({p: s for p, (s, _d) in pp[1:]}) == want


# ------------------------------------------------------------------ Vimshopaka

moments = st.tuples(st.integers(1900, 2100), st.integers(1, 12), st.integers(1, 28), st.integers(0, 23),
                    st.floats(-55, 60, allow_nan=False), st.floats(-179, 179, allow_nan=False),
                    st.sampled_from([-8.0, -5.0, 0.0, 1.0, 5.5, 8.0]))


FRAMES = [CalcSettings(), CalcSettings(node="true"), CalcSettings(ayanamsa="TRUE_CITRA"),
          CalcSettings(positions="apparent"), CalcSettings(center="topocentric"),
          CalcSettings(d24="reverse"),
          CalcSettings(ayanamsa="LAHIRI_1940", node="true")]
FRAME_IDS = ["default", "true-node", "true-citra", "apparent", "topocentric", "d24-reverse",
             "lahiri1940-true-node"]


def _vim_case(m, cs=None):
    y, mo, d, h, lat, lon, tz = m
    cs = cs or CalcSettings()
    jd = ephem.julian_day(y, mo, d, h)
    with calc_lock:
        apply(cs)
        want = charts.vimsopaka_shodhasavarga_of_planets(jd, jhora_oracle.jplace(("x", lat, lon, tz)))
        rasi = _rasi_positions(jd - tz / 24.0, ephem.Place("x", lat, lon, tz), cs)[0]
    return rasi, want


def _lagna_differs_in_a_varga(cs, m, rasi) -> bool:
    """The accepted TRUE_CITRA deviation (Phase 1): PyJHora's Lagna carries FLG_TRUEPOS and can sit
    in a neighbouring sign (D1 or any varga) when within ~0.01 deg of a boundary. The Lagna counts
    as a conjunct planet in the co-lord rule, so such a case is skipped, for TRUE_CITRA only."""
    y, mo, d, h, lat, lon, tz = m
    jd = ephem.julian_day(y, mo, d, h)
    with calc_lock:
        apply(cs)
        oracle = charts.rasi_chart(jd, jhora_oracle.jplace(("x", lat, lon, tz)))[0][1]
    mine = rasi[0][1]
    differs = any(vimshopaka.varga_position(n, *oracle)[0] != vimshopaka.varga_position(n, *mine)[0]
                  for n in vimshopaka.WEIGHTS)
    assert not differs or cs.ayanamsa == "TRUE_CITRA", "Lagna differs outside the TRUE_CITRA deviation"
    return differs


@pytest.mark.parametrize("cs", FRAMES, ids=FRAME_IDS)
@HYP
@given(moments)
def test_vimshopaka_matches_pyjhora(cs, m):
    rasi, want = _vim_case(m, cs)
    if _lagna_differs_in_a_varga(cs, m, rasi):
        return
    got = vimshopaka.compute(rasi)
    for pid in range(9):
        assert got[pid] == pytest.approx(want[pid][2], abs=1e-9), pid


@HYP
@given(moments)
def test_vimshopaka_is_bounded_and_uses_all_weights(m):
    rasi, _ = _vim_case(m)
    assert sum(vimshopaka.WEIGHTS.values()) == 20
    assert all(0 < v <= 20 for v in vimshopaka.compute(rasi).values())


def test_corrected_rule_2_is_a_deliberate_output_change(monkeypatch):
    """PyJHora's co-lord Rule 2 compares the dispositor's planet number with a sign number; the
    app reproduces that (LEGACY_RULE2_DISPOSITOR) so stored charts do not move. The corrected
    reading changes Vimshopaka for roughly one chart in eight, so it is opt-in only."""
    from app.astro import legacy as legacy_flags
    assert vimshopaka.LEGACY_RULE2_DISPOSITOR is legacy_flags.LEGACY_RULE2_DISPOSITOR is True
    import random
    rng = random.Random(3)
    moved = 0
    for _ in range(120):
        m = (rng.randint(1900, 2050), rng.randint(1, 12), rng.randint(1, 28), rng.randint(0, 23),
             rng.uniform(-50, 60), rng.uniform(-170, 170), rng.choice([0.0, 5.5, -5.0, 8.0]))
        rasi, want = _vim_case(m)
        legacy = vimshopaka.compute(rasi)
        monkeypatch.setattr(legacy_flags, "LEGACY_RULE2_DISPOSITOR", False)
        fixed = vimshopaka.compute(rasi)
        monkeypatch.setattr(legacy_flags, "LEGACY_RULE2_DISPOSITOR", True)
        assert all(legacy[p] == pytest.approx(want[p][2], abs=1e-9) for p in range(9))
        moved += any(abs(legacy[p] - fixed[p]) > 1e-9 for p in range(9))
    assert moved > 0


# ------------------------------------------------------------------ Ekadhipatya by hand

def _row(**cells):
    """One planet row (Sun) with the given sign values; every other row empty."""
    bav = [[0] * 12 for _ in range(7)]
    for sign, v in cells.items():
        bav[0][int(sign[1:])] = v
    return bav


@pytest.mark.parametrize("cells, occupied, want", [
    # Aries (0) / Scorpio (7) pair
    ({"s0": 3, "s7": 3}, set(), (0, 0)),             # both empty, equal -> both 0
    ({"s0": 4, "s7": 2}, set(), (2, 2)),             # both empty, unequal -> both the lower
    ({"s0": 2, "s7": 4}, set(), (2, 2)),
    ({"s0": 4, "s7": 2}, {0}, (4, 0)),               # Aries occupied, empty Scorpio lower -> 0
    ({"s0": 3, "s7": 3}, {0}, (3, 0)),               # equal -> empty one 0 (legacy variant)
    ({"s0": 3, "s7": 5}, {0}, (3, 3)),               # empty higher -> brought down to the occupied
    ({"s0": 2, "s7": 4}, {7}, (0, 4)),               # mirror: Scorpio occupied
    ({"s0": 5, "s7": 3}, {7}, (3, 3)),
    ({"s0": 3, "s7": 3}, {7}, (0, 3)),
    ({"s0": 0, "s7": 4}, set(), (0, 4)),             # a zero present -> untouched
    ({"s0": 4, "s7": 0}, {0}, (4, 0)),
    ({"s0": 4, "s7": 2}, {0, 7}, (4, 2)),            # both occupied -> untouched
])
def test_ekadhipatya_hand_cases(cells, occupied, want):
    out = av.ekadhipatya(_row(**cells), occupied)
    assert (out[0][0], out[0][7]) == want


def test_trikona_hand_cases():
    bav = _row(s0=3, s4=5, s8=4)
    assert [bav_row for bav_row in av.trikona(bav)][0][0:12:4] == [0, 2, 1]
    assert av.trikona(_row(s0=3, s4=3, s8=3))[0][0:12:4] == [0, 0, 0]
    assert av.trikona(_row(s0=0, s4=3, s8=4))[0][0:12:4] == [0, 3, 4]


# ------------------------------------------------------------------ frozen fixture (survives PyJHora's removal)

def _golden():
    import json
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "strength_golden.json")
    with open(path) as fh:
        return json.load(fh)


@pytest.mark.parametrize("case", range(4))
def test_frozen_fixture_inputs_still_equal_pyjhora(case):
    g = _golden()[case]
    y, mo, d, h, mi, lat, lon, tz = g["birth"]
    jd = ephem.julian_day(y, mo, d, h, mi, 0)
    with calc_lock:
        apply(CalcSettings())
        want = charts.vimsopaka_shodhasavarga_of_planets(jd, jhora_oracle.jplace(("x", lat, lon, tz)))
    # the frozen file is regenerated with the corrected rules; under pyjhora_compat the native code on
    # the same chart still equals the oracle
    rasi = [[b, tuple(p)] for b, p in g["rasi"]]
    got = vimshopaka.compute(rasi)
    assert [want[p][2] for p in range(9)] == pytest.approx([got[p] for p in range(9)], abs=1e-9)
