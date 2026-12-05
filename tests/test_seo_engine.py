import unittest

from seo_engine import build_youtube_metadata


class SEOEngineTests(unittest.TestCase):
    def setUp(self):
        self.fact = {
            "topic": "परिसीमन और भारतीय संघवाद",
            "headline": "परिसीमन: राज्यों का प्रतिनिधित्व कैसे बचेगा?",
            "script": "भारत में परिसीमन और लोकसभा सीटों के बंटवारे पर बहस है। संघवाद और राज्यों का प्रतिनिधित्व अहम सवाल हैं।",
            "source": "https://prsindia.org/example",
        }

    def test_generates_complete_metadata(self):
        data = build_youtube_metadata(self.fact)
        self.assertTrue(data["title"])
        self.assertLessEqual(len(data["title"]), 100)
        self.assertIn(self.fact["source"], data["description"])
        self.assertGreater(len(data["tags"]), 0)
        self.assertEqual(data["categoryId"], "25")
        self.assertEqual(data["defaultLanguage"], "hi")

    def test_tags_respect_youtube_limit(self):
        data = build_youtube_metadata(self.fact)
        self.assertLessEqual(sum(len(tag) for tag in data["tags"]) + len(data["tags"]) - 1, 500)

    def test_empty_script_is_rejected(self):
        with self.assertRaises(ValueError):
            build_youtube_metadata({"topic": "भारत", "headline": "भारत की खबर", "script": ""})

    def test_unrelated_trending_keyword_is_not_injected(self):
        data = build_youtube_metadata(self.fact)
        joined = " ".join(data["tags"]).casefold()
        self.assertNotIn("cricket", joined)
        self.assertNotIn("viral", joined)


if __name__ == "__main__":
    unittest.main()
