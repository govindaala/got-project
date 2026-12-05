import tempfile
import unittest
from pathlib import Path

import open_sora_adapter as adapter


class OpenSoraAdapterTests(unittest.TestCase):
    def test_read_only_identity_and_model_family(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = adapter.inspect_open_sora(root / "checkout", root / "models")
        self.assertEqual(report["model_id"], "hpcai-tech/OpenSora-STDiT-v4")
        self.assertEqual(report["upstream_ref"], "opensora/v1.3")
        self.assertFalse(report["weights_downloaded"])
        self.assertFalse(report["inference_started"])
        self.assertFalse(report["video_rendered"])

    def test_requires_official_inference_script_and_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "checkout"
            (repo / "scripts").mkdir(parents=True)
            (repo / "scripts" / "inference.py").write_text("# fixture")
            config = repo / adapter.CONFIG_RELATIVE_PATH
            config.parent.mkdir(parents=True)
            config.write_text("# fixture")
            report = adapter.inspect_open_sora(repo, root / "models")
        self.assertTrue(report["repo_exists"])
        self.assertTrue(report["inference_script_exists"])
        self.assertTrue(report["config_exists"])
        self.assertFalse(report["pass"])

    def test_missing_checkout_does_not_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing_repo = root / "checkout-does-not-exist"
            report = adapter.inspect_open_sora(missing_repo, root / "weights")
        self.assertFalse(report["repo_exists"])
        self.assertFalse(report["inference_script_exists"])
        self.assertFalse(report["config_exists"])
        self.assertFalse(report["pass"])


if __name__ == "__main__":
    unittest.main()
