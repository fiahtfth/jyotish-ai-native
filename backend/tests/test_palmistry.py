"""Palmistry: consent gates, validation, first-scan-free credits, persistence,
chat-history integration and blending into chart readings."""
import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image

from app import api_extra
from app.chat import orchestrator, palm_controls
from app.config import settings
from app.db import BirthProfile, CreditBalance, CreditTransaction, SessionLocal
from app.llm import providers
from tests.test_jyotish import client, register_and_profile, _reset_auth_throttle  # noqa: F401

REAL_PALM_READING = providers.palm_reading

READING = {"reading": "Your palm shows a steady, patient nature.",
           "sections": {"heart_line": "Deep and steady.", "head_line": "Clear.",
                        "life_line": "Strong.", "fate_line": "", "mounts": "",
                        "summary": "A steady, patient nature."}}


def _textured(size):
    # Gross exposure and contrast checks run before the vision stub.
    from PIL import ImageDraw
    image = Image.new("RGB", size, "peru")
    draw = ImageDraw.Draw(image)
    for x in range(0, size[0], 32):
        draw.line((x, 0, x+90, size[1]), fill="maroon", width=5)
    return image


def _observation(feature):
    return dict(feature=feature, polarity="positive", visibility="clear", views=["full"],
                confidence="high", agreement="single")


def _photo(fmt="JPEG", size=(400, 400)):
    output = io.BytesIO()
    _textured(size).save(output, format=fmt)
    return output.getvalue()


def _scan(h, pid, data=None, mime="image/jpeg", **form):
    files = {"image": ("palm.jpg", data if data is not None else _photo(), mime)}
    fields = {"profile_id": str(pid)}
    fields.update({key: str(value) for key, value in form.items()})
    return client.post("/api/palmistry", files=files, data=fields, headers=h)


@pytest.fixture
def palm_user(monkeypatch):
    """A registered user whose conversation is open, with vision stubbed and the
    CV pipeline unavailable (so tests never spawn the torch sidecar)."""
    def no_cv(data):
        raise RuntimeError("cv disabled in tests")
    monkeypatch.setattr(api_extra.palm_cv, "analyze", no_cv)
    monkeypatch.setattr(providers, "palm_reading", lambda *a, **k: dict(READING))
    h = register_and_profile()
    client.get("/api/chat/history", headers=h)  # opens the conversation
    pid = client.get("/api/auth/me", headers=h).json()["active_profile_id"]
    return h, pid


def _profile(pid):
    db = SessionLocal()
    try:
        db.expire_all()
        return db.get(BirthProfile, pid)
    finally:
        db.close()


def _credits(h):
    db = SessionLocal()
    try:
        db.expire_all()
        uid = client.get("/api/auth/me", headers=h).json()["id"]
        row = db.get(CreditBalance, uid)
        return None if row is None else (row.free_credits or 0) + (row.paid_credits or 0)
    finally:
        db.close()


@pytest.mark.parametrize(("text", "lang", "action"), [
    ("i want to show my palm", "en", "Share palm photo"),
    ("i want to show you my palm", "en", "Share palm photo"),
    ("Can I upload a photo of my palm?", "en", "Share palm photo"),
    ("मैं आपको अपनी हथेली दिखाना चाहती हूँ।", "hi", "हथेली की तस्वीर भेजें"),
    ("Mujhe apni hatheli ki photo bhejni hai", "hinglish", "Share palm photo"),
])
def test_palm_capture_request_opens_a_free_chat_action(palm_user, monkeypatch, text, lang, action):
    h, pid = palm_user
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only")
    monkeypatch.setattr(settings, "LLM_EXTERNAL_CONSENT", True)
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 0)

    def unexpected_chart(*args, **kwargs):
        pytest.fail("A capture request must never start a chart reading")

    monkeypatch.setattr(orchestrator, "reading_facts", unexpected_chart)
    body = {"text": text, "language": lang, "profile_id": pid, "turn_id": "palm-capture-test-turn"}
    first = client.post("/api/chat/stream", headers=h, json=body)
    assert first.status_code == 200, first.text
    event, = [json.loads(line.removeprefix("data: ")) for line in first.text.splitlines()
              if line.startswith("data: ")]
    assert event["type"] == "done"
    assert event["credits_remaining"] == _credits(h) == 0
    reply = event["messages"][-1]
    assert action in reply["content"]
    assert reply["meta"]["palm_capture_profile_id"] == pid
    assert reply["meta"]["service_free"] is True
    assert reply["meta"]["quality"]["charged"] is False
    retry = client.post("/api/chat/send", headers=h, json=body)
    assert retry.status_code == 200, retry.text
    assert retry.json()[-1]["id"] == reply["id"]


def test_palm_capture_respects_consent_and_availability(palm_user, monkeypatch):
    h, _ = palm_user
    monkeypatch.setattr(settings, "LLM_PROVIDER", "offline")
    body = {"text": "I want to show you my palm"}
    response = client.post("/api/chat/send", headers=h, json=body)
    assert response.status_code == 200, response.text
    reply = response.json()[-1]
    assert "temporarily unavailable" in reply["content"]
    assert "palm_capture_profile_id" not in reply["meta"]

    client.post("/api/auth/me/withdraw-consent", headers=h)
    response = client.post("/api/chat/send", headers=h, json=body)
    assert response.status_code == 200, response.text
    reply = response.json()[-1]
    assert "Privacy and data" in reply["content"]
    assert "palm_capture_profile_id" not in reply["meta"]


@pytest.mark.parametrize("text", [
    "Combine my Kundali, palm and numerology for a career reading",
    "What does my saved palm reading say about my career?",
    "Compare our palms",
    "Can I show you my birth chart?",
])
def test_palm_capture_does_not_intercept_other_questions(text):
    assert not palm_controls.is_capture_request(text)


# ------------------------------------------------------------------ consent

def test_withdrawn_consent_blocks_upload(palm_user):
    h, pid = palm_user
    client.post("/api/auth/me/withdraw-consent", headers=h)
    r = _scan(h, pid)
    assert r.status_code == 403


def test_other_users_profile_rejected(palm_user):
    h, pid = palm_user
    other = register_and_profile()
    r = _scan(other, pid)
    assert r.status_code in (403, 404)


def test_scan_before_conversation_open_409(palm_user):
    h, _ = palm_user
    # A second profile whose conversation has never been opened.
    r = client.post("/api/profiles", headers=h, json={
        "display_name": "B", "relation": "spouse", "year": 1992, "month": 3, "day": 2,
        "hour": 8, "minute": 0, "place_name": "Chennai", "place_state": "TN",
        "place_country": "India", "latitude": 13.08, "longitude": 80.27,
        "birth_time_precision": "exact", "permission_confirmed": True})
    assert r.status_code == 200, r.text
    new_pid = r.json()["id"]
    assert _scan(h, new_pid).status_code == 409


# ------------------------------------------------------------------ validation

@pytest.mark.parametrize("data,mime,status", [
    (b"", "image/jpeg", 422),
    (b"x", "text/plain", 415),
    (b"not a photo", "image/jpeg", 422),
    (b"x" * (8 * 1024 * 1024 + 1), "image/jpeg", 413),
])
def test_upload_validation(palm_user, data, mime, status):
    h, pid = palm_user
    assert _scan(h, pid, data=data, mime=mime).status_code == status


# ------------------------------------------------------------------ the scan itself

def test_first_scan_free_and_persisted(palm_user, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 30)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    h, pid = palm_user
    before = _credits(h)
    r = _scan(h, pid, hand="right", focus="What does my palm say about my career?")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["free_scan"] is True
    assert body["reading"] == READING["reading"]
    assert body["sections"]["heart_line"] == "Deep and steady."
    # free scan: credits untouched (the daily grant may not even exist yet)
    assert _credits(h) in (before, None) or _credits(h) == before
    # analysis persisted on the profile, photo never stored
    record = json.loads(_profile(pid).palm_analysis)
    assert record["hand"] == "right"
    assert record["sections"]["summary"] == "A steady, patient nature."
    assert record["cv_status"] == "unavailable"
    # the reading is in the chat history as a palm message
    history = client.get(f"/api/chat/history?profile_id={pid}", headers=h).json()
    palm = [m for m in history if m["kind"] == "palm"]
    assert len(palm) == 1
    assert palm[0]["content"] == READING["reading"]
    assert palm[0]["meta"]["palm"]["sections"]["heart_line"] == "Deep and steady."
    upload = [m for m in history if m["meta"].get("palm_upload")]
    assert len(upload) == 1 and "career" in upload[0]["content"]


def test_rescan_charges_credits(palm_user, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 30)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    h, pid = palm_user
    assert _scan(h, pid).status_code == 200
    r = _scan(h, pid)
    assert r.status_code == 200, r.text
    assert r.json()["free_scan"] is False
    # the lazy daily grant (30) is created by the rescan's credit check, then 10 charged
    assert _credits(h) == 20
    assert r.json()["credits_remaining"] == 20
    # one charge transaction for the rescan, none for the first scan
    db = SessionLocal()
    try:
        uid = client.get("/api/auth/me", headers=h).json()["id"]
        kinds = [row.kind for row in db.query(CreditTransaction)
                 .filter(CreditTransaction.user_id == uid,
                         CreditTransaction.kind == "question_charge")]
    finally:
        db.close()
    assert kinds == ["question_charge"]


def test_rescan_without_credits_returns_429(palm_user, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 30)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    h, pid = palm_user
    assert _scan(h, pid).status_code == 200  # free first scan
    for _ in range(3):  # drain the 30 free credits with chat questions
        assert client.post("/api/chat/send", json={"text": "What is my Moon sign?"},
                           headers=h).status_code == 200
    r = _scan(h, pid)
    assert r.status_code == 429


def test_provider_failure_charges_nothing_and_stores_nothing(palm_user, monkeypatch):
    def failing(*a, **k):
        raise RuntimeError("No palm reading was returned. Try a clearer palm photograph.")
    monkeypatch.setattr(providers, "palm_reading", failing)
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 30)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    h, pid = palm_user
    before = _credits(h)
    r = _scan(h, pid)
    assert r.status_code == 502
    assert _profile(pid).palm_analysis is None
    assert _credits(h) == before
    # a failed first scan stays free: the retry is still the first scan
    monkeypatch.setattr(providers, "palm_reading", lambda *a, **k: dict(READING))
    assert _scan(h, pid).json()["free_scan"] is True


def test_language_forwarded_to_provider(palm_user, monkeypatch):
    seen = {}
    def reading(*args, **kwargs):
        seen.update(kwargs)
        return dict(READING)
    monkeypatch.setattr(providers, "palm_reading", reading)
    h, pid = palm_user
    assert _scan(h, pid, language="hi").status_code == 200
    assert seen["language"] == "hi"


# ------------------------------------------------------------------ CV integration

def test_photo_is_resized_and_metadata_removed(palm_user, monkeypatch):
    output = io.BytesIO()
    exif = Image.Exif()
    exif[270] = "private metadata"
    _textured((2400, 1200)).save(output, format="JPEG", exif=exif)

    def analyze(data):
        with Image.open(io.BytesIO(data)) as photo:
            assert photo.size == (1600, 800)
            assert not photo.getexif()
        return {"lines": {}, "annotated_png_b64": ""}
    monkeypatch.setattr(api_extra.palm_cv, "analyze", analyze)
    h, pid = palm_user
    assert _scan(h, pid, data=output.getvalue()).status_code == 200


def test_partial_cv_diagnostics_are_forwarded(palm_user, monkeypatch):
    quality = {"status": "partial", "warnings": ["life_line_not_detected"],
               "mask_fill_fraction": 0.02, "candidate_line_count": 2,
               "landmark_template_fallback": False}
    lines = {"heart": {"present": True, "length_norm": 1.2}, "life": {"present": False}}
    monkeypatch.setattr(api_extra.palm_cv, "analyze", lambda data: {
        "lines": lines, "annotated_png_b64": "", "quality": quality})
    seen = {}
    def reading(*args, **kwargs):
        seen.update(kwargs)
        return dict(READING)
    monkeypatch.setattr(providers, "palm_reading", reading)
    h, pid = palm_user
    r = _scan(h, pid)
    assert r.status_code == 200
    assert seen["quality"] == quality
    assert seen["measurements"] == lines
    assert r.json()["cv_quality"] == quality
    assert json.loads(_profile(pid).palm_analysis)["cv_status"] == "partial"


# ------------------------------------------------------------------ provider unit tests

def test_blocked_model_response_is_controlled_error(monkeypatch):
    monkeypatch.setattr(providers.settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers.settings, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(providers.settings, "LLM_EXTERNAL_CONSENT", True)
    monkeypatch.setattr(providers.httpx, "post", lambda *a, **k: SimpleNamespace(
        raise_for_status=lambda: None, json=lambda: {"candidates": []}))
    with pytest.raises(RuntimeError, match="No palm reading"):
        providers.palm_reading(b"photo", "image/jpeg", "right", "")


def test_palm_prompt_block_assembly():
    block = providers.palm_prompt_block({
        "hand": "right", "analyzed_at": "2026-12-15T10:00:00",
        "sections": {"heart_line": "Deep.", "summary": "Steady.", "empty": ""}})
    assert "PALMISTRY" in block
    assert "2026-12-15" in block and "right hand" in block
    assert "Deep." in block and "Steady." in block
    assert "empty" not in block
    # interpretive-not-authoritative guard rails travel with the data
    assert "never present them as planetary positions" in block
    assert providers.palm_prompt_block({"sections": {}}) == ""
    assert providers.palm_prompt_block({}) == ""


# ------------------------------------------------------------------ blending

def test_palm_context_reaches_chart_readings(palm_user, monkeypatch):
    h, pid = palm_user
    assert _scan(h, pid).status_code == 200
    captured = {}
    real_generate = providers.generate
    def spy(messages, **kwargs):
        captured["palm_context"] = kwargs.get("palm_context", "")
        return real_generate(messages, **kwargs)
    monkeypatch.setattr(providers, "generate", spy)
    r = client.post("/api/chat/send", json={"text": "What does my career look like?",
                                            "profile_id": pid}, headers=h)
    assert r.status_code == 200, r.text
    assert "PALMISTRY" in (captured.get("palm_context") or "")
    assert "steady, patient nature" in captured["palm_context"]


def test_no_palm_context_without_scan(palm_user, monkeypatch):
    h, pid = palm_user
    captured = {}
    real_generate = providers.generate
    def spy(messages, **kwargs):
        captured["palm_context"] = kwargs.get("palm_context", "")
        return real_generate(messages, **kwargs)
    monkeypatch.setattr(providers, "generate", spy)
    r = client.post("/api/chat/send", json={"text": "What does my career look like?",
                                            "profile_id": pid}, headers=h)
    assert r.status_code == 200, r.text
    assert not captured.get("palm_context")


def test_palm_context_is_left_out_of_health_prompts(monkeypatch):
    # palm-line impressions must never colour a health answer — the same rule
    # the book excerpts follow
    monkeypatch.setattr(providers.settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(providers.settings, "GROQ_API_KEY", "test")
    monkeypatch.setattr(providers.settings, "LLM_EXTERNAL_CONSENT", True)
    seen = []
    monkeypatch.setitem(providers.PROVIDERS, "groq",
                        lambda system, messages, timeout: seen.append(system) or "OK")
    block = providers.palm_prompt_block({"hand": "right", "analyzed_at": "2026-12-15",
                                         "sections": {"summary": "Steady."}})
    providers.generate([{"role": "user", "content": "What does my career look like?"}],
                       palm_context=block)
    providers.generate([{"role": "user", "content": "Explain my health indicators"}],
                       palm_context=block)
    assert "PALMISTRY" in seen[0]
    assert "PALMISTRY" not in seen[1] and "HEALTH TOPIC" in seen[1]


# ------------------------------------------------------------------ compatibility

COMPAT_READING = {"reading": "Their palms show a warm bond with honest friction.",
                  "sections": {"emotional_bond": "Warm.", "mental_harmony": "Honest.",
                               "life_path": "", "challenges": "Friction.", "guidance": "",
                               "summary": "A warm bond."}}


@pytest.fixture
def two_palms(palm_user, monkeypatch):
    """Two profiles of one user, each with a completed palm scan."""
    monkeypatch.setattr(providers, "palm_compatibility", lambda *a, **k: dict(COMPAT_READING))
    h, pid = palm_user
    assert _scan(h, pid).status_code == 200
    r = client.post("/api/profiles", headers=h, json={
        "display_name": "Partner", "relation": "spouse", "year": 1992, "month": 3, "day": 2,
        "hour": 8, "minute": 0, "place_name": "Chennai", "place_state": "TN",
        "place_country": "India", "latitude": 13.08, "longitude": 80.27,
        "birth_time_precision": "exact", "permission_confirmed": True})
    assert r.status_code == 200, r.text
    pid2 = r.json()["id"]
    client.post(f"/api/profiles/{pid2}/activate", headers=h)
    client.get(f"/api/chat/history?profile_id={pid2}", headers=h)
    assert _scan(h, pid2).status_code == 200
    client.post(f"/api/profiles/{pid}/activate", headers=h)
    return h, pid, pid2


def _compat(h, a, b):
    return client.post("/api/palmistry/compatibility",
                       json={"profile_id_a": a, "profile_id_b": b, "language": "en"}, headers=h)


def test_compatibility_happy_path(two_palms, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 30)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    h, pid, pid2 = two_palms
    r = _compat(h, pid, pid2)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["reading"] == COMPAT_READING["reading"]
    assert body["sections"]["emotional_bond"] == "Warm."
    assert "kundli_note" in body
    # compatibility is always charged — the free scans do not cover it. Both
    # scans were free, so this is the first chargeable event and starts from
    # the lazily granted 30 daily credits
    assert _credits(h) == 20
    assert body["credits_remaining"] == 20
    history = client.get(f"/api/chat/history?profile_id={pid}", headers=h).json()
    matches = [m for m in history if m["kind"] == "palm_match"]
    assert len(matches) == 1
    assert matches[0]["meta"]["palm_match"]["names"]
    assert matches[0]["meta"]["palm_match"]["sections"]["emotional_bond"] == "Warm."


def test_compatibility_requires_both_scans(two_palms, monkeypatch):
    h, pid, pid2 = two_palms
    # a third profile with no scan
    r = client.post("/api/profiles", headers=h, json={
        "display_name": "C", "relation": "friend", "year": 1995, "month": 1, "day": 1,
        "hour": 8, "minute": 0, "place_name": "Chennai", "place_state": "TN",
        "place_country": "India", "latitude": 13.08, "longitude": 80.27,
        "birth_time_precision": "exact", "permission_confirmed": True})
    pid3 = r.json()["id"]
    r = _compat(h, pid, pid3)
    assert r.status_code == 409
    assert "Scan the palm first" in r.json()["detail"]


def test_compatibility_same_profile_rejected(two_palms):
    h, pid, _ = two_palms
    assert _compat(h, pid, pid).status_code == 422


def test_compatibility_consent_withdrawn_403(two_palms):
    h, pid, pid2 = two_palms
    client.post("/api/auth/me/withdraw-consent", headers=h)
    assert _compat(h, pid, pid2).status_code == 403


def test_compatibility_provider_failure_no_charge(two_palms, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 30)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    def failing(*a, **k):
        raise RuntimeError("No compatibility reading was returned. Please try again.")
    monkeypatch.setattr(providers, "palm_compatibility", failing)
    h, pid, pid2 = two_palms
    r = _compat(h, pid, pid2)
    assert r.status_code == 502
    # nothing was deducted — the balance is either untouched or the full lazy grant
    assert _credits(h) in (None, 30)


def test_compatibility_prompt_carries_both_analyses_and_kundli(two_palms, monkeypatch):
    seen = {}
    def spy(name_a, analysis_a, name_b, analysis_b, **kwargs):
        seen.update(name_a=name_a, name_b=name_b, a=analysis_a, b=analysis_b,
                    kundli_note=kwargs.get("kundli_note", ""))
        return dict(COMPAT_READING)
    monkeypatch.setattr(providers, "palm_compatibility", spy)
    h, pid, pid2 = two_palms
    assert _compat(h, pid, pid2).status_code == 200
    assert seen["a"]["sections"]["summary"] == "A steady, patient nature."
    assert seen["b"]["sections"]["summary"] == "A steady, patient nature."
    # the kundli frame is present because both profiles have exact birth times
    assert "Ashtakoota" in seen["kundli_note"]


def test_scan_uses_cached_chart_and_keeps_palm_evidence_separate(palm_user, monkeypatch):
    h, pid = palm_user
    seen = []
    def scan(*args, **kwargs):
        seen.append(kwargs)
        return {**READING, "sections": {**READING["sections"], "fate_line": "Independent initiative."},
                "observations": {"fate_line": _observation("visible central line")}}
    monkeypatch.setattr(providers, "palm_reading", scan)
    monkeypatch.setattr(api_extra.orchestrator.engine, "compute",
                        lambda *a, **kw: pytest.fail("scan recalculated chart"))
    body = _scan(h, pid, focus="Career direction").json()
    assert "Mars in house 10" in body["reading"] and "fate line" in body["reading"]
    assert "chart_context" not in seen[0] and "number_context" not in seen[0]
    assert "Mars" not in _profile(pid).palm_analysis
    assert "Mars" not in _scan(h, pid, focus="What about my health?").json()["reading"]


def test_palm_chart_rejects_stale_cache_and_uncertain_houses(palm_user):
    _, pid = palm_user
    profile = _profile(pid)
    chat = api_extra.orchestrator
    profile.birth_time_precision = "unknown"
    assert chat.palm_chart_context(profile, "") == {}
    profile.calc_fingerprint = chat.birth_fingerprint(chat.birth_input(profile))
    placements = chat.palm_chart_context(profile, "")["placements"]
    assert "Moon" not in placements
    assert all(set(entry) == {"sign"} for entry in placements.values())
    profile.year = 2020
    profile.calc_fingerprint = chat.birth_fingerprint(chat.birth_input(profile))
    assert chat.palm_chart_context(profile, "") == {}


def test_unclear_palm_features_and_derived_summary_are_excluded():
    block = providers.palm_prompt_block({"sections": {
        "head_line": "Clear and straight.", "fate_line": "Faint and hard to trace.",
        "mounts": "चित्र धुंधला है", "summary": "Derived claim."}})
    assert "Clear and straight" in block
    assert all(key not in block for key in ('"fate_line"', '"mounts"', 'Derived claim'))


def test_saved_palm_does_not_cross_profiles(two_palms):
    h, pid, other = two_palms
    with SessionLocal() as db:
        person = db.get(BirthProfile, pid)
        partner = db.get(BirthProfile, other)
        partner.palm_analysis = json.dumps({"sections": {"head_line": "Partner only."}})
        assert "Partner only." not in api_extra.orchestrator._palm_context(person)
        assert "Partner only." in api_extra.orchestrator._palm_context(partner)
        assert "patient nature" not in api_extra.orchestrator._palm_context(partner)


def test_vision_is_independent_of_chart_and_birth_numbers(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(settings, "LLM_EXTERNAL_CONSENT", True)
    seen = []
    def respond(*args, **kwargs):
        seen.append(kwargs["json"]["system_instruction"]["parts"][0]["text"])
        data = json.dumps({"reading": "The palm suggests careful planning.",
                           "head_line": "Clear and straight.", "observations": {"head_line": _observation("straight")}})
        payload = {"candidates": [{"content": {"parts": [{"text": data}]}}]}
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: payload)
    monkeypatch.setattr(providers.httpx, "post", respond)
    result = providers.palm_reading(b"photo", "image/jpeg", "right", "Career")
    assert "KUNDALI" not in seen[0] and "palm alone" in seen[0]
    assert "palm suggests" in result["reading"]
    assert "chart" not in str(result["sections"])
    providers.palm_reading(b"photo", "image/jpeg", "right", "")
    assert "KUNDALI" not in seen[1]


@pytest.mark.parametrize("finish,content", [
    ("STOP", "Your head line shows"),
    ("STOP", '{"reading":"Your palm suggests patience.","head_line":null}'),
    ("MAX_TOKENS", '{"reading":"Your palm suggests patience.","head_line":"Clear."}'),
])
def test_failed_vision_candidate_cannot_replace_saved_scan(palm_user, monkeypatch, finish, content):
    import httpx

    h, pid = palm_user
    assert _scan(h, pid).status_code == 200
    prior = _profile(pid).palm_analysis
    # Use the actual adapter with a simulated Gemini response.
    monkeypatch.setattr(providers, "palm_reading", REAL_PALM_READING)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "LLM_EXTERNAL_CONSENT", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "fictional-token")
    monkeypatch.setattr(settings, "DAILY_FREE_CREDITS", 50)
    monkeypatch.setattr(settings, "QUESTION_COST_CREDITS", 10)
    monkeypatch.setattr(providers.httpx, "post", lambda *a, **k: httpx.Response(
        200, request=httpx.Request("POST", "https://example.com"),
        json={"candidates": [{"finishReason": finish, "content": {"parts": [{"text": content}]}}]},
    ))
    assert _scan(h, pid).status_code == 502
    assert _profile(pid).palm_analysis == prior
    assert _credits(h) == 50


def _views(h, pid, photos, labels, hand="right"):
    return client.post("/api/palmistry", headers=h, data={
        "profile_id": str(pid), "hand": hand, "views": labels,
    }, files=[("image", ("view.jpg", photo, "image/jpeg")) for photo in photos])


def test_three_views_one_reading_and_one_charge_on_rescan(palm_user, monkeypatch):
    import base64
    h, pid = palm_user
    for key, value in dict(LLM_PROVIDER="gemini", GEMINI_API_KEY="test", LLM_EXTERNAL_CONSENT=True,
                           DAILY_FREE_CREDITS=30, QUESTION_COST_CREDITS=10).items():
        monkeypatch.setattr(settings, key, value)
    monkeypatch.setattr(providers, "palm_reading", REAL_PALM_READING)
    photos = []
    for width in [2000, 600, 800]:
        out = io.BytesIO()
        tags = Image.Exif()
        tags[270] = "private location"
        _textured((width, 400)).save(out, "JPEG", exif=tags)
        photos.append(out.getvalue())
    cv_calls, calls = [], []

    def analyze(data):
        cv_calls.append(data)
        return {"lines": {}, "annotated_png_b64": base64.b64encode(b"overlay").decode()}

    def vision(*args, **kwargs):
        calls.append(kwargs["json"]["contents"][0]["parts"])
        content = json.dumps({"reading": "Your heart line curves gently.", "heart_line": "Curved.",
                              "minor_lines": "A short Sun line below the ring finger.", "same_hand": True,
                              "observations": {"heart_line": _observation("curved"),
                                               "minor_lines": _observation("short line below ring finger")}})
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": content}]}}]})

    monkeypatch.setattr(api_extra.palm_cv, "analyze", analyze)
    monkeypatch.setattr(providers.httpx, "post", vision)
    r = _views(h, pid, photos, ["full", "centre", "edge"])
    assert r.status_code == 200, r.text
    assert r.json()["free_scan"] is True and len(calls) == len(cv_calls) == 1
    parts = calls[0]
    assert [parts[i]["text"].split()[0] for i in [0, 2, 4, 6]] == ["Full", "Palm", "Outer", "Detector"]
    sent = [base64.b64decode(p["inline_data"]["data"]) for p in parts if "inline_data" in p]
    assert sent[0] == cv_calls[0] and sent[-1] == b"overlay" and len(sent) == 4
    for data, width in zip(sent, [1600, 600, 800]):
        with Image.open(io.BytesIO(data)) as img:
            assert img.width == width and not img.getexif()
    record = _profile(pid).palm_analysis
    assert "Sun line" in json.loads(record)["sections"]["minor_lines"]
    assert "Sun line" in r.json()["messages"][-1]["meta"]["palm"]["sections"]["minor_lines"]
    assert "3 photos" in r.json()["messages"][0]["content"]
    assert "inline_data" not in record and "private location" not in record
    again = _views(h, pid, photos[::2], ["full", "edge"])
    assert again.status_code == 200 and _credits(h) == 20
    assert len(calls) == len(cv_calls) == 2 and "Outer edge" in calls[1][2]["text"]


@pytest.mark.parametrize("labels,hand,bad", [
    (["full", "centre", "edge", "extra"], "right", False),
    (["centre", "full"], "left", False), (["full", "edge", "edge"], "right", False),
    (["full", "centre"], "both", False), (["full", "edge"], "left", True),
])
def test_invalid_set_is_rejected_before_vision(palm_user, monkeypatch, labels, hand, bad):
    h, pid = palm_user
    monkeypatch.setattr(providers, "palm_reading", lambda *a, **k: pytest.fail("Invalid scan"))
    photos = [_photo()] * len(labels)
    if bad:
        photos[-1] = b"bad"
    assert _views(h, pid, photos, labels, hand).status_code == 422
    assert not _profile(pid).palm_scan_used


def test_retake_preserves_previous_reading_and_credits(palm_user, monkeypatch):
    h, pid = palm_user
    assert _scan(h, pid).status_code == 200
    original = _profile(pid).palm_analysis
    balance = _credits(h)  # A first credit check can create the daily grant.
    for key, value in dict(LLM_PROVIDER="gemini", GEMINI_API_KEY="test", LLM_EXTERNAL_CONSENT=True).items():
        monkeypatch.setattr(settings, key, value)
    monkeypatch.setattr(providers, "palm_reading", REAL_PALM_READING)
    response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: {
        "candidates": [{"content": {"parts": [{"text": '{"retake":true}'}]}}]})
    monkeypatch.setattr(providers.httpx, "post", lambda *a, **kw: response)
    result = _views(h, pid, [_photo(), _photo(size=(500, 400))], ["full", "centre"])
    assert result.status_code == 422 and "No charge" in result.text
    assert _profile(pid).palm_analysis == original
    assert _credits(h) == (settings.DAILY_FREE_CREDITS if balance is None else balance)


def test_unreadable_or_duplicate_photo_skips_vision_and_charge(palm_user, monkeypatch):
    h, pid = palm_user
    monkeypatch.setattr(providers, "palm_reading", lambda *a, **k: pytest.fail("vision should not run"))
    before = _credits(h)
    buf = io.BytesIO()
    Image.new("RGB", (400, 400), "white").save(buf, "JPEG")
    bad = _scan(h, pid, data=buf.getvalue())
    assert bad.status_code == 422 and "full hand" in bad.text and "No charge" in bad.text
    dup = _views(h, pid, [_photo(), _photo()], ["full", "edge"])
    assert dup.status_code == 422 and "little-finger edge" in dup.text
    assert not _profile(pid).palm_analysis and _credits(h) == before


def test_vision_requires_structured_observation_and_same_hand(monkeypatch):
    from app.astro.palm_library import SECTION_KEYS
    value = {"reading": "Your heart line curves gently.", "heart_line": "Curved."}
    monkeypatch.setattr(providers, "_gemini_completion", lambda raw: json.dumps(value))
    def decode():
        return providers._palm_result(SimpleNamespace(json=lambda: {}), SECTION_KEYS, "bad", "empty",
                                      views=["full", "edge"], retake_message="Retake")
    with pytest.raises(providers.PalmRetake):
        decode()
    value["observations"] = {"heart_line": _observation("curved")}
    with pytest.raises(providers.PalmRetake):
        decode()
    value["same_hand"] = True
    assert decode()["observations"]["heart_line"]["visibility"] == "clear"


def test_two_hands_persist_independently_and_delete_together(palm_user, monkeypatch):
    from app.astro import palm_library
    h, pid = palm_user
    monkeypatch.setattr(providers, "palm_reading", lambda *a, **k: {
        **READING, "observations": {"head_line": _observation("clear crease")}})
    for hand in ("left", "right", "left"):
        assert _scan(h, pid, hand=hand).status_code == 200
    hands = palm_library.prior_hands(_profile(pid).palm_analysis)
    assert set(hands) == {"left", "right"}
    assert hands["left"]["repeatability"]["clear_both"] == 1
    assert all("other_hand" not in side for side in hands.values())
    assert client.delete(f"/api/palmistry/saved/{pid}", headers=h).is_success
    assert not _profile(pid).palm_analysis
