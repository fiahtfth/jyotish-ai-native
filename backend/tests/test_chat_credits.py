"""Two-bucket chat credits: lazy daily grants, expiry, charging and audit rows."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.config import settings
from app.db import CreditBalance, CreditTransaction, Message, PredictionRecord, SessionLocal, User, _utcnow
from tests.test_jyotish import client, register_and_profile, _parse_sse, _reset_auth_throttle  # noqa: F401


@pytest.fixture
def credits(monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 30)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)


def _today():
    return datetime.now(timezone.utc).date()


def _user_id(h):
    return client.get("/api/auth/me", headers=h).json()["id"]


def _balance(h):
    db = SessionLocal()
    try:
        row = db.get(CreditBalance, _user_id(h))
        return None if row is None else (row.free_credits, row.paid_credits, row.last_grant_day)
    finally:
        db.close()


def _txs(h):
    db = SessionLocal()
    try:
        return [(r.kind, r.amount, r.bucket, r.balance_free_after, r.balance_paid_after)
                for r in db.query(CreditTransaction)
                .filter(CreditTransaction.user_id == _user_id(h))
                .order_by(CreditTransaction.id)]
    finally:
        db.close()


def _post(text, h, stream=False):
    return client.post(f"/api/chat/{'stream' if stream else 'send'}", json={"text": text}, headers=h)


def test_daily_grant_is_lazy_once_per_day_and_successes_charge(credits):
    h = register_and_profile()
    assert _balance(h) is None

    r = _post("What is my Moon sign?", h)
    assert r.status_code == 200, r.text
    assert r.headers["x-credits-remaining"] == "20"
    assert _balance(h) == (20, 0, _today())

    r = _post("What is my Moon sign?", h)
    assert r.status_code == 200, r.text
    assert r.headers["x-credits-remaining"] == "10"
    rows = _txs(h)
    assert [row[0] for row in rows] == ["daily_grant", "question_charge", "question_charge"]
    assert rows[0][1:] == (30, "free", 30, 0)
    assert rows[1][1:] == (-10, "free", 20, 0)
    assert rows[2][1:] == (-10, "free", 10, 0)


def test_stream_done_reports_credits_remaining(credits):
    h = register_and_profile()
    events = _parse_sse(_post("What is my Moon sign?", h, stream=True))
    done = events[-1]
    assert done["type"] == "done"
    assert done["credits_remaining"] == 20
    assert "questions_remaining" not in done
    assert _balance(h)[0] == 20


def test_insufficient_credits_returns_429_without_processing_message(credits):
    h = register_and_profile()
    for _ in range(3):
        assert _post("What is my Moon sign?", h).status_code == 200
    assert _balance(h)[:2] == (0, 0)

    r = _post("a completely new question without credits", h)
    assert r.status_code == 429
    assert r.json()["detail"] == "You're out of credits for today — 30 fresh credits arrive at midnight UTC."
    history = client.get("/api/chat/history", headers=h).json()
    assert all(m["content"] != "a completely new question without credits" for m in history)

    stream_r = _post("another question without credits", h, stream=True)
    assert stream_r.status_code == 429
    assert stream_r.json()["detail"] == r.json()["detail"]
    assert _balance(h)[:2] == (0, 0)
    assert [row[0] for row in _txs(h)].count("question_charge") == 3


def test_free_remainder_expires_on_new_utc_day_but_paid_never_expires(credits):
    h = register_and_profile()
    uid = _user_id(h)
    yesterday = _today() - timedelta(days=1)
    db = SessionLocal()
    try:
        db.add(CreditBalance(user_id=uid, free_credits=20, paid_credits=5, last_grant_day=yesterday))
        db.commit()
    finally:
        db.close()

    r = _post("What is my Moon sign?", h)
    assert r.status_code == 200, r.text
    assert _balance(h) == (20, 5, _today())
    rows = _txs(h)
    assert [row[0] for row in rows] == ["free_expire", "daily_grant", "question_charge"]
    assert rows[0][1:] == (-20, "free", 0, 5)
    assert rows[1][1:] == (30, "free", 30, 5)
    assert rows[2][1:] == (-10, "free", 20, 5)


def test_question_charges_free_bucket_before_paid_bucket(credits):
    h = register_and_profile()
    uid = _user_id(h)
    db = SessionLocal()
    try:
        db.add(CreditBalance(user_id=uid, free_credits=5, paid_credits=20, last_grant_day=_today()))
        db.commit()
    finally:
        db.close()

    r = _post("What is my Moon sign?", h)
    assert r.status_code == 200, r.text
    assert r.headers["x-credits-remaining"] == "15"
    assert _balance(h)[:2] == (0, 15)
    rows = _txs(h)
    assert [row[0] for row in rows] == ["question_charge", "question_charge"]
    assert rows[0][1:] == (-5, "free", 0, 20)
    assert rows[1][1:] == (-5, "paid", 0, 15)


def test_failed_generation_does_not_charge_credits(credits, monkeypatch):
    from app.llm import providers

    def failing_generate(*args, **kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr(providers, "generate", failing_generate)
    h = register_and_profile()
    events = _parse_sse(_post("how is my career going to be in 2027?", h, stream=True))
    assert events[-1]["type"] == "error"
    assert _balance(h)[:2] == (30, 0)
    assert "question_charge" not in [row[0] for row in _txs(h)]


def test_provider_failure_notice_does_not_charge_credits(credits, monkeypatch):
    from app.llm import providers
    monkeypatch.setattr(providers, "generate", lambda *a, **k: (providers.OFFLINE_MESSAGE, "offline"))
    h = register_and_profile()
    r = _post("how is my career going to be in 2027?", h)
    assert r.status_code == 200, r.text
    assert r.json()[-1]["content"] == providers.OFFLINE_MESSAGE
    assert _balance(h)[:2] == (30, 0)
    assert "question_charge" not in [row[0] for row in _txs(h)]


def test_followup_option_answer_does_not_charge_credits(credits):
    h = register_and_profile()
    client.get("/api/chat/history", headers=h)
    uid = _user_id(h)
    db = SessionLocal()
    try:
        user = db.get(User, uid)
        user.prediction_followups = True
        prof = user.profiles[0]
        conv = next(c for c in user.conversations if c.profile_id == prof.id)
        yesterday = _today() - timedelta(days=1)
        rec = PredictionRecord(
            profile_id=prof.id, domain="career", question="Will the job change happen?",
            window_start=yesterday - timedelta(days=10), window_end=yesterday,
            convergence="test", forecast="event_indicated", followup_asked_at=_utcnow())
        db.add(rec)
        db.flush()
        assistant = Message(conversation_id=conv.id, role="assistant", content="Career reading.", kind="text", meta_json="{}")
        db.add(assistant)
        db.flush()
        meta = json.loads(assistant.meta_json or "{}")
        meta["followup"] = {"id": rec.id, "options": ["It happened", "Partly", "It didn't happen",
                                                       "Outside the window", "Not sure"]}
        assistant.meta_json = json.dumps(meta)
        db.commit()
    finally:
        db.close()

    r = _post("It happened", h)
    assert r.status_code == 200, r.text
    assert _balance(h)[:2] == (30, 0)
    assert "question_charge" not in [row[0] for row in _txs(h)]


def test_data_export_includes_credit_records(credits):
    h = register_and_profile()
    exported = client.get("/api/auth/me/export", headers=h).json()["credits"]
    assert exported == {"free": 0, "paid": 0, "last_grant_day": None, "transactions": []}

    assert _post("What is my Moon sign?", h).status_code == 200
    exported = client.get("/api/auth/me/export", headers=h).json()["credits"]
    assert (exported["free"], exported["paid"], exported["last_grant_day"]) == (20, 0, _today().isoformat())
    assert [(t["kind"], t["amount"], t["bucket"]) for t in exported["transactions"]] == [
        ("daily_grant", 30, "free"), ("question_charge", -10, "free")]


def test_chat_profile_and_credit_preview_protect_stale_tabs(credits):
    from tests.test_jyotish import ARJUN
    h = register_and_profile()
    account = client.get("/api/auth/me", headers=h).json()
    first = account["active_profile_id"]
    assert account["credits_remaining"] == 30 and account["question_cost"] == 10
    assert _balance(h) is None
    partner = client.post("/api/profiles", headers=h, json={
        **ARJUN, "display_name": "Partner", "relation": "spouse", "permission_confirmed": True,
    }).json()
    assert partner["id"] != first
    assert _post("What is my Moon sign?", h).status_code == 200
    account = client.get("/api/auth/me", headers=h).json()
    assert account["credits_remaining"] == 20
    assert [p["display_name"] for p in account["profiles"] if p["is_active"]] == ["Partner"]
    for route in ("send", "stream"):
        assert client.post(f"/api/chat/{route}", json={"text": "Hello", "profile_id": first},
                           headers=h).status_code == 409
    assert client.get(f"/api/chat/history?profile_id={first}", headers=h).status_code == 409
    assert client.post(f"/api/chat/reset?profile_id={first}", headers=h).status_code == 409
    assert len(client.get("/api/chat/history", headers=h).json()) == 2
    assert _balance(h)[0] == 20


def test_clarification_and_private_boundary_are_free(credits):
    h = register_and_profile()
    assert _post("My married life", h).json()[-1]["meta"]["clarifying"]
    assert _balance(h)[0] == 30
    text = "I am already married in 2017. How will be my husband health and age as per the kundli"
    assert _parse_sse(_post(text, h, stream=True))[-1]["credits_remaining"] == 30
    assert _post("When will I get a job?", h).headers["x-credits-remaining"] == "20"
    for _ in range(2):
        assert _post("What is my Moon sign?", h).status_code == 200
    assert _balance(h)[0] == 0
    assert _post(text, h).json()[-1]["kind"] == "private"
    assert _parse_sse(_post(text, h, stream=True))[-1]["credits_remaining"] == 0


def test_turn_replay_across_endpoints_after_last_credit(credits):
    h = register_and_profile()
    for _ in range(2):
        _post("What is my Moon sign?", h)
    body = {"text": "What is my Moon sign?", "turn_id": "unique-client-turn-12345"}
    first = client.post("/api/chat/send", json=body, headers=h)
    assert first.headers["x-credits-remaining"] == "0"
    replay = _parse_sse(client.post("/api/chat/stream", json=body, headers=h))[-1]
    assert [m["id"] for m in first.json()] == [m["id"] for m in replay["messages"]]
    assert len(client.get("/api/chat/history", headers=h).json()) == 6
    assert [r[0] for r in _txs(h)].count("question_charge") == 3


def test_failure_between_calculation_and_debit_rolls_back_reading(credits, monkeypatch):
    from app import main
    h = register_and_profile()

    def fail(*args):
        raise RuntimeError("debit interrupted")

    monkeypatch.setattr(main, "_charge_question_credits", fail)
    result = _parse_sse(_post("What is my Moon sign?", h, stream=True))
    assert result[-1]["type"] == "error"
    history = client.get("/api/chat/history", headers=h).json()
    assert [m["role"] for m in history] == ["user"]
    assert _balance(h)[0] == 30


def test_social_and_recall_do_not_charge_but_year_outlook_does(credits):
    h = register_and_profile()
    for message in ("hello", "thanks", "What do you remember about me?"):
        assert _post(message, h).headers["x-credits-remaining"] == "30"
    assert _post("How will 2027 be for me?", h).headers["x-credits-remaining"] == "20"


def test_fifty_daily_credits_cover_five_questions(monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 50)
    h = register_and_profile()
    for remaining in (40, 30, 20, 10, 0):
        response = _post("What is my Moon sign?", h)
        assert response.status_code == 200
        assert int(response.headers["x-credits-remaining"]) == remaining
    assert _post("What is my Moon sign?", h).status_code == 429
