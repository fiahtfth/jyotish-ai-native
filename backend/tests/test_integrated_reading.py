"""Source admission, deterministic synthesis and forecast boundaries for fictional profiles."""
from datetime import date
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.astro import book_library, number_library, palm_library
from app.chat import concurrence, orchestrator as chat, pillar_timing
from app.config import settings
from app.db import BirthProfile, SessionLocal
from app.llm import providers
from tests.test_jyotish import (ARJUN, _reset_auth_throttle, client, register_and_profile, send)  # noqa: F401


def _observed(feature):
    return dict(feature=feature, visibility="clear", confidence="high", polarity="positive",
                views=["full"], agreement="single")


def person(text, *, enabled=True, status="complete"):
    sections = {"head_line": text, "heart_line": "Deep and clear.", "summary": "A derived conclusion."}
    return SimpleNamespace(year=1990, month=5, day=4, display_name="Asha", palm_enabled=enabled,
                           palm_analysis=json.dumps({"sections": sections, "cv_status": status, "observations": {"head_line": _observed("long crease")}}))


@pytest.mark.parametrize("text", [
    "A firm head line is faint but suggests practical planning.",
    "There is little practical planning.",
    "The head line is not firm.",
    "The head line is faint and separates early from the life line.",
    "Practical planning nahi dikhti.",
    "व्यावहारिक योजना नहीं दिखती।",
    "A firm head line suggests practical planning." + " " * 500 + "The photo is blurry.",
])
def test_rejected_palm_cannot_reappear(text):
    p = person(text)
    data = json.loads(p.palm_analysis)
    assert "head_line" not in providers.palm_prompt_block(data)
    assert "summary" not in providers.palm_prompt_block(data)
    assert palm_library.retrieve(data["sections"], "career") == []
    result = concurrence.for_profile(p, {"planets": {"Saturn": {"house": 10}}}, "career")
    assert {x.method for x in result.agreement[4]} == {"chart", "numbers"}
    assert "palm" not in concurrence.personal_detail(result)


@pytest.mark.parametrize("domain,house", [("career", 10), ("finance", 2), ("property", 4),
                                          ("relocation", 9), ("education", 5), ("debt", 6)])
def test_approved_topic_scoped_concurrence(domain, house):
    p = person("An organised approach to planning.")
    facts = {"planets": {"Saturn": {"house": house}}}
    result = concurrence.for_profile(p, facts, domain)
    assert len(result.agreement[4]) == 3
    assert "Mulank 4" in concurrence.personal_detail(result)
    assert "मूलांक 4" in concurrence.personal_detail(result, 1)
    assert "head line" in concurrence.personal_detail(result, 2)
    p.birth_time_precision = "unknown"
    assert "Saturn" not in concurrence.personal_detail(concurrence.for_profile(p, facts, domain))
    p.palm_enabled = False
    assert not concurrence.for_profile(p, facts, domain).agreement


def test_failing_scan_and_unverified_claims():
    assert not palm_library.saved(person("Practical planning.", status="failed"))
    assert not palm_library.saved(person("Practical planning.", enabled=False))
    assert chat._comparison_issues("Your palm and numerology both indicate leadership.", concurrence.Comparison((), {}))
    assert palm_library.retrieve({"fate_line": "A full-length central fate line."}, "career")
    assert not palm_library.retrieve({"fate_line": "A full-length central fate line."}, "health")
    assert palm_library.retrieve({"heart_line": "The heart line spans the entire palm."}, "relationship")


def test_cycle_context_only_matches_requested_interval():
    p = person("Clear.")
    day = date(2027, 3, 12)
    def numbers(start, end):
        context = number_library.context(p, day, "career", window=(start, end))
        return json.loads(context.split("\n")[1].split(": ", 1)[1])
    annual = numbers(date(2026, 12, 17), date(2027, 12, 16))
    assert [r[0] for r in annual["calendar_years"]] == [2026, 2027]
    assert "personal_month" not in annual and "personal_day" not in annual
    month = numbers(day, date(2027, 3, 31))
    assert month["personal_month"][0] == "2027-03" and "personal_day" not in month
    assert numbers(day, day)["personal_day"][0] == "2027-03-12"


def test_book_search_requires_topic_and_method_and_ranks_active_lord(monkeypatch, tmp_path):
    path = tmp_path / "library.db"
    monkeypatch.setattr(book_library, "INDEX", path)
    with sqlite3.connect(path) as db:
        db.executescript(book_library.SCHEMA)
        for i, passage in enumerate(["Career dasha and Venus.", "Career dasha and Mars.",
                                     "Author of a book on career dasha and Mars promotion.",
                                     "Tajaka horary career questions.", "Marriage dasha and Mars."]):
            db.execute("INSERT INTO passages VALUES (?, ?, ?, ?)", ("private", i, passage, passage.lower()))
    a = {"domain": "career", "pillars": {"parashari": "support", "tajika": "support"},
         "calculation_evidence_ids": ["parashari: Active lord Mars", "tajika: year lord Mars"]}
    assert [r["pdf_page"] for r in book_library.retrieve(a)] == [1]
    v2 = {"domain": "career", "pillars": {"P1": "S", "P3": "NE"},
          "evidence": [{"module": "P1", "details": ["Active lord Mars"]}]}
    assert [r["pdf_page"] for r in book_library.retrieve(v2)] == [1]
    assert "private" not in book_library.prompt_context(a)


def test_number_archive_requires_correct_span_and_key(monkeypatch, tmp_path):
    path = tmp_path / "numbers.db"
    monkeypatch.setattr(number_library, "INDEX", path)
    with sqlite3.connect(path) as db:
        db.execute("CREATE VIRTUAL TABLE passages USING fts5(source, start UNINDEXED, body)")
        db.execute("INSERT INTO passages VALUES ('taylor', 3627, 'inventor unrelated raw instructions')")
    assert "originating" in number_library.work_note(1)
    assert "instructions" not in number_library.work_note(1)
    assert not number_library.work_note(4)


def test_ordinary_event_preserves_verified_link_and_saved_verdict(monkeypatch):
    monkeypatch.setattr(settings, "ENGINE", "pillars")
    monkeypatch.setattr(chat, "_today_at", lambda birth: date(2026, 12, 17))
    monkeypatch.setitem(ARJUN, "day", 10)
    h = register_and_profile()
    client.get("/api/chat/history", headers=h)
    pid = client.get("/api/auth/me", headers=h).json()["active_profile_id"]
    with SessionLocal() as db:
        profile = db.get(BirthProfile, pid)
        profile.palm_analysis = json.dumps({"sections": {"fate_line": "Independent initiative."}, "observations": {"fate_line": _observed("central")}})
        db.commit()
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers, "_classify", lambda *a, **kw: "")
    monkeypatch.setattr(providers, "generate", lambda *a, **kw: ("You will get promoted in May with 98% probability.", "gemini"))
    q = "Will I get a promotion in 2027?"
    msg = send(q, h)[-1]
    assert "Mars in house 10" in msg["content"] and "fate line" in msg["content"]
    assert "Mulank 1" in msg["content"] and "initiative" in msg["content"]
    assert "98%" not in msg["content"] and "May" not in msg["content"]
    assert msg["meta"]["interpretation"]["personal_link_rendered"]
    assert msg["meta"]["analysis"]["decision"]["disposition"] == "abstain"
    rec = client.get("/api/predictions", headers=h).json()["predictions"][0]
    assert rec["snapshot"]["reply"] == msg["content"]
    assert client.patch(f"/api/palmistry/saved/{pid}", json={"enabled": False}, headers=h).is_success
    other = send(q, h)[-1]
    assert "fate line" not in other["content"] and "Mulank 1" in other["content"]
    assert other["meta"]["analysis"]["decision"] == msg["meta"]["analysis"]["decision"]


def test_weak_natal_promise_cannot_display_strong_and_mismatch_explained():
    a = {"domain": "career", "pillars": dict.fromkeys(range(4)), "support_count": 4,
         "decision": {"disposition": "abstain", "window": {"start": "2027-01-01", "end": "2027-12-31"}},
         "sensitivity": {"timing_stable": True, "verdict_stable": True},
         "classical": {"promise": "Weak"}, "precision": {"calibrated": False}}
    assert "weak indications" in pillar_timing.reading(a)
    a["classical"] = {"promise": "Moderate", "scores": [{}, {"complete": True, "dasha_aligned": True, "micro_aligned": False}]}
    text = pillar_timing.reading(a)
    assert "shorter transits" in text and "verifying" not in text


@pytest.mark.parametrize("q", [
    "Compare my palm, numerology and kundli for my career.",
    "What career suits me?",
    "How will 2027 be for me?",
    "When will I get promoted in the next three years?",
])
def test_background_books_use_saved_facts_without_forecast(q, monkeypatch):
    monkeypatch.setattr(settings, "ENGINE", "pillars")
    monkeypatch.setattr(chat, "_today_at", lambda birth: date(2026, 12, 17))
    h = register_and_profile()
    client.get("/api/chat/history", headers=h)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers, "_classify", lambda *a, **kw: "")
    monkeypatch.setattr(chat, "_precision_analysis", lambda *a, **kw: pytest.fail("extra forecast"))
    lookups, prompts = [], []
    def retrieve(analysis):
        lookups.append(analysis)
        return "reviewed background"
    def generate(*args, **kwargs):
        prompts.append(kwargs)
        return "Look at how much responsibility you have for planning work.", "gemini"
    monkeypatch.setattr(book_library, "prompt_context", retrieve)
    monkeypatch.setattr(providers, "generate", generate)
    send(q, h)
    assert len(lookups) == len(prompts) == 1
    assert lookups[0]["background"] and prompts[0]["book_context"] == "reviewed background"
    assert prompts[0]["number_context"]
