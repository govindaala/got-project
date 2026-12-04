import unittest

from video_engine_manager import engine_catalog, engine_status, plan_video_engine


class VideoEngineManagerTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "primary_broll": {
                "id": "cogvideox-2b", "task": "text-to-video",
                "model_id": "zai-org/CogVideoX-2b",
                "pipeline_class": "CogVideoXPipeline",
                "min_vram_gib": 8, "recommended_vram_gib": 16, "enabled": True
            },
            "video_backends": [
                {"id": "ltx-video-2b", "task": "text-image-to-video",
                 "model_id": "Lightricks/LTX-Video-0.9.8-2B-distilled",
                 "pipeline_class": "LTXPipeline", "min_vram_gib": 8,
                 "recommended_vram_gib": 16, "enabled": True},
                {"id": "wan21-t2v-1.3b", "task": "text-image-to-video",
                 "model_id": "Wan-AI/Wan2.1-T2V-1.3B-Diffusers",
                 "pipeline_class": "WanPipeline", "min_vram_gib": 12,
                 "recommended_vram_gib": 24, "enabled": True},
                {"id": "hunyuanvideo-1.5", "task": "text-to-video",
                 "model_id": "Tencent-Hunyuan/HunyuanVideo-1.5",
                 "pipeline_class": "HunyuanVideo15Pipeline", "min_vram_gib": 12,
                 "recommended_vram_gib": 24, "enabled": False}
            ]
        }

    def test_catalog_contains_registered_backends(self):
        self.assertEqual(set(engine_catalog(self.config)),
                         {"cogvideox-2b", "ltx-video-2b", "wan21-t2v-1.3b", "hunyuanvideo-1.5"})

    def test_default_prefers_enabled_compact_ltx_backend(self):
        plan = plan_video_engine(vram_gib=16, config=self.config)
        self.assertEqual(plan["selected"], "ltx-video-2b")

    def test_selector_uses_preferred_when_it_fits(self):
        plan = plan_video_engine(vram_gib=16, config=self.config, preferred="wan21-t2v-1.3b")
        self.assertEqual(plan["selected"], "wan21-t2v-1.3b")

    def test_selector_skips_disabled_and_under_memory_engines(self):
        plan = plan_video_engine(vram_gib=6, config=self.config)
        self.assertIsNone(plan["selected"])

    def test_selector_falls_back_to_an_enabled_engine(self):
        plan = plan_video_engine(vram_gib=16, config=self.config, preferred="hunyuanvideo-1.5")
        self.assertEqual(plan["selected"], "cogvideox-2b")

    def test_status_reports_registered_but_disabled_models(self):
        status = {row["id"]: row for row in engine_status(self.config)}
        self.assertFalse(status["hunyuanvideo-1.5"]["enabled"])
        self.assertTrue(status["wan21-t2v-1.3b"]["model_id_configured"])


if __name__ == "__main__":
    unittest.main()
