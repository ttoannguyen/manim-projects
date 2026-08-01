"""Cheap deterministic pre-checks performed before spending an LLM token."""

from __future__ import annotations

import re
import unicodedata
from enum import StrEnum

from ai_manim_studio.domain.scene_spec import detect_shape_in_text

MAX_PROMPT_CHARS = 4000
MIN_MEANINGFUL_LETTERS = 3
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_REPEAT = re.compile(r"(.)\1{7,}")
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)


class TriageVerdict(StrEnum):
    PASS = "pass"
    EMPTY = "empty"
    TOO_SHORT = "too_short"
    GIBBERISH = "gibberish"


def sanitize(raw: object) -> str:
    """Always return a normalized, bounded string."""

    try:
        if not isinstance(raw, str):
            raw = "" if raw is None else str(raw)
        text = unicodedata.normalize("NFC", raw)
        text = _CONTROL.sub(" ", text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if len(text) > MAX_PROMPT_CHARS:
            text = text[:MAX_PROMPT_CHARS].rsplit(" ", 1)[0] + "…"
        return text
    except Exception:
        return ""


def triage(text: str) -> TriageVerdict:
    """Classify only cases that can be resolved without model judgment."""

    if not text:
        return TriageVerdict.EMPTY
    if detect_shape_in_text(text) is not None:
        return TriageVerdict.PASS
    letters = _LETTER.findall(text)
    if len(letters) < MIN_MEANINGFUL_LETTERS:
        return TriageVerdict.TOO_SHORT
    if _REPEAT.search(text):
        return TriageVerdict.GIBBERISH
    words = text.split()
    if len(words) == 1 and len(words[0]) < 4:
        return TriageVerdict.TOO_SHORT
    return TriageVerdict.PASS
