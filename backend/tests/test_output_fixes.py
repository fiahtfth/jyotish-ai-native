"""One pinned example per 2026-12 output fix: the legacy (PyJHora) value with its switch in app/astro/legacy.py
on, and the corrected value with it off (the default). Hand checks are in each docstring."""
import hashlib
import json

import pytest

from app.astro import engine, ephem, legacy, shadbala
from app.astro.settings import CalcSettings

ephem.configure()


@pytest.fixture(autouse=True)
def _frame():
    ephem.apply_frame(CalcSettings())


def _on(monkeypatch, *names):
    for n in names:
        monkeypatch.setattr(legacy, n, True)


def _lord(row):
    return next(i for i, v in enumerate(row) if v)


# ------------------------------------------------------------------ output version

def test_output_version_is_in_the_fingerprint_and_the_pyjhora_key_stays(monkeypatch):
    s = {"year": 1990, "month": 5, "day": 5, "hour": 10, "minute": 30, "second": 0,
         "lat": 28.6, "lon": 77.2, "tz_offset": 5.5}
    base = {"pyjhora": engine.PYJHORA_VERSION, "pyswisseph": engine.swe.version,
            "calc_settings": engine.DEFAULT_SETTINGS.fingerprint_dict(),
            "houses": "whole-sign (sripati bhava for cusps)", "vargas": engine.divisions.VERSION,
            "dasha": "vimshottari-v2, exact moon-star arc, UT for fixed years", "birth_time_precision": "exact",
            "birth": [s[k] for k in ("year", "month", "day", "hour", "minute", "second", "lat", "lon", "tz_offset")]}
    before = hashlib.sha256(json.dumps(base, sort_keys=True).encode()).hexdigest()[:16]   # the pre-2026-12 hash
    assert engine.OUTPUT_VERSION == "2026-12-native-1"
    assert engine.fingerprint(s) != before
    base["output"] = engine.OUTPUT_VERSION
    assert engine.fingerprint(s) == hashlib.sha256(json.dumps(base, sort_keys=True).encode()).hexdigest()[:16]
    monkeypatch.setattr(engine, "OUTPUT_VERSION", "other")
    assert engine.fingerprint(s) != hashlib.sha256(json.dumps(base, sort_keys=True).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ A1 hora

def test_a1_hora_follows_the_sunrise_weekday(monkeypatch):
    """Delhi, Sunday 2000-01-02 (sunrise 7.30): half an hour after sunrise the Sun rules the hour; at 18:00
    (10 whole hours after sunrise: Sun, Venus, Mercury, Moon, Saturn, Jupiter, Mars, Sun, Venus, Mercury,
    Moon) the Moon does. The legacy noon-flipping weekday gave Jupiter and Mercury."""
    place = ephem.Place("x", 28.6, 77.2, 5.5)
    morning = ephem.julian_day(2000, 1, 2) + 7.8 / 24
    evening = ephem.julian_day(2000, 1, 2) + 18 / 24
    assert (_lord(shadbala.hora(morning, place)), _lord(shadbala.hora(evening, place))) == (0, 1)
    _on(monkeypatch, "A1_HORA")
    assert (_lord(shadbala.hora(morning, place)), _lord(shadbala.hora(evening, place))) == (4, 3)


# ------------------------------------------------------------------ A2 midnight

def test_a2_midnight_is_twelve_hours_after_the_midpoint(monkeypatch):
    """Kolkata, 2000-03-01: midpoint of the previous sunset and this sunrise is 11.81 h, midnight 23.81 h."""
    place = ephem.Place("kolkata", 22.57, 88.36, 5.5)
    jd = ephem.julian_day(2000, 3, 1, 12)
    assert ephem.midnight_hours(jd, place) == pytest.approx(23.81, abs=0.01)
    assert ephem.midnight_hours(jd, place, True) == pytest.approx(0.19, abs=0.01)
    # Nathonnata at noon: 11.81 h from midnight -> 5 x 11.81 = 59.07 for the Sun (legacy 60.93, above the
    # 60 maximum) and 0.93 for the Moon (legacy -0.93)
    got = shadbala.nathonnatha(jd, place)
    assert (got[0], got[1]) == (59.07, 0.93)
    _on(monkeypatch, "A2_MIDNIGHT")
    got = shadbala.nathonnatha(jd, place)
    assert (got[0], got[1]) == (60.93, -0.93)


# ------------------------------------------------------------------ A3 yuddha

def _war_chart(mars, saturn):
    planets = {0: (0, 0.0), 1: (6, 0.0), 2: mars, 3: (8, 0.0), 4: (9, 0.0), 5: (10, 0.0), 6: saturn}
    parts = [0, 0, 100, 0, 0, 0, 160]            # Saturn the stronger of the pair
    return planets, parts


def test_a3_yuddha_needs_one_degree_and_the_stronger_wins(monkeypatch):
    """Mars 10 deg Cancer, Saturn 0.5 deg further: at war; strength difference 60 over the disc difference
    |9.4 - 158| = 148.6 gives 0.40 to the stronger Saturn and -0.40 to Mars (legacy: to the lower longitude,
    Mars). At 3 degrees apart there is no war (legacy: the nearest pair is always at war)."""
    close = _war_chart((3, 10.0), (3, 10.5))
    far = _war_chart((3, 10.0), (3, 13.0))
    got = shadbala.yuddha(*close)
    assert (got[2], got[6]) == (-0.4, 0.4) and not any(got[p] for p in (0, 1, 3, 4, 5))
    assert shadbala.yuddha(*far) == [0] * 7
    wrap = _war_chart((11, 29.8), (0, 0.3))                 # 0.5 deg apart across 360
    assert (shadbala.yuddha(*wrap)[2], shadbala.yuddha(*wrap)[6]) == (-0.4, 0.4)
    _on(monkeypatch, "A3_YUDDHA")
    got = shadbala.yuddha(*close)
    assert (got[2], got[6]) == (0.4, -0.4)
    assert shadbala.yuddha(*far)[2] == 0.4
    assert shadbala.yuddha(*wrap)[6] != 0.4                  # legacy has no wrap round 360


# ------------------------------------------------------------------ A4 Mercury tie-break

def test_a4_lagna_does_not_decide_mercury(monkeypatch):
    """Mercury with Jupiter (benefic) and Mars (malefic) in the sign: the nearer of the planets decides.
    A Lagna between Mercury and Jupiter is not a candidate any more (legacy: it made Mercury malefic)."""
    planets = {0: (8, 0.0), 1: (8, 1.0), 2: (2, 25.0), 3: (2, 10.0), 4: (2, 10.5), 5: (10, 0.0), 6: (9, 0.0)}
    lagna = (2, 10.2)
    assert 3 in shadbala.benefics_and_malefics(planets, lagna)[0]
    _on(monkeypatch, "A4_MERCURY_LAGNA")
    assert 3 in shadbala.benefics_and_malefics(planets, lagna)[1]


# ------------------------------------------------------------------ A5 dig / A6 paksha

def test_a5_dig_folds_the_arc(monkeypatch):
    """Sun 270 deg from the 4th cusp: 270 -> 90 -> 30 virupas (legacy 90)."""
    planets = {p: (0, 0.0) for p in range(7)}
    planets[0] = (9, 0.0)
    cusps = [0.0] * 12
    assert shadbala.dig(planets, cusps)[0] == 30.0
    _on(monkeypatch, "A5_DIG")
    assert shadbala.dig(planets, cusps)[0] == 90.0


def test_a6_paksha_folds_the_arc(monkeypatch):
    """Moon 270 deg ahead of the Sun (waning): arc 90 -> 30 virupas for a benefic (Jupiter), 30 for the
    malefic Sun (60 - 30), 60 for the Moon (legacy 90, 30 and 60 - 90 = -30 doubled to -60)."""
    planets = {p: (0, 0.0) for p in range(7)}
    planets[1] = (9, 0.0)
    got = shadbala.paksha(planets)
    assert (got[4], got[0], got[1]) == (30.0, 30.0, 60.0)
    _on(monkeypatch, "A6_PAKSHA")
    got = shadbala.paksha(planets)
    assert (got[4], got[0], got[1]) == (90.0, -30.0, -60.0)


# ------------------------------------------------------------------ A7 leap days before the base year

def test_a7_ahargana_counts_leap_days_before_the_base_year(monkeypatch):
    """31 Dec 1899 is 52 years before the 1951 base: 12 leap days (1904..1948; 1900 is not leap), so
    174 - (52 x 365 + 12) = -18818 (legacy -18806). The Vara lord (base 1827) of an 1800 birth is then the
    Vedic weekday's ruler (legacy: wrong for every date shown)."""
    assert shadbala._days_since(1899, 1951, 174) == -18818
    place = ephem.Place("x", 28.6, 77.2, 5.5)
    days = [ephem.julian_day(1800, m, d, 14) for m, d in ((1, 10), (3, 5), (6, 15), (9, 20), (12, 3))]
    assert [_lord(shadbala.abda_masa_vara(jd, place)[2]) for jd in days] == [ephem.weekday(jd, place) for jd in days]
    _on(monkeypatch, "A7_LEAP_DAYS")
    assert shadbala._days_since(1899, 1951, 174) == -18806
    assert [_lord(shadbala.abda_masa_vara(jd, place)[2]) for jd in days] != [ephem.weekday(jd, place) for jd in days]


# ------------------------------------------------------------------ A8 co-lord Rule 2

def test_a8_rule_2_counts_actual_positions_once(monkeypatch):
    """Scorpio's lords Mars (Gemini) and Ketu (Virgo) tie on conjunctions; Rule 2 counts Mercury, Jupiter
    and the dispositor (once each) in or aspecting the lord's sign. Mercury is Virgo's lord and sits in
    Cancer: Mars wins now; the legacy reading (dispositor number against sign number, Mercury counted
    twice) gave Ketu."""
    from app.astro import vimshopaka
    chart = {"L": (8, 13.04), 0: (9, 28.19), 1: (10, 19.35), 2: (10, 17.61), 3: (3, 0.71), 4: (11, 12.4),
             5: (6, 27.46), 6: (6, 0.45), 7: (2, 26.75), 8: (8, 26.75)}
    assert vimshopaka.stronger_colord(chart, 7) == 2
    _on(monkeypatch, "LEGACY_RULE2_DISPOSITOR")
    assert vimshopaka.stronger_colord(chart, 7) == 8
    assert vimshopaka.LEGACY_RULE2_DISPOSITOR is True            # the alias reads the switch


def test_a8_old_5a_chart_is_decisive_only_under_legacy_rule_2(monkeypatch):
    """The synthetic chart that used to be case 12 of narayana_synthetic_golden.json: for Scorpio the
    longer-Narayana-period rule (5a) changes the co-lord under legacy Rule 2, and makes no difference with
    the corrected Rule 2."""
    from app.astro import narayana, vimshopaka
    chart = {"L": (7, 11.6559), 0: (10, 8.7269), 1: (4, 4.3629), 2: (10, 29.7382), 3: (7, 26.2083),
             4: (8, 21.6957), 5: (1, 29.4942), 6: (4, 6.1233), 7: (7, 24.0806), 8: (1, 20.31)}

    def pair():
        return (vimshopaka.stronger_colord(chart, 7, None, lambda s: narayana.dhasa_duration(chart, s)),
                vimshopaka.stronger_colord(chart, 7, None, None))
    with_5a, without = pair()
    assert with_5a == without
    _on(monkeypatch, "LEGACY_RULE2_DISPOSITOR")
    with_5a, without = pair()
    assert with_5a != without


# ------------------------------------------------------------------ A9 last Narayana period

def test_a9_last_narayana_period_ends_on_the_charts_clock(monkeypatch):
    """The last Mahadasha ends at (its start shifted by its years on the chart's clock): checked for a
    linear (savana_360) and a non-linear (true_sidereal) clock against that value derived independently
    from the progression, and through the engine's date. Legacy: 365.2425-day years."""
    import swisseph as swe
    from app.astro import dasha_years, narayana, tajaka
    from app.astro.engine import BirthInput
    from app.astro.engine import engine as eng
    for mode, legacy_end in (("savana_360", "2132-04-22"), ("true_sidereal", None)):
        cs = CalcSettings(dasha_year=mode)
        b = BirthInput("x", 1990, 5, 15, 6, 15, 0, 13.0827, 80.2707, 5.5, "Chennai", settings=cs)
        place = ephem.Place("x", b.lat, b.lon, b.tz_offset)
        ephem.apply_frame(cs)
        jd = ephem.jd_local(b)
        clock = dasha_years.dasha_clock(cs, place)
        off = place.timezone / 24
        shift = ((lambda ref, y: ref + y * clock) if isinstance(clock, float)
                 else (lambda ref, y: clock(ref - off, y) + off))
        year_days = dasha_years.dasha_year_days(cs, jd, place)
        chart = tajaka.chart_at(jd, place)
        rows, last_end = narayana.periods_with_end(chart, jd, year_days, shift)
        _seed, progression = narayana.mahadasha_progression(dict(chart))
        years = max(12.0 - float(narayana.dhasa_duration(dict(chart), progression[-1])), 0.0)
        y, m, d, h = rows[-12][1]
        assert last_end == pytest.approx(shift(swe.julday(y, m, d, h), years), abs=1e-6)
        end_iso = "%04d-%02d-%02d" % ephem.jd_to_ymdh(last_end)[:3]
        try:
            eng._cache.clear()
            assert eng.compute(b)["narayana"]["periods"][-1]["end"] == end_iso
            _on(monkeypatch, "A9_NARAYANA_END")
            eng._cache.clear()
            old = eng.compute(b)["narayana"]["periods"][-1]["end"]
            assert old != end_iso and (legacy_end is None or old == legacy_end)
        finally:
            eng._cache.clear()
            monkeypatch.setattr(legacy, "A9_NARAYANA_END", False)
        if legacy_end:
            assert end_iso == "2132-04-20"


# ------------------------------------------------------------------ A10 solar return

def test_a10_solar_return_is_exact_and_never_a_year_late(monkeypatch):
    """Born 1 January 1990 06:00 on the equator: the first return is 365 days later and the Sun is back on
    its natal longitude to 1e-6 degree; the day-step search came a whole year late (730.5 days)."""
    from app.astro import tajaka
    import swisseph as swe
    place = ephem.Place("x", 0.0, 0.0, 0.0)
    jd = ephem.julian_day(1990, 1, 1, 6)
    ret = tajaka.next_solar_date(jd, place, 2)
    assert abs(ret - jd - 365.256) < 0.1
    natal = ephem.sidereal_longitude(jd, swe.SUN)
    assert abs((ephem.sidereal_longitude(ret, swe.SUN) - natal + 180) % 360 - 180) < 1e-6
    _on(monkeypatch, "A10_SOLAR_RETURN")
    assert tajaka.next_solar_date(jd, place, 2) - jd == pytest.approx(730.51, abs=0.05)


# ------------------------------------------------------------------ A11 pancha vargeeya bala

def test_a11_pancha_vargeeya_scores_drekkana_and_navamsa(monkeypatch):
    """Every planet at 0 Aries: the Sun is in an exalted Aries Drekkana (10) and Navamsa (5), so +15 / 4 =
    3.75 where the legacy sum added its number 0; the Moon is neutral in both (0) where legacy added 1 + 1,
    so -0.5."""
    from app.astro import tajaka
    chart = [["L", (0, 0.0)]] + [[p, (0, 0.0)] for p in range(9)]
    new = tajaka.pancha_vargeeya_bala(chart)
    _on(monkeypatch, "A11_PANCHA_VARGEEYA")
    old = tajaka.pancha_vargeeya_bala(chart)
    assert (round(new[0] - old[0], 2), round(new[1] - old[1], 2)) == (3.75, -0.5)


# ------------------------------------------------------------------ A12 Mudda seed

def test_a12_mudda_seed_is_the_place_in_the_mudda_order(monkeypatch):
    """Moon at 0 Aries (Ashwini, lord Ketu), no completed years: the first Mudda Mahadasha is Ketu's
    (legacy: the planet number 8 indexed the order and gave Venus)."""
    from app.astro import tajaka
    jd = ephem.julian_day(2000, 1, 1)
    shift = lambda ref, years: ref + years * 365.25                  # noqa: E731

    def first_lord():
        return tajaka.mudda_rows(jd, 1, 0.0, 365.25, shift)[0][0][0]
    assert first_lord() == 8
    _on(monkeypatch, "A12_MUDDA_SEED")
    assert first_lord() == 5


# ------------------------------------------------------------------ A13 ithasala aspects

def test_a13_tajika_aspects_are_symmetric_and_skip_the_semi_sextile(monkeypatch):
    """Sun and Moon in one sign aspect each way (legacy: only Sun -> Moon); Sun in Aries and Moon in
    Taurus (2nd house) do not aspect (legacy: a neutral aspect)."""
    from app.astro import tajaka
    same = tajaka.house_planet_list([["L", (5, 0.0)], [0, (0, 1.0)], [1, (0, 2.0)]])
    second = tajaka.house_planet_list([["L", (5, 0.0)], [0, (0, 1.0)], [1, (1, 2.0)]])
    assert tajaka.planets_have_aspects(same, 0, 1) and tajaka.planets_have_aspects(same, 1, 0)
    assert not tajaka.planets_have_aspects(second, 0, 1)
    _on(monkeypatch, "A13_ITHASALA_ASPECTS")
    assert tajaka.planets_have_aspects(same, 0, 1) and not tajaka.planets_have_aspects(same, 1, 0)
    assert tajaka.planets_have_aspects(second, 0, 1)


# ------------------------------------------------------------------ A14 karana

def test_a14_karana_follows_the_elongation(monkeypatch):
    """Tromso (polar day, where the clock hours are meaningless), 1 Jan 1900 sunrise: the elongation is in
    the last 6 degrees of the lunation, karana 60 (legacy 59 from the clock comparison). Delhi, where the
    clock is meaningful, agrees across a run of days and hours."""
    from app.astro import almanac
    polar = ephem.Place("Tromso", 69.65, 18.96, 1.0)
    assert almanac.karana(2415020.9583333335, polar)[0] == 60
    delhi = ephem.Place("Delhi", 28.61, 77.21, 5.5)
    import swisseph as swe
    days = [ephem.julian_day(2025, 1, 1) + d + (h + 0.25) / 24 for d in range(40) for h in range(0, 24, 3)]
    new = [almanac.karana(jd, delhi)[0] for jd in days]
    want = []
    for jd in days:
        ut = jd - delhi.timezone / 24
        want.append(int(((ephem.sidereal_longitude(ut, swe.MOON, delhi)
                          - ephem.sidereal_longitude(ut, swe.SUN, delhi)) % 360) // 6) + 1)
    assert new == want
    _on(monkeypatch, "A14_KARANA")
    assert almanac.karana(2415020.9583333335, polar)[0] == 59
    assert [almanac.karana(jd, delhi)[0] for jd in days] == new
