from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ai_manim_studio.jobs import JobStore


class JobStoreTests(unittest.TestCase):
    def test_persists_progress_result_and_logs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            store = JobStore(Path(temporary_dir) / "app.db")
            store.initialize()
            job = store.create()
            store.update(
                job["id"],
                status="running",
                stage="planning",
                progress=20,
            )
            store.log(job["id"], "info", "planning", "Creating SceneSpec")
            store.update(
                job["id"],
                status="completed",
                stage="completed",
                progress=100,
                result={"source": "generated"},
            )

            persisted = store.get(job["id"])

            self.assertEqual(persisted["status"], "completed")
            self.assertEqual(persisted["progress"], 100)
            self.assertEqual(persisted["result"], {"source": "generated"})
            self.assertEqual(persisted["logs"][-1]["message"], "Creating SceneSpec")

    def test_fails_orphaned_jobs_after_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            store = JobStore(Path(temporary_dir) / "app.db")
            store.initialize()
            orphaned = store.create()

            count = store.fail_incomplete_jobs("Backend restarted.")

            persisted = store.get(orphaned["id"])
            self.assertEqual(count, 1)
            self.assertEqual(persisted["status"], "failed")
            self.assertEqual(persisted["stage"], "interrupted")
            self.assertEqual(persisted["progress"], 100)
            self.assertEqual(persisted["error"], "Backend restarted.")
            self.assertEqual(persisted["logs"][-1]["level"], "error")


if __name__ == "__main__":
    unittest.main()
