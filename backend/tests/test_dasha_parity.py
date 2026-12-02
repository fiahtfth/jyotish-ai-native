"""Native Yogini and variable-year Vimshottari against PyJHora (oracle only).

Oracle calls always run under calc_lock after apply(cs): PyJHora reads process-wide state.
"""
import os
import sys
import uuid

os.environ.setdefault("JYOTISH_DATABASE_URL", "sqlite:////tmp/jyotish_test_dasha_parity.db")
os.environ.setdefault("JYOTISH_LLM_PROVIDER", "offline")
os.environ.setdefault("JYOTISH_JWT_SECRET", "test-only-jwt-secret-" + uuid.uuid4().hex)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
import swisseph as swe
from hypothesis import HealthCheck, given, settings, strategies as st
from jhora.horoscope.dhasa.graha import vimsottari, yogini as jyogini

from tests import jhora_oracle
from app.astro import ephem
from app.astro import vimshottari as native_vim
from app.astro import yogini as native_yogini
from app.astro.engine import (BirthInput, _FIXED_YEAR_DAYS, _planet_positions, _solar_clock, apply,
                              calc_lock, dasha_year_days, engine)
from app.astro.settings import CalcSettings

_N = int(os.environ.get("DASHA_PARITY_EXAMPLES", "12"))
pytestmark = pytest.mark.usefixtures("oracle_hooks", "pyjhora_compat")
HYP = settings(max_examples=_N, deadline=None, suppress_health_check=list(HealthCheck))
TOL = 1e-6

births = st.tuples(st.integers(1900, 2050), st.integers(1, 12), st.integers(1, 28),
                   st.integers(0, 23), st.integers(0, 59), st.integers(0, 59),
                   st.floats(-50, 55, allow_nan=False), st.floats(-179, 179, allow_nan=False),
                   st.sampled_from([-8.0, -5.0, 0.0, 1.0, 5.5, 8.0]))
FIXED_MODES = ["julian", "gregorian", "sidereal", "savana_360"]
TRUE_MODES = ["true_tropical", "true_sidereal"]


def _birth(t, dasha_year, **kw):
    y, mo, d, h, mi, s, lat, lon, tz = t
    return BirthInput("x", y, mo, d, h, mi, s, lat, lon, tz, "x",
                      settings=CalcSettings(dasha_year=dasha_year, **kw))


def _moon(b):
    place = ephem.Place("x", b.lat, b.lon, b.tz_offset)
    pos, _, _ = _planet_positions(ephem.jd_ut(b), place, b.settings)
    sign, deg = pos[1][1]
    return sign * 30 + deg, place


def _oracle_rows(module, b):
    jp = jhora_oracle.jplace(("x", b.lat, b.lon, b.tz_offset))
    return module.get_dhasa_antardhasa(jhora_oracle.jdate(b), (b.hour, b.minute, b.second), jp,
                                       dhasa_level_index=2, return_exact_bounds=True)[-1] \
        if module is vimsottari else \
        module.get_dhasa_antardhasa(jhora_oracle.jdate(b), (b.hour, b.minute, b.second), jp,
                                    dhasa_level_index=2, return_exact_bounds=True)


# ------------------------------------------------------------------ Yogini

@pytest.mark.parametrize("nak", range(1, 28))
def test_yogini_start_lord_matches_pyjhora(nak):
    lord, years = jyogini._maha_dhasa(nak)
    assert native_yogini.start_lord(nak) == lord
    assert native_yogini.YEARS[lord] == years


@HYP
@given(births, st.sampled_from(FIXED_MODES + TRUE_MODES))
def test_yogini_md_ad_starts_match_pyjhora(t, mode):
    b = _birth(t, mode)
    with calc_lock:
        apply(b.settings)
        want = _oracle_rows(jyogini, b)
        got = engine.yogini_periods(b)
    assert len(got) == len(want) == 192
    for (lords, start, end), (wl, ws, we, _) in zip(got, want):
        assert tuple(lords) == tuple(wl)
        assert abs(start - ws) < TOL and abs(end - we) < TOL, (lords, start - ws, end - we)


@HYP
@given(births, st.sampled_from(["julian", "savana_360"] + TRUE_MODES))
def test_yogini_structure(t, mode):
    b = _birth(t, mode)
    rows = engine.yogini_periods(b)
    mds = [rows[i:i + 8] for i in range(0, len(rows), 8)]
    assert len(mds) == 24
    # every group of eight consecutive mahadasas spans one 36-year cycle's worth of dasha years
    for c in range(3):
        group = mds[c * 8:(c + 1) * 8]
        assert sorted(g[0][0][0] for g in group) == sorted(native_yogini.YEARS)
        assert sum(native_yogini.YEARS[g[0][0][0]] for g in group) == 36
    for md in mds:
        lords = [r[0][1] for r in md]
        assert lords[0] == md[0][0][0] and len(set(lords)) == 8
        for a, nxt in zip(md, md[1:]):
            assert a[2] == nxt[1]                 # antardashas tile with no gaps
    for a, nxt in zip(mds, mds[1:]):
        assert a[-1][2] == nxt[0][1]              # and so do mahadashas


@HYP
@given(births)
def test_yogini_md_lengths_sum_to_36_years_on_fixed_clock(t):
    b = _birth(t, "julian")
    with calc_lock:
        apply(b.settings)
        moon, _ = _moon(b)
    mds = list(native_yogini.maha_periods(moon, 2451545.0, 365.25))[:8]
    assert sum(e - s for _, s, e in mds) == pytest.approx(36 * 365.25, abs=1e-6)


# ------------------------------------------------------------------ variable-year Vimshottari

@HYP
@given(births, st.sampled_from(TRUE_MODES))
def test_true_year_vimshottari_matches_pyjhora(t, mode):
    b = _birth(t, mode)
    with calc_lock:
        apply(b.settings)
        want = _oracle_rows(vimsottari, b)
        moon, place = _moon(b)
        off = b.tz_offset / 24
        got = [(lords, s + off, e + off) for lords, s, e in
               native_vim.antar_periods(moon, ephem.jd_ut(b), _solar_clock(b.settings, place))]
    assert len(got) == len(want) == 81
    for (lords, start, end), (wl, ws, we, _) in zip(got, want):
        assert tuple(lords) == tuple(wl)
        assert abs(start - ws) < TOL and abs(end - we) < TOL, (lords, start - ws, end - we)


@HYP
@given(births, st.sampled_from(TRUE_MODES), st.integers(0, 40 * 365))
def test_true_year_running_pd_matches_pyjhora(t, mode, days):
    b = _birth(t, mode)
    jd_now = ephem.jd_local(b) + days
    with calc_lock:
        apply(b.settings)
        jp = jhora_oracle.jplace(("x", b.lat, b.lon, b.tz_offset))
        want = vimsottari.get_running_dhasa_for_given_date(jd_now, ephem.jd_local(b), jp, dhasa_level_index=3)
        moon, place = _moon(b)
        off = b.tz_offset / 24
        got = native_vim.active_periods(moon, ephem.jd_ut(b), _solar_clock(b.settings, place), jd_now - off)
    assert [tuple(r[0]) for r in got] == [tuple(r[0]) for r in want]
    for (_, s, e), (_, ws, we) in zip(got, want):
        assert abs(s + off - swe.julday(*ws[:3], ws[3])) < TOL
        assert abs(e + off - swe.julday(*we[:3], we[3])) < TOL


@HYP
@given(births, st.sampled_from(TRUE_MODES))
def test_dasha_year_days_match_pyjhora(t, mode):
    b = _birth(t, mode)
    jd = ephem.jd_local(b)
    with calc_lock:
        apply(b.settings)
        jp = jhora_oracle.jplace(("x", b.lat, b.lon, b.tz_offset))
        from jhora.panchanga import drik
        want = float(drik.dhasa_year_duration(jd=jd, place=jp))
        got = dasha_year_days(b.settings, jd, ephem.Place("x", b.lat, b.lon, b.tz_offset))
    assert got == pytest.approx(want, abs=1e-6)


def test_fixed_year_table_matches_pyjhora():
    from jhora.panchanga import drik
    for mode, days in _FIXED_YEAR_DAYS.items():
        cs = CalcSettings(dasha_year=mode)
        with calc_lock:
            apply(cs)
            jp = jhora_oracle.jplace(("x", 25.4, 82.57, 5.5))
            assert float(drik.dhasa_year_duration(jd=2450000.5, place=jp)) == days


# ------------------------------------------------------------------ running Yogini

def _jd_of(t):
    return swe.julday(*t[:3], t[3])


@HYP
@given(births, st.sampled_from(FIXED_MODES + TRUE_MODES), st.integers(0, 100 * 365))
def test_running_yogini_matches_pyjhora(t, mode, days):
    b = _birth(t, mode)
    jd_now = ephem.jd_local(b) + days
    with calc_lock:
        apply(b.settings)
        jp = jhora_oracle.jplace(("x", b.lat, b.lon, b.tz_offset))
        want = jyogini.get_running_dhasa_for_given_date(jd_now, ephem.jd_local(b), jp, dhasa_level_index=2)
        moon, place = _moon(b)
        off = b.tz_offset / 24
        got = native_yogini.active_periods(moon, ephem.jd_ut(b), engine._yogini_clock(b.settings, place),
                                           jd_now - off)
    assert [tuple(r[0]) for r in got] == [tuple(r[0]) for r in want]
    for (_, s, e), (_, ws, we) in zip(got, want):
        assert abs(s + off - _jd_of(ws)) < TOL and abs(e + off - _jd_of(we)) < TOL


def test_running_yogini_boundaries_and_span():
    b = _birth((1984, 7, 13, 9, 14, 0, 25.4, 82.57, 5.5), "julian")
    with calc_lock:
        apply(b.settings)
        moon, place = _moon(b)
        clock = engine._yogini_clock(b.settings, place)
    jd_ut = ephem.jd_ut(b)
    rows = list(native_yogini.antar_periods(moon, jd_ut, clock))
    (l1, s1, e1), (l2, s2, e2) = rows[3], rows[4]
    assert e1 == s2
    assert native_yogini.active_periods(moon, jd_ut, clock, s2)[-1][0] == l2      # start inclusive
    assert native_yogini.active_periods(moon, jd_ut, clock, e1)[-1][0] == l2      # end exclusive
    assert native_yogini.active_periods(moon, jd_ut, clock, e1 - 1e-9)[-1][0] == l1
    assert native_yogini.active_periods(moon, jd_ut, clock, rows[-1][2]) == []
    assert native_yogini.active_periods(moon, jd_ut, clock, rows[0][1] - 1e-6) == []


# ------------------------------------------------------------------ non-default frames

FRAMES = [dict(positions="apparent", center="topocentric", ayanamsa="TRUE_CITRA", node="true"),
          dict(ayanamsa="LAHIRI_1940")]


@pytest.mark.parametrize("frame", FRAMES, ids=["apparent-topo-truecitra-truenode", "lahiri1940"])
@pytest.mark.parametrize("mode", ["julian", "true_sidereal", "true_tropical"])
def test_parity_in_non_default_frames(frame, mode):
    t = (1984, 7, 13, 9, 14, 0, 25.4, 82.57, 5.5)
    b = _birth(t, mode, **frame)
    with calc_lock:
        apply(b.settings)
        want_y = _oracle_rows(jyogini, b)
        got_y = engine.yogini_periods(b)
        moon, place = _moon(b)
        off = b.tz_offset / 24
    for (lords, s, e), (wl, ws, we, _) in zip(got_y, want_y):
        assert tuple(lords) == tuple(wl) and abs(s - ws) < TOL and abs(e - we) < TOL
    if mode in TRUE_MODES:
        with calc_lock:
            apply(b.settings)
            want_v = _oracle_rows(vimsottari, b)
            got_v = [(l, s + off, e + off) for l, s, e in
                     native_vim.antar_periods(moon, ephem.jd_ut(b), _solar_clock(b.settings, place))]
        for (lords, s, e), (wl, ws, we, _) in zip(got_v, want_v):
            assert tuple(lords) == tuple(wl) and abs(s - ws) < TOL and abs(e - we) < TOL
    else:
        facts = engine.compute(b)["vimshottari"]["periods"]
        with calc_lock:
            apply(b.settings)
            want_v = _oracle_rows(vimsottari, b)
        # fixed-year Vimshottari is native at 365.25 d; PyJHora's hook uses the same constant
        for p, (wl, ws, we, _) in zip(facts, want_v):
            assert abs(p["start_jd"] - ws) < TOL and abs(p["end_jd"] - we) < TOL
