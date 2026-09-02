from __future__ import annotations
import asyncio
import base64
import copy
import json
import re
from importlib.resources import files
from pathlib import Path
from typing import Any, Callable, Protocol
from urllib.parse import quote
import httpx
from jsonschema import Draft202012Validator
from ai_manim_studio.config_store import LLMConfigSecret
from ai_manim_studio.domain.scene_spec import (
    SceneSpecValidationError,
    detect_shape_in_text,
    load_schema,
    validate_scene_spec,
)
from ai_manim_studio.llm.prompts import (
    CINEMATOGRAPHER_SYSTEM_PROMPT as _CINEMATOGRAPHER_SYSTEM_PROMPT,
    MATH_DIRECTOR_SYSTEM_PROMPT as _MATH_DIRECTOR_SYSTEM_PROMPT,
    MOTION_VOCABULARY as _MOTION_VOCABULARY,
    PREVIEW_REVIEW_SYSTEM_PROMPT as _PREVIEW_REVIEW_SYSTEM_PROMPT,
    SCENE_COMPOSER_SYSTEM_PROMPT as _SCENE_COMPOSER_SYSTEM_PROMPT,
    SCENE_SPEC_REPAIR_SYSTEM_PROMPT as _SCENE_SPEC_REPAIR_SYSTEM_PROMPT,
    SHAPE_VOCABULARY as _SHAPE_VOCABULARY,
)
from ai_manim_studio.llm.stages import (
    MATH_PLAN,
    PREVIEW_REVIEW,
    CREATIVE_BRIEF,
    SCENE_SPEC,
    SCENE_SPEC_REPAIR,
    VISUAL_STORYBOARD,
    Stage,
    StageContext,
    load_stage_schema,
)
from ai_manim_studio.llm.legacy_helpers import (
    _deduplicate_scene_objects,
    _domain_hints,
    _drop_null_fields,
    _extract_model_ids,
    _fallback_math_plan,
    _fallback_storyboard,
    _make_nullable,
    _normalize_action_types,
    _normalize_derived_durations,
    _normalize_ids,
    _normalize_known_geometry,
    _normalize_object_types,
    _normalize_point_arrays,
    _single_shape_scene_spec,
    _skipped_preview_review,
    _strict_response_schema,
    _suggest_models,
)
_SCENE_SPEC_ATTEMPTS: tuple[bool, ...] = SCENE_SPEC.strict_attempts
_OBJECT_TYPES = ("text", "latex", "shape", "axes", "arrow", "plot")
class LLMProviderError(RuntimeError):
    pass


def _model_for_stage(config: LLMConfigSecret, stage: Stage) -> str:
    configured = {
        "math_plan": config.config.math_model,
        "scene_spec": config.config.scene_model,
        "scene_spec_repair": config.config.scene_model,
        "scene_spec_revise": config.config.scene_model,
        "preview_review": config.config.review_model,
    }.get(stage.name)
    return (configured or config.config.storyboard_model).strip()


def _openai_base_url(config: LLMConfigSecret) -> str:
    """Return the REST base URL used by the built-in HTTP adapter.

    Novita documents ``/openai`` for OpenAI SDK clients, while its raw REST
    endpoints live below ``/openai/v1``.  This adapter appends endpoint paths
    itself, so accept the SDK-style value from the admin form and add ``/v1``
    exactly once.
    """

    base_url = config.config.base_url.rstrip("/")
    if base_url.endswith("/openai"):
        return f"{base_url}/v1"
    return base_url


def _response_format(
    stage: Stage,
    schema: dict[str, Any],
    strict: bool,
    mode: str,
) -> dict[str, Any] | None:
    """Use the strongest response format supported by the selected model."""

    if mode == "text":
        return None
    if mode == "json_object":
        return {"type": "json_object"}
    return {
        "type": "json_schema",
        "json_schema": {
            "name": stage.name,
            "strict": strict,
            "schema": _strict_response_schema(schema) if strict else schema,
        },
    }


def _rejects_json_schema(error: LLMProviderError) -> bool:
    detail = str(error).casefold()
    return "json_schema" in detail and any(
        marker in detail
        for marker in (
            "does not support",
            "not support",
            "unsupported",
            "supported formats",
        )
    )


def _rejects_json_object(error: LLMProviderError) -> bool:
    detail = str(error).casefold()
    return detail.startswith("provider trả http 400:") and (
        "invalid request" in detail or "invalid_request" in detail
    )


class LegacyStageMethods:
    async def create_math_plan(self, prompt: str) -> dict[str, Any]:
        return await self.run_stage(MATH_PLAN, StageContext(prompt=prompt))
    async def create_visual_storyboard(self, prompt: str, math_plan: dict[str, Any]) -> dict[str, Any]:
        return await self.run_stage(VISUAL_STORYBOARD, StageContext(prompt=prompt, math_plan=math_plan))
    async def create_scene_spec(self, prompt: str, math_plan: dict[str, Any] | None = None, storyboard: dict[str, Any] | None = None) -> dict[str, Any]:
        return await self.run_stage(SCENE_SPEC, StageContext(prompt=prompt, math_plan=math_plan, storyboard=storyboard))
    async def review_preview(self, prompt: str, math_plan: dict[str, Any], storyboard: dict[str, Any], scene_spec: dict[str, Any], preview_path: Path) -> dict[str, Any]:
        return await self.run_stage(PREVIEW_REVIEW, StageContext(prompt=prompt, math_plan=math_plan, storyboard=storyboard, scene_spec=scene_spec, image_path=preview_path))
    async def repair_scene_spec_from_review(self, prompt: str, math_plan: dict[str, Any], storyboard: dict[str, Any], scene_spec: dict[str, Any], review: dict[str, Any]) -> dict[str, Any]:
        return await self.run_stage(SCENE_SPEC_REPAIR, StageContext(prompt=prompt, math_plan=math_plan, storyboard=storyboard, scene_spec=scene_spec, review=review))
class SceneSpecProvider(Protocol):
    async def run_stage(self, stage: Stage, ctx: StageContext) -> dict[str, Any]: ...
    async def test_connection(self) -> str: ...
    def supports_vision(self) -> bool: ...
class DemoProvider(LegacyStageMethods):
    def __init__(self, example_path: Path) -> None:
        self.example_path = example_path
    async def run_stage(self, stage: Stage, ctx: StageContext) -> dict[str, Any]:
        if stage is CREATIVE_BRIEF:
            return {"verdict": "ok", "interpretation": ctx.prompt[:300] or "Dựng minh hoạ theo yêu cầu.", "domain": "generic", "assumptions": [], "questions": [{"id": "focus", "question": "Bạn muốn nhấn mạnh phần nào trong video?", "kind": "single", "options": [{"id": "visual", "label": "Trực quan", "implication": "Các bước biến đổi sẽ xuất hiện chậm và có nhãn giải thích."}, {"id": "formula", "label": "Công thức", "implication": "Video sẽ dành nhiều thời gian hơn cho công thức và kết luận."}], "default_option_id": "visual"}], "concepts": [{"id": "default_concept", "title": "Minh hoạ trực quan", "summary": "Dựng nội dung chính theo bố cục rõ ràng.", "beats_preview": ["Giới thiệu", "Dựng và giải thích"], "estimated_seconds": 12}]}
        if stage is SCENE_SPEC:
            shape = detect_shape_in_text(ctx.prompt)
            result = (
                _single_shape_scene_spec(ctx.prompt, shape)
                if shape is not None
                else json.loads(self.example_path.read_text(encoding="utf-8"))
            )
            result["title"] = ctx.prompt.strip()[:200] or result.get("title") or "Manim explainer"
            if stage.postprocess is not None and ctx.extra.get("quality_normalization"):
                stage.postprocess(result, ctx)
            validate_scene_spec(result)
            return result
        if stage is SCENE_SPEC_REPAIR:
            return ctx.scene_spec or {}
        if stage is PREVIEW_REVIEW:
            return _skipped_preview_review("Demo provider không có vision model.")
        if stage.fallback is not None:
            return stage.fallback(ctx)
        raise LLMProviderError(f"Demo provider chưa có stage: {stage.name}")
    async def test_connection(self) -> str:
        return "Demo provider hoạt động; không gọi API bên ngoài."
    def supports_vision(self) -> bool:
        return False
class OpenAICompatibleProvider(LegacyStageMethods):
    def __init__(
        self,
        config: LLMConfigSecret,
        *,
        timeout_seconds: float = 120,
        event_callback: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self.timeout_seconds = timeout_seconds
        self.event_callback = event_callback
        self._response_format_mode = (
            "json_object"
            if config.config.provider == "deepseek"
            else "json_schema"
        )
    def _emit(self, message: str) -> None:
        if self.event_callback is not None:
            self.event_callback(message)
    async def run_stage(self, stage: Stage, ctx: StageContext) -> dict[str, Any]:
        if stage.needs_vision and not self.supports_vision():
            if stage.fallback is not None:
                return stage.fallback(ctx)
            raise LLMProviderError(f"Stage {stage.name} cần vision model.")
        schema = load_stage_schema(stage)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": stage.system},
            {"role": "user", "content": stage.build_user(ctx)},
        ]
        last_error: Exception | None = None
        invalid_content = ""
        for attempt, strict in enumerate(stage.strict_attempts):
            while True:
                payload = {
                    "model": _model_for_stage(self.config, stage),
                    "messages": messages,
                }
                response_format = _response_format(
                    stage,
                    schema,
                    strict,
                    self._response_format_mode,
                )
                if response_format is not None:
                    payload["response_format"] = response_format
                try:
                    data = await self._request(
                        "POST",
                        "/chat/completions",
                        json_body=payload,
                    )
                    break
                except LLMProviderError as exc:
                    if (
                        self._response_format_mode == "json_schema"
                        and _rejects_json_schema(exc)
                    ):
                        self._response_format_mode = "json_object"
                        self._emit(
                            "Model không hỗ trợ json_schema; đã tự chuyển sang "
                            "json_object và vẫn kiểm tra schema cục bộ."
                        )
                        continue
                    if (
                        self._response_format_mode == "json_object"
                        and _rejects_json_object(exc)
                    ):
                        self._response_format_mode = "text"
                        self._emit(
                            "Endpoint từ chối json_object; đã bỏ response_format "
                            "và vẫn parse, kiểm tra schema cục bộ."
                        )
                        continue
                    raise
            try:
                content = data["choices"][0]["message"]["content"]
                if not isinstance(content, str):
                    raise TypeError("message.content rỗng")
                invalid_content = content
                result = _drop_null_fields(json.loads(content))
                if not isinstance(result, dict):
                    raise TypeError("Stage không trả object JSON")
                if stage.postprocess is not None:
                    for note in stage.postprocess(result, ctx):
                        self._emit(note)
                if stage.schema_file is None:
                    validate_scene_spec(result)
                else:
                    errors = sorted(Draft202012Validator(schema).iter_errors(result), key=lambda error: list(error.path))
                    if errors:
                        location = ".".join(str(part) for part in errors[0].path) or "<root>"
                        raise SceneSpecValidationError(f"{location}: {errors[0].message}")
                return result
            except (KeyError, IndexError, TypeError, json.JSONDecodeError, SceneSpecValidationError) as exc:
                last_error = exc
                if attempt + 1 < len(stage.strict_attempts) and stage.repair_hint:
                    self._emit(f"Stage {stage.name} chưa hợp lệ; còn {len(stage.strict_attempts) - attempt - 1} lần repair: {exc}")
                    if invalid_content:
                        messages.append({"role": "assistant", "content": invalid_content})
                    messages.append({"role": "user", "content": f"{stage.repair_hint}{exc} Hãy sửa và trả về toàn bộ JSON hợp lệ."})
        if stage.fallback is not None:
            self._emit(f"Stage {stage.name} dùng fallback: {last_error or 'không khả dụng'}")
            return stage.fallback(ctx)
        raise LLMProviderError(f"Stage {stage.name} thất bại: {last_error}") from last_error
    async def create_math_plan(self, prompt: str) -> dict[str, Any]:
        return await self.run_stage(MATH_PLAN, StageContext(prompt=prompt))
        return await self._structured_completion(
            schema_name="math_plan",
            schema=_load_artifact_schema("math-plan.schema.json"),
            system=_MATH_DIRECTOR_SYSTEM_PROMPT,
            user=prompt,
        )
    async def create_visual_storyboard(
        self,
        prompt: str,
        math_plan: dict[str, Any],
    ) -> dict[str, Any]:
        return await self.run_stage(
            VISUAL_STORYBOARD,
            StageContext(prompt=prompt, math_plan=math_plan),
        )
        return await self._structured_completion(
            schema_name="visual_storyboard",
            schema=_load_artifact_schema("visual-storyboard.schema.json"),
            system=_CINEMATOGRAPHER_SYSTEM_PROMPT,
            user=(
                f"Yêu cầu:\n{prompt}\n\nMathPlan:\n"
                f"{json.dumps(math_plan, ensure_ascii=False, indent=2)}"
            ),
        )
    async def create_scene_spec(
        self,
        prompt: str,
        math_plan: dict[str, Any] | None = None,
        storyboard: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self.run_stage(
            SCENE_SPEC,
            StageContext(prompt=prompt, math_plan=math_plan, storyboard=storyboard),
        )
        canonical_schema = load_schema()
        strict_schema = _strict_response_schema(canonical_schema)
        planning_context = _planning_context(math_plan, storyboard)
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": _SCENE_COMPOSER_SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": prompt + planning_context + _domain_hints(prompt),
            },
        ]
        last_error: Exception | None = None
        for attempt, strict in enumerate(_SCENE_SPEC_ATTEMPTS):
            payload = {
                "model": _model_for_stage(self.config, SCENE_SPEC),
                "messages": messages,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "scene_spec",
                        "strict": strict,
                        "schema": strict_schema if strict else canonical_schema,
                    },
                },
            }
            data = await self._request("POST", "/chat/completions", json_body=payload)
            try:
                message = data["choices"][0]["message"]
                content = message["content"]
                if not isinstance(content, str):
                    finish_reason = data["choices"][0].get(
                        "finish_reason",
                        "unknown",
                    )
                    refusal = message.get("refusal")
                    detail = refusal or (
                        "message.content rỗng; "
                        f"finish_reason={finish_reason}"
                    )
                    raise TypeError(detail)
                scene_spec = _drop_null_fields(json.loads(content))
                retyped = _normalize_object_types(scene_spec)
                if retyped and self.event_callback:
                    self.event_callback(
                        "Đã chuyển tên hình từ type sang content: "
                        + "; ".join(retyped)
                    )
                regrouped = _normalize_point_arrays(scene_spec)
                if regrouped and self.event_callback:
                    self.event_callback(
                        "Đã gom toạ độ phẳng thành cặp [x, y]: "
                        + ", ".join(regrouped)
                    )
                reverbed = _normalize_action_types(scene_spec)
                if reverbed and self.event_callback:
                    self.event_callback(
                        "Đã quy đổi tên action: " + ", ".join(reverbed)
                    )
                renamed = _normalize_ids(scene_spec)
                if renamed and self.event_callback:
                    self.event_callback(
                        "Đã chuẩn hoá id về dạng snake_case: "
                        + ", ".join(renamed[:6])
                    )
                deduplicated = _deduplicate_scene_objects(scene_spec)
                if deduplicated and self.event_callback:
                    self.event_callback(
                        "Đã tái sử dụng object qua các scene thay vì khai báo "
                        "trùng: " + ", ".join(deduplicated)
                    )
                duration_changes = _normalize_derived_durations(scene_spec)
                geometry_changes = _normalize_known_geometry(prompt, scene_spec)
                if geometry_changes and self.event_callback:
                    self.event_callback(
                        "Đã áp constraint hình học chính xác: "
                        + "; ".join(geometry_changes)
                    )
                if duration_changes and self.event_callback:
                    self.event_callback(
                        "Đã tự đồng bộ duration từ actions: "
                        + "; ".join(duration_changes)
                    )
                validate_scene_spec(scene_spec)
                return scene_spec
            except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
                last_error = exc
                repair_message = "Response không phải SceneSpec JSON hợp lệ."
                invalid_content = ""
            except SceneSpecValidationError as exc:
                last_error = exc
                repair_message = str(exc)
                invalid_content = json.dumps(
                    scene_spec,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            if attempt + 1 < len(_SCENE_SPEC_ATTEMPTS):
                if self.event_callback:
                    remaining = len(_SCENE_SPEC_ATTEMPTS) - attempt - 1
                    self.event_callback(
                        f"SceneSpec chưa hợp lệ; còn {remaining} lần repair: "
                        f"{repair_message}"
                    )
                if invalid_content:
                    messages.append(
                        {"role": "assistant", "content": invalid_content}
                    )
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "SceneSpec trên không hợp lệ: "
                            f"{repair_message} Hãy sửa đúng lỗi này, kiểm tra lại "
                            "mọi object id/target_id và duration, rồi trả về toàn "
                            "bộ SceneSpec JSON đã sửa."
                        ),
                    }
                )
        raise LLMProviderError(
            f"SceneSpec vẫn không hợp lệ sau {len(_SCENE_SPEC_ATTEMPTS)} lần thử: "
            f"{last_error}"
        )
    async def review_preview(
        self,
        prompt: str,
        math_plan: dict[str, Any],
        storyboard: dict[str, Any],
        scene_spec: dict[str, Any],
        preview_path: Path,
    ) -> dict[str, Any]:
        return await self.run_stage(
            PREVIEW_REVIEW,
            StageContext(
                prompt=prompt,
                math_plan=math_plan,
                storyboard=storyboard,
                scene_spec=scene_spec,
                image_path=preview_path,
            ),
        )
        encoded = base64.b64encode(preview_path.read_bytes()).decode("ascii")
        return await self._structured_completion(
            schema_name="preview_review",
            schema=_load_artifact_schema("preview-review.schema.json"),
            system=(
                "Bạn là visual quality reviewer cho video Manim. Tiêu chí duy "
                "nhất là: ảnh có đúng thứ người dùng yêu cầu không, và có đạt "
                "acceptance_checks của storyboard không. Chấm needs_repair khi "
                "có object bị cắt mép, chữ chồng lên nhau ngoài chủ ý, chữ hoặc "
                "công thức không đọc được, sai về mặt toán học, hoặc thiếu hẳn "
                "đối tượng mà người dùng yêu cầu. Contact sheet gồm các frame "
                "theo thứ tự thời gian; chỉ đánh giá những gì nhìn thấy trong "
                "ảnh. Không được biến chi tiết tùy chọn của storyboard thành "
                "yêu cầu mới, không đòi thêm animation hay chứng minh mà người "
                "dùng không hỏi, và không báo lỗi cắt chữ hay sai màu nếu "
                "contact sheet cho thấy chúng đầy đủ và đọc được. Nếu người "
                "dùng chỉ yêu cầu dựng một hình, thì một hình vẽ đúng, cân đối "
                "và có nhãn rõ ràng là approved. Trả đúng JSON theo schema."
            ),
            user=[
                {
                    "type": "text",
                    "text": (
                        f"Yêu cầu: {prompt}\n\nMathPlan:\n"
                        f"{json.dumps(math_plan, ensure_ascii=False)}\n\n"
                        "Storyboard:\n"
                        f"{json.dumps(storyboard, ensure_ascii=False)}\n\n"
                        "SceneSpec:\n"
                        f"{json.dumps(scene_spec, ensure_ascii=False)}"
                    ),
                },
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{encoded}",
                        "detail": "high",
                    },
                },
            ],
        )
    async def repair_scene_spec_from_review(
        self,
        prompt: str,
        math_plan: dict[str, Any],
        storyboard: dict[str, Any],
        scene_spec: dict[str, Any],
        review: dict[str, Any],
    ) -> dict[str, Any]:
        return await self.run_stage(
            SCENE_SPEC_REPAIR,
            StageContext(
                prompt=prompt,
                math_plan=math_plan,
                storyboard=storyboard,
                scene_spec=scene_spec,
                review=review,
            ),
        )
        repaired = await self._structured_completion(
            schema_name="scene_spec",
            schema=load_schema(),
            system=(
                "Bạn là Scene Composer repair specialist. Trả về toàn bộ "
                "SceneSpec đã sửa theo schema. Giữ nguyên chủ đề và toán học từ "
                "MathPlan, sửa đúng mọi defect của visual review, tránh "
                "overlap/crop, dùng tọa độ và kích thước nhất quán. "
                + _SHAPE_VOCABULARY
                + " Mỗi action transform phải có đúng hai target_ids. "
                "Không giải thích ngoài JSON."
            ),
            user=(
                f"Yêu cầu:\n{prompt}\n\nMathPlan:\n"
                f"{json.dumps(math_plan, ensure_ascii=False, indent=2)}\n\n"
                "Storyboard:\n"
                f"{json.dumps(storyboard, ensure_ascii=False, indent=2)}\n\n"
                "SceneSpec hiện tại:\n"
                f"{json.dumps(scene_spec, ensure_ascii=False, indent=2)}\n\n"
                "Visual review:\n"
                f"{json.dumps(review, ensure_ascii=False, indent=2)}"
            ),
        )
        repaired = _drop_null_fields(repaired)
        _deduplicate_scene_objects(repaired)
        _normalize_derived_durations(repaired)
        _normalize_known_geometry(prompt, repaired)
        validate_scene_spec(repaired)
        return repaired
    async def _structured_completion(
        self,
        *,
        schema_name: str,
        schema: dict[str, Any],
        system: str,
        user: str | list[dict[str, Any]],
    ) -> dict[str, Any]:
        payload = {
            "model": self.config.config.storyboard_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": _strict_response_schema(schema),
                },
            },
        }
        data = await self._request("POST", "/chat/completions", json_body=payload)
        try:
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise TypeError("message.content rỗng")
            result = _drop_null_fields(json.loads(content))
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise LLMProviderError(
                f"Provider không trả {schema_name} JSON hợp lệ."
            ) from exc
        errors = sorted(
            Draft202012Validator(schema).iter_errors(result),
            key=lambda error: list(error.path),
        )
        if errors:
            location = ".".join(str(part) for part in errors[0].path) or "<root>"
            raise LLMProviderError(
                f"{schema_name} không đúng schema tại {location}: "
                f"{errors[0].message}"
            )
        return result
    async def test_connection(self) -> str:
        data = await self._request("GET", "/models")
        model_ids = _extract_model_ids(data)
        configured_model = self.config.config.storyboard_model
        if model_ids and configured_model not in model_ids:
            suggestions = _suggest_models(model_ids)
            suggestion_text = (
                f" Một số model khả dụng: {', '.join(suggestions)}."
                if suggestions
                else ""
            )
            raise LLMProviderError(
                "API key hợp lệ nhưng model "
                f"'{configured_model}' không tồn tại tại "
                f"{self.config.config.base_url}.{suggestion_text}"
            )
        return (
            "Kết nối thành công; API key và model "
            f"'{configured_model}' đều hợp lệ."
        )
    def supports_vision(self) -> bool:
        if self.config.config.provider == "deepseek":
            return False
        model = _model_for_stage(self.config, PREVIEW_REVIEW).casefold()
        if model.startswith("deepseek/"):
            return any(marker in model for marker in ("-vl", "_vl", "vision", "ocr"))
        return True
    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        api_key = self.config.api_key
        if not api_key:
            raise LLMProviderError("Cấu hình chưa có API key.")
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        url = f"{_openai_base_url(self.config)}{path}"
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    response = await client.request(
                        method,
                        url,
                        headers=headers,
                        json=json_body,
                    )
                    response.raise_for_status()
                    return response.json()
            except httpx.HTTPStatusError as exc:
                detail = exc.response.text[-1000:]
                if (
                    exc.response.status_code == 400
                    and "invalid model" in detail.lower()
                ):
                    raise LLMProviderError(
                        "Model "
                        f"'{self.config.config.storyboard_model}' không hợp lệ "
                        f"cho endpoint {self.config.config.base_url}. "
                        "Hãy vào Admin, chọn đúng model của provider rồi nhấn "
                        "Test trước khi tạo storyboard."
                    ) from exc
                raise LLMProviderError(
                    f"Provider trả HTTP {exc.response.status_code}: {detail}"
                ) from exc
            except httpx.TransportError as exc:
                if attempt == 0:
                    if self.event_callback:
                        detail = str(exc) or type(exc).__name__
                        self.event_callback(
                            f"Kết nối provider gián đoạn ({detail}); đang thử lại."
                        )
                    await asyncio.sleep(0.5)
                    continue
                detail = str(exc) or type(exc).__name__
                raise LLMProviderError(
                    f"Mất kết nối tới provider sau một lần thử lại: {detail}"
                ) from exc
            except ValueError as exc:
                raise LLMProviderError(
                    "Provider trả response không phải JSON hợp lệ."
                ) from exc
        raise LLMProviderError("Không thể gọi provider.")
class OpenRouterProvider(OpenAICompatibleProvider):
    async def test_connection(self) -> str:
        data = await self._request("GET", "/key")
        key_data = data.get("data", {})
        label = key_data.get("label")
        suffix = f" ({label})" if isinstance(label, str) and label else ""
        return f"OpenRouter đã xác thực API key thành công{suffix}."
class GeminiProvider(LegacyStageMethods):
    def __init__(
        self,
        config: LLMConfigSecret,
        *,
        timeout_seconds: float = 120,
    ) -> None:
        self.config = config
        self.timeout_seconds = timeout_seconds
    async def run_stage(self, stage: Stage, ctx: StageContext) -> dict[str, Any]:
        if stage.needs_vision:
            if stage.fallback is not None:
                return stage.fallback(ctx)
            raise LLMProviderError(f"Stage {stage.name} cần vision model.")
        schema = load_stage_schema(stage)
        user = stage.build_user(ctx)
        if not isinstance(user, str):
            user = json.dumps(user, ensure_ascii=False)
        result = await self._generate_json(
            schema=schema,
            system=stage.system,
            user=user,
            artifact=stage.name,
            stage=stage,
        )
        result = _drop_null_fields(result)
        if stage.postprocess is not None:
            for note in stage.postprocess(result, ctx):
                _ = note
        if stage.schema_file is None:
            try:
                validate_scene_spec(result)
            except SceneSpecValidationError:
                if stage.fallback is not None:
                    return stage.fallback(ctx)
                raise
        else:
            errors = sorted(Draft202012Validator(schema).iter_errors(result), key=lambda error: list(error.path))
            if errors:
                location = ".".join(str(part) for part in errors[0].path) or "<root>"
                if stage.fallback is not None:
                    return stage.fallback(ctx)
                raise LLMProviderError(f"Stage {stage.name} không đúng schema tại {location}: {errors[0].message}")
        return result
    async def create_math_plan(self, prompt: str) -> dict[str, Any]:
        return await self.run_stage(MATH_PLAN, StageContext(prompt=prompt))
        return await self._generate_json(
            schema=_load_artifact_schema("math-plan.schema.json"),
            system=_MATH_DIRECTOR_SYSTEM_PROMPT,
            user=prompt,
            artifact="MathPlan",
        )
    async def create_visual_storyboard(
        self,
        prompt: str,
        math_plan: dict[str, Any],
    ) -> dict[str, Any]:
        return await self.run_stage(
            VISUAL_STORYBOARD,
            StageContext(prompt=prompt, math_plan=math_plan),
        )
        return await self._generate_json(
            schema=_load_artifact_schema("visual-storyboard.schema.json"),
            system=_CINEMATOGRAPHER_SYSTEM_PROMPT,
            user=(
                f"Yêu cầu:\n{prompt}\n\nMathPlan:\n"
                f"{json.dumps(math_plan, ensure_ascii=False, indent=2)}"
            ),
            artifact="VisualStoryboard",
        )
    async def create_scene_spec(
        self,
        prompt: str,
        math_plan: dict[str, Any] | None = None,
        storyboard: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self.run_stage(
            SCENE_SPEC,
            StageContext(prompt=prompt, math_plan=math_plan, storyboard=storyboard),
        )
        scene_spec = await self._generate_json(
            schema=load_schema(),
            system=_SCENE_COMPOSER_SYSTEM_PROMPT,
            user=(
                prompt
                + _planning_context(math_plan, storyboard)
                + _domain_hints(prompt)
            ),
            artifact="SceneSpec",
        )
        _deduplicate_scene_objects(scene_spec)
        _normalize_derived_durations(scene_spec)
        _normalize_known_geometry(prompt, scene_spec)
        validate_scene_spec(scene_spec)
        return scene_spec
    async def _generate_json(
        self,
        *,
        schema: dict[str, Any],
        system: str,
        user: str,
        artifact: str,
        stage: Stage = VISUAL_STORYBOARD,
    ) -> dict[str, Any]:
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": self._gemini_schema(schema),
            },
        }
        data = await self._request(
            "POST",
            self._model_path(":generateContent", stage),
            payload,
        )
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise LLMProviderError(
                f"Gemini không trả về {artifact} JSON hợp lệ."
            ) from exc
    async def review_preview(
        self,
        prompt: str,
        math_plan: dict[str, Any],
        storyboard: dict[str, Any],
        scene_spec: dict[str, Any],
        preview_path: Path,
    ) -> dict[str, Any]:
        return await self.run_stage(
            PREVIEW_REVIEW,
            StageContext(
                prompt=prompt,
                math_plan=math_plan,
                storyboard=storyboard,
                scene_spec=scene_spec,
                image_path=preview_path,
            ),
        )
        return _skipped_preview_review(
            "Visual review chưa được bật cho Gemini adapter."
        )
    async def repair_scene_spec_from_review(
        self,
        prompt: str,
        math_plan: dict[str, Any],
        storyboard: dict[str, Any],
        scene_spec: dict[str, Any],
        review: dict[str, Any],
    ) -> dict[str, Any]:
        return await self.run_stage(
            SCENE_SPEC_REPAIR,
            StageContext(
                prompt=prompt,
                math_plan=math_plan,
                storyboard=storyboard,
                scene_spec=scene_spec,
                review=review,
            ),
        )
        return scene_spec
    async def test_connection(self) -> str:
        await self._request("GET", self._model_path(), None)
        return "Kết nối Gemini thành công và API key được chấp nhận."
    def supports_vision(self) -> bool:
        return False
    def _model_path(self, suffix: str = "", stage: Stage | None = None) -> str:
        model = quote(_model_for_stage(self.config, stage or VISUAL_STORYBOARD), safe="-._/")
        if model.startswith("models/"):
            model = model.removeprefix("models/")
        return f"/models/{model}{suffix}"
    async def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None,
    ) -> dict[str, Any]:
        if not self.config.api_key:
            raise LLMProviderError("Cấu hình chưa có API key.")
        url = f"{self.config.config.base_url.rstrip('/')}{path}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.request(
                    method,
                    url,
                    headers={"x-goog-api-key": self.config.api_key},
                    json=payload,
                )
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[-1000:]
            raise LLMProviderError(
                f"Gemini trả HTTP {exc.response.status_code}: {detail}"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMProviderError(f"Không thể gọi Gemini: {exc}") from exc
    @classmethod
    def _gemini_schema(cls, schema: dict[str, Any]) -> dict[str, Any]:
        result = copy.deepcopy(schema)
        for key in ("$schema", "$id", "title", "description"):
            result.pop(key, None)
        return result
class SceneSpecProviderFactory:
    def __init__(self, example_path: str | Path) -> None:
        self.example_path = Path(example_path)
    def create(
        self,
        config: LLMConfigSecret,
        event_callback: Callable[[str], None] | None = None,
    ) -> SceneSpecProvider:
        provider = config.config.provider
        if provider == "demo":
            return DemoProvider(self.example_path)
        if provider == "openrouter":
            return OpenRouterProvider(config, event_callback=event_callback)
        if provider in {"groq", "novita", "deepseek", "openai_compatible"}:
            return OpenAICompatibleProvider(config, event_callback=event_callback)
        if provider == "gemini":
            return GeminiProvider(config)
        raise LLMProviderError(f"Provider chưa được hỗ trợ: {provider}")
def _load_artifact_schema(filename: str) -> dict[str, Any]:
    try:
        value = json.loads((files("ai_manim_studio") / "schemas" / filename).read_text("utf-8"))
    except (OSError, FileNotFoundError, json.JSONDecodeError) as exc:
        raise LLMProviderError(f"Không thể đọc artifact schema: {filename}") from exc
    if not isinstance(value, dict):
        raise LLMProviderError(f"Artifact schema không hợp lệ: {filename}")
    return value
