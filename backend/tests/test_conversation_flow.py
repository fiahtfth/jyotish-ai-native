"""Fictional back-and-forths on the production four-pillar route."""
from copy import deepcopy
from datetime import date

import pytest

from app.chat import orchestrator, pillar_timing
from app.config import settings
from app.llm import providers
from tests.test_jyotish import (client, register_and_profile, send, _db_profile_and_conv,
                                _open_calibrated, _parse_sse, _reset_auth_throttle)  # noqa: F401


@pytest.fixture
def chat(monkeypatch):
    monkeypatch.setattr(settings, "ENGINE", "pillars")
    monkeypatch.setattr(orchestrator, "_today_at", lambda b: date(2026, 12, 17))
    headers = register_and_profile()
    _open_calibrated(headers)
    return headers


def ask(h, text, language="en"):
    response = client.post("/api/chat/send", headers=h, json={"text": text, "language": language})
    assert response.is_success
    return response.json()[-1]


@pytest.mark.parametrize("lang,why,answer,month,odds,bye,clue,open_word", [
    ("en", "Why?", "So, is that a no?", "Which month?", "What are my chances?", "Thanks!", "Jupiter", "open"),
    ("hi", "क्यों?", "तो नहीं होगी?", "कौन से महीने में?", "क्या संभावना है?", "धन्यवाद", "गुरु", "गुंजाइश"),
    ("hinglish", "Kyun?", "Toh nahi hogi?", "Kis month mein?", "Kitne chances hain?", "Shukriya!", "Guru", "Gunjaish"),
])
def test_short_exchanges_keep_scope_and_do_not_replay_the_reading(
        chat, monkeypatch, lang, why, answer, month, odds, bye, clue, open_word):
    first = ask(chat, "When will I get married?", lang)
    assert first["meta"]["analysis"]["decision"]["disposition"] == "abstain"
    assert "Dec 2026" not in first["content"]
    monkeypatch.setattr(orchestrator, "_precision_analysis", lambda *a, **kw: pytest.fail("recalculated"))
    explanation = ask(chat, why, lang)["content"]
    assert clue in explanation and "12" not in explanation and first["content"] != explanation
    monkeypatch.setattr(providers, "generate", lambda *a, **kw: pytest.fail("unneeded model call"))
    replies = [ask(chat, q, lang) for q in (answer, month, odds)]
    for msg in replies:
        assert msg["meta"]["service_free"]
        assert msg["meta"]["forecast_receipt"]["registration"] == first["meta"]["forecast_receipt"]["registration"]
        assert not any(w in msg["content"] for w in ("2027", "%", clue))
        assert len(msg["content"].split()) <= 30
    assert open_word in replies[0]["content"]
    assert ("guess", "अंदाज़ा", "andaaza")[("en", "hi", "hinglish").index(lang)] in replies[1]["content"]
    assert len({r["content"] for r in replies}) == 3
    closing = ask(chat, bye, lang)
    assert closing["meta"]["conversation_only"] and "?" not in closing["content"]
    saved = client.get("/api/predictions", headers=chat).json()["predictions"]
    assert len(saved) == 1 and saved[0]["snapshot"]["reply"] == first["content"]


def test_interview_answer_and_ok_do_not_repeat_or_charge_for_the_forecast(chat, monkeypatch):
    initial = ask(chat, "When will I get a job in 2027?")
    assert "interviewing?" in initial["content"] and "2027" in initial["content"]
    monkeypatch.setattr(orchestrator, "_precision_analysis", lambda *a, **kw: pytest.fail("recalculated"))
    monkeypatch.setattr(providers, "generate", lambda *a, **kw: pytest.fail("unneeded model call"))
    stream = client.post("/api/chat/stream", headers=chat, json={"text": "I’m already interviewing"})
    msg = _parse_sse(stream)[-1]["messages"][-1]
    assert "recruiter" in msg["content"] and "still applying" not in msg["content"]
    assert msg["meta"]["service_free"] and "2027" not in msg["content"]
    assert "written offer" in ask(chat, "Can you explain simply?")["content"]
    assert ask(chat, "Ok")["meta"]["conversation_only"]
    assert len(client.get("/api/predictions", headers=chat).json()["predictions"]) == 1


@pytest.mark.parametrize("tail", ["", " Does this help?"])
def test_writer_echo_uses_the_saved_reason_instead(chat, monkeypatch, tail):
    original = send("When will I get married?", chat)[-1]
    calls = []

    def echo(messages, **kwargs):
        calls.append(kwargs)
        return original["content"] + tail, "gemini"

    monkeypatch.setattr(providers, "generate", echo)
    reply = send("Why?", chat)[-1]
    assert calls and calls[0]["analysis"] == original["meta"]["analysis"]
    assert "Jupiter" in reply["content"] and "12 months" not in reply["content"]
    assert reply["meta"]["provider"] == "computed"


def test_sensitive_time_gets_a_reason_instead_of_the_same_warning(chat):
    initial = ask(chat, "When will I move abroad?")["content"]
    explanation = ask(chat, "Why?")["content"]
    assert "2 minutes" in initial and "rising sign" in explanation
    assert "2 minutes" not in explanation and "houses" in explanation
    assert not orchestrator._repeats_reading(explanation, initial)


@pytest.mark.parametrize("lang,correction,phrase", [
    ("en", "But I'm already married.", "I misunderstood"),
    ("hi", "मेरी शादी हो चुकी है।", "गलती हुई"),
    ("hinglish", "Meri shaadi ho chuki hai", "galat samjha"),
])
def test_marriage_correction_ends_wedding_timing(chat, lang, correction, phrase):
    ask(chat, "When will I get married?", lang)
    answer = ask(chat, correction, lang)
    assert phrase in answer["content"] and answer["meta"]["married"]
    db, conv, profile = _db_profile_and_conv(chat)
    try:
        assert not orchestrator.timing_followup(conv, profile, "Which month?")
    finally:
        db.close()


@pytest.mark.parametrize("text", [
    "Which month next year?", "Which month for a promotion?", "How likely is a divorce?",
    "I'm already interviewing, should I move?", "I'm not interviewing", "If I have an interview scheduled",
    "My brother is interviewing", "कौन से महीने में नौकरी मिलेगी?", "Thanks, when will I get married?",
])
def test_new_information_does_not_get_swallowed(text):
    assert not pillar_timing.clarification(text)
    assert not providers.social_reply(text)


def test_stale_or_unrelated_readings_cannot_supply_an_answer(chat, monkeypatch):
    send("When will I get married in 2027?", chat)
    db, conv, profile = _db_profile_and_conv(chat)
    try:
        assert not orchestrator.timing_followup(conv, profile, "I'm interviewing")
        assert orchestrator.timing_followup(conv, profile, "Which month?")
        with monkeypatch.context() as patch:
            patch.setattr(profile, "calc_fingerprint", "different")
            assert not orchestrator.timing_followup(conv, profile, "Which month?")
        monkeypatch.setattr(orchestrator, "_today_at", lambda b: date(2028, 1, 1))
        assert not orchestrator.timing_followup(conv, profile, "Which month?")
    finally:
        db.close()


def test_issued_dates_and_incomplete_data_have_priority(chat):
    a = ask(chat, "When will I get promoted in 2027?")["meta"]["analysis"]
    a["decision"].update(disposition="event_indicated", window={"start": "2027-06-17", "end": "2027-06-30"})
    before = deepcopy(a)
    assert "17 Jun 2027 through 30 Jun 2027" in pillar_timing.reading(a, "Which month?", followup=True)
    assert a == before
    a["decision"].update(disposition="abstain")
    a["unavailable_count"] = 1
    assert "enough information" in pillar_timing.reading(a, "So is that a no?", followup=True)
