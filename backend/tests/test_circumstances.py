"""Desha, Kala and Patra use self reports to interpret a chart, never to score it."""
from contextlib import closing
from copy import deepcopy
from datetime import date
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.astro import book_library as books
from app.chat import circumstances, context, memory, orchestrator as chat, quality, retrospective
from app.config import settings
from app.llm import decider, providers
from tests.test_jyotish import (_open_calibrated, _reset_auth_throttle,  # noqa: F401
                                client, register_and_profile, send)

TODAY = date(2026, 12, 19)
NEXT = (date(2027, 1, 1), date(2027, 12, 31))


def capture(text, relation="self"):
    return memory.capture(text, relation=relation, allow_external=False)


def state(text):
    return circumstances.resolve(reversed(capture(text)))


def person(**kwargs):
    return SimpleNamespace(**dict(dict(year=1990, month=5, day=15, place_name="Chennai",
                                      place_country="India", milestones=[]), **kwargs))


@pytest.mark.parametrize("text", [
    "If I am self-employed, will I do well?", "My sister is self-employed.",
    "If I leave my job and I am self-employed, when will I succeed?",
    "I was self-employed.", "I want to start my own business.",
    "Am I self-employed?", "I am employed at a bank account number 1234567890",
    "अगर मैं अपना काम करता हूँ तो क्या होगा?", "My wife has an offer.",
])
def test_questions_other_people_and_goals_are_not_personal_status(text):
    assert not state(text).note()
    assert not state(text).focus("career")


def test_current_status_is_correctable_and_scoped_to_one_profile():
    assert "password" not in str(capture("I am self-employed and my password is fake"))
    def turn(quote, role="user"):
        entries = [dict(item, fingerprint="one") for item in capture(quote)]
        return SimpleNamespace(role=role, meta_json=json.dumps({memory.KEY: entries}))
    messages = [turn("I have been running my own business for eight years."),
                turn("I am salaried.", "assistant")]
    assert circumstances.resolve(memory.saved(messages, "one")).employment == "independent"
    assert not circumstances.resolve(memory.saved(messages, "two")).employment
    assert not capture("I am self-employed.", relation="daughter")
    messages.append(turn("Actually, I have a salaried job."))
    assert circumstances.resolve(memory.saved(messages, "one")).focus("career") == ("employee",)
    assert state("I have a written offer. I declined the offer.").search == "unknown"
    assert not state("I am not self-employed.").focus("career")
    assert state("I am married. I am divorced.").relationship == "not_married"


def test_residence_is_separate_from_the_birthplace_and_current_in_chat():
    p = person()
    assert "After Class 10" not in context.build(p, TODAY)
    p.residence_name, p.residence_country = "Bengaluru", "India"
    assert "After Class 10" in context.build(p, TODAY)
    now = state("I live in Sydney.")
    note = context.build(p, TODAY, situation=now)
    assert "Sydney" in note and "Chennai" in note
    assert "Perth" in state("I live in Sydney. I now live in Perth.").location
    assert "After Class 10" not in note and "Bengaluru" not in note
    assert not now.focus("career")
    p.residence_name, p.residence_country = "Sydney", "Australia"
    assert "After Class 10" not in context.build(p, TODAY)
    past = context.build(p, TODAY, bounds=(date(2007, 1, 1), date(2007, 12, 31)),
                         situation=state("I am self-employed."))
    assert "age 16–17" in past and "training" in past
    assert "Sydney" not in past and "independent" not in past.split("Never present")[0]
    assert context.life_stage(68) == "older adult"


def test_controlled_rag_tie_break_preserves_the_method_and_input(tmp_path, monkeypatch):
    monkeypatch.setattr(books, "INDEX", tmp_path / "test.db")
    with closing(sqlite3.connect(books.INDEX)) as db:
        db.executescript(books.SCHEMA)
        for page, word in enumerate(("employment", "business")):
            body = f"Career dasha and Saturn bring responsibility in {word}."
            db.execute("INSERT INTO passages VALUES (?, ?, ?, ?)", ("test.pdf", page, body, books.normalise(body)))
        db.commit()
    reading = {"domain": "career", "pillars": {"parashari": "support"},
               "calculation_evidence_ids": ["parashari: Saturn strong in shadbala"]}
    original = deepcopy(reading)
    for role, page in (("I work for myself.", 1), ("I am salaried.", 0)):
        result = books.retrieve(reading, focus=state(role).focus("career"))
        assert [(r["method"], r["pdf_page"]) for r in result] == [("parashari", page)]
    assert books.retrieve(reading, focus=("Sydney",)) == books.retrieve(reading)
    assert not books.retrieve(dict(reading, pillars={}), focus=("employee",))
    assert reading == original


def test_reported_events_cannot_provide_independent_hits(monkeypatch):
    rows = [dict(maha="Moon", antar="Saturn", start="2017-01-01", end="2018-02-01")]
    monkeypatch.setattr(retrospective, "antardasha_table", lambda *_: rows)
    monkeypatch.setattr(retrospective, "lord_links", lambda *args: {
        "links": [10] if args[2] == "career" else [], "varga_links": []})
    assert quality.historical_checks({}, person(), TODAY)
    for disclosure in ("I changed my job in 2017.", "I changed my job."):
        assert not quality.historical_checks({}, person(), TODAY, reported=capture(disclosure))
    assert quality.historical_checks({}, person(), TODAY, reported=capture("I moved in 2017."))
    p = person(milestones=[SimpleNamespace(domain="career", year=2018, month=None, description="Changed role")])
    assert not quality.historical_checks({}, p, TODAY)
    assert "training" in quality.historical_checks({}, person(year=2000), TODAY)[0]["label"]
    assert not quality.historical_checks({}, person(year=2002), TODAY)
    reports = ["I got married in 2019."]
    assert quality.claims_discovery("Your chart shows you got married in 2019.", reports)
    assert not quality.claims_discovery("You told me you married in 2019.", reports)
    assert not quality.claims_discovery("Your chart shows a dasha change in 2019.", reports)


@pytest.fixture
def reader(monkeypatch):
    monkeypatch.setattr(settings, "ENGINE", "pillars")
    monkeypatch.setattr(chat, "_today_at", lambda _: TODAY)
    monkeypatch.setattr(decider, "route_turn", lambda *a, **kw: None)
    calls = []

    def write(messages, **kwargs):
        calls.append(kwargs)
        if kwargs.get("system_suffix"):
            return "SKIP", "gemini"
        return "Consider which responsibilities you would like to take on.", "gemini"

    monkeypatch.setattr(providers, "generate", write)
    h = register_and_profile()
    _open_calibrated(h)
    return h, calls


@pytest.mark.parametrize("question,language,marker", [
    ("I am self-employed, when will I get a promotion?", "en", "bigger clients"),
    ("मैं अपना कारोबार करता हूँ। मुझे 2027 में पदोन्नति कब मिलेगी?", "hi", "ग्राहक"),
    ("Main apna business karta hoon. Mujhe promotion kab milega?", "hinglish", "clients"),
    ("I am married. When will I get married?", "en", "current relationship"),
    ("I cannot leave my home country until 2029. When will I move abroad in 2027?", "en", "2029"),
])
@pytest.mark.parametrize("engine", ["core", "pillars"])
def test_incompatible_event_gets_free_clarification_before_forecast(
        reader, monkeypatch, question, language, marker, engine):
    monkeypatch.setattr(settings, "ENGINE", engine)
    monkeypatch.setattr(chat, "_precision_analysis", lambda *a, **kw: pytest.fail("invalid forecast"))
    monkeypatch.setattr(chat, "_core_card_turn", lambda *a, **kw: pytest.fail("invalid card"))
    h, calls = reader
    res = client.post("/api/chat/send", headers=h, json={"text": question, "language": language})
    assert res.status_code == 200
    msg = res.json()[-1]
    assert marker in msg["content"] and msg["meta"]["service_free"] and msg["meta"]["clarifying"]
    assert not calls
    assert not client.get("/api/predictions", headers=h).json()["predictions"]


@pytest.mark.parametrize("choice,key,stage", [
    ("Joining date", "job_change", "offer_received"), ("Another offer", "job_offer", None)
])
def test_follow_up_is_the_chosen_event_for_the_requested_year(reader, choice, key, stage):
    h, _ = reader
    first = send("I have a written job offer. When will I get a job in 2027?", h)[-1]
    assert first["meta"]["context_choice"] == "job_offer"
    msg = send(choice, h)[-1]
    analysis = msg["meta"]["analysis"]
    assert analysis["decision"]["event"]["event_type"] == key
    assert analysis.get("career_context", {}).get("stage") == stage
    assert msg["meta"]["requested_window"] == [d.isoformat() for d in NEXT]
    assert len(client.get("/api/predictions", headers=h).json()["predictions"]) == 1


def test_location_constraints_apply_only_to_the_affected_kind_of_move():
    s = state("I cannot relocate until 2029.")
    assert s.limit("relocation") == 2029
    assert not s.limit("foreign_travel")
    assert not circumstances.clarify(s, "foreign_settlement", "What if I move abroad?", NEXT)
    assert not circumstances.clarify(s, "foreign_settlement", "Will my son move abroad?", NEXT)
    assert not state("I cannot relocate until 2029. I can relocate now.").limit("relocation")


def test_only_explicit_business_ownership_changes_launch_question():
    q = "When will I start a business?"
    assert not circumstances.clarify(state("I am a freelancer."), "business_launch", q, NEXT)
    owner = state("I run my own business.")
    assert "expanding" in circumstances.clarify(owner, "business_launch", q, NEXT)
    assert not circumstances.clarify(owner, "business_launch", "Can I start a second business?", NEXT)


def test_move_window_starts_at_reported_limit(reader):
    h, _ = reader
    msg = send("I cannot relocate before 2027. When will I move abroad?", h)[-1]
    span = msg["meta"]["analysis"]["analysis_window"]
    assert span["start"] == "2027-01-01" and span["end"] < "2028-01-01"


def test_past_reading_uses_requested_age_even_outside_default_horizon(reader):
    h, calls = reader
    send("I am self-employed.", h)
    msg = send("What happened in my career in 2007?", h)[-1]
    assert "age 16–17" in calls[-1]["context_note"]
    assert "employment=independent" not in calls[-1]["context_note"]
    rows = msg["meta"]["retrospective"]["antardasha"]
    assert "analysis" not in msg["meta"]
    assert rows and all(16 <= r["age_start"] <= r["age_end"] <= 17 for r in rows)
    followup = send("Why?", h)[-1]["meta"]
    assert followup["retrospective"]["domain"] == "career"
    assert "age 16–17" in calls[-1]["context_note"]
    changed = send("And in 2008?", h)[-1]["meta"]
    assert changed["retrospective"]["domain"] == "career"
    assert "age 17–18" in calls[-1]["context_note"]
    assert not client.get("/api/predictions", headers=h).json()["predictions"]
    earlier = send("What happened in my career in 1980?", h)[-1]
    assert earlier["meta"]["service_free"] and "before the birth date" in earlier["content"]


def test_new_topic_does_not_inherit_unanswered_context_choice(reader):
    h, _ = reader
    assert send("I am self-employed. When will I get a promotion in 2031?", h)[-1]["meta"]["clarifying"]
    new = send("How will my marriage be?", h)[-1]["meta"]
    assert "2031" not in str(new.get("requested_window", []))


def test_follow_up_after_move_constraint_keeps_event_but_changes_year(reader):
    h, _ = reader
    assert send("I cannot move abroad before 2029. When will I move abroad in 2027?", h)[-1]["meta"]["clarifying"]
    reply = send("From 2029", h)[-1]["meta"]
    assert reply["analysis"]["decision"]["event"]["event_type"] == "foreign_settlement"
    assert reply["requested_window"] == ["2029-01-01", "2029-12-31"]


def test_inconsistent_model_text_is_repaired_before_display(reader, monkeypatch):
    h, _ = reader
    send("I am self-employed.", h)
    notes = []

    def write(messages, **kwargs):
        notes.append(kwargs["context_note"])
        return ("Ask your manager for a raise." if len(notes) == 1 else
                "For your own business, look at which clients return."), "gemini"

    monkeypatch.setattr(providers, "generate", write)
    msg = send("What kind of career suits me?", h)[-1]
    assert len(notes) == 2 and "Do not assume a current manager" in notes[-1]
    assert "clients" in msg["content"] and "manager" not in msg["content"]


def test_persistent_false_claim_on_a_disclosed_date_is_not_shown_or_charged(reader, monkeypatch):
    h, _ = reader
    send("I got married in 2019.", h)
    notes = []

    def write(messages, **kwargs):
        notes.append(kwargs["context_note"])
        return "Your chart shows you got married in 2019.", "gemini"

    monkeypatch.setattr(providers, "generate", write)
    answer = send("When did I get married?", h)[-1]
    assert len(notes) == 2 and "Attribute the reported event to the user" in notes[-1]
    assert "chart shows" not in answer["content"] and answer["meta"]["service_free"]
