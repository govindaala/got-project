import tempfile
import unittest
from pathlib import Path

import open_sora_adapter as adapter


class OpenSoraAdapterTests(unittest.TestCase):
    def test_read_only_identity_and_model_family(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = adapter.inspect_open_sora(tmp, Path(tmp) / "models")
        self.assertEqual(report["model_id"], "hpcai-tech/OpenSora-STDiT-v4")
        self.assertEqual(report["upstream_ref"], "opensora/v1.3")
        self.assertFalse(report["weights_downloaded"])
        self.assertFalse(report["inference_started"])
        self.assertFalse(report["video_rendered"])

    def test_requires_official_inference_script_and_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts" / "inference.py").write_text("# fixture")
            config = root / adapter.CONFIG_RELATIVE_PATH
            config.parent.mkdir(parents=True)
            config.write_text("# fixture")
            report = adapter.inspect_open_sora(root, root / "models")
        self.assertTrue(report["inference_script_exists"])
        self.assertTrue(report["config_exists"])
        self.assertFalse(report["pass"])

    def test_missing_checkout_does_not_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = adapter.inspect_open_sora(tmp, Path(tmp) / "weights")
        self.assertFalse(report["repo_exists"])
        self.assertFalse(report["pass"])


if __name__ == "__main__":
    unittest.main()
