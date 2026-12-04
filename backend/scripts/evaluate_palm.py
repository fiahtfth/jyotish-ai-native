import argparse
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.astro import palm as palm_cv


def changed_fields(before, after, prefix=""):
    changes = []
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            path = f"{prefix}.{key}" if prefix else key
            changes.extend(changed_fields(before.get(key), after.get(key), path))
    elif before != after:
        changes.append({"field": prefix, "before": before, "after": after})
    return changes


def image_variants(data, variants):
    yield "original", data
    if variants:
        from PIL import Image, ImageEnhance, ImageOps

        with Image.open(io.BytesIO(data)) as image:
            image = image.convert("RGB")
            for variant in variants:
                if variant == "mirror":
                    transformed = ImageOps.mirror(image)
                elif variant == "rotate5":
                    transformed = image.rotate(5, resample=Image.Resampling.BICUBIC)
                else:
                    transformed = ImageEnhance.Brightness(image).enhance(1.1)
                buffer = io.BytesIO()
                transformed.save(buffer, format="PNG")
                yield variant, buffer.getvalue()


def evaluate(path, repeats, variants):
    report = {"image": str(path), "runs": []}
    original = None
    try:
        for variant, data in image_variants(path.read_bytes(), variants):
            baseline = None
            for repeat in range(repeats):
                run = {"variant": variant, "repeat": repeat + 1}
                try:
                    result = palm_cv.analyze(data)
                    evidence = {key: result[key] for key in ("lines", "quality", "warped")}
                    run["evidence"] = evidence
                    if baseline is None:
                        baseline = evidence
                    if variant == "original" and original is None:
                        original = evidence
                    run["changes_from_variant_first_run"] = changed_fields(baseline, evidence)
                    run["changes_from_original_first_run"] = (
                        changed_fields(original, evidence) if original is not None else None)
                except Exception as exc:
                    run["error"] = str(exc)
                report["runs"].append(run)
    except Exception as exc:
        report["error"] = str(exc)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Local palm consistency diagnostics, not validation.")
    parser.add_argument("images", nargs="+", type=Path)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--variant", action="append", default=[],
                        choices=("mirror", "rotate5", "brighten"),
                        help="PIL RGB PNG variant: horizontal mirror, 5-degree rotation or 1.1x brightness")
    args = parser.parse_args(argv)
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    reports = [evaluate(path, args.repeats, args.variant) for path in args.images]
    print(json.dumps({"purpose": "consistency diagnostics, not validation", "images": reports}, indent=2))
    return int(any("error" in report or any("error" in run for run in report["runs"])
                   for report in reports))


if __name__ == "__main__":
    raise SystemExit(main())
