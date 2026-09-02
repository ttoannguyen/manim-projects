"""Deterministic critic — tier B of the kit direction.

Measures defects on a SceneSpec **without rendering and without an LLM**: fast,
reproducible, cache-free. It exists because unit tests stayed green through the
``box-overlap`` disaster (24 objects piled up, 23s of 37s standing still) — those
defects are *measurable by a function*, so a function should catch them, not a
paid vision round-trip.

The checks are intentionally spec-level. Anything needing true rendered bounding
boxes (pixel overlap area) belongs to a later render-level critic; this one
catches the whole ``box-overlap`` class from the spec alone.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ai_manim_studio.domain.scene_spec import normalize_shape_name, point_pairs

# Default Manim frame is 14.222 x 8; keep a small safety margin off each edge.
FRAME_X = 7.1
FRAME_Y = 4.0

# Action verbs that put a target on screen / take it off. Kept liberal so a new
# synonym degrades to "ignored", never to a false lifecycle count.
ADD_ACTIONS = {"create", "fade_in", "write", "draw", "grow", "appear", "add"}
REMOVE_ACTIONS = {"fade_out", "uncreate", "remove", "disappear"}

MAX_STATIC_RATIO = 0.5   # more than half the runtime standing still is a smell
MAX_CONCURRENT = 12      # objects visible at once before a frame turns to mush


@dataclass
class Finding:
    code: str
    severity: str  # "error" | "warning"
    message: str
    targets: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        where = f" [{', '.join(self.targets)}]" if self.targets else ""
        return f"{self.severity.upper()} {self.code}: {self.message}{where}"


def evaluate_scene_spec(scene_spec: dict[str, Any]) -> list[Finding]:
    """Return every measurable defect in ``scene_spec``, worst first."""

    findings: list[Finding] = []
    findings += _check_static_ratio(scene_spec)
    findings += _check_peak_concurrent(scene_spec)
    findings += _check_out_of_frame(scene_spec)
    findings += _check_duplicate_geometry(scene_spec)
    order = {"error": 0, "warning": 1}
    findings.sort(key=lambda f: order.get(f.severity, 9))
    return findings


def _all_objects(scene_spec: dict[str, Any]) -> list[dict[str, Any]]:
    return [obj for scene in scene_spec["scenes"] for obj in scene["objects"]]


def _check_static_ratio(scene_spec: dict[str, Any]) -> list[Finding]:
    total = 0.0
    waiting = 0.0
    for scene in scene_spec["scenes"]:
        for action in scene["actions"]:
            secs = float(action["duration_seconds"])
            total += secs
            if action["type"] == "wait":
                waiting += secs
    if total <= 0:
        return []
    ratio = waiting / total
    if ratio > MAX_STATIC_RATIO:
        return [Finding(
            "static_ratio", "warning",
            f"{ratio:.0%} thời lượng đứng yên ({waiting:.0f}s/{total:.0f}s); "
            "cắt bớt wait hoặc thêm chuyển động.",
        )]
    return []


def _check_peak_concurrent(scene_spec: dict[str, Any]) -> list[Finding]:
    """Simulate the add/remove lifecycle to find the busiest single frame."""

    visible: set[str] = set()
    peak = 0
    peak_targets: list[str] = []
    for scene in scene_spec["scenes"]:
        for action in scene["actions"]:
            kind = action["type"]
            targets = action.get("target_ids", [])
            if kind in ADD_ACTIONS:
                visible.update(targets)
            elif kind in REMOVE_ACTIONS:
                visible.difference_update(targets)
            if len(visible) > peak:
                peak = len(visible)
                peak_targets = sorted(visible)
    if peak > MAX_CONCURRENT:
        return [Finding(
            "peak_concurrent", "error",
            f"{peak} object hiển thị cùng lúc (ngưỡng {MAX_CONCURRENT}); "
            "khung sẽ chồng chất — thêm fade_out cho object đã xong.",
            peak_targets,
        )]
    return []


def _check_out_of_frame(scene_spec: dict[str, Any]) -> list[Finding]:
    offenders: list[str] = []
    for obj in _all_objects(scene_spec):
        style = obj.get("style", {})
        xs: list[float] = []
        ys: list[float] = []
        points = style.get("points")
        if isinstance(points, list) and points:
            for px, py in point_pairs(points):
                xs.append(px)
                ys.append(py)
        if "x" in style:
            xs.append(float(style["x"]))
        if "y" in style:
            ys.append(float(style["y"]))
        if any(abs(v) > FRAME_X for v in xs) or any(abs(v) > FRAME_Y for v in ys):
            offenders.append(obj["id"])
    if offenders:
        return [Finding(
            "out_of_frame", "warning",
            f"{len(offenders)} object có toạ độ ngoài khung "
            f"(|x|>{FRAME_X}, |y|>{FRAME_Y}); có thể bị fit-to-frame co lại "
            "nhưng thường là dấu hiệu bố cục sai.",
            offenders,
        )]
    return []


def _geometry_signature(obj: dict[str, Any]) -> tuple | None:
    """A fingerprint of an object's shape, blind to colour.

    Two objects with the same signature but different colour are the
    ``box``/``box_layers``/``box_colored`` case: five identical solids drawn in
    five tints where one restyled object was meant.
    """

    if obj["type"] != "shape":
        return None
    shape = normalize_shape_name(obj["content"])
    name = shape.name if shape else obj["content"].strip().casefold()
    style = obj.get("style", {})
    points = style.get("points")
    if isinstance(points, list) and points:
        geo: tuple = tuple(
            (round(px, 3), round(py, 3)) for px, py in point_pairs(points)
        )
    else:
        geo = tuple(
            round(float(style[k]), 3)
            for k in ("width", "height", "radius", "side_length")
            if k in style
        )
    return (name, geo)


def _check_duplicate_geometry(scene_spec: dict[str, Any]) -> list[Finding]:
    groups: dict[tuple, list[str]] = {}
    for obj in _all_objects(scene_spec):
        signature = _geometry_signature(obj)
        if signature is None or not signature[1]:
            continue
        groups.setdefault(signature, []).append(obj["id"])
    findings: list[Finding] = []
    for ids in groups.values():
        if len(ids) >= 3:
            findings.append(Finding(
                "duplicate_geometry", "warning",
                f"{len(ids)} object cùng hình học, chỉ khác màu; "
                "gộp thành một object và đổi style thay vì vẽ lại.",
                ids,
            ))
    return findings
