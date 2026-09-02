"""One-shot generality probe: 15 unseen prompts, first attempt, no repair loop."""

from __future__ import annotations

import asyncio, json, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_manim_studio.compiler import ManimCompiler
from ai_manim_studio.config_store import LLMConfigStore, SecretBox
from ai_manim_studio.llm import SceneSpecProviderFactory

OUT = Path("data/probe") / (sys.argv[1] if len(sys.argv) > 1 else "run")
OUT.mkdir(parents=True, exist_ok=True)

PROMPTS = {
    "m1": "Vẽ tam giác ABC có đường cao AH và ghi công thức diện tích tam giác",
    "m2": "Minh họa đồ thị hàm số bậc hai y = x^2 - 4 và giao điểm với trục hoành",
    "m3": "So sánh diện tích hình thang và hình bình hành có cùng chiều cao",
    "m4": "Minh họa định lý Ta-lét với hai đường thẳng song song cắt hai cạnh tam giác",
    "m5": "Vẽ hình chóp tam giác đều và chỉ ra đường cao của hình chóp",
    "p1": "Minh họa định luật Ohm với mạch điện gồm nguồn và một điện trở",
    "p2": "Mô phỏng chuyển động ném ngang của một vật từ độ cao h",
    "p3": "Minh họa phản xạ ánh sáng trên gương phẳng với tia tới và tia phản xạ",
    "p4": "Vẽ sơ đồ các lực tác dụng lên vật nằm trên mặt phẳng nghiêng",
    "h1": "Minh họa cấu tạo nguyên tử carbon với hạt nhân và các lớp electron",
    "h2": "Vẽ sơ đồ phản ứng trung hòa giữa axit HCl và bazơ NaOH",
    "h3": "Minh họa liên kết cộng hóa trị trong phân tử methane CH4",
    "a1": "Minh họa thuật toán tìm kiếm nhị phân trên một mảng đã sắp xếp",
    "a2": "Vẽ sơ đồ khối của một vòng lặp while",
    "a3": "Minh họa hệ trục tọa độ Oxy và vẽ một vector từ gốc tọa độ",
}


def metrics(spec: dict) -> dict:
    objs = [o for sc in spec["scenes"] for o in sc["objects"]]
    return {
        "objects": len(objs),
        "scenes": len(spec["scenes"]),
        "abs_xy": sum(1 for o in objs if "x" in o.get("style", {}) or "y" in o.get("style", {})),
        "points": sum(1 for o in objs if "points" in o.get("style", {})),
        "fade_out": sum(1 for sc in spec["scenes"] for a in sc["actions"] if a["type"] == "fade_out"),
        "duration": spec.get("duration_seconds"),
    }


async def one(key: str, prompt: str, provider, sem) -> dict:
    row = {"key": key, "prompt": prompt, "stage": "start"}
    async with sem:
        t0 = time.time()
        try:
            row["stage"] = "math_plan"
            plan = await provider.create_math_plan(prompt)
            row["stage"] = "storyboard"
            board = await provider.create_visual_storyboard(prompt, plan)
            row["stage"] = "scene_spec"
            spec = await provider.create_scene_spec(prompt, plan, board)
            row["llm_seconds"] = round(time.time() - t0, 1)
            row["stage"] = "compile"
            source = ManimCompiler().compile(spec)
            (OUT / f"{key}.py").write_text(source, encoding="utf-8")
            (OUT / f"{key}.json").write_text(
                json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
            row.update(metrics(spec))
            row["stage"] = "ok"
        except Exception as exc:  # noqa: BLE001 — every failure is a data point
            row["error"] = f"{type(exc).__name__}: {exc}"[:300]
            row["llm_seconds"] = round(time.time() - t0, 1)
    return row


async def main() -> None:
    store = LLMConfigStore("data/app.db",
                           SecretBox("data/.secrets/llm-config.key"))
    store.initialize()
    stored = store.get_active(include_secret=True)
    provider = SceneSpecProviderFactory(
        Path("src/ai_manim_studio/examples/pythagoras.scene-spec.json")
    ).create(stored)
    sem = asyncio.Semaphore(4)
    rows = await asyncio.gather(*(one(k, p, provider, sem) for k, p in PROMPTS.items()))
    (OUT / "result.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    for r in rows:
        print(f"{r['key']:4} {r['stage']:12} {r.get('llm_seconds','?'):>6}s  "
              f"obj={r.get('objects','-'):>3} fade={r.get('fade_out','-'):>2} "
              f"{r.get('error','')}")


asyncio.run(main())
