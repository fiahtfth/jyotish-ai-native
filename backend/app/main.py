"""Jyotish AI — FastAPI application."""
import hashlib
import json
import logging
import os
import queue
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from sqlalchemy import func, text as sql_text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session

from . import geo, mailer, moonmode
from .auth import (
    consume_auth_token, create_token, current_user, hash_password, issue_auth_token,
    verify_password,
)
from . import reply_language
from .chat import memory, orchestrator, safety, services, quality, palm_controls, number_requests, reading_intent
from .llm import providers
from .config import settings
from . import billing
from .palm_upload_limit import PalmUploadLimitMiddleware
from .policy import TERMS_VERSION
from .db import (
    AuthToken, BirthProfile, CalibrationEvent, Conversation, CreditBalance, CreditCoupon, CreditTransaction, Message,
    MessageFeedback, PredictionRecord, ProblemReport, SessionLocal, UserMilestone,
    User, get_db, init_db, new_token_nonce,
)
from .astro.prediction import scorecard
from .astro.engine import BirthInput, engine, birth_fingerprint
from .schemas import (
    MAX_PROFILES, BirthProfileIn, BirthProfileOut, ChatIn, CouponIn, CreditGiftIn, GiftPreviewIn, DegreeTableIn, TermsIn,
    FeedbackIn, ForgotIn, LoginIn, MessageOut, PlaceSearchOut, ProfileListItem, RecoveryCodeIn, RecoverIn,
    RegisterIn, ReportIn, ResetIn, TokenIn, TokenOut, PredictionOutcomeIn, PredictionFollowupsIn, ProfilePermissionIn,
)
from .astro import inspection, kp, modeb, registry, transits

log = logging.getLogger(__name__)

# Optional error tracking: enabled only when SENTRY_DSN is set. Request bodies
# and PII are never sent — they contain birth data and chat text.
if os.environ.get("SENTRY_DSN"):
    import sentry_sdk
    sentry_sdk.init(dsn=os.environ["SENTRY_DSN"],
                    environment=os.environ.get("JYOTISH_ENV", "dev"),
                    send_default_pii=False, max_request_body_size="never",
                    traces_sample_rate=float(os.environ.get("SENTRY_TRACES_RATE", "0")))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if settings.ENGINE == "pillars":
        from .astro import book_store, number_library
        from .db import engine_db
        _app.state.books_ready = book_store.restore(engine_db)
        _app.state.numerology_books_ready = book_store.restore(engine_db, number_library)
    engine.compute  # warm import
    yield


app = FastAPI(title="Jyotish AI", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN, "http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
    expose_headers=["X-Credits-Remaining"],
)

app.add_middleware(PalmUploadLimitMiddleware)


@app.middleware("http")
async def no_store_api(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Vary"] = "Authorization"
    return response

_rate: dict[tuple[str, int], deque] = defaultdict(deque)


def _rate_limit(user_id: int, bucket: str = "chat", limit: int | None = None,
                detail: str = "slow down — too many messages"):
    if limit is None:
        limit = settings.CHAT_RATE_LIMIT_PER_MIN
    now = time.time()
    q = _rate[(bucket, user_id)]
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, detail)
    q.append(now)


# ------------------------------------------------------------- auth

# in-memory sliding-window throttle for login/register (per process)
AUTH_MAX_ATTEMPTS = 10
AUTH_WINDOW_S = 300
_auth_attempts: dict[str, deque] = {}


def reset_auth_throttle():
    _auth_attempts.clear()


def _throttle_check(key: str, limit: int = AUTH_MAX_ATTEMPTS):
    """Raise 429 if `key` is at its limit; also prunes expired entries."""
    now = time.monotonic()
    for k in list(_auth_attempts):
        q = _auth_attempts[k]
        while q and q[0] < now - AUTH_WINDOW_S:
            q.popleft()
        if not q:
            del _auth_attempts[k]
    if len(_auth_attempts.get(key, ())) >= limit:
        raise HTTPException(429, "too many attempts — try again in a few minutes")


def _throttle_record(key: str):
    _auth_attempts.setdefault(key, deque()).append(time.monotonic())


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"

@app.post("/api/auth/register", response_model=TokenOut)
def register(body: RegisterIn, request: Request, background: BackgroundTasks,
             db: Session = Depends(get_db)):
    ip_key = "ip:" + _client_ip(request)
    _throttle_check(ip_key)
    _throttle_record(ip_key)
    if db.query(User).filter(User.email == body.email.lower()).first():
        raise HTTPException(409, "account already exists")
    u = User(email=body.email.lower(), password_hash=hash_password(body.password),
             display_name=body.display_name, llm_consent=True,
             llm_consent_at=_now(), terms_version=TERMS_VERSION, terms_accepted_at=_now(),
             age_confirmed_at=_now())
    db.add(u)
    db.flush()
    welcome = billing.policy(db, u.id)[1].welcome
    if welcome:
        billing.adjust(db, _credit_balance(db, u.id, create=True), welcome, "promo", "welcome",
                       f"welcome:{u.id}", "New account credit")
    raw = issue_auth_token(db, u, "verify")
    db.commit()
    _queue_link_email(background, u.email, "verify", raw)
    return TokenOut(access_token=create_token(u), needs_birth_profile=True)


def _queue_link_email(background: BackgroundTasks, to: str, purpose: str, raw: str):
    # sent after the response so timing doesn't reveal whether an account exists
    base = settings.PUBLIC_BASE_URL
    if purpose == "reset":
        subject = "Reset your Jyotish AI password"
        body = (f"Use this link to choose a new password (valid for 1 hour):\n\n"
                f"{base}/reset#token={raw}\n\n"
                "If you didn't ask for this, you can ignore this email.")
    else:
        subject = "Verify your Jyotish AI email"
        body = (f"Confirm your email address (link valid for 48 hours):\n\n"
                f"{base}/verify#token={raw}\n")
    background.add_task(mailer.send_email, to, subject, body)


@app.post("/api/auth/forgot")
def forgot_password(body: ForgotIn, request: Request, background: BackgroundTasks,
                    db: Session = Depends(get_db)):
    if not mailer.configured():
        raise HTTPException(503, "Email recovery is unavailable. Use your saved recovery code.")
    ip_key = "forgot:" + _client_ip(request)
    _throttle_check(ip_key)
    _throttle_record(ip_key)
    # Apply the same per-address limit for existing and unknown accounts.
    address_key = "forgot-email:" + hashlib.sha256(body.email.lower().encode()).hexdigest()
    _throttle_check(address_key, limit=3)
    _throttle_record(address_key)
    u = db.query(User).filter(User.email == body.email.lower()).first()
    if u:
        raw = issue_auth_token(db, u, "reset")
        db.commit()
        _queue_link_email(background, u.email, "reset", raw)
    return {"ok": True}


@app.post("/api/auth/recovery-code")
def create_recovery_code(body: RecoveryCodeIn, user: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    key = f"recovery-code:{user.id}"
    _throttle_check(key, limit=5)
    _throttle_record(key)
    nonce = user.token_nonce
    db.refresh(user, with_for_update=True)
    if nonce != user.token_nonce or not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "Incorrect current password")
    raw = issue_auth_token(db, user, "recovery")
    db.commit()
    return {"code": "-".join(raw[i:i+4].upper() for i in range(0, len(raw), 4))}


def _change_password(db: Session, u: User, password: str):
    u.password_hash = hash_password(password)
    u.token_nonce = new_token_nonce()
    # A previous email link or saved code must not undo a password change.
    db.query(AuthToken).filter(
        AuthToken.user_id == u.id, AuthToken.purpose.in_(("reset", "recovery")),
        AuthToken.used_at.is_(None)).update({"used_at": _now()}, synchronize_session=False)
    db.commit()
    return {"ok": True}


@app.post("/api/auth/recover")
def redeem_recovery_code(body: RecoverIn, request: Request, db: Session = Depends(get_db)):
    key = "recover:" + _client_ip(request)
    _throttle_check(key)
    _throttle_record(key)
    code = "".join(body.code.split()).replace("-", "").lower()
    u = consume_auth_token(db, code, "recovery", email=body.email)
    if u is None:
        raise HTTPException(400, "Invalid or expired recovery code")
    return _change_password(db, u, body.password)


@app.post("/api/auth/reset")
def reset_password(body: ResetIn, db: Session = Depends(get_db)):
    u = consume_auth_token(db, body.token, "reset")
    if u is None:
        raise HTTPException(400, "invalid or expired link")
    return _change_password(db, u, body.password)


@app.post("/api/auth/verify")
def verify_email(body: TokenIn, db: Session = Depends(get_db)):
    u = consume_auth_token(db, body.token, "verify")
    if u is None:
        raise HTTPException(400, "invalid or expired link")
    u.email_verified = True
    db.commit()
    return {"ok": True}


@app.post("/api/auth/verify/resend")
def resend_verification(background: BackgroundTasks, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    if user.email_verified:
        return {"ok": True}
    key = f"resend:{user.id}"
    _throttle_check(key, limit=3)
    _throttle_record(key)
    raw = issue_auth_token(db, user, "verify")
    db.commit()
    _queue_link_email(background, user.email, "verify", raw)
    return {"ok": True}


@app.post("/api/auth/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    # IP budget counts every attempt; the per-email budget counts only FAILED
    # logins, so an attacker can't lock a victim out with successful-looking traffic
    ip_key = "ip:" + _client_ip(request)
    email_key = "email:" + body.email.lower()
    _throttle_check(ip_key)
    _throttle_check(email_key)
    _throttle_record(ip_key)
    u = db.query(User).filter(User.email == body.email.lower()).first()
    if not u or not verify_password(body.password, u.password_hash):
        _throttle_record(email_key)
        raise HTTPException(401, "invalid credentials")
    return TokenOut(access_token=create_token(u),
                    needs_birth_profile=not u.profiles)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@app.get("/api/auth/me")
def me(user: User = Depends(current_user)):
    p = _active_profile(user)
    # Preview today's balance without creating a grant on a read-only request.
    db = object_session(user)
    version, config = billing.policy(db, user.id)
    wallet = billing.balances(db, user.id, _credit_balance(db, user.id), config)
    return {"profiles": [_profile_item(profile, p.id if p else None) for profile in user.profiles],
            "credits_remaining": wallet["total"],
            "carryover_credits": wallet["promo"] + wallet["purchased"],
            "question_cost": config.costs.question,
            "reading_costs": config.costs.model_dump(), "pricing_version": version,
            "daily_credits": config.daily, "billing_admin": api_billing.has_access(user),
            "managed_gifts": bool(billing.managed_gifts()),
            "id": user.id, "email": user.email, "display_name": user.display_name,
            "has_profile": p is not None,
            "active_profile_id": p.id if p else None,
            "is_admin": _is_admin(user),
            "llm_consent": bool(user.llm_consent),
            "ai_terms_required": user.terms_version != TERMS_VERSION,
            "terms_version": user.terms_version,
            "email_verified": bool(user.email_verified),
            "email_delivery": mailer.configured(),
            "age_confirmed": bool(user.age_confirmed_at),
            "ai_processing_enabled": user.ai_withdrawn_at is None}


@app.post("/api/auth/me/withdraw-consent")
def withdraw_ai_consent(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Withdraw consent for AI processing without deleting the account: nothing is sent to
    external AI providers any more and chat falls back to computed-only replies."""
    if user.ai_withdrawn_at is None:
        user.ai_withdrawn_at = _now()
    user.llm_consent = False
    db.commit()
    return {"ai_processing_enabled": False, "ai_withdrawn_at": _iso(user.ai_withdrawn_at)}


@app.post("/api/auth/me/resume-consent")
def resume_ai_consent(body: TermsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Switch AI processing back on (requires accepting the current service terms again)."""
    if user.terms_version != TERMS_VERSION:
        user.terms_version = TERMS_VERSION
        user.terms_accepted_at = _now()
    user.ai_withdrawn_at = None
    user.llm_consent = True
    user.llm_consent_at = _now()
    db.commit()
    return {"ai_processing_enabled": True}


@app.post("/api/auth/terms")
def accept_terms(body: TermsIn, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    if user.terms_version != TERMS_VERSION:
        user.terms_version = TERMS_VERSION
        user.terms_accepted_at = _now()
    user.llm_consent = True
    user.llm_consent_at = user.terms_accepted_at
    db.commit()
    return {"llm_consent": True, "ai_terms_required": False, "terms_version": TERMS_VERSION}


def _require_ai_terms(user: User):
    if user.terms_version != TERMS_VERSION:
        raise HTTPException(403, "Please accept the updated service terms to continue chatting.")


def _iso(d):
    return d.isoformat() if d else None


@app.get("/api/auth/me/export")
def export_me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Everything stored about the account, as JSON (data-portability request).
    Per-profile data (events, predictions, milestones, conversations) carries
    the owning profile_id."""
    active = _active_profile(user)
    pids = [p.id for p in user.profiles]
    events = [{
        "profile_id": e.profile_id,
        "event_id": e.event_id, "domain": e.domain,
        "predicted_event": e.predicted_event,
        "window": {"start": e.predicted_window_start, "end": e.predicted_window_end},
        "user_feedback": e.user_feedback, "actual_date": e.actual_date,
        "matched": e.matched,
    } for e in db.query(CalibrationEvent).filter(CalibrationEvent.profile_id.in_(pids))
        .order_by(CalibrationEvent.id).all()] if pids else []
    my_votes = (db.query(MessageFeedback).filter(MessageFeedback.user_id == user.id)
                .order_by(MessageFeedback.id).all())
    reports = (db.query(ProblemReport).filter(ProblemReport.user_id == user.id)
               .order_by(ProblemReport.id).all())
    credits = db.get(CreditBalance, user.id)
    return {
        "exported_at": _iso(_now()),
        "account": {"email": user.email, "display_name": user.display_name,
                    "created_at": _iso(user.created_at),
                    "llm_consent": bool(user.llm_consent),
                    "email_verified": bool(user.email_verified),
                    "llm_consent_at": _iso(user.llm_consent_at),
                    "terms_version": user.terms_version,
                    "prediction_followups": bool(user.prediction_followups),
                    "age_confirmed_at": _iso(user.age_confirmed_at),
                    "ai_withdrawn_at": _iso(user.ai_withdrawn_at),
                    "terms_accepted_at": _iso(user.terms_accepted_at)},
        # legacy key: the active profile
        "birth_profile": ({**_profile_out(active), "rectified_from": active.rectified_from,
                           "reported_partner_state": active.reported_partner_state}
                          if active else None),
        "birth_profiles": [{**_profile_out(p), "rectified_from": p.rectified_from,
                            "reported_partner_state": p.reported_partner_state,
                            "permission_confirmed_at": _iso(p.permission_confirmed_at),
                            "is_active": bool(active and p.id == active.id)}
                           for p in user.profiles],
        "calibration_events": events,
        "predictions": _prediction_rows(db, pids),
        "milestones": [{"profile_id": m.profile_id, "domain": m.domain,
                        "description": m.description, "year": m.year,
                        "month": m.month, "created_at": _iso(m.created_at)}
                       for p in user.profiles for m in p.milestones],
        "conversations": [{
            "profile_id": c.profile_id,
            "created_at": _iso(c.created_at),
            "messages": [{"id": m.id, "role": m.role, "content": m.content, "kind": m.kind,
                          "created_at": _iso(m.created_at),
                          **({"saved_details": notes} if m.role == "user" and (
                              notes := memory.reading_meta(m).get(memory.KEY)) else {})}
                         for m in c.messages],
        } for c in user.conversations],
        "message_feedback": [{"message_id": f.message_id, "rating": f.rating,
                              "comment": f.comment, "created_at": _iso(f.created_at)}
                             for f in my_votes],
        "problem_reports": [{"text": r.text, "context": json.loads(r.context_json or "{}"),
                             "created_at": _iso(r.created_at)} for r in reports],
        "payments": {
            "purchased": credits.purchased_credits if credits else 0,
            "test": credits.test_credits if credits else 0,
            "orders": api_billing.orders(db, user.id, limit=None),
        },
        "credits": {
            "free": credits.free_credits if credits else 0,
            "paid": credits.paid_credits if credits else 0,
            "last_grant_day": _iso(credits.last_grant_day) if credits else None,
            "transactions": [{"created_at": _iso(t.created_at), "kind": t.kind, "amount": t.amount,
                              "bucket": t.bucket, "balance_free_after": t.balance_free_after,
                              "balance_paid_after": t.balance_paid_after, "note": t.note}
                             for t in db.query(CreditTransaction)
                             .filter(CreditTransaction.user_id == user.id)
                             .order_by(CreditTransaction.id).all()],
        },
    }


@app.delete("/api/auth/me")
def delete_me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        # feedback on this user's messages (from anyone) must go before the messages
        mids = [m.id for c in user.conversations for m in c.messages]
        if mids:
            db.query(MessageFeedback).filter(MessageFeedback.message_id.in_(mids)).delete(
                synchronize_session=False)
        db.query(MessageFeedback).filter(MessageFeedback.user_id == user.id).delete(
            synchronize_session=False)
        db.query(ProblemReport).filter(ProblemReport.user_id == user.id).delete(
            synchronize_session=False)
        api_billing.detach_account(db, user.id)
        db.query(CreditTransaction).filter(CreditTransaction.user_id == user.id).delete(
            synchronize_session=False)
        db.query(CreditBalance).filter(CreditBalance.user_id == user.id).delete(
            synchronize_session=False)
        db.query(AuthToken).filter(AuthToken.user_id == user.id).delete(
            synchronize_session=False)
        for c in list(user.conversations):
            db.delete(c)
        for p in list(user.profiles):
            db.delete(p)
        db.flush()
        # the flush already deleted the profiles and conversations; drop the user's cached
        # collections so deleting the user does not queue the same rows for deletion again
        db.expire(user)
        db.delete(user)
        db.commit()
    except Exception:
        db.rollback()
        logging.getLogger(__name__).exception("account deletion failed")
        raise HTTPException(500, "could not delete the account; please try again")
    return {"deleted": True}


# ------------------------------------------------------------- geo

@app.get("/api/geo/search", response_model=list[PlaceSearchOut])
def geo_search(q: str = Query(min_length=2), user: User = Depends(current_user)):
    _rate_limit(user.id, "geo", settings.GEO_RATE_LIMIT_PER_MIN,
                "slow down — too many place searches")
    return geo.search_places(q)


# ------------------------------------------------------------- birth profile

def _profile_out(p: BirthProfile) -> dict:
    return {
        "id": p.id, "relation": p.relation or "self",
        "permission_confirmed": bool(p.permission_confirmed_at),
        "display_name": p.display_name or "", "year": p.year, "month": p.month,
        "day": p.day, "hour": p.hour, "minute": p.minute, "second": p.second or 0,
        "place_name": p.place_name, "place_state": p.place_state,
        "place_country": p.place_country, "latitude": p.latitude,
        "longitude": p.longitude, "birth_time_precision": p.birth_time_precision,
        "timezone_name": p.timezone_name, "utc_offset_hours": p.utc_offset_hours,
        "calc_fingerprint": p.calc_fingerprint,
        "calibration_state": p.calibration_state,
        "predictions_allowed": p.predictions_allowed,
        "time_basis": p.time_basis or "zone", "utc_offset_manual": p.utc_offset_manual,
        "dst_fold": p.dst_fold, "calc_preset": p.calc_preset or "default",
        "offset_source": p.offset_source or "",
        "tz_warnings": json.loads(p.tz_warnings or "[]"), "tzdb_version": p.tzdb_version or "",
        "gender": p.gender, "residence_name": p.residence_name or "",
        "residence_state": p.residence_state or "", "residence_country": p.residence_country or "",
        "residence_latitude": p.residence_lat, "residence_longitude": p.residence_lon,
        "residence_timezone_name": p.residence_timezone_name or "",
        "is_minor": orchestrator.is_minor(p),
    }


def _active_profile(user: User) -> BirthProfile | None:
    """The person the chat/chart/calibration endpoints act on. Falls back to the
    user's first profile if the stored id is unset or not theirs."""
    db = object_session(user)
    p = None
    if user.active_profile_id:
        p = db.get(BirthProfile, user.active_profile_id)
        if p is not None and p.user_id != user.id:
            p = None
    if p is None:
        p = (db.query(BirthProfile).filter(BirthProfile.user_id == user.id)
             .order_by(BirthProfile.id).first())
        if p is not None:
            user.active_profile_id = p.id       # persisted by the next commit
    return p


def _require_profile(user: User) -> BirthProfile:
    p = _active_profile(user)
    if p is None:
        raise HTTPException(428, "birth profile required")
    if (p.relation or "self") != "self" and not p.permission_confirmed_at:
        raise HTTPException(409, "Confirm permission for this birth profile in account settings.")
    return p


def _owned_profile(db: Session, user: User, profile_id: int) -> BirthProfile:
    p = db.get(BirthProfile, profile_id)
    if p is None or p.user_id != user.id:
        raise HTTPException(404, "profile not found")      # never reveal others' ids
    return p


def _profile_item(p: BirthProfile, active_id: int | None) -> dict:
    return {"id": p.id, "display_name": p.display_name or "", "relation": p.relation or "self",
            "calibration_state": p.calibration_state or "pending",
            "predictions_allowed": bool(p.predictions_allowed),
            "permission_confirmed": bool(p.permission_confirmed_at),
            **palm_controls.status(p),
            "is_active": p.id == active_id}


def _profile_response(user: User, p: BirthProfile) -> dict:
    return {**_profile_out(p), "is_active": user.active_profile_id == p.id}


@app.post("/api/tools/degree-table")
def degree_table(body: DegreeTableIn, user: User = Depends(current_user)):
    """Mode B — parse a pasted planet-degree table (JH / Drik / AstroSage).

    Returns the parsed longitudes with their pasted precision, ambiguity
    flags for varga signs and karaka ranks, and the list of features that
    stay unavailable without a birth instant.
    """
    try:
        return modeb.parse_degree_table(body.text, body.source_program, body.ayanamsa_id)
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "degree_table_parse", "message": str(exc)})


@app.get("/api/profile", response_model=BirthProfileOut)
def get_profile(user: User = Depends(current_user)):
    p = _active_profile(user)
    if not p:
        raise HTTPException(404, "no birth profile yet")
    return _profile_response(user, p)


def _save_profile(db: Session, user: User, p: BirthProfile, body: BirthProfileIn) -> BirthProfile:
    """Validate/resolve the birth data and write it to `p` (new or existing),
    resetting calibration when the birth data materially changed. Commits."""
    prior_relation = p.relation or "self"
    relation = body.relation or prior_relation
    if relation != "self" and not (body.permission_confirmed or (relation == prior_relation and p.permission_confirmed_at)):
        raise HTTPException(422, "Confirm that you have this person's permission to use their birth details.")
    if relation == "self":
        p.permission_confirmed_at = None
    elif body.permission_confirmed and (not p.permission_confirmed_at or relation != prior_relation):
        p.permission_confirmed_at = _now()
    birth_dt = datetime(body.year, body.month, body.day, body.hour, body.minute, body.second)
    try:
        resolved = geo.resolve_place(body.place_name, state=body.place_state,
                                     country=body.place_country, lat=body.latitude,
                                     lon=body.longitude, birth_dt=birth_dt,
                                     basis=body.time_basis, manual_offset=body.utc_offset_manual,
                                     fold=body.dst_fold)
    except geo.NonexistentTime as exc:
        raise HTTPException(422, detail={
            "code": "nonexistent_time", "message": str(exc),
            "offsets": [exc.before, exc.after], "timezone_name": exc.tz_name})
    except geo.AmbiguousTime as exc:
        raise HTTPException(422, detail={
            "code": "ambiguous_time", "message": str(exc),
            "offsets": exc.offsets, "timezone_name": exc.tz_name})
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "invalid_birth_data", "message": str(exc)})
    is_new = p.id is None
    if is_new:
        p.user_id = user.id
        db.add(p)
    subject_before = (p.display_name or "", p.relation or "self")
    material_change = (
        is_new or
        (p.year, p.month, p.day, p.hour, p.minute, p.second or 0,
         p.latitude, p.longitude,
         p.birth_time_precision, p.time_basis or "zone", p.utc_offset_manual, p.dst_fold,
         p.calc_preset or "default", p.utc_offset_hours)
        != (body.year, body.month, body.day, body.hour, body.minute, body.second,
            resolved["latitude"], resolved["longitude"],
            body.birth_time_precision, body.time_basis, body.utc_offset_manual, body.dst_fold,
            body.calc_preset, resolved["utc_offset_hours"])
    )
    for k in ("display_name", "year", "month", "day", "hour", "minute", "second",
              "place_name", "place_state", "place_country", "birth_time_precision",
              "time_basis", "utc_offset_manual", "dst_fold", "calc_preset"):
        setattr(p, k, getattr(body, k) if hasattr(body, k) else getattr(p, k))
    if body.relation is not None:
        p.relation = body.relation
    elif is_new:
        p.relation = "self"
    p.place_name = resolved["name"]
    p.place_state = resolved["state"]
    p.place_country = resolved["country"]
    p.latitude = resolved["latitude"]
    p.longitude = resolved["longitude"]
    p.timezone_name = resolved["timezone_name"]
    p.utc_offset_hours = resolved["utc_offset_hours"]
    p.offset_source = resolved["offset_source"]
    p.tz_warnings = json.dumps(resolved["tz_warnings"])
    p.tzdb_version = resolved["tzdb_version"]
    fields = body.model_fields_set
    if "gender" in fields:
        p.gender = body.gender
    if fields & {"residence_name", "residence_state", "residence_country",
                 "residence_latitude", "residence_longitude"}:
        if body.residence_name.strip():
            try:
                res = geo.resolve_place(body.residence_name.strip(), state=body.residence_state,
                                        country=body.residence_country,
                                        lat=body.residence_latitude, lon=body.residence_longitude)
            except ValueError as exc:
                raise HTTPException(422, detail={"code": "invalid_residence", "message": str(exc)})
            p.residence_name, p.residence_state = res["name"], res["state"]
            p.residence_country, p.residence_lat = res["country"], res["latitude"]
            p.residence_lon, p.residence_timezone_name = res["longitude"], res["timezone_name"]
        else:
            p.residence_name = p.residence_state = p.residence_country = None
            p.residence_lat = p.residence_lon = p.residence_timezone_name = None

    if material_change:
        _rate_limit(user.id, "profile", settings.PROFILE_RATE_LIMIT_PER_MIN,
                    "slow down — too many birth-detail changes")
        # recompute the locked chart + fingerprint; never silently mutate them
        b = orchestrator.birth_input(p)
        facts = engine.compute(b)
        p.chart_json = json.dumps(facts)
        p.calc_fingerprint = birth_fingerprint(b)
        p.rectified_from = None  # user-edited birth details supersede any rectification
        # A material edit starts a new set of optional checks.
        p.rectification_attempted = False
        p.milestone_search_done = False
        if not is_new:
            db.query(UserMilestone).filter(UserMilestone.profile_id == p.id).delete()
        p.calibration_state = "pending"
        p.personal_fit = None     # the events-backed fit belongs to the old chart
        p.predictions_allowed = False
        # the old calibration answers no longer apply to the new chart —
        # retire them and send the conversation back to calibration, else
        # a user who edits birth details gets permanently locked out
        if not is_new:
            db.query(CalibrationEvent).filter(
                CalibrationEvent.profile_id == p.id).delete()
            conv = _profile_conversation(db, p)
            conv.state = "cal_intro"
            conv.pending_event_id = ""
    elif subject_before != (p.display_name or "", p.relation or "self"):
        orchestrator.refresh_event_wording(db, p)
    db.flush()
    if user.active_profile_id is None:
        user.active_profile_id = p.id
    db.commit()
    return p


@app.put("/api/profile", response_model=BirthProfileOut)
def put_profile(body: BirthProfileIn, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    """Create (first time) or edit the ACTIVE profile."""
    p = _active_profile(user) or BirthProfile()
    _save_profile(db, user, p, body)
    return _profile_response(user, p)


@app.get("/api/profiles", response_model=list[ProfileListItem])
def list_profiles(user: User = Depends(current_user)):
    active = _active_profile(user)
    return [_profile_item(p, active.id if active else None) for p in user.profiles]


@app.post("/api/profiles", response_model=BirthProfileOut)
def create_profile(body: BirthProfileIn, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    if len(user.profiles) >= MAX_PROFILES:
        raise HTTPException(400, f"profile limit reached ({MAX_PROFILES})")
    p = BirthProfile()
    _save_profile(db, user, p, body)
    user.active_profile_id = p.id          # a new person becomes the active one
    db.commit()
    return _profile_response(user, p)


@app.put("/api/profiles/{profile_id}", response_model=BirthProfileOut)
def put_profile_by_id(profile_id: int, body: BirthProfileIn,
                      user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _owned_profile(db, user, profile_id)
    _save_profile(db, user, p, body)
    return _profile_response(user, p)


@app.get("/api/profiles/{profile_id}", response_model=BirthProfileOut)
def get_profile_by_id(profile_id: int, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    return _profile_response(user, _owned_profile(db, user, profile_id))


@app.post("/api/profiles/{profile_id}/activate", response_model=ProfileListItem)
def activate_profile(profile_id: int, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    p = _owned_profile(db, user, profile_id)
    user.active_profile_id = p.id
    db.commit()
    return _profile_item(p, p.id)


@app.put("/api/profiles/{profile_id}/permission", response_model=ProfileListItem)
def profile_permission(profile_id: int, body: ProfilePermissionIn, user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    p = _owned_profile(db, user, profile_id)
    if p.relation == "self":
        raise HTTPException(422, "Your own profile does not require this permission.")
    if body.permission_confirmed and not p.permission_confirmed_at:
        p.permission_confirmed_at = _now()
    if not body.permission_confirmed:
        p.permission_confirmed_at = None
    db.commit()
    return _profile_item(p, user.active_profile_id)


@app.delete("/api/profiles/{profile_id}")
def delete_profile(profile_id: int, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    p = _owned_profile(db, user, profile_id)
    others = [x for x in user.profiles if x.id != p.id]
    if not others:
        raise HTTPException(400, "can't delete your only profile")
    was_active = _active_profile(user).id == p.id
    # cascades: conversation -> messages -> feedback, events, milestones, predictions
    db.delete(p)
    if was_active:
        user.active_profile_id = others[0].id
    db.commit()
    return {"deleted": True, "active_profile_id": user.active_profile_id}


# ------------------------------------------------------------- chat

def _msg_out(m: Message, rating: int = 0) -> dict:
    from .llm.providers import visible_reply
    meta = json.loads(m.meta_json or "{}")
    content = m.content
    if m.role == "assistant":
        # the health note is applied once per conversation when the reply is saved
        content = visible_reply(content)
    return {"id": m.id, "role": m.role, "content": content, "kind": m.kind,
            "meta": meta, "created_at": m.created_at.isoformat(),
            "rating": rating}


def _profile_conversation(db: Session, p: BirthProfile) -> Conversation:
    """Each profile has its own conversation."""
    conv = (db.query(Conversation)
            .filter(Conversation.profile_id == p.id)
            .order_by(Conversation.id.desc()).first())
    if conv is None:
        conv = Conversation(user_id=p.user_id, profile_id=p.id)
        db.add(conv)
        db.commit()
        db.refresh(conv)
    orchestrator.refresh_initial_checks(db, conv, p)
    return conv


# ------------------------------------------------------ chat credits

def _utc_day() -> date:
    return datetime.now(timezone.utc).date()


def _credit_balance(db: Session, user_id: int, create: bool = False) -> CreditBalance | None:
    row = db.get(CreditBalance, user_id)
    if row is None and create:
        row = CreditBalance(user_id=user_id, free_credits=0, paid_credits=0, last_grant_day=None)
        db.add(row)
        db.flush()
    return row


def _record_credit_tx(db: Session, user_id: int, kind: str, amount: int, bucket: str,
                      balance: CreditBalance, note: str | None = None, *, gift_reference: str | None = None):
    db.add(CreditTransaction(
        user_id=user_id, kind=kind, amount=amount, bucket=bucket,
        balance_free_after=int(balance.free_credits or 0),
        balance_paid_after=int(balance.paid_credits or 0), note=note, gift_reference=gift_reference))


def _credits_total(row: CreditBalance | None) -> int:
    return (int(row.free_credits or 0) + int(row.paid_credits or 0)) if row else 0


def _ensure_daily_credits(db: Session, user_id: int) -> CreditBalance:
    """Lazily grant today's free credits. Any previous free remainder expires;
    paid credits are never touched by the daily cycle."""
    today = _utc_day()
    row = _credit_balance(db, user_id)
    if not row or not row.last_grant_day or row.last_grant_day < today:
        # Serialize first grants even before the account has a balance row.
        db.query(User.id).filter_by(id=user_id).with_for_update().one()
        row = db.get(CreditBalance, user_id, populate_existing=True, with_for_update=True)
        if row is None:
            row = _credit_balance(db, user_id, create=True)
    if row.last_grant_day == today or (row.last_grant_day and row.last_grant_day > today):
        return row
    if int(row.free_credits or 0) > 0:
        expired = int(row.free_credits)
        row.free_credits = 0
        _record_credit_tx(db, user_id, "free_expire", -expired, "free", row,
                          "unused daily credits expired")
    grant = billing.policy(db, user_id)[1].daily
    row.free_credits = grant
    row.last_grant_day = today
    _record_credit_tx(db, user_id, "daily_grant", grant, "free", row,
                      "daily free credits")
    db.commit()
    return row


def _credits_remaining(db: Session, user_id: int) -> int:
    row = _credit_balance(db, user_id)
    return _credits_total(row) + billing.available_test(db, row)


def _credits_limit_detail(db, user_id) -> str:
    return (f"You're out of credits for today — {billing.policy(db, user_id)[1].daily} fresh credits "
            "arrive at midnight UTC.")


def _check_question_credits(db: Session, user_id: int, service="question", cost=None, version=None):
    if cost is None:
        current, config = billing.policy(db, user_id)
        if version is not None and version != current:
            raise HTTPException(409, "Reading prices changed. Refresh to review them before sending.")
        cost = getattr(config.costs, service)
    row = _ensure_daily_credits(db, user_id)
    if _credits_total(row) + billing.available_test(db, row) < cost:
        raise HTTPException(429, detail=_credits_limit_detail(db, user_id))
    return cost


def _charge_question_credits(db, user_id, service, cost, trace=None):
    """Debit a locked balance atomically with the successfully completed reading."""
    row = db.get(CreditBalance, user_id)
    trial = billing.available_test(db, row)
    if _credits_total(row) + trial < cost:
        raise HTTPException(429, detail=_credits_limit_detail(db, user_id))
    remaining = cost
    purchased = 0
    for bucket, available in [("free", row.free_credits), ("test", trial),
                              ("promo", row.paid_credits - row.purchased_credits),
                              ("purchased", row.purchased_credits)]:
        amount = min(remaining, available)
        if amount:
            billing.adjust(db, row, -amount, bucket, "question_charge", None,
                           "successful chat answer" if service == "question" else service)
            remaining -= amount
            if bucket == "purchased":
                purchased = amount
    billing.record_usage(db, user_id, service, cost, purchased, trace)
    return cost


def _nonbillable_reply(messages: list[Message]) -> bool:
    """Setup, navigation, and provider failures do not consume a reading."""
    assistant = next((m for m in reversed(messages) if m.role == "assistant"), None)
    if assistant is None or assistant.kind == "private":
        return True
    meta = json.loads(assistant.meta_json or "{}")
    if meta.get("service_free") or meta.get("clarifying") or meta.get("conversation_only"):
        return True
    text = (assistant.content or "").strip()
    return text in {
        *providers.OFFLINE_NOTICES,
        "AI chat is not configured or enabled on the server.",
    } or text.startswith("Accept the updated service terms to use AI chat.")


def _chat_profile(user: User, expected_id: int | None) -> BirthProfile:
    """Reject a stale tab before reading, charging or clearing another person's chat."""
    p = _require_profile(user)
    if expected_id is not None and p.id != expected_id:
        raise HTTPException(409, "The active profile changed. Reload the conversation before continuing.")
    return p


@app.get("/api/chat/history", response_model=list[MessageOut])
def chat_history(user: User = Depends(current_user), db: Session = Depends(get_db),
               profile_id: int | None = None):
    p = _chat_profile(user, profile_id)
    conv = _profile_conversation(db, p)
    if conv.state == "cal_intro":
        orchestrator.start_conversation(db, conv, p)
        db.refresh(conv)
    elif conv.state in ("open", "rectify") and orchestrator.needs_reading_notice(conv, p):
        # Give returning clients a way forward when their last exchange ended in a refusal.
        orchestrator.invite_reading(db, conv, p)
        db.commit()
    ids = [m.id for m in conv.messages]
    ratings = dict(db.query(MessageFeedback.message_id, MessageFeedback.rating)
                   .filter(MessageFeedback.user_id == user.id,
                           MessageFeedback.message_id.in_(ids)).all()) if ids else {}
    return [_msg_out(m, ratings.get(m.id, 0)) for m in conv.messages]


def _replay(conv, turn_id):
    if not turn_id:
        return []
    return [m for m in conv.messages if turn_id in (m.meta_json or "")
            and json.loads(m.meta_json).get("turn_id") == turn_id]


def _prepare_turn(db, conv, profile, body):
    request = number_requests.classify(body.text)
    version, config = billing.policy(db, profile.user_id)
    service = billing.chat_service(request)
    detailed = bool(version and service == "numerology" and body.pricing_version is not None)
    body._quote = service, getattr(config.costs, service), detailed
    free = ((request.free and not detailed) or palm_controls.is_capture_request(body.text)
            or orchestrator.is_prediction_followup_reply(conv, request.safe_text)
            or orchestrator.timing_followup(conv, profile, request.safe_text)
            or (request.route == "ordinary" and not services.pending(conv).get("service")
                and reading_intent.free_followup(conv, profile, request.safe_text))
            or services.free_clue_reaction(conv, profile, body.text)
            or services.free_command(body.text) or memory.is_recall(body.text)
            or safety.private_reply(body.text, minor=orchestrator.is_minor(profile))
            or _replay(conv, body.turn_id))
    if free and not detailed:
        _ensure_daily_credits(db, profile.user_id)
    else:
        if body.pricing_version is not None and body.pricing_version != version:
            raise HTTPException(409, "Reading prices changed. Refresh to review them before sending.")
        if (detailed or body._quote[1] > config.costs.question) and body.confirmed_cost != body._quote[1]:
            raise HTTPException(409, f"Confirm reading cost · {body._quote[1]} credits")
        _check_question_credits(db, profile.user_id, service, body._quote[1])


def _complete_turn(db, conv, profile, body, on_delta=None):
    if body.turn_id and db.get_bind().dialect.name == "postgresql":
        # Serialize only simultaneous copies of the same logical turn, not unrelated readings.
        db.execute(sql_text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                   {"key": f"jyotish:chat:{conv.id}:{body.turn_id}"})
        db.expire(conv, ["messages"])
    if previous := _replay(conv, body.turn_id):
        return previous
    request = number_requests.classify(body.text)
    followup = orchestrator.is_prediction_followup_reply(conv, request.safe_text)
    trace = {}
    started = time.monotonic()
    tracking = providers.turn_trace.set(trace)
    token = reply_language.selected.set(body.language)
    chunks = [] if on_delta is not None else None
    try:
        messages = orchestrator.handle_message(db, conv, profile, body.text,
                                               on_delta=chunks.append if chunks is not None else None,
                                               number_request=request)
    finally:
        reply_language.selected.reset(token)
        providers.turn_trace.reset(tracking)
    trace.pop("_deadline", None)
    trace["elapsed_ms"] = round(1000 * (time.monotonic() - started))
    trace["requested_method"] = "numerology" if request.route != "ordinary" else "unspecified"
    answer = next((m for m in reversed(messages) if m.role == "assistant"), None)
    if answer is not None and "incomplete_fallback" in trace.get("checks", []):
        answer.meta_json = json.dumps({**json.loads(answer.meta_json or "{}"), "service_free": True})
    # The calculation is complete before taking the account lock. PostgreSQL
    # serializes debits here. On SQLite the message flush already holds a write lock.
    balance = (db.query(CreditBalance).filter_by(user_id=profile.user_id)
               .populate_existing().with_for_update().one())
    if body.turn_id:
        # Check only for a concurrent copy committed since preparation.
        duplicate = (db.query(Message.id).filter(
            Message.conversation_id == conv.id,
            Message.meta_json.contains(body.turn_id, autoescape=True)
        ).first())
        if duplicate:
            db.expire(conv, ["messages"])
        if duplicate and (previous := _replay(conv, body.turn_id)):
            db.rollback()
            return previous
        for m in messages:
            m.meta_json = json.dumps({**json.loads(m.meta_json or "{}"), "turn_id": body.turn_id})
    service, cost, detailed = body._quote
    if detailed and answer:
        meta = json.loads(answer.meta_json or "{}")
        if meta.get("service") == "numerology" and meta.get("resolved"):
            answer.meta_json = json.dumps({**meta, "service_free": False})
    billable = not followup and not _nonbillable_reply(messages)
    trace["charged"] = billable
    if answer is not None and (receipt := json.loads(answer.meta_json or "{}").get("forecast_receipt")):
        receipt["charged"] = billable
        answer.meta_json = json.dumps({**json.loads(answer.meta_json or "{}"), "forecast_receipt": receipt})
    if answer is not None:
        answer.meta_json = json.dumps({**json.loads(answer.meta_json or "{}"), "quality": trace})
    if billable:
        _charge_question_credits(db, balance.user_id, service, cost, trace)
    elif trace.get("attempts"):
        billing.record_usage(db, balance.user_id, service, 0, 0, trace)
    db.commit()
    if on_delta is not None:
        for chunk in chunks:
            on_delta(chunk)
    return messages


@app.post("/api/chat/send", response_model=list[MessageOut])
@app.post("/api/interpret", response_model=list[MessageOut])
def chat_send(body: ChatIn, response: Response, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    _require_ai_terms(user)
    p = _chat_profile(user, body.profile_id)
    _rate_limit(user.id)
    conv = _profile_conversation(db, p)
    if conv.state == "cal_intro":
        orchestrator.start_conversation(db, conv, p)
        db.refresh(conv)
    _prepare_turn(db, conv, p, body)
    new_msgs = _complete_turn(db, conv, p, body)
    response.headers["X-Credits-Remaining"] = str(_credits_remaining(db, user.id))
    return [_msg_out(m) for m in new_msgs]


def _save_user_message_after_failure(db: Session, conv_id: int | None, text: str):
    """A failed turn commits nothing, so keep the user's own message — the
    client shows it again on the next history load instead of losing it."""
    if conv_id is None:
        return
    request = number_requests.classify(text)
    if request.route != "ordinary":
        return
    text = request.safe_text
    try:
        db.rollback()
        conv = db.get(Conversation, conv_id)
        if conv is not None and not orchestrator.services.match_turn(conv, text):
            orchestrator._add_msg(db, conv, "user", text)
            db.commit()
    except Exception:
        log.exception("could not save user message after failed turn")
        db.rollback()


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"


@app.post("/api/chat/stream")
def chat_stream(body: ChatIn, user: User = Depends(current_user)):
    """Server-sent events variant of /api/chat/send: zero or more
    {"type":"delta"}, then one {"type":"done","messages":[...]} (authoritative;
    may differ from the streamed text) or {"type":"error"}."""
    _require_ai_terms(user)
    p = _chat_profile(user, body.profile_id)
    _rate_limit(user.id)
    user_id, profile_id, text = user.id, p.id, body.text
    # Check before accepting the stream. This request-scoped session only
    # prepares/reads the conversation; the worker below uses its own session.
    request_db = object_session(user)
    conv = _profile_conversation(request_db, p)
    if conv.state == "cal_intro":
        orchestrator.start_conversation(request_db, conv, p)
        request_db.refresh(conv)
    _prepare_turn(request_db, conv, p, body)
    events: queue.Queue = queue.Queue()

    def work():
        # own session: the request-scoped one may be closed before the stream ends
        db = SessionLocal()
        conv_id = None
        try:
            # bound to the profile active when the request was made, even if
            # the user switches person while this turn is running
            prof = db.get(BirthProfile, profile_id)
            conv = _profile_conversation(db, prof)
            conv_id = conv.id
            if conv.state == "cal_intro":
                orchestrator.start_conversation(db, conv, prof)
                db.refresh(conv)
            new_msgs = _complete_turn(db, conv, prof, body,
                                      on_delta=lambda t: events.put({"type": "delta", "text": t}))
            events.put({"type": "done", "messages": [_msg_out(m) for m in new_msgs],
                        "credits_remaining": _credits_remaining(db, user_id)})
        except HTTPException as exc:
            db.rollback()
            events.put({"type": "error", "status": exc.status_code, "detail": exc.detail})
        except Exception:
            log.exception("chat stream failed")
            _save_user_message_after_failure(db, conv_id, text)
            events.put({"type": "error", "detail": "something went wrong, please try again"})
        finally:
            db.close()
            events.put(None)

    threading.Thread(target=work, daemon=True).start()

    def gen():
        while True:
            try:
                ev = events.get(timeout=15)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if ev is None:
                return
            yield _sse(ev)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store",
                                      "X-Accel-Buffering": "no"})


@app.get("/api/predictions")
def list_predictions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _active_profile(user)
    recs = _prediction_rows(db, [p.id] if p else [])
    count = lambda o: sum(1 for r in recs if r["outcome"] == o)  # noqa: E731
    return {"predictions": recs, "followups_enabled": bool(user.prediction_followups),
            "scorecard": scorecard(recs),
            "scorecard_by_domain": {d: scorecard([r for r in recs if r["domain"] == d]) for d in sorted({r["domain"] for r in recs})},
            "aggregate": {"total": len(recs), "happened": count("happened"),
                          "partly": count("partly"), "did_not": count("did_not"),
                          "unsure": count("unsure"), "outside_window": count("outside_window"),
                          "pending": sum(1 for r in recs if r["outcome"] is None)}}


@app.put("/api/predictions/followups")
def set_prediction_followups(body: PredictionFollowupsIn, user: User = Depends(current_user),
                             db: Session = Depends(get_db)):
    user.prediction_followups = body.enabled
    db.commit()
    return {"followups_enabled": body.enabled}


@app.post("/api/predictions/{prediction_id}/outcome")
def record_prediction_outcome(prediction_id: int, body: PredictionOutcomeIn,
                              user: User = Depends(current_user), db: Session = Depends(get_db)):
    rec = (db.query(PredictionRecord).join(BirthProfile)
           .filter(PredictionRecord.id == prediction_id, BirthProfile.user_id == user.id).with_for_update().first())
    if rec is None:
        raise HTTPException(404, "prediction not found")
    if rec.outcome is not None:
        raise HTTPException(409, "An outcome is already recorded.")
    if rec.forecast != "event_indicated":
        raise HTTPException(409, "Only issued event forecasts can be scored.")
    today = _now().date()
    if not rec.window_end or rec.window_end >= today:
        raise HTTPException(409, "Please report the outcome after the forecast window ends.")
    outcome = body.outcome
    if body.event_date:
        if body.event_date > today:
            raise HTTPException(422, "The event date cannot be in the future.")
        if outcome not in ("happened", "outside_window"):
            raise HTTPException(422, "Only happened/outside-window outcomes take an event date.")
        outcome = "happened" if rec.window_start <= body.event_date <= rec.window_end else "outside_window"
    elif outcome in ("happened", "outside_window"):
        raise HTTPException(422, "Please provide the event date so its timing can be checked.")
    rec.outcome, rec.outcome_at, rec.event_date = outcome, _now(), body.event_date
    db.commit()
    return {"id": rec.id, "outcome": rec.outcome}


def _prediction_rows(db: Session, profile_ids: list[int]) -> list[dict]:
    if not profile_ids:
        return []
    from .astro import preregistration
    from sqlalchemy.orm import selectinload
    return [{
        "verified": bool(r.registration and preregistration.verify(r.registration, r)), "require_date": True,
        "id": r.id, "profile_id": r.profile_id, "domain": r.domain, "question": r.question,
        "protocol": r.protocol, "forecast": r.forecast, "event_type": r.event_type,
        "success_criteria": r.success_criteria,
        "snapshot": json.loads(r.snapshot_json) if r.snapshot_json else None,
        "window_start": _iso(r.window_start), "window_end": _iso(r.window_end),
        "convergence": r.convergence, "created_at": _iso(r.created_at),
        "layer_verdicts": json.loads(r.layer_verdicts) if r.layer_verdicts else None,
        "outcome": r.outcome, "outcome_at": _iso(r.outcome_at), "event_date": _iso(r.event_date),
    } for r in db.query(PredictionRecord).options(selectinload(PredictionRecord.registration))
        .filter(PredictionRecord.profile_id.in_(profile_ids))
        .order_by(PredictionRecord.id).all()]


@app.post("/api/chat/reset")
def chat_reset(user: User = Depends(current_user), db: Session = Depends(get_db),
               profile_id: int | None = None):
    """Clear the conversation. Calibration answers are NOT wiped for a chart
    that is pending or failed — otherwise restarting would re-ask the same
    checks and a user could simply answer differently. Only a material birth
    detail edit (or an adopted rectified time) starts calibration over."""
    p = _chat_profile(user, profile_id)
    conv = _profile_conversation(db, p)
    for m in list(conv.messages):
        db.delete(m)
    db.flush()
    conv.pending_event_id = ""
    state = p.calibration_state or "pending"
    if state in ("uncalibrated", "insufficient_history", "skipped"):
        orchestrator.invite_reading(db, conv, p)
    elif p and state == "pending":
        # keep answered checks; the next history load asks the next unanswered one
        conv.state = "cal_intro"
    else:
        # Starting a new conversation preserves the chart's completed checks.
        conv.state = "open"
    db.commit()
    return {"reset": True}


# ------------------------------------------------------------- charts

@app.get("/api/chart/{varga}")
def get_chart(varga: str, user: User = Depends(current_user)):
    p = _require_profile(user)
    v = varga.upper()
    facts = orchestrator.reading_facts(p)
    if v not in facts["vargas"]:
        if moonmode.is_unknown(p):
            raise HTTPException(404, f"{v} needs a birth time; only the Moon chart is available")
        raise HTTPException(404, f"{v} not computed")
    return {"varga": v, "lagna": facts["lagna"], "chart": moonmode.merge_markers(facts, facts["vargas"][v], v),
            "chandra_lagna": moonmode.is_unknown(p),
            "fingerprint": p.calc_fingerprint, "settings": {**facts["meta"], "tzdb_version": p.tzdb_version or ""}}


@app.get("/api/chart-dashboard")
def chart_dashboard(as_of: date | None = None, user: User = Depends(current_user)):
    p = _require_profile(user)
    birth = orchestrator.birth_input(p)
    when = as_of or orchestrator._today_at(birth)
    if when < date(birth.year, birth.month, birth.day) or when.year >= birth.year + 120:
        raise HTTPException(422, "Choose a date from birth up to age 119.")
    return inspection.chart_details(orchestrator.chart_facts(p), birth, when, p.tzdb_version or "")


@app.get("/api/coverage")
def calculation_coverage():
    return registry.coverage()


@app.get("/api/chart-transits")
def chart_transits(start: date, end: date, planet: str = "Saturn", user: User = Depends(current_user)):
    p = _require_profile(user)
    try:
        rows = transits.scan(orchestrator.birth_input(p), start, end, planet)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, str(exc))
    facts = orchestrator.chart_facts(p)
    rows["kakshya_slices"] = transits.kakshya_bindus(rows, facts)
    if planet == "Saturn":
        rows["sade_sati"] = transits.sade_sati(rows, facts["planets"]["Moon"]["sign"])
    return rows


@app.get("/api/kp")
def kp_chart(user: User = Depends(current_user)):
    if not settings.KP_ENABLED:
        raise HTTPException(404, "KP is switched off (KP_ENABLED).")
    profile = _require_profile(user)
    if moonmode.is_unknown(profile):
        raise HTTPException(409, "KP needs the birth time; it is not available while the birth time is unknown.")
    from .astro.convergence import kp as conv_kp
    try:
        return conv_kp.kp_chart(orchestrator.birth_input(profile))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.get("/api/calibration")
def calibration_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _require_profile(user)
    evs = (db.query(CalibrationEvent)
           .filter(CalibrationEvent.profile_id == p.id).all())
    return {
        "state": p.calibration_state,
        "predictions_allowed": p.predictions_allowed,
        "events": [{
            "event_id": e.event_id, "domain": e.domain,
            "predicted_event": e.predicted_event,
            "window": {"start": e.predicted_window_start, "end": e.predicted_window_end},
            "user_feedback": e.user_feedback, "actual_date": e.actual_date,
            "matched": e.matched,
        } for e in evs],
    }


# ------------------------------------------------------------- tester feedback

FEEDBACK_KINDS = ("text", "analysis", "chart")
REPORTS_PER_HOUR = 10
APP_VERSION = app.version


@app.post("/api/messages/{message_id}/past-checks")
def rate_past_checks(message_id: int, answers: list[str], user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    profile = _active_profile(user)
    if profile is None:
        raise HTTPException(404, "Check unavailable")
    m = (db.query(Message).join(Conversation).filter(Conversation.user_id == user.id,
         Conversation.profile_id == profile.id, Message.id == message_id,
         Message.role == "assistant").with_for_update().first())
    meta = json.loads(m.meta_json or "{}") if m else {}
    if not meta.get("past_checks") or meta.get("fingerprint") != profile.calc_fingerprint:
        raise HTTPException(404, "Check unavailable")
    if len(answers) != len(meta["past_checks"]) or any(a not in quality.LABELS for a in answers):
        raise HTTPException(422, "One response per period is required")
    if "past_ratings" in meta and meta["past_ratings"] != answers:
        raise HTTPException(409, "This check is already recorded")
    m.meta_json = json.dumps({**meta, "past_ratings": answers})
    db.commit()
    return {"answers": answers}


@app.post("/api/messages/{message_id}/feedback")
def message_feedback(message_id: int, body: FeedbackIn, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """Thumbs up/down (rating 1/-1) on an assistant message in the caller's own
    conversations; one vote per user per message, changeable; 0 clears it."""
    m = (db.query(Message).join(Conversation, Message.conversation_id == Conversation.id)
         .filter(Message.id == message_id, Conversation.user_id == user.id).first())
    if m is None:
        raise HTTPException(404, "message not found")
    if m.role != "assistant" or m.kind not in FEEDBACK_KINDS:
        raise HTTPException(400, "this message can't be rated")
    fb = (db.query(MessageFeedback)
          .filter(MessageFeedback.message_id == m.id, MessageFeedback.user_id == user.id).first())
    if body.rating == 0:
        if fb is not None:
            db.delete(fb)
        db.commit()
        return {"rating": 0, "comment": ""}
    comment = body.comment.strip() if body.rating < 0 else ""
    if fb is None:
        fb = MessageFeedback(message_id=m.id, user_id=user.id)
        db.add(fb)
    fb.rating, fb.comment, fb.created_at = body.rating, comment, _now()
    db.commit()
    return {"rating": fb.rating, "comment": fb.comment}


@app.post("/api/feedback/report")
def report_problem(body: ReportIn, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    since = _now().replace(microsecond=0) - timedelta(hours=1)
    recent = (db.query(func.count(ProblemReport.id))
              .filter(ProblemReport.user_id == user.id, ProblemReport.created_at >= since)
              .scalar())
    if recent >= REPORTS_PER_HOUR:
        raise HTTPException(429, "too many reports — please try again later")
    p = _active_profile(user)
    last_ids = []
    if p is not None:
        conv = (db.query(Conversation).filter(Conversation.profile_id == p.id)
                .order_by(Conversation.id.desc()).first())
        if conv is not None:
            last_ids = [i for (i,) in db.query(Message.id)
                        .filter(Message.conversation_id == conv.id)
                        .order_by(Message.id.desc()).limit(10).all()][::-1]
    context = {
        "page": body.page, "client_version": body.app_version, "server_version": APP_VERSION,
        "last_message_ids": last_ids,
        "profile": ({"id": p.id, "relation": p.relation or "self",
                     "calibration_state": p.calibration_state,
                     "predictions_allowed": bool(p.predictions_allowed)} if p else None),
    }
    db.add(ProblemReport(user_id=user.id, text=body.text.strip(),
                         context_json=json.dumps(context)))
    db.commit()
    return {"ok": True}


def _is_admin(user: User) -> bool:
    if user.email.lower() not in settings.ADMIN_EMAILS:
        return False
    # with email delivery configured, an admin address must be verified so that
    # nobody can claim it by registering it first
    return bool(user.email_verified) or not mailer.configured()


def require_admin(user: User = Depends(current_user)) -> User:
    if not _is_admin(user):
        raise HTTPException(403, "not authorised")
    return user


@app.post("/api/credits/redeem")
def redeem_coupon(body: CouponIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _rate_limit(user.id, "redeem", limit=10, detail="Too many attempts. Try again in a minute.")
    code = "".join(body.code.upper().replace("-", "").split())
    digest = hashlib.sha256(code.encode()).hexdigest()
    coupons = db.query(CreditCoupon).filter_by(digest=digest)
    # Serialize claims for the same code before checking the receipt. A write
    # takes the lock on PostgreSQL and also serializes coupon claims on SQLite.
    if not coupons.update({CreditCoupon.redeemed_at: CreditCoupon.redeemed_at},
                          synchronize_session=False):
        raise HTTPException(400, "Invalid or already redeemed code.")
    coupon = coupons.one()
    reference = f"coupon:{digest}:{user.id}" if coupon.multi_use else f"coupon:{digest}"
    previous = db.query(CreditTransaction).filter_by(user_id=user.id, gift_reference=reference).first()
    if previous:
        amount = previous.amount
        db.rollback()  # Release the coupon lock without changing the receipt.
    else:
        if (coupon.disabled or (coupon.expires_at and coupon.expires_at <= _now())
                or (coupon.max_uses and coupon.uses >= coupon.max_uses)
                or (coupon.eligible_user_id and coupon.eligible_user_id != user.id)
                or (not coupon.multi_use and coupon.redeemed_at is not None)):
            raise HTTPException(400, "Invalid or already redeemed code.")
        amount = coupon.amount
        db.query(User.id).filter_by(id=user.id).with_for_update().one()
        balance = db.get(CreditBalance, user.id, with_for_update=True)
        if balance is None:
            balance = _credit_balance(db, user.id, create=True)
        if amount <= 0 or balance.paid_credits > 2_147_483_647 - amount:
            raise HTTPException(409, "Cannot apply this coupon to the current balance.")
        if not coupon.multi_use:
            coupon.redeemed_at = _now()
        coupon.uses += 1
        balance.paid_credits += amount
        _record_credit_tx(db, user.id, "gift", amount, "paid", balance,
                          "Gift coupon", gift_reference=reference)
        db.commit()
    account = me(user)
    return {"amount": amount, "already_redeemed": previous is not None,
            "credits_remaining": account["credits_remaining"], "carryover_credits": account["carryover_credits"]}


def _gift_recipient(db, admin, email, *, lock=False):
    query = db.query(User).filter(User.email == email.lower())
    if lock:
        query = query.with_for_update()
    recipient = query.first()
    if recipient is None:
        raise HTTPException(404, "No account found. Check the registered email address.")
    if recipient.id == admin.id:
        raise HTTPException(400, "Choose another account to receive this gift.")
    return recipient


@app.post("/api/admin/credits/preview")
def preview_gift(body: GiftPreviewIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if billing.managed_gifts():
        raise HTTPException(403, "Use the protected billing dashboard.")
    _rate_limit(admin.id, "gift_preview", limit=30)
    recipient = _gift_recipient(db, admin, body.email)
    return {"recipient_id": recipient.id, "email": recipient.email,
            "display_name": recipient.display_name, "amount": body.amount}


@app.post("/api/admin/credits/gift")
def gift_credits(body: CreditGiftIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if billing.managed_gifts():
        raise HTTPException(403, "Use the protected billing dashboard.")
    _rate_limit(admin.id, "gift", limit=20)
    recipient = _gift_recipient(db, admin, body.email, lock=True)
    if recipient.id != body.recipient_id:
        raise HTTPException(409, "The recipient changed. Review the account again.")
    reference = f"{admin.id}:{body.request_id}"

    def receipt(tx):
        if tx.user_id != body.recipient_id or tx.amount != body.amount:
            raise HTTPException(409, "This gift reference was already used. Review the gift again.")
        return {"receipt": tx.id, "amount": tx.amount, "email": body.email.lower()}

    def existing():
        return db.query(CreditTransaction).filter_by(gift_reference=reference).first()

    if previous := existing():
        return receipt(previous)
    # Gift credits share the non-expiring bucket. Leave the daily grant cycle untouched.
    try:
        balance = db.get(CreditBalance, recipient.id, with_for_update=True)
        if balance is None:
            balance = _credit_balance(db, recipient.id, create=True)
        if balance.paid_credits > 2_147_483_647 - body.amount:
            raise HTTPException(409, "The account cannot hold this many credits.")
        balance.paid_credits += body.amount
        _record_credit_tx(db, recipient.id, "gift", body.amount, "paid", balance,
                          "Gift credits", gift_reference=reference)
        db.flush()
        result = receipt(existing())
        db.commit()
        return result
    except IntegrityError:
        db.rollback()
        if previous := existing():
            return receipt(previous)
        raise


@app.get("/api/admin/response-quality")
def response_quality(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Recent generation attempts and reply ratings, with no user or chart details."""
    totals = defaultdict(lambda: {"attempts": 0, "failed": 0, "ms": 0, "statuses": defaultdict(int),
                                  "delivered": 0, "up": 0, "down": 0, "checks": defaultdict(int)})
    rows = (db.query(Message.meta_json, MessageFeedback.rating, MessageFeedback.comment)
            .outerjoin(MessageFeedback, MessageFeedback.message_id == Message.id)
            .filter(Message.role == "assistant", Message.kind.in_(("text", "analysis")))
            .order_by(Message.id.desc()).limit(1000).all())
    categories = defaultdict(int)
    durations = []
    billed_incomplete = 0
    purposes = defaultdict(int)
    token_totals = defaultdict(int)
    usage_count = 0
    for raw, vote, category in rows:
        if vote == -1:
            categories[category if category in quality.REASONS else "Other"] += 1
        meta = json.loads(raw or "{}")
        trace = meta.get("quality", {})
        if isinstance(trace.get("elapsed_ms"), int):
            durations.append(trace["elapsed_ms"])
        billed_incomplete += int(bool(trace.get("charged") and "incomplete_fallback" in trace.get("checks", [])))
        for call in trace.get("attempts", []):
            purposes[call.get("purpose") or "unknown"] += 1
            usage = call.get("usage") or {}
            if usage:
                usage_count += 1
                for key in ("input_tokens", "output_tokens", "total_tokens"):
                    if type(usage.get(key)) is int:
                        token_totals[key] += usage[key]
            t = totals[call["provider"]]
            t["attempts"] += 1
            t["failed"] += int(call["status"] != "ok")
            t["statuses"][call["status"]] += 1
            t["ms"] += call["ms"]
        t = totals[meta.get("provider") or "local_or_unknown"]
        t["delivered"] += 1
        t["up"] += int(vote == 1)
        t["down"] += int(vote == -1)
        for check in trace.get("checks", []):
            t["checks"][check] += 1
    for t in totals.values():
        duration = t.pop("ms")
        t["mean_attempt_ms"] = round(duration / t["attempts"]) if t["attempts"] else None
    durations.sort()
    percentiles = {f"p{percent}": durations[max(0, (percent * len(durations) + 99) // 100 - 1)]
                   for percent in (50, 95)} if durations else {}
    return {"sample": len(rows), "providers": dict(totals), "reasons": dict(categories),
            "timed_sample": len(durations), "turn_duration_ms": percentiles,
            "attempts_by_purpose": dict(purposes), "charged_incomplete": billed_incomplete,
            "reported_tokens": dict(token_totals), "attempts_with_reported_usage": usage_count}


@app.get("/api/admin/feedback")
def admin_feedback(limit: int = Query(default=100, ge=1, le=500),
                   admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    emails = lambda ids: dict(db.query(User.id, User.email).filter(User.id.in_(ids)).all()) if ids else {}  # noqa: E731
    up = db.query(func.count(MessageFeedback.id)).filter(MessageFeedback.rating > 0).scalar()
    down = db.query(func.count(MessageFeedback.id)).filter(MessageFeedback.rating < 0).scalar()
    reports = (db.query(ProblemReport).order_by(ProblemReport.id.desc()).limit(limit).all())
    downs = (db.query(MessageFeedback).filter(MessageFeedback.rating < 0)
             .order_by(MessageFeedback.id.desc()).limit(limit).all())
    who = emails({r.user_id for r in reports} | {f.user_id for f in downs})
    down_rows = []
    for f in downs:
        m = db.get(Message, f.message_id)
        prev = (db.query(Message).filter(Message.conversation_id == m.conversation_id,
                                         Message.role == "user", Message.id < m.id)
                .order_by(Message.id.desc()).first()) if m else None
        down_rows.append({
            "id": f.id, "created_at": _iso(f.created_at), "user_email": who.get(f.user_id, ""),
            "comment": f.comment or "",
            "message": {"id": m.id, "kind": m.kind, "content": m.content} if m else None,
            "previous_user_message": {"id": prev.id, "content": prev.content} if prev else None,
        })
    return {
        "totals": {"up": up, "down": down, "reports": db.query(func.count(ProblemReport.id)).scalar()},
        "reports": [{"id": r.id, "created_at": _iso(r.created_at),
                     "user_email": who.get(r.user_id, ""), "text": r.text,
                     "context": json.loads(r.context_json or "{}")} for r in reports],
        "down_votes": down_rows,
    }


@app.get("/api/health")
def health():
    status = {"ok": True, "llm_provider": settings.LLM_PROVIDER,
              "engine": settings.ENGINE, "books_ready": getattr(app.state, "books_ready", False),
              "numerology_books_ready": getattr(app.state, "numerology_books_ready", False),
              "features": {"kp": settings.KP_ENABLED,
                           "email": mailer.configured(),
                           "palmistry": palm_controls.capture_available()}}
    if revision := os.environ.get("RENDER_GIT_COMMIT"):
        status["revision"] = revision
    return status


from . import api_extra  # noqa: E402
app.include_router(api_extra.router)
from . import api_outcomes  # noqa: E402
app.include_router(api_outcomes.router)
from . import api_billing  # noqa: E402
app.include_router(api_billing.router)


# ------------------------------------------------------------- frontend
# Serve the statically-exported Next.js app (frontend/out) with SPA fallback.
# Registered last so every /api/* route above wins.
_FRONTEND_DIR = os.environ.get(
    "JYOTISH_FRONTEND_DIR",
    os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "out"))

if os.path.isdir(_FRONTEND_DIR):
    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str, request: Request):
        # Only the custom site's home page is promotional. The Android WebView
        # still starts at the Render root, and both hosts keep the web app.
        if request.url.hostname == "jyotish.kalkiera.in" and full_path.rstrip("/") in {"", "index", "index.html"}:
            return FileResponse(os.path.join(os.path.dirname(__file__), "landing.html"),
                                headers={"Cache-Control": "no-store", "Vary": "Host"})
        if full_path.startswith("api/"):
            return Response(status_code=404)
        # Old bookmarks and cached links should resume the consultation.
        if full_path.rstrip("/").removesuffix(".html") in {
            "dashboard", "coverage", "matching", "muhurta", "prashna", "varshaphala", "predictions",
        }:
            return RedirectResponse("/chat")
        root = os.path.abspath(_FRONTEND_DIR)
        cand = os.path.abspath(os.path.join(root, full_path or "index.html"))
        if os.path.commonpath([root, cand]) != root:       # path traversal guard
            return Response(status_code=404)
        if os.path.isfile(cand):
            cache = ("public, max-age=31536000, immutable" if full_path.startswith("_next/static/")
                     else "no-store")
            return FileResponse(cand, headers={"Cache-Control": cache})
        if full_path.startswith("_next/") or os.path.splitext(full_path)[1]:
            return Response(status_code=404, headers={"Cache-Control": "no-store"})
        if os.path.isfile(cand + ".html"):
            return FileResponse(cand + ".html", headers={"Cache-Control": "no-store"})
        return FileResponse(os.path.join(root, "index.html"), headers={"Cache-Control": "no-store"})
