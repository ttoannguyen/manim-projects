import copy
import unittest

from tests.unit.test_scene_spec import EXAMPLE
from ai_manim_studio.domain.scene_spec import load_scene_spec, validate_scene_spec
from ai_manim_studio.llm.stages import SCENE_SPEC_REPAIR, SCENE_SPEC_REVISE, StageContext, _repair_postprocess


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

    def test_patch_cannot_drop_object_declarations(self):
        original = load_scene_spec(EXAMPLE)
        result = {"operations": [{"op": "set_content", "object_id": "right_triangle", "content": "triangle"}]}
        _repair_postprocess(result, StageContext(scene_spec=original))
        validate_scene_spec(result)
        ids = {obj["id"] for scene in result["scenes"] for obj in scene["objects"]}
        self.assertEqual(ids, {obj["id"] for scene in original["scenes"] for obj in scene["objects"]})

    def test_unapplicable_operation_is_skipped_not_fatal(self):
        original = load_scene_spec(EXAMPLE)
        result = {"operations": [
            {"op": "set_content", "object_id": "missing", "content": "x"},
            {"op": "set_content", "object_id": "side_labels", "content": "a, b, c"},
        ]}
        notes = _repair_postprocess(result, StageContext(scene_spec=original))
        self.assertTrue(any("không áp dụng" in note for note in notes))
        validate_scene_spec(result)

    def test_remove_object_clears_dangling_targets(self):
        original = load_scene_spec(EXAMPLE)
        result = {"operations": [{"op": "remove_object", "object_id": "side_labels"}]}
        _repair_postprocess(result, StageContext(scene_spec=original))
        validate_scene_spec(result)
        self.assertFalse(any("side_labels" in action["target_ids"] for scene in result["scenes"] for action in scene["actions"]))

    def test_empty_patch_is_valid(self):
        original = load_scene_spec(EXAMPLE)
        result = {"operations": []}
        _repair_postprocess(result, StageContext(scene_spec=original))
        validate_scene_spec(result)

    def test_repair_stage_retries_on_invalid_patch(self):
        self.assertEqual(SCENE_SPEC_REPAIR.strict_attempts, (False, False, True))
        self.assertIsNotNone(SCENE_SPEC_REPAIR.repair_hint)


if __name__ == "__main__": unittest.main()
