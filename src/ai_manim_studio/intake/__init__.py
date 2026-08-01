"""Portable intake primitives for turning arbitrary prompts into a brief."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Callable

from jsonschema import Draft202012Validator

from ai_manim_studio.intake.brief import normalize_brief
from ai_manim_studio.intake.defaults import passthrough_brief, triage_brief
from ai_manim_studio.intake.triage import TriageVerdict, sanitize, triage

logger = logging.getLogger(__name__)
INTAKE_TIMEOUT_SECONDS = 20


@dataclass(frozen=True)
class IntakeResult:
    prompt: str
    brief: dict[str, Any]
    source: str


async def run_intake(raw_prompt: object, provider: Any, *, on_event: Callable[[str], None] | None = None) -> IntakeResult:
    """Never raise. Every path returns a schema-valid brief."""

    from ai_manim_studio.llm.stages import CREATIVE_BRIEF, StageContext, load_stage_schema

    prompt = sanitize(raw_prompt)
    verdict = triage(prompt)
    if verdict is not TriageVerdict.PASS:
        return IntakeResult(prompt, triage_brief(verdict, prompt), "triage")
    try:
        async with asyncio.timeout(INTAKE_TIMEOUT_SECONDS):
            brief = await provider.run_stage(CREATIVE_BRIEF, StageContext(prompt=prompt))
        if not isinstance(brief, dict):
            raise TypeError("CreativeBrief không phải object JSON")
        normalize_brief(brief, StageContext(prompt=prompt))
        errors = sorted(Draft202012Validator(load_stage_schema(CREATIVE_BRIEF)).iter_errors(brief), key=lambda error: list(error.path))
        if errors:
            raise ValueError(errors[0].message)
        return IntakeResult(prompt, brief, "llm")
    except Exception as exc:
        if on_event:
            try:
                on_event(f"Intake không khả dụng, bỏ qua bước hỏi: {exc}")
            except Exception:
                pass
        if not isinstance(exc, TimeoutError):
            logger.exception("Intake failed unexpectedly")
        return IntakeResult(prompt, passthrough_brief(StageContext(prompt=prompt)), "fallback")

__all__ = ["IntakeResult", "normalize_brief", "passthrough_brief", "triage_brief", "run_intake", "resolve_brief", "brief_context"]
