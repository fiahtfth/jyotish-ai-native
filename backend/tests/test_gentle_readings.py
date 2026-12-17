"""Difficult readings keep their strength, scope and room for personal choice."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from app import reply_language
from app.astro import matching
from app.chat import pillar_timing, quality
from app.llm import providers


@pytest.mark.parametrize("lang,grade,uncertainty,step", [
    ("en", "weak", "still unclear", "what each of you needs to feel ready"),
    ("hi", "कमज़ोर", "अभी साफ़ नहीं", "आराम से"),
    ("hinglish", "weak", "abhi clear nahi", "aaram se"),
])
def test_uncertain_wedding_timing(lang, grade, uncertainty, step):
    analysis = {
        "domain": "relationship", "pillars": dict.fromkeys(range(4)), "support_count": 4,
        "decision": {"disposition": "abstain", "event": {"event_type": "marriage"},
                     "window": {"start": "2027-01-01", "end": "2027-12-31"}},
        "sensitivity": {"timing_stable": True, "verdict_stable": True},
        "classical": {"promise": "Weak"}, "precision": {},
    }
    original = deepcopy(analysis)
    token = reply_language.selected.set(lang)
    try:
        reply = pillar_timing.reading(analysis)
        tip = pillar_timing.checkpoint(analysis, "When will I marry?")
    finally:
        reply_language.selected.reset(token)
    assert "2027" in reply and reply.count(grade) == 1 and "%" not in reply
    assert uncertainty in reply and step in tip
    assert analysis == original


@pytest.mark.parametrize("line", [
    "You are cursed.", "Your chart shows that you will never marry.",
    "Your relationship is doomed.", "आपकी शादी कभी नहीं होगी।", "Aapki shaadi kabhi nahi hogi.",
])
def test_direct_judgments_trigger_correction(line):
    assert "fatalistic_claim" in {i["code"] for i in quality.final_issues("", line)}


@pytest.mark.parametrize("line", [
    "You are not cursed.", "A weak indication doesn’t decide your future.",
    "I understand why you’re worried. The timing is still unclear.",
])
def test_concerns_and_honest_uncertainty_are_allowed(line):
    assert "fatalistic_claim" not in {
        i["code"] for i in quality.final_issues("You are cursed. Is this true?", line)
    }


@pytest.mark.parametrize("key", ["reading", "head_line", "summary"])
def test_palm_sections_checked_individually(key):
    data = {"reading": "The head line is clear.", "head_line": "Clear.", "summary": "Visible."}
    data[key] = "You are destined to fail."
    response = SimpleNamespace(json=lambda: {"candidates": [{
        "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(data)}]},
    }]})
    with pytest.raises(RuntimeError, match="verify"):
        providers._palm_result(response, ("head_line", "summary"), "invalid", "empty")


def test_low_compatibility_keeps_score_in_perspective():
    band = matching.band_for(12.5)
    assert band["key"] == "below_traditional_minimum"
    assert "18-point" in band["text"] and "discuss" in band["text"]
