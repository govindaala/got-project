import os
import unittest
from unittest.mock import patch

from image_sequence_gpu import _prompts, generate_image_scenes


class ImageSequenceTests(unittest.TestCase):
    def test_prompts_follow_script_visual_scenes(self):
        fact = {"topic": "topic", "visual_scenes": ["Scene A", "Scene B"]}
        prompts = _prompts(fact, count=6)
        self.assertEqual(len(prompts), 6)
        self.assertIn("Scene A", prompts[0])
        self.assertIn("Scene B", prompts[1])
        self.assertTrue(all("photorealistic" in p for p in prompts))

    def test_image_generation_fails_closed_without_kaggle_credentials(self):
        with patch.dict(os.environ, {"KAGGLE_USERNAME": "", "KAGGLE_API_TOKEN": ""}, clear=False):
            with self.assertRaisesRegex(RuntimeError, "KAGGLE_USERNAME"):
                generate_image_scenes({"visual_scenes": ["A"]}, "output/ai_images")


if __name__ == "__main__":
    unittest.main()
