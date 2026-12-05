import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import wan22_adapter as wan


class Wan22AdapterTests(unittest.TestCase):
    def test_identity_and_safe_defaults(self):
        self.assertEqual(wan.MODEL_ID, "Wan-AI/Wan2.2-TI2V-5B-Diffusers")
        self.assertEqual(wan.MIN_SINGLE_GPU_VRAM_GIB, 24.0)
        self.assertEqual(wan.DEFAULT_FRAMES, 121)
        self.assertEqual(wan.DEFAULT_FPS, 24)

    def test_missing_checkpoint_fails_preflight_without_generation(self):
        report = wan.inspect_wan22("/missing/wan22/checkpoint")
        self.assertFalse(report["pass"])
        self.assertFalse(report["weights_downloaded"])
        self.assertFalse(report["model_weights_loaded"])
        self.assertFalse(report["inference_started"])
        self.assertFalse(report["video_rendered"])
        self.assertFalse(report["youtube_upload_attempted"])

    def test_inference_is_disabled_by_default(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "inference is disabled"):
                wan.generate_wan22("test prompt", "out.mp4")

    def test_checkpoint_layout_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "model_index.json").write_text(json.dumps({"_class_name": "WanPipeline"}))
            for name in wan.inspect_wan22.__annotations__.get("return", {}).get("required_subfolders", []):
                (root / name).mkdir()
            report = wan.inspect_wan22(root)
            self.assertTrue(report["model_directory_exists"])
            self.assertTrue(report["model_index_exists"])
            self.assertEqual(report["missing_subfolders"], [])


if __name__ == "__main__":
    unittest.main()
