"""Regression checks for alternating Gemini failover and resumable topic persistence."""
import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "z_image_base_pipeline.py"
WORKFLOW = ROOT / ".github/workflows/space-reels-parallel-production.yml"


def function_source(name):
    source = PIPELINE.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(PIPELINE))
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return ast.get_source_segment(source, node)
    raise AssertionError(f"Function not found: {name}")


class AutomaticReliabilityTests(unittest.TestCase):
    def test_model_fallback_alternates_forever_without_restarting_prior_stages(self):
        source = function_source("_generate_json")
        self.assertIn('while True', source)
        self.assertIn('("gemini", "gemini-3.5-flash-lite")', function_source("_model_routes"))
        self.assertIn('("gemini", "gemini-3.5-flash")', function_source("_model_routes"))
        self.assertIn('for attempt in range(1, 4)', source)
        self.assertIn('MODEL_{label}_CYCLE_COMPLETE_RETRYING_SAME_STEP', source)
        self.assertIn('time.sleep(5)', source)
        self.assertNotIn('NVIDIA_API_KEY', source)

    def test_topic_history_write_failure_does_not_restart_research(self):
        source = function_source("discover_unique_script")
        self.assertIn('try:', source)
        self.assertIn('record_topic_selection(script)', source)
        self.assertIn('TOPIC_HISTORY_WRITE_PENDING_CONTINUING_WITH_APPROVED_SCRIPT', source)
        self.assertIn('already exists in generated-topic history', source)
        self.assertIn('return research, script', source)

    def test_topic_history_uses_dedicated_branch_not_main(self):
        source = PIPELINE.read_text(encoding="utf-8")
        self.assertGreaterEqual(source.count('GITHUB_HISTORY_BRANCH'), 3)
        self.assertNotIn('params={"ref": "main"}', source)
        self.assertNotIn('"branch": "main"', source)

    def test_history_write_permission_is_limited_to_prepare_job(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn('  contents: read', workflow)
        self.assertIn('  prepare:\n    permissions:\n      contents: write', workflow)
        self.assertIn('GITHUB_HISTORY_BRANCH: science-topic-history', workflow)
        self.assertNotIn('MODEL_MAX_CIRCLES', workflow)

    def test_report_job_runs_even_when_a_stage_fails(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn('  report:\n    if: always()', workflow)
        self.assertIn('GITHUB_STEP_SUMMARY', workflow)
        self.assertIn('needs.render.result', workflow)

    def test_parallel_gpu_jobs_remain_independent(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn('  image-generation:\n    needs: prepare', workflow)
        self.assertIn('  voice-generation:\n    needs: prepare', workflow)
        self.assertIn('  render:\n    needs: [prepare, image-generation, voice-generation]', workflow)


if __name__ == "__main__":
    unittest.main()
