"""Shared fixtures.

Chat-flow tests were written against the four-pillar engine (IMPLEMENTATION_PLAN.md:
'ENGINE=pillars keeps the old behaviour for tests/comparison'), so the suites that
assert the legacy reply path pin ENGINE=pillars. Tests for the core engine's chat
path set ENGINE=core explicitly.
"""
import pytest

from app.config import settings
from tests import jhora_oracle

jhora_oracle.install_sync()      # every apply_frame(cs) in a test also configures the PyJHora oracle

# Modules that exercise the legacy pillars/chat-analysis path.
_PILLARS_MODULES = {
    "test_chat_llm_first",
    "test_consult_flow",
    "test_jyotish",
    "test_precision",
    "test_trust_safety",
}


@pytest.fixture(autouse=True)
def _legacy_engine(monkeypatch, request):
    if request.module.__name__.rsplit(".", 1)[-1] in _PILLARS_MODULES:
        monkeypatch.setattr(settings, "ENGINE", "pillars")


@pytest.fixture(scope="module")
def oracle_hooks():
    """PyJHora's dasha functions (the oracles of the dasha parity modules) count dasha years like the app
    for the duration of the module; the runtime itself no longer patches PyJHora."""
    if jhora_oracle.const is None:
        yield
        return
    from app.astro import engine
    jhora_oracle.install()
    engine._applied = None            # the next apply() must re-run the wrapped sync
    yield
    jhora_oracle.uninstall()
    engine._applied = None


@pytest.fixture
def pyjhora_compat(monkeypatch):
    """Every legacy switch on (app/astro/legacy.py): the native code then reproduces PyJHora, which the
    parity modules compare against. The default (switches off) is the corrected 2026-12 behaviour."""
    from app.astro import legacy
    for name in legacy.all_flags():
        monkeypatch.setattr(legacy, name, True)
