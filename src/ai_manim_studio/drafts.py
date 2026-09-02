"""SQLite persistence and state transitions for conversational intake drafts."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator


class DraftNotFoundError(LookupError):
    """Raised when a draft id does not exist."""


class DraftStateError(RuntimeError):
    """Raised when a draft transition is not allowed."""


_ALLOWED: dict[str, set[str]] = {
    "intake": {"ready", "generating", "failed"},
    "ready": {"ready", "generating", "failed"},
    "generating": {"done", "failed"},
    "done": {"generating"},
    "failed": {"generating"},
}


class DraftStore:
    """Store immutable brief inputs and mutable draft state in SQLite."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS drafts (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    config_id TEXT,
                    brief_json TEXT,
                    answers_json TEXT,
                    resolved_brief_json TEXT,
                    math_plan_json TEXT,
                    scene_spec_json TEXT,
                    latest_job_id TEXT,
                    latest_revision_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_drafts_updated
                    ON drafts(updated_at DESC);
                """
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(drafts)")}
            if "math_plan_json" not in columns:
                connection.execute("ALTER TABLE drafts ADD COLUMN math_plan_json TEXT")

    def create(self, prompt: str, *, config_id: str | None, brief: dict[str, Any]) -> dict[str, Any]:
        draft_id = f"draft_{uuid.uuid4().hex}"
        now = self._now()
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO drafts
                (id,status,prompt,config_id,brief_json,created_at,updated_at)
                VALUES (?, 'intake', ?, ?, ?, ?, ?)""",
                (draft_id, prompt, config_id, json.dumps(brief, ensure_ascii=False), now, now),
            )
        return self.get(draft_id)

    def get(self, draft_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
        if row is None:
            raise DraftNotFoundError(draft_id)
        return self._public(row)

    def transition(self, draft_id: str, target: str) -> dict[str, Any]:
        draft = self.get(draft_id)
        current = draft["status"]
        if target not in _ALLOWED.get(current, set()):
            raise DraftStateError(f"Draft đang ở trạng thái {current}, không thể chuyển sang {target}.")
        with self._connect() as connection:
            connection.execute("UPDATE drafts SET status=?, updated_at=? WHERE id=?", (target, self._now(), draft_id))
        return self.get(draft_id)

    def save_answers(self, draft_id: str, answers: object, resolved: dict[str, Any]) -> dict[str, Any]:
        draft = self.get(draft_id)
        if draft["status"] not in {"intake", "ready"}:
            raise DraftStateError(f"Draft đang ở trạng thái {draft['status']}, không thể trả lời.")
        with self._connect() as connection:
            connection.execute(
                "UPDATE drafts SET status='ready', answers_json=?, resolved_brief_json=?, updated_at=? WHERE id=?",
                (json.dumps(answers if isinstance(answers, dict) else {}, ensure_ascii=False), json.dumps(resolved, ensure_ascii=False), self._now(), draft_id),
            )
        return self.get(draft_id)

    def save_math_plan(self, draft_id: str, math_plan: dict[str, Any]) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE drafts SET math_plan_json=?, updated_at=? WHERE id=?",
                (json.dumps(math_plan, ensure_ascii=False), self._now(), draft_id),
            )

    def save_job(self, draft_id: str, job_id: str) -> None:
        with self._connect() as connection:
            connection.execute("UPDATE drafts SET latest_job_id=?, updated_at=? WHERE id=?", (job_id, self._now(), draft_id))

    def save_result(self, draft_id: str, *, status: str, scene_spec: dict[str, Any] | None = None, revision_id: str | None = None) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE drafts SET status=?, scene_spec_json=?, latest_revision_id=?, updated_at=? WHERE id=?",
                (status, json.dumps(scene_spec, ensure_ascii=False) if scene_spec is not None else None, revision_id, self._now(), draft_id),
            )

    def cleanup_stale_intake(self, *, older_than_days: int = 7) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=older_than_days)
        with self._connect() as connection:
            cursor = connection.execute("DELETE FROM drafts WHERE status='intake' AND updated_at < ?", (cutoff.isoformat(),))
            return cursor.rowcount

    @staticmethod
    def _public(row: sqlite3.Row) -> dict[str, Any]:
        def decode(name: str) -> Any:
            value = row[name]
            return json.loads(value) if value else None

        return {
            "id": row["id"], "status": row["status"], "prompt": row["prompt"], "config_id": row["config_id"],
            "brief": decode("brief_json"), "answers": decode("answers_json"), "resolved_brief": decode("resolved_brief_json"),
            "math_plan": decode("math_plan_json"),
            "scene_spec": decode("scene_spec_json"), "latest_job_id": row["latest_job_id"], "latest_revision_id": row["latest_revision_id"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
        }

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()
