# Subprocess entry point for palm-line analysis.
# Runs in the .venv-palm sidecar environment (mediapipe has no py3.13 wheels).
# Usage: python -m app.astro.palm.run_analysis <image_path>
# Prints a single JSON object on stdout; raises (non-zero exit) on failure.
import json
import sys
from pathlib import Path

from .cv_pipeline import PalmAnalysisError, analyze_image

WEIGHTS = Path(__file__).resolve().parent / "weights" / "checkpoint_aug_epoch70.pth"


def main():
    if len(sys.argv) != 2:
        print("usage: run_analysis <image_path>", file=sys.stderr)
        return 2
    if not WEIGHTS.exists():
        print(f"missing weights: {WEIGHTS}", file=sys.stderr)
        return 2
    try:
        result = analyze_image(sys.argv[1], WEIGHTS)
    except PalmAnalysisError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
