from __future__ import annotations

import json
import unittest
from pathlib import Path

from ai_manim_studio.critic import evaluate_scene_spec

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "regression" / "box-overlap.scene-spec.json"
EXAMPLES = ROOT / "examples"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class CriticTests(unittest.TestCase):
    def test_flags_every_box_overlap_defect(self) -> None:
        findings = evaluate_scene_spec(_load(FIXTURE))
        by_code = {f.code: f for f in findings}

        self.assertIn("peak_concurrent", by_code)
        self.assertIn("static_ratio", by_code)
        self.assertIn("out_of_frame", by_code)
        self.assertIn("duplicate_geometry", by_code)

        # The busiest frame and duplicate-geometry counts match the fixture.
        self.assertEqual(by_code["peak_concurrent"].severity, "error")
        self.assertIn("24", by_code["peak_concurrent"].message)
        self.assertEqual(len(by_code["duplicate_geometry"].targets), 5)

    def test_findings_are_ordered_errors_first(self) -> None:
        findings = evaluate_scene_spec(_load(FIXTURE))
        self.assertEqual(findings[0].severity, "error")

    def test_healthy_examples_have_no_errors(self) -> None:
        # Warnings (a slightly static scene) are advisory; only error-severity
        # findings — the structural defects that ruin a frame — must stay absent
        # from the shipped examples.
        for path in sorted(EXAMPLES.glob("*.scene-spec.json")):
            with self.subTest(example=path.name):
                errors = [
                    f for f in evaluate_scene_spec(_load(path))
                    if f.severity == "error"
                ]
                self.assertEqual(errors, [], f"{path.name}: {errors}")


if __name__ == "__main__":
    unittest.main()
