"""Wallet, Play checkout and owner-only financial operations."""
import csv
import hashlib
import hmac
import io
import json
import re
import secrets
import time
from datetime import timedelta
from typing import Literal

import pyotp
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import EmailStr, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from . import billing, play
from .auth import current_user
from .billing import Strict
from .config import settings
from .db import (BillingAudit, BillingPolicy, CreditBalance, CreditCoupon, CreditTransaction,
                 PlayOrder, ReadingUsage, User, _utcnow, get_db)

router = APIRouter(prefix="/api/billing")
admin = APIRouter(prefix="/admin")


def limit(user, key, count):
    from .main import _rate_limit
    _rate_limit(user.id, "billing_" + key, limit=count)


def detach_account(db, uid):
    """Minimise retained financial records, keeping reconciliation and replay protection."""
    db.query(PlayOrder).filter_by(user_id=uid).update(
        {"user_id": None, "account": None, "ciphertext": None}, synchronize_session=False)
    db.query(ReadingUsage).filter_by(user_id=uid).update({"user_id": None})
    db.query(CreditCoupon).filter_by(eligible_user_id=uid).update({"disabled": True, "eligible_user_id": None})


def receipt(row):
    return dict(ref=row.id, order=row.order_id, at=row.created_at, sku=row.sku,
                credits=row.credits + row.bonus, paise=row.paise, mode=row.mode,
                paid=row.actual_paise, net=row.net_paise, status=row.status,
                granted=row.granted_at, refunded=row.refunded_at, shortfall=row.shortfall)


def orders(db, uid=None, limit=50):
    query = db.query(PlayOrder)
    if uid is not None:
        query = query.filter_by(user_id=uid).filter(PlayOrder.status.notin_(("started", "abandoned")))
    return [receipt(r) for r in query.order_by(PlayOrder.created_at.desc()).limit(limit)]


@router.get("/wallet")
def wallet(user=Depends(current_user), db=Depends(get_db)):
    version, config = billing.policy(db, user.id)
    row = db.get(CreditBalance, user.id)
    can_buy = play.can_buy(user, config, row)
    return {"balance": billing.balances(db, user.id, row, config), "version": version,
            "costs": config.costs, "daily": config.daily, "history": billing.history(db, user.id),
            "orders": orders(db, user.id, 10), "packs": config.catalogue() if can_buy else [],
            "mode": config.mode if can_buy else "off", "account": play.account_id(user)}


class Checkout(Strict):
    sku: str = Field(pattern=r"^jyotish_[a-z0-9_]{2,60}$")
    version: int = Field(ge=0)


@router.post("/intent")
def begin(body: Checkout, user=Depends(current_user), db=Depends(get_db)):
    limit(user, "start", 10)
    return play.intent(db, user, body.version, body.sku)


class Proof(Strict):
    intent: str = Field(pattern=r"^[0-9a-f]{48}$")
    token: str = Field(min_length=8, max_length=4096, repr=False)


@router.post("/verify")
def verify(body: Proof, user=Depends(current_user), db=Depends(get_db)):
    limit(user, "verify", 20)
    return receipt(play.verify(db, body.intent, body.token, user.id))


class Abandon(Strict):
    intent: str = Field(pattern=r"^[0-9a-f]{48}$")
    status: Literal["cancelled", "failed"]


@router.post("/abandon")
def abandon(body: Abandon, user=Depends(current_user), db=Depends(get_db)):
    # Client cancellation is informational. It never reverses a payment.
    db.query(PlayOrder).filter_by(id=body.intent, user_id=user.id, status="started",
                                  digest=None).update({"status": body.status})
    db.commit()
    return {"ok": True}


def _configured_secret(user):
    """Verified billing-only grants bind to the original account, not a recycled email."""
    if not user.email_verified:
        return None
    try:
        grant = json.loads(settings.BILLING_OWNERS).get(user.email.lower())
    except (AttributeError, ValueError, TypeError):
        return None
    if isinstance(grant, dict):
        if (type(grant.get("user_id")) is not int or grant["user_id"] != user.id
                or not user.created_at or grant.get("registered") != user.created_at.isoformat()):
            return None
        key = grant.get("secret")
    elif user.email.lower() in settings.ADMIN_EMAILS:
        # Existing installations may grant both roles using the original format.
        key = grant
    else:
        return None
    if isinstance(key, str) and re.fullmatch(r"[A-Z2-7]{32,128}", key, re.ASCII) and len(key) % 8 in (0, 2, 4, 5, 7):
        return key
    return None


def has_access(user):
    return _configured_secret(user) is not None


def _key(user):
    key = _configured_secret(user)
    if not key:
        raise HTTPException(403, "This verified account has no billing access.")
    return key


def _session(user, expires):
    secret = settings.JWT_SECRET + ":" + _key(user)
    signature = hmac.new(secret.encode(), f"billing/{user.id}/{user.token_nonce}/{expires}".encode(),
                         "sha256").hexdigest()
    return f"{expires}.{signature}"


def owner(user=Depends(current_user), x_billing_session: str = Header(default="")):
    _key(user)
    expiry = x_billing_session.split(".")[0]
    if (not expiry.isdecimal() or len(expiry) != 10 or int(expiry) <= time.time()
            or not hmac.compare_digest(_session(user, expiry), x_billing_session)):
        raise HTTPException(403, "Unlock billing with your authenticator.")
    return user


def log(db, actor, action, reason, subject=None, ref=None):
    db.add(BillingAudit(actor=actor.id, action=action, reason=reason.strip(), subject=subject, reference=ref))


class Code(Strict):
    code: str = Field(pattern=r"^\d{6}$", repr=False)


@admin.post("/unlock")
def unlock(body: Code, user=Depends(current_user), db=Depends(get_db)):
    limit(user, "unlock", 5)
    now = int(time.time())
    if not pyotp.TOTP(_key(user)).verify(body.code, for_time=now):
        raise HTTPException(403, "Invalid authenticator code.")
    log(db, user, "unlock", "Billing session", ref=f"otp:{user.id}:{now // 30}")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(403, "Wait for a new authenticator code.") from None
    return {"session": _session(user, now + 600), "expires": now + 600}


class Change(Strict):
    reason: str = Field(min_length=4, max_length=180, pattern=r"\S.*\S.*\S.*\S")
    request_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{16,64}$")


class Publish(Change):
    version: int = Field(ge=0)
    config: billing.Policy
    confirm: Literal["APPLY", "ENABLE TEST", "ENABLE LIVE"]


def catalogue(config):
    api = play.Play()
    rows = []
    for offer in config.catalogue():
        sku = offer["sku"]
        try:
            value = play.store_price(api.product(sku), sku)
        except HTTPException as exc:
            if exc.status_code != 400:
                raise
            value = None
        rows.append(dict(sku=sku, expected=offer["paise"], play=value, match=value == offer["paise"]))
    return rows


@admin.post("/check")
def check(config: billing.Policy, actor=Depends(owner)):
    limit(actor, "check", 5)
    return catalogue(config)


@admin.post("/publish")
def publish(body: Publish, actor=Depends(owner), db=Depends(get_db)):
    limit(actor, "publish", 8)
    config = body.config
    if body.confirm != {"off": "APPLY", "test": "ENABLE TEST", "live": "ENABLE LIVE"}[config.mode]:
        raise HTTPException(400, "Confirm the selected checkout mode.")
    current, _ = billing.policy(db)
    if current != body.version:
        raise HTTPException(409, "Pricing changed. Reload and review the current version.")
    if config.mode != "off":
        if settings.PLAY_MODE != config.mode or not play.configured():
            raise HTTPException(409, "The server does not permit this payment mode.")
        if config.mode == "test" and not settings.PLAY_TESTERS.strip():
            raise HTTPException(409, "Add authorised test accounts first.")
        checks = catalogue(config)
        if not checks or not all(item["match"] for item in checks):
            raise HTTPException(409, "Check active Indian Play prices before enabling sales.")
    version = current + 1
    db.add(BillingPolicy(version=version, config=config.model_dump_json()))
    log(db, actor, f"pricing v{version} {config.mode}", body.reason, ref="config:" + body.request_id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Concurrent pricing change. Reload and review.") from None
    return {"version": version}


class Search(Strict):
    email: EmailStr


def account(db, email):
    user = db.query(User).filter_by(email=email.lower()).first()
    if not user:
        raise HTTPException(404, "No account with this email.")
    return user


@admin.post("/account")
def lookup(body: Search, actor=Depends(owner), db=Depends(get_db)):
    limit(actor, "search", 40)
    user = account(db, body.email)
    data = dict(id=user.id, email=user.email, history=billing.history(db, user.id, 50),
                balance=billing.balances(db, user.id, db.get(CreditBalance, user.id), billing.policy(db, user.id)[1]),
                orders=orders(db, user.id, 20))
    log(db, actor, "account lookup", "Account support", user.id)
    db.commit()
    return data


class Adjustment(Change):
    user_id: int = Field(gt=0)
    email: EmailStr
    action: Literal["promo", "pause", "resume"]
    amount: int = Field(ge=-10000, le=10000)


@admin.post("/adjust")
def adjust(body: Adjustment, actor=Depends(owner), db=Depends(get_db)):
    limit(actor, "adjust", 20)
    user = account(db, body.email)
    if user.id != body.user_id or actor.id == user.id:
        raise HTTPException(409, "Review the recipient. Self-adjustments are disabled.")
    ref = f"adj:{actor.id}:{body.request_id}"
    row = billing.locked(db, user.id)
    action = f"{body.action} {body.amount:+d}"
    prev = db.query(BillingAudit).filter_by(reference=ref).first()
    if prev:
        if prev.subject != user.id or prev.action != action:
            raise HTTPException(409, "This adjustment reference was already used.")
        return {"ok": True}
    if body.action == "promo":
        if not body.amount:
            raise HTTPException(400, "Enter a non-zero adjustment.")
        billing.adjust(db, row, body.amount, "promo", "adjustment", ref, "Support adjustment")
    else:
        if body.amount:
            raise HTTPException(400, "Pause or resume without changing credits.")
        row.purchases_paused = body.action == "pause"
    log(db, actor, action, body.reason, user.id, ref)
    db.commit()
    return {"ok": True}


class Coupon(Change):
    amount: int = Field(ge=1, le=10000)
    days: int = Field(ge=1, le=365)
    uses: int = Field(ge=1, le=10000)
    email: EmailStr | None = None


@admin.post("/coupon")
def coupon(body: Coupon, actor=Depends(owner), db=Depends(get_db)):
    limit(actor, "coupon", 10)
    uid = account(db, body.email).id if body.email else None
    if uid == actor.id:
        raise HTTPException(409, "Choose another recipient.")
    code = secrets.token_hex(12).upper()
    digest = hashlib.sha256(code.encode()).hexdigest()
    db.add(CreditCoupon(digest=digest, amount=body.amount, multi_use=body.uses > 1, max_uses=body.uses,
                        expires_at=_utcnow() + timedelta(days=body.days), eligible_user_id=uid))
    log(db, actor, f"coupon {digest[:10]} +{body.amount} × {body.uses}", body.reason, uid,
        "coupon:" + body.request_id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Coupon already generated. Review the list.") from None
    return {"code": code}


class Disable(Change):
    prefix: str = Field(pattern=r"^[a-f0-9]{10}$")


@admin.post("/disable")
def disable(body: Disable, actor=Depends(owner), db=Depends(get_db)):
    row = db.query(CreditCoupon).filter(CreditCoupon.digest.startswith(body.prefix),
                                        CreditCoupon.max_uses.isnot(None)).with_for_update().one_or_none()
    if not row:
        raise HTTPException(404, "Coupon not found.")
    row.disabled = True
    log(db, actor, "disable " + body.prefix, body.reason)
    db.commit()
    return {"ok": True}


@admin.post("/reconcile")
def reconcile(body: Change, actor=Depends(owner), db=Depends(get_db)):
    limit(actor, "reconcile", 2)
    log(db, actor, "sync Play orders", body.reason)
    db.commit()
    return play.reconcile(db)


def metrics(db, start, end):
    sales = db.query(PlayOrder).filter_by(mode="live").filter(PlayOrder.granted_at.isnot(None))
    paid = sales.filter(PlayOrder.granted_at >= start, PlayOrder.granted_at < end)
    refunded = sales.filter(PlayOrder.refunded_at >= start, PlayOrder.refunded_at < end)
    gross, buyers, count = paid.with_entities(func.sum(PlayOrder.actual_paise),
                                             func.count(func.distinct(PlayOrder.user_id)),
                                             func.count()).one()
    refunds = refunded.with_entities(func.sum(PlayOrder.actual_paise)).scalar() or 0
    use = db.query(ReadingUsage).filter(ReadingUsage.created_at >= start, ReadingUsage.created_at < end)
    reads, inputs, outputs, active, paying, unknown = use.with_entities(
        func.count(), func.sum(ReadingUsage.inputs), func.sum(ReadingUsage.outputs),
        func.count(func.distinct(ReadingUsage.user_id)),
        func.count(func.distinct(ReadingUsage.user_id)).filter(ReadingUsage.purchased > 0),
        func.count().filter(ReadingUsage.inputs + ReadingUsage.outputs == 0)).one()
    fi, fo = use.filter(ReadingUsage.purchased == 0).with_entities(
        func.sum(ReadingUsage.inputs), func.sum(ReadingUsage.outputs)).one()
    return dict(gross=gross or 0, refunds=refunds, buyers=buyers, sales=count,
                reads=reads, inputs=inputs or 0, outputs=outputs or 0, active=active,
                paying=paying, unmetered=unknown, free_inputs=fi or 0, free_outputs=fo or 0)


@admin.get("/overview")
def overview(actor=Depends(owner), db=Depends(get_db)):
    version, config = billing.policy(db)
    now = _utcnow()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return dict(version=version, config=config, suggested=billing.Costs(), server=settings.PLAY_MODE,
                connected=play.configured(), accounts=db.query(User).count(),
                outstanding=db.query(func.sum(CreditBalance.purchased_credits)).scalar() or 0,
                today=metrics(db, today, now), month=metrics(db, now - timedelta(days=30), now),
                previous=metrics(db, now - timedelta(days=60), now - timedelta(days=30)),
                lifetime=metrics(db, now.replace(year=2000, month=1, day=1), now),
                versions=[dict(version=r.version, at=r.created_at, config=json.loads(r.config))
                          for r in db.query(BillingPolicy).order_by(BillingPolicy.version.desc()).limit(25)],
                orders=orders(db, limit=100),
                issues=[receipt(r) for r in db.query(PlayOrder).filter(
                    (PlayOrder.shortfall > 0) | PlayOrder.status.in_(("consuming", "pending", "review")))
                    .order_by(PlayOrder.created_at).limit(100)],
                coupons=[dict(prefix=r.digest[:10], uses=r.uses, limit=r.max_uses, amount=r.amount,
                              disabled=r.disabled, expired=r.expires_at <= now, expires=r.expires_at, recipient=r.eligible_user_id)
                         for r in db.query(CreditCoupon).filter(CreditCoupon.max_uses.isnot(None))
                         .order_by(CreditCoupon.expires_at.desc()).limit(100)],
                audit=[dict(at=a.created_at, actor=a.actor, action=a.action, subject=a.subject, reason=a.reason)
                       for a in db.query(BillingAudit).order_by(BillingAudit.id.desc()).limit(80)])


@admin.get("/export")
def export(actor=Depends(owner), db=Depends(get_db)):
    limit(actor, "export", 5)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Created UTC", "Google Play order", "Product", "Mode", "Status", "Credits",
                     "Quoted INR paise", "Collected INR paise", "Developer INR paise", "Granted UTC",
                     "Refunded UTC", "Shortfall"])
    for row in db.query(PlayOrder).order_by(PlayOrder.created_at).yield_per(500):
        writer.writerow([row.created_at, row.order_id, row.sku, row.mode, row.status, row.credits + row.bonus,
                         row.paise, row.actual_paise, row.net_paise, row.granted_at, row.refunded_at,
                         row.shortfall])
    log(db, actor, "export", "Play order reconciliation")
    db.commit()
    return Response(output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="jyotish-orders.csv"'})


router.include_router(admin)
