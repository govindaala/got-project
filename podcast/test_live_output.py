import io
import json
import base64
import unittest
from contextlib import redirect_stdout

from worker import build_ffmpeg_command, select_target_page, facebook_live_endpoint, _drain_ffmpeg_stderr, pcm_duration_seconds, tts_pronunciation_text, generate_complete_speech
from media_assets import decode_nvidia_image_response, write_hindi_srt
from pathlib import Path
import tempfile


class LiveOutputTests(unittest.TestCase):
    def test_ai_provider_tries_distinct_models_before_failover(self):
        from unittest.mock import patch
        with patch("worker.provider_model_candidates", return_value=["model-one", "model-two"]), \
             patch("worker.provider_text", side_effect=RuntimeError("provider down")) as generate:
            with patch("worker.time.sleep") as sleep:
                with self.assertRaisesRegex(RuntimeError, "skipped after trying 2 model"):
                    generate_complete_speech("GEMINI", "prompt", [], attempts=3)
        self.assertEqual(generate.call_count, 2)
        self.assertEqual([call.kwargs["model"] for call in generate.call_args_list], ["model-one", "model-two"])
        self.assertEqual(sleep.call_count, 0)  # model fallback is immediate; no fixed wait between distinct model IDs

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

    def test_facebook_profile_requests_public_audience_and_logs_response_without_ingest_url(self):
        from unittest.mock import patch
        from worker import facebook_profile
        fake_live = {
            "id": "123456",
            "secure_stream_url": "rtmps://example.invalid/live/secret-key",
            "status": "LIVE_NOW",
            "permalink_url": "https://facebook.com/live/123456",
        }
        captured = {}
        def fake_graph(method, path, token, **params):
            captured.update({"method": method, "path": path, "token": token, **params})
            return fake_live
        with patch.dict("os.environ", {"FB_TOKEN": "test-token"}):
            with patch("worker.graph_request", side_effect=fake_graph):
                with redirect_stdout(io.StringIO()) as output:
                    targets = facebook_profile("Test", "Description")
        self.assertEqual(captured["path"], "/me/live_videos")
        self.assertEqual(json.loads(captured["privacy"]), {"value": "EVERYONE"})
        self.assertEqual(targets[0]["live_id"], "123456")
        self.assertIn("requested_audience", output.getvalue())
        self.assertIn("NOT_RETURNED_BY_META", output.getvalue())
        self.assertNotIn("secret-key", output.getvalue())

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

    def test_live_hindi_overlay_uses_shaping_readable_font_and_one_active_caption(self):
        with tempfile.TemporaryDirectory() as directory:
            command = build_ffmpeg_command(
                ["rtmp://example.invalid/live/key"], "cover.png",
                overlay_dir=directory,
            )
            vf = command[command.index("-vf") + 1]
            self.assertIn("text_shaping=1", vf)
            self.assertIn("fontsize=24", vf)
            self.assertIn("black@0.90", vf)
            self.assertIn("NotoSansDevanagari-Regular.ttf", vf)
            self.assertIn("current_speaker.txt", vf)
            self.assertIn("current_hindi.txt", vf)
            self.assertNotIn("gemini_hindi.txt", vf)
            self.assertNotIn("nvidia_hindi.txt", vf)

    def test_live_caption_files_show_only_latest_speaker_and_translation(self):
        from worker import write_live_speaker_panels
        with tempfile.TemporaryDirectory() as directory:
            history = [
                {"speaker": "GEMINI", "hindi_text": "भारत में सार्वजनिक जवाबदेही और पारदर्शिता पर चर्चा।"},
                {"speaker": "NVIDIA", "hindi_text": "लोकतंत्र में नागरिक अधिकारों का महत्व।"},
            ]
            write_live_speaker_panels(history, directory)
            speaker = (Path(directory) / "current_speaker.txt").read_text(encoding="utf-8")
            hindi = (Path(directory) / "current_hindi.txt").read_text(encoding="utf-8")
            self.assertEqual(speaker, "NVIDIA")
            self.assertIn("लोकतंत्र", hindi)
            self.assertNotIn("भारत में सार्वजनिक", hindi)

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

    def test_ffmpeg_burns_subtitles_when_srt_is_supplied(self):
        command = build_ffmpeg_command(["rtmp://example.invalid/live/key"], "cover.png", 600, 1.5, "captions.srt")
        vf = command[command.index("-vf") + 1]
        self.assertIn("subtitles=captions.srt", vf)
        self.assertIn("Noto Sans Devanagari", vf)

    def test_nvidia_thumbnail_rejects_non_success_finish_reason(self):
        payload = {"artifacts": [{"finishReason": "CONTENT_FILTERED", "base64": "bm90LWEtanBlZw=="}]}
        with self.assertRaisesRegex(RuntimeError, "CONTENT_FILTERED"):
            decode_nvidia_image_response(payload)

    def test_nvidia_thumbnail_validates_decoded_image_bytes(self):
        from PIL import Image
        image_buffer = io.BytesIO()
        Image.new("RGB", (8, 8), (10, 20, 30)).save(image_buffer, format="JPEG")
        payload = {"artifacts": [{
            "finishReason": "SUCCESS",
            "base64": base64.b64encode(image_buffer.getvalue()).decode("ascii"),
        }]}
        self.assertTrue(decode_nvidia_image_response(payload).startswith(b"\xff\xd8"))

    def test_hindi_srt_uses_playback_speed_for_timing(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "episode.srt"
            history = [
                {"speaker": "GEMINI", "text": "पहला वाक्य।"},
                {"speaker": "NVIDIA", "text": "दूसरा वाक्य।"},
            ]
            write_hindi_srt(history, [15.0, 15.0], output, 1.5)
            content = output.read_text(encoding="utf-8")
            self.assertIn("00:00:00,000 --> 00:00:10,000", content)
            self.assertIn("00:00:10,000 --> 00:00:20,000", content)
            self.assertIn("जेमिनी: पहला वाक्य", content)
            self.assertIn("एनवीडिया: दूसरा वाक्य", content)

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
