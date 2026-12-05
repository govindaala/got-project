import json
import tempfile
import unittest
from pathlib import Path

from sdxl_turbo_preflight import inspect_model


class SDXLTurboPreflightTests(unittest.TestCase):
    def test_missing_model_fails_without_generation(self):
        report = inspect_model("/definitely/not/a/model")
        self.assertFalse(report["pass"])
        self.assertFalse(report["weights_downloaded"])
        self.assertFalse(report["inference_started"])
        self.assertFalse(report["image_rendered"])

    def test_valid_local_model_layout_passes_without_loading_weights(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "model_index.json").write_text(json.dumps({
                "_class_name": "StableDiffusionXLPipeline",
                "unet": ["diffusers", "UNet2DConditionModel"],
                "vae": ["diffusers", "AutoencoderKL"],
                "scheduler": ["diffusers", "EulerDiscreteScheduler"],
            }))
            for component in ("unet", "vae", "scheduler"):
                (root / component).mkdir()
            report = inspect_model(root)
            self.assertTrue(report["model_layout_valid"])
            self.assertEqual(set(report["components"]), {"unet", "vae", "scheduler"})
            self.assertIn("diffusers_version", report)
            self.assertFalse(report["inference_started"])
            self.assertFalse(report["image_rendered"])


if __name__ == "__main__":
    unittest.main()
