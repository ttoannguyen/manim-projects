"""FastAPI backend and static frontend for the local studio."""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from ai_manim_studio.compiler import ManimCompiler, ManimCompilerError
from ai_manim_studio.config_store import (
    ConfigStoreError,
    LLMConfigStore,
    SecretBox,
)
from ai_manim_studio.domain.scene_spec import SceneSpecValidationError
from ai_manim_studio.drafts import DraftNotFoundError, DraftStateError, DraftStore
from ai_manim_studio.intake import run_intake
from ai_manim_studio.intake.resolve import brief_context, resolve_brief
from ai_manim_studio.intake.triage import sanitize
from ai_manim_studio.llm import LLMProviderError, SceneSpecProviderFactory
from ai_manim_studio.llm.stages import MATH_PLAN, SCENE_SPEC, SCENE_SPEC_REVISE, StageContext
from ai_manim_studio.jobs import JobNotFoundError, JobStore
from ai_manim_studio.pipeline import (
    LocalRevisionPipeline,
    PipelineError,
    timestamped_revision_id,
)
from ai_manim_studio.rendering import LocalManimRenderer, RenderError

logger = logging.getLogger(__name__)


class LLMConfigCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    provider: str
    base_url: str = ""
    storyboard_model: str = Field(min_length=1, max_length=200)
    math_model: str | None = Field(default=None, max_length=200)
    scene_model: str | None = Field(default=None, max_length=200)
    review_model: str | None = Field(default=None, max_length=200)
    api_key: str | None = Field(default=None, max_length=1000)
    is_active: bool = False


class LLMConfigUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    provider: str
    base_url: str = ""
    storyboard_model: str = Field(min_length=1, max_length=200)
    math_model: str | None = Field(default=None, max_length=200)
    scene_model: str | None = Field(default=None, max_length=200)
    review_model: str | None = Field(default=None, max_length=200)
    api_key: str | None = Field(default=None, max_length=1000)
    replace_api_key: bool = False


class GenerateRequest(BaseModel):
    prompt: str = ""
    config_id: str | None = None
    render: bool = False
    video_quality: str = "preview"


class DraftCreateRequest(BaseModel):
    prompt: str = ""
    config_id: str | None = None


class DraftAnswersRequest(BaseModel):
    answers: Any = None
    concept_id: Any = None


class DraftGenerateRequest(BaseModel):
    render: bool = False
    video_quality: str = "preview"


class DraftReviseRequest(BaseModel):
    instruction: str = ""


def create_app(
    *,
    database_path: str | Path = "data/app.db",
    artifact_root: str | Path = "data/artifacts",
    secret_key_path: str | Path = "data/.secrets/llm-config.key",
    example_path: str | Path | None = None,
    job_timeout_seconds: int = 600,
) -> FastAPI:
    """Create an independently configurable app, including for tests."""

    package_dir = Path(__file__).resolve().parent
    static_dir = package_dir / "static"
    configured_example = (
        Path(example_path)
        if example_path is not None
        else package_dir.parent / "examples" / "pythagoras.scene-spec.json"
    )
    artifacts = Path(artifact_root).resolve()
    artifacts.mkdir(parents=True, exist_ok=True)

    secret_box = SecretBox(secret_key_path)
    config_store = LLMConfigStore(database_path, secret_box)
    job_store = JobStore(database_path)
    draft_store = DraftStore(database_path)
    provider_factory = SceneSpecProviderFactory(configured_example)
    compiler = ManimCompiler()
    background_tasks: set[asyncio.Task[None]] = set()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        config_store.initialize()
        config_store.ensure_demo_config()
        job_store.initialize()
        draft_store.initialize()
        draft_store.cleanup_stale_intake()
        interrupted_count = job_store.fail_incomplete_jobs(
            "Backend đã restart trước khi job hoàn tất. Hãy tạo job mới."
        )
        if interrupted_count:
            logger.warning(
                "Marked %s orphaned generation jobs as failed.",
                interrupted_count,
            )
        yield
        for task in background_tasks:
            task.cancel()
        if background_tasks:
            await asyncio.gather(*background_tasks, return_exceptions=True)

    app = FastAPI(
        title="AI Manim Studio",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.config_store = config_store
    app.state.job_store = job_store
    app.state.draft_store = draft_store
    app.state.provider_factory = provider_factory
    app.state.artifact_root = artifacts

    def require_local_admin(request: Request) -> None:
        client_host = request.client.host if request.client else ""
        if client_host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
            raise HTTPException(
                status_code=403,
                detail="Admin API của MVP chỉ cho phép truy cập từ máy local.",
            )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/drafts", status_code=201)
    async def create_draft(payload: DraftCreateRequest) -> dict[str, Any]:
        stored = config_store.get(payload.config_id, include_secret=True) if payload.config_id else config_store.get_active(include_secret=True)
        provider = provider_factory.create(stored)
        result = await run_intake(payload.prompt, provider)
        draft = draft_store.create(result.prompt, config_id=payload.config_id, brief=result.brief)
        return {
            "id": draft["id"], "status": draft["status"], "prompt": draft["prompt"],
            "brief": result.brief, "brief_source": result.source, "notes": [],
        }

    @app.post("/api/drafts/{draft_id}/answers")
    async def answer_draft(draft_id: str, payload: DraftAnswersRequest) -> dict[str, Any]:
        try:
            draft = draft_store.get(draft_id)
            resolved = resolve_brief(draft.get("brief"), payload.answers, payload.concept_id)
            saved = draft_store.save_answers(draft_id, payload.answers, resolved.to_dict())
            task = asyncio.create_task(prefetch_math_plan(draft))
            background_tasks.add(task)
            task.add_done_callback(background_tasks.discard)
        except DraftNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Không tìm thấy draft.") from exc
        except DraftStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {
            "id": saved["id"], "status": saved["status"], "resolved_brief": saved["resolved_brief"],
            "ignored_answers": resolved.ignored_answers, "preview_context": brief_context(resolved),
        }

    async def prefetch_math_plan(draft: dict[str, Any]) -> None:
        """Start Math Director as soon as intake answers are accepted."""

        try:
            if draft.get("math_plan"):
                return
            stored = config_store.get(draft.get("config_id"), include_secret=True) if draft.get("config_id") else config_store.get_active(include_secret=True)
            provider = provider_factory.create(stored)
            math_plan = await provider.run_stage(MATH_PLAN, StageContext(prompt=draft["prompt"]))
            draft_store.save_math_plan(draft["id"], math_plan)
        except Exception as exc:
            logger.info("MathPlan prefetch failed for %s: %s", draft.get("id"), exc)

    @app.post("/api/drafts/{draft_id}/generate", status_code=202)
    async def generate_draft(draft_id: str, payload: DraftGenerateRequest) -> dict[str, Any]:
        if payload.video_quality not in {"preview", "final"}:
            raise HTTPException(status_code=422, detail="video_quality phải là preview hoặc final.")
        try:
            draft = draft_store.get(draft_id)
            draft_store.transition(draft_id, "generating")
        except DraftNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Không tìm thấy draft.") from exc
        except DraftStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        job = job_store.create()
        draft_store.save_job(draft_id, job["id"])
        task = asyncio.create_task(run_draft_job(draft_id, job["id"], payload))
        background_tasks.add(task)
        task.add_done_callback(background_tasks.discard)
        return {"job_id": job["id"], "draft_id": draft_id}

    @app.post("/api/drafts/{draft_id}/revise")
    async def revise_draft(draft_id: str, payload: DraftReviseRequest) -> dict[str, Any]:
        scene_spec: dict[str, Any] | None = None
        try:
            draft = draft_store.get(draft_id)
            scene_spec = draft.get("scene_spec")
            if not isinstance(scene_spec, dict):
                raise DraftStateError("Draft chưa có SceneSpec để revise.")
            draft_store.transition(draft_id, "generating")
            stored = config_store.get(draft.get("config_id"), include_secret=True) if draft.get("config_id") else config_store.get_active(include_secret=True)
            provider = provider_factory.create(stored)
            revised = await provider.run_stage(
                SCENE_SPEC_REVISE,
                StageContext(prompt=draft["prompt"], scene_spec=scene_spec, instruction=sanitize(payload.instruction)),
            )
            revision_id = timestamped_revision_id()
            pipeline = LocalRevisionPipeline(artifacts, LocalManimRenderer(), compiler=compiler)
            workspace = await run_in_threadpool(pipeline.prepare, revised, revision_id, class_name="GeneratedScene")
            await run_in_threadpool(pipeline.render_review_evidence, workspace, contact_sheet=False)
            built = await run_in_threadpool(pipeline.render_video, workspace, video_quality="preview")
            draft_store.save_result(draft_id, status="done", scene_spec=revised, revision_id=revision_id)
            return {
                "id": draft_id, "ok": True, "scene_spec": revised, "revision_id": revision_id,
                "artifacts": {"preview_url": f"/artifacts/{revision_id}/{built.preview.name}", "video_url": f"/artifacts/{revision_id}/{built.video.name}", "source_url": f"/artifacts/{revision_id}/{built.source.name}"},
            }
        except DraftNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Không tìm thấy draft.") from exc
        except DraftStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:
            if scene_spec is not None:
                draft_store.save_result(draft_id, status="done", scene_spec=scene_spec)
            logger.exception("Draft revise failed: %s", draft_id)
            return {"id": draft_id, "ok": False, "message": f"Không thể áp dụng chỉnh sửa; giữ nguyên bản cũ: {exc}"}

    @app.get("/api/llm-configs")
    def list_llm_configs(
        _: None = Depends(require_local_admin),
    ) -> dict[str, Any]:
        return {
            "items": [item.to_public_dict() for item in config_store.list()]
        }

    @app.post("/api/llm-configs", status_code=201)
    def create_llm_config(
        payload: LLMConfigCreate,
        _: None = Depends(require_local_admin),
    ) -> dict[str, Any]:
        try:
            config = config_store.create(**payload.model_dump())
        except ConfigStoreError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return config.to_public_dict()

    @app.put("/api/llm-configs/{config_id}")
    def update_llm_config(
        config_id: str,
        payload: LLMConfigUpdate,
        _: None = Depends(require_local_admin),
    ) -> dict[str, Any]:
        try:
            config = config_store.update(config_id, **payload.model_dump())
        except ConfigStoreError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return config.to_public_dict()

    @app.post("/api/llm-configs/{config_id}/activate")
    def activate_llm_config(
        config_id: str,
        _: None = Depends(require_local_admin),
    ) -> dict[str, Any]:
        try:
            config = config_store.activate(config_id)
        except ConfigStoreError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return config.to_public_dict()

    @app.delete("/api/llm-configs/{config_id}", status_code=204)
    def delete_llm_config(
        config_id: str,
        _: None = Depends(require_local_admin),
    ) -> None:
        try:
            config_store.delete(config_id)
        except ConfigStoreError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/llm-configs/{config_id}/test")
    async def test_llm_config(
        config_id: str,
        _: None = Depends(require_local_admin),
    ) -> dict[str, Any]:
        try:
            stored = config_store.get(config_id, include_secret=True)
            provider = provider_factory.create(stored)
            message = await provider.test_connection()
        except (ConfigStoreError, LLMProviderError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {"ok": True, "message": message}

    @app.post("/api/generate")
    async def generate(payload: GenerateRequest) -> dict[str, Any]:
        """Compatibility endpoint; new frontend uses asynchronous jobs."""

        try:
            return await build_generation_result(payload, lambda *_: None)
        except (ConfigStoreError, LLMProviderError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except (
            SceneSpecValidationError,
            ManimCompilerError,
            PipelineError,
            RenderError,
            ValueError,
        ) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/jobs", status_code=202)
    async def create_generation_job(payload: GenerateRequest) -> dict[str, Any]:
        if payload.video_quality not in {"preview", "final"}:
            raise HTTPException(
                status_code=422,
                detail="video_quality phải là preview hoặc final.",
            )
        job = job_store.create()
        task = asyncio.create_task(run_generation_job(job["id"], payload))
        background_tasks.add(task)
        task.add_done_callback(background_tasks.discard)
        return job

    @app.get("/api/jobs/{job_id}")
    def get_generation_job(job_id: str) -> dict[str, Any]:
        try:
            return job_store.get(job_id)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Không tìm thấy job.") from exc

    async def run_generation_job(job_id: str, payload: GenerateRequest) -> None:
        def report(stage: str, progress: int, message: str) -> None:
            job_store.update(
                job_id,
                status="running",
                stage=stage,
                progress=progress,
            )
            job_store.log(job_id, "info", stage, message)
            logger.info("job=%s stage=%s progress=%s %s", job_id, stage, progress, message)

        try:
            async with asyncio.timeout(job_timeout_seconds):
                result = await build_generation_result(payload, report)
            job_store.update(
                job_id,
                status="completed",
                stage="completed",
                progress=100,
                result=result,
            )
            job_store.log(job_id, "info", "completed", "Job hoàn tất.")
        except TimeoutError:
            message = (
                f"Job vượt quá deadline {job_timeout_seconds} giây "
                "và đã bị dừng."
            )
            job_store.update(
                job_id,
                status="failed",
                stage="timeout",
                progress=100,
                error_message=message,
            )
            job_store.log(job_id, "error", "timeout", message)
            logger.error("Generation job timed out: %s", job_id)
        except asyncio.CancelledError:
            job_store.update(
                job_id,
                status="failed",
                stage="cancelled",
                progress=0,
                error_message="Job bị dừng khi server shutdown.",
            )
            job_store.log(job_id, "warning", "cancelled", "Job đã bị hủy.")
            raise
        except Exception as exc:
            message = str(exc) or type(exc).__name__
            job_store.update(
                job_id,
                status="failed",
                stage="failed",
                progress=100,
                error_message=message,
            )
            job_store.log(job_id, "error", "failed", message)
            logger.exception("Generation job failed: %s", job_id)

    async def run_draft_job(draft_id: str, job_id: str, payload: DraftGenerateRequest) -> None:
        draft = draft_store.get(draft_id)

        def report(stage: str, progress: int, message: str) -> None:
            job_store.update(job_id, status="running", stage=stage, progress=progress)
            job_store.log(job_id, "info", stage, message)

        try:
            resolved = draft.get("resolved_brief")
            result = await build_generation_result(
                GenerateRequest(prompt=draft["prompt"], config_id=draft.get("config_id"), render=payload.render, video_quality=payload.video_quality),
                report,
                resolved_brief=resolved,
                prefetched_math_plan=draft.get("math_plan"),
            )
            job_store.update(job_id, status="completed", stage="completed", progress=100, result=result)
            draft_store.save_result(draft_id, status="done", scene_spec=result.get("scene_spec"), revision_id=(result.get("artifacts") or {}).get("revision_id"))
        except Exception as exc:
            job_store.update(job_id, status="failed", stage="failed", progress=100, error_message=str(exc) or type(exc).__name__)
            draft_store.save_result(draft_id, status="failed")
            logger.exception("Draft generation failed: %s", draft_id)

    async def build_generation_result(
        payload: GenerateRequest,
        report: Callable[[str, int, str], None],
        *,
        resolved_brief: Any = None,
        prefetched_math_plan: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if payload.video_quality not in {"preview", "final"}:
            raise ValueError("video_quality phải là preview hoặc final.")

        report("planning", 5, "Đang chọn provider cho staged pipeline.")
        stored = (
            config_store.get(payload.config_id, include_secret=True)
            if payload.config_id
            else config_store.get_active(include_secret=True)
        )
        report(
            "planning",
            8,
            (
                f"Gọi {stored.config.provider} / "
                f"{stored.config.storyboard_model}."
            ),
        )
        provider_event = {
            "stage": "repairing_scene_spec",
            "progress": 32,
        }
        provider = provider_factory.create(
            stored,
            event_callback=lambda message: report(
                str(provider_event["stage"]),
                int(provider_event["progress"]),
                message,
            ),
        )
        context = brief_context(resolved_brief)
        staged_prompt = payload.prompt + ("\n\n" + context if context else "")
        report("math_planning", 12, "Math Director đang lập MathPlan.")
        math_plan = prefetched_math_plan or await provider.create_math_plan(payload.prompt)
        report(
            "storyboarding",
            22,
            "Cinematographer đang tạo VisualStoryboard.",
        )
        storyboard = await provider.create_visual_storyboard(
            staged_prompt,
            math_plan,
        )
        report(
            "scene_composing",
            32,
            "Scene Composer đang tạo SceneSpec từ kế hoạch.",
        )
        scene_spec = await provider.run_stage(
            SCENE_SPEC,
            StageContext(
                prompt=staged_prompt,
                math_plan=math_plan,
                storyboard=storyboard,
                extra={"quality_normalization": True},
            ),
        )
        report("validating", 45, "SceneSpec hợp lệ; mọi target và duration đã khớp.")

        report("generating_code", 52, "Đang biên dịch SceneSpec thành mã Manim.")
        source = compiler.compile(scene_spec)
        response: dict[str, Any] = {
            "provider": stored.config.to_public_dict(),
            "brief": None,
            "resolved_brief": resolved_brief,
            "math_plan": math_plan,
            "storyboard": storyboard,
            "scene_spec": scene_spec,
            "source": source,
            "preview_review": None,
            "artifacts": None,
        }
        if not payload.render:
            report("generating_code", 90, "Mã Manim đã sẵn sàng.")
            return response

        report("preparing_render", 56, "Đang chuẩn bị revision và renderer.")
        pipeline = LocalRevisionPipeline(
            artifacts,
            LocalManimRenderer(),
            compiler=compiler,
        )

        def render_progress(stage: str, progress: int) -> None:
            messages = {
                "rendering_preview": "Đang render scene bằng Manim.",
                "rendering_video": "Đang xuất video MP4.",
            }
            report(stage, progress, messages.get(stage, stage))

        built = None
        final_workspace = None
        preview_review: dict[str, Any] | None = None
        for visual_attempt in range(2):
            revision_id = (
                f"{timestamped_revision_id()}_v{visual_attempt + 1}"
            )
            workspace = await run_in_threadpool(
                pipeline.prepare,
                scene_spec,
                revision_id,
                class_name="GeneratedScene",
            )
            self_describing_artifacts = {
                "math-plan.json": math_plan,
                "visual-storyboard.json": storyboard,
            }
            for filename, artifact in self_describing_artifacts.items():
                (workspace.revision_dir / filename).write_text(
                    json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
            # One Manim pass produces the preview frame, the contact sheet and
            # the draft that becomes the published preview-quality video.
            wants_review = provider.supports_vision()
            review_evidence = await run_in_threadpool(
                pipeline.render_review_evidence,
                workspace,
                contact_sheet=wants_review,
                progress_callback=render_progress,
            )

            if wants_review:
                report(
                    "reviewing_preview",
                    70,
                    "Visual reviewer đang kiểm tra ảnh render thực tế.",
                )
            try:
                preview_review = await provider.review_preview(
                    staged_prompt,
                    math_plan,
                    storyboard,
                    scene_spec,
                    review_evidence,
                )
            except LLMProviderError as exc:
                preview_review = {
                    "status": "approved",
                    "score": 0,
                    "defects": [],
                    "strengths": [],
                    "repair_instructions": [
                        f"Đã bỏ qua visual review: {exc}"
                    ],
                    "skipped": True,
                }
                report(
                    "reviewing_preview",
                    72,
                    f"Visual review không khả dụng; tiếp tục: {exc}",
                )
            (workspace.revision_dir / "preview-review.json").write_text(
                json.dumps(preview_review, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            if (
                preview_review.get("status") == "needs_repair"
                and visual_attempt == 0
            ):
                defects = preview_review.get("defects", [])
                summary = "; ".join(str(item) for item in defects[:3])
                report(
                    "repairing_visual",
                    75,
                    "Preview chưa đạt; Scene Composer đang repair: "
                    + (summary or "visual review yêu cầu sửa."),
                )
                provider_event.update(
                    {"stage": "repairing_visual", "progress": 75}
                )
                try:
                    async with asyncio.timeout(90):
                        scene_spec = (
                            await provider.repair_scene_spec_from_review(
                                payload.prompt,
                                math_plan,
                                storyboard,
                                scene_spec,
                                preview_review,
                            )
                        )
                except (
                    TimeoutError,
                    LLMProviderError,
                    SceneSpecValidationError,
                    ManimCompilerError,
                ) as exc:
                    detail = (
                        "quá 90 giây"
                        if isinstance(exc, TimeoutError)
                        else str(exc)
                    )
                    report(
                        "reviewing_preview",
                        78,
                        "Visual repair không hợp lệ; xuất bản draft đã review: "
                        f"{detail}",
                    )
                    final_workspace = workspace
                    built = await run_in_threadpool(
                        pipeline.render_video,
                        workspace,
                        video_quality=payload.video_quality,
                        progress_callback=render_progress,
                    )
                    break
                source = compiler.compile(scene_spec)
                response["scene_spec"] = scene_spec
                response["source"] = source
                continue
            if preview_review.get("status") == "needs_repair":
                report(
                    "reviewing_preview",
                    78,
                    "Preview vẫn còn cảnh báo sau giới hạn một lần repair; "
                    "đang xuất bản bản tốt nhất hiện có.",
                )
            final_workspace = workspace
            built = await run_in_threadpool(
                pipeline.render_video,
                workspace,
                video_quality=payload.video_quality,
                progress_callback=render_progress,
            )
            break

        if built is None or final_workspace is None:
            raise PipelineError("Không tạo được revision cuối sau visual review.")

        response["preview_review"] = preview_review
        response["artifacts"] = {
            "revision_id": built.revision_id,
            "preview_url": (
                f"/artifacts/{built.revision_id}/{built.preview.name}"
            ),
            "video_url": f"/artifacts/{built.revision_id}/{built.video.name}",
            "source_url": f"/artifacts/{built.revision_id}/{built.source.name}",
            "scene_spec_url": (
                f"/artifacts/{built.revision_id}/{built.scene_spec.name}"
            ),
            "math_plan_url": (
                f"/artifacts/{built.revision_id}/math-plan.json"
            ),
            "storyboard_url": (
                f"/artifacts/{built.revision_id}/visual-storyboard.json"
            ),
            "preview_review_url": (
                f"/artifacts/{built.revision_id}/preview-review.json"
            ),
            "contact_sheet_url": (
                f"/artifacts/{built.revision_id}/contact-sheet.png"
                if final_workspace.contact_sheet.is_file()
                else f"/artifacts/{built.revision_id}/{built.preview.name}"
            ),
            "render_log_url": (
                f"/artifacts/{built.revision_id}/{built.render_log.name}"
            ),
        }
        return response

    @app.get("/")
    def studio_page() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    @app.get("/admin")
    def admin_page(
        _: None = Depends(require_local_admin),
    ) -> FileResponse:
        return FileResponse(static_dir / "index.html")

    app.mount("/static", StaticFiles(directory=static_dir), name="static")
    app.mount("/artifacts", StaticFiles(directory=artifacts), name="artifacts")
    return app
