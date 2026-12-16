"""Regression cases for private inputs, completion and saved sources."""
from datetime import date
from types import SimpleNamespace

from app.astro.outcome_summary import summarize
from app.db import BirthProfile, SessionLocal
from app.llm import providers
from tests.test_jyotish import client, register_and_profile, _reset_auth_throttle  # noqa: F401


def test_incomplete_provider_answer_is_free(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 50)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    monkeypatch.setattr(providers, "generate", lambda *args, **kwargs: ("Achha, let us look at what", "gemini"))
    h = register_and_profile()
    result = client.post("/api/chat/send", json={"text": "What are my career strengths?"}, headers=h)
    assert result.status_code == 200
    assert result.headers["x-credits-remaining"] == "50"
    assert "Achha, let us look at what" not in result.text


def test_phone_redaction_in_ordinary_question():
    headers = register_and_profile()
    client.post("/api/chat/send", json={"text": "Is 1234567890 lucky for me?"}, headers=headers)
    history = client.get("/api/chat/history", headers=headers)
    assert history.status_code == 200 and "1234567890" not in history.text


def test_saved_palm_permissions_and_entitlement():
    headers = register_and_profile()
    other = register_and_profile()
    pid = client.get("/api/auth/me", headers=headers).json()["active_profile_id"]
    url = f"/api/palmistry/saved/{pid}"
    with SessionLocal() as db:
        row = db.get(BirthProfile, pid)
        row.palm_analysis = '{"sections":{"head_line":"Practical planning."}}'
        row.palm_scan_used = True
        db.commit()
    assert client.delete(url, headers=other).status_code == 404
    response = client.patch(url, json={"enabled": False}, headers=headers)
    assert response.status_code == 200
    assert response.json() == {"has_palm": True, "palm_enabled": False, "palm_scan_used": True}
    for _ in range(2):
        deleted = client.delete(url, headers=headers)
        assert deleted.json() == {"has_palm": False, "palm_enabled": False, "palm_scan_used": True}


def test_abstention_coverage_is_not_outcome_accuracy():
    row = SimpleNamespace(forecast="abstain", domain="career", snapshot_json="{}")
    stats = summarize([row] * 14, date(2026, 12, 17))
    assert stats["recorded_assessments"] == 14
    assert stats["issued_share_of_recorded_assessments"] == 0
    assert stats["outcome_counts"] == {}


def test_verifier_handles_inverse_and_mixed_frame_claims():
    from app.astro.verify import _house_positions

    assert list(_house_positions("The tenth house contains Saturn.")) == [("Saturn", 10, "d1")]
    assert set(_house_positions("In D1, Saturn sits in the tenth house and in D9 Venus is in the fourth house.")) == {
        ("Saturn", 10, "d1"), ("Venus", 4, "d9"),
    }


def test_named_methods_cannot_claim_unsupported_agreement():
    from app.chat.concurrence import Comparison, Evidence
    from app.chat.orchestrator import _comparison_issues

    text = "Kundali, palmistry and numerology agree on leadership."
    chart = Evidence("chart", "D1.Mars.house.10", 1)
    numbers = Evidence("numbers", "mulank", 1)
    assert _comparison_issues(text, Comparison((chart, numbers), {1: (chart, numbers)}))
    palm = Evidence("palm", "palm.fate_line", 1)
    shared = Comparison((chart, palm, numbers), {1: (chart, palm, numbers)})
    assert _comparison_issues(text, shared)
    assert _comparison_issues("Your Kundali and palm reading point to the same practical strength: steady planning.",
                              Comparison((chart, palm), {}))
    assert not _comparison_issues("Kundali, palmistry and numerology agree on initiative.", shared)
    assert not _comparison_issues("The chart and birth numbers agree on initiative.",
                                  Comparison((chart, numbers), {1: (chart, numbers)}))


def test_combined_question_delivers_requested_grid():
    headers = register_and_profile()
    result = client.post("/api/chat/send", json={
        "text": "Compare my Lo Shu grid with my Kundali for career", "language": "en",
    }, headers=headers)
    assert result.status_code == 200
    text = result.json()[-1]["content"]
    assert "Lo Shu" in text and "Missing" in text and "Repeated" in text and "99" in text


def test_combined_grid_only_sends_relevant_methods(monkeypatch):
    from app.config import settings

    headers = register_and_profile()
    pid = client.get("/api/auth/me", headers=headers).json()["active_profile_id"]
    with SessionLocal() as db:
        db.get(BirthProfile, pid).palm_analysis = '{"sections":{"head_line":"Practical planning."}}'
        db.commit()
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers, "_classify", lambda *args, **kwargs: "")
    seen = []
    def generated(*args, **kwargs):
        seen.append(kwargs)
        return "Your grid highlights initiative, while your chart emphasizes consistency.", "gemini"
    monkeypatch.setattr(providers, "generate", generated)
    result = client.post("/api/chat/send", json={
        "text": "Compare my Lo Shu grid with my Kundali for career", "language": "en",
    }, headers=headers)
    assert result.status_code == 200
    assert len(seen) == 1
    assert "Requested Lo Shu facts" in seen[0]["number_context"]
    assert not seen[0].get("palm_context")
    text = result.json()[-1]["content"]
    assert "99" in text and "palm" not in text.casefold() and "birth numbers" not in text


def test_two_fictional_profiles_keep_palm_state_and_credits_scoped(monkeypatch):
    from app.config import settings
    from tests.test_jyotish import ARJUN

    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 50)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    headers = register_and_profile()
    main_id = client.get("/api/auth/me", headers=headers).json()["active_profile_id"]
    with SessionLocal() as db:
        profile = db.get(BirthProfile, main_id)
        profile.palm_analysis = '{"sections":{"head_line":"Structured thinking."}}'
        profile.palm_scan_used = True
        db.commit()
    other = {**ARJUN, "display_name": "Meera", "relation": "spouse", "year": 1992,
             "day": 29, "month": 2, "birth_time_precision": "unknown", "permission_confirmed": True}
    inserted = client.post("/api/profiles", json=other, headers=headers)
    assert inserted.status_code == 200, inserted.text
    other_id = inserted.json()["id"]
    profiles = {entry["id"]: entry for entry in client.get("/api/profiles", headers=headers).json()}
    assert profiles[main_id]["has_palm"] and profiles[main_id]["palm_scan_used"]
    assert not profiles[other_id]["has_palm"]
    assert client.post("/api/chat/send", json={"text": "My Mulank", "profile_id": main_id},
                       headers=headers).status_code == 409
    lookup = client.post("/api/chat/send", json={"text": "मेरा मूलांक क्या है?", "language": "hi",
                                               "profile_id": other_id}, headers=headers)
    assert lookup.status_code == 200 and lookup.headers["x-credits-remaining"] == "50"
    assert "29 → 11 → 2" in lookup.json()[-1]["content"]
    assert client.post(f"/api/profiles/{main_id}/activate", headers=headers).json()["has_palm"]
    path = "/api/numerology"
    args = {"profile_id": main_id, "partner_id": other_id}
    pair = client.post(path, json=args, headers=headers)
    assert pair.status_code == 200 and pair.json()["compatibility"]
    revoked = client.put(f"/api/profiles/{other_id}/permission",
                         json={"permission_confirmed": False}, headers=headers)
    assert revoked.status_code == 200
    assert client.post(path, json=args, headers=headers).status_code == 409
