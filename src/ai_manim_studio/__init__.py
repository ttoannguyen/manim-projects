"""Core package for AI Manim Studio."""

from ai_manim_studio.domain.scene_spec import (
    SceneSpecValidationError,
    load_scene_spec,
    validate_scene_spec,
)

__all__ = [
    "SceneSpecValidationError",
    "load_scene_spec",
    "validate_scene_spec",
]

__version__ = "0.1.0"

