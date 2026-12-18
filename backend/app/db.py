import os
import secrets
from sqlalchemy import (
    Column, Integer, String, Float, Boolean, Date, DateTime, Text, ForeignKey, UniqueConstraint,
    create_engine, false, true, inspect, text,
)
from sqlalchemy import event
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from datetime import datetime, timezone
from .config import settings


def _utcnow() -> datetime:
    """Naive UTC timestamp (replacement for the deprecated datetime.utcnow)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)

_url = settings.DATABASE_URL
# normalize postgres URLs to the psycopg2 driver
if _url.startswith("postgres://"):
    _url = "postgresql+psycopg2://" + _url.split("://", 1)[1]
elif _url.startswith("postgresql://") and "+psycopg2" not in _url:
    _url = "postgresql+psycopg2://" + _url.split("://", 1)[1]
_is_sqlite = _url.startswith("sqlite")
_connect_args = {"check_same_thread": False} if _is_sqlite else {}
_pool_kwargs = {} if _is_sqlite else {"pool_recycle": 240}
engine_db = create_engine(_url, connect_args=_connect_args, pool_pre_ping=True, **_pool_kwargs)
SessionLocal = sessionmaker(bind=engine_db, autoflush=False)
Base = declarative_base()


def new_token_nonce() -> str:
    return secrets.token_hex(16)


class User(Base):
    __tablename__ = "users"
    __table_args__ = {"sqlite_autoincrement": True}
    id = Column(Integer, primary_key=True)
    # Random per-account value embedded in JWTs; tokens for a deleted account
    # never match a later account that reuses the same id.
    token_nonce = Column(String, nullable=False, default=new_token_nonce)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    display_name = Column(String, default="")
    # Retained for audit/compatibility; enabled when service terms are accepted.
    llm_consent = Column(Boolean, default=False)
    llm_consent_at = Column(DateTime, nullable=True)
    terms_version = Column(String, nullable=True)
    terms_accepted_at = Column(DateTime, nullable=True)
    email_verified = Column(Boolean, nullable=False, default=False, server_default=false())
    prediction_followups = Column(Boolean, nullable=False, default=False, server_default=false())
    # account holder confirmed they are 18 or older (DPDP: no child accounts)
    age_confirmed_at = Column(DateTime, nullable=True)
    # set when the user withdrew consent for AI processing without deleting the account
    ai_withdrawn_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    # the birth profile (person) the chat/chart/calibration endpoints act on;
    # plain integer, validated against the user's own profiles on every use
    active_profile_id = Column(Integer, nullable=True)
    profiles = relationship("BirthProfile", back_populates="user",
                            cascade="all, delete-orphan", order_by="BirthProfile.id")
    conversations = relationship("Conversation", back_populates="user",
                                 cascade="all, delete-orphan")
    auth_tokens = relationship("AuthToken", cascade="all, delete-orphan")


class AuthToken(Base):
    """Single-use emailed token (password reset / email verification).
    Only the SHA-256 hash of the token is stored."""
    __tablename__ = "auth_tokens"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    purpose = Column(String, nullable=False)          # reset | verify
    token_hash = Column(String, nullable=False, unique=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)


class BirthProfile(Base):
    __tablename__ = "birth_profiles"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    display_name = Column(String, default="")
    # who this chart is for, relative to the account owner
    relation = Column(String, nullable=False, default="self", server_default="self")
    permission_confirmed_at = Column(DateTime, nullable=True)
    reported_partner_state = Column(String(80), nullable=True)  # Supplied background, independent of the chart.
    # optional: used for matching; female|male|other|prefer_not_to_say
    gender = Column(String, nullable=True)
    # optional current residence (desha for transits/panchang); the birthplace stays the chart anchor
    residence_name = Column(String, nullable=True)
    residence_state = Column(String, nullable=True)
    residence_country = Column(String, nullable=True)
    residence_lat = Column(Float, nullable=True)
    residence_lon = Column(Float, nullable=True)
    residence_timezone_name = Column(String, nullable=True)
    year = Column(Integer); month = Column(Integer); day = Column(Integer)
    hour = Column(Integer); minute = Column(Integer); second = Column(Integer, default=0)
    place_name = Column(String); place_state = Column(String, default="")
    place_country = Column(String); latitude = Column(Float); longitude = Column(Float)
    timezone_name = Column(String, default="")
    utc_offset_hours = Column(Float)
    birth_time_precision = Column(String, default="exact")  # exact|approximate|unknown
    # how the clock time was mapped to UTC (zone|lmt|manual) and what came of it
    time_basis = Column(String, nullable=False, default="zone", server_default="zone")
    utc_offset_manual = Column(Float, nullable=True)
    dst_fold = Column(Integer, nullable=True)              # 0|1 for a repeated local time
    offset_source = Column(String, nullable=True)          # tzdb|lmt|manual|fallback
    tz_warnings = Column(Text, nullable=True)              # JSON list of strings
    tzdb_version = Column(String, nullable=True)
    calc_preset = Column(String, nullable=False, default="default", server_default="default")
    chart_json = Column(Text, default="")          # locked facts cache
    calc_fingerprint = Column(String, default="")
    calibration_state = Column(String, default="pending")  # pending|calibrated|partial|uncalibrated|insufficient_history|skipped
    predictions_allowed = Column(Boolean, default=False)
    rectified_from = Column(String, nullable=True)  # original "YYYY-MM-DD HH:MM:SS" if rectified
    # automatic (feedback-based) rectification already tried for this birth data
    rectification_attempted = Column(Boolean, nullable=False, default=False)
    # milestone-based time search already run for this birth data
    milestone_search_done = Column(Boolean, nullable=False, default=False)
    # core-engine chart check over the user's dated events:
    # None = not checked yet; good | partial | poor
    personal_fit = Column(String, nullable=True)
    # palmistry reading summary (JSON text); null until the first palm scan. Never stores the photo.
    palm_analysis = Column(Text, nullable=True)
    palm_enabled = Column(Boolean, nullable=False, default=True, server_default=true())
    palm_scan_used = Column(Boolean, nullable=False, default=False, server_default=false())
    palm_revision = Column(Integer, nullable=False, default=0, server_default="0")
    user = relationship("User", back_populates="profiles")
    conversations = relationship("Conversation", back_populates="profile",
                                 cascade="all, delete-orphan")
    calibrations = relationship("CalibrationEvent", back_populates="profile",
                                cascade="all, delete-orphan")
    trials = relationship("ForecastTrial", cascade="all, delete-orphan")
    predictions = relationship("PredictionRecord", cascade="all, delete-orphan",
                               order_by="PredictionRecord.id")
    milestones = relationship("UserMilestone", cascade="all, delete-orphan",
                              order_by="UserMilestone.id")


class CalibrationEvent(Base):
    __tablename__ = "calibration_events"
    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("birth_profiles.id"))
    event_id = Column(String)
    domain = Column(String)
    predicted_event = Column(Text)
    predicted_window_start = Column(String)
    predicted_window_end = Column(String)
    user_feedback = Column(String, default="")       # confirmed|partial|rejected|unknown
    actual_date = Column(String, default="")
    matched = Column(Boolean, default=False)
    rules_evaluated = Column(Text, default="")
    pillars_json = Column(Text, default="")
    chat_text = Column(Text, default="")
    calc_fingerprint = Column(String)
    asked = Column(Boolean, default=False)
    profile = relationship("BirthProfile", back_populates="calibrations")


class PredictionRecord(Base):
    """A future-domain analysis we gave, kept so we can ask afterwards whether
    it happened (track record)."""
    __tablename__ = "prediction_records"
    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("birth_profiles.id"), nullable=False, index=True)
    domain = Column(String)
    question = Column(Text)
    window_start = Column(Date)
    window_end = Column(Date)
    convergence = Column(String, default="")
    layer_verdicts = Column(Text, nullable=True)   # JSON: each precision filter's verdict
    protocol = Column(String, nullable=True)
    forecast = Column(String, nullable=True)     # event_indicated|abstain; NULL for legacy records
    event_type = Column(String, nullable=True)
    success_criteria = Column(Text, nullable=True)
    snapshot_json = Column(Text, nullable=True)  # frozen calculations, decision and final reply
    created_at = Column(DateTime, default=_utcnow)
    followup_asked_at = Column(DateTime, nullable=True)
    outcome = Column(String, nullable=True)   # happened|partly|did_not|unsure
    outcome_at = Column(DateTime, nullable=True)
    event_date = Column(Date, nullable=True)
    registration = relationship("PredictionRegistration", uselist=False, cascade="all, delete-orphan",
                                back_populates="prediction")


class PreRegistrationError(Exception):
    """Raised when code tries to edit a pre-registered prediction field."""


# Everything except these outcome-capture fields is frozen once a prediction is saved.
OUTCOME_FIELDS = frozenset({"followup_asked_at", "outcome", "outcome_at", "event_date"})


class PredictionRegistration(Base):
    """Immutable pre-registration of a prediction: rule IDs fired per pillar,
    convergence, promise, window, event definition, settings fingerprint,
    rule-pack version/hash, app version, timestamp. payload_sha256 covers the
    canonical payload; rows can be inserted (and erased with the account) but
    never updated."""
    __tablename__ = "prediction_registrations"
    id = Column(Integer, primary_key=True)
    prediction_id = Column(Integer, ForeignKey("prediction_records.id"), nullable=False, unique=True)
    payload_json = Column(Text, nullable=False)
    payload_sha256 = Column(String, nullable=False)
    created_at = Column(DateTime, default=_utcnow)
    prediction = relationship("PredictionRecord", back_populates="registration")


@event.listens_for(PredictionRecord, "before_update")
def _guard_prediction_update(mapper, connection, target):
    st = inspect(target)
    changed = [a.key for a in st.mapper.column_attrs
               if a.key not in OUTCOME_FIELDS and st.attrs[a.key].history.has_changes()]
    if changed:
        raise PreRegistrationError(f"pre-registered prediction fields are immutable: {sorted(changed)}")


@event.listens_for(PredictionRegistration, "before_update")
def _guard_registration_update(mapper, connection, target):
    raise PreRegistrationError("a prediction pre-registration can never be edited")


class UserMilestone(Base):
    """A dated life event the user reported after calibration failed; used
    only to search for a better-fitting birth time (never to unlock
    predictions — user-supplied events aren't falsifiable checks)."""
    __tablename__ = "user_milestones"
    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("birth_profiles.id"), nullable=False, index=True)
    domain = Column(String, nullable=True)       # None until the user tells us
    description = Column(Text, default="")
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=_utcnow)


class Conversation(Base):
    __tablename__ = "conversations"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    profile_id = Column(Integer, ForeignKey("birth_profiles.id"), index=True)
    title = Column(String, default="Conversation")
    state = Column(String, default="cal_intro")  # cal_intro|cal_ask|cal_followup|open|rectify|rectify_collect|rectify_domain|rectify_confirm
    pending_event_id = Column(String, default="")
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)
    user = relationship("User", back_populates="conversations")
    profile = relationship("BirthProfile", back_populates="conversations")
    messages = relationship("Message", back_populates="conversation",
                            cascade="all, delete-orphan", order_by="Message.id")


class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"))
    role = Column(String)          # user | assistant
    content = Column(Text)
    kind = Column(String, default="text")        # text|chart|options|notice
    meta_json = Column(Text, default="")
    created_at = Column(DateTime, default=_utcnow)
    conversation = relationship("Conversation", back_populates="messages")
    feedback = relationship("MessageFeedback", cascade="all, delete-orphan")


class MessageFeedback(Base):
    """One thumbs up (+1) / down (-1) per user per assistant message."""
    __tablename__ = "message_feedback"
    __table_args__ = (UniqueConstraint("message_id", "user_id",
                                       name="uq_message_feedback_msg_user"),)
    id = Column(Integer, primary_key=True)
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    rating = Column(Integer, nullable=False)
    comment = Column(Text, default="")
    created_at = Column(DateTime, default=_utcnow)


class ProblemReport(Base):
    __tablename__ = "problem_reports"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    text = Column(Text, nullable=False)
    context_json = Column(Text, default="")
    created_at = Column(DateTime, default=_utcnow)


class SynthesisCache(Base):
    """Hash-keyed cache for one-time rewrites of deterministic client text.
    Rows are shared across users because the cache key is only the input text
    and language, never account or birth-profile data."""
    __tablename__ = "synthesis_cache"
    input_hash = Column(String, primary_key=True)
    lang = Column(String, nullable=False)
    input_text = Column(Text, nullable=False)
    output_text = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_utcnow)


class CreditBalance(Base):
    """Current free/paid credit buckets. Free credits expire daily; paid credits persist."""
    __tablename__ = "credit_balances"
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    free_credits = Column(Integer, nullable=False, default=0, server_default="0")
    paid_credits = Column(Integer, nullable=False, default=0, server_default="0")
    # paid_credits remains the carryover total for existing clients. Legacy gifts
    # are the difference between carryover and purchased credits.
    purchased_credits = Column(Integer, nullable=False, default=0, server_default="0")
    test_credits = Column(Integer, nullable=False, default=0, server_default="0")
    purchases_paused = Column(Boolean, nullable=False, default=False, server_default=false())
    last_grant_day = Column(Date, nullable=True)


class CreditCoupon(Base):
    __tablename__ = "credit_coupons"
    digest = Column(String(64), primary_key=True)
    amount = Column(Integer, nullable=False)
    # Keep spent single-use codes unusable even after account deletion.
    redeemed_at = Column(DateTime, nullable=True)
    multi_use = Column(Boolean, nullable=False, default=False, server_default=false())


    expires_at = Column(DateTime)
    max_uses = Column(Integer)
    uses = Column(Integer, nullable=False, default=0, server_default="0")
    eligible_user_id = Column(Integer)
    disabled = Column(Boolean, nullable=False, default=False, server_default=false())


class CreditTransaction(Base):
    """Signed audit ledger for every credit movement."""
    __tablename__ = "credit_transactions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    kind = Column(String, nullable=False)      # daily_grant|free_expire|question_charge|purchase|adjustment|gift
    amount = Column(Integer, nullable=False)   # signed credits in the affected bucket
    bucket = Column(String, nullable=False)    # free|paid
    balance_free_after = Column(Integer, nullable=False)
    balance_paid_after = Column(Integer, nullable=False)
    note = Column(Text, nullable=True)
    gift_reference = Column(String(96), unique=True, index=True)


class BillingPolicy(Base):
    __tablename__ = "billing_policies"
    version = Column(Integer, primary_key=True, autoincrement=False)
    config = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=_utcnow)


class BillingAudit(Base):
    __tablename__ = "billing_audit"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    actor = Column(Integer, nullable=False)
    subject = Column(Integer)
    action = Column(String(48), nullable=False)
    reason = Column(String(240), nullable=False)
    reference = Column(String(128), unique=True)


class PlayOrder(Base):
    """Quote and immutable entitlement, bound to Play's obfuscated profile id."""
    __tablename__ = "play_orders"
    id = Column(String(48), primary_key=True)
    user_id = Column(Integer, index=True)
    account = Column(String(64))
    sku = Column(String(128), nullable=False)
    version = Column(Integer, nullable=False)
    mode = Column(String(8), nullable=False)
    paise = Column(Integer, nullable=False)
    credits = Column(Integer, nullable=False)
    bonus = Column(Integer, nullable=False)
    status = Column(String(32), nullable=False)
    order_id = Column(String(128), unique=True)
    digest = Column(String(64), unique=True)
    ciphertext = Column(Text)
    actual_paise = Column(Integer)
    net_paise = Column(Integer)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    granted_at = Column(DateTime)
    consumed_at = Column(DateTime)
    refunded_at = Column(DateTime)
    shortfall = Column(Integer, nullable=False, default=0, server_default="0")
    checked_at = Column(DateTime)


class ReadingUsage(Base):
    __tablename__ = "reading_usage"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow, index=True)
    user_id = Column(Integer)
    service = Column(String(32), nullable=False)
    credits = Column(Integer, nullable=False)
    purchased = Column(Integer, nullable=False)
    inputs = Column(Integer, nullable=False)
    outputs = Column(Integer, nullable=False)


_BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BASELINE_REVISION = "0001"


def _alembic_config(connection):
    from alembic.config import Config
    cfg = Config(os.path.join(_BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(_BACKEND_DIR, "alembic"))
    cfg.attributes["connection"] = connection
    return cfg


def init_db(eng=None):
    """Bring the schema to Alembic head. Databases created before Alembic
    (tables but no alembic_version) first get the old ad-hoc column fixes, are
    stamped at the baseline revision, and are then upgraded."""
    from alembic import command
    eng = eng or engine_db
    with eng.begin() as conn:
        if conn.dialect.name == "postgresql":
            # serialise concurrent workers booting at once; released on commit
            conn.execute(text("SELECT pg_advisory_xact_lock(7461902)"))
        cfg = _alembic_config(conn)
        tables = set(inspect(conn).get_table_names())
        if "users" in tables and "alembic_version" not in tables:
            _legacy_fixups(conn)
            command.stamp(cfg, BASELINE_REVISION)
        command.upgrade(cfg, "head")


def _legacy_fixups(conn):
    """Pre-Alembic schema repairs; the result matches revision 0001."""
    _migrate_token_nonce(conn)
    _add_column(conn, "birth_profiles", "rectified_from", "VARCHAR")
    _add_column(conn, "users", "llm_consent", "BOOLEAN")
    _add_column(conn, "users", "llm_consent_at", "TIMESTAMP")


def _add_column(conn, table: str, column: str, ddl_type: str):
    """Add a nullable column if an older table lacks it (pre-Alembic DBs only)."""
    cols = {c["name"] for c in inspect(conn).get_columns(table)}
    if column not in cols:
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type}"))


def _migrate_token_nonce(conn):
    cols = {c["name"] for c in inspect(conn).get_columns("users")}
    if "token_nonce" not in cols:
        conn.execute(text("ALTER TABLE users ADD COLUMN token_nonce VARCHAR"))
    ids = conn.execute(text("SELECT id FROM users WHERE token_nonce IS NULL")).scalars().all()
    for uid in ids:
        conn.execute(text("UPDATE users SET token_nonce = :n WHERE id = :i AND token_nonce IS NULL"),
                     {"n": new_token_nonce(), "i": uid})


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class ForecastTrial(Base):
    __tablename__ = "forecast_trials"
    __table_args__ = (UniqueConstraint("user_id", "event_type", name="uq_trial_user_event"),)
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    profile_id = Column(Integer, ForeignKey("birth_profiles.id", ondelete="CASCADE"), nullable=False)
    event_type = Column(String(32), nullable=False)
    registered_at = Column(DateTime, nullable=False, default=_utcnow)
    payload_json = Column(Text, nullable=False)
    payload_sha256 = Column(String(64), nullable=False)
    outcome = Column(String(24))
    event_date = Column(Date)
    outcome_at = Column(DateTime)


@event.listens_for(ForecastTrial, "before_update")
def _protect_trial(mapper, connection, target):
    if any(inspect(target).attrs[k].history.has_changes() for k in
           ("profile_id", "user_id", "registered_at", "event_type", "payload_json", "payload_sha256")):
        raise ValueError("Study registration is frozen")
