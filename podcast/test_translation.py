import unittest
from unittest.mock import Mock, patch

import translation


class LiveHindiTranslationTests(unittest.TestCase):
    def setUp(self):
        translation._TRANSLATOR = None

    def tearDown(self):
        translation._TRANSLATOR = None

    @patch("translation._gemini_translation")
    def test_prefers_gemini_for_natural_hindi_captions(self, gemini):
        gemini.return_value = "लोकतंत्र में जवाबदेही और पारदर्शिता बहुत महत्वपूर्ण हैं।"
        result = translation.translate_english_to_hindi("Accountability and transparency matter in a democracy.")
        self.assertEqual(result, gemini.return_value)
        gemini.assert_called_once()

    @patch("translation._argos_translation")
    @patch("translation.time.sleep")
    @patch("translation._gemini_translation")
    def test_falls_back_to_local_argos_when_gemini_unavailable(self, gemini, sleep, argos):
        gemini.side_effect = RuntimeError("provider unavailable")
        argos.return_value = "यह स्थानीय अनुवाद है।"
        result = translation.translate_english_to_hindi("This is a local fallback translation.")
        self.assertEqual(result, argos.return_value)
        self.assertEqual(gemini.call_count, 2)
        argos.assert_called_once()
        sleep.assert_called_once_with(2)

    @patch("translation._gemini_translation")
    def test_empty_input_does_not_call_provider(self, gemini):
        self.assertEqual(translation.translate_english_to_hindi("  "), "")
        gemini.assert_not_called()

    def test_rejects_output_without_devanagari(self):
        with self.assertRaises(ValueError):
            translation._clean_translation("This is still English.")

    def test_accepts_hindi_with_common_english_proper_nouns(self):
        self.assertEqual(
            translation._clean_translation("Gemini ने इस विषय पर स्पष्ट जवाब दिया।"),
            "Gemini ने इस विषय पर स्पष्ट जवाब दिया।",
        )


if __name__ == "__main__":
    unittest.main()
