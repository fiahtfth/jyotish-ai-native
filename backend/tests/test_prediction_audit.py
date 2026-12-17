"""Release regressions using only fictional profiles, the local test DB and a controlled writer."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace as NS
import json

import pytest

from app import geo
from app.astro import (book_library, career_events, constants as K, offer_trial,
                       palm_library, precision, prediction, preregistration as pr)
from app.chat import concurrence, language, orchestrator as chat, pillar_timing
from app.config import settings
from app.db import BirthProfile, SessionLocal
from app.llm import decider, providers
from tests.test_jyotish import (ARJUN, _open_calibrated, _reset_auth_throttle,  # noqa: F401
                                client, register_and_profile, send)

YEAR = (date(2027, 1, 1), date(2027, 12, 31))
TODAY = date(2026, 12, 18)
OFFER = "Will I get a job offer in 2027?"
COMBINED = OFFER + " Consider my kundli, palm and numerology."


def controlled(monkeypatch):
    monkeypatch.setitem(ARJUN, "day", 10)
    monkeypatch.setattr(settings, "ENGINE", "pillars")
    monkeypatch.setattr(settings, "CONVERGENCE_V2", False)
    monkeypatch.setattr(chat, "_today_at", lambda b: TODAY)
    h = register_and_profile()
    _open_calibrated(h)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers, "_classify", lambda *a, **k: "")
    monkeypatch.setattr(decider, "route_turn", lambda *a, **k: decider.TurnRoute(
        topic="career", event="job_offer", window=YEAR, tense="future"))
    return h


def test_locked_reply_revisions_and_debits(monkeypatch):
    h = controlled(monkeypatch)
    proposals = iter(["terms", "A written offer is likely in March 2027.",
                      "You will never find a job.", "approval\nSuccess before Christmas."])
    monkeypatch.setattr(providers, "generate", lambda *a, **k: (next(proposals), "gemini"))
    ids = set()
    for i, q in enumerate([OFFER, COMBINED, COMBINED, OFFER + " Please provide a detailed reading."]):
        m = send(q, h)[-1]
        receipt = m["meta"]["forecast_receipt"]
        assert receipt["charged"] is (i == 0)
        assert receipt["reply_hash"] == pr.sha256(m["content"])
        assert receipt["verification"] == ("accepted" if i == 0 else "fallback")
        assert m["meta"]["analysis"]["decision"]["disposition"] == "abstain"
        assert all(word not in m["content"] for word in ("March", "never", "Christmas", "approval\n"))
        if q == COMBINED:
            assert "Mulank 1" in m["content"] and "Personal year 8" in m["content"]
            assert not receipt["sources"]["palm"] and receipt["sources"]["rendered"]["numbers"]
        ids.add(receipt["registration"])
    assert None not in ids and len(ids) == 1
    assert len(client.get("/api/predictions", headers=h).json()["predictions"]) == 1
    followup = send("What are the odds?", h)[-1]["meta"]["forecast_receipt"]
    assert followup["registration"] in ids and followup["charged"] is False


def test_registered_evidence_sent_and_rendered(monkeypatch):
    h = controlled(monkeypatch)
    pid = client.get("/api/auth/me", headers=h).json()["active_profile_id"]
    with SessionLocal() as db:
        db.get(BirthProfile, pid).palm_analysis = json.dumps(record("right"))
        db.commit()
    def write(*a, **k):
        assert k.get("palm_context") and k.get("number_context") and "terms" in k["system_suffix"]
        return "terms", "gemini"
    monkeypatch.setattr(providers, "generate", write)
    m = send(COMBINED, h)[-1]
    trace = m["meta"]["forecast_receipt"]["sources"]
    for source in ("numbers", "palm"):
        assert all(trace[key][source] for key in ("supplied", "verified", "rendered"))
    assert trace["writer_detail_retained"] and "palm.fate_line" in trace["verified_refs"]


@pytest.mark.parametrize("text", [
    "Before Diwali, the job is yours.", "You get the offer by Christmas.", "Your chances are 95 percent.",
    "आपको मार्च में प्रस्ताव मिलेगा।", "March mein pakka offer hai.", "No hope remains.",
    "Your life line is deep.", "The lines look good. Your palm confirms it.",
    "Personal year 9 and Mulank nine.", "The offer arrives by the festival of lights.",
    "terms — and it happens tomorrow.", "terms\nSKIP", "Your fate line also agrees.",
])
def test_selection_never_admits_fresh_claims(text):
    analysis = {"decision": {"disposition": "abstain", "event": {"event_type": "job_offer"}}}
    choices = pillar_timing.detail_options(analysis, COMBINED)
    assert not pillar_timing.select_detail(text, choices)
    assert pillar_timing.select_detail("terms", choices) == choices["terms"]


def test_context_and_deadlines():
    q = "My final interview is scheduled for January 12, 2027. Will I get a job offer in 2027?"
    assert language.resolve_window(language.target_question(q), TODAY)[0] == YEAR
    assert career_events.reported_stage("job_offer", [q]) == "interviewing"
    assert career_events.reported_stage("job_change", ["I already received a written offer."]) == "offer_received"
    for q, event in [("My wife was promoted. Will I get an offer?", "job_offer"),
                     ("I already received a written offer. When do I join?", "job_change")]:
        assert prediction.event_spec(language.target_question(q), "career")["event_type"] == event
    for word, last in (("before", 30), ("by", 31)):
        q = f"Will I receive an offer {word} 31 March 2027?"
        assert language.resolve_window(q, TODAY)[0] == (TODAY + timedelta(days=1), date(2027, 3, last))
    assert not prediction.event_spec("Will my marriage improve?", "relationship")


@pytest.mark.parametrize("zone", ["Asia/Kolkata", "Australia/Sydney"])
def test_ninety_whole_future_dates(zone):
    local = geo.forecast_day(datetime(2026, 12, 17, 19, 30), {"zone": zone})
    for duration in ("in the next 90 days", "90 days", "अगले 90 दिनों में", "agle 90 din mein"):
        lo, hi = language.resolve_window(duration, local)[0]
        assert local == TODAY and lo == local+timedelta(days=1) and hi == local+timedelta(days=90)


def record(hand):
    obs = dict(feature="straight central line", views=["full"], visibility="clear",
               polarity="positive", confidence="high", agreement="single")
    return dict(hand=hand, observations={"fate_line": obs}, sections={"fate_line": "Independent initiative."})


def test_palm_comparison_requires_each_requested_view_and_hand():
    p = NS(year=1990, month=5, day=10, palm_enabled=True)
    left, right = record("left"), record("right")
    def agreement(r):
        p.palm_analysis = json.dumps(r)
        result = concurrence.for_profile(p, {}, "career", hand="both")
        return bool(result.agreement)
    assert not agreement(right)
    right["other_hand"] = left
    assert agreement(right)
    left["observations"]["fate_line"]["views"] = ["full", "full"]
    assert not agreement(right)
    assert not palm_library.evidence_record(p, {"sections": {"head_line": "A clear head line."}})
    for text in ("You rarely show practical planning.", "Planning skills are hard for you."):
        assert not palm_library.approved({"head_line": text})


def test_conditional_book_rules_and_foreign_anecdotes():
    planets = [K.PLANET_NAMES[n] for n in K.DEBILITATION]
    pid = next(iter(K.DEBILITATION))
    data = {"planets": {planets[0]: {"sign": K.DEBILITATION[pid][0]}},
            "vargas": {"D9": {planets[1]: {"sign": K.EXALTATION[pid][0]}}}}
    def excerpt(text, event="promotion"):
        return book_library._excerpt(text, "micro_timing", event, (event,),
            book_library.normalise(text), "", book_library.chart_conditions(data))
    rule = "Promotion under transit if a debilitated planet is placed in exalted navamsa."
    unrelated = "An examination of the Matrubhava as per the system of Jaimini."
    assert not book_library._excerpt(unrelated, "jaimini", "exam_pass", ("examination",),
                                     book_library.normalise(unrelated), "jaimini", {})
    assert not excerpt(rule)
    data["vargas"]["D9"][planets[0]] = {"sign": K.EXALTATION[pid][0]}
    assert planets[0] in excerpt(rule) and not excerpt(rule, "exam")
    a = {"decision": {"event": {"event_type": "promotion"}, "disposition": "abstain"},
         "book_conditions": book_library.chart_conditions(data)}
    assert "recognition" not in pillar_timing.detail_options(a, "Will I get promoted?")
    options = pillar_timing.detail_options(a, "Will I get promoted?", references=[{"rule": "d1_d9_recognition"}])
    assert planets[0] in options["recognition"]
    for text in ("Glossary of transit exam terms.", "Transit for exam. Death of parent.",
                 "His transit led to exam success.", "Transit occurred. Exam results."):
        assert not excerpt(text, "exam")


def test_fast_only_or_slow_only_days_cannot_trigger_even_on_a_shifted_start(monkeypatch):
    from tests.test_jyotish import make_facts
    b, facts = make_facts()
    facts["sarvastakavarga"] = [30]*12
    facts["binnashtakavarga"] = [[6]*12]*8
    monkeypatch.setattr(precision, "_kakshya_charged", lambda *a: True)
    def positions(day, *args):
        index = (date(*day)-TODAY).days
        return {name: {"sign": 1, "degree": 2} for name in (
            ("Sun", "Mars") if index == 0 else ("Jupiter", "Saturn") if index == 1 else ("Saturn", "Mars"))}
    monkeypatch.setattr(precision.engine, "transit_positions", positions)
    for offset in (0, 1):
        days = precision._contact_days(facts, b, {1}, TODAY+timedelta(days=offset), TODAY+timedelta(days=2), True)
        assert len(days) == 1 and days[0]["date"] == TODAY+timedelta(days=2)
        assert days[0]["fast"] == ["Mars"] and days[0]["slow"] == ["Saturn"]


def test_window_cap_uses_actual_middle_peak_without_bridging_gaps():
    days = [dict(date=TODAY+timedelta(days=i), score=3, slow=["Saturn"], fast=["Mars"], reasons=[])
            for i in range(60) if i != 32]
    runs = list(precision._runs(days))
    assert [len(r) for r in runs] == [28, 4, 27]
    for run in runs:
        peak = precision._cluster(run)
        assert peak["peak_date"] == run[len(run)//2]["date"] and peak["slow"] and peak["fast"]


def test_constant_method_and_full_horizon_add_no_information():
    rows = [dict(owner=str(i), methods={"core": dict(signal=True, days=[0,89])}, precision="exact",
                 stage="interviewing" if i < 20 else "applying", actual=int(i < 16),
                 day=47 if i < 16 else None, scheduled=None, start="2027-01-01") for i in range(100)]
    p = offer_trial.probabilities(rows, rows[0])
    assert p["stage"] == p["stage+core"] == p["shuffled+core"]
    assert offer_trial.timing(rows, "core")["timing_lift"] == 0


def test_overlapping_revisions_count_once():
    seen = prediction.Opportunities()
    for i in range(3):
        row = dict(profile_id=1, protocol="trial", event_type="offer", success_criteria="written",
                   window_start=date(2027, 1, i+1), window_end=date(2027, 2, 12))
        assert seen.accept(row) is (i == 0)
    assert seen.accept(dict(row, profile_id=2))
    assert seen.accept(dict(row, window_start=date(2027, 2, 13), window_end=date(2027, 3, 8)))
