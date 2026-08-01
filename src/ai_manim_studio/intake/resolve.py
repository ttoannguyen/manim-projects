"""Deterministic answer resolution for a CreativeBrief."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any


@dataclass(frozen=True)
class ResolvedBrief:
    interpretation: str
    assumptions: list[str]
    decisions: list[str]
    concept: dict[str, Any] | None
    ignored_answers: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _decision_line(question: dict[str, Any], option_ids: list[str]) -> str:
    labels = {option.get("id"): option for option in question.get("options", [])}
    selected = [labels[item] for item in option_ids if item in labels]
    parts = [
        f"{option.get('label', '')} ({option.get('implication', '')})"
        for option in selected
    ]
    return f"{question.get('question', '')}: " + ", ".join(parts)


def resolve_brief(brief: object, raw_answers: object, raw_concept: object) -> ResolvedBrief:
    """Merge arbitrary client data into a brief without ever raising."""

    try:
        data = brief if isinstance(brief, dict) else {}
        answers = raw_answers if isinstance(raw_answers, dict) else {}
        ignored: list[str] = []
        chosen: dict[str, list[str]] = {}
        for question in data.get("questions", []):
            if not isinstance(question, dict):
                continue
            options = [item for item in question.get("options", []) if isinstance(item, dict)]
            valid = {str(item.get("id")): item for item in options}
            question_id = str(question.get("id", ""))
            given = answers.get(question_id)
            picked = [given] if isinstance(given, str) else (given if isinstance(given, list) else [])
            picked = [str(item) for item in picked if str(item) in valid]
            if question.get("kind") == "single":
                picked = picked[:1]
            default = str(question.get("default_option_id", ""))
            if not picked and default in valid:
                picked = [default]
                if given is not None:
                    ignored.append(question_id)
            chosen[question_id] = picked
        concepts = [item for item in data.get("concepts", []) if isinstance(item, dict)]
        concept_id = raw_concept if isinstance(raw_concept, str) else None
        concept = next((item for item in concepts if item.get("id") == concept_id), None)
        concept = concept or (concepts[0] if concepts else None)
        assumptions = data.get("assumptions", [])
        return ResolvedBrief(
            interpretation=str(data.get("interpretation", "")),
            assumptions=[str(item) for item in assumptions[:6]] if isinstance(assumptions, list) else [],
            decisions=[_decision_line(data.get("questions", [])[index], ids) for index, (question_id, ids) in enumerate(chosen.items()) if index < len(data.get("questions", [])) and isinstance(data.get("questions", [])[index], dict)],
            concept=concept,
            ignored_answers=ignored,
        )
    except Exception:
        return ResolvedBrief("", [], [], None, [])


def brief_context(resolved: ResolvedBrief | dict[str, Any] | None) -> str:
    """Format a resolved brief for downstream user turns."""

    if resolved is None:
        return ""
    data = resolved.to_dict() if isinstance(resolved, ResolvedBrief) else resolved
    concept = data.get("concept") or {}
    beats = concept.get("beats_preview", [])
    decisions = data.get("decisions", [])
    assumptions = data.get("assumptions", [])
    lines = [
        "BRIEF ĐÃ CHỐT VỚI NGƯỜI DÙNG:",
        f"Cách hiểu: {data.get('interpretation', '')}",
        f"Hướng dàn dựng đã chọn: {concept.get('title', '')} — {concept.get('summary', '')}",
        f"Các beat dự kiến: {' → '.join(str(item) for item in beats)}",
        "Quyết định của người dùng:",
    ]
    lines.extend(f"- {item}" for item in decisions)
    lines.append(f"Giả định: {'; '.join(str(item) for item in assumptions)}")
    return "\n".join(lines)
