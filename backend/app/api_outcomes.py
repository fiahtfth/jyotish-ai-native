"""Outcome tracking API: a user's due predictions, and the admin backtest.

Recording an outcome reuses POST /api/predictions/{id}/outcome (main.py).
"""
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, selectinload

from .auth import current_user
from . import geo
from .astro import backtest, outcome_summary, offer_trial, preregistration
from .db import BirthProfile, ForecastTrial, PredictionRecord, User, get_db, _utcnow

router = APIRouter()


@router.get("/api/predictions/due")
def due_predictions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Issued forecasts (all of the user's profiles) whose window has ended and have no outcome yet."""
    recs = (db.query(PredictionRecord, BirthProfile.display_name).join(BirthProfile, PredictionRecord.profile_id == BirthProfile.id)
            .filter(BirthProfile.user_id == user.id, PredictionRecord.forecast == "event_indicated",
                    PredictionRecord.outcome.is_(None), PredictionRecord.window_end < date.today())
            .order_by(PredictionRecord.window_end, PredictionRecord.id).all())
    return {"due": [_row(r, name) for r, name in recs], "count": len(recs)}


@router.get("/api/predictions/history")
def answered_predictions(limit: int = Query(default=50, ge=1, le=200), user: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    """Predictions that already have a recorded outcome (newest first)."""
    recs = (db.query(PredictionRecord, BirthProfile.display_name).join(BirthProfile, PredictionRecord.profile_id == BirthProfile.id)
            .filter(BirthProfile.user_id == user.id, PredictionRecord.outcome.isnot(None))
            .order_by(PredictionRecord.outcome_at.desc()).limit(limit).all())
    return {"answered": [_row(r, name) for r, name in recs]}


def _row(r: PredictionRecord, profile_name: str = "") -> dict:
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {"id": r.id, "domain": r.domain, "event_type": r.event_type, "question": r.question,
            "success_criteria": r.success_criteria, "window_start": iso(r.window_start),
            "window_end": iso(r.window_end), "outcome": r.outcome, "event_date": iso(r.event_date),
            "registered": r.registration is not None,
            "profile_id": r.profile_id, "profile_name": profile_name,
            "created_at": r.created_at.replace(tzinfo=timezone.utc).isoformat() if r.created_at else None,
            "registration_sha256": r.registration.payload_sha256 if r.registration else None}


def _require_admin(user: User = Depends(current_user)) -> User:
    from . import main          # lazy: main includes this router
    if not main._is_admin(user):
        raise HTTPException(403, "not authorised")
    return user


@router.get("/api/admin/forecast-coverage")
def admin_forecast_coverage(days: int = Query(default=90, ge=1, le=366),
                            admin: User = Depends(_require_admin), db: Session = Depends(get_db)):
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    cutoff = now.replace(tzinfo=None) - timedelta(days=days)
    rows = (db.query(PredictionRecord).options(selectinload(PredictionRecord.registration))
            .filter(PredictionRecord.created_at >= cutoff).order_by(PredictionRecord.id).yield_per(500))
    return {"since": cutoff.replace(tzinfo=timezone.utc).isoformat(),
            **outcome_summary.summarize(rows, now.date())}


@router.get("/api/admin/backtest")
def admin_backtest(refresh: bool = Query(default=False), admin: User = Depends(_require_admin),
                   db: Session = Depends(get_db)):
    """Latest stored backtest report; with refresh=true (or none stored) recompute from the
    recorded outcomes and, when refreshed, write backend/data/backtest_report.{json,md}."""
    report = None if refresh else backtest.load_report()
    if report is None:
        rows, excluded = backtest.rows_from_db(db)
        report = backtest.build_report(rows, exclusions=excluded)
        if refresh:
            backtest.write_report(report)
    return report


# Study enrolment is independent of the follow-up preference and credit ledger.

class Enrolment(BaseModel):
    consent: Literal[True]
    stage: Literal["not_searching", "applying", "interviewing", "awaiting_approval"]
    scheduled: date | None = None


class StudyOutcome(BaseModel):
    outcome: Literal["happened", "did_not", "unsure", "skip"]
    event_date: date | None = None


def _study_owner(db, user, profile_id):
    from .chat.orchestrator import is_minor
    p = db.query(BirthProfile).filter_by(user_id=user.id, id=profile_id, relation="self").first()
    if not p:
        raise HTTPException(404, "Profile unavailable")
    row = db.query(ForecastTrial).filter_by(user_id=user.id, profile_id=p.id, event_type="job_offer").first()
    eligible = bool(p.chart_json and p.predictions_allowed and p.year and p.month and p.day and not is_minor(p))
    return p, row, eligible


def _status(row, eligible, user):
    p = offer_trial.read(row) if row else None
    checkin_at = None
    if eligible and p and not row.outcome:
        day = date.fromisoformat(p["end"]) + timedelta(days=1)
        checkin_at = datetime.combine(day, datetime.min.time(), geo.forecast_zone(p.get("calendar", {}))).astimezone(timezone.utc)
    return {"eligible": eligible, "enrolled": bool(row), "followups": bool(user.prediction_followups),
            "start": p["start"] if p else None, "end": p["end"] if p else None,
            "checkin_at": checkin_at,
            "due": bool(checkin_at and _utcnow().replace(tzinfo=timezone.utc) >= checkin_at),
            "completed": bool(row and row.outcome)}


@router.get("/api/offer-study/{profile_id}")
def study_status(profile_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _, row, eligible = _study_owner(db, user, profile_id)
    return _status(row, eligible, user)


@router.post("/api/offer-study/{profile_id}")
def study_join(profile_id: int, body: Enrolment, user: User = Depends(current_user), db: Session = Depends(get_db)):
    profile, row, eligible = _study_owner(db, user, profile_id)
    if not eligible or row:
        raise HTTPException(409, "Study unavailable or already enrolled")
    now = _utcnow()
    from .chat.orchestrator import residence_birth
    today = geo.forecast_day(now, geo.forecast_calendar(residence_birth(profile)))
    if body.scheduled and (body.stage != "interviewing" or
                           not today < body.scheduled <= today+timedelta(days=90)):
        raise HTTPException(422, "Use an upcoming interview within the study period")
    earlier = db.query(ForecastTrial).filter(ForecastTrial.outcome_at < now).order_by(ForecastTrial.id)
    payload = offer_trial.freeze(profile, now, body.stage, body.scheduled, earlier)
    row = ForecastTrial(profile_id=profile.id, user_id=user.id, event_type="job_offer", registered_at=now,
                        payload_json=preregistration.canonical(payload), payload_sha256=preregistration.sha256(payload))
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Already enrolled")
    return _status(row, eligible, user)


@router.put("/api/offer-study/{profile_id}")
def study_checkin(profile_id: int, body: StudyOutcome, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _, row, eligible = _study_owner(db, user, profile_id)
    status = _status(row, eligible, user)
    if not status["due"]:
        raise HTTPException(409, "No check-in due")
    if ((body.outcome == "happened") != bool(body.event_date) or
            (body.event_date and not status["start"] <= str(body.event_date) <= status["end"])):
        raise HTTPException(422, "Enter the first written offer date within this period only if it happened.")
    changed = db.query(ForecastTrial).filter_by(id=row.id, outcome=None).update(
        {"outcome": body.outcome, "event_date": body.event_date, "outcome_at": _utcnow()})
    if not changed:
        raise HTTPException(409, "Check-in already recorded")
    db.commit()
    return _status(row, eligible, user)


@router.delete("/api/offer-study/{profile_id}")
def study_withdraw(profile_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _, row, eligible = _study_owner(db, user, profile_id)
    if row:
        db.delete(row)
        db.commit()
    return _status(None, eligible, user)


@router.get("/api/admin/offer-study")
def study_report(admin: User = Depends(_require_admin), db: Session = Depends(get_db)):
    return offer_trial.report(db.query(ForecastTrial).all(), _utcnow())
