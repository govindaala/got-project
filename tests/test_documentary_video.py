import tempfile
import unittest
from pathlib import Path

from documentary_video import split_sentences, _srt_timestamp, FPS, WIDTH, HEIGHT


class DocumentaryRendererTests(unittest.TestCase):
    def test_hindi_sentence_splitting(self):
        parts = split_sentences("पहला वाक्य। दूसरा सवाल? तीसरा!")
        self.assertEqual(parts, ["पहला वाक्य।", "दूसरा सवाल?", "तीसरा!"])

    def test_sentence_without_punctuation(self):
        self.assertEqual(split_sentences("भारत का लोकतंत्र"), ["भारत का लोकतंत्र"])

    def test_output_profile_is_vertical_480p_at_24fps(self):
        self.assertEqual((WIDTH, HEIGHT, FPS), (480, 854, 24))

    def test_srt_timestamp(self):
        self.assertEqual(_srt_timestamp(65.432), "00:01:05,432")


if __name__ == "__main__":
    unittest.main()
