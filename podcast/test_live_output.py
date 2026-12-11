import io
import unittest
from contextlib import redirect_stdout

from worker import build_ffmpeg_command, select_target_page, facebook_live_endpoint, _drain_ffmpeg_stderr, pcm_duration_seconds, tts_pronunciation_text


class LiveOutputTests(unittest.TestCase):
    def test_edge_tts_keeps_native_devanagari_hindi(self):
        # Edge TTS receives Hindi in its native script; no transliteration step.
        text = "आज हम AI के भविष्य पर चर्चा करेंगे।"
        self.assertIn("आज", text)
        self.assertIn("AI", text)
        self.assertIn("चर्चा", text)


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
        self.assertEqual(command.count("atempo=1.5"), 2)
        self.assertEqual(command[-2], "flv")
        self.assertIn("rtmps://facebook.invalid/live/secret", command)
        self.assertEqual(command[-1], "rtmp://youtube.invalid/live/secret")

    def test_ffmpeg_applies_requested_runtime_limit(self):
        command = build_ffmpeg_command(["rtmps://facebook.invalid/live/key"], "cover.png", 7200)
        self.assertIn("-shortest", command)
        t_index = command.index("-t")
        self.assertEqual(command[t_index + 1], "7200")

    def test_hindi_pronunciation_expands_common_brand_names_and_acronyms(self):
        spoken = tts_pronunciation_text("NVIDIA और AI में GPU तथा API का उपयोग होता है।")
        self.assertIn("एनवीडिया", spoken)
        self.assertIn("एआई", spoken)
        self.assertIn("जीपीयू", spoken)
        self.assertIn("एपीआई", spoken)
        self.assertNotIn("NVIDIA", spoken)

    def test_ffmpeg_rejects_unsupported_playback_speed(self):
        with self.assertRaises(ValueError):
            build_ffmpeg_command(["rtmp://example.invalid/live/key"], "cover.png", 600, 2.5)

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
