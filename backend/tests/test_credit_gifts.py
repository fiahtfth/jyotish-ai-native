from datetime import timedelta
from uuid import uuid4

import pytest

from tests.test_jyotish import client, register_and_profile, _reset_auth_throttle
from app.config import settings
from app.db import CreditBalance, SessionLocal
from app.main import _utc_day

PREVIEW = "/api/admin/credits/preview"
GIFT = "/api/admin/credits/gift"


def account(headers):
    return client.get("/api/auth/me", headers=headers).json()


@pytest.fixture
def accounts(monkeypatch):
    admin = register_and_profile()
    user = register_and_profile()
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "ADMIN_EMAILS", frozenset({account(admin)["email"]}))
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 30)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    recipient = account(user)
    return admin, user, dict(email=recipient["email"].upper(), recipient_id=recipient["id"],
                             amount=50, request_id=str(uuid4()))


def test_gift_permissions_and_recipient_validation(accounts, monkeypatch):
    admin, user, body = accounts
    for endpoint in (PREVIEW, GIFT):
        assert client.post(endpoint, headers=user, json=body).status_code == 403
        assert client.post(endpoint, headers=admin, json={**body, "email": "absent@example.com"}).status_code == 404
        assert client.post(endpoint, headers=admin, json={**body, "email": account(admin)["email"]}).status_code == 400
    for value in (0, -1, 10001, 0.5, True, "10"):
        assert client.post(GIFT, headers=admin, json={**body, "amount": value}).status_code == 422
    assert client.post(GIFT, headers=admin, json={**body, "recipient_id": account(admin)["id"]}).status_code == 409
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test")
    assert client.post(GIFT, headers=admin, json=body).status_code == 403
    assert account(user)["credits_remaining"] == 30


def test_gift_replay_ledger_and_rollover(accounts):
    admin, user, body = accounts
    preview = client.post(PREVIEW, headers=admin, json={"email": body["email"], "amount": 50}).json()
    assert preview["recipient_id"] == body["recipient_id"]
    assert account(user)["credits_remaining"] == 30
    result = client.post(GIFT, headers=admin, json=body)
    assert result.is_success, result.text
    assert client.post(GIFT, headers=admin, json=body).json() == result.json()
    assert client.post(GIFT, headers=admin, json={**body, "amount": 60}).status_code == 409
    assert account(admin)["credits_remaining"] == 30
    assert account(user)["credits_remaining"] == 80
    txs = client.get("/api/auth/me/export", headers=user).json()["credits"]["transactions"]
    assert [(t["kind"], t["amount"]) for t in txs] == [("gift", 50)]
    assert account(admin)["email"] not in str(txs)
    for _ in range(4):
        assert client.post("/api/chat/send", headers=user, json={"text": "Show my D9 chart"}).is_success
    assert account(user)["carryover_credits"] == 40
    with SessionLocal() as db:
        db.get(CreditBalance, body["recipient_id"]).last_grant_day = _utc_day() - timedelta(days=1)
        db.commit()
    assert account(user)["credits_remaining"] == 70
    assert client.post(GIFT, headers=admin, json={**body, "request_id": str(uuid4())}).is_success
    assert account(user)["credits_remaining"] == 120
    assert client.delete("/api/auth/me", headers=user).is_success


def test_coupon_single_use_retry_and_account_deletion(accounts):
    import hashlib
    from app.db import CreditCoupon
    admin, user, _ = accounts
    code = "JYTESTONLY1234567890"
    path = "/api/credits/redeem"
    with SessionLocal() as db:
        db.add(CreditCoupon(digest=hashlib.sha256(code.encode()).hexdigest(), amount=100))
        db.commit()
    assert client.post(path, json={"code": code}).status_code in (401, 403)
    assert client.post(path, headers=user, json={"code": "wrong"}).status_code == 400
    r = client.post(path, headers=user, json={"code": " jytest-only1234567890 ", "amount": 900})
    assert r.json() == {"amount": 100, "already_redeemed": False, "credits_remaining": 130, "carryover_credits": 100}
    retry = client.post(path, headers=user, json={"code": code})
    assert retry.json()["already_redeemed"] and retry.json()["credits_remaining"] == 130
    assert client.post(path, headers=admin, json={"code": code}).status_code == 400
    assert code not in client.get("/api/auth/me/export", headers=user).text
    assert client.delete("/api/auth/me", headers=user).is_success
    assert client.post(path, headers=admin, json={"code": code}).status_code == 400


def test_multi_use_coupon_is_once_per_account(accounts):
    import hashlib
    from app.db import CreditCoupon

    first, second, _ = accounts
    code = "JYTESTSHARED" + uuid4().hex.upper()
    path = "/api/credits/redeem"
    with SessionLocal.begin() as db:
        db.add(CreditCoupon(digest=hashlib.sha256(code.encode()).hexdigest(), amount=100, multi_use=True))

    for headers in (first, second):
        result = client.post(path, headers=headers, json={"code": code})
        assert result.is_success
        assert result.json() == {
            "amount": 100, "already_redeemed": False, "credits_remaining": 130, "carryover_credits": 100,
        }
        retry = client.post(path, headers=headers, json={"code": code})
        assert retry.is_success and retry.json()["already_redeemed"]
        assert retry.json()["carryover_credits"] == 100
        exported = client.get("/api/auth/me/export", headers=headers).json()
        assert [(tx["kind"], tx["amount"]) for tx in exported["credits"]["transactions"]] == [("gift", 100)]


def test_shared_coupon_concurrent_retries_credit_once(accounts):
    from concurrent.futures import ThreadPoolExecutor
    import hashlib
    from app.db import CreditCoupon

    _, user, _ = accounts
    code = "JYTESTPARALLEL" + uuid4().hex.upper()
    with SessionLocal.begin() as db:
        db.add(CreditCoupon(digest=hashlib.sha256(code.encode()).hexdigest(), amount=100, multi_use=True))

    def redeem():
        return client.post("/api/credits/redeem", headers=user, json={"code": code})

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(redeem) for _ in range(2)]
        results = [attempt.result(timeout=10) for attempt in pending]
    assert all(r.is_success for r in results)
    assert sorted(r.json()["already_redeemed"] for r in results) == [False, True]
    assert account(user)["carryover_credits"] == 100
