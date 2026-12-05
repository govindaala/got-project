import unittest

from kaggle_cogvideox_preflight import REMOTE_PREFLIGHT


class CogVideoXPreflightTests(unittest.TestCase):
    def test_preflight_is_strictly_non_generating(self):
        self.assertIn('"weights_downloaded": False', REMOTE_PREFLIGHT)
        self.assertIn('"inference_started": False', REMOTE_PREFLIGHT)
        self.assertIn('"video_rendered": False', REMOTE_PREFLIGHT)
        self.assertNotIn('from_pretrained(', REMOTE_PREFLIGHT)
        self.assertNotIn('export_to_video', REMOTE_PREFLIGHT)
        self.assertNotIn('pipe(', REMOTE_PREFLIGHT)

    def test_preflight_checks_cuda_and_pipeline_import(self):
        self.assertIn('torch.cuda.is_available()', REMOTE_PREFLIGHT)
        self.assertIn('from diffusers import CogVideoXPipeline', REMOTE_PREFLIGHT)
        self.assertIn('report["cuda_compute_test"]', REMOTE_PREFLIGHT)


if __name__ == "__main__":
    unittest.main()
