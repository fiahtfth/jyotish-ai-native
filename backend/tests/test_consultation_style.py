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


def test_background_questions_stay_with_native_and_out_of_timing(headers, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 30)
    monkeypatch.setattr(providers, "generate", lambda *a, **kw: pytest.fail("Expected a verified local reading"))
    partner = send("Read my Kundli and tell me from which state of India my life partner will be ?", headers)[-1]
    assert partner["meta"]["chart_clue"] == "partner"
    assert not partner["meta"].get("add_profile") and "card" not in partner["meta"]
    assert "Mars" in partner["content"] and "Aquarius" in partner["content"] and "west" in partner["content"]
    followup = send("You tell me reading from my kindle only", headers)[-1]
    assert "only your own kundli" in followup["content"] and followup["meta"]["service_free"]
    grad = send("Read my Kundli and tell me from which State in India I have done my Graduation?", headers)[-1]
    assert grad["meta"]["chart_clue"] == "college"
    assert "south" in grad["content"] and "Saturn" in grad["content"] and "timing" not in grad["content"]
    question = ("I want to confirm my kundali. I want you to tell me my graduation stream and college location "
                "(which indian state) guess from my kundli so that i can confirm that my birth time is correct.")
    result = send(question, headers)[-1]
    assert result["meta"]["chart_clue"] == "both"
    assert "engineering" in result["content"] and "fits that direction" in result["content"]
    assert "wouldn’t verify your birth time" in result["content"]


def test_real_family_requests_and_education_timing_are_distinct(headers):
    from app.chat import chart_clues
    assert send("Show my wife's kundli", headers)[-1]["meta"]["add_profile"]
    assert chart_clues.request("when will i graduate?") is None
    assert chart_clues.request("where will i meet my partner?") is None
    assert chart_clues.request("which state university should i study at?") is None
    assert chart_clues.request("my college is in another state") is None
    assert send("Meri kundli se batao mera life partner kis state se hoga?", headers)[-1]["meta"]["chart_clue"] == "partner"
    assert send("मेरी कुंडली से बताओ जीवनसाथी किस राज्य से होंगे?", headers)[-1]["meta"]["chart_clue"] == "partner"


def test_location_guess_does_not_invent_unknown_time_houses(headers):
    from tests.test_jyotish import ARJUN
    assert client.put("/api/profile", headers=headers, json={**ARJUN, "birth_time_precision": "unknown"}).is_success
    answer = send("Guess my graduation stream and college location", headers)[-1]
    assert answer["meta"]["service_free"] and "no birth time" in answer["content"]
    assert "chart_clue" not in answer["meta"]


@pytest.mark.parametrize("question,topic", [
    ("What kind of person will my future wife be according to my kundli?", "relationship"),
    ("Guess what my first job was", "career"),
    ("What kind of city will suit me?", "relocation"),
    ("What does my chart suggest about my relationship with my father?", "parents"),
    ("Meri kundli se batao kis tarah ka kaam mere liye sahi hai?", "career"),
    ("मेरी कुंडली के अनुसार किस तरह का काम मुझे करना चाहिए?", "career"),
])
def test_description_overrides_forecast_language(headers, monkeypatch, question, topic):
    from app.llm import decider
    calls = []
    route = decider.TurnRoute(topic=topic, tense="natal" if topic == "parents" else "future")
    monkeypatch.setattr(decider, "route_turn", lambda *a, **kw: route)

    def generate(history, **kwargs):
        calls.append(kwargs)
        return "I’d look at how you approach responsibility.", "groq"

    monkeypatch.setattr(providers, "generate", generate)
    reply = send(question, headers)[-1]
    assert not reply["meta"].get("add_profile") and "card" not in reply["meta"]
    assert calls and calls[0]["analysis"] is None, reply
    assert "strongest supported possibility" in calls[0]["context_note"]


def test_mixed_timing_request_keeps_timing():
    from app.chat.language import asks_for_interpretation
    assert not asks_for_interpretation("What kind of job will I get and when?")
    assert not asks_for_interpretation("Kis tarah ka kaam aur kab milega?")


def test_partner_origin_selects_state_and_town_from_same_map(headers, monkeypatch):
    from app import geo

    monkeypatch.setattr(geo, "_load", lambda: [
        {"name": "Chennai", "state": "Tamil Nadu", "country": "India", "lat": 13.08, "lon": 80.27},
        {"name": "Vellore", "state": "Tamil Nadu", "country": "India", "lat": 12.917, "lon": 79.133},
        {"name": "Bengaluru", "state": "Karnataka", "country": "India", "lat": 12.97, "lon": 77.59},
        {"name": "Puducherry", "state": "Puducherry", "country": "India", "lat": 11.94, "lon": 79.81},
    ])
    monkeypatch.setattr(providers, "generate", lambda *a, **kw: pytest.fail("Use computed chart and map"))
    state = send("Which state will my future partner be from?", headers)[-1]
    assert state["content"].startswith(
        "My best guess for where your future partner is from would be Tamil Nadu."
    )
    assert "Mars" in state["content"] and "west" in state["content"]
    town = send("Which city?", headers)[-1]
    assert town["content"].startswith(
        "My best guess for where your future partner is from would be Vellore, Tamil Nadu."
    )
    assert town["meta"]["chart_clue"] == "partner" and town["meta"]["service_free"]
    assert "tentative" in town["content"]


@pytest.mark.parametrize("question", [
    "Where will my future husband be from?",
    "Which place will my would-be wife belong to?",
    "Can you guess my future spouse's birthplace?",
    "मेरे जीवनसाथी का जन्मस्थान कहाँ हो सकता है?",
    "Meri future wife kis jagah se hogi?",
])
def test_partner_origin_words(question):
    from app.chat.chart_clues import request

    assert request(question.casefold()) == "partner"


@pytest.mark.parametrize("question", [
    "Where does my partner live now?",
    "Which city will I meet my future wife in?",
    "My future husband is from Kanpur.",
    "Which city is my business partner from?",
])
def test_origin_guess_avoids_other_location_intents(question):
    from app.chat.chart_clues import request

    assert request(question.casefold()) is None


def test_partner_origin_calculates_guess_even_with_reported_state(headers, monkeypatch):
    from app import geo
    from app.config import settings
    from app.db import BirthProfile, SessionLocal

    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 40)
    monkeypatch.setattr(geo, "_load", lambda: [
        {"name": "Vellore", "state": "Tamil Nadu", "country": "India", "lat": 12.917, "lon": 79.133},
    ])
    monkeypatch.setattr(providers, "generate", lambda *a, **kw: pytest.fail("Use computed chart and map"))
    profile_id = client.get("/api/profile", headers=headers).json()["id"]
    with SessionLocal.begin() as db:
        db.get(BirthProfile, profile_id).reported_partner_state = "Telangana"

    for question in (
        "Which state will my life partner be from?",
        "Transit of one week before should be used in calculation...recheck my life partner Indian state",
        "Taking the transits of one week before, calculate the India state / states of my spouse. "
        "Make an intelligent guess based on Kundli. Refer D-1 and D-9.",
    ):
        reply = send(question, headers)[-1]
        assert reply["meta"]["chart_clue"] == "partner"
        assert reply["content"].startswith(
            "My best guess for where your future partner is from would be Tamil Nadu."
        )
        assert "Mars" in reply["content"] and "Aquarius" in reply["content"] and "west" in reply["content"]
        assert "Telangana" not in reply["content"]

    city = send("Which city?", headers)[-1]
    assert city["content"].startswith(
        "My best guess for where your future partner is from would be Vellore, Tamil Nadu."
    )
    assert city["meta"]["service_free"]
