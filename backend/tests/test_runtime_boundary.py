"""PyJHora stays a test oracle; runtime code may import it only from the quarantined modules.

Phase 1 of the removal: every module below still calls PyJHora for something with no
native replacement yet (dasha/chart helpers, sunrise-based panchang, matching, ...).
Shrink ALLOWLIST as modules are converted; never grow it.
"""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"

ALLOWLIST = {
    "api_extra.py",
    "astro/convergence/timing_p1.py",
    "astro/engine.py",
    "astro/inspection.py",
    "astro/jhora_compat.py",
    "astro/matching.py",
    "astro/muhurta.py",
    "astro/panchang.py",
    "astro/precision.py",
    "astro/special_points.py",
    "astro/strength.py",
    "astro/varsha.py",
}


def _uses_jhora(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(a.name == "jhora" or a.name.startswith("jhora.") for a in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module and (node.module == "jhora" or node.module.startswith("jhora.")):
                return True
        elif isinstance(node, ast.Call):
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            if name in {"find_spec", "import_module", "__import__"} and node.args \
                    and isinstance(node.args[0], ast.Constant) \
                    and str(node.args[0].value).split(".")[0] == "jhora":
                return True
    return False


def _offenders() -> set[str]:
    out = set()
    for path in APP.rglob("*.py"):
        if _uses_jhora(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
            out.add(path.relative_to(APP).as_posix())
    return out


def test_only_allowlisted_runtime_modules_import_pyjhora():
    assert _offenders() == ALLOWLIST


def test_ephem_imports_only_swisseph_and_stdlib():
    import sys
    tree = ast.parse((APP / "astro" / "ephem.py").read_text(encoding="utf-8"))
    roots = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    roots |= {n.module.split(".")[0] for n in ast.walk(tree)
              if isinstance(n, ast.ImportFrom) and n.level == 0 and n.module}
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level > 0]
    assert roots <= set(sys.stdlib_module_names) | {"swisseph"}


# jhora names that other app modules re-export; reaching them through another
# module (e.g. `precision.yogini`) is indirect PyJHora access the import scan misses.
_JHORA_NAMES = {"drik", "yogini", "utils", "const", "charts", "tajaka", "tajaka_yoga",
                "sudharsana_chakra", "ashtakavarga", "strength", "vimsottari", "mudda", "saham"}
_APP_MODULES = {"precision", "engine", "varsha", "classical", "pillars", "inspection", "panchang", "muhurta"}


def test_no_indirect_jhora_access_through_app_modules():
    bad = []
    for path in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and node.attr in _JHORA_NAMES:
                v = node.value
                if isinstance(v, ast.Name) and v.id in _APP_MODULES:
                    bad.append(f"{path.relative_to(APP).as_posix()}:{node.lineno} {v.id}.{node.attr}")
    assert not bad, bad
