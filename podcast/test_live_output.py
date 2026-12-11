import io
import unittest
from contextlib import redirect_stdout

from worker import build_ffmpeg_command, select_target_page, facebook_live_endpoint, _drain_ffmpeg_stderr, pcm_duration_seconds, romanize_hindi_for_tts


class LiveOutputTests(unittest.TestCase):
    def test_romanizes_hindi_for_tts_without_changing_latin_words(self):
        converted = romanize_hindi_for_tts("आज हम AI पर चर्चा करेंगे।")
        self.assertTrue(converted.isascii())
        self.assertIn("AI", converted)
        self.assertNotIn("आज", converted)
        self.assertTrue(converted)

    def test_romanization_keeps_english_only_text_readable(self):
        self.assertEqual(romanize_hindi_for_tts("Artificial Intelligence"), "Artificial Intelligence")
        mixed = romanize_hindi_for_tts("AI के भविष्य पर चर्चा")
        self.assertTrue(mixed.startswith("AI "))
        self.assertNotIn("के", mixed)

    def test_selects_only_the_configured_facebook_page(self):
        pages = [
            {"id": "111", "name": "Other Page"},
            {"id": "300322056968342", "name": "पूजा माटी की"},
        ]
        selected = select_target_page(pages, "300322056968342")
        self.assertEqual(selected["name"], "पूजा माटी की")
        self.assertIsNone(select_target_page(pages, "missing"))

    def test_facebook_live_endpoint_selects_page_or_connected_profile(self):
        self.assertEqual(facebook_live_endpoint("profile"), "/me/live_videos")
        self.assertEqual(
            facebook_live_endpoint("page", "300322056968342"),
            "/300322056968342/live_videos",
        )
        with self.assertRaises(ValueError):
            facebook_live_endpoint("page")

    def test_ffmpeg_uses_explicit_maps_and_independent_flv_outputs(self):
        command = build_ffmpeg_command(
            ["rtmps://facebook.invalid/live/secret", "rtmp://youtube.invalid/live/secret"],
            "cover.png",
        )
        self.assertNotIn("tee", command)
        self.assertEqual(command.count("-map"), 4)
        self.assertEqual(command.count("flv"), 2)
        self.assertEqual(command[-2], "flv")
        self.assertIn("rtmps://facebook.invalid/live/secret", command)
        self.assertEqual(command[-1], "rtmp://youtube.invalid/live/secret")

    def test_ffmpeg_applies_requested_runtime_limit(self):
        command = build_ffmpeg_command(["rtmps://facebook.invalid/live/key"], "cover.png", 7200)
        self.assertIn("-shortest", command)
        t_index = command.index("-t")
        self.assertEqual(command[t_index + 1], "7200")

    def test_pcm_duration_uses_48khz_stereo_s16(self):
        self.assertEqual(pcm_duration_seconds(bytes(192000)), 1.0)

    def test_ffmpeg_error_log_redacts_stream_key_url(self):
        output = io.BytesIO(
            b"Failed URL rtmps://live-api.facebook.invalid/live/stream-key?token=secret\n"
        )
        captured = io.StringIO()
        with redirect_stdout(captured):
            _drain_ffmpeg_stderr(output)
        self.assertNotIn("stream-key", captured.getvalue())
        self.assertNotIn("token=secret", captured.getvalue())
        self.assertIn("[REDACTED_RTMP_URL]", captured.getvalue())


if __name__ == "__main__":
    unittest.main()
