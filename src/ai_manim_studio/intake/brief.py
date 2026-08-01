"""Deterministic normalization for CreativeBrief responses."""

from __future__ import annotations

import re
from typing import Any

from typing import Any as StageContext


def _words(value: str) -> set[str]:
    return set(re.findall(r"[\wÀ-ỹ]+", value.casefold()))


def _has_real_implications(question: dict[str, Any]) -> bool:
    """Reject options whose implication is merely a label paraphrase."""

    for option in question.get("options", []):
        label = str(option.get("label", ""))
        implication = str(option.get("implication", ""))
        label_words = _words(label)
        implication_words = _words(implication)
        if not label_words:
            continue
        overlap = len(label_words & implication_words) / len(label_words)
        if (label.casefold() in implication.casefold() and len(implication) < len(label) * 2) or (
            overlap >= 0.75 and len(implication_words) <= len(label_words) * 2
        ):
            return False
    return True


def _dedupe_by_id(brief: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    questions: list[dict[str, Any]] = []
    question_ids: set[str] = set()
    for question in brief.get("questions", []):
        question_id = question.get("id")
        if question_id in question_ids:
            notes.append(f"Bỏ câu hỏi trùng id {question_id}.")
            continue
        question_ids.add(question_id)
        options: list[dict[str, Any]] = []
        option_ids: set[str] = set()
        for option in question.get("options", []):
            option_id = option.get("id")
            if option_id in option_ids:
                notes.append(f"Bỏ lựa chọn trùng id {option_id}.")
                continue
            option_ids.add(option_id)
            options.append(option)
        question["options"] = options
        questions.append(question)
    brief["questions"] = questions
    return notes


def normalize_brief(brief: dict[str, Any], ctx: StageContext) -> list[str]:
    """Repair a schema-valid but semantically broken brief in place."""

    notes: list[str] = []
    for question in brief.get("questions", []):
        options = question.get("options", [])
        ids = {option.get("id") for option in options}
        if question.get("default_option_id") not in ids and options:
            question["default_option_id"] = options[0]["id"]
            notes.append(f"Sửa default cho câu hỏi {question.get('id')}.")
    notes.extend(_dedupe_by_id(brief))
    before = len(brief.get("questions", []))
    brief["questions"] = [q for q in brief.get("questions", []) if _has_real_implications(q)][:3]
    if len(brief["questions"]) != before:
        notes.append("Bỏ câu hỏi có implication không mang thông tin.")
    if not brief.get("concepts"):
        from ai_manim_studio.intake.defaults import _neutral_concept

        brief["concepts"] = [_neutral_concept(ctx.prompt)]
        notes.append("Brief thiếu concept; dùng concept trung tính.")
    if brief.get("verdict") not in {"ok", "ambiguous", "off_topic", "out_of_scope"}:
        brief["verdict"] = "ambiguous"
        notes.append("Verdict lạ được đổi thành ambiguous.")
    return notes
