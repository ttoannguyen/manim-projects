import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from ai_manim_studio.intake.brief import _has_real_implications, normalize_brief
from ai_manim_studio.intake.defaults import _neutral_concept, passthrough_brief
from ai_manim_studio.llm.providers import _strict_response_schema
from ai_manim_studio.llm.prompts import CREATIVE_BRIEF_SYSTEM_PROMPT
from ai_manim_studio.llm.stages import CREATIVE_BRIEF, StageContext, load_stage_schema


def brief() -> dict:
    return {
        "verdict": "ok", "interpretation": "Dựng video.", "assumptions": [],
        "questions": [{"id": "focus", "question": "Chọn cách.", "kind": "single", "options": [
            {"id": "a", "label": "Một", "implication": "Video có bước giải thích thứ nhất."},
            {"id": "b", "label": "Hai", "implication": "Video có bước giải thích thứ hai."}], "default_option_id": "a"}],
        "concepts": [_neutral_concept("dựng video")],
    }


class CreativeBriefTests(unittest.TestCase):
    def test_strict_schema_is_valid(self):
        Draft202012Validator.check_schema(_strict_response_schema(load_stage_schema(CREATIVE_BRIEF)))

    def test_no_bare_array_null_union(self):
        def visit(value):
            if isinstance(value, dict):
                self.assertFalse(isinstance(value.get("type"), list) and "array" in value["type"] and "null" in value["type"])
                for child in value.values(): visit(child)
            elif isinstance(value, list):
                for child in value: visit(child)
        visit(_strict_response_schema(load_stage_schema(CREATIVE_BRIEF)))

    def test_default_option_always_exists(self):
        value = brief(); value["questions"][0]["default_option_id"] = "missing"
        normalize_brief(value, StageContext(prompt="x")); self.assertEqual(value["questions"][0]["default_option_id"], "a")

    def test_duplicate_ids_are_dropped(self):
        value = brief(); value["questions"].append(copy.deepcopy(value["questions"][0])); value["questions"][0]["options"].append(copy.deepcopy(value["questions"][0]["options"][0]))
        normalize_brief(value, StageContext(prompt="x")); self.assertEqual(len(value["questions"]), 1); self.assertEqual(len(value["questions"][0]["options"]), 2)

    def test_paraphrased_implication_drops_question(self):
        value = brief(); value["questions"][0]["options"][0]["implication"] = "Một"
        self.assertFalse(_has_real_implications(value["questions"][0]))

    def test_empty_concepts_gets_neutral_concept(self):
        value = brief(); value["concepts"] = []; normalize_brief(value, StageContext(prompt="x")); self.assertTrue(value["concepts"])

    def test_unknown_verdict_becomes_ambiguous(self):
        value = brief(); value["verdict"] = "unknown"; normalize_brief(value, StageContext(prompt="x")); self.assertEqual(value["verdict"], "ambiguous")

    def test_passthrough_brief_is_schema_valid(self):
        value = passthrough_brief(StageContext(prompt="dựng video")); self.assertFalse(list(Draft202012Validator(load_stage_schema(CREATIVE_BRIEF)).iter_errors(value)))

    def test_brief_prompt_is_topic_neutral(self):
        lowered = CREATIVE_BRIEF_SYSTEM_PROMPT.casefold(); self.assertNotIn("pythagoras", lowered); self.assertNotIn("tam giác", lowered)


if __name__ == "__main__": unittest.main()
