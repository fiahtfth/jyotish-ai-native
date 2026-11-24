"""The native golden tests must run with PyJHora (and the engine) unavailable."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def test_golden_native_runs_without_pyjhora():
    code = (
        "import sys; sys.modules['jhora'] = None; sys.modules['jhora_compat'] = None\n"
        "import pytest\n"
        "raise SystemExit(pytest.main(['-q', '-p', 'no:cacheprovider', "
        f"{os.path.join(HERE, 'test_golden_native.py')!r}]))\n")
    env = dict(os.environ, JYOTISH_DEV_INSECURE_JWT="true", PYTHONPATH=os.path.dirname(HERE))
    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                            env=env, cwd=os.path.dirname(HERE), timeout=300)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "passed" in result.stdout and "failed" not in result.stdout
