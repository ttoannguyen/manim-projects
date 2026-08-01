"""Persistent local generation jobs and user-visible event logs."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator


class JobNotFoundError(LookupError):
    """Raised when a generation job does not exist."""


class JobStore:
    """Store local job progress, result and bounded logs in SQLite."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS generation_jobs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    progress INTEGER NOT NULL,
                    result_json TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS generation_job_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    level TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    message TEXT NOT NULL,
                    FOREIGN KEY (job_id) REFERENCES generation_jobs(id)
                        ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_job_logs_job_id
                    ON generation_job_logs(job_id, id);
                """
            )

    def create(self) -> dict[str, Any]:
        job_id = f"job_{uuid.uuid4().hex}"
        now = self._now()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO generation_jobs (
                    id, status, stage, progress, created_at, updated_at
                ) VALUES (?, 'queued', 'queued', 0, ?, ?)
                """,
                (job_id, now, now),
            )
        self.log(job_id, "info", "queued", "Job đã được đưa vào hàng đợi.")
        return self.get(job_id)

    def fail_incomplete_jobs(self, reason: str) -> int:
        """Fail jobs whose in-process worker disappeared after a restart."""

        now = self._now()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id FROM generation_jobs
                WHERE status IN ('queued', 'running')
                """
            ).fetchall()
            for row in rows:
                connection.execute(
                    """
                    UPDATE generation_jobs
                    SET status = 'failed', stage = 'interrupted',
                        progress = 100, error_message = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (reason, now, row["id"]),
                )
                connection.execute(
                    """
                    INSERT INTO generation_job_logs (
                        job_id, created_at, level, stage, message
                    ) VALUES (?, ?, 'error', 'interrupted', ?)
                    """,
                    (row["id"], now, reason),
                )
        return len(rows)

    def update(
        self,
        job_id: str,
        *,
        status: str,
        stage: str,
        progress: int,
        result: dict[str, Any] | None = None,
        error_message: str | None = None,
    ) -> None:
        progress = max(0, min(100, progress))
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE generation_jobs
                SET status = ?, stage = ?, progress = ?, result_json = ?,
                    error_message = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    stage,
                    progress,
                    json.dumps(result, ensure_ascii=False) if result else None,
                    error_message,
                    self._now(),
                    job_id,
                ),
            )
            if cursor.rowcount == 0:
                raise JobNotFoundError(job_id)

    def log(self, job_id: str, level: str, stage: str, message: str) -> None:
        safe_message = message[-4000:]
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO generation_job_logs (
                    job_id, created_at, level, stage, message
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (job_id, self._now(), level, stage, safe_message),
            )
            connection.execute(
                """
                DELETE FROM generation_job_logs
                WHERE job_id = ? AND id NOT IN (
                    SELECT id FROM generation_job_logs
                    WHERE job_id = ?
                    ORDER BY id DESC
                    LIMIT 200
                )
                """,
                (job_id, job_id),
            )

    def get(self, job_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            job = connection.execute(
                "SELECT * FROM generation_jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
            if job is None:
                raise JobNotFoundError(job_id)
            logs = connection.execute(
                """
                SELECT created_at, level, stage, message
                FROM generation_job_logs
                WHERE job_id = ?
                ORDER BY id
                """,
                (job_id,),
            ).fetchall()
        return {
            "id": job["id"],
            "status": job["status"],
            "stage": job["stage"],
            "progress": job["progress"],
            "result": json.loads(job["result_json"]) if job["result_json"] else None,
            "error": job["error_message"],
            "created_at": job["created_at"],
            "updated_at": job["updated_at"],
            "logs": [dict(item) for item in logs],
        }

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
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
