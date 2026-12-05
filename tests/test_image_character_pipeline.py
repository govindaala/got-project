import unittest

from image_character_pipeline import build_character_bible


class CharacterBibleTests(unittest.TestCase):
    def test_default_bible_is_non_identifiable_and_stable(self):
        bible = build_character_bible({"visual_scenes": ["scene one"]})
        self.assertEqual(bible["identity_lock"], "prompt_level_only")
        self.assertEqual(len(bible["characters"]), 1)
        self.assertIn("non-identifiable", bible["characters"][0]["description"])

    def test_supplied_characters_are_preserved(self):
        characters = [{"id": "host", "description": "same fictional host"}]
        self.assertEqual(build_character_bible({"characters": characters})["characters"], characters)


if __name__ == "__main__":
    unittest.main()
