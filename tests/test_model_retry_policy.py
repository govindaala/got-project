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
        self.assertEqual(sleep.call_args_list, [unittest.mock.call(10), unittest.mock.call(10)])
        self.assertEqual(first.close.call_count, 3)
        self.assertEqual(second.close.call_count, 1)

    def test_gemini_transport_timeout_is_120_seconds(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline.genai, "Client") as client:
            pipeline._gemini_client()
        kwargs = client.call_args.kwargs
        self.assertEqual(kwargs["http_options"].timeout, 120_000)


if __name__ == "__main__":
    unittest.main()


class FreeModelRoutingTests(unittest.TestCase):
    def test_routes_rank_free_models_and_filter_unconfigured_providers(self):
        env = {
            "GEMINI_API_KEY": "g-key",
            "NVIDIA_API_KEY": "n-key",
            "ZAI_API_KEY": "z-key",
        }
        with patch.dict(os.environ, env, clear=True):
            routes = pipeline._model_routes("storyboard")
        self.assertEqual(routes[0], ("gemini", "gemini-3.8-flash"))
        self.assertEqual(routes[1], ("nvidia", "stepfun-ai/step-5-preview"))
        self.assertEqual(routes[2], ("zai", "glm-4.7-flash"))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "g-key"}, clear=True):
            self.assertTrue(all(provider == "gemini" for provider, _ in pipeline._model_routes("storyboard")))

    def test_zai_uses_official_compatible_endpoint(self):
        response = MagicMock()
        response.json.return_value = {"choices": [{"message": {"content": '{"ok": true}'}}]}
        response.raise_for_status.return_value = None
        with patch.dict(os.environ, {"ZAI_API_KEY": "z-key"}, clear=True), \\
             patch.object(pipeline, "_model_routes", return_value=[("zai", "glm-4.7-flash")]), \\
             patch.object(pipeline.requests, "post", return_value=response) as post:
            value, model = pipeline._generate_json("test", "ZAI_UNIT", "storyboard")
        self.assertEqual(value, {"ok": True})
        self.assertEqual(model, "glm-4.7-flash")
        self.assertEqual(post.call_args.args[0], "https://api.z.ai/api/paas/v4/chat/completions")
