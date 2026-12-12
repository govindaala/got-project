import queue
import unittest
from unittest.mock import Mock, patch

from worker import ProfileLiveCommentPoller


class ProfileLiveCommentPollerTests(unittest.TestCase):
    def test_reads_comments_from_the_selected_profile_live_id(self):
        poller = ProfileLiveCommentPoller.__new__(ProfileLiveCommentPoller)
        poller.live_video_id = "profile-live-123"
        poller.token = "test-token"
        poller.destination_queue = queue.Queue()
        poller.seen = set()
        response = Mock(ok=True, content=b'{"data": []}')
        response.json.return_value = {
            "data": [{"id": "c1", "message": "नमस्ते", "created_time": "now"}]
        }
        with patch("worker.requests.get", return_value=response) as get:
            poller._poll_once()
        self.assertEqual(get.call_args.args[0], "https://graph.facebook.com/v27.0/profile-live-123/comments")
        self.assertEqual(poller.destination_queue.get_nowait()["text"], "नमस्ते")

    def test_comment_api_error_is_reported_for_outer_retry_loop(self):
        poller = ProfileLiveCommentPoller.__new__(ProfileLiveCommentPoller)
        poller.live_video_id = "profile-live-123"
        poller.token = "test-token"
        poller.destination_queue = queue.Queue()
        poller.seen = set()
        response = Mock(ok=False, status_code=403, content=b'{"error":{}}')
        response.json.return_value = {"error": {"code": 200, "message": "Permission denied"}}
        with patch("worker.requests.get", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "Permission denied"):
                poller._poll_once()


if __name__ == "__main__":
    unittest.main()
