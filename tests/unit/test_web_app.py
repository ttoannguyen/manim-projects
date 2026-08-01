from __future__ import annotations

import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from ai_manim_studio.web import create_app

from tests.unit.test_pipeline import PlayableDraftRenderer


class WebAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_dir = tempfile.TemporaryDirectory()
        root = Path(self.temporary_dir.name)
        app = create_app(
            database_path=root / "app.db",
            artifact_root=root / "artifacts",
            secret_key_path=root / "llm-config.key",
        )
        self.client_context = TestClient(app)
        self.client = self.client_context.__enter__()

    def tearDown(self) -> None:
        self.client_context.__exit__(None, None, None)
        self.temporary_dir.cleanup()

    def test_react_frontend_and_admin_are_served(self) -> None:
        studio = self.client.get("/")
        admin = self.client.get("/admin")

        self.assertEqual(studio.status_code, 200)
        self.assertEqual(admin.status_code, 200)
        self.assertIn('<div id="root"></div>', studio.text)
        self.assertIn("/assets/", studio.text)

    def test_demo_provider_generates_scene_spec_and_source(self) -> None:
        configs = self.client.get("/api/llm-configs").json()["items"]
        self.assertEqual(len(configs), 1)
        self.assertEqual(configs[0]["provider"], "demo")
        self.assertTrue(configs[0]["is_active"])

        response = self.client.post(
            "/api/generate",
            json={
                "prompt": "Minh họa định lý Pythagoras",
                "render": False,
                "video_quality": "preview",
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(
            body["scene_spec"]["title"],
            "Minh họa định lý Pythagoras",
        )
        self.assertIn("class GeneratedScene(Scene):", body["source"])
        self.assertIn("learning_objective", body["math_plan"])
        self.assertIn("beats", body["storyboard"])
        self.assertIsNone(body["preview_review"])
        self.assertIsNone(body["artifacts"])

    def test_admin_can_store_masked_provider_credentials(self) -> None:
        response = self.client.post(
            "/api/llm-configs",
            json={
                "name": "Groq",
                "provider": "groq",
                "base_url": "https://api.groq.com/openai/v1",
                "storyboard_model": "openai/gpt-oss-20b",
                "api_key": "gsk_never_return_this",
                "is_active": False,
            },
        )

        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertTrue(body["has_api_key"])
        self.assertNotIn("api_key", body)
        listed = self.client.get("/api/llm-configs").text
        self.assertNotIn("gsk_never_return_this", listed)

    def test_generation_job_reports_progress_and_logs(self) -> None:
        response = self.client.post(
            "/api/jobs",
            json={
                "prompt": "Minh họa định lý Pythagoras",
                "render": False,
                "video_quality": "preview",
            },
        )
        self.assertEqual(response.status_code, 202)
        job = response.json()

        for _ in range(100):
            job = self.client.get(f"/api/jobs/{job['id']}").json()
            if job["status"] in {"completed", "failed"}:
                break
            time.sleep(0.01)

        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["progress"], 100)
        self.assertIn("class GeneratedScene(Scene):", job["result"]["source"])
        stages = [entry["stage"] for entry in job["logs"]]
        self.assertIn("planning", stages)
        self.assertIn("math_planning", stages)
        self.assertIn("storyboarding", stages)
        self.assertIn("scene_composing", stages)
        self.assertIn("validating", stages)
        self.assertIn("generating_code", stages)
        self.assertIn("completed", stages)

    @unittest.skipUnless(shutil.which("ffmpeg"), "cần ffmpeg để trích frame")
    def test_rendering_a_revision_runs_manim_exactly_once(self) -> None:
        renderer = PlayableDraftRenderer()

        with mock.patch(
            "ai_manim_studio.web.app.LocalManimRenderer",
            return_value=renderer,
        ):
            response = self.client.post(
                "/api/generate",
                json={
                    "prompt": "vẽ hình tròn tâm O",
                    "render": True,
                    "video_quality": "preview",
                },
            )

        self.assertEqual(response.status_code, 200)
        artifacts = response.json()["artifacts"]
        self.assertIsNotNone(artifacts)
        # The draft frame becomes the preview and the draft itself becomes the
        # published video, so a preview-quality revision needs one Manim pass.
        self.assertEqual(renderer.calls, [("preview", False)])
        for key in ("preview_url", "video_url", "source_url"):
            with self.subTest(artifact=key):
                self.assertEqual(self.client.get(artifacts[key]).status_code, 200)

    def test_demo_provider_draws_the_shape_the_user_asked_for(self) -> None:
        response = self.client.post(
            "/api/generate",
            json={
                "prompt": "vẽ hình tròn tâm O",
                "render": False,
                "video_quality": "preview",
            },
        )

        body = response.json()
        self.assertIn("Circle(", body["source"])
        self.assertNotIn("a^2 + b^2", body["source"])


if __name__ == "__main__":
    unittest.main()
