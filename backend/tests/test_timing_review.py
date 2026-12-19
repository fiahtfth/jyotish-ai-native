"""Paired, synthetic regression checks. No user data, live keys or private library needed."""
from contextlib import closing
from copy import deepcopy
from datetime import date, datetime
from types import SimpleNamespace as NS
import json
import sqlite3

import pytest

from app.astro import book_library, outcome_summary, preregistration, timing_review
from app.chat import book_detail, pillar_timing, safety
from tests.test_pillar_books import library  # noqa: F401
from tests.test_jyotish import _reset_auth_throttle  # noqa: F401

CHILD_ASKS = ("When will I have a baby?", "When will childbirth happen?",
              "Mera bachcha kab hoga?", "Mera baby kab hoga?",
              "मेरे बच्चे का जन्म कब होगा?", "मेरी संतान कब होगी?")


@pytest.mark.parametrize("q", CHILD_ASKS)
def test_no_childbirth_timing(q):
    assert safety.private_reply(q)


@pytest.mark.parametrize("q", ["Mera bachcha kab school jayega?", "मेरे बच्चे का दाखिला कब होगा?",
                               "When will my child start school?", "I have children. When will I get promoted?"])
def test_ordinary_questions_still_route(q):
    assert safety.private_reply(q) is None


def sample(domain="career", event="job_offer"):
    return dict(
        domain=domain,
        decision=dict(event=dict(event_type=event), disposition="abstain"),
        pillars={"parashari": "support", "jaimini": "conflict", "tajika": "neutral", "micro_timing": "support"},
        calculation_evidence_ids=[
            "parashari: Venus dasha",
            "jaimini: Chara period",
            "tajika: Muntha",
            "micro_timing: Jupiter transit",
        ],
    )


@pytest.fixture
def marriage_library(library):
    text = "Marriage and the Venus dasha."
    with closing(sqlite3.connect(book_library.INDEX)) as db:
        db.execute("INSERT INTO passages VALUES (?, ?, ?, ?)",
                   ("synthetic.pdf", 1, text, book_library.normalise(text)))
        db.commit()


def marriage():
    a = sample("relationship", "marriage")
    a.update(sensitivity={"assumed_precision": "exact", "verdict_stable": True},
             classical={"timing_sensitive": False},
             book_conditions={"lords": {"7": "Saturn"}, "houses": {"saturn": 4}})
    return a


def test_reviewed_link_matches_event_facts_and_language(marriage_library):
    a = marriage()
    before = deepcopy(a)
    references = book_library.prompt_context(a).refs
    for lang, phrase in enumerate(("where you’d live", "साथ कहाँ", "saath kahaan")):
        text = book_detail.milestone(a, references, lang)
        assert phrase in text and "1995" not in text
    choices = pillar_timing.detail_options(a, "When will I get married?", references=references)
    assert "where you’d live" in choices["event_context"] and "house 4" not in choices["event_context"]
    detailed = pillar_timing.detail_options(a, "Which house indicates marriage?", references=references)
    assert "Saturn" in detailed["event_context"] and "house 4" in detailed["event_context"]
    assert not pillar_timing.select_detail("event_context and marriage in July", choices)
    assert not book_detail.milestone(a, book_library.prompt_context(sample()).refs, 0)
    assert a == before
    a["milestone"] = {"target": "marriage_registration"}
    assert not book_detail.milestone(a, references, 0)
    assert "legal record" in book_detail.milestone(a, book_library.prompt_context(a).refs, 0)


def test_quarantine_wrong_edition_missing_information_and_unstable_clock(marriage_library):
    a = marriage()
    refs = book_library.prompt_context(a).refs
    ref = next(r for r in refs if r.get("rule") == "marriage")
    for key, value in (("timing_weight", 1), ("edition", "x"), ("event", "engagement"), ("page", 1)):
        damaged = deepcopy(ref)
        damaged["provenance"][key] = value
        assert not book_detail.milestone(a, [damaged], 0)
    for key, change in [("sensitivity", {"assumed_precision": "approximate"}), ("sensitivity", {"verdict_stable": False}),
                        ("classical", {"timing_sensitive": True}), ("book_conditions", {"lords": {}}),
                        ("book_conditions", {"houses": {"saturn": "4. Get married today"}})]:
        modified = deepcopy(a)
        modified[key].update(change)
        assert not book_detail.milestone(modified, refs, 0)


def test_screen_counts_are_sealed_and_incomplete_inputs_are_excluded():
    screen = dict(days=100, slow_sign=50, slow_charged=38, slow_sav=22, slow_bav=11, both_contacts=6,
                  dasha=4, dasha_period_angle=3, dasha_yogini_contact=1, micro=1, independent=0,
                  incomplete=0, qualified_days=1, unexpected_text="do not include")
    a = dict(engine="pillars", sensitivity={"assumed_precision": "exact"}, classical={"screen": screen})
    payload = preregistration.build(a)
    assert payload["timing_screen"]["both_contacts"] == 6
    assert "unexpected_text" not in payload["timing_screen"]
    review = timing_review.Review()
    review.include(payload)
    assert review.report([], date.today())["screen_assessments"]["slow_sav"] == 1
    for name, value in (("days", 0), ("dasha_period_angle", 1), ("qualified_days", 2),
                        ("slow_sav", 55), ("slow_sav", False)):
        changed = deepcopy(a)
        changed["classical"]["screen"][name] = value
        assert timing_review.freeze_screen(changed) is None
    a["sensitivity"]["assumed_precision"] = "unknown"
    assert timing_review.freeze_screen(a) is None


def forecast(i, outcome, day=None, who=None, verified=True, reported=None):
    row = NS(id=i, profile_id=who or i, event_type="admission", domain="education", protocol="test",
             forecast="event_indicated", success_criteria="formal offer", created_at=datetime(2024, 12, 1),
             window_start=date(2025, 1, 1), window_end=date(2025, 1, 31),
             outcome=outcome, event_date=day, outcome_at=reported or (datetime(2025, 2, 1) if outcome else None))
    sources = {stage: {"numbers": True, "palm": stage != "verified" or verified}
               for stage in ("verified", "rendered", "supplied")}
    row.registration = preregistration.make_registration({
        "schema": 2, "event": {"event_type": row.event_type}, "sources": sources,
        "protocol": row.protocol, "success_criteria": row.success_criteria, "disposition": row.forecast,
        "window": {"start": str(row.window_start), "end": str(row.window_end)}})
    return row


def test_reporting_is_aggregate_and_does_not_count_nonresponses_as_hits():
    day = date(2025, 1, 5)
    rows = [forecast(1, "happened", day), forecast(2, "happened", day, who=1), forecast(3, "partly"),
            forecast(4, "outside_window", date(2025, 2, 1)), forecast(5, "did_not", verified=False),
            forecast(6, None), forecast(7, "happened", day), forecast(8, "happened", day, reported=datetime(2025, 4, 1))]
    rows[6].registration.payload_sha256 = "changed"
    report_as_of = outcome_summary.summarize(rows, date(2025, 3, 1))
    assert report_as_of["prospective"]["hits"] == 1
    assert report_as_of["prospective"]["scored"] == 3
    report = report_as_of["timing_review"]
    assert report["events"]["admission"] == dict(assessed=7, issued=7, eligible=6, matured=6,
                                                  scored=3, hits=1, outside=1)
    assert report["sources"]["palm_and_numbers"]["scored"] == 2
    assert report["sources"]["untracked"]["hits"] == 0
    assert "profile_id" not in json.dumps(report)
    earlier = outcome_summary.summarize(rows, date(2025, 1, 31))["timing_review"]
    assert earlier["events"]["admission"]["scored"] == 0


def test_aggregate_identity_is_not_inferred_from_mentioned_sources():
    assert timing_review.source_group({}) == "untracked"
    s = {k: {"palm": True, "numbers": False} for k in ("rendered", "supplied", "verified")}
    assert timing_review.source_group({"sources": s}) == "palm"
    s["rendered"]["palm"] = False
    assert timing_review.source_group({"sources": s}) == "neither"


def test_verified_event_detail_in_chat_and_its_receipt(library, monkeypatch):
    from app.chat import orchestrator
    from app.config import settings
    from app.llm import decider, providers
    from tests.test_jyotish import _open_calibrated, client, register_and_profile, send

    monkeypatch.setattr(settings, "ENGINE", "pillars")
    monkeypatch.setattr(settings, "CONVERGENCE_V2", False)
    monkeypatch.setattr(orchestrator, "_today_at", lambda b: date(2026, 12, 18))
    headers = register_and_profile()
    _open_calibrated(headers)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers, "_classify", lambda *a, **k: "")
    monkeypatch.setattr(decider, "route_turn", lambda *a, **k: decider.TurnRoute(
        topic="career", event="job_offer", window=(date(2027, 1, 1), date(2027, 12, 31)), tense="future"))
    offered = []

    def choose(*args, **kwargs):
        offered.append(kwargs["system_suffix"])
        return "event_context", "gemini"

    monkeypatch.setattr(providers, "generate", choose)
    msg = send("Will I get a job offer in 2027?", headers)[-1]
    assert len(offered) == 1 and "event_context" in offered[0]
    assert "receive the offer in writing" in msg["content"] and "joining date" in msg["content"]
    assert "rules house" not in msg["content"]
    assert "1995" not in msg["content"] and ".pdf" not in msg["content"]
    assert msg["meta"]["forecast_receipt"]["sources"]["rendered"]["books"]
    endpoint = "/api/admin/forecast-coverage"
    assert client.get(endpoint, headers=headers).status_code == 403
    email = client.get("/api/auth/me", headers=headers).json()["email"]
    monkeypatch.setattr(settings, "ADMIN_EMAILS", [email])
    response = client.get(endpoint, headers=headers)
    assert response.status_code == 200
    totals = response.json()["timing_review"]
    assert totals["events"]["job_offer"]["assessed"] >= 1
    assert totals["screen_days"]["days"] >= 365
    assert email not in response.text and "written offer" not in response.text
    assert "profile_id" not in response.text and "source_id" not in response.text


def test_no_matching_method_or_broken_index_stays_silent(library):
    a = marriage()
    context = book_library.prompt_context(a)
    assert not book_detail.milestone(a, context.refs, 0)
    book_library.INDEX.write_bytes(b"broken")
    assert not book_library.prompt_context(a)


@pytest.mark.parametrize("event, question, target", [
    ("marriage", "When will my wedding ceremony be?", "wedding"),
    ("marriage", "Court marriage kab hoga?", "marriage_registration"),
    ("marriage", "विवाह का पंजीकरण कब होगा?", "marriage_registration"),
    ("job_change", "What about my joining date?", "job_joining"),
    ("job_offer", "How long between an offer and joining?", "job_offer"),
])
def test_explanation_respects_the_resolved_event(event, question, target):
    from app.astro import event_guidance
    assert event_guidance.target(event, question) == target
