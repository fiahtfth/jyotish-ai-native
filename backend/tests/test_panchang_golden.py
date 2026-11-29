"""Frozen daily panchang, muhurta day context / step state and muhurta scan (tests/fixtures/panchang_golden.json).

Generated from the code as it stood while PyJHora still computed these values (byte-identical to the
HEAD of the commit before the panchanga port); keeps that equality alive without PyJHora.
"""
import json
import os
from datetime import date

import pytest

from app.astro import ephem, muhurta, panchang
from app.astro.engine import apply, calc_lock
from app.astro.settings import CalcSettings

FRAMES = [CalcSettings(), CalcSettings(center="topocentric", ayanamsa="TRUE_CITRA"),
          CalcSettings(positions="apparent", node="true", ayanamsa="LAHIRI_1940")]
FACTS = {"planets": {"Moon": {"nakshatra": {"index": 5, "name": "Mrigashira"}, "sign": 1}}}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "panchang_golden.json")) as fh:
    G = json.load(fh)


def _j(o):
    return json.loads(json.dumps(o, default=str))


@pytest.mark.parametrize("i", range(len(G["panchang"])))
def test_daily_panchang_and_day_context_match_frozen_values(i):
    g, d = G["panchang"][i], G["day"][i]
    pn, lat, lon, tz = g["place"]
    when = date.fromisoformat(g["date"])
    with calc_lock:
        apply(FRAMES[g["frame"]])
        try:
            got = _j(panchang.daily_panchang(when, ephem.Place(pn, lat, lon, tz), FACTS if g["personal"] else None))
        except Exception as e:
            got = {"err": type(e).__name__}
        assert got == g["out"]
        pl = muhurta.place_for(lat, lon, pn, when)
        try:
            ctx = muhurta._day_context(when, pl)
            steps = [muhurta._step_state(ctx, h) for h in (7.25, 13.0, 25.5)] if ctx["sunrise"] > -100 else None
            ctx["place"] = list(ctx["place"])
            day = {"ctx": ctx, "steps": steps}
        except Exception as e:
            day = {"err": type(e).__name__}
        assert _j(day) == d["out"]


@pytest.mark.parametrize("i", range(len(G["scan"])))
def test_muhurta_scan_matches_frozen_values(i):
    g = G["scan"][i]
    pn, lat, lon = g["place"]
    with calc_lock:
        got = muhurta.scan(g["event"], date(2025, 2, 1), date(2025, 2, 4), lat, lon, pn,
                           native_facts=None, settings=FRAMES[g["frame"]])
    assert _j(got) == g["out"]


def test_panchang_fixture_covers_polar_and_dst_places():
    assert {p["place"][0] for p in G["panchang"]} >= {"Tromso", "Auckland", "NewYork", "Kolkata"}
