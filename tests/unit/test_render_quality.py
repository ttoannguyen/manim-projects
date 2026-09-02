from __future__ import annotations

import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from ai_manim_studio.compiler import ManimCompiler
from ai_manim_studio.config_store import LLMConfig, LLMConfigSecret
from ai_manim_studio.domain.scene_spec import CANONICAL_SHAPES, load_scene_spec, normalize_shape_name, validate_scene_spec
from ai_manim_studio.llm.legacy_helpers import (
    _cap_wait_actions,
    _merge_identical_objects,
    _normalize_derived_durations,
    _normalize_scene_lifecycle,
)
from ai_manim_studio.llm.prompts import PREVIEW_REVIEW_SYSTEM_PROMPT
from ai_manim_studio.llm.providers import _model_for_stage
from ai_manim_studio.llm.stages import MATH_PLAN, StageContext


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "regression" / "box-overlap.scene-spec.json"


def _object(object_id: str, *, fill: str = "#FFFFFF") -> dict:
    return {
        "id": object_id,
        "type": "shape",
        "content": "polygon",
        "style": {"points": [[-1, -1], [1, -1], [0, 1]], "fill_color": fill},
    }


def _two_scene_spec() -> dict:
    return {
        "schema_version": "1.0",
        "title": "quality",
        "language": "vi",
        "aspect_ratio": "16:9",
        "duration_seconds": 4,
        "theme": {
            "background_color": "#101820",
            "primary_color": "#7FDBFF",
            "secondary_color": "#FFD166",
            "text_color": "#FFFFFF",
        },
        "scenes": [
            {
                "id": "one",
                "duration_seconds": 2,
                "objects": [_object("triangle"), {"id": "ax", "type": "axes", "content": "axes", "style": {}}],
                "actions": [
                    {"type": "create", "target_ids": ["triangle"], "duration_seconds": 1},
                    {"type": "wait", "target_ids": [], "duration_seconds": 1},
                ],
            },
            {
                "id": "two",
                "duration_seconds": 2,
                "objects": [{"id": "plot", "type": "plot", "content": "sin(x)", "style": {}}],
                "actions": [{"type": "wait", "target_ids": [], "duration_seconds": 2}],
            },
        ],
    }


class RenderQualityTests(unittest.TestCase):
    def test_merge_requires_exact_style_and_redirects_targets(self) -> None:
        spec = _two_scene_spec()
        spec["scenes"][1]["objects"] = [_object("same"), _object("different", fill="#000000")]
        spec["scenes"][1]["actions"] = [{"type": "highlight", "target_ids": ["same", "different"], "duration_seconds": 2}]
        removed = _merge_identical_objects(spec)
        self.assertEqual(removed, ["same"])
        self.assertEqual(spec["scenes"][1]["actions"][0]["target_ids"], ["triangle", "different"])

    def test_lifecycle_preserves_duration_and_keeps_axes_for_later_plot(self) -> None:
        spec = _two_scene_spec()
        original = spec["duration_seconds"]
        notes = _normalize_scene_lifecycle(spec)
        _normalize_derived_durations(spec)
        self.assertTrue(notes)
        self.assertEqual(spec["duration_seconds"], original)
        self.assertFalse(any("ax" in note for note in notes))
        self.assertEqual(spec["scenes"][0]["actions"][-1]["type"], "fade_out")

    def test_wait_is_capped(self) -> None:
        spec = _two_scene_spec()
        spec["scenes"][0]["actions"][-1]["duration_seconds"] = 4
        _cap_wait_actions(spec)
        self.assertEqual(spec["scenes"][0]["actions"][-1]["duration_seconds"], 2.5)

    def test_fixture_lifecycle_reduces_visible_tail(self) -> None:
        spec = load_scene_spec(FIXTURE)
        before = sum(len(scene["objects"]) for scene in spec["scenes"])
        _normalize_scene_lifecycle(spec)
        fade_count = sum(
            action["type"] == "fade_out"
            for scene in spec["scenes"]
            for action in scene["actions"]
        )
        self.assertGreaterEqual(fade_count, 4)
        self.assertEqual(before, 24)

    def test_global_fit_uses_one_factor_for_large_points(self) -> None:
        spec = load_scene_spec(FIXTURE)
        source = ManimCompiler().compile(spec)
        self.assertIn("_layout_beat1.scale(", source)
        self.assertNotIn("scale_to_fit_width", source)

    def test_projected_box_has_three_solid_faces_and_three_hidden_edges(self) -> None:
        spec = load_scene_spec(ROOT / "examples" / "hinh-hoc-khong-gian.scene-spec.json")
        source = ManimCompiler().compile(spec)
        box_source = source.split("box = ", 1)[1].split("\n", 1)[0]
        self.assertEqual(box_source.count("Polygon("), 3)
        self.assertEqual(box_source.count("DashedLine("), 3)

    def test_solid_aliases_and_cube_dimensions(self) -> None:
        aliases = {
            "hình hộp chữ nhật": "box3d",
            "hình lập phương": "box3d",
            "khối hộp": "box3d",
            "hình trụ": "cylinder3d",
            "hình nón": "cone3d",
            "hình chóp": "pyramid",
            "lăng trụ": "prism",
            "Cube": "box3d",
            "Prism": "prism",
            "Cylinder": "cylinder3d",
            "Cone": "cone3d",
        }
        for content, expected in aliases.items():
            with self.subTest(content=content):
                self.assertEqual(normalize_shape_name(content).name, expected)  # type: ignore[union-attr]
        compiler = ManimCompiler()
        cube = compiler._compile_shape("hình lập phương", "", {"width": 2, "height": 5, "depth": 7})
        equal_box = compiler._compile_shape("box3d", "", {"width": 2, "height": 2, "depth": 2})
        self.assertEqual(cube, equal_box)

    def test_depth_is_schema_controlled(self) -> None:
        schema = json.loads((ROOT / "src" / "ai_manim_studio" / "schemas" / "scene-spec.schema.json").read_text())
        scene = load_scene_spec(ROOT / "examples" / "hinh-hoc-khong-gian.scene-spec.json")
        Draft202012Validator(schema).validate(scene)
        without_depth = json.loads(json.dumps(schema))
        without_depth["$defs"]["style"]["properties"].pop("depth")
        with self.assertRaises(Exception):
            Draft202012Validator(without_depth).validate(scene)

    def test_reviewer_schema_caps_defects_and_instructions(self) -> None:
        schema = json.loads((ROOT / "src" / "ai_manim_studio" / "schemas" / "preview-review.schema.json").read_text())
        valid = {"status": "needs_repair", "score": 0.2, "defects": ["a", "b", "c"], "strengths": [], "repair_instructions": ["a", "b", "c"]}
        Draft202012Validator(schema).validate(valid)
        invalid = json.loads(json.dumps(valid))
        invalid["defects"].append("d")
        with self.assertRaises(Exception):
            Draft202012Validator(schema).validate(invalid)

    def test_reviewer_capability_envelope_comes_from_canonical_shapes(self) -> None:
        self.assertTrue(all(shape in PREVIEW_REVIEW_SYSTEM_PROMPT for shape in CANONICAL_SHAPES))
        self.assertIn("actions: create, write, transform, move, oscillate, highlight, fade_in, fade_out, wait", PREVIEW_REVIEW_SYSTEM_PROMPT)

    def test_math_plan_ignores_resolved_brief(self) -> None:
        user = MATH_PLAN.build_user(StageContext(prompt="vẽ hình hộp", resolved_brief={"secret": "should not leak"}))
        self.assertEqual(user, "vẽ hình hộp")

    def test_stage_models_fall_back_to_storyboard_model(self) -> None:
        config = LLMConfig(
            id="x", name="x", provider="demo", base_url="", storyboard_model="default",
            is_active=True, has_api_key=False, api_key_hint=None, created_at="", updated_at="",
        )
        secret = LLMConfigSecret(config=config, api_key=None)
        self.assertEqual(_model_for_stage(secret, MATH_PLAN), "default")
        configured = LLMConfig(
            **{**config.__dict__, "math_model": "fast-math"},
        )
        self.assertEqual(_model_for_stage(LLMConfigSecret(configured, None), MATH_PLAN), "fast-math")


if __name__ == "__main__":
    unittest.main()
