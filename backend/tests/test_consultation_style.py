"""Production-engine chat regressions for short, personal consultations."""
import pytest

from app.llm import providers
from tests.test_jyotish import client, send, register_and_profile, _open_calibrated, _reset_auth_throttle  # noqa: F401


@pytest.fixture
def headers():
    h = register_and_profile()
    _open_calibrated(h)
    return h


@pytest.mark.parametrize("text, phrase", [
    ("My married life", "on your mind"),
    ("Meri married life", "Aap"),
    ("मेरा वैवाहिक जीवन", "आप"),
])
def test_bare_topic_clarifies_once_without_wedding_forecast(headers, text, phrase):
    reply = send(text, headers)[-1]
    assert phrase in reply["content"] and reply["content"].count("?") == 1
    assert reply["meta"]["clarifying"] and "card" not in reply["meta"]


def test_correction_and_health_dont_receive_relationship_card(headers, monkeypatch):
    send("My married life", headers)
    monkeypatch.setattr(providers, "generate", lambda *a, **kw: pytest.fail("Private question sent to model"))
    reply = send("I am already married in 2017. How will be my husband health and age as per the kundli", headers)[-1]
    assert reply["kind"] == "private" and "card" not in reply["meta"]
    assert "husband" in reply["content"] and "doctor" in reply["content"]


def test_specific_relationship_question_uses_conversation(headers, monkeypatch):
    send("My married life", headers)
    calls = []

    def generate(history, **kwargs):
        calls.append((history, kwargs))
        return "Could you set aside ten minutes to talk after dinner?", "groq"

    monkeypatch.setattr(providers, "generate", generate)
    reply = send("How can we communicate better in our married life?", headers)[-1]
    history, kwargs = calls[-1]
    assert history[-3]["content"] == "My married life"
    assert kwargs["analysis"] is None and "card" not in reply["meta"]
    assert "ten minutes" in reply["content"]


def test_explicit_timing_still_computed_without_report_in_fallback(headers):
    reply = send("When will I get married?", headers)[-1]
    assert reply["meta"]["card"]["topic"] == "Marriage"
    assert "Answer:" not in reply["content"] and "Confidence:" not in reply["content"]


def test_unverified_forecast_is_retried_before_display(headers, monkeypatch):
    calls = []

    def generate(history, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return "Expect a wedding in January 2099.", "groq"
        return "The timing is uncertain. Take the time to discuss what matters to you both.", "groq"

    monkeypatch.setattr(providers, "generate", generate)
    reply = send("When will I get married?", headers)[-1]
    assert "2099" not in reply["content"]
    assert all(call["on_delta"] is None for call in calls)
    assert "card" in reply["meta"] and "2–5 short sentences" in calls[0]["context_note"]


@pytest.mark.parametrize("question, expected", [
    ("Mere pati ki sehat kaisi rahegi?", "Kundli"),
    ("मेरी पत्नी की सेहत कैसी रहेगी?", "कुंडली"),
    ("My wife's health?", "wife"),
])
def test_spouse_health_alone_does_not_raise_lifespan(question, expected):
    from app.chat.safety import private_reply
    reply = private_reply(question)
    assert expected in reply
    assert not any(word in reply for word in ("how long", "उम्र", "umar"))


def test_hinglish_timing_fallback(headers):
    reply = send("Kab hogi meri shaadi?", headers)[-1]
    assert "card" in reply["meta"]
    assert "samajhiye" in reply["content"] or "Kundli" in reply["content"]
