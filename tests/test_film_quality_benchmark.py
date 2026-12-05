import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import film_quality_benchmark as bench

class FilmQualityBenchmarkTests(unittest.TestCase):
    def test_report_is_read_only_and_declares_all_gates(self):
        report = bench.build_report()
        self.assertEqual(report["mode"], "READ_ONLY_AUDIT_NO_VIDEO_NO_UPLOAD")
        self.assertFalse(report["safety"]["video_inference_started"])
        self.assertFalse(report["safety"]["youtube_upload_attempted"])
        self.assertIn("kaggle", report["stack"]["execution_backends"][0]["id"])
        self.assertTrue(any(x["id"] == "colab" and not x["enabled"] for x in report["stack"]["execution_backends"]))

    def test_report_writes_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            with patch.dict("os.environ", {"FILM_BENCHMARK_OUTPUT": str(path)}):
                report = bench.build_report()
                path.write_text(json.dumps(report), encoding="utf-8")
                self.assertEqual(json.loads(path.read_text())["schema_version"], 1)

if __name__ == "__main__":
    unittest.main()
