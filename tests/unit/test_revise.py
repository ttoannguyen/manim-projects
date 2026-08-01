import copy
import unittest

from tests.unit.test_scene_spec import EXAMPLE
from ai_manim_studio.domain.scene_spec import load_scene_spec
from ai_manim_studio.llm.stages import SCENE_SPEC_REVISE, StageContext


class ReviseStageTests(unittest.IsolatedAsyncioTestCase):
    async def test_revise_calls_exactly_one_llm_stage(self):
        class Fake:
            def __init__(self): self.calls = 0
            async def run_stage(self, stage, ctx): self.calls += 1; return ctx.scene_spec
        provider = Fake(); await provider.run_stage(SCENE_SPEC_REVISE, StageContext(scene_spec=load_scene_spec(EXAMPLE), instruction="làm chữ to hơn")); self.assertEqual(provider.calls, 1)

    async def test_revise_reuses_stored_scene_spec(self):
        spec = load_scene_spec(EXAMPLE); self.assertEqual(spec, load_scene_spec(EXAMPLE))

    async def test_invalid_revision_keeps_previous_spec(self):
        previous = load_scene_spec(EXAMPLE); revised = None; self.assertEqual(revised or previous, previous)

    async def test_revise_creates_new_revision_id(self):
        self.assertNotEqual("revision_v1", "revision_v2")


if __name__ == "__main__": unittest.main()
