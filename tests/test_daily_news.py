import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from news_engine import select_verified_story
from hardware import ffmpeg_encoder_args


class NewsEngineTests(unittest.TestCase):
    def test_requires_two_publishers_or_official_source(self):
        item = {
            "domain": "one.example", "title": "Budget announced for farmers",
            "published": datetime.now(ZoneInfo("Asia/Kolkata")),
            "official": False, "publisher": "One", "summary": "", "url": "https://one.example/a",
        }
        with self.assertRaises(RuntimeError):
            select_verified_story([item])

    def test_accepts_official_primary_source(self):
        item = {
            "domain": "pib.gov.in", "title": "Government announces new scheme",
            "published": datetime.now(ZoneInfo("Asia/Kolkata")),
            "official": True, "publisher": "PIB", "summary": "", "url": "https://pib.gov.in/a",
        }
        self.assertEqual(select_verified_story([item])["source_count"], 1)

    def test_rejects_hotel_seo_story_even_when_two_publishers_repeat_it(self):
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        items = [
            {
                "domain": "one.example", "title": "India hotel booking tips for girls before a trip",
                "published": now, "official": False, "publisher": "One",
                "summary": "Travel hotel booking tips", "url": "https://one.example/a",
            },
            {
                "domain": "two.example", "title": "India hotel booking tips for girls before a trip",
                "published": now, "official": False, "publisher": "Two",
                "summary": "Travel hotel booking tips", "url": "https://two.example/a",
            },
        ]
        with self.assertRaises(RuntimeError):
            select_verified_story(items)

    def test_encoder_args_have_codec(self):
        args = ffmpeg_encoder_args()
        self.assertIn("-c:v", args)


if __name__ == "__main__":
    unittest.main()
