"""End-to-end local pipeline with immutable, revision-scoped artifacts."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Protocol

from ai_manim_studio.compiler import ManimCompiler
from ai_manim_studio.rendering.local import RenderResult


class PipelineError(RuntimeError):
    """Raised when a revision cannot be built safely or completely."""


def timestamp_slug(now: datetime | None = None) -> str:
    """Return a local, filesystem-safe day-and-time label."""

    current = now or datetime.now().astimezone()
    return current.strftime("%Y-%m-%d_%H-%M-%S")


def timestamped_revision_id(now: datetime | None = None) -> str:
    """Create a sortable revision id without second-level collisions."""

    return f"rev_{timestamp_slug(now)}_{uuid.uuid4().hex[:8]}"


class Renderer(Protocol):
    """The rendering capability needed by the local pipeline."""

    def render(
        self,
        source_path: str | Path,
        class_name: str,
        media_dir: str | Path,
        *,
        quality: str = "preview",
        still: bool = False,
    ) -> RenderResult: ...


@dataclass(frozen=True)
class RevisionArtifacts:
    """Canonical files produced for one immutable revision."""

    revision_id: str
    revision_dir: Path
    scene_spec: Path
    source: Path
    preview: Path
    video: Path
    render_log: Path


@dataclass(frozen=True)
class RevisionWorkspace:
    revision_id: str
    revision_dir: Path
    scene_spec: Path
    source: Path
    preview: Path
    video: Path
    draft_video: Path
    contact_sheet: Path
    render_log: Path
    media_dir: Path
    class_name: str


class LocalRevisionPipeline:
    """Compile and render a SceneSpec into a new filesystem revision."""

    _REVISION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
    _MAX_LOG_CHARS = 100_000
    _TEX_DIR_NAME = "Tex"
    _TEX_CACHE_DIR_NAME = "_tex-cache"

    def __init__(
        self,
        artifact_root: str | Path,
        renderer: Renderer,
        compiler: ManimCompiler | None = None,
    ) -> None:
        self.artifact_root = Path(artifact_root)
        self.renderer = renderer
        self.compiler = compiler or ManimCompiler()

    def build(
        self,
        scene_spec: dict[str, Any],
        revision_id: str,
        *,
        class_name: str = "GeneratedScene",
        video_quality: str = "preview",
        progress_callback: Callable[[str, int], None] | None = None,
    ) -> RevisionArtifacts:
        """Build a new revision without overwriting an existing one."""

        if video_quality not in {"preview", "final"}:
            raise PipelineError("video_quality phải là preview hoặc final.")

        workspace = self.prepare(
            scene_spec,
            revision_id,
            class_name=class_name,
        )
        self.render_preview(workspace, progress_callback=progress_callback)
        return self.render_video(
            workspace,
            video_quality=video_quality,
            progress_callback=progress_callback,
        )

    def prepare(
        self,
        scene_spec: dict[str, Any],
        revision_id: str,
        *,
        class_name: str = "GeneratedScene",
    ) -> RevisionWorkspace:
        if not self._REVISION_ID.fullmatch(revision_id):
            raise PipelineError(
                "revision_id chỉ được chứa chữ, số, dấu _ hoặc -, tối đa 128 ký tự."
            )
        source = self.compiler.compile(scene_spec, class_name=class_name)
        self.artifact_root.mkdir(parents=True, exist_ok=True)
        revision_dir = self.artifact_root / revision_id
        try:
            revision_dir.mkdir()
        except FileExistsError as exc:
            raise PipelineError(f"Revision đã tồn tại: {revision_id}") from exc

        spec_path = revision_dir / "scene-spec.json"
        source_path = revision_dir / "source.py"
        preview_path = revision_dir / "preview.png"
        video_path = revision_dir / "video.mp4"
        draft_video_path = revision_dir / "draft.mp4"
        contact_sheet_path = revision_dir / "contact-sheet.png"
        log_path = revision_dir / f"render-{timestamp_slug()}.log"
        media_dir = revision_dir / "_media"

        spec_path.write_text(
            json.dumps(scene_spec, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        source_path.write_text(source, encoding="utf-8")
        self._link_tex_cache(media_dir)
        return RevisionWorkspace(
            revision_id=revision_id,
            revision_dir=revision_dir,
            scene_spec=spec_path,
            source=source_path,
            preview=preview_path,
            video=video_path,
            draft_video=draft_video_path,
            contact_sheet=contact_sheet_path,
            render_log=log_path,
            media_dir=media_dir,
            class_name=class_name,
        )

    def render_preview(
        self,
        workspace: RevisionWorkspace,
        *,
        progress_callback: Callable[[str, int], None] | None = None,
    ) -> Path:
        try:
            if progress_callback:
                progress_callback("rendering_preview", 60)
            preview_result = self.renderer.render(
                workspace.source,
                workspace.class_name,
                workspace.media_dir,
                quality="preview",
                still=True,
            )
            self._append_log(
                workspace.render_log,
                self._format_log("preview", preview_result),
            )
            self._copy_rendered_artifact(
                workspace.media_dir,
                ".png",
                workspace.class_name,
                workspace.preview,
            )
        except Exception as exc:
            self._append_log(
                workspace.render_log,
                f"[error]\n{type(exc).__name__}: {exc}\n",
            )
            raise
        return workspace.preview

    def render_review_evidence(
        self,
        workspace: RevisionWorkspace,
        *,
        contact_sheet: bool = True,
        progress_callback: Callable[[str, int], None] | None = None,
    ) -> Path:
        """Render one draft and derive every review artifact from it.

        The draft already ends on the frame a still render would produce, and a
        still render still runs ``construct()`` and recompiles every formula. So
        this is the only Manim pass a revision needs: the preview PNG, the
        contact sheet and the published preview-quality video all come from it.
        """

        if progress_callback:
            progress_callback("rendering_preview", 60)
        try:
            draft_result = self.renderer.render(
                workspace.source,
                workspace.class_name,
                workspace.media_dir,
                quality="preview",
                still=False,
            )
            self._append_log(
                workspace.render_log,
                self._format_log("review-draft", draft_result),
            )
            self._copy_rendered_artifact(
                workspace.media_dir,
                ".mp4",
                workspace.class_name,
                workspace.draft_video,
            )
        except Exception as exc:
            self._append_log(
                workspace.render_log,
                f"[error]\n{type(exc).__name__}: {exc}\n",
            )
            raise

        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            # Without ffmpeg the preview frame can only come from a second
            # Manim pass.
            return self.render_preview(workspace)

        try:
            final_frame_command = [
                ffmpeg,
                "-y",
                "-sseof",
                "-1",
                "-i",
                str(workspace.draft_video),
                "-vf",
                "reverse",
                "-frames:v",
                "1",
                "-update",
                "1",
                str(workspace.preview),
            ]
            final_frame_result = subprocess.run(
                final_frame_command,
                capture_output=True,
                check=False,
                text=True,
                timeout=60,
            )
            self._append_log(
                workspace.render_log,
                "[final-preview-frame]\ncommand: "
                + " ".join(final_frame_command)
                + "\nstdout:\n"
                + final_frame_result.stdout
                + "\nstderr:\n"
                + final_frame_result.stderr,
            )
            if not workspace.preview.is_file():
                # The draft exists but no frame could be extracted from it, so
                # fall back to the still pass rather than publishing no preview.
                return self.render_preview(workspace)
            if not contact_sheet:
                return workspace.preview
            command = [
                ffmpeg,
                "-y",
                "-i",
                str(workspace.draft_video),
                "-loop",
                "1",
                "-i",
                str(workspace.preview),
                "-filter_complex",
                (
                    "[0:v]fps=1/3,trim=end_frame=5,"
                    "scale=426:-1[steps];"
                    "[1:v]trim=end_frame=1,scale=426:-1[final];"
                    "[steps][final]concat=n=2:v=1:a=0,"
                    "tile=3x2:padding=8:margin=8[out]"
                ),
                "-map",
                "[out]",
                "-frames:v",
                "1",
                "-update",
                "1",
                str(workspace.contact_sheet),
            ]
            completed = subprocess.run(
                command,
                capture_output=True,
                check=False,
                text=True,
                timeout=60,
            )
            self._append_log(
                workspace.render_log,
                "[contact-sheet]\ncommand: "
                + " ".join(command)
                + "\nstdout:\n"
                + completed.stdout
                + "\nstderr:\n"
                + completed.stderr,
            )
            if completed.returncode == 0 and workspace.contact_sheet.is_file():
                return workspace.contact_sheet
        except (OSError, subprocess.SubprocessError) as exc:
            self._append_log(
                workspace.render_log,
                f"[contact-sheet-error]\n{type(exc).__name__}: {exc}\n",
            )
        return workspace.preview

    def render_video(
        self,
        workspace: RevisionWorkspace,
        *,
        video_quality: str = "preview",
        progress_callback: Callable[[str, int], None] | None = None,
    ) -> RevisionArtifacts:
        if video_quality not in {"preview", "final"}:
            raise PipelineError("video_quality phải là preview hoặc final.")
        if not workspace.preview.is_file():
            raise PipelineError("Phải render preview trước khi render video.")
        try:
            if progress_callback:
                progress_callback("rendering_video", 80)
            if video_quality == "preview" and workspace.draft_video.is_file():
                shutil.copyfile(workspace.draft_video, workspace.video)
                self._append_log(
                    workspace.render_log,
                    "[video]\nPromoted reviewed preview draft to final video.\n",
                )
            else:
                video_result = self.renderer.render(
                    workspace.source,
                    workspace.class_name,
                    workspace.media_dir,
                    quality=video_quality,
                    still=False,
                )
                self._append_log(
                    workspace.render_log,
                    self._format_log("video", video_result),
                )
                self._copy_rendered_artifact(
                    workspace.media_dir,
                    ".mp4",
                    workspace.class_name,
                    workspace.video,
                )
        except Exception as exc:
            self._append_log(
                workspace.render_log,
                f"[error]\n{type(exc).__name__}: {exc}\n",
            )
            raise

        shutil.rmtree(workspace.media_dir, ignore_errors=True)
        return RevisionArtifacts(
            revision_id=workspace.revision_id,
            revision_dir=workspace.revision_dir,
            scene_spec=workspace.scene_spec,
            source=workspace.source,
            preview=workspace.preview,
            video=workspace.video,
            render_log=workspace.render_log,
        )

    def _link_tex_cache(self, media_dir: Path) -> None:
        """Point this revision's Tex directory at a cache shared by all revisions.

        Manim keys compiled formulas by content hash, so the directory is safe
        to share. Without this every revision recompiles the same LaTeX from
        scratch, because ``_media`` is deleted once the revision completes — and
        LaTeX is usually the slowest part of a render.
        """

        tex_dir = media_dir / self._TEX_DIR_NAME
        if tex_dir.exists() or tex_dir.is_symlink():
            return
        cache = self.artifact_root / self._TEX_CACHE_DIR_NAME
        try:
            cache.mkdir(parents=True, exist_ok=True)
            media_dir.mkdir(parents=True, exist_ok=True)
            tex_dir.symlink_to(cache.resolve(), target_is_directory=True)
        except OSError:
            # Filesystems without symlink support only lose the speedup, so a
            # failure here must never fail the revision.
            pass

    @staticmethod
    def _copy_rendered_artifact(
        media_dir: Path,
        suffix: str,
        class_name: str,
        destination: Path,
    ) -> None:
        candidates = [
            path
            for path in media_dir.rglob(f"*{suffix}")
            if "partial_movie_files" not in path.parts
            and path.stem.startswith(class_name)
        ]
        if not candidates:
            raise PipelineError(
                f"Manim báo thành công nhưng không tạo artifact {suffix} "
                f"cho class {class_name}."
            )
        newest = max(candidates, key=lambda path: path.stat().st_mtime_ns)
        shutil.copyfile(newest, destination)

    @classmethod
    def _write_log(cls, path: Path, parts: list[str]) -> None:
        content = "\n".join(parts)
        path.write_text(content[-cls._MAX_LOG_CHARS :], encoding="utf-8")

    @classmethod
    def _append_log(cls, path: Path, part: str) -> None:
        existing = path.read_text(encoding="utf-8") if path.is_file() else ""
        cls._write_log(path, [existing, part])

    @staticmethod
    def _format_log(stage: str, result: RenderResult) -> str:
        command = " ".join(result.command)
        return (
            f"[{stage}]\n"
            f"command: {command}\n"
            f"stdout:\n{result.stdout}\n"
            f"stderr:\n{result.stderr}\n"
        )
