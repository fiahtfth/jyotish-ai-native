"""Fictional accounts and controlled chart data. No external calls."""
from copy import deepcopy
from datetime import date, timedelta
from types import SimpleNamespace as NS

import pytest

from app.astro.engine import BirthInput, engine
from app.chat import language, maha_checks, maha_periods, orchestrator
from app.config import settings
from app.llm import decider, providers
from tests.test_jyotish import (ARJUN, _open_calibrated, _parse_sse, _reset_auth_throttle,  # noqa: F401
                                client, register_and_profile, send)

TODAY = date(2026, 12, 19)
QUERY = "Give me three events from my life to confirm my kundli"


def never(*args, **kwargs):
    pytest.fail("A saved chart check does not require a model or a fresh attempt")


@pytest.fixture
def headers(monkeypatch):
    monkeypatch.setattr(orchestrator, "_today_at", lambda birth: TODAY)
    monkeypatch.setattr(settings, "ENGINE", "pillars")
    h = register_and_profile()
    _open_calibrated(h)
    return h


@pytest.mark.parametrize("text", [
    QUERY, "Tell me 3 major life events to confirm your accuracy", "Give 3 events from my life",
    "Guess three important things that happened to me", "Verify my kundali", "Kundli verification",
    "Can you tell me three past events?", "Mere jeevan ki teen ghatnayein batao",
    "Meri janam kundli check karne ke liye 3 events batao", "Meri life ke 3 events batao",
    "कुंडली की पुष्टि के लिए मेरे जीवन की तीन घटनाएँ बताइए", "मेरी जिंदगी की ३ प्रमुख घटनाएं बताओ",
])
def test_requests(text):
    assert maha_checks.requested(text)


@pytest.mark.parametrize("text", [
    "I want to give you 3 past events to correct my birth time", "Share life events",
    "Give me 3 events in my future", "Will three major past events repeat?",
    "When did I get married?", "What are the next three events in my life?",
    "When will my Rahu Mahadasha start?", "Tell me 3 events in my previous life",
    "Three events in my son's life", "Which three events do you remember from my life?",
    "Who was I in my past life?", "I moved in 2018", "Describe two past events",
    "What happened during my Jupiter Mahadasha?", "मेरे भविष्य की तीन घटनाएँ बताओ",
    "Tell me three past accidents or losses in my life", "What field did I study?",
    "Give me three things to improve my life", "Which 3 events in my life are going to happen?",
    "Tell me 3 events to come in my life", "Meri life ke agle 3 events batao",
    "मेरे बेटे के जीवन की तीन घटनाएं बताओ",
])
def test_other_questions_keep_their_route(text):
    assert not maha_checks.requested(text)


def _birth(y=1990, m=5, d=15, h=6, minute=15, precision="exact"):
    return BirthInput("Example", y, m, d, h, minute, 0, 13.0827, 80.2707, 5.5,
                      "Chennai", birth_time_precision=precision)


def test_only_genuine_elapsed_changes_are_boundaries():
    rows = [dict(lords=[a, b], start=s, end=e) for a, b, s, e in [
        ("Mars", "Sun", "2008-01-01", "2009-01-01"),
        ("Mars", "Moon", "2009-01-01", "2010-01-01"),
        ("Rahu", "Rahu", "2010-01-01", "2028-01-01"),
        ("Jupiter", "Jupiter", "2028-01-01", "2030-01-01"),
    ]]
    assert maha_periods.changes(rows, date(2000, 1, 1), TODAY) == [(date(2010, 1, 1), "Mars", "Rahu")]
    assert not maha_periods.changes(rows, date(2011, 1, 1), TODAY)
    rows[2]["start"] = "2011-01-01"
    assert not maha_periods.changes(rows, date(2000, 1, 1), TODAY)


def test_older_and_recent_changes_before_secondary_periods():
    b = _birth(1979, 11, 14, 22, 10)
    facts = engine.compute(b)
    before = deepcopy(facts["vimshottari"])
    rows = maha_periods.select(facts, b, date(1995, 11, 14), TODAY - timedelta(days=1))
    assert facts["vimshottari"] == before
    assert len(rows) == len({r["domain"] for r in rows}) == 3
    assert {r["change"]["date"][:4] for r in rows[:2]} == {"2001", "2019"}
    for i, row in enumerate(rows):
        a, z = date.fromisoformat(row["start"]), date.fromisoformat(row["end"])
        assert a < z < TODAY
        assert not any(r["start"][:7] <= row["end"][:7] and row["start"][:7] <= r["end"][:7]
                       for r in rows[i+1:])
        if change := row.get("change"):
            day = date.fromisoformat(change["date"])
            assert language._shift_months(day, -6) <= a < z <= language._shift_months(day, 6)
            assert (z < day and row["maha"] == change["from"] or
                    a >= day and row["maha"] == change["to"])


def test_stream_is_past_only_repeatable_and_individually_rateable(headers, monkeypatch):
    monkeypatch.setattr(providers, "generate", never)
    monkeypatch.setattr(decider, "route_turn", never)
    answer = _parse_sse(client.post("/api/chat/stream", headers=headers, json={"text": QUERY}))[-1]["messages"][-1]
    rows = answer["meta"]["past_checks"]
    assert len(rows) == 3 and answer["meta"]["past_independent"]
    assert rows[0]["change"] == dict(date="2012-12-01", **{"from": "Mars", "to": "Rahu"})
    assert "(Mars → Rahu)" in answer["content"] and "Other possible periods" in answer["content"]
    assert [r["label"].split(" · ")[0] for r in rows] == [
        "Second half of 2012", "First half of 2013", "Second half of 2008"]
    assert "Dec 2012" not in answer["content"] and " – " not in answer["content"]
    assert rows[0]["display_period"] == {"year": 2012, "half": 2}
    assert rows[0]["start"] == "2012-07-31" and rows[0]["end"] == "2012-09-03"
    assert not rows[-1].get("change") and all(r["label"] in answer["content"] for r in rows)
    assert "2012-12-01" not in answer["content"] and "%" not in answer["content"]
    assert client.get("/api/predictions", headers=headers).json()["predictions"] == []
    assert client.post(f"/api/messages/{answer['id']}/past-checks", headers=headers,
                       json=["miss"]*len(rows)).status_code == 200
    monkeypatch.setattr(maha_periods, "select", never)
    assert send("None of them match", headers)[-1]["meta"]["past_check_miss"]
    replay = send("Kundli verification", headers)[-1]
    assert replay["content"] == answer["content"] and replay["meta"]["service_free"]
    assert replay["meta"]["repeated_check"] == answer["id"]
    hindi = send("मेरे जीवन की तीन घटनाएं बताओ", headers)[-1]
    assert "(मंगल → राहु)" in hindi["content"] and hindi["meta"]["repeated_check"] == answer["id"]
    assert "2012 की दूसरी छमाही" in hindi["content"] and "2013 की पहली छमाही" in hindi["content"]
    roman = send("Meri life ke teen events batao", headers)[-1]
    assert "Mahadasha badalne" in roman["content"] and roman["meta"]["service_free"]
    assert "2012 ka second half" in roman["content"] and "2013 ka first half" in roman["content"]
    assert send("Which month?", headers)[-1]["meta"]["service_free"]
    assert "exact date" in send("When exactly?", headers)[-1]["content"]


def test_no_transition_fallback_and_narrow_requests(headers):
    none = send("Give me three past events only near a Mahadasha change in 2024", headers)[-1]
    assert none["meta"]["past_checks"] == [] and none["meta"]["service_free"]
    ordinary = send("Tell me 3 past events from 2020 to 2024", headers)[-1]
    assert "other periods" in ordinary["content"]
    assert all("2020" <= r["start"] < r["end"] <= "2024-12-31" and not r.get("change")
               for r in ordinary["meta"]["past_checks"])
    restricted = send("Tell me three past events only around Mahadasha changes", headers)[-1]
    assert 0 < len(restricted["meta"]["past_checks"]) < 3
    assert all(r.get("change") for r in restricted["meta"]["past_checks"])
    for year in ("1980", "2029"):
        out = send(f"Tell me three past events in {year}", headers)[-1]
        assert not out["meta"]["past_checks"] and out["meta"]["service_free"]


def test_unknown_and_approximate_time(headers):
    info = dict(ARJUN, year=1998, month=3, day=16, hour=0, minute=43)
    for precision in ("approximate", "unknown"):
        assert client.put("/api/profile", headers=headers,
                          json=dict(info, birth_time_precision=precision)).is_success
        _open_calibrated(headers)
        answer = send(QUERY, headers)[-1]
        if precision == "unknown":
            assert "recorded birth time" in answer["content"] and answer["meta"]["service_free"]
        else:
            assert "approximate" in answer["content"] and "Dec" not in answer["content"]
            assert answer["meta"]["past_checks"] and all("pratyantar" not in r for r in answer["meta"]["past_checks"])
            assert "half" not in answer["content"] and " – " not in answer["content"]
            for row in answer["meta"]["past_checks"]:
                assert row["label"].split(" · ")[0] == str(row["display_period"]["year"])


@pytest.mark.parametrize("minor,other", [(True, False), (False, True)])
def test_no_reading_for_child_or_proxy(minor, other):
    turn = NS(t=QUERY.lower(), say=lambda *x: x[0], p=NS(birth_time_precision="exact"),
              o=NS(is_minor=lambda p: minor, _is_other=lambda p: other, birth_input=never),
              reply=lambda text, **kwargs: kwargs)
    assert maha_checks.handle(turn, {}) == {"free": True}


def test_incomplete_chart_does_not_invent_a_change_or_a_period():
    b = _birth()
    assert maha_periods.select({}, b, date(2006, 5, 15), TODAY) == []
    facts = deepcopy(engine.compute(b))
    for ad in facts["vimshottari"]["periods"]:
        ad.pop("start_jd")
    assert maha_periods.select(facts, b, date(2006, 5, 15), TODAY) == []


def test_same_calendar_date_without_contiguous_times_is_not_a_change():
    left = dict(lords=["Mars", "Moon"], end="2010-01-01", end_jd=2455197.7)
    right = dict(lords=["Rahu", "Rahu"], start="2010-01-01", start_jd=2455197.9)
    assert not maha_periods.changes([left, right], date(2000, 1, 1), TODAY)


@pytest.mark.parametrize("start,end,approximate,expected", [
    ("2012-01-01", "2012-06-30", False, "First half of 2012"),
    ("2012-07-01", "2012-12-31", False, "Second half of 2012"),
    ("2012-02-01", "2012-02-29", False, "First half of 2012"),
    ("2012-06-30", "2012-07-01", False, "2012"),
    ("2012-11-01", "2013-01-04", False, "2012"),
    ("2012-12-20", "2013-03-10", False, "2013"),
    ("2012-12-01", "2013-01-31", False, "2012"),
    ("2012-03-02", "2012-04-22", True, "2012"),
    ("2012-08-12", "2014-12-02", True, "2013"),
])
def test_legacy_periods_replay_as_one_half_or_year_without_mutation(start, end, approximate, expected):
    row = dict(domain="career", start=start, end=end, label="Legacy month range",
               change={"date": "2012-12-01", "from": "Mars", "to": "Rahu"})
    original = deepcopy(row)
    reply = maha_checks._reply([row], approximate, lambda en, hi, roman: en, False)
    assert f"1. {expected} · starting a different role at work (Mars → Rahu)" in reply
    assert "Legacy" not in reply and "Dec 2012" not in reply
    assert row == original
