from __future__ import annotations

import copy
import json
import tempfile
import unittest
from unittest.mock import AsyncMock
from pathlib import Path
from typing import Any

from ai_manim_studio.config_store import LLMConfig, LLMConfigSecret
from ai_manim_studio.domain.scene_spec import (
    load_schema,
    load_scene_spec,
    validate_scene_spec,
)
from ai_manim_studio.llm.providers import (
    _CINEMATOGRAPHER_SYSTEM_PROMPT,
    _MATH_DIRECTOR_SYSTEM_PROMPT,
    _SCENE_COMPOSER_SYSTEM_PROMPT,
    _SCENE_SPEC_ATTEMPTS,
    _normalize_action_types,
    _normalize_ids,
    _normalize_object_types,
    _normalize_point_arrays,
    DemoProvider,
    LLMProviderError,
    OpenAICompatibleProvider,
    OpenRouterProvider,
    SceneSpecProviderFactory,
    _domain_hints,
    _drop_null_fields,
    _deduplicate_scene_objects,
    _normalize_derived_durations,
    _normalize_known_geometry,
    _openai_base_url,
    _strict_response_schema,
)

from tests.unit.test_scene_spec import EXAMPLE


class StrictResponseSchemaTests(unittest.TestCase):
    def test_every_object_property_is_required(self) -> None:
        strict_schema = _strict_response_schema(load_schema())

        self._assert_strict_objects(strict_schema)
        self._assert_keyword_absent(strict_schema, "maxProperties")
        style = strict_schema["$defs"]["style"]
        self.assertEqual(set(style["required"]), set(style["properties"]))
        color_schema = style["properties"]["color"]
        self.assertIn({"type": "null"}, color_schema["anyOf"])
        self.assertEqual(
            strict_schema["properties"]["schema_version"]["type"],
            "string",
        )
        self.assertEqual(
            strict_schema["properties"]["aspect_ratio"]["type"],
            "string",
        )

    def test_nullable_arrays_use_anyof_not_a_type_union(self) -> None:
        """An optional array must not become ``{"type": ["array", "null"]}``.

        OpenAI answers that with a bare "Invalid schema for response_format"
        naming no property, so this is expensive to rediscover. Scalars and
        objects may keep the compact union; only arrays need the anyOf wrapper.
        """

        def visit(node: object, path: str) -> None:
            if isinstance(node, list):
                for index, item in enumerate(node):
                    visit(item, f"{path}[{index}]")
                return
            if not isinstance(node, dict):
                return
            node_type = node.get("type")
            if isinstance(node_type, list) and "array" in node_type:
                self.fail(f"array nullable dùng type union tại {path}: {node_type}")
            for key, value in node.items():
                visit(value, f"{path}.{key}")

        visit(_strict_response_schema(load_schema()), "$")

    def test_optional_array_stays_expressible_as_null(self) -> None:
        points = _strict_response_schema(load_schema())["$defs"]["style"][
            "properties"
        ]["points"]

        self.assertIn({"type": "null"}, points["anyOf"])

    def test_null_optional_fields_are_removed_before_validation(self) -> None:
        scene_spec = copy.deepcopy(load_scene_spec(EXAMPLE))
        scene_spec["theme"] = scene_spec["theme"]
        scene_spec["scenes"][0]["description"] = None
        scene_spec["scenes"][0]["actions"][0]["parameters"] = None
        scene_spec["scenes"][0]["objects"][0]["style"]["fill_color"] = None

        cleaned = _drop_null_fields(scene_spec)

        validate_scene_spec(cleaned)
        self.assertNotIn("description", cleaned["scenes"][0])
        self.assertNotIn("parameters", cleaned["scenes"][0]["actions"][0])
        self.assertNotIn(
            "fill_color",
            cleaned["scenes"][0]["objects"][0]["style"],
        )

    def test_duplicate_objects_in_later_scene_become_references(self) -> None:
        scene_spec = copy.deepcopy(load_scene_spec(EXAMPLE))
        duplicate = copy.deepcopy(scene_spec["scenes"][0]["objects"][0])
        scene_spec["scenes"][1]["objects"].append(duplicate)

        removed = _deduplicate_scene_objects(scene_spec)

        self.assertEqual(removed, ["right_triangle"])
        validate_scene_spec(scene_spec)

    def _assert_strict_objects(self, node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                self._assert_strict_objects(item)
            return
        if not isinstance(node, dict):
            return
        properties = node.get("properties")
        if isinstance(properties, dict):
            self.assertEqual(set(node["required"]), set(properties))
            self.assertFalse(node["additionalProperties"])
        for value in node.values():
            self._assert_strict_objects(value)

    def _assert_keyword_absent(self, node: Any, keyword: str) -> None:
        if isinstance(node, list):
            for item in node:
                self._assert_keyword_absent(item, keyword)
            return
        if not isinstance(node, dict):
            return
        self.assertNotIn(keyword, node)
        for value in node.values():
            self._assert_keyword_absent(value, keyword)


class OpenRouterProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_connection_uses_authenticated_key_endpoint(self) -> None:
        config = LLMConfigSecret(
            config=LLMConfig(
                id="llm_test",
                name="OpenRouter",
                provider="openrouter",
                base_url="https://openrouter.ai/api/v1",
                storyboard_model="openai/gpt-oss-20b",
                is_active=True,
                has_api_key=True,
                api_key_hint="sha256:test",
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
            api_key="sk-or-v1-test",
        )
        provider = SceneSpecProviderFactory(EXAMPLE).create(config)
        self.assertIsInstance(provider, OpenRouterProvider)
        provider._request = AsyncMock(  # type: ignore[method-assign]
            return_value={"data": {"label": "Studio key"}}
        )

        message = await provider.test_connection()

        provider._request.assert_awaited_once_with("GET", "/key")
        self.assertIn("Studio key", message)


class OpenAICompatibleConnectionTests(unittest.IsolatedAsyncioTestCase):
    def test_direct_deepseek_provider_uses_official_api_defaults(self) -> None:
        config = LLMConfigSecret(
            config=LLMConfig(
                id="llm_deepseek",
                name="DeepSeek direct",
                provider="deepseek",
                base_url="https://api.deepseek.com",
                storyboard_model="deepseek-v4-flash",
                is_active=True,
                has_api_key=True,
                api_key_hint="sha256:test",
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
            api_key="deepseek-key",
        )

        provider = SceneSpecProviderFactory(EXAMPLE).create(config)

        self.assertIsInstance(provider, OpenAICompatibleProvider)
        self.assertEqual(_openai_base_url(config), "https://api.deepseek.com")
        self.assertEqual(provider._response_format_mode, "json_object")
        self.assertFalse(provider.supports_vision())

    def test_novita_sdk_base_url_is_normalized_for_raw_rest_calls(self) -> None:
        config = LLMConfigSecret(
            config=LLMConfig(
                id="llm_novita",
                name="Novita DeepSeek",
                provider="novita",
                base_url="https://api.novita.ai/openai",
                storyboard_model="deepseek/deepseek-v4-flash-0731",
                is_active=True,
                has_api_key=True,
                api_key_hint="sha256:test",
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
            api_key="novita-key",
        )
        provider = SceneSpecProviderFactory(EXAMPLE).create(config)

        self.assertIsInstance(provider, OpenAICompatibleProvider)
        self.assertEqual(_openai_base_url(config), "https://api.novita.ai/openai/v1")
        self.assertFalse(provider.supports_vision())

    def test_novita_can_use_a_separate_vision_review_model(self) -> None:
        base = SceneSpecRepairTests._config()
        config = LLMConfigSecret(
            config=LLMConfig(
                **{
                    **base.config.__dict__,
                    "provider": "novita",
                    "base_url": "https://api.novita.ai/openai",
                    "storyboard_model": "deepseek/deepseek-v4-flash-0731",
                    "review_model": "qwen/qwen2.5-vl-72b-instruct",
                }
            ),
            api_key=base.api_key,
        )

        self.assertTrue(OpenAICompatibleProvider(config).supports_vision())

    async def test_connection_checks_configured_model(self) -> None:
        provider = OpenAICompatibleProvider(SceneSpecRepairTests._config())
        provider._request = AsyncMock(  # type: ignore[method-assign]
            return_value={
                "data": [
                    {"id": "gpt-4.1-mini"},
                    {"id": "another-model"},
                ]
            }
        )

        with self.assertRaisesRegex(
            LLMProviderError,
            "'test-model' không tồn tại",
        ):
            await provider.test_connection()

    async def test_connection_accepts_existing_model(self) -> None:
        provider = OpenAICompatibleProvider(SceneSpecRepairTests._config())
        provider._request = AsyncMock(  # type: ignore[method-assign]
            return_value={"data": [{"id": "test-model"}]}
        )

        message = await provider.test_connection()

        self.assertIn("API key và model", message)

    async def test_unsupported_response_formats_fall_back_to_plain_json(
        self,
    ) -> None:
        config = LLMConfigSecret(
            config=LLMConfig(
                id="llm_novita_payload",
                name="Novita DeepSeek",
                provider="novita",
                base_url="https://api.novita.ai/openai",
                storyboard_model="deepseek/deepseek-v4-flash-0731",
                is_active=True,
                has_api_key=True,
                api_key_hint="sha256:test",
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
            api_key="novita-key",
        )
        provider = OpenAICompatibleProvider(config)
        plan = {
            "title": "Pythagoras",
            "language": "vi",
            "learning_objective": "Hiểu quan hệ diện tích.",
            "key_facts": [],
            "formulas": [],
            "visual_proof": "Dựng hình minh họa.",
            "misconceptions": [],
        }
        provider._request = AsyncMock(  # type: ignore[method-assign]
            side_effect=[
                LLMProviderError(
                    "Provider trả HTTP 400: model does not support "
                    "'json_schema'; supported formats: json_object"
                ),
                LLMProviderError(
                    'Provider trả HTTP 400: {"type":"invalid_request_error"}'
                ),
                {"choices": [{"message": {"content": json.dumps(plan)}}]},
            ]
        )

        await provider.create_math_plan("Pythagoras")

        self.assertEqual(provider._request.await_count, 3)
        first_payload = provider._request.await_args_list[0].kwargs["json_body"]
        second_payload = provider._request.await_args_list[1].kwargs["json_body"]
        third_payload = provider._request.await_args_list[2].kwargs["json_body"]
        self.assertEqual(first_payload["response_format"]["type"], "json_schema")
        self.assertEqual(second_payload["response_format"], {"type": "json_object"})
        self.assertNotIn("response_format", third_payload)
        self.assertEqual(provider._response_format_mode, "text")

        provider._request.reset_mock()
        provider._request.side_effect = None
        provider._request.return_value = {
            "choices": [{"message": {"content": json.dumps(plan)}}]
        }
        await provider.create_math_plan("Pythagoras lần hai")

        provider._request.assert_awaited_once()
        remembered_payload = provider._request.await_args.kwargs["json_body"]
        self.assertEqual(
            remembered_payload.get("response_format"),
            None,
        )


class StagedPlanningTests(unittest.IsolatedAsyncioTestCase):
    async def test_math_plan_uses_strict_structured_output(self) -> None:
        provider = OpenAICompatibleProvider(SceneSpecRepairTests._config())
        plan = {
            "title": "Pythagoras",
            "language": "vi",
            "learning_objective": "Hiểu quan hệ diện tích.",
            "key_facts": ["Tam giác vuông có ba cạnh a, b, c."],
            "formulas": [
                {
                    "id": "pythagoras",
                    "latex": "a^2+b^2=c^2",
                    "meaning": "Tổng diện tích hai hình vuông nhỏ.",
                }
            ],
            "visual_proof": "Ghép diện tích các hình vuông.",
            "misconceptions": [],
        }
        provider._request = AsyncMock(  # type: ignore[method-assign]
            return_value={
                "choices": [{"message": {"content": json.dumps(plan)}}]
            }
        )

        result = await provider.create_math_plan("Pythagoras")

        self.assertEqual(result, plan)
        payload = provider._request.await_args.kwargs["json_body"]
        self.assertEqual(
            payload["response_format"]["json_schema"]["name"],
            "math_plan",
        )
        self.assertTrue(payload["response_format"]["json_schema"]["strict"])

    async def test_preview_review_sends_image_evidence(self) -> None:
        provider = OpenAICompatibleProvider(SceneSpecRepairTests._config())
        review = {
            "status": "needs_repair",
            "score": 0.4,
            "defects": ["Các hình chồng nhau."],
            "strengths": ["Màu tương phản."],
            "repair_instructions": ["Tách các hình."],
        }
        provider._request = AsyncMock(  # type: ignore[method-assign]
            return_value={
                "choices": [{"message": {"content": json.dumps(review)}}]
            }
        )
        with tempfile.TemporaryDirectory() as temporary_dir:
            preview = Path(temporary_dir) / "preview.png"
            preview.write_bytes(b"png-evidence")
            result = await provider.review_preview(
                "Pythagoras",
                {"title": "Math"},
                {"title": "Storyboard"},
                load_scene_spec(EXAMPLE),
                preview,
            )

        self.assertEqual(result["status"], "needs_repair")
        payload = provider._request.await_args.kwargs["json_body"]
        image_part = payload["messages"][1]["content"][1]
        self.assertTrue(
            image_part["image_url"]["url"].startswith(
                "data:image/png;base64,"
            )
        )


class SceneSpecRepairTests(unittest.IsolatedAsyncioTestCase):
    async def test_repairs_unknown_action_target_once(self) -> None:
        config = LLMConfigSecret(
            config=LLMConfig(
                id="llm_test",
                name="Compatible",
                provider="openai_compatible",
                base_url="https://example.test/v1",
                storyboard_model="test-model",
                is_active=True,
                has_api_key=True,
                api_key_hint="sha256:test",
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
            api_key="test-key",
        )
        invalid = copy.deepcopy(load_scene_spec(EXAMPLE))
        invalid["scenes"][0]["actions"][0]["target_ids"] = [
            "pythagorean_triangle"
        ]
        repaired = load_scene_spec(EXAMPLE)
        provider = OpenAICompatibleProvider(config)
        provider._request = AsyncMock(  # type: ignore[method-assign]
            side_effect=[
                {
                    "choices": [
                        {"message": {"content": self._json(invalid)}}
                    ]
                },
                {
                    "choices": [
                        {"message": {"content": self._json(repaired)}}
                    ]
                },
            ]
        )

        result = await provider.create_scene_spec("Pythagoras")

        self.assertEqual(result, repaired)
        self.assertEqual(provider._request.await_count, 2)
        repair_payload = provider._request.await_args_list[1].kwargs["json_body"]
        repair_prompt = repair_payload["messages"][-1]["content"]
        self.assertIn("chưa tồn tại", repair_prompt)
        self.assertIn("pythagorean_triangle", repair_prompt)

    async def test_normalizes_derived_duration_without_llm_repair(self) -> None:
        config = self._config()
        invalid = copy.deepcopy(load_scene_spec(EXAMPLE))
        invalid["scenes"][0]["duration_seconds"] = 99
        invalid["duration_seconds"] = 106
        provider = OpenAICompatibleProvider(config)
        provider._request = AsyncMock(  # type: ignore[method-assign]
            return_value={
                "choices": [
                    {"message": {"content": self._json(invalid)}}
                ]
            }
        )

        result = await provider.create_scene_spec("Pythagoras")

        self.assertEqual(result["scenes"][0]["duration_seconds"], 5)
        self.assertEqual(result["duration_seconds"], 12)
        provider._request.assert_awaited_once()

    @staticmethod
    def _config() -> LLMConfigSecret:
        return LLMConfigSecret(
            config=LLMConfig(
                id="llm_duration",
                name="Compatible",
                provider="openai_compatible",
                base_url="https://example.test/v1",
                storyboard_model="test-model",
                is_active=True,
                has_api_key=True,
                api_key_hint="sha256:test",
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
            api_key="test-key",
        )

    @staticmethod
    def _json(value: Any) -> str:
        import json

        return json.dumps(value, ensure_ascii=False)


class DurationNormalizationTests(unittest.TestCase):
    def test_reports_each_changed_aggregate(self) -> None:
        scene_spec = copy.deepcopy(load_scene_spec(EXAMPLE))
        scene_spec["scenes"][0]["duration_seconds"] = 1
        scene_spec["duration_seconds"] = 1

        changes = _normalize_derived_durations(scene_spec)

        self.assertEqual(scene_spec["scenes"][0]["duration_seconds"], 5)
        self.assertEqual(scene_spec["duration_seconds"], 12)
        self.assertEqual(len(changes), 2)


class KnownGeometryNormalizationTests(unittest.TestCase):
    def test_snaps_pythagoras_squares_to_exact_345_layout(self) -> None:
        scene_spec = {
            "scenes": [
                {
                    "objects": [
                        {
                            "id": "triangle",
                            "type": "shape",
                            "content": "right_triangle",
                            "style": {},
                        },
                        *[
                            {
                                "id": f"square_{side}",
                                "type": "shape",
                                "content": "square",
                                "style": {"side_length": side},
                            }
                            for side in (3, 4, 5)
                        ],
                    ]
                }
            ]
        }

        changes = _normalize_known_geometry("Định lý Pythagoras", scene_spec)
        objects = [
            item
            for scene in scene_spec["scenes"]
            for item in scene["objects"]
        ]
        triangle = next(item for item in objects if item["id"] == "triangle")
        square_3 = next(item for item in objects if item["id"] == "square_3")
        square_4 = next(item for item in objects if item["id"] == "square_4")
        square_5 = next(item for item in objects if item["id"] == "square_5")
        side_5_label = next(
            item for item in objects if item["id"] == "side_5_label"
        )

        self.assertTrue(changes)
        self.assertEqual(triangle["style"]["width"], 4)
        self.assertEqual(triangle["style"]["height"], 3)
        self.assertEqual(square_5["style"]["rotation_degrees"], -36.87)
        self.assertNotEqual(square_3["style"]["x"], square_4["style"]["x"])
        self.assertLess(side_5_label["style"]["x"], triangle["style"]["x"])
        self.assertLess(side_5_label["style"]["y"], triangle["style"]["y"])
        self.assertEqual(scene_spec["duration_seconds"], 16)
        self.assertEqual(scene_spec["scenes"][-1]["objects"][0]["content"],
                         "3^2+4^2=9+16=25=5^2")


class LooseOutputNormalizerTests(unittest.TestCase):
    """Repair the mistakes non-strict output makes instead of paying a round trip.

    Dropping strict Structured Outputs cut SceneSpec latency roughly fivefold,
    at the price of the schema no longer being enforced. Both mistakes below
    were observed from the live model and are unambiguous, so they are fixed
    deterministically rather than sent back for repair.
    """

    def test_shape_name_written_into_type_moves_to_content(self) -> None:
        scene_spec = {
            "scenes": [
                {
                    "objects": [
                        {"id": "wall", "type": "rectangle", "content": "rectangle"},
                        {"id": "coil", "type": "zigzag", "content": ""},
                        {"id": "label", "type": "latex", "content": "F=-kx"},
                    ]
                }
            ]
        }

        changes = _normalize_object_types(scene_spec)

        objects = scene_spec["scenes"][0]["objects"]
        self.assertEqual([item["type"] for item in objects], ["shape", "shape", "latex"])
        self.assertEqual(objects[1]["content"], "zigzag")
        self.assertEqual(len(changes), 2)

    def test_unknown_type_is_left_for_the_validator_to_reject(self) -> None:
        scene_spec = {
            "scenes": [{"objects": [{"id": "x", "type": "hologram", "content": ""}]}]
        }

        self.assertEqual(_normalize_object_types(scene_spec), [])
        self.assertEqual(scene_spec["scenes"][0]["objects"][0]["type"], "hologram")

    def test_flat_coordinates_are_regrouped_into_pairs(self) -> None:
        scene_spec = {
            "scenes": [
                {
                    "objects": [
                        {"id": "coil", "style": {"points": [0, 3, 0, 1]}},
                        {"id": "kept", "style": {"points": [[1, 2], [3, 4]]}},
                    ],
                    "actions": [{"parameters": {"pivot": [3.2, 3.2]}}],
                }
            ]
        }

        changes = _normalize_point_arrays(scene_spec)

        objects = scene_spec["scenes"][0]["objects"]
        self.assertEqual(objects[0]["style"]["points"], [[0, 3], [0, 1]])
        self.assertEqual(objects[1]["style"]["points"], [[1, 2], [3, 4]])
        self.assertEqual(
            scene_spec["scenes"][0]["actions"][0]["parameters"]["pivot"],
            [[3.2, 3.2]],
        )
        self.assertEqual(changes, ["coil", "pivot"])

    def test_three_dimensional_points_are_flattened_to_the_plane(self) -> None:
        scene_spec = {
            "scenes": [
                {"objects": [{"id": "coil", "style": {"points": [[0, 2, 0], [0, 1, 0]]}}]}
            ]
        }

        self.assertEqual(_normalize_point_arrays(scene_spec), ["coil"])
        self.assertEqual(
            scene_spec["scenes"][0]["objects"][0]["style"]["points"],
            [[0, 2], [0, 1]],
        )

    def test_a_half_flattened_list_is_still_recovered(self) -> None:
        scene_spec = {
            "scenes": [{"objects": [{"id": "coil", "style": {"points": [0, 3, [0, 1]]}}]}]
        }

        self.assertEqual(_normalize_point_arrays(scene_spec), ["coil"])
        self.assertEqual(
            scene_spec["scenes"][0]["objects"][0]["style"]["points"],
            [[0, 3], [0, 1]],
        )

    def test_ambiguous_coordinates_are_left_for_the_repair_loop(self) -> None:
        for points in ([0, 1, 2], [[0, 3], 0], ["a", "b"]):
            with self.subTest(points=points):
                scene_spec = {
                    "scenes": [{"objects": [{"id": "x", "style": {"points": list(points)}}]}]
                }

                self.assertEqual(_normalize_point_arrays(scene_spec), [])
                self.assertEqual(
                    scene_spec["scenes"][0]["objects"][0]["style"]["points"],
                    list(points),
                )

    def test_action_verbs_are_mapped_onto_the_enum(self) -> None:
        scene_spec = {
            "scenes": [
                {
                    "actions": [
                        {"type": "draw", "target_ids": []},
                        {"type": "Disappear", "target_ids": []},
                        {"type": "create", "target_ids": []},
                        {"type": "teleport", "target_ids": []},
                    ]
                }
            ]
        }

        changes = _normalize_action_types(scene_spec)

        types = [item["type"] for item in scene_spec["scenes"][0]["actions"]]
        self.assertEqual(types, ["create", "fade_out", "create", "teleport"])
        self.assertEqual(changes, ["draw→create", "Disappear→fade_out"])

    def test_ids_are_slugged_everywhere_at_once(self) -> None:
        scene_spec = {
            "scenes": [
                {
                    "objects": [
                        {"id": "Oxy"},
                        {"id": "angleArrow1"},
                        {"id": "already_fine"},
                    ],
                    "actions": [
                        {"target_ids": ["Oxy", "angleArrow1", "already_fine"]}
                    ],
                }
            ]
        }

        changes = _normalize_ids(scene_spec)

        scene = scene_spec["scenes"][0]
        self.assertEqual(
            [item["id"] for item in scene["objects"]],
            ["oxy", "angle_arrow1", "already_fine"],
        )
        self.assertEqual(
            scene["actions"][0]["target_ids"],
            ["oxy", "angle_arrow1", "already_fine"],
        )
        self.assertEqual(changes, ["Oxy→oxy", "angleArrow1→angle_arrow1"])

    def test_slugging_never_collapses_two_ids_into_one(self) -> None:
        scene_spec = {
            "scenes": [{"objects": [{"id": "Oxy"}, {"id": "OXY"}], "actions": []}]
        }

        _normalize_ids(scene_spec)

        ids = [item["id"] for item in scene_spec["scenes"][0]["objects"]]
        self.assertEqual(len(set(ids)), 2)

    def test_strict_is_kept_as_the_final_attempt(self) -> None:
        self.assertEqual(_SCENE_SPEC_ATTEMPTS[-1], True)
        self.assertFalse(any(_SCENE_SPEC_ATTEMPTS[:-1]))


class PromptNeutralityTests(unittest.TestCase):
    """Guard the regression where every prompt drifted back to Pythagoras."""

    SYSTEM_PROMPTS = (
        _MATH_DIRECTOR_SYSTEM_PROMPT,
        _CINEMATOGRAPHER_SYSTEM_PROMPT,
        _SCENE_COMPOSER_SYSTEM_PROMPT,
    )

    def test_no_system_prompt_names_a_specific_topic(self) -> None:
        for prompt in self.SYSTEM_PROMPTS:
            with self.subTest(prompt=prompt[:40]):
                lowered = prompt.casefold()
                self.assertNotIn("pythagoras", lowered)
                self.assertNotIn("a^2", lowered)
                self.assertNotIn("3-4-5", lowered)

    def test_scene_composer_prompt_lists_the_whole_shape_vocabulary(self) -> None:
        for shape in ("circle", "regular_polygon", "annulus", "arc", "dot"):
            with self.subTest(shape=shape):
                self.assertIn(shape, _SCENE_COMPOSER_SYSTEM_PROMPT)

    def test_domain_hints_stay_out_of_unrelated_prompts(self) -> None:
        self.assertEqual(_domain_hints("vẽ hình tròn tâm O"), "")

    def test_domain_hints_still_fire_for_the_topic_they_describe(self) -> None:
        hints = _domain_hints("minh hoạ định lý Pythagoras")

        self.assertIn("3-4-5", hints)


class DemoProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.provider = DemoProvider(EXAMPLE)

    async def test_draws_the_shape_named_in_the_prompt(self) -> None:
        scene_spec = await self.provider.create_scene_spec("vẽ hình tròn tâm O")

        objects = scene_spec["scenes"][0]["objects"]
        self.assertEqual(objects[0]["content"], "circle")
        validate_scene_spec(scene_spec)

    async def test_carries_the_side_count_implied_by_the_name(self) -> None:
        scene_spec = await self.provider.create_scene_spec("vẽ một lục giác đều")

        shape = scene_spec["scenes"][0]["objects"][0]
        self.assertEqual(shape["content"], "regular_polygon")
        self.assertEqual(shape["style"]["sides"], 6)

    async def test_falls_back_to_the_example_without_a_named_shape(self) -> None:
        scene_spec = await self.provider.create_scene_spec(
            "minh hoạ định lý Pythagoras"
        )

        self.assertEqual(
            scene_spec["scenes"],
            load_scene_spec(EXAMPLE)["scenes"],
        )

    async def test_math_plan_invents_no_formula(self) -> None:
        math_plan = await self.provider.create_math_plan("vẽ hình tròn tâm O")

        self.assertEqual(math_plan["formulas"], [])


if __name__ == "__main__":
    unittest.main()
