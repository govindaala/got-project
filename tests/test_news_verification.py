import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from news_engine import select_verified_story


class NewsVerificationTests(unittest.TestCase):
    def item(self, domain, title, official=False, language="hi"):
        return {
            "domain": domain,
            "title": title,
            "published": datetime.now(ZoneInfo("Asia/Kolkata")),
            "official": official,
            "language": language,
            "publisher": domain,
            "summary": "विस्तृत रिपोर्ट में योजना और उसके प्रभाव का विवरण दिया गया है।",
            "url": f"https://{domain}/story",
        }

    def test_rejects_single_non_official_publisher(self):
        with self.assertRaises(RuntimeError):
            select_verified_story([self.item("one.example", "सरकार ने नई किसान योजना घोषित की")])

    def test_accepts_two_independent_matching_publishers(self):
        items = [
            self.item("one.example", "सरकार ने नई किसान योजना घोषित की"),
            self.item("two.example", "सरकार ने नई किसान योजना घोषित की"),
        ]
        selected = select_verified_story(items)
        self.assertEqual(selected["source_count"], 2)

    def test_accepts_official_primary_source(self):
        selected = select_verified_story([
            self.item("pib.gov.in", "सरकार ने नई किसान योजना घोषित की", official=True, language="en")
        ])
        self.assertEqual(selected["source_count"], 1)


if __name__ == "__main__":
    unittest.main()
