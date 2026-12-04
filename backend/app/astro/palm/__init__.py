# Deterministic palm-line analysis pipeline, vendored from
# https://github.com/yeonsumia/palmistry (Apache-2.0).
#
# The CV model needs mediapipe + torch, which have no wheels for the backend's
# Python 3.13 (mediapipe tops out at 3.12), so analysis runs in a sidecar
# interpreter at backend/.venv-palm. `analyze()` here is a stdlib-only
# subprocess wrapper safe to import from the main venv.
import json
import logging
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

_BACKEND_DIR = Path(__file__).resolve().parents[3]
_PALM_PYTHON = _BACKEND_DIR / ".venv-palm" / "bin" / "python"
_WEIGHTS = Path(__file__).resolve().parent / "weights" / "checkpoint_aug_epoch70.pth"
_TIMEOUT_S = 90


class PalmAnalysisUnavailable(RuntimeError):
    pass


def available() -> bool:
    return _PALM_PYTHON.exists() and _WEIGHTS.exists()


def analyze(image_bytes: bytes) -> dict:
    """Return {"lines": {...}, "annotated_png_b64": str, "warped": bool}.

    Raises PalmAnalysisUnavailable (or subprocess errors) on any failure;
    callers must treat failure as non-fatal and fall back to pure vision.
    """
    if not _PALM_PYTHON.exists():
        raise PalmAnalysisUnavailable(f"palm analysis venv missing: {_PALM_PYTHON}")
    if not _WEIGHTS.exists():
        raise PalmAnalysisUnavailable(f"palm weights missing: {_WEIGHTS}")

    suffix = ".png" if image_bytes[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(image_bytes)
        tmp_path = tmp.name
    try:
        proc = subprocess.run(
            [str(_PALM_PYTHON), "-m", "app.astro.palm.run_analysis", tmp_path],
            cwd=_BACKEND_DIR, capture_output=True, text=True, timeout=_TIMEOUT_S)
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    if proc.returncode != 0:
        raise PalmAnalysisUnavailable(
            f"palm analysis failed (rc={proc.returncode}): {proc.stderr.strip()[-300:]}")
    return json.loads(proc.stdout)
