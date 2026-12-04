import io
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, UploadFile
from starlette.datastructures import Headers
from PIL import Image

from app import api_extra
from app.llm import providers


@pytest.fixture
def user(monkeypatch):
    monkeypatch.setattr(api_extra, "_main", lambda: SimpleNamespace(
        _require_ai_terms=lambda user: None,
        _rate_limit=lambda *args: None,
    ))
    return SimpleNamespace(id=1, ai_withdrawn_at=None, llm_consent=True)


def upload(data=None, mime="image/jpeg"):
    if data is None:
        output = io.BytesIO()
        Image.new("RGB", (100, 100), "white").save(output, format="JPEG")
        data = output.getvalue()
    return UploadFile(file=io.BytesIO(data), filename="palm.jpg",
                      headers=Headers({"content-type": mime}))


def test_withdrawn_consent_blocks_upload(user, monkeypatch):
    user.llm_consent = False
    monkeypatch.setattr(providers, "palm_reading", lambda *a, **k: pytest.fail("Provider called"))
    with pytest.raises(HTTPException) as exc:
        api_extra.palmistry_reading(upload(), None, None, user)
    assert exc.value.status_code == 403


@pytest.mark.parametrize("data,mime,status", [
    (b"", "image/jpeg", 422),
    (b"x", "text/plain", 415),
    (b"not a photo", "image/jpeg", 422),
    (b"x" * (8 * 1024 * 1024 + 1), "image/jpeg", 413),
])
def test_upload_validation(user, data, mime, status):
    with pytest.raises(HTTPException) as exc:
        api_extra.palmistry_reading(upload(data, mime), None, None, user)
    assert exc.value.status_code == status


def test_cv_failure_returns_explicit_unmeasured_result(user, monkeypatch):
    def unavailable(data):
        raise RuntimeError("Unavailable")
    monkeypatch.setattr(api_extra.palm_cv, "analyze", unavailable)
    monkeypatch.setattr(providers, "palm_reading", lambda *a, **k: {
        "reading": "Interpretation", "sections": {"summary": "Summary"}})
    result = api_extra.palmistry_reading(upload(), None, None, user)
    assert result["measurements"] is None
    assert result["annotated_image"] == ""
    assert result["sections"]["summary"] == "Summary"


def test_photo_is_resized_and_metadata_removed(user, monkeypatch):
    output = io.BytesIO()
    exif = Image.Exif()
    exif[270] = "private metadata"
    Image.new("RGB", (2400, 1200), "white").save(output, format="JPEG", exif=exif)
    def analyze(data):
        with Image.open(io.BytesIO(data)) as photo:
            assert photo.size == (1600, 800)
            assert not photo.getexif()
        return {"lines": {}, "annotated_png_b64": ""}
    monkeypatch.setattr(api_extra.palm_cv, "analyze", analyze)
    monkeypatch.setattr(providers, "palm_reading", lambda *a, **k: {
        "reading": "Interpretation", "sections": {}})
    api_extra.palmistry_reading(upload(output.getvalue()), None, None, user)


def test_partial_cv_diagnostics_are_forwarded(user, monkeypatch):
    quality = {"status": "partial", "warnings": ["life_line_not_detected"],
               "mask_fill_fraction": 0.02, "candidate_line_count": 2,
               "landmark_template_fallback": False}
    lines = {"heart": {"present": True, "length_norm": 1.2},
             "life": {"present": False}}
    monkeypatch.setattr(api_extra.palm_cv, "analyze", lambda data: {
        "lines": lines, "annotated_png_b64": "", "quality": quality})
    def reading(*args, **kwargs):
        assert kwargs["quality"] == quality
        assert kwargs["measurements"] == lines
        return {"reading": "Interpretation", "sections": {}}
    monkeypatch.setattr(providers, "palm_reading", reading)
    result = api_extra.palmistry_reading(upload(), None, None, user)
    assert result["cv_quality"] == quality
    assert result["measurements"] == lines


def test_invalid_cv_overlay_clears_partial_measurements(user, monkeypatch):
    monkeypatch.setattr(api_extra.palm_cv, "analyze", lambda data: {
        "lines": {"heart": {"present": True}}, "annotated_png_b64": "%%%"})
    def reading(*args, **kwargs):
        assert kwargs["measurements"] is None
        assert kwargs["overlay_bytes"] is None
        assert kwargs["quality"]["status"] == "unavailable"
        return {"reading": "Interpretation", "sections": {}}
    monkeypatch.setattr(providers, "palm_reading", reading)
    result = api_extra.palmistry_reading(upload(), None, None, user)
    assert result["annotated_image"] == ""
    assert result["measurements"] is None
    assert result["cv_quality"]["status"] == "unavailable"


def test_blocked_model_response_is_controlled_error(monkeypatch):
    monkeypatch.setattr(providers.settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(providers.settings, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(providers.settings, "LLM_EXTERNAL_CONSENT", True)
    monkeypatch.setattr(providers.httpx, "post", lambda *a, **k: SimpleNamespace(
        raise_for_status=lambda: None, json=lambda: {"candidates": []}))
    with pytest.raises(RuntimeError, match="No palm reading"):
        providers.palm_reading(b"photo", "image/jpeg", "right", "")
