from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from ai_manim_studio.domain.scene_spec import load_scene_spec
from ai_manim_studio.pipeline import (
    LocalRevisionPipeline,
    PipelineError,
    timestamp_slug,
    timestamped_revision_id,
)
from ai_manim_studio.rendering.local import RenderResult


ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "pythagoras.scene-spec.json"


class FakeRenderer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, bool]] = []

    def render(
        self,
        source_path: str | Path,
        class_name: str,
        media_dir: str | Path,
        *,
        quality: str = "preview",
        still: bool = False,
    ) -> RenderResult:
        self.calls.append((quality, still))
        output_dir = Path(media_dir)
        if still:
            artifact = output_dir / "images" / f"{class_name}_ManimCE.png"
            artifact_bytes = b"preview"
        else:
            artifact = output_dir / "videos" / f"{class_name}.mp4"
            artifact_bytes = b"video"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_bytes(artifact_bytes)
        return RenderResult(
            command=("fake-manim", quality),
            media_dir=output_dir,
            stdout=f"{class_name} rendered",
            stderr="",
        )


class PlayableDraftRenderer(FakeRenderer):
    """A renderer whose draft output is a real file ffmpeg can decode."""

    def render(
        self,
        source_path: str | Path,
        class_name: str,
        media_dir: str | Path,
        *,
        quality: str = "preview",
        still: bool = False,
    ) -> RenderResult:
        result = super().render(
            source_path,
            class_name,
            media_dir,
            quality=quality,
            still=still,
        )
        if not still:
            artifact = Path(media_dir) / "videos" / f"{class_name}.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=blue:s=320x240:d=1",
                    "-pix_fmt",
                    "yuv420p",
                    str(artifact),
                ],
                capture_output=True,
                check=True,
                timeout=60,
            )
        return result


@unittest.skipUnless(shutil.which("ffmpeg"), "cần ffmpeg để trích frame")
class ReviewEvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scene_spec = load_scene_spec(EXAMPLE)

    def test_one_render_produces_preview_draft_and_contact_sheet(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            renderer = PlayableDraftRenderer()
            pipeline = LocalRevisionPipeline(temporary_dir, renderer)
            workspace = pipeline.prepare(self.scene_spec, "rev_single_pass")

            evidence = pipeline.render_review_evidence(workspace)

            self.assertEqual(renderer.calls, [("preview", False)])
            self.assertTrue(workspace.preview.is_file())
            self.assertTrue(workspace.draft_video.is_file())
            self.assertEqual(evidence, workspace.contact_sheet)

    def test_skipping_review_skips_the_contact_sheet(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            renderer = PlayableDraftRenderer()
            pipeline = LocalRevisionPipeline(temporary_dir, renderer)
            workspace = pipeline.prepare(self.scene_spec, "rev_no_sheet")

            evidence = pipeline.render_review_evidence(
                workspace,
                contact_sheet=False,
            )

            self.assertEqual(renderer.calls, [("preview", False)])
            self.assertEqual(evidence, workspace.preview)
            self.assertFalse(workspace.contact_sheet.exists())

    def test_reviewed_draft_is_promoted_instead_of_rendering_again(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            renderer = PlayableDraftRenderer()
            pipeline = LocalRevisionPipeline(temporary_dir, renderer)
            workspace = pipeline.prepare(self.scene_spec, "rev_promoted")
            pipeline.render_review_evidence(workspace, contact_sheet=False)

            artifacts = pipeline.render_video(workspace)

            self.assertEqual(renderer.calls, [("preview", False)])
            self.assertTrue(artifacts.video.is_file())


class TexCacheTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scene_spec = load_scene_spec(EXAMPLE)

    def test_revisions_share_one_latex_cache_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            pipeline = LocalRevisionPipeline(temporary_dir, FakeRenderer())

            first = pipeline.prepare(self.scene_spec, "rev_cache_a")
            second = pipeline.prepare(self.scene_spec, "rev_cache_b")

            shared = (Path(temporary_dir) / "_tex-cache").resolve()
            for workspace in (first, second):
                tex_dir = workspace.media_dir / "Tex"
                self.assertTrue(tex_dir.is_symlink())
                self.assertEqual(tex_dir.resolve(), shared)

    def test_completing_a_revision_keeps_the_shared_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            pipeline = LocalRevisionPipeline(temporary_dir, FakeRenderer())
            shared = Path(temporary_dir) / "_tex-cache"

            pipeline.build(self.scene_spec, "rev_cache_survives")
            (shared / "marker.tex").write_text("x", encoding="utf-8")
            pipeline.build(self.scene_spec, "rev_cache_survives_2")

            self.assertTrue((shared / "marker.tex").is_file())

    def test_missing_symlink_support_does_not_fail_a_revision(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            pipeline = LocalRevisionPipeline(temporary_dir, FakeRenderer())

            with mock.patch.object(
                Path,
                "symlink_to",
                side_effect=OSError("symlinks unsupported"),
            ):
                workspace = pipeline.prepare(self.scene_spec, "rev_no_symlink")

            self.assertTrue(workspace.source.is_file())


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scene_spec = load_scene_spec(EXAMPLE)

    def test_build_creates_canonical_revision_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            renderer = FakeRenderer()
            pipeline = LocalRevisionPipeline(temporary_dir, renderer)

            result = pipeline.build(
                self.scene_spec,
                "rev_demo_001",
                class_name="PythagorasScene",
                video_quality="final",
            )

            self.assertEqual(
                renderer.calls,
                [("preview", True), ("final", False)],
            )
            self.assertEqual(result.preview.read_bytes(), b"preview")
            self.assertEqual(result.video.read_bytes(), b"video")
            self.assertEqual(
                json.loads(result.scene_spec.read_text(encoding="utf-8")),
                self.scene_spec,
            )
            self.assertIn(
                "class PythagorasScene(Scene):",
                result.source.read_text(encoding="utf-8"),
            )
            self.assertIn("[preview]", result.render_log.read_text(encoding="utf-8"))
            self.assertRegex(
                result.render_log.name,
                r"^render-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.log$",
            )
            self.assertFalse((result.revision_dir / "_media").exists())

    def test_timestamped_names_are_sortable_and_collision_safe(self) -> None:
        now = datetime(2026, 7, 30, 18, 45, 9, tzinfo=timezone.utc)

        self.assertEqual(timestamp_slug(now), "2026-07-30_18-45-09")
        self.assertRegex(
            timestamped_revision_id(now),
            r"^rev_2026-07-30_18-45-09_[0-9a-f]{8}$",
        )

    def test_does_not_overwrite_an_existing_revision(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            pipeline = LocalRevisionPipeline(temporary_dir, FakeRenderer())
            pipeline.build(self.scene_spec, "rev_immutable")

            with self.assertRaisesRegex(PipelineError, "đã tồn tại"):
                pipeline.build(self.scene_spec, "rev_immutable")

    def test_preview_and_video_can_be_rendered_in_separate_stages(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            renderer = FakeRenderer()
            pipeline = LocalRevisionPipeline(temporary_dir, renderer)
            workspace = pipeline.prepare(self.scene_spec, "rev_staged")

            preview = pipeline.render_preview(workspace)
            artifacts = pipeline.render_video(workspace)

            self.assertEqual(preview.read_bytes(), b"preview")
            self.assertEqual(artifacts.video.read_bytes(), b"video")
            self.assertEqual(
                renderer.calls,
                [("preview", True), ("preview", False)],
            )

    def test_rejects_revision_id_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            pipeline = LocalRevisionPipeline(temporary_dir, FakeRenderer())

            with self.assertRaises(PipelineError):
                pipeline.build(self.scene_spec, "../escape")

    def test_rejects_quality_before_creating_revision(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            pipeline = LocalRevisionPipeline(temporary_dir, FakeRenderer())

            with self.assertRaisesRegex(PipelineError, "video_quality"):
                pipeline.build(
                    self.scene_spec,
                    "rev_bad_quality",
                    video_quality="ultra",
                )

            self.assertFalse((Path(temporary_dir) / "rev_bad_quality").exists())


if __name__ == "__main__":
    unittest.main()
