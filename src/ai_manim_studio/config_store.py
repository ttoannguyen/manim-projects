"""SQLite-backed LLM configuration storage with encrypted credentials."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

from cryptography.fernet import Fernet, InvalidToken


class ConfigStoreError(ValueError):
    """Raised for invalid or missing LLM configuration data."""


@dataclass(frozen=True)
class LLMConfig:
    id: str
    name: str
    provider: str
    base_url: str
    storyboard_model: str
    is_active: bool
    has_api_key: bool
    api_key_hint: str | None
    created_at: str
    updated_at: str
    math_model: str | None = None
    scene_model: str | None = None
    review_model: str | None = None

    def to_public_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LLMConfigSecret:
    config: LLMConfig
    api_key: str | None


class SecretBox:
    """Encrypt small secrets using a persistent, local master key."""

    def __init__(
        self,
        key_path: str | Path,
        *,
        key_from_environment: str | None = None,
    ) -> None:
        configured_key = key_from_environment or os.getenv("AI_MANIM_CONFIG_KEY")
        if configured_key:
            key = configured_key.encode("ascii")
        else:
            key = self._load_or_create_key(Path(key_path))
        try:
            self._fernet = Fernet(key)
        except (ValueError, TypeError) as exc:
            raise ConfigStoreError(
                "AI_MANIM_CONFIG_KEY không phải Fernet key hợp lệ."
            ) from exc

    @staticmethod
    def _load_or_create_key(path: Path) -> bytes:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            return path.read_bytes().strip()
        except FileNotFoundError:
            key = Fernet.generate_key()
            try:
                descriptor = os.open(
                    path,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                    0o600,
                )
            except FileExistsError:
                return path.read_bytes().strip()
            with os.fdopen(descriptor, "wb") as key_file:
                key_file.write(key + b"\n")
            return key

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError) as exc:
            raise ConfigStoreError(
                "Không thể giải mã API key. Kiểm tra master key của ứng dụng."
            ) from exc


class LLMConfigStore:
    """Persist provider settings while keeping API keys encrypted at rest."""

    _PROVIDERS = {
        "demo",
        "groq",
        "novita",
        "deepseek",
        "openrouter",
        "openai_compatible",
        "gemini",
    }

    def __init__(self, database_path: str | Path, secret_box: SecretBox) -> None:
        self.database_path = Path(database_path)
        self.secret_box = secret_box

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS llm_configs (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    provider TEXT NOT NULL,
                    base_url TEXT NOT NULL,
                    storyboard_model TEXT NOT NULL,
                    encrypted_api_key TEXT,
                    api_key_hint TEXT,
                    is_active INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(llm_configs)")}
            for name in ("math_model", "scene_model", "review_model"):
                if name not in columns:
                    connection.execute(f"ALTER TABLE llm_configs ADD COLUMN {name} TEXT")

    def ensure_demo_config(self) -> None:
        with self._connect() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM llm_configs"
            ).fetchone()[0]
        if count == 0:
            self.create(
                name="Demo local",
                provider="demo",
                base_url="",
                storyboard_model="deterministic-demo",
                api_key=None,
                is_active=True,
            )

    def list(self) -> list[LLMConfig]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM llm_configs
                ORDER BY is_active DESC, updated_at DESC
                """
            ).fetchall()
        return [self._public(row) for row in rows]

    def get(self, config_id: str, *, include_secret: bool = False) -> LLMConfigSecret:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM llm_configs WHERE id = ?",
                (config_id,),
            ).fetchone()
        if row is None:
            raise ConfigStoreError(f"Không tìm thấy cấu hình LLM: {config_id}")
        api_key = None
        if include_secret and row["encrypted_api_key"]:
            api_key = self.secret_box.decrypt(row["encrypted_api_key"])
        return LLMConfigSecret(self._public(row), api_key)

    def get_active(self, *, include_secret: bool = False) -> LLMConfigSecret:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM llm_configs WHERE is_active = 1 LIMIT 1"
            ).fetchone()
        if row is None:
            raise ConfigStoreError("Chưa có cấu hình LLM active.")
        api_key = None
        if include_secret and row["encrypted_api_key"]:
            api_key = self.secret_box.decrypt(row["encrypted_api_key"])
        return LLMConfigSecret(self._public(row), api_key)

    def create(
        self,
        *,
        name: str,
        provider: str,
        base_url: str,
        storyboard_model: str,
        api_key: str | None,
        is_active: bool = False,
        math_model: str | None = None,
        scene_model: str | None = None,
        review_model: str | None = None,
    ) -> LLMConfig:
        self._validate(name, provider, base_url, storyboard_model, api_key)
        config_id = f"llm_{uuid.uuid4().hex}"
        now = datetime.now(UTC).isoformat()
        encrypted_key = self.secret_box.encrypt(api_key) if api_key else None
        hint = self._key_hint(api_key)
        try:
            with self._connect() as connection:
                if is_active:
                    connection.execute("UPDATE llm_configs SET is_active = 0")
                connection.execute(
                    """
                    INSERT INTO llm_configs (
                        id, name, provider, base_url, storyboard_model, math_model, scene_model, review_model,
                        encrypted_api_key, api_key_hint, is_active,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        config_id,
                        name.strip(),
                        provider,
                        base_url.rstrip("/"),
                        storyboard_model.strip(),
                        math_model.strip() if math_model else None,
                        scene_model.strip() if scene_model else None,
                        review_model.strip() if review_model else None,
                        encrypted_key,
                        hint,
                        int(is_active),
                        now,
                        now,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise ConfigStoreError("Tên cấu hình LLM đã tồn tại.") from exc
        return self.get(config_id).config

    def update(
        self,
        config_id: str,
        *,
        name: str,
        provider: str,
        base_url: str,
        storyboard_model: str,
        api_key: str | None,
        replace_api_key: bool,
        math_model: str | None = None,
        scene_model: str | None = None,
        review_model: str | None = None,
    ) -> LLMConfig:
        existing = self.get(config_id, include_secret=False)
        effective_key = api_key if replace_api_key else (
            "stored-key" if existing.config.has_api_key else None
        )
        self._validate(name, provider, base_url, storyboard_model, effective_key)
        now = datetime.now(UTC).isoformat()
        fields: list[Any] = [
            name.strip(),
            provider,
            base_url.rstrip("/"),
            storyboard_model.strip(),
            math_model.strip() if math_model else None,
            scene_model.strip() if scene_model else None,
            review_model.strip() if review_model else None,
            now,
        ]
        key_sql = ""
        if replace_api_key:
            key_sql = ", encrypted_api_key = ?, api_key_hint = ?"
            fields.extend(
                [
                    self.secret_box.encrypt(api_key) if api_key else None,
                    self._key_hint(api_key),
                ]
            )
        fields.append(config_id)
        try:
            with self._connect() as connection:
                connection.execute(
                    f"""
                    UPDATE llm_configs
                    SET name = ?, provider = ?, base_url = ?,
                        storyboard_model = ?, math_model = ?, scene_model = ?, review_model = ?, updated_at = ?
                        {key_sql}
                    WHERE id = ?
                    """,
                    fields,
                )
        except sqlite3.IntegrityError as exc:
            raise ConfigStoreError("Tên cấu hình LLM đã tồn tại.") from exc
        return self.get(config_id).config

    def activate(self, config_id: str) -> LLMConfig:
        self.get(config_id)
        now = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("UPDATE llm_configs SET is_active = 0")
            connection.execute(
                """
                UPDATE llm_configs
                SET is_active = 1, updated_at = ?
                WHERE id = ?
                """,
                (now, config_id),
            )
        return self.get(config_id).config

    def delete(self, config_id: str) -> None:
        config = self.get(config_id).config
        if config.is_active:
            raise ConfigStoreError(
                "Không thể xóa cấu hình đang active. Hãy activate cấu hình khác trước."
            )
        with self._connect() as connection:
            connection.execute("DELETE FROM llm_configs WHERE id = ?", (config_id,))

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

    @classmethod
    def _validate(
        cls,
        name: str,
        provider: str,
        base_url: str,
        storyboard_model: str,
        api_key: str | None,
    ) -> None:
        if not name.strip() or len(name.strip()) > 100:
            raise ConfigStoreError("Tên cấu hình phải có từ 1 đến 100 ký tự.")
        if provider not in cls._PROVIDERS:
            raise ConfigStoreError(f"Provider không được hỗ trợ: {provider}")
        if not storyboard_model.strip():
            raise ConfigStoreError("Storyboard model không được để trống.")
        if provider != "demo" and not base_url.startswith(("https://", "http://")):
            raise ConfigStoreError("Base URL phải bắt đầu bằng http:// hoặc https://.")
        if provider != "demo" and not api_key:
            raise ConfigStoreError("Provider này cần API key.")
        if provider == "openrouter" and not base_url.startswith(
            "https://openrouter.ai/api/v1"
        ):
            raise ConfigStoreError(
                "OpenRouter phải dùng Base URL https://openrouter.ai/api/v1."
            )
        normalized_base_url = base_url.rstrip("/")
        if provider == "novita" and not (
            normalized_base_url == "https://api.novita.ai"
            or normalized_base_url.startswith("https://api.novita.ai/")
        ):
            raise ConfigStoreError(
                "Novita phải dùng endpoint thuộc https://api.novita.ai/."
            )
        if provider == "deepseek" and not (
            normalized_base_url == "https://api.deepseek.com"
            or normalized_base_url.startswith("https://api.deepseek.com/")
        ):
            raise ConfigStoreError(
                "DeepSeek phải dùng endpoint thuộc https://api.deepseek.com/."
            )

    @staticmethod
    def _key_hint(api_key: str | None) -> str | None:
        if not api_key:
            return None
        digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:8]
        return f"sha256:{digest}"

    @staticmethod
    def _public(row: sqlite3.Row) -> LLMConfig:
        return LLMConfig(
            id=row["id"],
            name=row["name"],
            provider=row["provider"],
            base_url=row["base_url"],
            storyboard_model=row["storyboard_model"],
            is_active=bool(row["is_active"]),
            has_api_key=bool(row["encrypted_api_key"]),
            api_key_hint=row["api_key_hint"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            math_model=row["math_model"],
            scene_model=row["scene_model"],
            review_model=row["review_model"],
        )
