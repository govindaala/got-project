import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import latentsync_adapter as adapter


class LatentSyncAdapterTests(unittest.TestCase):
    def test_defaults_are_read_only_and_target_15(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = adapter.inspect_latentsync(tmp, tmp)
        self.assertEqual(report["model_id"], "ByteDance/LatentSync-1.5")
        self.assertFalse(report["weights_downloaded"])
        self.assertFalse(report["inference_started"])
        self.assertFalse(report["video_rendered"])

    def test_requires_upstream_repo_script_and_both_checkpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "inference.sh").write_text("#!/bin/sh")
            (root / "checkpoints" / "whisper").mkdir(parents=True)
            (root / "checkpoints" / "whisper" / "tiny.pt").write_bytes(b"fixture")
            (root / "checkpoints" / "whisper" / "tiny.pt").write_bytes(b"test")
            report = adapter.inspect_latentsync(root, root / "checkpoints")
        self.assertEqual(report["missing_checkpoints"], ["latentsync_unet.pt"])
        self.assertFalse(report["pass"])

    def test_reports_missing_checkpoint_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = adapter.inspect_latentsync(tmp, Path(tmp) / "checkpoints")
        self.assertIn("latentsync_unet.pt", report["missing_checkpoints"])
        self.assertIn("whisper/tiny.pt", report["missing_checkpoints"])


if __name__ == "__main__":
    unittest.main()
