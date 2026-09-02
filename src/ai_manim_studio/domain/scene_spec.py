"""Load and validate the versioned SceneSpec contract."""

from __future__ import annotations

import ast
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, NamedTuple

from jsonschema import Draft202012Validator


class SceneSpecValidationError(ValueError):
    """Raised when a SceneSpec violates its schema or semantic constraints."""


class ShapeName(NamedTuple):
    """A canonical shape plus the side count implied by its alias."""

    name: str
    sides: int | None


CANONICAL_SHAPES: tuple[str, ...] = (
    "circle",
    "ellipse",
    "square",
    "rectangle",
    "triangle",
    "right_triangle",
    "regular_polygon",
    "polygon",
    "polyline",
    "star",
    "annulus",
    "arc",
    "line",
    "dot",
    "zigzag",
    "wave",
    "box3d",
    "prism",
    "cylinder3d",
    "cone3d",
    "pyramid",
)

# Free-form spellings seen from LLM output. Vietnamese names appear because the
# prompt and the SceneSpec ``language`` are usually Vietnamese, and models
# routinely answer with the Manim class name instead of the SceneSpec token.
_SHAPE_ALIASES: dict[str, ShapeName] = {
    "righttriangle": ShapeName("right_triangle", None),
    "right_angled_triangle": ShapeName("right_triangle", None),
    "right_angle_triangle": ShapeName("right_triangle", None),
    "tam_giac_vuong": ShapeName("right_triangle", None),
    "tam_giac": ShapeName("triangle", None),
    "hinh_tam_giac": ShapeName("triangle", None),
    "hinh_tron": ShapeName("circle", None),
    "duong_tron": ShapeName("circle", None),
    "vong_tron": ShapeName("circle", None),
    "oval": ShapeName("ellipse", None),
    "elip": ShapeName("ellipse", None),
    "hinh_elip": ShapeName("ellipse", None),
    "hinh_bau_duc": ShapeName("ellipse", None),
    "hinh_hop_chu_nhat": ShapeName("box3d", None),
    "hinh_lap_phuong": ShapeName("box3d", None),
    "khoi_hop": ShapeName("box3d", None),
    "cube": ShapeName("box3d", None),
    "hinh_tru": ShapeName("cylinder3d", None),
    "cylinder": ShapeName("cylinder3d", None),
    "hinh_non": ShapeName("cone3d", None),
    "cone": ShapeName("cone3d", None),
    "hinh_chop": ShapeName("pyramid", None),
    "pyramid": ShapeName("pyramid", None),
    "lang_tru": ShapeName("prism", None),
    "prism": ShapeName("prism", None),
    "hinh_vuong": ShapeName("square", None),
    "hinh_chu_nhat": ShapeName("rectangle", None),
    "chu_nhat": ShapeName("rectangle", None),
    "rhombus": ShapeName("regular_polygon", 4),
    "hinh_thoi": ShapeName("regular_polygon", 4),
    "pentagon": ShapeName("regular_polygon", 5),
    "ngu_giac": ShapeName("regular_polygon", 5),
    "hexagon": ShapeName("regular_polygon", 6),
    "luc_giac": ShapeName("regular_polygon", 6),
    "heptagon": ShapeName("regular_polygon", 7),
    "that_giac": ShapeName("regular_polygon", 7),
    "octagon": ShapeName("regular_polygon", 8),
    "bat_giac": ShapeName("regular_polygon", 8),
    "nonagon": ShapeName("regular_polygon", 9),
    "cuu_giac": ShapeName("regular_polygon", 9),
    "decagon": ShapeName("regular_polygon", 10),
    "thap_giac": ShapeName("regular_polygon", 10),
    "da_giac_deu": ShapeName("regular_polygon", None),
    "da_giac": ShapeName("polygon", None),
    "ngoi_sao": ShapeName("star", None),
    "sao": ShapeName("star", None),
    "vanh_khuyen": ShapeName("annulus", None),
    "hinh_vanh_khan": ShapeName("annulus", None),
    "cung_tron": ShapeName("arc", None),
    "cung": ShapeName("arc", None),
    "doan_thang": ShapeName("line", None),
    "duong_thang": ShapeName("line", None),
    "segment": ShapeName("line", None),
    "diem": ShapeName("dot", None),
    "cham": ShapeName("dot", None),
    "point": ShapeName("dot", None),
    "duong_gap_khuc": ShapeName("polyline", None),
    "polypath": ShapeName("polyline", None),
    "path": ShapeName("polyline", None),
    # Domain words map onto the two generic path generators rather than earning
    # a shape of their own: a spring, a sawtooth and a lightning bolt are one
    # zigzag; an AC trace, a rope wave and a sine curve are one wave.
    "spring": ShapeName("zigzag", None),
    "lo_xo": ShapeName("zigzag", None),
    "coil": ShapeName("zigzag", None),
    "sawtooth": ShapeName("zigzag", None),
    "rang_cua": ShapeName("zigzag", None),
    "song": ShapeName("wave", None),
    "sin": ShapeName("wave", None),
    "sine": ShapeName("wave", None),
    "sine_wave": ShapeName("wave", None),
    "hinh_sin": ShapeName("wave", None),
}

# Descriptive content such as "square_a_side_a" or "outer_circle" is matched by
# affix. Longest names first so "isosceles_right_triangle" cannot resolve to the
# less specific "triangle".
_AFFIX_MATCH_ORDER: tuple[tuple[str, ShapeName], ...] = tuple(
    sorted(
        [(name, ShapeName(name, None)) for name in CANONICAL_SHAPES]
        + list(_SHAPE_ALIASES.items()),
        key=lambda item: len(item[0]),
        reverse=True,
    )
)


def _shape_token(content: str) -> str:
    """Reduce free-form shape content to an ascii, underscore-joined token."""

    folded = content.strip().lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", folded)
    without_marks = "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )
    return re.sub(r"[^a-z0-9]+", "_", without_marks).strip("_")


def normalize_shape_name(content: str) -> ShapeName | None:
    """Resolve free-form shape content to a canonical shape, or None."""

    token = _shape_token(content)
    if not token:
        return None
    alias = _SHAPE_ALIASES.get(token)
    if alias is not None:
        return alias
    if token in CANONICAL_SHAPES:
        return ShapeName(token, None)
    for name, shape in _AFFIX_MATCH_ORDER:
        if token.startswith(f"{name}_") or token.endswith(f"_{name}"):
            return shape
    return None


_MATH_FUNCTIONS = {
    "sin": "np.sin",
    "cos": "np.cos",
    "tan": "np.tan",
    "asin": "np.arcsin",
    "acos": "np.arccos",
    "atan": "np.arctan",
    "sinh": "np.sinh",
    "cosh": "np.cosh",
    "tanh": "np.tanh",
    "exp": "np.exp",
    "log": "np.log",
    "log10": "np.log10",
    "sqrt": "np.sqrt",
    "abs": "np.abs",
    "sign": "np.sign",
    "floor": "np.floor",
    "ceil": "np.ceil",
}
_MATH_CONSTANTS = {"pi": "np.pi", "e": "np.e"}
_MATH_NODES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Constant,
    ast.Name,
    ast.Call,
    ast.Load,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Pow,
    ast.Mod,
    ast.UAdd,
    ast.USub,
)


def compile_math_expression(expression: str) -> str:
    """Translate a whitelisted expression in ``x`` into safe Python source.

    A ``plot`` carries free text that ends up inside generated Python, so it is
    parsed and checked node by node instead of interpolated. Only arithmetic,
    the listed functions and the variable ``x`` survive; attribute access,
    subscripts, comparisons and every name outside the whitelist are rejected.
    """

    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise SceneSpecValidationError(
            f"Biểu thức không phải công thức hợp lệ: {expression}"
        ) from exc

    allowed_names = {"x"} | set(_MATH_FUNCTIONS) | set(_MATH_CONSTANTS)
    for node in ast.walk(tree):
        if not isinstance(node, _MATH_NODES):
            raise SceneSpecValidationError(
                f"Biểu thức chứa cú pháp không được phép: {type(node).__name__}."
            )
        if isinstance(node, ast.Constant) and not isinstance(
            node.value, (int, float)
        ):
            raise SceneSpecValidationError("Biểu thức chỉ được chứa hằng số.")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.keywords:
                raise SceneSpecValidationError(
                    "Chỉ được gọi hàm toán học trong danh sách cho phép."
                )
        if isinstance(node, ast.Name) and node.id not in allowed_names:
            raise SceneSpecValidationError(
                f"Biểu thức chỉ được dùng biến x và các hàm: "
                + ", ".join(sorted(_MATH_FUNCTIONS))
                + f". Không dùng được: {node.id}."
            )

    class _Rewriter(ast.NodeTransformer):
        def visit_Name(self, node: ast.Name) -> ast.Name:
            replacement = _MATH_FUNCTIONS.get(node.id) or _MATH_CONSTANTS.get(
                node.id
            )
            if replacement is None:
                return node
            return ast.copy_location(
                ast.Name(id=replacement, ctx=ast.Load()),
                node,
            )

    return ast.unparse(_Rewriter().visit(tree))


def point_pairs(points: list[list[float]] | None) -> list[tuple[float, float]]:
    """Read ``style.points`` into (x, y) pairs, the one accessor both sides use."""

    if not points:
        return []
    return [
        (float(point[0]), float(point[1]))
        for point in points
        if len(point) >= 2
    ]


def detect_shape_in_text(text: str) -> ShapeName | None:
    """Find the most specific canonical shape named anywhere in free-form text."""

    haystack = f"_{_shape_token(text)}_"
    for name, shape in _AFFIX_MATCH_ORDER:
        if f"_{name}_" in haystack:
            return shape
    return None


def default_schema_path() -> Path:
    """Return the repository's canonical SceneSpec schema."""

    return Path(__file__).resolve().parent.parent / "schemas" / "scene-spec.schema.json"


def load_scene_spec(path: str | Path) -> dict[str, Any]:
    """Load a SceneSpec JSON document and validate its top-level JSON type."""

    source_path = Path(path)
    try:
        value = json.loads(source_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SceneSpecValidationError(f"Không tìm thấy SceneSpec: {source_path}") from exc
    except json.JSONDecodeError as exc:
        raise SceneSpecValidationError(
            f"SceneSpec không phải JSON hợp lệ tại dòng {exc.lineno}, cột {exc.colno}."
        ) from exc

    if not isinstance(value, dict):
        raise SceneSpecValidationError("SceneSpec phải là một JSON object.")
    return value


def load_schema(path: str | Path | None = None) -> dict[str, Any]:
    """Load the canonical JSON Schema."""

    schema_path = Path(path) if path is not None else default_schema_path()
    try:
        value = json.loads(schema_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SceneSpecValidationError(
            f"Không tìm thấy JSON Schema: {schema_path}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise SceneSpecValidationError(
            f"JSON Schema không hợp lệ tại dòng {exc.lineno}, cột {exc.colno}."
        ) from exc

    if not isinstance(value, dict):
        raise SceneSpecValidationError("JSON Schema phải là một JSON object.")
    return value


def validate_scene_spec(
    scene_spec: dict[str, Any],
    schema_path: str | Path | None = None,
) -> None:
    """Validate JSON Schema rules followed by cross-field semantic rules."""

    schema = load_schema(schema_path)
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(scene_spec), key=lambda error: list(error.path))
    if errors:
        error = errors[0]
        location = ".".join(str(part) for part in error.absolute_path) or "<root>"
        raise SceneSpecValidationError(f"{location}: {error.message}")

    _validate_semantics(scene_spec)


COMPONENT_NAMES = frozenset({"right_triangle", "number_line"})


def _validate_component(scene_id: str, scene_object: dict[str, Any]) -> None:
    """A component object names a pre-designed kit builder in its content."""

    name = scene_object["content"].strip()
    if name not in COMPONENT_NAMES:
        raise SceneSpecValidationError(
            f"Scene {scene_id}: component chưa được hỗ trợ: {name}. "
            "Dùng một trong: " + ", ".join(sorted(COMPONENT_NAMES)) + "."
        )


def _validate_shape(scene_id: str, scene_object: dict[str, Any]) -> None:
    """Check that a shape resolves and carries the geometry its kind needs."""

    shape = normalize_shape_name(scene_object["content"])
    if shape is None:
        raise SceneSpecValidationError(
            f"Scene {scene_id}: shape chưa được hỗ trợ: "
            f"{scene_object['content']}. Dùng một trong: "
            + ", ".join(CANONICAL_SHAPES)
            + "; hoặc polygon kèm style.points để vẽ hình bất kỳ."
        )

    points = scene_object["style"].get("points")
    if points is None:
        return
    pairs = point_pairs(points)
    if shape.name in {"line", "spring"} and len(pairs) != 2:
        raise SceneSpecValidationError(
            f"Scene {scene_id}: {shape.name} cần đúng hai điểm trong style.points."
        )
    if shape.name == "polygon" and len(pairs) < 3:
        raise SceneSpecValidationError(
            f"Scene {scene_id}: polygon cần ít nhất ba điểm trong style.points."
        )
    if shape.name == "polyline" and len(pairs) < 2:
        raise SceneSpecValidationError(
            f"Scene {scene_id}: polyline cần ít nhất hai điểm trong style.points."
        )


def _validate_semantics(scene_spec: dict[str, Any]) -> None:
    scenes = scene_spec["scenes"]
    declared_duration = float(scene_spec["duration_seconds"])
    scene_duration = sum(float(scene["duration_seconds"]) for scene in scenes)
    if abs(declared_duration - scene_duration) > 0.001:
        raise SceneSpecValidationError(
            "duration_seconds phải bằng tổng duration_seconds của các scene."
        )

    scene_ids: set[str] = set()
    object_ids: set[str] = set()
    # Objects declared in one scene stay in scope for later ones: the compiler
    # emits every scene into a single construct() body, and duplicate
    # declarations are stripped before validation. So an axes declared in scene
    # one is still there for a plot in scene five.
    has_axes = False

    for scene in scenes:
        scene_id = scene["id"]
        if scene_id in scene_ids:
            raise SceneSpecValidationError(f"Scene id bị trùng: {scene_id}")
        scene_ids.add(scene_id)

        action_duration = sum(
            float(action["duration_seconds"]) for action in scene["actions"]
        )
        if abs(float(scene["duration_seconds"]) - action_duration) > 0.001:
            raise SceneSpecValidationError(
                f"Scene {scene_id}: duration phải bằng tổng duration của actions."
            )

        for scene_object in scene["objects"]:
            object_id = scene_object["id"]
            if object_id in object_ids:
                raise SceneSpecValidationError(f"Object id bị trùng: {object_id}")
            # Checked before the id is registered, so this also rejects an
            # object anchored to itself and any forward reference — and a cycle
            # needs a forward reference, so cycles are impossible by induction.
            anchor = scene_object["style"].get("anchor")
            if anchor is not None and anchor not in object_ids:
                raise SceneSpecValidationError(
                    f"Scene {scene_id}: object {object_id} neo vào "
                    f"{anchor} chưa được khai báo trước đó."
                )
            object_ids.add(object_id)
            if scene_object["type"] == "shape":
                _validate_shape(scene_id, scene_object)
            elif scene_object["type"] == "component":
                _validate_component(scene_id, scene_object)
            elif scene_object["type"] == "plot":
                if not has_axes:
                    raise SceneSpecValidationError(
                        f"Scene {scene_id}: object plot {object_id} cần một "
                        "object type=axes khai báo trước nó trong cùng scene."
                    )
                compile_math_expression(scene_object["content"])
            elif scene_object["type"] == "axes":
                has_axes = True

        for action in scene["actions"]:
            action_type = action["type"]
            targets = action["target_ids"]
            if action_type != "wait" and not targets:
                raise SceneSpecValidationError(
                    f"Scene {scene_id}: action {action_type} cần ít nhất một target."
                )
            if action_type == "transform" and len(targets) != 2:
                raise SceneSpecValidationError(
                    f"Scene {scene_id}: action transform cần đúng hai target."
                )
            missing_targets = set(action["target_ids"]) - object_ids
            if missing_targets:
                missing = ", ".join(sorted(missing_targets))
                raise SceneSpecValidationError(
                    f"Scene {scene_id}: action tham chiếu object chưa tồn tại: {missing}"
                )
