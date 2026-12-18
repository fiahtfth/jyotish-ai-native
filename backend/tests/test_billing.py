"""Fictional accounts and an in-memory double of the Publisher API. Never contacts Google."""
from concurrent.futures import ThreadPoolExecutor
import json
import secrets
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
import pyotp
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main, billing, play
from app.auth import create_token
from app.config import settings
from app.db import (CreditTransaction, PlayOrder, User,
                    get_db, init_db, _utcnow)


class Store:
    def __init__(self):
        self.voided = []
        self.calls = []
        self.fail = False
        self.state = "PURCHASED"
        self.price = 50
        self.charge = 50
        self.override = {}

    def product(self, sku):
        return {"packageName": play.PACKAGE, "productId": sku, "purchaseOptions": [
            {"buyOption": {}, "state": "ACTIVE", "regionalPricingAndAvailabilityConfigs": [
                {"regionCode": "IN", "availability": "AVAILABLE",
                 "price": {"currencyCode": "INR", "units": str(self.price)}}]}]}

    def purchase(self, token):
        return {"purchaseStateContext": {"purchaseState": self.state},
                "productLineItem": [{"productId": self.intent["sku"], "productOfferDetails": {"quantity": 1}}],
                "orderId": "GPA.fake." + token[-6:], "regionCode": "IN",
                "obfuscatedExternalAccountId": self.intent["account"],
                "obfuscatedExternalProfileId": self.intent["intent"],
                **({"testPurchaseContext": {}} if self.test else {}), **self.override}

    def order(self, oid):
        return {"state": "PROCESSED", "orderId": oid, "purchaseToken": self.token,
                "total": {"currencyCode": "INR", "units": str(self.charge)},
                "developerRevenueInBuyerCurrency": {"currencyCode": "INR", "units": "39"}}

    def consume(self, sku, token):
        if self.fail:
            raise HTTPException(503)
        self.calls.append((sku, token))

    def voids(self):
        return self.voided


@pytest.fixture
def env(tmp_path, monkeypatch):
    engine = create_engine("sqlite:///" + str(tmp_path / "payments.db"),
                           connect_args={"check_same_thread": False})
    init_db(engine)
    sessions = sessionmaker(bind=engine, autoflush=False)

    def dependency():
        with sessions() as db:
            yield db

    main.app.dependency_overrides[get_db] = dependency
    monkeypatch.setattr(main, "SessionLocal", sessions)
    monkeypatch.setattr(main, "_rate", main.defaultdict(main.deque))
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 50)
    monkeypatch.setattr(settings, "PLAY_MODE", "off")
    credentials = tmp_path / "simulated.json"
    credentials.write_text("{}")
    monkeypatch.setattr(settings, "PLAY_CREDENTIALS_FILE", str(credentials))
    monkeypatch.setattr(settings, "PLAY_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "PLAY_TESTERS", "fiction@example.com")
    secret = pyotp.random_base32()
    monkeypatch.setattr(settings, "BILLING_OWNERS", json.dumps({"owner@example.com": secret}))
    monkeypatch.setattr(settings, "ADMIN_EMAILS", {"owner@example.com"})
    store = Store()
    monkeypatch.setattr(play, "Play", lambda: store)
    with sessions() as db:
        for name in ("owner", "fiction", "second"):
            db.add(User(email=name + "@example.com", password_hash="unused", email_verified=True))
        db.commit()
        auth = [{"authorization": "Bearer " + create_token(u)} for u in db.query(User).order_by(User.id)]
    client = TestClient(main.app)
    store.sessions, store.client, store.auth = sessions, client, auth
    store.post = lambda path, payload, index=0: client.post("/api/billing/" + path, json=payload,
                                                           headers=auth[index])
    store.get = lambda path="wallet", index=1: client.get("/api/billing/" + path, headers=auth[index])
    store.code = {"code": pyotp.TOTP(secret).now()}
    unlock = store.post("admin/unlock", store.code)
    assert unlock.status_code == 200, unlock.text
    auth[0]["X-Billing-Session"] = unlock.json()["session"]
    yield store
    main.app.dependency_overrides.pop(get_db)
    engine.dispose()


def change(**params):
    return dict(request_id=uuid4().hex, reason="Fictional test", **params)


def publish(e, mode="test", version=0, **values):
    settings.PLAY_MODE = mode
    config = billing.Policy(mode=mode).model_dump()
    config["packs"] = config["packs"][:1]
    config.update(values)
    return e.post("admin/publish", change(version=version, config=config,
                                          confirm="APPLY" if mode == "off" else "ENABLE " + mode.upper()))


def start(e, mode="test"):
    assert publish(e, mode).status_code == 200
    e.test = mode == "test"
    intent = e.post("intent", {"sku": "jyotish_100", "version": 1}, 1)
    assert intent.status_code == 200
    e.intent = intent.json()
    e.token = secrets.token_hex(24)
    return {"intent": e.intent["intent"], "token": e.token}


def test_defaults_permissions_and_unlock_replay(env):
    assert env.get().json()["packs"] == []
    assert env.get().json()["balance"]["total"] == 50
    assert env.get("admin/overview").status_code == 403
    assert env.post("admin/unlock", env.code).status_code == 403
    assert env.post("intent", {"sku": "jyotish_100", "version": 0}, 1).status_code == 403
    assert env.get("admin/overview", 0).json()["config"]["unit_paise"] == 50
    with env.sessions() as db:
        db.get(User, 1).email_verified = False
        db.commit()
    assert env.get("admin/overview", 0).status_code == 403


def test_admin_grants_pausing_coupons_and_history(env):
    request = change(email="fiction@example.com", user_id=2, action="promo", amount=17)
    assert env.post("admin/adjust", request, 1).status_code == 403
    for _ in range(2):
        assert env.post("admin/adjust", request).is_success
    assert env.post("admin/adjust", {**request, "amount": 12}).status_code == 409
    assert env.get().json()["balance"]["promo"] == 17
    assert env.post("admin/adjust", {**request, **change(amount=-20)}).status_code == 409
    assert env.post("admin/adjust", {**request, **change(amount=0, action="pause")}).is_success
    assert publish(env).is_success
    assert env.get().json()["packs"] == []
    assert env.post("intent", {"sku": "jyotish_100", "version": 1}, 1).status_code == 403
    code = env.post("admin/coupon", change(amount=8, uses=2, days=2, email=request["email"])).json()["code"]
    for index, status in [(2, 400), (1, 200), (1, 200)]:
        result = env.client.post("/api/credits/redeem", headers=env.auth[index], json={"code": code})
        assert result.status_code == status
    assert env.post("admin/account", {"email": request["email"]}).json()["balance"]["promo"] == 25
    assert env.get("admin/overview", 0).json()["coupons"][0]["uses"] == 1


def test_closed_alpha_allowlist_only_verified_accounts_in_test_mode(env, monkeypatch):
    addresses = ["fiction@example.com"] + [f"alpha{i}@example.com" for i in range(18)]
    monkeypatch.setattr(settings, "PLAY_TESTERS", ", ".join(addresses).upper())
    assert publish(env).is_success
    with env.sessions() as db:
        for addr in addresses[1:]:
            db.add(User(email=addr, password_hash="unused", email_verified=True))
        db.commit()
        accounts = db.query(User).filter(User.email.in_(addresses)).all()
        assert len(accounts) == 19
        tokens = [{"authorization": "Bearer " + create_token(user)} for user in accounts]
    for headers in tokens:
        result = env.client.get("/api/billing/wallet", headers=headers).json()
        assert result["mode"] == "test" and len(result["packs"]) == 1
    assert env.get(index=2).json()["mode"] == "off"
    assert env.post("intent", {"sku": "jyotish_100", "version": 1}, 2).status_code == 403
    with env.sessions() as db:
        db.get(User, 2).email_verified = False
        db.commit()
    assert not env.get().json()["packs"]
    assert env.post("intent", {"sku": "jyotish_100", "version": 1}, 1).status_code == 403
    monkeypatch.setattr(settings, "PLAY_MODE", "off")
    assert all(env.client.get("/api/billing/wallet", headers=h).json()["mode"] == "off" for h in tokens)


def test_catalogue_version_price_limits(env):
    env.price = 51
    assert publish(env).status_code == 409
    assert publish(env, unit_paise=51).is_success
    assert publish(env, unit_paise=51).status_code == 409
    assert env.get().json()["packs"][0]["paise"] == 5100
    assert env.get(index=2).json()["packs"] == []
    assert env.post("intent", {"sku": "jyotish_100", "version": 0}, 1).status_code == 409
    assert env.post("intent", {"sku": "jyotish_100", "version": 1, "credits": 9999}, 1).status_code == 422


def test_test_purchases_pending_duplicate_and_recovery(env):
    proof = start(env)
    assert env.post("verify", proof, 2).status_code == 403
    env.state = "PENDING"
    assert env.post("verify", proof, 1).json()["status"] == "pending"
    assert env.get().json()["balance"]["total"] == 50
    env.state = "PURCHASED"
    env.fail = True
    assert env.post("verify", proof, 1).json()["status"] == "consuming"
    with env.sessions() as db:
        assert env.token not in db.get(PlayOrder, proof["intent"]).ciphertext
        env.fail = False
        assert play.reconcile(db)["checked"] == 1
        assert db.get(PlayOrder, proof["intent"]).ciphertext is None
    assert env.post("verify", proof, 1).json()["status"] == "completed"
    assert len(env.calls) == 1
    assert env.get().json()["balance"]["test"] == 100
    assert env.get("admin/overview", 0).json()["month"]["gross"] == 0
    assert env.token not in env.get("admin/export", 0).text
    settings.PLAY_MODE = "off"
    assert env.get().json()["balance"]["total"] == 50


@pytest.mark.parametrize("override", [
    {"obfuscatedExternalAccountId": "other"}, {"obfuscatedExternalProfileId": "wrong"},
    {"productLineItem": [{"productId": "OTHER"}]}, {"productLineItem": []},
    {"productLineItem": [{"productId": "jyotish_100", "productOfferDetails": {"quantity": 2}}]},
    {"purchaseStateContext": {"purchaseState": "UNKNOWN"}},
])
def test_reject_unmatched_receipts(env, override):
    proof = start(env)
    env.override = override
    assert env.post("verify", proof, 1).status_code == 403
    assert env.get().json()["balance"]["total"] == 50
    assert not env.calls


@pytest.mark.parametrize("problem", ["real_in_test", "test_in_live", "price", "currency", "consumed"])
def test_mismatch_never_awards_or_consumes(env, problem):
    proof = start(env, "test" if problem == "real_in_test" else "live")
    if problem in ("real_in_test", "test_in_live"):
        env.test = not env.test
    if problem == "price":
        env.charge = 1
    if problem == "currency":
        env.override = {"regionCode": "AU"}
    if problem == "consumed":
        env.override = {"productLineItem": [{"productId": "jyotish_100",
                        "productOfferDetails": {"consumptionState": play.CONSUMED}}]}
    assert env.post("verify", proof, 1).json()["status"] == "review"
    assert not env.calls
    assert env.get().json()["balance"]["total"] == 50


def test_live_old_quote_concurrent_delivery_debit_refund_and_deletion(env):
    proof = start(env, "live")
    # Stop new purchases, keep the existing order deliverable.
    assert publish(env, "off", 1, unit_paise=70).is_success
    with ThreadPoolExecutor(3) as pool:
        responses = list(pool.map(lambda _: env.post("verify", proof, 1), range(3)))
    assert all(r.is_success for r in responses), [r.text for r in responses]
    assert len(env.calls) == 1
    assert env.get().json()["balance"]["purchased"] == 100
    assert env.get("admin/overview", 0).json()["month"]["gross"] == 5000
    with env.sessions() as db:
        wallet = main._ensure_daily_credits(db, 2)
        billing.adjust(db, wallet, 5, "promo", "gift", "mock", "Gift")
        main._charge_question_credits(db, 2, "combined", 60, {"attempts": [
            {"usage": {"input_tokens": 70, "output_tokens": 50}}]})
        db.commit()
        assert wallet.free_credits == 0 and wallet.paid_credits == wallet.purchased_credits == 95
        env.voided = [{"purchaseToken": env.token}]
        assert play.reconcile(db)["reversed"] == 1
        assert play.reconcile(db)["reversed"] == 0
        assert db.get(PlayOrder, proof["intent"]).shortfall == 5
        assert db.query(CreditTransaction).filter_by(kind="refund").count() == 1
    summary = env.get("admin/overview", 0).json()["month"]
    assert summary["refunds"] == summary["gross"] == 5000
    assert summary["inputs"] == 70
    balance = env.get().json()["balance"]
    assert balance["total"] == 0 and balance["paused"]
    assert env.client.delete("/api/auth/me", headers=env.auth[1]).is_success
    with env.sessions() as db:
        row = db.get(PlayOrder, proof["intent"])
        assert row.user_id is None and row.digest and not row.ciphertext and not row.account
    assert env.post("verify", proof, 2).status_code == 403


def test_migration_preserves_existing_gifts_and_receipts(tmp_path):
    from alembic import command
    from app.db import _alembic_config
    eng = create_engine("sqlite:///" + str(tmp_path / "legacy.db"))
    with eng.begin() as db:
        command.upgrade(_alembic_config(db), "0027")
        db.exec_driver_sql("INSERT INTO users (id, token_nonce, email, password_hash) "
                           "VALUES (4, 'n', 'legacy@example.com', 'unused')")
        db.exec_driver_sql("INSERT INTO credit_balances (user_id, free_credits, paid_credits) VALUES (4, 17, 67)")
        db.exec_driver_sql("INSERT INTO credit_coupons (digest, amount, multi_use) VALUES ('legacy', 55, 1)")
    init_db(eng)
    init_db(eng)
    with eng.connect() as db:
        assert db.exec_driver_sql("SELECT free_credits, paid_credits, purchased_credits, "
                                  "test_credits, purchases_paused FROM credit_balances").one() == (17, 67, 0, 0, 0)
        assert db.exec_driver_sql("SELECT amount, multi_use, uses, disabled FROM credit_coupons WHERE digest = 'legacy'").one() == (55, 1, 0, 0)
    eng.dispose()


def test_configured_costs_require_consent_and_replay_is_free(env):
    from app.policy import TERMS_VERSION
    with env.sessions() as db:
        u = db.get(User, 2)
        u.terms_version = TERMS_VERSION
        u.terms_accepted_at = u.age_confirmed_at = _utcnow()
        u.llm_consent = True
        db.commit()
    profile = dict(display_name="Anjali", year=1990, month=5, day=15, hour=6, minute=15,
                   place_name="Chennai", place_state="Tamil Nadu", place_country="India",
                   latitude=13.0827, longitude=80.2707, birth_time_precision="exact")
    result = env.client.put("/api/profile", json=profile, headers=env.auth[1])
    assert result.is_success, result.text
    assert publish(env, "off").is_success
    body = dict(text="Give a detailed numerology report", pricing_version=1, turn_id=uuid4().hex)

    def send(data):
        return env.client.post("/api/chat/send", json=data, headers=env.auth[1])

    assert send(body).status_code == 409
    assert send({**body, "confirmed_cost": 5}).status_code == 409
    assert env.get().json()["balance"]["total"] == 50
    body["confirmed_cost"] = 20
    result = send(body)
    assert result.is_success, result.text
    assert "personal year theme" in result.json()[-1]["content"]
    assert send(body).is_success
    assert env.get().json()["balance"]["total"] == 30
    assert send(dict(text="What is my Mulank?", pricing_version=1)).is_success
    assert env.get().json()["balance"]["total"] == 30


def test_billing_only_role_is_pinned_to_the_verified_registration(env, monkeypatch):
    with env.sessions() as db:
        user = db.get(User, 2)
        entry = dict(user_id=user.id, registered=user.created_at.isoformat(), secret=pyotp.random_base32())

    def configure(**changes):
        monkeypatch.setattr(settings, "BILLING_OWNERS", json.dumps({"fiction@example.com": {**entry, **changes}}))

    configure()
    info = env.client.get("/api/auth/me", headers=env.auth[1]).json()
    assert info["billing_admin"] and not info["is_admin"]
    assert env.client.get("/api/admin/feedback", headers=env.auth[1]).status_code == 403
    assert env.get("admin/overview").status_code == 403
    result = env.post("admin/unlock", {"code": pyotp.TOTP(entry["secret"]).now()}, 1)
    assert result.is_success
    env.auth[1]["X-Billing-Session"] = result.json()["session"]
    assert env.get("admin/overview").is_success
    for wrong in [dict(registered="other"), dict(user_id=3), dict(secret="not-valid")]:
        configure(**wrong)
        assert env.get("admin/overview").status_code == 403
    configure()
    with env.sessions() as db:
        db.get(User, 2).email_verified = False
        db.commit()
    assert env.get("admin/overview").status_code == 403
    assert not env.client.get("/api/auth/me", headers=env.auth[1]).json()["billing_admin"]


def test_play_urls_match_the_existing_store_release():
    assert play.PACKAGE == "com.jyotishai.chat"
    assert play.BASE.endswith("/applications/com.jyotishai.chat")
    bad = {"packageName": "com.jyotishai.app", "productId": "jyotish_100"}
    assert play.store_price(bad, "jyotish_100") is None


def test_test_track_never_changes_other_customers_prices_or_allowance(env):
    assert publish(env, "test", daily=100, welcome=300).is_success
    tester = env.get().json()
    other = env.get(index=2).json()
    assert tester["mode"] == "test" and tester["daily"] == 100 and tester["version"] == 1
    assert other["mode"] == "off" and other["daily"] == 50 and other["version"] == 0
    assert other["costs"]["palm"] == 10 and other["packs"] == []
    assert env.post("intent", {"sku": "jyotish_100", "version": 1}, 2).status_code == 403
    assert env.client.get("/api/auth/me", headers=env.auth[2]).json()["pricing_version"] == 0
    with env.sessions() as db:
        db.get(User, 2).email_verified = False
        db.commit()
    assert env.get().json()["mode"] == "off"
    assert env.post("intent", {"sku": "jyotish_100", "version": 1}, 1).status_code == 403


def test_paused_test_purchases_do_not_leave_spendable_test_credit(env):
    assert publish(env, "off", daily=60).is_success
    assert publish(env, "test", 1, daily=80).is_success
    assert publish(env, "test", 2, daily=90).is_success
    real = env.get(index=2).json()
    assert real["version"] == 1 and real["daily"] == 60 and not real["packs"]
    with env.sessions() as db:
        row = billing.locked(db, 2)
        row.test_credits = 100
        db.commit()
    assert env.get().json()["balance"]["test"] == 100
    assert publish(env, "off", 3, daily=60).is_success
    settings.PLAY_MODE = "test"
    assert env.get().json()["balance"]["test"] == 0


def test_checkout_rechecks_credential_file_and_current_play_price(env, monkeypatch):
    assert publish(env).is_success
    env.price = 51
    args = {"version": 1, "sku": "jyotish_100"}
    assert env.post("intent", args, 1).status_code == 409
    monkeypatch.setattr(settings, "PLAY_CREDENTIALS_FILE", "/missing/credentials.json")
    assert env.get().json()["packs"] == []
    assert env.post("intent", args, 1).status_code == 403
    with env.sessions() as db:
        assert db.query(PlayOrder).count() == 0


def test_four_licensed_packs_replay_repeat_and_refund(env):
    packs = billing.Policy().packs
    values = {"jyotish_100": 50, "jyotish_200": 100, "jyotish_500": 250, "jyotish_1000": 500}
    single = env.product

    def products(sku):
        env.price = values[sku]
        return single(sku)

    env.product = products
    assert publish(env, packs=[p.model_dump() for p in packs]).is_success
    assert len(env.get().json()["packs"]) == 4
    env.test = True
    earned = 0
    for sku, grant in list(zip(values, (100, 220, 600, 1300))) + [("jyotish_200", 220)]:
        choice = env.post("intent", {"sku": sku, "version": 1}, 1)
        assert choice.status_code == 200
        env.intent = choice.json()
        assert env.intent["paise"] == values[sku] * 100
        env.token = secrets.token_hex(24)
        proof = {"intent": env.intent["intent"], "token": env.token}
        for _ in range(2):
            assert env.post("verify", proof, 1).json()["status"] == "completed"
        earned += grant
        wallet = env.get().json()["balance"]
        assert wallet == dict(free=50, promo=0, purchased=0, test=earned, total=earned+50, paused=False)
    assert len(env.calls) == 5
    env.voided = [{"purchaseToken": env.token}]
    with env.sessions() as db:
        assert play.reconcile(db)["reversed"] == 1
        assert play.reconcile(db)["reversed"] == 0
    assert env.get().json()["balance"]["test"] == 2220
    assert env.get("admin/overview", 0).json()["lifetime"]["gross"] == 0
    assert env.get(index=2).json()["balance"]["test"] == 0
