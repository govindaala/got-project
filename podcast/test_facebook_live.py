import os
import unittest
from unittest.mock import Mock, patch

import worker


class FacebookImmediateLiveTests(unittest.TestCase):
    @patch.dict(os.environ, {"FB_TOKEN": "test-user-token", "FACEBOOK_PAGE_ID": "300322056968342"})
    @patch("worker.requests.get")
    @patch("worker.graph_request")
    def test_creates_live_now_only_on_configured_page(self, graph_request, requests_get):
        requests_get.return_value = Mock(
            ok=True,
            json=lambda: {
                "data": [
                    {
                        "id": "300322056968342",
                        "name": "पूजा माटी की",
                        "access_token": "test-page-token",
                        "tasks": ["CREATE_CONTENT"],
                    },
                    {
                        "id": "999999",
                        "name": "Other Page",
                        "access_token": "other-token",
                        "tasks": ["CREATE_CONTENT"],
                    },
                ]
            },
        )
        graph_request.side_effect = [
            {
                "id": "live-123",
                "secure_stream_url": "rtmps://example.invalid/stream",
                "permalink_url": "https://www.facebook.com/live/123",
            },
            {},
        ]

        result = worker.facebook_pages("AI Podcast: test", "Hindi podcast")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], "300322056968342")
        self.assertEqual(result[0]["live_id"], "live-123")
        live_call = graph_request.call_args_list[0]
        self.assertEqual(live_call.args[0], "POST")
        self.assertEqual(live_call.args[1], "/300322056968342/live_videos")
        self.assertEqual(live_call.kwargs["status"], "LIVE_NOW")
        self.assertNotIn("event_params", live_call.kwargs)
        self.assertNotIn("SCHEDULED_LIVE", str(live_call))


if __name__ == "__main__":
    unittest.main()
