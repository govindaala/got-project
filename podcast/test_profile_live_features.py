import tempfile
import unittest
from pathlib import Path

from worker import build_ffmpeg_command, write_live_speaker_panels


class ProfileLiveFeatureTests(unittest.TestCase):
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
