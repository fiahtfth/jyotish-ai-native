"""Per-user daily chat question quota."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.config import settings
from app.db import DailyQuestionUsage, PredictionRecord, SessionLocal, User, _utcnow
from tests.test_jyotish import client, register_and_profile, _parse_sse  # noqa: F401


@pytest.fixture
def limit_three(monkeypatch):
    monkeypatch.setattr(settings, "DAILY_QUESTION_LIMIT", 3)


def _user_id(h):
    return client.get("/api/auth/me", headers=h).json()["id"]


def _usage_rows(h):
    db = SessionLocal()
    try:
        return list(db.query(DailyQuestionUsage)
                    .filter(DailyQuestionUsage.user_id == _user_id(h))
                    .order_by(DailyQuestionUsage.day))
    finally:
        db.close()


def _today_count(h):
    today = datetime.now(timezone.utc).date()
    return sum(int(r.count or 0) for r in _usage_rows(h) if r.day == today)


def _post(text, h, stream=False):
    return client.post(f"/api/chat/{'stream' if stream else 'send'}", json={"text": text}, headers=h)


def test_successful_answers_increment_and_report_remaining(limit_three):
    h = register_and_profile()
    for remaining in (2, 1, 0):
        r = _post("What is my Moon sign?", h)
        assert r.status_code == 200, r.text
        assert r.headers["x-questions-remaining"] == str(remaining)
    rows = _usage_rows(h)
    assert len(rows) == 1 and rows[0].count == 3


def test_stream_done_reports_remaining(limit_three):
    h = register_and_profile()
    events = _parse_sse(_post("What is my Moon sign?", h, stream=True))
    done = events[-1]
    assert done["type"] == "done"
    assert done["questions_remaining"] == 2
    assert _today_count(h) == 1


def test_at_limit_returns_429_without_processing_message(limit_three):
    h = register_and_profile()
    for _ in range(3):
        assert _post("What is my Moon sign?", h).status_code == 200
    r = _post("a completely new question at the limit", h)
    assert r.status_code == 429
    assert r.json()["detail"] == ("You've used today's 3 questions. Come back tomorrow — "
                                  "a fresh set unlocks at midnight UTC.")
    history = client.get("/api/chat/history", headers=h).json()
    assert all(m["content"] != "a completely new question at the limit" for m in history)
    stream_r = _post("another question at the limit", h, stream=True)
    assert stream_r.status_code == 429
    assert stream_r.json()["detail"] == r.json()["detail"]
    assert _today_count(h) == 3


def test_failed_generation_does_not_consume_quota(limit_three, monkeypatch):
    from app.llm import providers

    def failing_generate(*args, **kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr(providers, "generate", failing_generate)
    h = register_and_profile()
    events = _parse_sse(_post("how is my career going to be in 2027?", h, stream=True))
    assert events[-1]["type"] == "error"
    assert _today_count(h) == 0


def test_provider_failure_notice_does_not_consume_quota(limit_three, monkeypatch):
    from app.llm import providers
    monkeypatch.setattr(providers, "generate", lambda *a, **k: (providers.OFFLINE_MESSAGE, "offline"))
    h = register_and_profile()
    r = _post("how is my career going to be in 2027?", h)
    assert r.status_code == 200, r.text
    assert r.json()[-1]["content"] == providers.OFFLINE_MESSAGE
    assert _today_count(h) == 0


def test_followup_option_answer_does_not_consume_quota(limit_three):
    h = register_and_profile()
    client.get("/api/chat/history", headers=h)
    uid = _user_id(h)
    db = SessionLocal()
    try:
        user = db.get(User, uid)
        user.prediction_followups = True
        prof = user.profiles[0]
        conv = next(c for c in user.conversations if c.profile_id == prof.id)
        yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
        rec = PredictionRecord(
            profile_id=prof.id, domain="career", question="Will the job change happen?",
            window_start=yesterday - timedelta(days=10), window_end=yesterday,
            convergence="test", forecast="event_indicated", followup_asked_at=_utcnow())
        db.add(rec)
        db.flush()
        assistant = next(m for m in reversed(conv.messages) if m.role == "assistant")
        meta = json.loads(assistant.meta_json or "{}")
        meta["followup"] = {"id": rec.id, "options": ["It happened", "Partly", "It didn't happen",
                                                       "Outside the window", "Not sure"]}
        assistant.meta_json = json.dumps(meta)
        db.commit()
    finally:
        db.close()

    before = _today_count(h)
    r = _post("It happened", h)
    assert r.status_code == 200, r.text
    assert _today_count(h) == before


def test_new_utc_day_resets_quota(limit_three):
    h = register_and_profile()
    for _ in range(3):
        assert _post("What is my Moon sign?", h).status_code == 200
    db = SessionLocal()
    try:
        row = db.query(DailyQuestionUsage).filter(DailyQuestionUsage.user_id == _user_id(h)).one()
        row.day = row.day - timedelta(days=1)
        db.commit()
    finally:
        db.close()

    r = _post("What is my Moon sign?", h)
    assert r.status_code == 200, r.text
    counts = sorted((row.day.isoformat(), row.count) for row in _usage_rows(h))
    assert [count for _, count in counts] == [3, 1]
