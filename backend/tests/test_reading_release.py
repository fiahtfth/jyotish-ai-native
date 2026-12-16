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
