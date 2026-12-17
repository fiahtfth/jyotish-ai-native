"""Fictional charts on the four-pillar path used by the hosted chat."""
from copy import deepcopy
from datetime import date

import pytest

from app.astro import prediction
from app.chat import orchestrator, pillar_timing
from app.config import settings
from app.llm import providers
from tests.test_jyotish import (client, register_and_profile, send, _open_calibrated,
                                _parse_sse, _reset_auth_throttle)  # noqa: F401


@pytest.fixture
def headers(monkeypatch):
    monkeypatch.setattr(settings, "ENGINE", "pillars")
    monkeypatch.setattr(orchestrator, "_today_at", lambda b: date(2026, 12, 17))
    h = register_and_profile()
    _open_calibrated(h)
    return h


def test_timing_and_odds_use_the_same_saved_decision(headers, monkeypatch):
    answer = send("When will I get married?", headers)[-1]
    a = answer["meta"]["analysis"]
    assert a["decision"]["disposition"] == "abstain"
    assert "strong indications" in answer["content"] and "wedding" in answer["content"]
    assert "Mars" in answer["content"] and "August 2027" not in answer["content"]
    assert answer["content"].startswith("The timing for a wedding is still unclear.")
    monkeypatch.setattr(orchestrator, "_precision_analysis", lambda *a, **k: pytest.fail("recalculation"))
    monkeypatch.setattr(providers, "generate", lambda *a, **k: pytest.fail("model call"))
    for question in ("What are the odds?", "Can you be more specific about timing?", "How likely is it?"):
        msg = send(question, headers)[-1]
        assert msg["meta"]["service_free"] and "August 2027" not in msg["content"]
        if "timing" not in question:
            assert "percentage" in msg["content"] and "%" not in msg["content"]
    rows = client.get("/api/predictions", headers=headers).json()["predictions"]
    assert len(rows) == 1 and rows[0]["snapshot"]["reply"] == answer["content"]


def test_stream_and_record_do_not_accept_fabricated_probability_or_dates(headers, monkeypatch):
    monkeypatch.setattr(providers, "generate", lambda *a, **k: ("It looks favourable in May with an 85% chance.", "gemini"))
    events = _parse_sse(client.post("/api/chat/stream", headers=headers, json={
        "text": "What is the probability of getting a job in 2027?"}))
    result = events[-1]["messages"][-1]
    assert "85%" not in str(events)
    assert "May" not in result["content"] and "written job offer" in result["content"]
    assert "moderate indications" in result["content"] and "percentage" in result["content"]
    assert "methods" not in result["content"] and "of 4" not in result["content"]


@pytest.mark.parametrize("lang,phrases", [
    ("hi", ["शादी", "मंगल", "प्रतिशत", "प्रबल"]),
    ("hinglish", ["shaadi", "Mars", "percentage", "strong"]),
    ("en", ["wedding", "Mars", "percentage", "strong indications"]),
])
def test_language_choice_for_timing(headers, lang, phrases):
    answer = client.post("/api/chat/send", headers=headers, json={
        "text": "What are my chances of marriage in 2027?", "language": lang}).json()[-1]
    assert all(phrase in answer["content"] for phrase in phrases), answer["content"]
    assert "अगस्त 2027" not in answer["content"] and "August 2027" not in answer["content"]


def test_sensitive_time_and_rejected_months_never_become_a_phase(headers):
    msg = send("When will I move abroad?", headers)[-1]
    assert "chart_phase" not in msg["meta"] and "2 minutes" in msg["content"]
    analysis = send("When will I get married?", headers)[-1]["meta"]["analysis"]
    row = {"start": "2027-08-01", "end": "2027-08-23", "lords": ["Rahu", "Sun", "Mars"]}
    facts = {"houses": {7: {"lord": "Mars"}}, "window_pratyantar": [row]}
    assert pillar_timing.chart_phase(analysis, facts)
    for flag in ("timing_stable", "verdict_stable"):
        changed = deepcopy(analysis)
        changed["sensitivity"][flag] = False
        assert not pillar_timing.chart_phase(changed, facts)
    analysis["precision"]["excluded_windows"] = [{"start": "2027-08-28", "end": "2027-08-29"}]
    assert not pillar_timing.chart_phase(analysis, facts)


def test_issued_window_and_overall_strength_are_separate(headers):
    a = send("When will I get promoted in 2027?", headers)[-1]["meta"]["analysis"]
    a["decision"].update(disposition="event_indicated", window={"start": "2027-06-17", "end": "2027-06-30"})
    before = deepcopy(a)
    text = prediction.issued_reading(a, "What are my chances?")
    assert "17 Jun 2027 through 30 Jun 2027" in text and "moderate indications" in text
    assert "percentage" in text and "%" not in text and a == before


def test_milestone_and_specific_model_detail_survive(headers, monkeypatch):
    line = "Ask whether the new title and pay take effect together."
    monkeypatch.setattr(providers, "generate", lambda *a, **k: (line, "gemini"))
    msg = send("My performance review is scheduled. Will I get a promotion in 2027?", headers)[-1]
    assert line in msg["content"] and "review you mentioned" in msg["content"]


def test_no_method_votes_on_personality_or_past_readings(headers):
    for q in ("Which career suits me?", "When did I change jobs in 2023?"):
        assert "indications of" not in send(q, headers)[-1]["content"]


def test_only_clarification_of_a_saved_reading_is_free_at_zero_balance(headers, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 10)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    send("When will I get married?", headers)
    reply = client.post("/api/chat/send", headers=headers, json={"text": "What are the chances?"})
    assert reply.is_success and reply.headers["x-credits-remaining"] == "0"
    assert "percentage" in reply.json()[-1]["content"]
    assert client.post("/api/chat/send", headers=headers, json={"text": "What about next year?"}).status_code == 429


def test_only_the_sample_for_the_issued_window_can_explain_timing(headers):
    a = send("When will I get promoted in 2027?", headers)[-1]["meta"]["analysis"]
    window = {"start": "2027-06-17", "end": "2027-06-30"}
    a["decision"].update(disposition="event_indicated", window=window)
    a["classical"]["scores"] = [
        {**a["analysis_window"], "complete": True, "count": 4},
        {**window, "complete": True, "count": 3, "dasha_aligned": True, "micro_aligned": True},
        {**window, "start": "2027-06-01", "complete": True, "count": 4}]
    text = prediction.issued_reading(a)
    assert "timing indications are strong" in text and "of 4" not in text


def test_qualification_cannot_retime_the_answer():
    assert pillar_timing.interpretation("The promotion is certain in May 2027.") == ""
    assert pillar_timing.interpretation("It is likely in December.") == ""
    detail = "Ask whether your offer includes a\nconfirmed joining date."
    assert not pillar_timing.interpretation(detail)
    detail = "Ask which team will approve the offer."
    assert not pillar_timing.interpretation(detail)
    assert pillar_timing.interpretation("The timing is unclear. Ask who approves the offer.") == "Ask who approves the offer."


@pytest.mark.parametrize("support,conflict,level", [
    (4, 0, "strong"), (3, 0, "strong"), (3, 1, "moderate"),
    (2, 0, "moderate"), (1, 1, "weak"), (0, 0, "weak")])
def test_display_strength_keeps_method_totals_private(support, conflict, level):
    a = {"domain": "career", "pillars": dict.fromkeys(range(4)),
         "support_count": support, "conflict_count": conflict,
         "decision": {"disposition": "abstain", "window": {"start": "2027-01-01", "end": "2027-12-31"}},
         "sensitivity": {"timing_stable": True, "verdict_stable": True}, "classical": {}, "precision": {}}
    result = pillar_timing.reading(a)
    assert f"{level} indications of career progress" in result
    assert "methods" not in result and "of 4" not in result
    a["unavailable_count"] = 1
    assert "enough information" in pillar_timing.reading(a)


@pytest.mark.parametrize("line", [
    "Three of the four methods indicate a change.", "3 of 4 timing checks agree.",
    "चार में से तीन तरीकों से संकेत मिले।", "4 mein se 3 methods agree.",
])
def test_generated_detail_cannot_reintroduce_method_counts(line):
    assert not prediction.constrain_reply(line, {})


def test_why_fallback_explains_strength_without_exposing_counts(headers):
    send("When will I get married?", headers)
    answer = send("Why?", headers)[-1]["content"]
    assert "strong indications" in answer and "August 2027" not in answer
    assert "/4" not in answer and "of 4" not in answer



@pytest.mark.parametrize("sentence", [
    "The chart shows moderate relationship support.",
    "यहाँ शादी के संकेत कमज़ोर हैं।",
    "Yahan shaadi ke strong indications hain.",
])
def test_writer_cannot_override_the_indication(sentence):
    assert not pillar_timing.interpretation(sentence)
