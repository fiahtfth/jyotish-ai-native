"""Rewrite the outputs of the frozen golden fixtures from the native code (keeping their inputs).

    cd backend && python -m tests.regen_golden [names ...]       # no names = all of them

Names: strength shadbala snap tajika narayana narayana_synthetic almanac (the `cases` of almanac_golden.json;
`lunar_extra` and `to_dms` have never changed). Run it only after a deliberate output change (see
docs/PENDING_OUTPUT_CHANGES.md) and review the diff: the parity modules (run under the `pyjhora_compat`
fixture) show the native code still equals PyJHora, the regenerated values are the corrected ones.
sudarshana_saham and panchang are not regenerated here: no 2026-12 fix changes them.
"""
import json
import os
import sys

os.environ.setdefault("JYOTISH_DEV_INSECURE_JWT", "true")

from tests import test_golden_native as t        # noqa: E402  (imports no PyJHora)

# Note: case 12 of narayana_synthetic_golden.json (kind "5a") had its INPUT chart replaced by hand for the
# 2026-12 output version (seeded random search, seed 2026): its old chart stopped exercising the
# longer-Narayana-period tie-break once co-lord Rule 2 was corrected. The old chart stays covered, under
# legacy Rule 2, by test_output_fixes.py::test_a8_old_5a_chart_is_decisive_only_under_legacy_rule_2.
# Regeneration keeps inputs, so it does not undo this.

# name -> (file, compute_<kind>(g), key of the case list inside the file or None)
KINDS = {
    "strength": ("strength_golden.json", t.compute_strength, None),
    "almanac": ("almanac_golden.json", t.compute_almanac, "cases"),
    "shadbala": ("shadbala_golden.json", t.compute_shadbala, None),
    "snap": ("snap_golden.json", t.compute_snap, None),
    "tajika": ("tajika_golden.json", t.compute_tajika, None),
    "narayana": ("narayana_golden.json", t.compute_narayana, None),
    "narayana_synthetic": ("narayana_synthetic_golden.json", t.compute_narayana_synthetic, None),
}


def regenerate(name: str) -> int:
    """Rewrite one fixture; returns how many cases changed."""
    fname, compute, container = KINDS[name]
    path = os.path.join(t.FIXTURES, fname)
    with open(path) as fh:
        doc = json.load(fh)
    cases = doc[container] if container else doc
    compact = (",", ":") if container else None          # the files with a wrapper dict are written compact
    changed = 0
    for g in cases:
        fresh = compute(g)
        if any(g[k] != v for k, v in fresh.items()):
            changed += 1
        g.update(fresh)                          # the dict keeps its key order; inputs are untouched
    with open(path, "w") as fh:
        json.dump(doc, fh, separators=compact)
    return changed


if __name__ == "__main__":
    names = sys.argv[1:] or list(KINDS)
    for name in names:
        if name not in KINDS:
            sys.exit(f"unknown fixture {name!r}; choose from {', '.join(KINDS)}")
    for name in names:
        print(f"{name}: {regenerate(name)} case(s) changed")
