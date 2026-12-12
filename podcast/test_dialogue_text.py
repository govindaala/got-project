import json
import unittest

from worker import parse_turn, spoken_turn_is_complete, split_tts_text


class HindiDialogueTextTests(unittest.TestCase):
    def test_valid_json_turn_is_extracted(self):
        speech = "यह पूरा हिंदी संवाद है जिसमें दोनों वक्ताओं की बात का संदर्भ है और हर वाक्य स्वाभाविक रूप से आगे बढ़ता है। " * 3
        parsed, query = parse_turn(json.dumps({"speech": speech, "search_query": ""}, ensure_ascii=False))
        self.assertEqual(parsed, speech.strip())
        self.assertEqual(query, "")

    def test_half_open_json_speech_is_rejected(self):
        parsed, _ = parse_turn('{"speech":"यह उत्तर बीच में कट गया है और इसका अंतिम वाक्य अधूरा')
        self.assertEqual(parsed, "")

    def test_closed_speech_can_be_recovered_from_missing_json_brace(self):
        speech = "यह पूरा उत्तर है।"
        parsed, _ = parse_turn('{"speech":' + json.dumps(speech, ensure_ascii=False))
        self.assertEqual(parsed, speech)

    def test_sentence_clipped_or_short_turn_is_rejected(self):
        self.assertFalse(spoken_turn_is_complete("यह उत्तर अभी अधूरा है और"))
        self.assertFalse(spoken_turn_is_complete("छोटा उत्तर।"))

    def test_complete_long_turn_is_accepted(self):
        speech = ("यह एक पूरा और स्पष्ट हिंदी वाक्य है जो चर्चा को आगे बढ़ाता है। " * 6).strip()
        self.assertTrue(spoken_turn_is_complete(speech))

    def test_tts_chunks_preserve_all_text(self):
        speech = ("यह हिंदी वाक्य है। " * 120).strip()
        chunks = split_tts_text(speech, max_chars=150)
        self.assertTrue(all(len(chunk) <= 150 for chunk in chunks))
        self.assertEqual(" ".join(chunks), speech)


if __name__ == "__main__":
    unittest.main()
