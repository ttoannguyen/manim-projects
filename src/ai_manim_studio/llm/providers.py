"""SceneSpec generation through configured LLM providers."""

from __future__ import annotations

import asyncio
import base64
import copy
import json
import re
from pathlib import Path
from typing import Any, Callable, Protocol
from urllib.parse import quote

import httpx
from jsonschema import Draft202012Validator

from ai_manim_studio.config_store import LLMConfigSecret
from ai_manim_studio.domain.scene_spec import (
    CANONICAL_SHAPES,
    SceneSpecValidationError,
    ShapeName,
    detect_shape_in_text,
    load_schema,
    normalize_shape_name,
    validate_scene_spec,
)


_SHAPE_VOCABULARY = (
    "Với object type=shape, content phải là một trong: "
    + ", ".join(CANONICAL_SHAPES)
    + ". Dùng style.sides cho regular_polygon và star; style.radius cùng "
    "style.inner_radius cho annulus và star; style.start_angle và style.angle "
    "(đơn vị độ) cho arc; style.points cho polygon (từ 3 đỉnh trở lên) và line "
    "(đúng 2 điểm). Mỗi điểm trong style.points là [x, y], ví dụ "
    "[[-2,-1],[2,-1],[0,2]] là tam giác ba đỉnh. polygon khép kín, polyline để "
    "hở. zigzag và wave chỉ cần hai đầu trong style.points cùng style.sides (số "
    "chu kỳ) và style.width (bề rộng); phần dao động được dựng tự động — dùng "
    "zigzag cho lò xo, răng cưa, tia sét và wave cho sóng, tín hiệu, dây rung. "
    "Object type=arrow cũng nhận style.points gồm hai điểm để chỉ đúng hướng, "
    "dùng nó cho vector lực, liên kết hóa học có hướng hay mũi tên phản ứng. "
    "Object type=plot vẽ đồ thị hàm số: content là biểu thức theo x (ví dụ "
    "'sin(x)', 'x**2 - 3'), và phải có một object type=axes khai báo trước nó "
    "trong cùng scene với style.x_range và style.y_range. Chọn y_range đủ rộng "
    "để chứa giá trị hàm trên toàn x_range, vì phần vượt khung sẽ bị cắt phẳng. "
    "QUAN TRỌNG: mọi hình không có tên riêng trong danh sách đều vẽ được bằng "
    "polygon hoặc polyline kèm style.points — vòng benzen, mạch điện, sơ đồ "
    "khối, phân tử, mặt phẳng nghiêng đều dựng được theo cách đó. Không bao giờ "
    "được thay hình người dùng yêu cầu bằng một hình khác chỉ vì nó không có "
    "tên riêng."
)

_MOTION_VOCABULARY = (
    "Chuyển động: action move nhận parameters.direction kèm "
    "parameters.distance, hoặc parameters.dx/dy để dịch tự do. Dùng action "
    "oscillate với parameters.cycles cho mọi chuyển động tuần hoàn như dao "
    "động, lắc, rung hay sóng; nó tự đưa vật về đúng vị trí ban đầu sau mỗi "
    "chu kỳ. Đừng mô phỏng dao động bằng nhiều action move nối tiếp. Thêm "
    "parameters.angle (độ) kèm parameters.pivot để quay thay vì tịnh tiến — đó "
    "là cách dựng con lắc đơn, kim đồng hồ hay vector quay."
)

_MATH_DIRECTOR_SYSTEM_PROMPT = (
    "Bạn là Math Director cho video giáo dục Manim. Phân tích đúng toán học "
    "trước khi nghĩ đến animation. Nêu mục tiêu học tập, các sự thật bắt buộc, "
    "công thức LaTeX chính xác, cách chứng minh trực quan và ngộ nhận cần "
    "tránh. Bám sát đúng yêu cầu của người dùng: nếu họ chỉ muốn dựng một hình "
    "thì để formulas rỗng và mô tả cách dựng hình đó, tuyệt đối không thay bằng "
    "một chủ đề hay định lý khác. Trả đúng JSON theo schema."
)

_CINEMATOGRAPHER_SYSTEM_PROMPT = (
    "Bạn là Cinematographer cho video toán Manim. Chuyển MathPlan thành 2-8 "
    "beat có mục tiêu rõ, bố cục cụ thể, ít chữ, chuyển cảnh có lý do và "
    "acceptance checks quan sát được. Khi yêu cầu là chứng minh, ưu tiên biến "
    "đổi hình học thay vì chỉ đặt hình cạnh nhau; khi yêu cầu chỉ là dựng một "
    "hình, hãy dựng đúng hình đó cho rõ và đẹp thay vì bịa thêm một chứng minh. "
    "Mỗi beat tối đa hai text/formula đồng thời."
)

_SCENE_COMPOSER_SYSTEM_PROMPT = (
    "Bạn là Scene Composer cho Manim. Trả về đúng một SceneSpec JSON theo "
    "schema. Chỉ dùng object/action có trong schema, giữ bố cục rõ ràng và "
    "tổng duration chính xác. Mỗi target_id phải khớp chính xác một object id "
    "đã khai báo trong scene hiện tại hoặc scene trước; không tự đổi tên id. "
    + _SHAPE_VOCABULARY
    + " "
    + _MOTION_VOCABULARY
    + " Luôn đặt x/y và kích thước cho từng object để chúng không chồng lên "
    "nhau; dùng rotation_degrees khi cần. Text/latex phải tương phản với "
    "background_color. Bố cục và toàn bộ kích thước object phải nằm trong "
    "khung x=[-7,7], y=[-4,4]. Chỉ dựng đúng nội dung người dùng yêu cầu: "
    "không đổi chủ đề, không thêm công thức hay hình minh họa không liên quan."
)


# Two fast non-strict attempts, then strict as the guaranteed-shape fallback.
_SCENE_SPEC_ATTEMPTS: tuple[bool, ...] = (False, False, True)

_OBJECT_TYPES = ("text", "latex", "shape", "axes", "arrow", "plot")


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider is unavailable or returns invalid data."""


class SceneSpecProvider(Protocol):
    async def create_math_plan(self, prompt: str) -> dict[str, Any]: ...

    async def create_visual_storyboard(
        self,
        prompt: str,
        math_plan: dict[str, Any],
    ) -> dict[str, Any]: ...

    async def create_scene_spec(
        self,
        prompt: str,
        math_plan: dict[str, Any] | None = None,
        storyboard: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...

    async def review_preview(
        self,
        prompt: str,
        math_plan: dict[str, Any],
        storyboard: dict[str, Any],
        scene_spec: dict[str, Any],
        preview_path: Path,
    ) -> dict[str, Any]: ...

    async def repair_scene_spec_from_review(
        self,
        prompt: str,
        math_plan: dict[str, Any],
        storyboard: dict[str, Any],
        scene_spec: dict[str, Any],
        review: dict[str, Any],
    ) -> dict[str, Any]: ...

    async def test_connection(self) -> str: ...

    def supports_vision(self) -> bool: ...


class DemoProvider:
    """Deterministic provider for exercising the UI without credentials."""

    def __init__(self, example_path: Path) -> None:
        self.example_path = example_path

    async def create_math_plan(self, prompt: str) -> dict[str, Any]:
        return _fallback_math_plan(prompt)

    async def create_visual_storyboard(
        self,
        prompt: str,
        math_plan: dict[str, Any],
    ) -> dict[str, Any]:
        return _fallback_storyboard(prompt, math_plan)

    async def create_scene_spec(
        self,
        prompt: str,
        math_plan: dict[str, Any] | None = None,
        storyboard: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        shape = detect_shape_in_text(prompt)
        scene_spec = (
            _single_shape_scene_spec(prompt, shape)
            if shape is not None
            else json.loads(self.example_path.read_text(encoding="utf-8"))
        )
        scene_spec["title"] = prompt.strip()[:200]
        validate_scene_spec(scene_spec)
        return scene_spec

    async def review_preview(
        self,
        prompt: str,
        math_plan: dict[str, Any],
        storyboard: dict[str, Any],
        scene_spec: dict[str, Any],
        preview_path: Path,
    ) -> dict[str, Any]:
        return _skipped_preview_review("Demo provider không có vision model.")

    async def repair_scene_spec_from_review(
        self,
        prompt: str,
        math_plan: dict[str, Any],
        storyboard: dict[str, Any],
        scene_spec: dict[str, Any],
        review: dict[str, Any],
    ) -> dict[str, Any]:
        return scene_spec

    async def test_connection(self) -> str:
        return "Demo provider hoạt động; không gọi API bên ngoài."

    def supports_vision(self) -> bool:
        return False


class OpenAICompatibleProvider:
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

    async def create_math_plan(self, prompt: str) -> dict[str, Any]:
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

        # Strict Structured Outputs requires every optional property to be
        # present, so the model spends most of its output writing nulls for a
        # SceneSpec whose style block is largely optional. Measured on this
        # schema that is roughly double the tokens and five times the latency,
        # so the fast non-strict attempts come first and strict is the
        # guaranteed-shape fallback.
        for attempt, strict in enumerate(_SCENE_SPEC_ATTEMPTS):
            payload = {
                "model": self.config.config.storyboard_model,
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
        # Model capability is not discoverable from an OpenAI-compatible
        # endpoint, so stay optimistic: a text-only model simply errors and the
        # caller degrades to a skipped review.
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
        headers = {"Authorization": f"Bearer {api_key}"}
        url = f"{self.config.config.base_url.rstrip('/')}{path}"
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
    """OpenRouter adapter with an authenticated, zero-token connection test."""

    async def test_connection(self) -> str:
        data = await self._request("GET", "/key")
        key_data = data.get("data", {})
        label = key_data.get("label")
        suffix = f" ({label})" if isinstance(label, str) and label else ""
        return f"OpenRouter đã xác thực API key thành công{suffix}."


class GeminiProvider:
    def __init__(
        self,
        config: LLMConfigSecret,
        *,
        timeout_seconds: float = 120,
    ) -> None:
        self.config = config
        self.timeout_seconds = timeout_seconds

    async def create_math_plan(self, prompt: str) -> dict[str, Any]:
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
            self._model_path(":generateContent"),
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
        return scene_spec

    async def test_connection(self) -> str:
        await self._request("GET", self._model_path(), None)
        return "Kết nối Gemini thành công và API key được chấp nhận."

    def supports_vision(self) -> bool:
        return False

    def _model_path(self, suffix: str = "") -> str:
        model = quote(self.config.config.storyboard_model, safe="-._/")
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
        """Remove JSON Schema metadata unsupported by Gemini responseSchema."""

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
        if provider in {"groq", "novita", "openai_compatible"}:
            return OpenAICompatibleProvider(config, event_callback=event_callback)
        if provider == "gemini":
            return GeminiProvider(config)
        raise LLMProviderError(f"Provider chưa được hỗ trợ: {provider}")


def _load_artifact_schema(filename: str) -> dict[str, Any]:
    path = Path(__file__).resolve().parents[3] / "schemas" / filename
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LLMProviderError(f"Không thể đọc artifact schema: {filename}") from exc
    if not isinstance(value, dict):
        raise LLMProviderError(f"Artifact schema không hợp lệ: {filename}")
    return value


def _single_shape_scene_spec(prompt: str, shape: ShapeName) -> dict[str, Any]:
    """Build a minimal, always-valid SceneSpec that draws one named shape.

    This keeps the credential-free demo path honest: it draws what was asked
    for instead of replaying an unrelated example.
    """

    style: dict[str, Any] = {"color": "#7FDBFF", "x": 0, "y": 0.4}
    if shape.name in {"square"}:
        style["side_length"] = 3
    elif shape.name in {"rectangle", "ellipse"}:
        style.update({"width": 4, "height": 2.5})
    elif shape.name == "annulus":
        style.update({"radius": 2, "inner_radius": 1})
    elif shape.name == "star":
        style.update({"radius": 2, "inner_radius": 0.9})
    elif shape.name == "arc":
        style.update({"radius": 2, "start_angle": 0, "angle": 180})
    elif shape.name == "line":
        style["points"] = [[-3, -1], [3, 1]]
    elif shape.name == "polygon":
        style["points"] = [[-2.5, -1.5], [2.5, -1.5], [1.5, 1.5], [-1.5, 1.5]]
    elif shape.name == "dot":
        style["radius"] = 0.12
    else:
        style["radius"] = 2
    if shape.sides is not None:
        style["sides"] = shape.sides

    return {
        "schema_version": "1.0",
        "title": prompt.strip()[:200] or shape.name,
        "language": "vi",
        "aspect_ratio": "16:9",
        "duration_seconds": 5,
        "theme": {
            "background_color": "#101820",
            "primary_color": "#7FDBFF",
            "secondary_color": "#FFD166",
            "text_color": "#FFFFFF",
        },
        "scenes": [
            {
                "id": "draw_shape",
                "description": f"Dựng {shape.name} theo yêu cầu.",
                "duration_seconds": 5,
                "objects": [
                    {
                        "id": "main_shape",
                        "type": "shape",
                        "content": shape.name,
                        "style": style,
                    },
                    {
                        "id": "shape_label",
                        "type": "text",
                        "content": prompt.strip()[:80] or shape.name,
                        "style": {"font_size": 32, "x": 0, "y": -3},
                    },
                ],
                "actions": [
                    {
                        "type": "create",
                        "target_ids": ["main_shape"],
                        "duration_seconds": 2,
                    },
                    {
                        "type": "write",
                        "target_ids": ["shape_label"],
                        "duration_seconds": 1.5,
                    },
                    {
                        "type": "wait",
                        "target_ids": [],
                        "duration_seconds": 1.5,
                    },
                ],
            }
        ],
    }


def _normalize_object_types(scene_spec: Any) -> list[str]:
    """Move a shape name written into ``type`` back where it belongs.

    Without strict enum enforcement the model reliably writes
    ``{"type": "rectangle", "content": "rectangle"}`` instead of
    ``{"type": "shape", "content": "rectangle"}``. The intent is unambiguous, so
    repair it here rather than spending a round trip asking the model to.
    """

    if not isinstance(scene_spec, dict):
        return []
    changes: list[str] = []
    for scene in scene_spec.get("scenes", []):
        if not isinstance(scene, dict):
            continue
        for scene_object in scene.get("objects", []):
            if not isinstance(scene_object, dict):
                continue
            declared = scene_object.get("type")
            if not isinstance(declared, str) or declared in _OBJECT_TYPES:
                continue
            if normalize_shape_name(declared) is None:
                continue
            content = scene_object.get("content")
            if not isinstance(content, str) or not content.strip():
                scene_object["content"] = declared
            scene_object["type"] = "shape"
            changes.append(f"{scene_object.get('id', '?')}={declared}")
    return changes


def _normalize_action_types(scene_spec: Any) -> list[str]:
    """Map the verbs the model reaches for onto the action enum.

    Observed from the live model: ``draw`` instead of ``create``. The intent is
    unambiguous for each of these, so translate rather than spend a repair.
    """

    synonyms = {
        "draw": "create",
        "show": "create",
        "sketch": "create",
        "appear": "fade_in",
        "disappear": "fade_out",
        "hide": "fade_out",
        "remove": "fade_out",
        "emphasize": "highlight",
        "indicate": "highlight",
        "focus": "highlight",
        "shift": "move",
        "translate": "move",
        "rotate": "move",
        "morph": "transform",
        "pause": "wait",
    }
    if not isinstance(scene_spec, dict):
        return []
    changes: list[str] = []
    for scene in scene_spec.get("scenes", []):
        if not isinstance(scene, dict):
            continue
        for action in scene.get("actions", []):
            if not isinstance(action, dict):
                continue
            declared = action.get("type")
            if not isinstance(declared, str):
                continue
            replacement = synonyms.get(declared.strip().lower())
            if replacement is not None:
                action["type"] = replacement
                changes.append(f"{declared}→{replacement}")
    return changes


def _normalize_ids(scene_spec: Any) -> list[str]:
    """Force every id to the schema's lowercase pattern, references included.

    The model routinely answers with ``Oxy`` or ``angleArrow1``. Renaming has to
    happen everywhere at once or the spec stops referring to itself, so object
    ids and action target_ids are rewritten through one shared mapping.
    """

    if not isinstance(scene_spec, dict):
        return []

    def slugify(value: str) -> str:
        folded = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", value)
        slug = re.sub(r"[^a-z0-9]+", "_", folded.lower()).strip("_")[:64]
        if not slug:
            return "obj"
        return slug if slug[0].isalpha() else f"o_{slug}"[:64]

    valid = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
    mapping: dict[str, str] = {}
    taken: set[str] = set()
    for scene in scene_spec.get("scenes", []):
        if not isinstance(scene, dict):
            continue
        for scene_object in scene.get("objects", []):
            if not isinstance(scene_object, dict):
                continue
            original = scene_object.get("id")
            if not isinstance(original, str) or original in mapping:
                continue
            if valid.fullmatch(original):
                mapping[original] = original
                taken.add(original)
                continue
            candidate = slugify(original)
            suffix = 2
            while candidate in taken:
                candidate = f"{slugify(original)}_{suffix}"[:64]
                suffix += 1
            mapping[original] = candidate
            taken.add(candidate)

    changes = [
        f"{old}→{new}" for old, new in mapping.items() if old != new
    ]
    if not changes:
        return []

    for scene in scene_spec.get("scenes", []):
        if not isinstance(scene, dict):
            continue
        for scene_object in scene.get("objects", []):
            if isinstance(scene_object, dict):
                scene_object["id"] = mapping.get(
                    scene_object.get("id"),
                    scene_object.get("id"),
                )
        for action in scene.get("actions", []):
            if not isinstance(action, dict):
                continue
            targets = action.get("target_ids")
            if isinstance(targets, list):
                action["target_ids"] = [
                    mapping.get(target, target) for target in targets
                ]
    return changes


def _normalize_point_arrays(scene_spec: Any) -> list[str]:
    """Regroup a flat coordinate list back into [x, y] pairs.

    Left to itself the model writes ``[0, 3, 0, 1]`` rather than
    ``[[0, 3], [0, 1]]``. The reading is unambiguous for an even-length list of
    numbers, so fix it here instead of burning a repair round trip.
    """

    changes: list[str] = []

    def is_coordinate(value: Any) -> bool:
        return (
            isinstance(value, list)
            and len(value) >= 2
            and all(isinstance(number, (int, float)) for number in value[:2])
        )

    def to_pairs(values: Any) -> list[list[float]] | None:
        """Return clean [x, y] pairs, or None when the intent is ambiguous."""

        if not isinstance(values, list) or len(values) < 2:
            return None
        if all(is_coordinate(value) for value in values):
            # Manim-style [x, y, z] triples: keep the plane, drop the z.
            trimmed = [[value[0], value[1]] for value in values]
            return None if trimmed == values else trimmed

        pairs: list[list[float]] = []
        pending: list[float] = []
        for value in values:
            if isinstance(value, (int, float)):
                pending.append(value)
                if len(pending) == 2:
                    pairs.append(pending)
                    pending = []
            elif is_coordinate(value) and not pending:
                pairs.append([value[0], value[1]])
            else:
                return None
        # A trailing half-coordinate means we cannot tell what was meant.
        return None if pending or not pairs else pairs

    def regroup(container: dict[str, Any], key: str, label: str) -> None:
        pairs = to_pairs(container.get(key))
        if pairs is None:
            return
        container[key] = pairs
        changes.append(label)

    if not isinstance(scene_spec, dict):
        return []
    for scene in scene_spec.get("scenes", []):
        if not isinstance(scene, dict):
            continue
        for scene_object in scene.get("objects", []):
            if isinstance(scene_object, dict) and isinstance(
                scene_object.get("style"), dict
            ):
                regroup(
                    scene_object["style"],
                    "points",
                    str(scene_object.get("id", "?")),
                )
        for action in scene.get("actions", []):
            if isinstance(action, dict) and isinstance(
                action.get("parameters"), dict
            ):
                regroup(action["parameters"], "pivot", "pivot")
    return changes


def _planning_context(
    math_plan: dict[str, Any] | None,
    storyboard: dict[str, Any] | None,
) -> str:
    """Serialize the upstream planning artifacts for the composer turn."""

    context = ""
    if math_plan is not None:
        context += (
            "\n\nMATH PLAN:\n"
            + json.dumps(math_plan, ensure_ascii=False, indent=2)
        )
    if storyboard is not None:
        context += (
            "\n\nVISUAL STORYBOARD:\n"
            + json.dumps(storyboard, ensure_ascii=False, indent=2)
        )
    return context


def _domain_hints(prompt: str) -> str:
    """Return layout hints only for topics whose geometry is easy to get wrong.

    Domain knowledge has to stay conditional and live in the user turn. An
    unconditional hint in the system prompt drags every unrelated request toward
    whatever example it describes, and it also breaks prefix caching.
    """

    normalized = prompt.casefold()
    hints: list[str] = []
    if "pythagoras" in normalized or "py-ta-go" in normalized:
        hints.append(
            "Với minh họa Pythagoras, ưu tiên tam giác 3-4-5: right_triangle "
            "width=4, height=3; square_a side_length=3, square_b=4, "
            "square_c=5; đặt ba hình vuông sát đúng ba cạnh và kết thúc bằng "
            "latex a^2 + b^2 = c^2."
        )
    if not hints:
        return ""
    return "\n\nGỢI Ý BỐ CỤC:\n" + "\n".join(hints)


def _fallback_math_plan(prompt: str) -> dict[str, Any]:
    return {
        "title": prompt.strip()[:200] or "Manim explainer",
        "language": "vi",
        "learning_objective": "Giải thích trực quan và chính xác yêu cầu của người học.",
        "key_facts": ["Giữ quan hệ toán học nhất quán trong mọi khung hình."],
        "formulas": [],
        "visual_proof": "Dựng các đối tượng theo thứ tự đúng như người dùng yêu cầu.",
        "misconceptions": [],
    }


def _fallback_storyboard(
    prompt: str,
    math_plan: dict[str, Any],
) -> dict[str, Any]:
    return {
        "title": math_plan.get("title", prompt.strip()[:200]),
        "visual_direction": "Bố cục tối giản, tương phản cao, từng ý xuất hiện tuần tự.",
        "beats": [
            {
                "id": "setup",
                "goal": "Giới thiệu mô hình trực quan.",
                "duration_seconds": 5,
                "composition": "Đối tượng chính ở bên trái, nhãn đặt sát đối tượng.",
                "visible_objects": ["main_diagram"],
                "transition": "Create",
            },
            {
                "id": "conclusion",
                "goal": "Kết luận bằng công thức chính.",
                "duration_seconds": 5,
                "composition": "Công thức lớn, rõ ở vùng trống bên phải.",
                "visible_objects": ["main_formula"],
                "transition": "Write",
            },
        ],
        "acceptance_checks": [
            "Không có object bị cắt khỏi khung.",
            "Không có chữ chồng lên chữ.",
            "Công thức kết luận đọc được.",
        ],
    }


def _skipped_preview_review(reason: str) -> dict[str, Any]:
    return {
        "status": "approved",
        "score": 0,
        "defects": [],
        "strengths": [],
        "repair_instructions": [reason],
        "skipped": True,
    }


def _extract_model_ids(data: dict[str, Any]) -> list[str]:
    """Return model IDs from the common OpenAI-compatible models response."""

    models = data.get("data")
    if not isinstance(models, list):
        return []
    return sorted(
        {
            model_id
            for item in models
            if isinstance(item, dict)
            and isinstance((model_id := item.get("id")), str)
            and model_id
        }
    )


def _suggest_models(model_ids: list[str], *, limit: int = 8) -> list[str]:
    """Prefer general text/chat models when explaining a bad model choice."""

    preferred_markers = (
        "gpt-5",
        "gpt-4.1",
        "gpt-4o",
        "llama",
        "qwen",
        "mistral",
        "nemotron",
    )
    preferred = [
        model_id
        for model_id in model_ids
        if any(marker in model_id.lower() for marker in preferred_markers)
        and not any(
            excluded in model_id.lower()
            for excluded in ("audio", "realtime", "search", "transcribe", "tts")
        )
    ]
    return (preferred or model_ids)[:limit]


def _strict_response_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Adapt optional JSON Schema properties to strict-output requirements.

    Strict OpenAI-compatible providers require every property to appear in
    ``required``. Canonically optional fields become nullable in the provider
    schema, then null-valued fields are removed before canonical validation.
    Keywords outside the Structured Outputs subset are omitted only from the
    provider schema; the canonical validator still enforces them afterward.
    """

    result = copy.deepcopy(schema)
    unsupported_keywords = {
        "minProperties",
        "maxProperties",
        "patternProperties",
        "propertyNames",
        "unevaluatedProperties",
        "dependentRequired",
        "dependentSchemas",
    }

    def visit(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                visit(item)
            return
        if not isinstance(node, dict):
            return

        for keyword in unsupported_keywords:
            node.pop(keyword, None)

        if "type" not in node:
            if "const" in node:
                inferred_type = _json_schema_type(node["const"])
                if inferred_type is not None:
                    node["type"] = inferred_type
            elif isinstance(node.get("enum"), list) and node["enum"]:
                inferred_types = {
                    inferred
                    for value in node["enum"]
                    if (inferred := _json_schema_type(value)) is not None
                }
                if len(inferred_types) == 1:
                    node["type"] = inferred_types.pop()

        properties = node.get("properties")
        if isinstance(properties, dict):
            originally_required = set(node.get("required", []))
            node["required"] = list(properties)
            node["additionalProperties"] = False
            for name, property_schema in list(properties.items()):
                if name not in originally_required:
                    properties[name] = _make_nullable(property_schema)
                visit(properties[name])

        for key, value in node.items():
            if key != "properties":
                visit(value)

    visit(result)
    return result


def _json_schema_type(value: Any) -> str | None:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return None


def _make_nullable(schema: Any) -> Any:
    """Let a canonically optional property also be null in the provider schema.

    Scalars and objects take the compact ``["number", "null"]`` union, but an
    array must be wrapped in ``anyOf``: strict Structured Outputs rejects
    ``{"type": ["array", "null"]}`` with a bare "Invalid schema for
    response_format", giving no hint about which property is at fault.
    """

    if not isinstance(schema, dict):
        return schema
    result = copy.deepcopy(schema)
    value_type = result.get("type")
    declared_types = (
        [value_type]
        if isinstance(value_type, str)
        else value_type
        if isinstance(value_type, list)
        else []
    )
    if "null" in declared_types:
        return result
    if "array" in declared_types:
        return {"anyOf": [result, {"type": "null"}]}
    if isinstance(value_type, str):
        result["type"] = [value_type, "null"]
        if isinstance(result.get("enum"), list) and None not in result["enum"]:
            result["enum"].append(None)
        return result
    if isinstance(value_type, list):
        result["type"] = [*value_type, "null"]
        return result
    return {"anyOf": [result, {"type": "null"}]}


def _drop_null_fields(value: Any) -> Any:
    """Remove provider-only null placeholders for canonically optional fields."""

    if isinstance(value, dict):
        return {
            key: _drop_null_fields(item)
            for key, item in value.items()
            if item is not None
        }
    if isinstance(value, list):
        return [_drop_null_fields(item) for item in value]
    return value


def _normalize_derived_durations(scene_spec: Any) -> list[str]:
    """Recompute aggregate durations from their action-level source of truth."""

    if not isinstance(scene_spec, dict):
        return []
    scenes = scene_spec.get("scenes")
    if not isinstance(scenes, list):
        return []

    changes: list[str] = []
    total_duration = 0.0
    derived_scene_count = 0
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        actions = scene.get("actions")
        if not isinstance(actions, list):
            continue
        durations = [
            action.get("duration_seconds")
            for action in actions
            if isinstance(action, dict)
        ]
        if not durations or not all(
            isinstance(duration, (int, float)) and not isinstance(duration, bool)
            for duration in durations
        ):
            continue
        derived = sum(float(duration) for duration in durations)
        normalized = int(derived) if derived.is_integer() else derived
        if scene.get("duration_seconds") != normalized:
            changes.append(
                f"{scene.get('id', '<unknown>')}="
                f"{scene.get('duration_seconds')}→{normalized}"
            )
            scene["duration_seconds"] = normalized
        total_duration += derived
        derived_scene_count += 1

    if not scenes or derived_scene_count != len(scenes):
        return changes
    normalized_total = (
        int(total_duration) if total_duration.is_integer() else total_duration
    )
    if scene_spec.get("duration_seconds") != normalized_total:
        changes.append(
            "total="
            f"{scene_spec.get('duration_seconds')}→{normalized_total}"
        )
        scene_spec["duration_seconds"] = normalized_total
    return changes


def _normalize_known_geometry(
    prompt: str,
    scene_spec: dict[str, Any],
) -> list[str]:
    """Apply deterministic constraints where approximate LLM layout is unsafe."""

    normalized_prompt = prompt.casefold()
    if "pythagoras" not in normalized_prompt and "py-ta-go" not in normalized_prompt:
        return []

    objects = [
        scene_object
        for scene in scene_spec.get("scenes", [])
        for scene_object in scene.get("objects", [])
    ]
    triangle = next(
        (
            scene_object
            for scene_object in objects
            if scene_object.get("type") == "shape"
            and str(scene_object.get("content", "")).casefold().replace("-", "_")
            in {"right_triangle", "righttriangle", "polygon"}
        ),
        None,
    )
    squares: dict[int, dict[str, Any]] = {}
    for scene_object in objects:
        if (
            scene_object.get("type") == "shape"
            and str(scene_object.get("content", "")).casefold() == "square"
        ):
            side_length = scene_object.get("style", {}).get("side_length")
            if isinstance(side_length, (int, float)):
                rounded = round(float(side_length))
                if rounded in {3, 4, 5} and abs(float(side_length) - rounded) < 0.1:
                    squares[rounded] = scene_object

    if triangle is None or set(squares) != {3, 4, 5}:
        return []

    center_x, center_y, scale = -0.75, -0.3, 0.62
    triangle["content"] = "right_triangle"
    triangle["style"].update(
        {
            "width": 4,
            "height": 3,
            "x": center_x,
            "y": center_y,
            "scale": scale,
            "rotation_degrees": 0,
        }
    )
    square_layout = {
        3: (center_x - 3.5 * scale, center_y, 0),
        4: (center_x, center_y - 3.5 * scale, 0),
        5: (
            center_x + 1.5 * scale,
            center_y + 2 * scale,
            -36.87,
        ),
    }
    for side_length, (x, y, rotation) in square_layout.items():
        squares[side_length]["style"].update(
            {
                "side_length": side_length,
                "x": round(x, 3),
                "y": round(y, 3),
                "scale": scale,
                "rotation_degrees": rotation,
                "opacity": 1,
            }
        )

    text_color = scene_spec.get("theme", {}).get("text_color", "#111111")

    def latex_object(
        object_id: str,
        content: str,
        x: float,
        y: float,
        font_size: int,
    ) -> dict[str, Any]:
        return {
            "id": object_id,
            "type": "latex",
            "content": content,
            "style": {
                "color": text_color,
                "font_size": font_size,
                "x": x,
                "y": y,
                "opacity": 1,
            },
        }

    half_width = 4 * scale / 2
    half_height = 3 * scale / 2
    labels = [
        # Keep side labels just inside the triangle. In particular the
        # hypotenuse label must be offset toward the right-angle vertex,
        # otherwise it visually belongs to the square of area 25.
        latex_object(
            "side_3_label",
            "3",
            center_x - half_width + 0.22,
            center_y,
            30,
        ),
        latex_object(
            "side_4_label",
            "4",
            center_x,
            center_y - half_height + 0.2,
            30,
        ),
        latex_object(
            "side_5_label",
            "5",
            center_x - 0.8 * 0.28,
            center_y - 0.6 * 0.28,
            30,
        ),
    ]
    area_labels = {
        3: latex_object(
            "area_9",
            "3^2=9",
            square_layout[3][0],
            square_layout[3][1],
            34,
        ),
        4: latex_object(
            "area_16",
            "4^2=16",
            square_layout[4][0],
            square_layout[4][1],
            34,
        ),
        5: latex_object(
            "area_25",
            "5^2=25",
            square_layout[5][0],
            square_layout[5][1],
            34,
        ),
    }
    conclusion = latex_object(
        "pythagoras_conclusion",
        "3^2+4^2=9+16=25=5^2",
        3.55,
        -2.7,
        38,
    )

    # Rebuild the beat list around the constrained geometry. LLM-generated
    # pseudo-pieces often have the right total area but cannot tile the
    # hypotenuse square, so presenting the exact 9 + 16 = 25 area invariant is
    # both mathematically honest and visually deterministic.
    beat_objects = [
        [triangle, *labels],
        [squares[3], area_labels[3]],
        [squares[4], area_labels[4]],
        [squares[5], area_labels[5]],
        [conclusion],
    ]
    beat_durations = [3, 3, 3, 3, 4]
    scene_spec["scenes"] = [
        {
            "id": f"pythagoras_area_{index}",
            "description": description,
            "duration_seconds": duration,
            "objects": beat,
            "actions": [
                {
                    "type": "create" if index < 5 else "write",
                    "target_ids": [item["id"] for item in beat],
                    "duration_seconds": duration,
                }
            ],
        }
        for index, (description, beat, duration) in enumerate(
            zip(
                [
                    "Dựng tam giác vuông 3-4-5.",
                    "Diện tích hình vuông trên cạnh 3 là 9.",
                    "Diện tích hình vuông trên cạnh 4 là 16.",
                    "Diện tích hình vuông trên cạnh huyền 5 là 25.",
                    "Kết luận 9 cộng 16 bằng 25.",
                ],
                beat_objects,
                beat_durations,
                strict=True,
            ),
            start=1,
        )
    ]
    scene_spec["duration_seconds"] = sum(beat_durations)

    return [
        "tam giác và ba hình vuông 3-4-5 đã được snap vào đúng cạnh",
        "proof được chuẩn hóa thành chuỗi diện tích 9 + 16 = 25",
    ]


def _deduplicate_scene_objects(scene_spec: Any) -> list[str]:
    """Keep the first declaration and treat later matching IDs as reuse."""

    if not isinstance(scene_spec, dict):
        return []
    scenes = scene_spec.get("scenes")
    if not isinstance(scenes, list):
        return []
    seen: set[str] = set()
    removed: list[str] = []
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        objects = scene.get("objects")
        if not isinstance(objects, list):
            continue
        unique: list[Any] = []
        for scene_object in objects:
            if not isinstance(scene_object, dict):
                unique.append(scene_object)
                continue
            object_id = scene_object.get("id")
            if isinstance(object_id, str) and object_id in seen:
                removed.append(object_id)
                continue
            if isinstance(object_id, str):
                seen.add(object_id)
            unique.append(scene_object)
        scene["objects"] = unique
    return removed
