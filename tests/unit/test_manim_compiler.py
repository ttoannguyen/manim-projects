from __future__ import annotations

import ast
import copy
import unittest
from pathlib import Path

from ai_manim_studio.compiler import ManimCompiler, ManimCompilerError
from ai_manim_studio.domain.scene_spec import load_scene_spec
from ai_manim_studio.domain.scene_spec import load_schema


ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "pythagoras.scene-spec.json"


class ManimCompilerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scene_spec = load_scene_spec(EXAMPLE)
        self.compiler = ManimCompiler()

    def test_compiles_example_to_valid_python(self) -> None:
        source = self.compiler.compile(self.scene_spec, "PythagorasScene")

        ast.parse(source)
        self.assertIn("class PythagorasScene(Scene):", source)
        self.assertIn("Polygon([-3, -2, 0]", source)
        self.assertIn("MathTex('a, b, c'", source)
        self.assertIn("self.play(Indicate(pythagoras_equation)", source)

    def test_rejects_invalid_class_name(self) -> None:
        with self.assertRaises(ManimCompilerError):
            self.compiler.compile(self.scene_spec, "bad-class")

    def test_schema_only_advertises_supported_object_types(self) -> None:
        object_types = set(
            load_schema()["$defs"]["sceneObject"]["properties"]["type"]["enum"]
        )

        self.assertEqual(
            object_types,
            {"text", "latex", "shape", "axes", "arrow", "plot", "component"},
        )

    def test_compiles_right_triangle_component(self) -> None:
        scene_spec = copy.deepcopy(self.scene_spec)
        obj = scene_spec["scenes"][0]["objects"][0]
        obj["type"] = "component"
        obj["content"] = "right_triangle"
        obj["style"] = {"width": 3.4, "height": 2.6}

        source = self.compiler.compile(scene_spec)

        ast.parse(source)
        self.assertIn("VGroup(Polygon(", source)
        self.assertIn("CapStyleType.ROUND", source)  # clean corner joints
        self.assertIn("Text('c'", source)            # colour-coded hypotenuse label

    def test_rejects_unknown_component(self) -> None:
        from ai_manim_studio.domain.scene_spec import SceneSpecValidationError

        scene_spec = copy.deepcopy(self.scene_spec)
        obj = scene_spec["scenes"][0]["objects"][0]
        obj["type"] = "component"
        obj["content"] = "spaceship"
        obj["style"] = {}

        with self.assertRaises(SceneSpecValidationError):
            self.compiler.compile(scene_spec)

    def test_shape_names_are_case_insensitive(self) -> None:
        scene_spec = copy.deepcopy(self.scene_spec)
        scene_spec["scenes"][0]["objects"][0]["content"] = "Triangle"

        source = self.compiler.compile(scene_spec)

        self.assertIn("right_triangle = Triangle(", source)

    def test_accepts_common_right_triangle_alias(self) -> None:
        scene_spec = copy.deepcopy(self.scene_spec)
        scene_spec["scenes"][0]["objects"][0]["content"] = "Right-Angled Triangle"

        source = self.compiler.compile(scene_spec)

        self.assertIn("Polygon([-3, -2, 0]", source)

    def test_treats_generic_polygon_as_supported_right_triangle(self) -> None:
        scene_spec = copy.deepcopy(self.scene_spec)
        scene_spec["scenes"][0]["objects"][0]["content"] = "polygon"

        source = self.compiler.compile(scene_spec)

        self.assertIn("Polygon([-3, -2, 0]", source)

    def test_accepts_descriptive_shape_content_and_layout(self) -> None:
        scene_spec = copy.deepcopy(self.scene_spec)
        scene_object = scene_spec["scenes"][0]["objects"][0]
        scene_object["content"] = "square_a_side_a"
        scene_object["style"].update(
            {
                "x": -2,
                "y": 1,
                "side_length": 2.5,
                "rotation_degrees": 30,
            }
        )

        source = self.compiler.compile(scene_spec)

        self.assertIn("Square(", source)
        self.assertIn("side_length=2.5", source)
        self.assertIn(".rotate(30 * DEGREES)", source)
        self.assertIn(".move_to([-2, 1, 0])", source)

    def test_compiles_every_canonical_shape_to_valid_python(self) -> None:
        cases = {
            "circle": ("Circle(", {"radius": 2}),
            "ellipse": ("Ellipse(", {"width": 4, "height": 2}),
            "square": ("Square(", {"side_length": 2}),
            "rectangle": ("Rectangle(", {"width": 4, "height": 2}),
            "triangle": ("Triangle(", {}),
            "right_triangle": ("Polygon(", {"width": 4, "height": 3}),
            "regular_polygon": ("RegularPolygon(", {"sides": 7, "radius": 2}),
            "star": ("Star(", {"radius": 2, "inner_radius": 1}),
            "annulus": ("Annulus(", {"radius": 2, "inner_radius": 1}),
            "arc": ("Arc(", {"radius": 2, "start_angle": 0, "angle": 90}),
            "line": ("Line(", {"points": [[-2, 0], [2, 0]]}),
            "polygon": ("Polygon(", {"points": [[-2, 0], [2, 0], [0, 2]]}),
            "dot": ("Dot(", {"radius": 0.1}),
        }

        for shape, (expected_call, style) in cases.items():
            with self.subTest(shape=shape):
                scene_spec = self._shape_spec(shape, style)

                source = self.compiler.compile(scene_spec)

                ast.parse(source)
                self.assertIn(expected_call, source)

    def test_converts_arc_angles_from_degrees_to_radians(self) -> None:
        scene_spec = self._shape_spec(
            "arc",
            {"radius": 2, "start_angle": 30, "angle": 120},
        )

        source = self.compiler.compile(scene_spec)

        self.assertIn("start_angle=30 * DEGREES", source)
        self.assertIn("angle=120 * DEGREES", source)

    def test_maps_scene_spec_radius_to_the_manim_outer_radius(self) -> None:
        scene_spec = self._shape_spec("annulus", {"radius": 3, "inner_radius": 1})

        source = self.compiler.compile(scene_spec)

        self.assertIn("outer_radius=3", source)
        self.assertIn("inner_radius=1", source)

    def test_polygon_points_become_explicit_vertices(self) -> None:
        scene_spec = self._shape_spec(
            "polygon",
            {"points": [[-2, -1], [2, -1], [1.5, 1], [-1.5, 1]]},
        )

        source = self.compiler.compile(scene_spec)

        self.assertIn(
            "Polygon([-2, -1, 0], [2, -1, 0], [1.5, 1, 0], [-1.5, 1, 0]",
            source,
        )

    def test_vietnamese_shape_names_compile(self) -> None:
        scene_spec = self._shape_spec("hình tròn", {"radius": 2})

        source = self.compiler.compile(scene_spec)

        self.assertIn("Circle(", source)

    def test_alias_side_count_survives_into_the_generated_call(self) -> None:
        scene_spec = self._shape_spec("lục giác", {"radius": 2})

        source = self.compiler.compile(scene_spec)

        self.assertIn("RegularPolygon(n=6", source)

    def test_polyline_stays_open_unlike_polygon(self) -> None:
        scene_spec = self._shape_spec(
            "polyline",
            {"points": [[-2, 0], [0, 1], [2, 0]]},
        )

        source = self.compiler.compile(scene_spec)

        ast.parse(source)
        self.assertIn("set_points_as_corners", source)
        self.assertNotIn("Polygon(", source)

    def test_spring_is_only_a_name_for_the_generic_zigzag(self) -> None:
        for content in ("spring", "lò xo", "sawtooth", "zigzag"):
            with self.subTest(content=content):
                scene_spec = self._shape_spec(
                    content,
                    {"points": [[0, 2], [0, -2]], "sides": 5, "width": 1},
                )

                source = self.compiler.compile(scene_spec)

                ast.parse(source)
                corners = source[source.index("set_points_as_corners") :]
                # Two vertices per period, plus the closing anchor, plus the
                # bracket of the list itself.
                self.assertEqual(corners.count("["), 5 * 2 + 1 + 1)
                self.assertIn("[0, 2, 0]", source)
                self.assertIn("[0, -2, 0]", source)
                self.assertIn("0.5,", source)
                self.assertIn("-0.5,", source)

    def test_wave_samples_a_sine_along_the_same_anchors(self) -> None:
        scene_spec = self._shape_spec(
            "sóng",
            {"points": [[-3, 0], [3, 0]], "sides": 2, "width": 2},
        )

        source = self.compiler.compile(scene_spec)

        ast.parse(source)
        self.assertIn("set_points_as_corners", source)
        # A wave needs far denser sampling than a zigzag to read as a curve.
        self.assertGreater(source.count("["), 2 * 16)
        self.assertIn("[-3, 0, 0]", source)

    def test_plot_compiles_a_whitelisted_expression_onto_its_axes(self) -> None:
        scene_spec = self._plot_spec("sin(x) + x**2 / 2")

        source = self.compiler.compile(scene_spec)

        ast.parse(source)
        self.assertIn("grid = Axes(x_range=[-3, 3], y_range=[-2, 4])", source)
        self.assertIn(
            "curve = grid.plot(lambda x: np.clip(np.sin(x) + x ** 2 / 2, -2, 4)",
            source,
        )

    def test_plot_rejects_anything_that_is_not_arithmetic(self) -> None:
        for expression in (
            "__import__('os').system('rm -rf /')",
            "open('/etc/passwd').read()",
            "x.__class__",
            "[i for i in range(10)]",
            "eval('2+2')",
        ):
            with self.subTest(expression=expression):
                with self.assertRaises(Exception):
                    self.compiler.compile(self._plot_spec(expression))

    def test_rotation_turns_about_an_explicit_pivot(self) -> None:
        scene_spec = self._action_spec(
            "oscillate",
            {"angle": 25, "pivot": [[0, 3]], "cycles": 2},
        )

        source = self.compiler.compile(scene_spec)

        ast.parse(source)
        self.assertIn(
            "Rotate(subject, angle=25 * DEGREES, about_point=[0, 3, 0])",
            source,
        )
        self.assertEqual(source.count("rate_func=there_and_back"), 2)

    def _plot_spec(self, expression: str) -> dict:
        scene_spec = self._shape_spec("circle", {"radius": 1})
        scene_spec["scenes"][0]["objects"] = [
            {
                "id": "grid",
                "type": "axes",
                "content": "",
                "style": {"x_range": [-3, 3], "y_range": [-2, 4]},
            },
            {
                "id": "curve",
                "type": "plot",
                "content": expression,
                "style": {},
            },
        ]
        scene_spec["scenes"][0]["actions"] = [
            {
                "type": "create",
                "target_ids": ["grid", "curve"],
                "duration_seconds": 2,
            }
        ]
        return scene_spec

    def test_arrow_points_where_the_spec_says(self) -> None:
        scene_spec = self._shape_spec("circle", {"radius": 1})
        scene_spec["scenes"][0]["objects"].append(
            {
                "id": "force",
                "type": "arrow",
                "content": "F",
                "style": {"points": [[0, 0], [0, -2]]},
            }
        )

        source = self.compiler.compile(scene_spec)

        self.assertIn("Arrow([0, 0, 0], [0, -2, 0]", source)
        self.assertNotIn("Arrow(LEFT, RIGHT", source)

    def test_move_accepts_a_distance_and_a_free_offset(self) -> None:
        with_distance = self._action_spec(
            "move",
            {"direction": "DOWN", "distance": 1.5},
        )
        with_offset = self._action_spec("move", {"dx": -2, "dy": 0.5})

        self.assertIn(
            "shift(DOWN * 1.5)",
            self.compiler.compile(with_distance),
        )
        self.assertIn(
            "shift([-2, 0.5, 0])",
            self.compiler.compile(with_offset),
        )

    def test_oscillate_repeats_a_there_and_back_swing(self) -> None:
        scene_spec = self._action_spec(
            "oscillate",
            {"direction": "DOWN", "distance": 1, "cycles": 3},
        )

        source = self.compiler.compile(scene_spec)

        ast.parse(source)
        self.assertEqual(source.count("rate_func=there_and_back"), 3)
        self.assertIn("run_time=1", source)

    def test_points_positioned_objects_skip_the_fallback_layout(self) -> None:
        scene_spec = self._shape_spec("circle", {"radius": 1})
        scene_spec["scenes"][0]["objects"].extend(
            [
                {
                    "id": "ceiling",
                    "type": "shape",
                    "content": "line",
                    "style": {"points": [[-2, 3], [2, 3]]},
                },
                {
                    "id": "coil",
                    "type": "shape",
                    "content": "spring",
                    "style": {"points": [[0, 3], [0, 1]]},
                },
            ]
        )

        source = self.compiler.compile(scene_spec)

        self.assertNotIn("ceiling.move_to(", source)
        self.assertNotIn("coil.move_to(", source)

    def _action_spec(self, action_type: str, parameters: dict) -> dict:
        scene_spec = self._shape_spec("square", {"side_length": 1})
        scene_spec["duration_seconds"] = 3
        scene_spec["scenes"][0]["duration_seconds"] = 3
        scene_spec["scenes"][0]["actions"] = [
            {
                "type": action_type,
                "target_ids": ["subject"],
                "duration_seconds": 3,
                "parameters": parameters,
            }
        ]
        return scene_spec

    def test_rejects_a_shape_the_compiler_cannot_build(self) -> None:
        with self.assertRaises(ManimCompilerError):
            self.compiler._compile_shape("klein_bottle", "", {})

    @staticmethod
    def _shape_spec(content: str, style: dict) -> dict:
        return {
            "schema_version": "1.0",
            "title": f"shape {content}",
            "language": "vi",
            "aspect_ratio": "16:9",
            "duration_seconds": 2,
            "scenes": [
                {
                    "id": "only",
                    "duration_seconds": 2,
                    "objects": [
                        {
                            "id": "subject",
                            "type": "shape",
                            "content": content,
                            "style": style,
                        }
                    ],
                    "actions": [
                        {
                            "type": "create",
                            "target_ids": ["subject"],
                            "duration_seconds": 2,
                        }
                    ],
                }
            ],
        }

    def test_adds_fallback_layout_for_unpositioned_objects(self) -> None:
        source = self.compiler.compile(self.scene_spec)

        self.assertIn("Automatic non-overlapping fallback layout", source)
        self.assertIn("right_triangle.move_to(", source)
        self.assertIn("if _layout_introduce_triangle.width > 13:", source)
        self.assertNotIn("_layout_introduce_triangle.move_to(ORIGIN)", source)


if __name__ == "__main__":
    unittest.main()
