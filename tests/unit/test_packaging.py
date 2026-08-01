import unittest
from pathlib import Path

from ai_manim_studio.domain.scene_spec import load_schema
from ai_manim_studio.llm.providers import _load_artifact_schema


class PackagingTests(unittest.TestCase):
    def test_schema_resources_are_packaged(self):
        self.assertTrue((Path(__file__).parents[2] / "src/ai_manim_studio/schemas/scene-spec.schema.json").is_file())
        self.assertEqual(len(load_schema()["properties"]), 7)
        self.assertIn("title", _load_artifact_schema("math-plan.schema.json")["properties"])


if __name__ == "__main__": unittest.main()
