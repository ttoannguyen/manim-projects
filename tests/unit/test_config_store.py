from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from ai_manim_studio.config_store import (
    ConfigStoreError,
    LLMConfigStore,
    SecretBox,
)


class LLMConfigStoreTests(unittest.TestCase):
    def test_api_key_is_encrypted_and_never_in_public_config(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            root = Path(temporary_dir)
            store = LLMConfigStore(
                root / "app.db",
                SecretBox(root / "llm-config.key"),
            )
            store.initialize()

            public = store.create(
                name="Groq test",
                provider="groq",
                base_url="https://api.groq.com/openai/v1",
                storyboard_model="openai/gpt-oss-20b",
                api_key="gsk_super_secret",
                is_active=True,
            )

            self.assertTrue(public.has_api_key)
            self.assertNotIn("api_key", public.to_public_dict())
            secret = store.get(public.id, include_secret=True)
            self.assertEqual(secret.api_key, "gsk_super_secret")

            with closing(sqlite3.connect(root / "app.db")) as connection:
                encrypted = connection.execute(
                    "SELECT encrypted_api_key FROM llm_configs WHERE id = ?",
                    (public.id,),
                ).fetchone()[0]
            self.assertNotIn("gsk_super_secret", encrypted)

    def test_active_config_cannot_be_deleted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            root = Path(temporary_dir)
            store = LLMConfigStore(
                root / "app.db",
                SecretBox(root / "llm-config.key"),
            )
            store.initialize()
            config = store.create(
                name="Demo",
                provider="demo",
                base_url="",
                storyboard_model="deterministic-demo",
                api_key=None,
                is_active=True,
            )

            with self.assertRaisesRegex(ConfigStoreError, "đang active"):
                store.delete(config.id)

    def test_novita_requires_official_openai_base_url(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            root = Path(temporary_dir)
            store = LLMConfigStore(
                root / "app.db",
                SecretBox(root / "llm-config.key"),
            )
            store.initialize()

            with self.assertRaisesRegex(ConfigStoreError, "Novita"):
                store.create(
                    name="Novita",
                    provider="novita",
                    base_url="https://api.openai.com/v1",
                    storyboard_model="deepseek/deepseek-v4-flash-0731",
                    api_key="novita-key",
                )

            config = store.create(
                name="Novita",
                provider="novita",
                base_url="https://api.novita.ai/openai",
                storyboard_model="deepseek/deepseek-v4-flash-0731",
                api_key="novita-key",
            )
            self.assertEqual(config.provider, "novita")

            legacy_config = store.create(
                name="Novita REST",
                provider="novita",
                base_url="https://api.novita.ai/openai/v1",
                storyboard_model="qwen/qwen3-235b-a22b-instruct-2507",
                api_key="novita-key",
            )
            self.assertEqual(
                legacy_config.base_url,
                "https://api.novita.ai/openai/v1",
            )

    def test_novita_accepts_an_alternate_official_api_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            root = Path(temporary_dir)
            store = LLMConfigStore(
                root / "app.db",
                SecretBox(root / "llm-config.key"),
            )
            store.initialize()

            config = store.create(
                name="Novita custom path",
                provider="novita",
                base_url="https://api.novita.ai/custom/v2",
                storyboard_model="future/model",
                api_key="novita-key",
            )

            self.assertEqual(
                config.base_url,
                "https://api.novita.ai/custom/v2",
            )

    def test_deepseek_accepts_only_its_official_api_domain(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            root = Path(temporary_dir)
            store = LLMConfigStore(
                root / "app.db",
                SecretBox(root / "llm-config.key"),
            )
            store.initialize()

            with self.assertRaisesRegex(ConfigStoreError, "DeepSeek"):
                store.create(
                    name="DeepSeek sai endpoint",
                    provider="deepseek",
                    base_url="https://api.novita.ai/openai",
                    storyboard_model="deepseek-v4-flash",
                    api_key="deepseek-key",
                )

            config = store.create(
                name="DeepSeek",
                provider="deepseek",
                base_url="https://api.deepseek.com",
                storyboard_model="deepseek-v4-flash",
                api_key="deepseek-key",
            )

            self.assertEqual(config.provider, "deepseek")


if __name__ == "__main__":
    unittest.main()
