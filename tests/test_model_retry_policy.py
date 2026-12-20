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
