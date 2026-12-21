import os
import unittest
from unittest.mock import MagicMock, patch
import z_image_base_pipeline as pipeline


class ModelRetryPolicyTests(unittest.TestCase):
    def test_cycles_lite_three_times_then_flash_three_times_then_lite(self):
        failed = MagicMock()
        failed.models.generate_content.side_effect = RuntimeError("provider overloaded")
        succeeded = MagicMock()
        succeeded.models.generate_content.return_value.text = '{"ok": true}'
        clients = [failed, failed, failed, failed, failed, failed, succeeded]
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline, "_gemini_client", side_effect=clients):
            value, model = pipeline._generate_json("test", "UNIT", "storyboard")
        self.assertEqual(value, {"ok": True})
        self.assertEqual(model, "gemini-3.5-flash-lite")
        self.assertEqual(failed.models.generate_content.call_count, 6)
        self.assertEqual(succeeded.models.generate_content.call_count, 1)

    def test_permanent_http_error_does_not_blacklist_model(self):
        client = MagicMock()
        error = RuntimeError("unauthorized")
        error.code = 401
        success = MagicMock()
        success.models.generate_content.return_value.text = '{"ok": true}'
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline, "_gemini_client", side_effect=[client, client, client, client, client, client, success]):
            client.models.generate_content.side_effect = error
            value, model = pipeline._generate_json("test", "AUTH", "storyboard")
        self.assertEqual(value, {"ok": True})
        self.assertEqual(model, "gemini-3.5-flash-lite")

    def test_gemini_client_has_no_explicit_request_timeout(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline.genai, "Client") as client:
            pipeline._gemini_client()
        self.assertEqual(client.call_args.kwargs, {"api_key": "test-key"})


class GeminiOnlyRoutingTests(unittest.TestCase):
    def test_every_task_uses_the_same_two_models_in_order(self):
        expected = [("gemini", "gemini-3.5-flash-lite"), ("gemini", "gemini-3.5-flash")]
        for task in ("research_review", "narration", "storyboard", "image_prompt",
                     "image_prompt_review", "image_prompt_revision", "qa"):
            with self.subTest(task=task):
                self.assertEqual(pipeline._model_routes(task), expected)

    def test_nvidia_and_other_provider_keys_are_not_required(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "g-key", "NVIDIA_API_KEY": "", "MISTRAL_API_KEY": "m-key"}, clear=True):
            self.assertEqual(pipeline._model_routes("storyboard"),
                [("gemini", "gemini-3.5-flash-lite"), ("gemini", "gemini-3.5-flash")])


if __name__ == "__main__":
    unittest.main()
