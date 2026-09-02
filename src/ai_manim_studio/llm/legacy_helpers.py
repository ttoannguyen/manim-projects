"""Legacy deterministic SceneSpec helpers."""

from __future__ import annotations

import json
import copy
import re
from typing import Any

from ai_manim_studio.domain.scene_spec import CANONICAL_SHAPES, ShapeName, detect_shape_in_text, normalize_shape_name, validate_scene_spec

_OBJECT_TYPES = ("text", "latex", "shape", "axes", "arrow", "plot")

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
        "deepseek",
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


def _cap_wait_actions(scene_spec: Any, maximum: float = 2.5) -> list[str]:
    """Keep deliberate pauses short enough that one action cannot stall a video."""

    changes: list[str] = []
    if not isinstance(scene_spec, dict):
        return changes
    for scene in scene_spec.get("scenes", []):
        for action in scene.get("actions", []):
            if action.get("type") != "wait":
                continue
            duration = action.get("duration_seconds")
            if isinstance(duration, (int, float)) and duration > maximum:
                action["duration_seconds"] = maximum
                changes.append(f"{scene.get('id', '?')}: wait {duration}→{maximum}")
    return changes


def _normalize_scene_lifecycle(scene_spec: Any) -> list[str]:
    """Close objects when their last scene reference has finished.

    A wait at the end of a scene is converted into the fade-out budget, so the
    duration remains unchanged. Axes are kept alive when a later plot needs them.
    """

    if not isinstance(scene_spec, dict) or not isinstance(scene_spec.get("scenes"), list):
        return []
    scenes = scene_spec["scenes"]
    last_use: dict[str, int] = {}
    for index, scene in enumerate(scenes):
        for obj in scene.get("objects", []):
            if isinstance(obj, dict) and isinstance(obj.get("id"), str):
                last_use[obj["id"]] = index
        for action in scene.get("actions", []):
            for target in action.get("target_ids", []):
                if isinstance(target, str):
                    last_use[target] = index
    axes_ids = {
        obj.get("id")
        for scene in scenes
        for obj in scene.get("objects", [])
        if isinstance(obj, dict) and obj.get("type") == "axes"
    }
    last_plot = max(
        (index for index, scene in enumerate(scenes)
         if any(isinstance(obj, dict) and obj.get("type") == "plot" for obj in scene.get("objects", []))),
        default=-1,
    )
    if last_plot >= 0:
        for axes_id in axes_ids:
            if isinstance(axes_id, str):
                last_use[axes_id] = max(last_use.get(axes_id, -1), last_plot)
    notes: list[str] = []
    for index, scene in enumerate(scenes):
        candidates = [
            obj for obj in scene.get("objects", [])
            if isinstance(obj, dict) and last_use.get(obj.get("id")) == index
        ]
        if not candidates:
            continue
        object_ids = [obj.get("id") for obj in candidates if isinstance(obj.get("id"), str)]
        if not object_ids:
            continue
        if any(
            action.get("type") == "fade_out" and any(object_id in action.get("target_ids", []) for object_id in object_ids)
            for action in scene.get("actions", [])
        ):
            continue
        waits = [action for action in scene.get("actions", []) if action.get("type") == "wait"]
        if not waits:
            continue
        wait = waits[-1]
        fade_duration = float(wait["duration_seconds"])
        scene["actions"].remove(wait)
        scene["actions"].append({
            "type": "fade_out",
            "target_ids": object_ids,
            "duration_seconds": fade_duration,
        })
        notes.append(f"{','.join(object_ids)} fade_out ở cuối {scene.get('id', '?')}")
    _normalize_derived_durations(scene_spec)
    return notes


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


def _merge_identical_objects(scene_spec: Any) -> list[str]:
    """Merge declarations with identical type/content/style, redirecting uses."""

    if not isinstance(scene_spec, dict) or not isinstance(scene_spec.get("scenes"), list):
        return []
    scenes = scene_spec["scenes"]
    first_by_fingerprint: dict[str, str] = {}
    redirects: dict[str, str] = {}
    removed: list[str] = []
    for scene in scenes:
        unique: list[dict[str, Any]] = []
        for scene_object in scene.get("objects", []):
            if not isinstance(scene_object, dict) or not isinstance(scene_object.get("id"), str):
                unique.append(scene_object)
                continue
            object_id = scene_object["id"]
            fingerprint = json.dumps(
                {
                    "type": scene_object.get("type"),
                    "content": scene_object.get("content"),
                    "style": scene_object.get("style", {}),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            keeper = first_by_fingerprint.get(fingerprint)
            if keeper is not None and keeper != object_id:
                redirects[object_id] = keeper
                removed.append(object_id)
                continue
            first_by_fingerprint.setdefault(fingerprint, object_id)
            unique.append(scene_object)
        scene["objects"] = unique
    if redirects:
        for scene in scenes:
            for action in scene.get("actions", []):
                action["target_ids"] = [redirects.get(target, target) for target in action.get("target_ids", [])]
    return removed
