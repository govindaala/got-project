import json
import os
import unittest
from unittest.mock import patch

from cinematic_gpu import _embed_scene_prompts, _scene_prompts, generate_cinematic_scenes


class CinematicGpuTests(unittest.TestCase):
    def test_builds_at_least_fifteen_scene_prompts(self):
        fact = {
            "visual_scenes": [
                "Indian Parliament exterior, moving flag",
                "Close-up of parliamentary voting papers",
                "A constitutional courtroom",
            ]
        }
        prompts = _scene_prompts(fact)
        self.assertGreaterEqual(len(prompts), 15)
        self.assertEqual(len(set(prompts)), len(prompts))

    def test_embedded_prompts_are_valid_json_string_for_remote_script(self):
        prompts = ["भारतीय संसद का दृश्य", "A cinematic close-up"]
        embedded = _embed_scene_prompts(prompts)
        self.assertEqual(json.loads(json.loads(embedded)), prompts)

    def test_gpu_generation_fails_closed_without_kaggle_credentials(self):
        with patch.dict(os.environ, {"KAGGLE_USERNAME": "", "KAGGLE_API_TOKEN": ""}, clear=False):
            with self.assertRaisesRegex(RuntimeError, "KAGGLE_USERNAME"):
                generate_cinematic_scenes({"visual_scenes": []}, "output/ai_scenes")


if __name__ == "__main__":
    unittest.main()
