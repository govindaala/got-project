import unittest

from cinematic_gpu import _scene_prompts


class ScenePromptTests(unittest.TestCase):
    def test_long_script_has_no_fixed_25_scene_ceiling(self):
        fact = {
            "topic": "भारतीय लोकतंत्र",
            "script": " ".join(["शब्द"] * 400),
            "visual_scenes": ["Parliament building", "Constitution document"],
        }
        prompts = _scene_prompts(fact)
        self.assertEqual(len(prompts), 58)
        self.assertTrue(all("vertical 9:16 composition" in p for p in prompts))

    def test_short_script_keeps_minimum_visual_coverage(self):
        fact = {
            "topic": "किसान",
            "script": "आज किसानों की बात करते हैं।",
            "visual_scenes": ["Indian farmer in a field"],
        }
        self.assertEqual(len(_scene_prompts(fact)), 15)

    def test_explicit_scene_count_is_respected(self):
        fact = {
            "topic": "संसद",
            "script": "छोटा परीक्षण",
            "visual_scenes": ["Parliament", "Constitution"],
        }
        prompts = _scene_prompts(fact, count=7)
        self.assertEqual(len(prompts), 7)
        self.assertIn("distinct sequence beat 007", prompts[-1])

    def test_missing_visual_prompts_use_topic_seed(self):
        fact = {"topic": "ग्रामीण भारत", "script": "एक छोटी कहानी"}
        prompts = _scene_prompts(fact, count=3)
        self.assertEqual(len(prompts), 3)
        self.assertTrue(all("ग्रामीण भारत" in p for p in prompts))


if __name__ == "__main__":
    unittest.main()
