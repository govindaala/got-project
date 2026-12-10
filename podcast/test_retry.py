import unittest
from unittest.mock import Mock, patch

from worker import post_with_retry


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


if __name__ == "__main__":
    unittest.main()
