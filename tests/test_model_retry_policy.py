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


class GeminiOnlyAlternatingRoutingTests(unittest.TestCase):
    def test_every_task_uses_the_same_two_models_in_fixed_order(self):
        expected = [
            ("gemini", "gemini-3.5-flash-lite"),
            ("gemini", "gemini-3.5-flash"),
        ]
        with patch.dict(os.environ, {"GEMINI_API_KEY": "g-key"}, clear=True):
            for task in ("research_review", "narration", "storyboard",
                         "image_prompt", "image_prompt_review",
                         "image_prompt_revision", "qa"):
                with self.subTest(task=task):
                    self.assertEqual(pipeline._model_routes(task), expected)

    def test_routes_do_not_depend_on_nvidia_or_other_provider_keys(self):
        with patch.dict(os.environ, {
            "GEMINI_API_KEY": "g-key",
            "NVIDIA_API_KEY": "n-key",
            "ZAI_API_KEY": "z-key",
            "MISTRAL_API_KEY": "m-key",
        }, clear=True):
            routes = [route for task in ("research_review", "narration", "storyboard",
                      "image_prompt", "image_prompt_review", "image_prompt_revision", "qa")
                      for route in pipeline._model_routes(task)]
        self.assertEqual(routes, [
            ("gemini", "gemini-3.5-flash-lite"),
            ("gemini", "gemini-3.5-flash"),
        ])


if __name__ == "__main__":
    unittest.main()
