import unittest
from unittest.mock import patch

from editorial import edit_news_story


class EditorialTests(unittest.TestCase):
    def test_without_api_key_keeps_source_based_draft(self):
        story = {"headline": "शीर्षक", "script": "मूल स्क्रिप्ट", "verification": {"sources": []}}
        with patch.dict("os.environ", {}, clear=True):
            result = edit_news_story(story)
        self.assertEqual(result["script"], "मूल स्क्रिप्ट")
        self.assertNotIn("ai_editor", result)


if __name__ == "__main__":
    unittest.main()
