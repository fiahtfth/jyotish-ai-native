"""Server-authoritative prices (integer paise) and source-aware credit accounting."""
import os
import re
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import settings
from .db import BillingPolicy, CreditBalance, CreditTransaction, ReadingUsage, User


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Pack(Strict):
    sku: str = Field(pattern=r"^jyotish_[a-z0-9_]{2,60}$")
    name: str = Field(min_length=1, max_length=30)
    credits: int = Field(ge=1, le=100000)
    bonus: int = Field(ge=0, le=100000)
    active: bool = True


def packs():
    return [Pack(sku=f"jyotish_{size}", name=name, credits=size, bonus=bonus)
            for name, size, bonus in [("Starter", 100, 0), ("Popular", 200, 20),
                                      ("Value", 500, 100), ("Premium", 1000, 300)]]


class Costs(Strict):
    question: int = Field(default=10, ge=1, le=10000)
    palm: int = Field(default=20, ge=1, le=10000)
    numerology: int = Field(default=20, ge=1, le=10000)
    combined: int = Field(default=30, ge=1, le=10000)
    compatibility: int = Field(default=30, ge=1, le=10000)


class Policy(Strict):
    mode: Literal["off", "test", "live"] = "off"
    unit_paise: int = Field(default=50, ge=1, le=100000)
    daily: int = Field(default=50, ge=1, le=1000000)
    welcome: int = Field(default=0, ge=0, le=10000)
    costs: Costs = Field(default_factory=Costs)
    packs: list[Pack] = Field(default_factory=packs, min_length=1, max_length=8)
    # Estimates only. A zero rate means that the operator has not supplied a rate.
    fee_percent: int = Field(default=15, ge=0, le=100)
    input_inr_million: int = Field(default=0, ge=0, le=1000000)
    output_inr_million: int = Field(default=0, ge=0, le=1000000)
    hosting_inr: int = Field(default=0, ge=0, le=10000000)

    @model_validator(mode="after")
    def check(self):
        if len(set(p.sku for p in self.packs)) != len(self.packs):
            raise ValueError("Product IDs must be unique.")
        if any(p.credits * self.unit_paise > 10000000 for p in self.packs):
            raise ValueError("Pack price is out of range.")
        if self.daily < self.costs.question:
            raise ValueError("Daily credits must cover at least one reading.")
        return self

    def catalogue(self):
        return [{**p.model_dump(), "paise": p.credits * self.unit_paise}
                for p in self.packs if p.active]


def policy(db, user_id=None):
    """Only authorised testers see test pricing. The admin view always sees the latest draft applied."""
    query = db.query(BillingPolicy).order_by(BillingPolicy.version.desc())
    row = query.first()
    if row:
        config = Policy.model_validate_json(row.config)
        if config.mode != "test" or user_id is None or tester(db.get(User, user_id)):
            return row.version, config
        # Don't inadvertently enable a prior live checkout or grant a test welcome bonus.
        for prior in query.filter(BillingPolicy.version < row.version).yield_per(20):
            earlier = Policy.model_validate_json(prior.config)
            if earlier.mode != "test":
                return prior.version, earlier.model_copy(update={"mode": "off"})
    # Version zero reproduces the existing prices. Tiered prices are opt-in.
    baseline = {key: settings.QUESTION_COST_CREDITS for key in Costs.model_fields}
    return 0, Policy.model_construct(daily=settings.DAILY_FREE_CREDITS, costs=Costs(**baseline))


def managed_gifts():
    # Keep the old local/offline gift tool for development only.
    return (os.getenv("JYOTISH_DEV_INSECURE_JWT", "").lower() not in ("true", "1")
            or settings.BILLING_OWNERS != "{}" or settings.PLAY_MODE != "off")


def tester(user):
    return bool(user and user.email_verified and settings.PLAY_MODE == "test" and user.email.lower() in {
        s.strip().lower() for s in settings.PLAY_TESTERS.split(",") if s.strip()})


def available_test(db, row):
    if not row or not row.test_credits or settings.PLAY_MODE != "test":
        return 0
    user = db.get(User, row.user_id)
    return row.test_credits if tester(user) and policy(db)[1].mode == "test" else 0


def locked(db, uid):
    from .main import _credit_balance
    db.query(User.id).filter_by(id=uid).with_for_update().one()
    row = db.get(CreditBalance, uid, with_for_update=True, populate_existing=True)
    return row or _credit_balance(db, uid, create=True)


def adjust(db, row, amount, bucket, kind, reference, note):
    """Positive grants and negative debits must never borrow from a different source."""
    from .main import _record_credit_tx
    field = {"free": "free_credits", "promo": "paid_credits",
             "purchased": "purchased_credits", "test": "test_credits"}[bucket]
    current = getattr(row, field)
    if bucket == "promo":
        current -= row.purchased_credits
    total = row.paid_credits if bucket in ("purchased", "promo") else current
    if current + amount < 0 or total + amount > 2_000_000_000:
        raise HTTPException(409, "Insufficient credits in this balance or balance limit reached.")
    setattr(row, field, getattr(row, field) + amount)
    if bucket == "purchased":
        row.paid_credits += amount
    _record_credit_tx(db, row.user_id, kind, amount, "paid" if bucket == "promo" else bucket,
                      row, note, gift_reference=reference)


def record_usage(db, uid, service, cost, paid, trace=None):
    inputs = outputs = 0
    for call in (trace or {}).get("attempts", []):
        usage = call.get("usage") or {}
        n = usage.get("input_tokens", 0)
        inputs += n
        outputs += max(usage.get("output_tokens", 0), usage.get("total_tokens", 0) - n)
    db.add(ReadingUsage(user_id=uid, service=service, credits=cost, purchased=paid,
                        inputs=inputs, outputs=outputs))


def chat_service(req):
    if req.combined:
        return "combined"
    if ("report" in req.fields and req.route == "lookup"
            and re.search(r"\bdetailed\b|विस्तृत", req.safe_text, re.I)):
        return "numerology"
    return "question"


def balances(db, uid, row, config):
    from .main import _utc_day
    free = row.free_credits if row and row.last_grant_day and row.last_grant_day >= _utc_day() else config.daily
    paid = row.paid_credits if row else 0
    purchased = row.purchased_credits if row else 0
    trial = available_test(db, row)
    return {"free": free, "promo": paid - purchased, "purchased": purchased, "test": trial,
            "total": free + paid + trial, "paused": bool(row and row.purchases_paused)}


def history(db, uid, limit=30):
    return [dict(id=t.id, at=t.created_at, kind=t.kind, amount=t.amount,
                 bucket="promo" if t.bucket == "paid" else t.bucket)
            for t in db.query(CreditTransaction).filter_by(user_id=uid)
            .order_by(CreditTransaction.id.desc()).limit(limit)]
