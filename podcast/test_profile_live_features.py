import tempfile
import unittest
from pathlib import Path

from worker import build_ffmpeg_command, write_live_speaker_panels


class ProfileLiveFeatureTests(unittest.TestCase):
    def test_each_speaker_has_an_independent_hindi_panel(self):
        with tempfile.TemporaryDirectory() as folder:
            write_live_speaker_panels([
                {"speaker": "GEMINI", "hindi_text": "यह जेमिनी का अनुवाद है।"},
                {"speaker": "NVIDIA", "hindi_text": "यह एनवीडिया का अनुवाद है।"},
            ], folder)
            gemini = (Path(folder) / "gemini_hindi.txt").read_text(encoding="utf-8")
            nvidia = (Path(folder) / "nvidia_hindi.txt").read_text(encoding="utf-8")
            self.assertIn("जेमिनी", gemini)
            self.assertNotIn("एनवीडिया", gemini)
            self.assertIn("एनवीडिया", nvidia)
            self.assertNotIn("जेमिनी", nvidia)

    def test_ffmpeg_live_filter_reads_both_reloading_caption_files(self):
        with tempfile.TemporaryDirectory() as folder:
            command = build_ffmpeg_command(
                ["rtmp://example.invalid/live/key"],
                "cover.png",
                playback_speed=1.0,
                overlay_dir=folder,
            )
            vf = command[command.index("-vf") + 1]
            self.assertIn("gemini_hindi.txt", vf)
            self.assertIn("nvidia_hindi.txt", vf)
            self.assertEqual(vf.count("reload=1"), 2)


if __name__ == "__main__":
    unittest.main()
