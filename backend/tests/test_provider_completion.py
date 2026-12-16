"""Regression fixtures for answer verification and provider termination."""
from contextlib import contextmanager

import pytest

from app.astro.verify import verify_response
from app.chat.quality import final_issues
from app.llm import providers


FACTS = {
    "planets": {
        "Saturn": {"house": 9, "sign": 9, "dignity": ["own sign"]},
        "Mars": {"house": 10, "sign": 10, "dignity": []},
        "Venus": {"house": 11, "sign": 11, "dignity": ["exalted"]},
    },
    "bhava": {"Saturn": 11},
    "houses": {10: {"lord": "Saturn"}},
    "vargas": {"D9": {"Lagna": {"sign": 1}, "Saturn": {"sign": 1}}},
}


@pytest.mark.parametrize("reply", [
    "Saturn in the tenth house",
    "Mars and Saturn in the tenth house.",
    "Shani dasve ghar mein hai.",
    "शनि १०वें भाव में है।",
    "Saturn is exalted.",
    "In D9, Saturn is in the tenth house.",
])
def test_wrong_chart_claim(reply):
    assert not verify_response(reply, FACTS, {})["ok"]


@pytest.mark.parametrize("reply", [
    "Mars in the tenth house.",
    "Saturn rules the tenth house.",
    "Saturn is not in the tenth house.",
    "Saturn is in the tenth house?",
    "Saturn is in the eleventh house in Bhava Chalit.",
    "In D9, Saturn occupies the first house.",
    "Venus is exalted.",
])
def test_valid_or_nonassertive_chart_claim(reply):
    assert verify_response(reply, FACTS, {})["ok"]


def test_fragment_and_valid_short_answers():
    assert final_issues("What are my career strengths?", "Achha, let us look at what.")
    assert final_issues("What are my career strengths?", "आपका चार्ट बताता है कि")
    assert not final_issues("What is my Mulank?", "6")
    assert final_issues("Compare ARYA and AARYA.", "ARYA", required_labels=("ARYA", "AARYA"))
    assert final_issues("Career?", "Keep track of opportunities.", completion="truncated")


def test_gemini_completion_combines_visible_parts():
    parts = [{"text": "Internal reasoning", "thought": True},
             {"functionCall": {}}, {"text": "First."}, {"text": "Second."}]
    response = {"candidates": [{"finishReason": "STOP", "content": {"parts": parts}}]}
    assert providers._gemini_completion(response) == "First.\nSecond."
    assert providers.last_completion() == "complete"


@pytest.mark.parametrize("reason,expected", [("MAX_TOKENS", "truncated"), ("SAFETY", "blocked")])
def test_gemini_does_not_return_cut_off_or_blocked_text(reason, expected):
    with pytest.raises(providers.ProviderCompletionError) as exc:
        providers._gemini_completion({
            "candidates": [{"finishReason": reason, "content": {"parts": [{"text": "Fragment"}]}}]
        })
    assert exc.value.state == expected


def test_gemini_prompt_safety_block():
    with pytest.raises(providers.ProviderCompletionError) as exc:
        providers._gemini_completion({"promptFeedback": {"blockReason": "SAFETY"}})
    assert exc.value.state == "blocked"


@pytest.mark.parametrize("case", ["disconnect", "length", "stop"])
def test_openai_stream_buffers_until_known_finish(monkeypatch, case):
    class Response:
        def raise_for_status(self):
            pass

        def iter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"A finished-looking sentence."}}]}'
            if case == "disconnect":
                return
            yield f'data: {{"choices":[{{"finish_reason":"{case}"}}]}}'

    @contextmanager
    def stream(*args, **kwargs):
        yield Response()

    monkeypatch.setattr(providers.httpx, "stream", stream)
    chunks = []
    if case == "stop":
        assert providers._openai_stream("", {}, {}, chunks.append, 3)
        assert chunks == ["A finished-looking sentence."]
    else:
        with pytest.raises(providers.ProviderCompletionError):
            providers._openai_stream("", {}, {}, chunks.append, 3)
        assert not chunks


@pytest.mark.parametrize("failure", ["blocked", "truncated"])
def test_fallback_respects_safety_and_reports_delivered_state(monkeypatch, failure):
    monkeypatch.setattr(providers, "_available_providers", lambda allow: ["gemini", "groq"])
    calls = []

    def first(*a, **kw):
        calls.append("gemini")
        providers._check_finish("safety" if failure == "blocked" else "max_tokens")

    def backup(*a, **kw):
        calls.append("groq")
        providers._check_finish("stop")
        return "A complete answer."

    monkeypatch.setitem(providers.PROVIDERS, "gemini", first)
    monkeypatch.setitem(providers.PROVIDERS, "groq", backup)
    trace = {}
    token = providers.turn_trace.set(trace)
    try:
        reply, source = providers.generate([{"role": "user", "content": "Please explain."}])
        if failure == "blocked":
            assert calls == ["gemini"] and source == "offline"
            assert providers.last_completion() == "blocked"
        else:
            assert calls == ["gemini", "groq"] and source == "groq"
            assert reply == "A complete answer."
            assert providers.last_completion() == "complete"
            _, source = providers.generate([{"role": "user", "content": "Please explain."}])
            assert source == "offline" and len(calls) == 2
        assert trace["attempts"][0]["completion"] == failure
    finally:
        providers.turn_trace.reset(token)
