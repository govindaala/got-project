import tempfile
import unittest
from pathlib import Path

from worker import (build_ffmpeg_command, write_live_speaker_panels, available_ai_providers,
                    choose_next_speaker, provider_model_candidates, generate_complete_speech)


class ProfileLiveFeatureTests(unittest.TestCase):
    def test_provider_roster_includes_only_configured_ai_apis(self):
        import os
        from unittest.mock import patch
        values = {
            "GEMINI_API_KEY": "g", "NVIDIA_API_KEY": "n",
            "GROQ_API_KEY": "q", "ZAI_API_KEY": "z", "OPENROUTER_API_KEY": "o", "META_MODEL_API_KEY": "m",
        }
        with patch.dict(os.environ, values, clear=True):
            self.assertEqual(available_ai_providers(), ["GEMINI", "NVIDIA"])
        with patch.dict(os.environ, {"NVIDIA_API_KEY": "n"}, clear=True):
            self.assertEqual(available_ai_providers(), ["NVIDIA"])

    def test_provider_model_candidates_use_primary_then_fallbacks(self):
        import os
        from unittest.mock import patch
        with patch.dict(os.environ, {
            "ZAI_MODEL": "glm-primary",
            "ZAI_MODELS": "glm-secondary,glm-tertiary",
        }, clear=True):
            self.assertEqual(
                provider_model_candidates("ZAI"),
                ["glm-primary", "glm-secondary", "glm-tertiary", "glm-4.5-flash", "glm-4.7-flash", "glm-4.6v-flash"],
            )

    def test_speech_generation_tries_next_model_after_invalid_output(self):
        from unittest.mock import patch
        valid = (
            '{"speech":"This is a complete contribution with enough words to pass the spoken '
            'turn validation. It responds to the previous point, adds context, and explains '
            'why the evidence should be checked carefully before reaching a conclusion.","search_query":""}'
        )
        with patch.dict("os.environ", {}, clear=True), \
             patch("worker.provider_model_candidates", return_value=["bad-model", "good-model"]), \
             patch("worker.provider_text", side_effect=["{invalid json", valid]) as call:
            speech, query = generate_complete_speech("ZAI", "Discuss the issue", [])
            self.assertIn("complete contribution", speech)
            self.assertEqual(query, "")
            self.assertEqual([x.kwargs["model"] for x in call.call_args_list], ["bad-model", "good-model"])
            self.assertEqual(__import__("os").environ["ZAI_MODEL"], "good-model")

    def test_moderator_selects_next_available_speaker(self):
        from unittest.mock import patch
        with patch("worker.provider_text", return_value='{"next_speaker":"META"}'):
            self.assertEqual(
                choose_next_speaker(1, ["GEMINI", "NVIDIA", "META"], "GEMINI",
                                    [{"speaker": "GEMINI", "text": "A point."}]),
                "META",
            )

    def test_moderator_scheduler_falls_back_when_response_is_invalid(self):
        from unittest.mock import patch
        with patch("worker.provider_text", side_effect=RuntimeError("temporary outage")):
            self.assertEqual(
                choose_next_speaker(1, ["GEMINI", "NVIDIA", "META"], "GEMINI",
                                    [{"speaker": "GEMINI", "text": "A point."}]),
                "NVIDIA",
            )

    def test_live_caption_overlay_replaces_speaker_and_text_together(self):
        with tempfile.TemporaryDirectory() as folder:
            write_live_speaker_panels([
                {"speaker": "GEMINI", "hindi_text": "यह जेमिनी का अनुवाद है।"},
                {"speaker": "NVIDIA", "hindi_text": "यह एनवीडिया का अनुवाद है।"},
            ], folder)
            speaker = (Path(folder) / "current_speaker.txt").read_text(encoding="utf-8")
            hindi = (Path(folder) / "current_hindi.txt").read_text(encoding="utf-8")
            self.assertEqual(speaker, "NVIDIA")
            self.assertIn("एनवीडिया", hindi)
            self.assertNotIn("जेमिनी", hindi)

    def test_ffmpeg_live_filter_reads_one_reloading_caption_and_speaker(self):
        with tempfile.TemporaryDirectory() as folder:
            command = build_ffmpeg_command(
                ["rtmp://example.invalid/live/key"],
                "cover.png",
                playback_speed=1.0,
                overlay_dir=folder,
            )
            vf = command[command.index("-vf") + 1]
            self.assertIn("current_speaker.txt", vf)
            self.assertIn("current_hindi.txt", vf)
            self.assertNotIn("gemini_hindi.txt", vf)
            self.assertNotIn("nvidia_hindi.txt", vf)
            self.assertEqual(vf.count("reload=1"), 2)


if __name__ == "__main__":
    unittest.main()
