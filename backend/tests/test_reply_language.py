"""Menu language wins over the input script and previous messages."""

from tests.test_jyotish import client, register_and_profile, _reset_auth_throttle  # noqa: F401
from app.llm import providers
from app import reply_language


def test_manual_selection_overrides_input_and_previous_turns():
    headers = register_and_profile()
    for lang, question, expected in [
        ("hi", "Show my D9 chart", "यह रही"),
        ("hinglish", "मेरी नवांश कुंडली दिखाओ", "Ye rahi"),
        ("en", "मेरी नवांश कुंडली दिखाओ", "Here's"),
        ("hi", "My married life", "वैवाहिक"),
        ("en", "मेरी पत्नी की सेहत कैसी रहेगी?", "spouse"),
        ("hinglish", "My wife's health?", "Kundli"),
        ("hi", "How is my husband's health?", "जीवनसाथी"),
    ]:
        r = client.post("/api/chat/send", headers=headers, json={"text": question, "language": lang})
        assert r.status_code == 200 and expected in r.json()[-1]["content"], r.text
    assert client.post("/api/chat/send", headers=headers, json={"text": "hi", "language": "auto"}).status_code == 422


def test_streaming_and_regular_writer_instructions(monkeypatch):
    headers = register_and_profile()
    calls = []
    monkeypatch.setattr(providers, "_available_providers", lambda allow_external: ["groq"])
    monkeypatch.setitem(providers.PROVIDERS, "groq",
                        lambda system, messages, timeout: calls.append(system) or "Okay.")
    for path, lang, expected in [("stream", "hi", "Hindi in Devanagari"),
                                 ("send", "hinglish", "Hinglish in Roman"),
                                 ("stream", "en", "English only")]:
        calls.clear()
        r = client.post("/api/chat/" + path, headers=headers,
                        json={"text": "How can we communicate better in our married life?", "language": lang})
        assert r.status_code == 200
        assert any(expected in prompt for prompt in calls), r.text
        assert reply_language.selected.get() is None
