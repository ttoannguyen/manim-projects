"""Schema-valid, credential-free CreativeBrief fallbacks."""

from __future__ import annotations

from typing import Any

from typing import Any as StageContext


def _neutral_concept(prompt: str) -> dict[str, Any]:
    return {
        "id": "default_concept",
        "title": "Minh hoạ trực quan",
        "summary": "Dựng nội dung chính theo một bố cục rõ ràng, tuần tự.",
        "beats_preview": ["Giới thiệu nội dung", "Dựng và giải thích nội dung"],
        "estimated_seconds": 12,
    }


def passthrough_brief(ctx: StageContext) -> dict[str, Any]:
    """Skip optional intake questions when the provider is unavailable."""

    return {
        "verdict": "ok",
        "interpretation": ctx.prompt[:300] or "Dựng minh hoạ theo yêu cầu.",
        "domain": "generic",
        "assumptions": [],
        "questions": [],
        "concepts": [_neutral_concept(ctx.prompt)],
    }


def triage_brief(verdict: Any, prompt: str) -> dict[str, Any]:
    """Return a friendly brief without spending a provider token."""

    messages = {
        "empty": "Bạn chưa nhập mô tả nào.",
        "too_short": "Mô tả hơi ngắn nên mình chưa rõ bạn muốn dựng gì.",
        "gibberish": "Mình chưa đọc được nội dung yêu cầu.",
    }
    message = messages.get(getattr(verdict, "value", verdict), messages["too_short"])
    return {
        "verdict": "ambiguous",
        "interpretation": message + " Hãy mô tả đối tượng bạn muốn thấy trên màn hình, ví dụ: “vẽ tam giác vuông và gắn nhãn các cạnh”.",
        "domain": "generic",
        "assumptions": [],
        "questions": [],
        "concepts": [
            {"id": "suggest_shape", "title": "Dựng một hình hình học", "summary": "Vẽ và gắn nhãn một hình cơ bản.", "beats_preview": ["Dựng hình", "Gắn nhãn các cạnh"], "estimated_seconds": 8},
            {"id": "suggest_formula", "title": "Minh hoạ một công thức", "summary": "Hiện công thức và giải thích từng thành phần.", "beats_preview": ["Viết công thức", "Làm nổi từng thành phần"], "estimated_seconds": 12},
        ],
    }
