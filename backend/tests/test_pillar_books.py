"""Book retrieval reads completed four-pillar results without changing the forecast."""
from contextlib import closing
from copy import deepcopy
from datetime import date
import sqlite3
from unittest.mock import Mock

import pytest

from app.astro import book_library as books, core, prediction
from app.chat import orchestrator as chat
from app.config import settings
from app.llm import providers
from tests.test_jyotish import (_open_calibrated, _reset_auth_throttle,  # noqa: F401
                                client, register_and_profile, send)


@pytest.fixture
def library(monkeypatch, tmp_path):
    monkeypatch.setattr(books, "INDEX", tmp_path / "library.db")
    with closing(sqlite3.connect(books.INDEX)) as db:
        db.executescript(books.SCHEMA)
        for i, passage in enumerate([
                "Career dasha and Saturn bring responsibility.",
                "Career Jaimini karaka and professional growth.",
                "Career Muntha in the annual chart.",
                "Jupiter and Saturn transit during a promotion.",
                "Marriage and the tenth house in a Jaimini reading.",
                "Generic promotion advice without a method.",
                "Health indicators in the dasha.",
                "दशा और नौकरी का संबंध।"]):
            db.execute("INSERT INTO passages VALUES (?, ?, ?, ?)",
                       (f"private-{i}.pdf", i, passage, books.normalise(passage)))
        db.commit()


def test_results_drive_lookup_without_mutating_them(library, monkeypatch):
    analysis = {"domain": "career", "decision": {"event": {"event_type": "promotion"}},
                "pillars": {"parashari": "support", "jaimini": "conflict",
                            "tajika": "neutral", "micro_timing": "support"},
                "calculation_evidence_ids": ["parashari: Saturn strong in shadbala",
                    "jaimini: Chara dasha conflict", "tajika: Muntha", "micro_timing: Jupiter transit"]}
    original = deepcopy(analysis)
    hits = books.retrieve(analysis)
    assert hits[0]["method"] == "jaimini"
    assert {p["method"] for p in hits} == set(analysis["pillars"])
    assert {p["pdf_page"] for p in hits} == {0, 1, 2, 3}
    context = books.prompt_context(analysis)
    assert "private-" not in context and "Chara dasha conflict" in context
    assert analysis == original
    analysis["pillars"]["jaimini"] = "unavailable"
    assert "Career Jaimini" not in books.prompt_context(analysis)
    assert not books.prompt_context({**analysis, "domain": "health"})
    assert not books.prompt_context({**analysis, "pillars": {}})
    books.INDEX.write_bytes(b"damaged index")
    assert not books.prompt_context(analysis)
    monkeypatch.setattr(books, "INDEX", books.INDEX.with_name("missing.db"))
    assert not books.prompt_context(analysis)


@pytest.mark.parametrize("issued,model_text,provider,used", [
    (False, "Career growth looks more supported than a formal title change.", "gemini", True),
    (False, "Connection failed", "offline", False),
    (True, "Extra responsibility can precede formal recognition.", "gemini", True),
    (True, "Your promotion will happen in November.", "gemini", False),
    (True, "See Saravali for details.", "gemini", False),
    (True, "Connection failed", "offline", False),
])
def test_one_analysis_one_lookup_and_locked_decision(
        library, monkeypatch, issued, model_text, provider, used):
    monkeypatch.setattr(settings, "ENGINE", "pillars")
    monkeypatch.setattr(chat, "_today_at", lambda birth: date(2026, 12, 15))
    h = register_and_profile()
    _open_calibrated(h)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers, "_classify", lambda *a, **kw: "")
    monkeypatch.setattr(core, "answer", lambda *a, **kw: pytest.fail("unexpected second engine"))
    run = chat._precision_analysis
    frozen = []

    def compute(*args, **kwargs):
        analysis, prec = run(*args, **kwargs)
        decision = analysis["decision"]
        if issued:
            decision.update(disposition="event_indicated", reasons=[],
                            window={"start": "2027-03-03", "end": "2027-03-10"})
        else:
            decision["disposition"] = "abstain"
        frozen.append(deepcopy(decision))
        return analysis, prec

    lookup = Mock(wraps=books.retrieve)
    model = Mock(return_value=(model_text, provider))
    monkeypatch.setattr(chat, "_precision_analysis", compute)
    monkeypatch.setattr(books, "retrieve", lookup)
    monkeypatch.setattr(providers, "generate", model)
    out = send("Will I get a promotion in my career in 2027?", h)[-1]
    analysis = out["meta"]["analysis"]
    assert frozen == [analysis["decision"]]
    assert len(analysis["pillars"]) == 4
    assert lookup.call_count == model.call_count == 1
    prompt = model.call_args.kwargs
    assert prompt["analysis"] is lookup.call_args.args[0]
    assert "ASTROLOGY BOOK EXCERPTS" in prompt["book_context"]
    assert "private-" not in out["content"] and "ASTROLOGY BOOK EXCERPTS" not in str(out)
    assert (model_text in out["content"]) == used
    assert bool(out["meta"].get("book_context_used")) == used
    if issued:
        assert "facts" not in prompt
        base = prediction.issued_reading(analysis)
        assert out["content"] == base + ("\n\n" + model_text if used else "")
    stored = client.get("/api/predictions", headers=h).json()["predictions"][0]
    assert stored["snapshot"]["analysis"]["decision"] == frozen[0]
    assert stored["snapshot"]["reply"] == out["content"]


@pytest.mark.parametrize("with_books", [True, False])
def test_saved_palm_refines_issued_event_without_retiming(library, monkeypatch, with_books):
    import json
    from app.db import BirthProfile, SessionLocal
    monkeypatch.setattr(settings, "ENGINE", "pillars")
    monkeypatch.setattr(chat, "_today_at", lambda birth: date(2026, 12, 15))
    h = register_and_profile()
    _open_calibrated(h)
    pid = client.get("/api/auth/me", headers=h).json()["active_profile_id"]
    with SessionLocal() as db:
        db.get(BirthProfile, pid).palm_analysis = json.dumps(
            {"hand": "left", "sections": {"head_line": "A long, clear line suggests patience."},
             "observations": {"head_line": {"feature": "long clear crease", "confidence": "high",
                "polarity": "positive", "visibility": "clear", "views": ["full"], "agreement": "single"}}})
        db.commit()
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers, "_classify", lambda *a, **kw: "")
    if not with_books:
        monkeypatch.setattr(books, "prompt_context", lambda a: "")
    original = chat._precision_analysis
    def issued(*args, **kwargs):
        analysis, prec = original(*args, **kwargs)
        analysis["decision"].update(disposition="event_indicated", reasons=[],
                                    window={"start": "2027-03-03", "end": "2027-03-10"})
        return analysis, prec
    monkeypatch.setattr(chat, "_precision_analysis", issued)
    line = ("Your palm’s head line suggests patience as responsibilities grow."
            if with_books else "Your palm guarantees a promotion in November.")
    model = Mock(return_value=(line, "gemini"))
    monkeypatch.setattr(providers, "generate", model)
    out = send("Will I get a promotion in my career in 2027?", h)[-1]
    model.assert_called_once()
    prompt = model.call_args.kwargs
    assert "long, clear line" in prompt["palm_context"]
    assert "NUMEROLOGY" in prompt["number_context"] and "palm evidence" in prompt["number_context"]
    assert bool(prompt["book_context"]) == with_books
    analysis = out["meta"]["analysis"]
    assert analysis["decision"]["window"]["start"] == "2027-03-03"
    assert out["content"] == prediction.issued_reading(analysis) + ("\n\n" + line if with_books else "")
    assert bool(out["meta"].get("book_context_used")) == with_books


def test_offer_concepts_and_unverified_placement(library):
    with closing(sqlite3.connect(books.INDEX)) as db:
        db.execute("DELETE FROM passages")
        for i, passage in enumerate(["Saturn in the 8th house career dasha appointment letter",
                                     "Denial of appointment in Saturn dasha", "नियुक्ति और दशा"]):
            db.execute("INSERT INTO passages VALUES (?, ?, ?, ?)",
                       (f"private-{i}.pdf", i, passage, books.normalise(passage)))
        db.commit()
    analysis = {"domain":"career", "decision":{"event":{"event_type":"job_offer"}},
                "pillars":{"parashari":"support"}, "calculation_evidence_ids":["parashari: Saturn dasha"]}
    result = books.prompt_context(analysis)
    assert "नियुक्ति" in result and "8th" not in result and "Denial" not in result
    assert len(result.refs) == 1 and result.refs[0]["hash"] not in result
