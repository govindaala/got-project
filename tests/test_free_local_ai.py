import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cinematic_visuals import generate_news_stills
from editorial import edit_news_story


class FreeLocalAITests(unittest.TestCase):
    def test_editor_without_local_ollama_keeps_source_draft(self):
        story = {
            "headline": "शीर्षक",
            "script": "मूल स्क्रिप्ट",
            "verification": {"sources": []},
        }
        with patch.dict(os.environ, {"LOCAL_LLM_MODEL": ""}, clear=True):
            self.assertEqual(edit_news_story(story)["script"], "मूल स्क्रिप्ट")

    def test_missing_local_image_model_returns_offline_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            story = {"visual_scenes": ["cinematic parliament scene"]}
            with patch.dict(os.environ, {"LOCAL_IMAGE_MODEL_PATH": str(Path(temp) / "missing")}):
                self.assertEqual(generate_news_stills(story, temp), [])


if __name__ == "__main__":
    unittest.main()
