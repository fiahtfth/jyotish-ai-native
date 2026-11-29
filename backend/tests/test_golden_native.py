"""Frozen golden values for the native strength / Tajika code. Needs neither PyJHora nor the engine.

The fixtures in tests/fixtures were generated from the native code after asserting equality with
PyJHora; these tests keep that equality alive once PyJHora is gone. This file must never import
`jhora`, `jhora_compat` or `app.astro.engine` (tests/test_golden_native_isolated.py checks it by
running it with PyJHora blocked).
"""
import json
import os

import pytest

from app.astro import (almanac, ashtakavarga as av, chesta, dasha_years, ephem, ishta, jaimini, matching, narayana,
                       saham, shadbala, sudarshana, tajaka, vimshopaka)
from app.astro import strength as app_strength
from app.astro.ephem import EphemerisError
from app.astro.settings import CalcSettings

ephem.configure()          # point swisseph at data/ephe (the engine does this on import otherwise)

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
FRAMES = [CalcSettings(), CalcSettings(ayanamsa="TRUE_CITRA", center="topocentric"),
          CalcSettings(positions="apparent", node="true", ayanamsa="LAHIRI_1940")]


def _load(name):
    with open(os.path.join(FIXTURES, name)) as fh:
        return json.load(fh)


def _pos(chart):
    return json.dumps([[a, list(b)] for a, b in chart])


# ------------------------------------------------------------------ Ashtakavarga / Vimshopaka

STRENGTH = _load("strength_golden.json")


@pytest.mark.parametrize("case", range(len(STRENGTH)))
def test_ashtakavarga_and_vimshopaka_match_frozen_values(case):
    g = STRENGTH[case]
    rasi = [[b, tuple(p)] for b, p in g["rasi"]]
    signs = [s for _, (s, _d) in rasi[1:8]]
    bav, sav, prastara = av.bhinna(signs, rasi[0][1][0])
    assert (bav, sav, prastara) == (g["bav"], g["sav"], g["prastara"])
    tri, eka, rp, gp, sp = av.shodhana(bav, signs, {s for _, (s, _d) in rasi})
    assert tri[:7] == g["trikona"] and eka[:7] == g["ekadhipatya"]
    assert (rp, gp, sp) == (g["rasi_pinda"], g["graha_pinda"], g["shodhya_pinda"])
    vim = vimshopaka.compute(rasi)
    assert [vim[p] for p in range(9)] == pytest.approx(g["vimshopaka"], abs=1e-12)


# ------------------------------------------------------------------ Shadbala / Bhava Bala / chalit

SHADBALA = _load("shadbala_golden.json")


def test_shadbala_fixture_covers_the_hard_cases():
    assert len(SHADBALA) >= 50
    assert {g["frame"] for g in SHADBALA} == {0, 1, 2}
    assert sum(1 for g in SHADBALA if 60 <= abs(g["birth"][1]) <= 66.5) >= 10
    assert sum(1 for g in SHADBALA if g["birth"][1] < 0) >= 10
    assert sum(1 for g in SHADBALA if (g["birth"][0] + 0.5 + g["birth"][3] / 24) % 1 >= 0.5) >= 10


@pytest.mark.parametrize("case", range(len(SHADBALA)))
def test_shadbala_matches_frozen_values(case):
    g = SHADBALA[case]
    cs = FRAMES[g["frame"]]
    jd, lat, lon, tz = g["birth"]
    place = ephem.Place("x", lat, lon, tz)
    rasi = [[b, tuple(p)] for b, p in g["rasi"]]
    ephem.apply_frame(cs)
    sb = shadbala.shadbala(rasi, jd, place, g["chesta"])
    bb = shadbala.bhava_bala(rasi, place, jd, sb[6])
    sun = app_strength._sun_ayana_cheshta(jd, place, rasi)
    assert json.dumps(sb) == json.dumps(g["shadbala"])
    assert [[float(x) for x in r] for r in bb] == [[float(x) for x in r] for r in g["bhava_bala"]]
    assert sun == g["sun_ayana_cheshta"]
    chalit = shadbala.bhava_chalit(rasi)
    assert [[r[0], sorted(r[2])] for r in chalit] == [[r[0], r[2]] for r in g["chalit"]]
    for got, want in zip(chalit, g["chalit"]):
        assert all(abs(x - y) < 1e-9 for x, y in zip(got[1], want[1]))


# ------------------------------------------------------------------ unsnapped input (the snap rule)

SNAP = _load("snap_golden.json")


@pytest.mark.parametrize("case", range(len(SNAP)), ids=[g["name"] for g in SNAP])
def test_unsnapped_input_gives_the_frozen_values(case):
    """A planet 0.0001 deg below a sign end (the Sun at 29.9999 Gemini) is rolled into the next sign
    by PyJHora's chart code; a Lagna 1e-8 deg below a sign end is left in its sign. The native code
    must do both when handed the raw engine positions."""
    g = SNAP[case]
    jd, lat, lon, tz = g["birth"]
    place = ephem.Place("x", lat, lon, tz)
    rasi = [[b, tuple(p)] for b, p in g["rasi"]]
    ephem.apply_frame(CalcSettings())
    sb = shadbala.shadbala(rasi, jd, place, g["chesta"])
    bb = shadbala.bhava_bala(rasi, place, jd, sb[6])
    vim = vimshopaka.compute(rasi)
    assert json.dumps(sb) == json.dumps(g["shadbala"])
    assert [[float(x) for x in r] for r in bb] == [[float(x) for x in r] for r in g["bhava_bala"]]
    assert [sorted(r[2]) for r in shadbala.bhava_chalit(rasi)] == g["chalit"]
    assert [vim[p] for p in range(9)] == pytest.approx(g["vimshopaka"], abs=1e-12)
    assert app_strength._sun_ayana_cheshta(jd, place, rasi) == g["sun_ayana_cheshta"]


def test_snap_rule_rolls_planets_but_not_the_lagna():
    rasi = [["L", (7, 29.99999999)], [0, (2, 29.9999)], [1, (2, 29.5)]] + [[p, (0, 1.0)] for p in range(2, 9)]
    snapped = shadbala.snapped(rasi)
    assert snapped[0][1] == (7, 29.99999999)          # Lagna untouched
    assert snapped[1][1] == (3, 0)                    # Sun rolled into Cancer
    assert snapped[2][1] == (2, 29.5)


def test_snap_golden_covers_both_cases():
    assert [g["name"] for g in SNAP] == ["sun_at_29.9999_gemini", "lagna_at_29.9999"]
    assert any(p != "L" and pos[1] > 29.9995 for p, pos in SNAP[0]["rasi"])
    assert SNAP[1]["rasi"][0][1][1] > 29.9999


# ------------------------------------------------------------------ Tajika

TAJIKA = _load("tajika_golden.json")


def test_tajika_fixture_covers_frames_modes_and_the_year_late_return():
    assert len(TAJIKA) >= 45
    assert {g["frame"] for g in TAJIKA} == {0, 1, 2}
    assert {g["settings"]["dasha_year"] for g in TAJIKA} == {
        "julian", "gregorian", "sidereal", "savana_360", "true_tropical", "true_sidereal"}
    assert sum(1 for g in TAJIKA if g["settings"]["center"] == "topocentric") >= 10
    late = [g for g in TAJIKA if g["return_jd"] - g["birth"][0] > 700]
    assert {g["settings"]["center"] for g in late} == {"geocentric", "topocentric"}      # both paths
    assert sum(1 for g in TAJIKA if g["return_jd"] - g["birth"][0] > 0
               and ephem.jd_to_ymdh(g["birth"][0])[1] in (12, 1)) >= 3                  # fast-Sun births


@pytest.mark.parametrize("case", range(len(TAJIKA)))
def test_tajika_matches_frozen_values(case):
    g = TAJIKA[case]
    cs = CalcSettings.from_dict(g["settings"])
    jd, lat, lon, tz = g["birth"]
    place = ephem.Place("x", lat, lon, tz)
    ephem.apply_frame(cs)
    chart, return_jd = tajaka.annual_chart(jd, place, g["years"])
    natal = tajaka.chart_at(jd, place)
    clock = dasha_years.dasha_clock(cs, place)
    off = tz / 24
    shift = ((lambda ref, yy: ref + yy * clock) if isinstance(clock, float)
             else (lambda ref, yy: clock(ref - off, yy) + off))
    rows = tajaka.mudda_rows(jd, g["years"], natal[2][1][0] * 30 + natal[2][1][1],
                             dasha_years.dasha_year_days(cs, jd, place), shift)
    assert return_jd == pytest.approx(g["return_jd"], abs=1e-9)
    if g["return_jd"] - jd > 700:                    # the year-late return PyJHora has always given
        assert return_jd - jd > 700
    assert _pos(chart) == _pos([[a, tuple(b)] for a, b in g["annual"]])
    pvb = tajaka.pancha_vargeeya_bala(chart)
    assert [pvb[k] for k in range(7)] == g["pvb"]
    assert [[bool(tajaka.ithasala_yoga(chart, a, b)[0]) for b in range(7)] for a in range(7)] == g["ithasala"]
    assert [[list(a), list(b[:3]), c] for a, b, c in rows] == [[a, b[:3], c] for a, b, c in g["mudda"]]
    assert json.dumps(chesta.cheshta_bala(jd, place)) == json.dumps(g["chesta"])
    assert ishta.ishta_phala(jd, place) == g["ishta"]


# ------------------------------------------------------------------ small native checks

def test_polar_day_raises_instead_of_returning_garbage():
    place = ephem.Place("polar", 70.0, 20.0, 1.0)
    ephem.apply_frame(CalcSettings())
    with pytest.raises(EphemerisError):
        ephem.sunrise_hours(ephem.julian_day(2020, 6, 21, 12), place)
    with pytest.raises(EphemerisError):
        ephem.sunset_hours(ephem.julian_day(2020, 6, 21, 12), place)
    assert 0 < ephem.sunrise_hours(ephem.julian_day(2020, 3, 21, 12), place) < 12


def test_sun_ayana_cheshta_requires_positions():
    with pytest.raises(ValueError):
        app_strength._sun_ayana_cheshta(2451545.0, ephem.Place("x", 0, 0, 0), None)
    assert app_strength._sun_ayana_cheshta(None, None, None) is None


# ------------------------------------------------------------------ Sudarshana Chakra and sahams

SUD = _load("sudarshana_saham_golden.json")


def test_sudarshana_saham_fixture_covers_day_night_modes_and_frames():
    assert len(SUD) >= 45
    assert {g["night"] for g in SUD} == {True, False}
    assert sum(1 for g in SUD if not g["night"]) >= 10
    assert {g["settings"]["dasha_year"] for g in SUD} == set(dasha_modes())
    assert {g["settings"]["center"] for g in SUD} == {"geocentric", "topocentric"}
    assert any(g["birth"][1] < 0 for g in SUD)
    days = [d for g in SUD for _, d, _ in g["running"]]
    assert any(d < 0 for d in days)                                  # a date before birth
    assert any(abs(d - 12 * 365.24219) < 2 for d in days)           # the savana_360 12x360 boundary
    assert any(abs(d - 12 * 365.25) < 2 for d in days)              # the 12-year boundary +-1 day


def dasha_modes():
    return ["julian", "gregorian", "sidereal", "savana_360", "true_tropical", "true_sidereal"]


@pytest.mark.parametrize("case", range(len(SUD)))
def test_sudarshana_and_sahams_match_frozen_values(case):
    g = SUD[case]
    cs = CalcSettings.from_dict(g["settings"])
    jd, lat, lon, tz = g["birth"]
    place = ephem.Place("x", lat, lon, tz)
    ephem.apply_frame(cs)
    chart = saham.Chart(jd, place)
    assert chart.night == g["night"]
    assert saham.compute(jd, place) == g["sahams"]
    natal = tajaka.chart_at(jd, place)
    base = (natal[0][1][0], natal[2][1][0], natal[1][1][0])
    clock = dasha_years.dasha_clock(cs, place)
    off = tz / 24
    shift = ((lambda ref, yy: ref + yy * clock) if isinstance(clock, float)
             else (lambda ref, yy: clock(ref - off, yy) + off))
    for level, days, want in g["running"]:
        got = sudarshana.running(jd + days, jd, base, shift, level)
        assert [[list(t) for t in r[0]] for r in got] == [r[0] for r in want]
        for r, w in zip(got, want):
            for a, b in ((r[1], w[1]), (r[2], w[2])):
                assert tuple(a[:3]) == tuple(b[:3]) and abs(a[3] - b[3]) < 1e-3


# ------------------------------------------------------------------ Ashtakoota tables

def test_ashtakoota_tables_are_frozen():
    assert [sum(r) for r in matching.VASIYA_ARRAY] == [5.5, 2.5, 7.0, 4.0, 4.0]
    assert [sum(r) for r in matching.YONI_ARRAY] == [26, 31, 28, 26, 23, 27, 24, 28, 28, 19, 27, 31, 28, 20]
    assert matching.GANA_ARRAY == [[6, 6, 0], [5, 6, 0], [1, 0, 6]]
    assert all(matching.YONI_ARRAY[i][i] == 4 for i in range(14))
    assert all(matching.YONI_ARRAY[i][j] == matching.YONI_ARRAY[j][i] for i in range(14) for j in range(14))


# ------------------------------------------------------------------ Narayana dasha

NARAYANA = _load("narayana_golden.json")


def test_narayana_fixture_covers_modes_and_frames():
    assert len(NARAYANA) >= 36
    assert {g["settings"]["dasha_year"] for g in NARAYANA} == set(dasha_modes())
    assert {g["settings"]["center"] for g in NARAYANA} == {"geocentric", "topocentric"}
    assert any(g["birth"][1] < 0 for g in NARAYANA) and any(g["birth"][1] > 55 for g in NARAYANA)
    kinds = {"normal": 0, "saturn": 0, "ketu": 0}
    for g in NARAYANA:
        cs = CalcSettings.from_dict(g["settings"])
        ephem.apply_frame(cs)
        jd, lat, lon, tz = g["birth"]
        chart = {p: pos for p, pos in tajaka.chart_at(jd, ephem.Place("x", lat, lon, tz))}
        seed, table = narayana.mahadasha_progression(chart)
        if table == narayana.NORMAL_PROGRESSION[seed]:
            kinds["normal"] += 1
        elif table == narayana.KETU_EXCEPTION_PROGRESSION[seed]:
            kinds["ketu"] += 1
        else:
            kinds["saturn"] += 1
    assert kinds["saturn"] >= 1 and kinds["ketu"] >= 5 and kinds["normal"] >= 20, kinds


@pytest.mark.parametrize("case", range(len(NARAYANA)))
def test_narayana_matches_frozen_values(case):
    g = NARAYANA[case]
    cs = CalcSettings.from_dict(g["settings"])
    jd, lat, lon, tz = g["birth"]
    place = ephem.Place("x", lat, lon, tz)
    ephem.apply_frame(cs)
    clock = dasha_years.dasha_clock(cs, place)
    off = tz / 24
    shift = ((lambda ref, yy: ref + yy * clock) if isinstance(clock, float)
             else (lambda ref, yy: clock(ref - off, yy) + off))
    rows = narayana.periods(tajaka.chart_at(jd, place), jd, dasha_years.dasha_year_days(cs, jd, place), shift)
    assert len(rows) == len(g["rows"]) == 288
    for (lords, start, years), (wl, ws, wy) in zip(rows, g["rows"]):
        assert list(lords) == wl and years == wy
        assert tuple(start[:3]) == tuple(ws[:3]) and abs(start[3] - ws[3]) < 1e-3
    # the grouped view, including the last period's end taken at 365.2425-day years whatever the
    # chart's dasha-year setting (a legacy defect kept in jaimini.narayana_rows)
    assert json.loads(json.dumps(jaimini.narayana_rows(rows))) == g["grouped"]


# ------------------------------------------------------------------ Narayana: co-lord rule 5a, Saturn / Ketu exceptions

NARAYANA_SYNTHETIC = _load("narayana_synthetic_golden.json")


def _synthetic_chart(g):
    return {p: tuple(pos) for p, pos in g["positions"]}


def test_narayana_synthetic_fixture_coverage():
    kinds = [g["kind"] for g in NARAYANA_SYNTHETIC]
    assert kinds.count("5a") >= 8 and kinds.count("saturn") >= 3 and kinds.count("ketu") >= 3
    for g in NARAYANA_SYNTHETIC:
        chart = _synthetic_chart(g)
        if g["kind"] == "5a":
            from app.astro import vimshopaka
            assert g["decisive_signs"]
            for sign in g["decisive_signs"]:
                # the longer-Narayana-period rule (5a) must actually change the co-lord chosen
                with_5a = vimshopaka.stronger_colord(chart, sign, None, lambda s: narayana.dhasa_duration(chart, s))
                without = vimshopaka.stronger_colord(chart, sign, None, None)
                assert with_5a != without
        if g["kind"] == "saturn":
            assert chart[6][0] == g["seed"] and chart[8][0] != g["seed"]
            assert g["progression"] == narayana.SATURN_EXCEPTION_PROGRESSION[g["seed"]]
        if g["kind"] == "ketu":
            assert chart[8][0] == g["seed"]
            assert g["progression"] == narayana.KETU_EXCEPTION_PROGRESSION[g["seed"]]


@pytest.mark.parametrize("case", range(len(NARAYANA_SYNTHETIC)))
def test_narayana_synthetic_charts_match_frozen_values(case):
    g = NARAYANA_SYNTHETIC[case]
    chart = _synthetic_chart(g)
    assert [narayana.antardhasa_order(chart, s) for s in range(12)] == g["orders"]
    assert [narayana.dhasa_duration(chart, s) for s in range(12)] == g["durations"]
    seed, table = narayana.mahadasha_progression(chart)
    assert seed == g["seed"] and list(table) == g["progression"]


# ------------------------------------------------------------------ almanac (panchanga primitives)

ALMANAC = _load("almanac_golden.json")


def _out(fn):
    try:
        return {"ok": json.loads(json.dumps(fn()))}
    except Exception as e:                   # the frozen value records which error PyJHora gave
        return {"err": type(e).__name__}


def test_almanac_fixture_covers_the_hard_cases():
    cases = ALMANAC["cases"]
    assert len(cases) >= 100
    assert {c["frame"] for c in cases} == {0, 1, 2}
    assert {c["vaara"]["ok"] for c in cases if "ok" in c["vaara"]} == set(range(7))
    assert {len(c["durm"]["ok"]) for c in cases if "ok" in c["durm"]} == {2, 4}
    polar = [c for c in cases if c["name"] in ("Tromso", "Longyearbyen")]
    assert len(polar) >= 10 and any("err" in c["asc"] for c in polar)        # Placidus fails above the circle
    assert any(c["sunrise"]["ok"][0] < -1e6 for c in polar if "ok" in c["sunrise"])   # the legacy garbage clock
    lm = [c["lunar_month"]["ok"] for c in cases if "ok" in c["lunar_month"]] + [e["lm"] for e in ALMANAC["lunar_extra"]]
    assert sum(1 for m in lm if m[1]) >= 4 and sum(1 for m in lm if m[2]) >= 4      # adhika and nija months
    assert any(m[3] for m in lm)                                                      # a kshaya month
    assert any(c["nakshatra"]["ok"][2] < 0 for c in cases if "ok" in c["nakshatra"])  # start from the previous day
    assert sum(1 for c in cases if c["upagraha"] and any(u["tob"][0] < 6 or u["tob"][0] >= 18 for u in c["upagraha"])) >= 20
    assert any("(" in t for c in cases if "ok" in c["durm"] for t in c["durm"]["ok"])   # day-offset suffix


@pytest.mark.parametrize("case", range(len(ALMANAC["cases"])))
def test_almanac_matches_frozen_values(case):
    g = ALMANAC["cases"][case]
    jd, lat, lon, tz = g["birth"]
    place = ephem.Place("x", lat, lon, tz)
    ephem.apply_frame(FRAMES[g["frame"]])
    sr = g["sr_jd"]
    assert _out(lambda: almanac.sunrise(jd, place)) == g["sunrise"]
    assert _out(lambda: almanac.sunset(jd, place)) == g["sunset"]
    assert _out(lambda: almanac.vaara(jd, place)) == g["vaara"]
    assert _out(lambda: almanac.raahu_kaalam(jd, place)) == g["raahu"]
    assert _out(lambda: almanac.yamaganda_kaalam(jd, place)) == g["yama"]
    assert _out(lambda: almanac.gulikai_kaalam(jd, place)) == g["gulikai"]
    assert _out(lambda: almanac.durmuhurtam(jd, place)) == g["durm"]
    assert _out(lambda: almanac.abhijit_muhurta(jd, place)) == g["abhijit"]
    assert _out(lambda: almanac.gauri_choghadiya(jd, place)) == g["chog"]
    assert _out(lambda: almanac.tithi(sr, place)) == g["tithi"]
    assert _out(lambda: almanac.nakshatra(sr, place)) == g["nakshatra"]
    assert _out(lambda: almanac.yogam(sr, place)) == g["yogam"]
    assert _out(lambda: almanac.karana(sr, place)) == g["karana"]
    assert _out(lambda: almanac.tithi(jd, place)) == g["tithi_noon"]
    assert _out(lambda: almanac.lunar_month(sr, place)) == g["lunar_month"]
    assert _out(lambda: almanac.ascendant(jd, place)) == g["asc"]
    y, m, d = g["ymd"]
    dob = type("D", (), {"year": y, "month": m, "day": d})
    for u in g["upagraha"]:
        tob = tuple(u["tob"])
        assert _out(lambda: [almanac.gulika_longitude(dob, tob, place),
                             almanac.maandi_longitude(dob, tob, place)]) == u["res"]


@pytest.mark.parametrize("case", range(len(ALMANAC["lunar_extra"])))
def test_almanac_lunar_month_edge_months_match_frozen_values(case):
    g = ALMANAC["lunar_extra"][case]
    ephem.apply_frame(CalcSettings())
    assert almanac.lunar_month(g["sr"], ephem.Place("x", 28.61, 77.21, 5.5)) == g["lm"]


def test_almanac_clock_strings_match_frozen_to_dms_values():
    for hours, text in ALMANAC["to_dms"]:
        assert almanac.clock_string(hours) == text
