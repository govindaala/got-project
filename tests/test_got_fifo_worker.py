import os
import unittest
from datetime import datetime
from unittest.mock import patch

from scripts import got_fifo_worker as worker


class FifoWorkerTests(unittest.TestCase):
    def test_enqueue_uses_india_calendar_day(self):
        now = datetime.fromisoformat("2026-12-22T00:10:00+05:30")
        with patch.object(worker, "_rpc", return_value=5) as rpc:
            self.assertEqual(worker.enqueue_today(now), 5)
        rpc.assert_called_once_with("got_enqueue_daily_slots", {"p_day": "2026-12-22"})

    def test_finish_records_conclusion_and_run_id(self):
        with patch.object(worker, "_rpc", return_value=True) as rpc:
            worker.finish("2026-12-22-1500", 987654, "success")
        args = rpc.call_args.args
        self.assertEqual(args[0], "got_finish_job")
        self.assertEqual(args[1]["p_queue_id"], "2026-12-22-1500")
        self.assertEqual(args[1]["p_run_id"], 987654)
        self.assertEqual(args[1]["p_conclusion"], "success")

    def test_missing_credentials_fail_closed(self):
        with patch.dict(os.environ, {"SUPABASE_URL": "", "SUPABASE_SERVICE_ROLE_KEY": ""}):
            with self.assertRaises(worker.QueueError):
                worker._config()


if __name__ == "__main__":
    unittest.main()
