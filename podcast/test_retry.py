import unittest
from unittest.mock import Mock, patch

from worker import post_with_retry, _retry_delay_info, split_tts_text


class RetryTests(unittest.TestCase):
    @patch("worker.time.sleep")
    @patch("worker.requests.post")
    def test_retries_503_then_succeeds(self, post, sleep):
        failed = Mock(status_code=503, headers={}, text="temporarily unavailable")
        success = Mock(status_code=200, headers={}, text="{}")
        post.side_effect = [failed, success]
        self.assertIs(post_with_retry("https://example.test", label="TEST"), success)
        self.assertEqual(post.call_count, 2)
        sleep.assert_called_once()

    @patch("worker.time.sleep")
    @patch("worker.requests.post")
    def test_does_not_retry_bad_request(self, post, sleep):
        bad = Mock(status_code=400, headers={}, text="invalid request")
        post.return_value = bad
        self.assertIs(post_with_retry("https://example.test", label="TEST"), bad)
        self.assertEqual(post.call_count, 1)
        sleep.assert_not_called()

    @patch("worker.time.sleep")
    @patch("worker.requests.post")
    def test_retries_network_error(self, post, sleep):
        import requests
        success = Mock(status_code=200, headers={}, text="{}")
        post.side_effect = [requests.Timeout("timed out"), success]
        self.assertIs(post_with_retry("https://example.test", label="TEST"), success)
        self.assertEqual(post.call_count, 2)
        sleep.assert_called_once()


    @patch("worker.time.time", return_value=1000)
    def test_uses_retry_after_header(self, _clock):
        response = Mock(headers={"Retry-After": "37"})
        delay, source = _retry_delay_info(response, 1)
        self.assertEqual(delay, 37.0)
        self.assertEqual(source, "Retry-After")

    @patch("worker.time.time", return_value=1700000000)
    def test_uses_provider_reset_timestamp(self, _clock):
        response = Mock(headers={"X-RateLimit-Reset": "1700000060"})
        delay, source = _retry_delay_info(response, 1)
        self.assertEqual(delay, 61.0)
        self.assertEqual(source, "X-RateLimit-Reset")

    def test_splits_long_hindi_text_below_provider_limit(self):
        text = ("यह हिंदी पॉडकास्ट का एक वाक्य है। " * 100)
        chunks = split_tts_text(text, max_chars=1500)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(0 < len(chunk) <= 1500 for chunk in chunks))

    @patch("worker.random.uniform", return_value=1.0)
    @patch("worker.time.time", return_value=1700000000)
    def test_uses_fixed_10_second_interval_without_provider_hint(self, _clock):
        response = Mock(headers={})
        delay, source = _retry_delay_info(response, 7)
        self.assertEqual(delay, 10.0)
        self.assertIn("fixed-interval", source)

    @patch("worker.time.time", return_value=1700000000)
    def test_uses_fixed_interval_when_reset_hint_is_expired(self, _clock):
        response = Mock(headers={"X-RateLimit-Reset": "1699999900"})
        delay, source = _retry_delay_info(response, 7)
        self.assertEqual(delay, 10.0)
        self.assertIn("fixed-interval", source)

if __name__ == "__main__":
    unittest.main()
