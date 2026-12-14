"""Consultation style and user-provided context."""
import json
from types import SimpleNamespace

import pytest

from tests.test_jyotish import send, register_and_profile, _open_calibrated, _reset_auth_throttle  # noqa: F401
from app.chat import memory, retrospective
from app.llm import providers


def test_explicit_goals_are_neither_credentials_nor_past_events():
    def capture(text):
        return memory.capture(text, relation="self", allow_external=False)
    goal = capture("I want to become a teacher.")
    assert goal[0]["slot"] == "goal" and goal[0]["domain"] == "career"
    assert not retrospective.reported_events(None, goal)
    assert not capture("What if I want to become a teacher?")
    assert not capture("I want to become a teacher at foo@example.org.")
    assert capture("मेरा लक्ष्य परीक्षा पास करना है।")[0]["domain"] == "education"
    updated = capture("Actually, my goal is to study history.")
    messages = [SimpleNamespace(role="user", meta_json=json.dumps({memory.KEY: g})) for g in [goal, updated]]
    assert memory.saved(messages, "fp") == updated


def test_observations_only_use_distinct_user_turns():
    user = {"role": "user", "content": "Meri naukri kab lagegi?"}
    assert not memory.listening_note([user, user])
    assert not memory.listening_note([{"role": "assistant", "content": "Your job?"}, user])
    assert not memory.listening_note([{"role": "user", "content": "My wedding?"}, user])
    assert "career" in memory.listening_note([{"role": "user", "content": "नौकरी बदलनी है"}, user])


def test_persona_keeps_observation_internal_and_sources_separate():
    s = " ".join(providers.SYSTEM_PERSONA.split())
    assert "experienced, perceptive Indian jyotishi" in s and "Be honest about being AI" in s
    assert "Never describe your listening, reasoning or methods" in s
    assert "never a list of placements" in s
    reflections = " ".join(providers.REFLECTION_RULES.split())
    assert "CHARACTER REFLECTIONS" not in s
    assert "two contrasting sides" in reflections and "One per reply at most" in reflections
    assert "an impression they can correct" in reflections
    assert "never as a calculated placement" in reflections
    assert "Never present outside knowledge as a chart discovery" in s
    assert "offer one tentative reframe they can correct" in s and "Own a miss" in s


def test_character_reflections_are_left_out_of_health_prompts(monkeypatch):
    monkeypatch.setattr(providers.settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(providers.settings, "GROQ_API_KEY", "test")
    monkeypatch.setattr(providers.settings, "LLM_EXTERNAL_CONSENT", True)
    seen = []
    monkeypatch.setitem(providers.PROVIDERS, "groq", lambda system, messages, timeout: seen.append(system) or "OK")
    providers.generate([{"role": "user", "content": "What kind of person am I?"}])
    providers.generate([{"role": "user", "content": "Explain my health indicators"}])
    assert "CHARACTER REFLECTIONS" in seen[0] and "HEALTH TOPIC" not in seen[0]
    assert "CHARACTER REFLECTIONS" not in seen[1] and "HEALTH TOPIC" in seen[1]


def test_method_preambles_do_not_replace_insights_or_technical_answers():
    from app.chat.orchestrator import _consultation_prose
    reply = "Using emotional mirroring, you sound torn about the move. You mentioned teaching earlier."
    assert _consultation_prose(reply, "Why move?") == (
        "You sound torn about the move. You mentioned teaching earlier.")
    assert _consultation_prose(reply, "Explain emotional mirroring") == reply
    assert _consultation_prose("Active listening can help.", "My marriage") == "Active listening can help."
    assert _consultation_prose("सक्रिय श्रवण: आपने पढ़ाई की बात की थी।", "मेरी पढ़ाई") == "आपने पढ़ाई की बात की थी।"


@pytest.mark.parametrize("text", ["Wrong.", "You were wrong!", "Galat", "ये गलत है।"])
def test_short_corrections_are_recognised(text):
    assert memory.feedback_status(text) == "disagreed"
    assert memory.feedback_status("Is it wrong?") is None


def test_timing_fallback_stays_with_the_question():
    from app.chat.orchestrator import _card_summary
    card = SimpleNamespace(tense="future", topic="promotion", verdict="not_indicated", window=None)
    assert "next review" in _card_summary(card, "When can I expect a promotion?")
    assert "पदोन्नति" in _card_summary(card, "पदोन्नति कब होगी?")
    assert "Kundli" in _card_summary(card, "Mera promotion kab hoga?")


def test_hindi_chart_clue_keeps_the_computed_placement_in_hindi(monkeypatch):
    profile = register_and_profile()
    _open_calibrated(profile)
    from app import geo
    monkeypatch.setattr(geo, "indian_directional_place", lambda *a, **k: None)
    answer = send("मेरे जीवनसाथी का जन्मस्थान कहाँ हो सकता है?", profile)[-1]
    assert answer["meta"]["chart_clue"] == "partner"
    assert "मंगल" in answer["content"] and "कुंभ" in answer["content"]
    assert "Mars" not in answer["content"] and "Aquarius" not in answer["content"]


def test_symbolism_is_reserved_for_open_readings(monkeypatch):
    prompts = []
    monkeypatch.setattr(providers, "_available_providers", lambda allow_external: ["groq"])
    monkeypatch.setitem(providers.PROVIDERS, "groq",
                        lambda system, messages, timeout: prompts.append(system) or "OK")
    for question, context in [
        ("What might mentoring mean for me?", {}),
        ("When will I get promoted?", {"analysis": {"decision": {"disposition": "abstain"}}}),
        ("You were wrong.", {"context_note": "The user is reacting to an earlier reading."}),
        ("How can I support my child?", {"context_note": "Minor: the native is under 18."}),
        ("मेरी सेहत कैसी रहेगी?", {}),
    ]:
        providers.generate([{"role": "user", "content": question}], **context)
    assert len(prompts) == 5
    assert "traditional Jyotish symbolism" in prompts[0]
    assert "Keep imagined scenes conditional" in prompts[0]
    assert all("traditional Jyotish symbolism" not in s for s in prompts[1:])
    assert all("Never claim human experience or supernatural insight" in s for s in prompts)


@pytest.mark.parametrize("question", ["Why do I keep changing jobs?", "Meri naukri kab lagegi?", "मेरी नौकरी कब लगेगी?"])
def test_ordinary_readings_retain_context_on_rewrite(question, monkeypatch):
    from app.chat.orchestrator import _shorten_if_needed
    history = [{"role": "user", "content": question}]
    memories = [{"quote": "I work as a teacher."}]
    calls = []

    def rewrite(*args, **kwargs):
        calls.append((args, kwargs))
        return " ".join(["word"] * 65), "test"

    monkeypatch.setattr(providers, "regenerate_with_issues", rewrite)
    for count in (100, 101):
        result = _shorten_if_needed(" ".join(["word"] * count), "test", history, {}, None, "", memories, False)
        assert len(result.split()) == (100 if count == 100 else 65)
    assert len(calls) == 1 and calls[0][1]["consultation_memory"] == memories
    assert "30–100" in calls[0][0][4][0] and "30–100" in providers.SYSTEM_PERSONA


@pytest.mark.parametrize("question", ["Give me a detailed reading", "Vistaar se bataiye", "विस्तार से बताइए"])
def test_detailed_readings_can_run_long(question, monkeypatch):
    from app.chat.orchestrator import _shorten_if_needed
    monkeypatch.setattr(providers, "regenerate_with_issues", lambda *a, **kw: pytest.fail("Unexpected rewrite"))
    reply = "word " * 160
    assert _shorten_if_needed(reply, "test", [{"role": "user", "content": question}], {}, None, "", (), False) == reply
