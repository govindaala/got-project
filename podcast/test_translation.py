import unittest
from unittest.mock import Mock, patch

import translation


class OfflineTranslationTests(unittest.TestCase):
    def setUp(self):
        translation._TRANSLATOR = None

    def tearDown(self):
        translation._TRANSLATOR = None

    @patch("translation._load_translation_model")
    def test_uses_local_translator_and_returns_devanagari(self, load_model):
        translator = Mock()
        translator.translate.return_value = "यह हिंदी अनुवाद है।"
        load_model.return_value = translator
        result = translation.translate_english_to_hindi("This is an English sentence.")
        self.assertEqual(result, "यह हिंदी अनुवाद है।")
        load_model.assert_called_once()
        translator.translate.assert_called_once_with("This is an English sentence.")

    @patch("translation.time.sleep")
    @patch("translation._load_translation_model")
    def test_retries_model_load_then_succeeds(self, load_model, sleep):
        translator = Mock()
        translator.translate.return_value = "अनुवाद सफल हुआ।"
        load_model.side_effect = [RuntimeError("temporary model download error"), translator]
        result = translation.translate_english_to_hindi("Translation succeeded.")
        self.assertEqual(result, "अनुवाद सफल हुआ।")
        self.assertEqual(load_model.call_count, 2)
        sleep.assert_called_once()

    def test_empty_input_does_not_load_model(self):
        with patch("translation._load_translation_model") as load_model:
            self.assertEqual(translation.translate_english_to_hindi("  "), "")
            load_model.assert_not_called()


if __name__ == "__main__":
    unittest.main()
