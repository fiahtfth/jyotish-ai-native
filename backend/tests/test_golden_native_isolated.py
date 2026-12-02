"""The native golden tests, and the whole app, must run with PyJHora unavailable."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)


def _run(code, **extra_env):
    env = dict(os.environ, JYOTISH_DEV_INSECURE_JWT="true", PYTHONPATH=BACKEND, **extra_env)
    return subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                          env=env, cwd=BACKEND, timeout=600)


def test_golden_native_runs_without_pyjhora():
    files = [os.path.join(HERE, "test_golden_native.py"), os.path.join(HERE, "test_panchang_golden.py")]
    code = (
        "import sys; sys.modules['jhora'] = None\n"
        "import pytest\n"
        f"raise SystemExit(pytest.main(['-q', '-p', 'no:cacheprovider', *{files!r}]))\n")
    result = _run(code)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "passed" in result.stdout and "failed" not in result.stdout


BHADOHI = """
import sys; sys.modules['jhora'] = None; sys.path.insert(0, %r)
import app.main
from datetime import date
from app import api_extra
from app.astro import muhurta, panchang
from app.astro.engine import BirthInput, apply, calc_lock, engine
from app.astro.settings import CalcSettings

b = BirthInput("Bhadohi", 1984, 7, 13, 9, 14, 0, 25.39, 82.57, 5.5, "Bhadohi", settings=CalcSettings())
facts = engine.compute(b)
assert facts["planets"]["Moon"]["nakshatra"]["name"] and facts["lagna"]["sign"] in range(12)
for key in ("vimshottari", "special_points", "strength", "narayana", "shadbala", "vimshopaka"):
    assert facts.get(key), key
assert facts["special_points"]["gulika"] and facts["special_points"]["mandi"]
view = api_extra.varsha_view(b, facts, 2024)
assert view
pan = panchang.daily_panchang(date(2025, 3, 3), panchang.place_of(b), facts)
assert pan["tithi"]["name"] and pan["windows"]["rahu_kaalam"]
scan = muhurta.scan("vivah", date(2025, 2, 1), date(2025, 2, 4), 25.39, 82.57, "Bhadohi", native_facts=facts,
                    settings=CalcSettings())
assert scan["scanned_steps"] > 0 and isinstance(scan["slots"], list)
assert "jhora" not in {m.split(".")[0] for m in sys.modules if sys.modules[m] is not None}
print("BHADOHI OK", facts["lagna"]["sign"], pan["tithi"]["index"])
"""


def test_app_computes_the_reference_chart_end_to_end_without_pyjhora():
    with tempfile.TemporaryDirectory() as tmp:
        result = _run(BHADOHI % BACKEND, JYOTISH_DATABASE_URL=f"sqlite:///{tmp}/boundary.db", JYOTISH_LLM_PROVIDER="offline")
    assert result.returncode == 0 and "BHADOHI OK" in result.stdout, result.stdout[-2000:] + result.stderr[-3000:]
