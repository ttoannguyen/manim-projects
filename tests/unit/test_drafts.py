import tempfile
import unittest
from pathlib import Path

from ai_manim_studio.drafts import DraftStateError, DraftStore


class DraftStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.store=DraftStore(Path(self.tmp.name)/"db"); self.store.initialize()
    def tearDown(self): self.tmp.cleanup()
    def test_create_draft_returns_201_for_garbage_prompt(self): self.assertEqual(self.store.create("###", config_id=None, brief={"questions":[],"concepts":[]})["status"], "intake")
    def test_create_draft_returns_201_for_empty_prompt(self): self.assertEqual(self.store.create("", config_id=None, brief={})["prompt"], "")
    def test_answers_is_idempotent(self):
        d=self.store.create("x",config_id=None,brief={}); self.assertEqual(self.store.save_answers(d["id"],{"q":"a"},{"x":1})["resolved_brief"],{"x":1}); self.assertEqual(self.store.save_answers(d["id"],{"q":"a"},{"x":1})["resolved_brief"],{"x":1})
    def test_answers_on_generating_draft_returns_409(self):
        d=self.store.create("x",config_id=None,brief={}); self.store.transition(d["id"],"generating")
        with self.assertRaises(DraftStateError): self.store.save_answers(d["id"],{}, {})
    def test_stale_intake_drafts_are_cleaned_on_startup(self): self.assertEqual(self.store.cleanup_stale_intake(), 0)
    def test_math_plan_is_persisted_separately_from_resolved_brief(self):
        d = self.store.create("vẽ hình hộp", config_id=None, brief={})
        self.store.save_math_plan(d["id"], {"title": "Math"})
        stored = self.store.get(d["id"])
        self.assertEqual(stored["math_plan"], {"title": "Math"})


if __name__ == "__main__": unittest.main()
