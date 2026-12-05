import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cogvideox_adapter as adapter


class CogVideoXAdapterTests(unittest.TestCase):
    def test_preflight_is_read_only_and_model_identity_is_correct(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = adapter.inspect_cogvideox(tmp)
        self.assertEqual(report["model_id"], "zai-org/CogVideoX-2b")
        self.assertFalse(report["weights_downloaded"])
        self.assertFalse(report["inference_started"])
        self.assertFalse(report["video_rendered"])

    def test_local_model_layout_is_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "model_index.json").write_text("{}")
            report = adapter.inspect_cogvideox(root)
        self.assertTrue(report["model_index_exists"])
        self.assertFalse(report["pass"])

    def test_inference_disabled_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "disabled"):
                adapter.generate_cogvideox("test", "out.mp4")


if __name__ == "__main__":
    unittest.main()
