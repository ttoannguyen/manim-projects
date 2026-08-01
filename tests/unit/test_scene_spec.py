from __future__ import annotations

import ast
import copy
import unittest
from pathlib import Path

from ai_manim_studio.compiler import ManimCompiler
from ai_manim_studio.domain.scene_spec import (
    CANONICAL_SHAPES,
    SceneSpecValidationError,
    detect_shape_in_text,
    load_scene_spec,
    normalize_shape_name,
    validate_scene_spec,
)


ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "pythagoras.scene-spec.json"


class SceneSpecTests(unittest.TestCase):
    def test_example_is_valid(self) -> None:
        scene_spec = load_scene_spec(EXAMPLE)
        validate_scene_spec(scene_spec)

    def test_rejects_total_duration_mismatch(self) -> None:
        scene_spec = copy.deepcopy(load_scene_spec(EXAMPLE))
        scene_spec["duration_seconds"] = 99

        with self.assertRaisesRegex(
            SceneSpecValidationError,
            "tổng duration_seconds",
        ):
            validate_scene_spec(scene_spec)

    def test_rejects_unknown_action_target(self) -> None:
        scene_spec = copy.deepcopy(load_scene_spec(EXAMPLE))
        scene_spec["scenes"][0]["actions"][0]["target_ids"] = ["missing_object"]

        with self.assertRaisesRegex(
            SceneSpecValidationError,
            "chưa tồn tại",
        ):
            validate_scene_spec(scene_spec)

    def test_rejects_transform_without_exactly_two_targets(self) -> None:
        scene_spec = copy.deepcopy(load_scene_spec(EXAMPLE))
        action = scene_spec["scenes"][0]["actions"][0]
        action["type"] = "transform"
        action["target_ids"] = ["right_triangle"]

        with self.assertRaisesRegex(
            SceneSpecValidationError,
            "transform cần đúng hai target",
        ):
            validate_scene_spec(scene_spec)

    def test_rejects_shape_outside_the_vocabulary(self) -> None:
        scene_spec = copy.deepcopy(load_scene_spec(EXAMPLE))
        scene_spec["scenes"][0]["objects"][0]["content"] = "hyperbolic_manifold"

        with self.assertRaisesRegex(
            SceneSpecValidationError,
            "shape chưa được hỗ trợ",
        ):
            validate_scene_spec(scene_spec)

    def test_rejects_polygon_with_too_few_points(self) -> None:
        scene_spec = copy.deepcopy(load_scene_spec(EXAMPLE))
        scene_object = scene_spec["scenes"][0]["objects"][0]
        scene_object["content"] = "polygon"
        scene_object["style"]["points"] = [[0, 0], [1, 1]]

        with self.assertRaisesRegex(
            SceneSpecValidationError,
            "ít nhất ba điểm",
        ):
            validate_scene_spec(scene_spec)


class ExampleCoverageTests(unittest.TestCase):
    """Every shipped example must stay valid and compilable.

    The examples deliberately span maths, chemistry and physics: they are the
    standing check that the primitives compose across domains instead of each
    domain needing its own shape.
    """

    def test_every_example_validates_and_compiles(self) -> None:
        examples = sorted((ROOT / "examples").glob("*.scene-spec.json"))
        self.assertGreaterEqual(len(examples), 4)

        for path in examples:
            with self.subTest(example=path.name):
                scene_spec = load_scene_spec(path)
                validate_scene_spec(scene_spec)
                ast.parse(ManimCompiler().compile(scene_spec))


class ShapeVocabularyTests(unittest.TestCase):
    def test_resolves_vietnamese_names_with_diacritics(self) -> None:
        cases = {
            "hình tròn": "circle",
            "Đoạn thẳng AB": "line",
            "hình chữ nhật": "rectangle",
            "ngôi sao": "star",
            "cung tròn": "arc",
        }

        for content, expected in cases.items():
            with self.subTest(content=content):
                shape = normalize_shape_name(content)
                self.assertIsNotNone(shape)
                assert shape is not None
                self.assertEqual(shape.name, expected)

    def test_polygon_aliases_carry_their_side_count(self) -> None:
        for content, sides in (("hexagon", 6), ("ngũ giác", 5), ("octagon", 8)):
            with self.subTest(content=content):
                shape = normalize_shape_name(content)
                assert shape is not None
                self.assertEqual(shape.name, "regular_polygon")
                self.assertEqual(shape.sides, sides)

    def test_prefers_the_most_specific_affix_match(self) -> None:
        shape = normalize_shape_name("isosceles_right_triangle")

        assert shape is not None
        self.assertEqual(shape.name, "right_triangle")

    def test_detects_the_shape_named_inside_a_sentence(self) -> None:
        shape = detect_shape_in_text("vẽ hình tròn tâm O bán kính 2")

        assert shape is not None
        self.assertEqual(shape.name, "circle")

    def test_unknown_content_resolves_to_nothing(self) -> None:
        self.assertIsNone(normalize_shape_name("klein_bottle"))
        self.assertIsNone(detect_shape_in_text("giải thích số nguyên tố"))

    def test_every_canonical_shape_resolves_to_itself(self) -> None:
        for name in CANONICAL_SHAPES:
            with self.subTest(shape=name):
                shape = normalize_shape_name(name)
                assert shape is not None
                self.assertEqual(shape.name, name)


if __name__ == "__main__":
    unittest.main()
