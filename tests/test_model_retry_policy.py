import os
import unittest
from unittest.mock import MagicMock, patch

import z_image_base_pipeline as pipeline


class ModelRetryPolicyTests(unittest.TestCase):
    def test_switches_after_three_failures_and_succeeds_on_next_model(self):
        first = MagicMock()
        first.models.generate_content.side_effect = RuntimeError("provider overloaded")
        first.close = MagicMock()
        second = MagicMock()
        second.models.generate_content.return_value.text = '{"ok": true}'
        second.close = MagicMock()

        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline, "_model_routes", return_value=[
                 ("gemini", "model-one"), ("gemini", "model-two")
             ]), \
             patch.object(pipeline, "_gemini_client", side_effect=[first, first, first, second]), \
             patch.object(pipeline.time, "sleep") as sleep:
            value, model = pipeline._generate_json("test", "UNIT", "storyboard")

        self.assertEqual(value, {"ok": True})
        self.assertEqual(model, "model-two")
        self.assertEqual(first.models.generate_content.call_count, 3)
        self.assertEqual(second.models.generate_content.call_count, 1)
        self.assertEqual(sleep.call_count, 0)
        self.assertEqual(first.close.call_count, 3)
        self.assertEqual(second.close.call_count, 1)

    def test_gemini_client_has_no_explicit_request_timeout(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline.genai, "Client") as client:
            pipeline._gemini_client()
        self.assertEqual(client.call_args.kwargs, {"api_key": "test-key"})


class FastGeminiNvidiaRoutingTests(unittest.TestCase):
    def test_task_routes_are_short_and_task_specific(self):
        env = {"GEMINI_API_KEY": "g-key", "NVIDIA_API_KEY": "n-key", "ZAI_API_KEY": "z-key"}
        expected = {
            "research_review": [("gemini", "gemini-3.5-flash-lite"), ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b")],
            "narration": [("gemini", "gemini-3.8-flash"), ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b")],
            "storyboard": [("gemini", "gemini-3.8-flash"), ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b")],
            "image_prompt": [("gemini", "gemini-3.5-flash-lite"), ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b")],
            "image_prompt_review": [("nvidia", "nvidia/nemotron-3.5-super-vl-120b-a12b"), ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b")],
            "image_prompt_revision": [("gemini", "gemini-3.5-flash-lite"), ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b")],
            "qa": [("nvidia", "nvidia/nemotron-3.5-super-vl-120b-a12b"), ("gemini", "gemini-3.8-flash")],
        }
        with patch.dict(os.environ, env, clear=True):
            for task, routes in expected.items():
                with self.subTest(task=task):
                    self.assertEqual(pipeline._model_routes(task), routes)

    def test_routes_filter_unconfigured_provider(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "g-key"}, clear=True):
            self.assertEqual(pipeline._model_routes("storyboard"), [("gemini", "gemini-3.8-flash")])

    def test_step5_and_zai_are_not_in_production_routes(self):
        env = {"GEMINI_API_KEY": "g-key", "NVIDIA_API_KEY": "n-key", "ZAI_API_KEY": "z-key"}
        with patch.dict(os.environ, env, clear=True):
            routes = [route for task in ("research_review", "narration", "storyboard", "image_prompt", "image_prompt_review", "image_prompt_revision", "qa")
                      for route in pipeline._model_routes(task)]
        self.assertFalse(any(provider == "zai" or "step-5" in model for provider, model in routes))


if __name__ == "__main__":
    unittest.main()
