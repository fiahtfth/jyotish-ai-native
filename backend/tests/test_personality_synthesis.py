"""One-time LLM synthesis of the deterministic personality greeting."""
from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import api_extra
from app.api_extra import PersonalitySynthesisIn
from app.db import Base, SynthesisCache
from app.llm import providers
from app.policy import TERMS_VERSION

TEMPLATE = (
    "Your Moon is in Uttara Ashadha nakshatra, and Taurus ascendant gives calm steadiness. "
    "Saturn major period, Jupiter sub-period until 2026-05-15 brings a disciplined learning theme."
)
SYNTHESIZED = (
    "Uttara Ashadha gives you a quietly purposeful nature, while Taurus ascendant adds calm "
    "steadiness and patience. With Saturn shaping the major period and Jupiter colouring the "
    "sub-period until 2026-05-15, this chapter supports disciplined learning, maturity and warm confidence."
)


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[SynthesisCache.__table__])
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture(autouse=True)
def terms(monkeypatch):
    monkeypatch.setattr(api_extra, "_main", lambda: SimpleNamespace(
        _require_ai_terms=lambda user: None))


@pytest.fixture
def user():
    return SimpleNamespace(ai_withdrawn_at=None, llm_consent=True, terms_version=TERMS_VERSION)


def call(db, user, text=TEMPLATE, lang="en"):
    return api_extra.personality_synthesize(PersonalitySynthesisIn(text=text, lang=lang), user, db)


def test_cache_miss_synthesizes_and_stores(db, user, monkeypatch):
    calls = []

    def direct(system, messages, timeout):
        calls.append((system, messages, timeout))
        return SYNTHESIZED, "groq"

    monkeypatch.setattr(providers, "direct_generate", direct)
    out = call(db, user)
    assert out == {"synthesis": SYNTHESIZED}
    assert len(calls) == 1
    assert "write entirely in English" in calls[0][0]
    assert calls[0][1] == [{"role": "user", "content": TEMPLATE}]
    row = db.query(SynthesisCache).one()
    assert row.lang == "en" and row.input_text == TEMPLATE and row.output_text == SYNTHESIZED


def test_second_call_hits_cache_without_provider(db, user, monkeypatch):
    calls = []

    def direct(*args, **kwargs):
        calls.append((args, kwargs))
        return SYNTHESIZED, "groq"

    monkeypatch.setattr(providers, "direct_generate", direct)
    assert call(db, user)["synthesis"] == SYNTHESIZED
    assert call(db, user)["synthesis"] == SYNTHESIZED
    assert len(calls) == 1
    assert db.query(SynthesisCache).count() == 1


@pytest.mark.parametrize("result", [("", "offline"), None])
def test_provider_offline_or_failure_returns_null_and_caches_nothing(db, user, monkeypatch, result):
    def direct(*args):
        if result is None:
            raise RuntimeError("provider down")
        return result

    monkeypatch.setattr(providers, "direct_generate", direct)
    assert call(db, user) == {"synthesis": None}
    assert db.query(SynthesisCache).count() == 0


@pytest.mark.parametrize("withdrawn,missing_consent", [(True, False), (False, True)])
def test_consent_withdrawn_user_gets_null_without_provider(db, user, monkeypatch,
                                                           withdrawn, missing_consent):
    user.ai_withdrawn_at = datetime.now() if withdrawn else None
    user.llm_consent = not missing_consent
    monkeypatch.setattr(providers, "direct_generate",
                        lambda *args: pytest.fail("provider must not be called"))
    assert call(db, user) == {"synthesis": None}
    assert db.query(SynthesisCache).count() == 0


def test_degenerate_output_is_not_cached(db, user, monkeypatch):
    monkeypatch.setattr(providers, "direct_generate",
                        lambda *args: ("A lovely flowing answer with no chart facts.", "groq"))
    assert call(db, user) == {"synthesis": None}
    assert db.query(SynthesisCache).count() == 0


def test_direct_generate_uses_provider_fallback_without_offline_text(monkeypatch):
    monkeypatch.setattr(providers.settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers.settings, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(providers.settings, "GROQ_API_KEY", "test")
    monkeypatch.setattr(providers.settings, "LLM_EXTERNAL_CONSENT", True)

    def failing(system, messages, timeout=None):
        raise RuntimeError("primary down")

    monkeypatch.setitem(providers.PROVIDERS, "gemini", failing)
    monkeypatch.setitem(providers.PROVIDERS, "groq", lambda *args, **kwargs: SYNTHESIZED)
    text, provider = providers.direct_generate("system", [{"role": "user", "content": TEMPLATE}])
    assert (text, provider) == (SYNTHESIZED, "groq")

    monkeypatch.setitem(providers.PROVIDERS, "groq", failing)
    monkeypatch.setattr(providers.settings, "OPENROUTER_API_KEY", "")
    assert providers.direct_generate("system", [{"role": "user", "content": TEMPLATE}]) == ("", "offline")
