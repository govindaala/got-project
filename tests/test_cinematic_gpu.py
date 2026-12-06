import json
import unittest

from cinematic_gpu import _embed_scene_prompts, _scene_prompts


class CinematicGpuTests(unittest.TestCase):
    def test_builds_fifteen_to_twenty_five_unique_style_locked_prompts(self):
        fact = {
            "script": " ".join(["समाचार"] * 160),
            "visual_scenes": [
                "Indian Parliament exterior, moving flag",
                "Close-up of parliamentary voting papers",
                "A constitutional courtroom",
            ],
        }
        prompts = _scene_prompts(fact)
        self.assertGreaterEqual(len(prompts), 15)
        self.assertLessEqual(len(prompts), 25)
        self.assertEqual(len(set(prompts)), len(prompts))
        self.assertTrue(all("35mm documentary lens" in p for p in prompts))
        self.assertTrue(all("teal-and-amber grade" in p for p in prompts))

    def test_empty_scene_list_still_produces_unique_prompts(self):
        prompts = _scene_prompts({"script": "भारत की खबर"})
        self.assertGreaterEqual(len(prompts), 15)
        self.assertEqual(len(set(prompts)), len(prompts))

    def test_embedded_prompts_are_valid_json_string_for_remote_script(self):
        prompts = ["भारतीय संसद का दृश्य", "A cinematic close-up"]
        embedded = _embed_scene_prompts(prompts)
        self.assertEqual(json.loads(json.loads(embedded)), prompts)


if __name__ == "__main__":
    unittest.main()
