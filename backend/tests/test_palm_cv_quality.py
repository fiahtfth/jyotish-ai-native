import ast
import base64
import importlib.util
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.astro import palm as palm_cv


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "app/astro/palm/cv_pipeline.py"


def isolated_functions(*names):
    tree = ast.parse(SOURCE.read_text())
    tree.body = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    namespace = {"_LINE_NAMES": ("heart", "head", "life")}
    exec(compile(tree, str(SOURCE), "exec"), namespace)
    return namespace


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.quality = isolated_functions("_quality")["_quality"]
        self.metrics = {name: {"present": True, "length_norm": 1.4, "curvature": 2.1}
                        for name in ("heart", "head", "life")}
        self.metrics["fate"] = {"present": None, "assessed": False}
        self.diagnostics = {"mask_fill_fraction": 0.0, "candidate_line_count": 0,
                            "landmark_template_fallback": False}

    def test_complete_is_structural_not_density_or_fate_assessment(self):
        for fraction in (0.0, 1.0):
            self.diagnostics["mask_fill_fraction"] = fraction
            result = self.quality(self.metrics, self.diagnostics)
            self.assertEqual(result, {"status": "complete", "warnings": [], **self.diagnostics})

    def test_each_missing_modelled_line_warns(self):
        for name in ("heart", "head", "life"):
            with self.subTest(name=name):
                metrics = {**self.metrics, name: {"present": False}}
                result = self.quality(metrics, self.diagnostics)
                self.assertEqual((result["status"], result["warnings"]),
                                 ("partial", [f"{name}_line_not_detected"]))

    def test_fallback_warns_even_with_all_lines(self):
        self.diagnostics["landmark_template_fallback"] = True
        result = self.quality(self.metrics, self.diagnostics)
        self.assertEqual((result["status"], result["warnings"]),
                         ("partial", ["landmark_template_fallback"]))

    def test_raw_mask_fill_and_candidate_count(self):
        import numpy as np

        namespace = isolated_functions("_classify")
        candidates = [[1], [2], [3], [4]]
        namespace.update(np=np, skeletonize=lambda mask: mask,
                         _group=lambda mask: candidates,
                         _classify_lines=lambda lines, height, width: [None] * 3)
        diagnostics = {}
        namespace["_classify"](np.array([[0, 255], [255, 0]], dtype=np.uint8), diagnostics)
        self.assertEqual(diagnostics, {"mask_fill_fraction": 0.5, "candidate_line_count": 4})

    def test_threshold_fallback_is_observed_not_assumed(self):
        import numpy as np

        namespace = isolated_functions("_landmark_thresholds")
        landmark = SimpleNamespace(x=0.5, y=0.5)
        namespace.update(cv2=SimpleNamespace(flip=lambda image, axis: image),
                         PTS_TARGET_NORMALIZED=[[0.5, 0.5]] * 21)
        for landmarks, expected in ((None, True), (SimpleNamespace(landmark=[landmark] * 21), False)):
            namespace["_detect_landmarks"] = lambda hands, image: landmarks
            diagnostics = {}
            namespace["_landmark_thresholds"](None, np.zeros((256, 256, 3)), diagnostics)
            self.assertEqual(diagnostics["landmark_template_fallback"], expected)

    def test_wrapper_preserves_additive_schema_without_cv_imports(self):
        payload = {"lines": self.metrics, "quality": self.quality(self.metrics, self.diagnostics),
                   "warped": True, "annotated_png_b64": "overlay"}
        with patch.object(palm_cv, "_PALM_PYTHON", Path(__file__)), \
             patch.object(palm_cv, "_WEIGHTS", Path(__file__)), \
             patch.object(palm_cv.subprocess, "run", return_value=SimpleNamespace(
                 returncode=0, stdout=json.dumps(payload))) as run:
            self.assertEqual(palm_cv.analyze(b"image"), payload)
        self.assertIn("app.astro.palm.run_analysis", run.call_args.args[0])

    def test_cli_reports_changes_and_omits_overlay(self):
        spec = importlib.util.spec_from_file_location("evaluate_palm", ROOT / "scripts/evaluate_palm.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        payload = {"lines": self.metrics, "quality": self.quality(self.metrics, self.diagnostics),
                   "warped": True, "annotated_png_b64": "private-overlay"}
        with patch.object(cli.palm_cv, "analyze", return_value=payload):
            report = cli.evaluate(Path(__file__), 2, [])
        self.assertNotIn("private-overlay", json.dumps(report))
        self.assertEqual(report["runs"][1]["changes_from_variant_first_run"], [])
        self.assertEqual(cli.changed_fields({"a": 1}, {"a": 2}),
                         [{"field": "a", "before": 1, "after": 2}])


@unittest.skipUnless(os.environ.get("PALM_CV_REAL") == "1", "set PALM_CV_REAL=1 for sidecar tests")
class RealCVTests(unittest.TestCase):
    def setUp(self):
        if not palm_cv.available():
            self.skipTest("sidecar or weights absent")

    def test_local_image_schema(self):
        path = Path(os.environ.get("PALM_CV_IMAGE", "/tmp/palmistry/code/input/hand1.jpg"))
        if not path.is_file():
            self.skipTest("external palm image absent")
        result = palm_cv.analyze(path.read_bytes())
        quality = result["quality"]
        self.assertIn(quality["status"], ("complete", "partial"))
        self.assertGreaterEqual(quality["mask_fill_fraction"], 0)
        self.assertLessEqual(quality["mask_fill_fraction"], 1)
        self.assertIsInstance(quality["candidate_line_count"], int)
        self.assertGreaterEqual(quality["candidate_line_count"], 0)
        self.assertIsInstance(quality["landmark_template_fallback"], bool)
        expected = [f"{name}_line_not_detected" for name in ("heart", "head", "life")
                    if not result["lines"][name]["present"]]
        if quality["landmark_template_fallback"]:
            expected.append("landmark_template_fallback")
        self.assertEqual(quality["warnings"], expected)
        self.assertEqual(quality["status"], "partial" if expected else "complete")
        self.assertEqual(result["lines"]["fate"], {"present": None, "assessed": False})
        self.assertTrue(base64.b64decode(result["annotated_png_b64"]).startswith(b"\x89PNG"))
        self.assertTrue(result["warped"])

    def test_blank_image_rejected(self):
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGB", (256, 256), "white").save(buffer, format="PNG")
        with self.assertRaisesRegex(palm_cv.PalmAnalysisUnavailable, "no hand landmarks detected"):
            palm_cv.analyze(buffer.getvalue())

    def test_invalid_image_rejected(self):
        with self.assertRaisesRegex(palm_cv.PalmAnalysisUnavailable, "could not decode image"):
            palm_cv.analyze(b"not an image")


if __name__ == "__main__":
    unittest.main()
