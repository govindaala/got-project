"""Regression checks for Gemini-only retry and resumable, stage-by-stage checkpoints."""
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
    def test_model_retry_cycles_forever_in_fixed_gemini_order(self):
        source = function_source("_generate_json")
        self.assertIn("while True", source)
        self.assertIn("for attempt in range(1, 4)", source)
        self.assertIn("gemini-3.5-flash-lite", PIPELINE.read_text(encoding="utf-8"))
        self.assertIn("gemini-3.5-flash", PIPELINE.read_text(encoding="utf-8"))
        self.assertNotIn("permanently_unavailable", source)
        self.assertNotIn("time.sleep", source)

    def test_research_and_script_stages_load_checkpoints_before_running(self):
        source = function_source("discover_unique_script")
        self.assertLess(source.index('load_checkpoint("exa_research")'), source.index("exa_topic("))
        self.assertLess(source.index('load_checkpoint("reviewed_research")'), source.index("review_research("))
        self.assertLess(source.index('load_checkpoint("draft_script")'), source.index("make_script("))
        self.assertLess(source.index('load_checkpoint("approved_script")'), source.index("qa_script("))
        self.assertIn("save_checkpoint(\"exa_research\"", source)
        self.assertIn("save_checkpoint(\"approved_script\"", source)
        self.assertNotIn("for attempt in range(5)", source)

    def test_visual_plan_is_resumed_and_no_local_fallback_is_used(self):
        source = function_source("make_visual_plan")
        self.assertIn('load_checkpoint("visual_plan")', source)
        self.assertIn('save_checkpoint("visual_plan"', source)
        self.assertNotIn("_fallback_visual_plan(", source)

    def test_checkpoint_store_is_run_scoped_and_atomic(self):
        source = PIPELINE.read_text(encoding="utf-8")
        self.assertIn("GITHUB_RUN_ID", source)
        self.assertIn("temporary.replace(local)", source)
        self.assertIn("science-reel-checkpoints", source)

    def test_topic_history_write_failure_does_not_discard_approved_script(self):
        source = function_source("discover_unique_script")
        self.assertIn("TOPIC_HISTORY_WRITE_PENDING_CONTINUING_WITH_APPROVED_SCRIPT", source)
        self.assertIn('save_checkpoint("approved_script"', source)

    def test_history_branch_is_not_main(self):
        source = PIPELINE.read_text(encoding="utf-8")
        self.assertNotIn('params={"ref": "main"}', source)
        self.assertNotIn('"branch": "main"', source)

    def test_workflow_requires_only_gemini_and_exa_for_prepare(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        prepare = workflow.split("  image-generation:", 1)[0]
        self.assertIn("GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}", prepare)
        self.assertNotIn("NVIDIA_API_KEY", prepare)
        self.assertIn("GITHUB_CHECKPOINT_BRANCH: science-reel-checkpoints", prepare)
        self.assertIn("GITHUB_RUN_ID: ${{ github.run_id }}", prepare)
        self.assertNotIn("timeout-minutes: 90", prepare)

    def test_parallel_gpu_jobs_remain_independent(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("  image-generation:\n    needs: [prepare, submit-kaggle]", workflow)
        self.assertIn("  voice-generation:\n    needs: [prepare, submit-kaggle]", workflow)
        self.assertIn("  render:\n    needs: [prepare, image-generation, voice-generation]", workflow)

    def test_exa_filters_all_history_and_stale_candidates_before_gemini(self):
        source = function_source("exa_topic")
        self.assertIn("history = [x for x in (excluded_topics or [])", source)
        self.assertIn("_topic_is_duplicate(title, history, title, [url])", source)
        self.assertIn("age_days > 7", source)
        self.assertIn("EXA_NO_UNSEEN_FRESH_CANDIDATE_RETRY", source)
        self.assertNotIn("excluded[-30:]", source)
        self.assertNotIn("excluded = excluded[-80:]", source)

    def test_script_must_use_exa_sources_and_full_topic_history(self):
        source = function_source("make_script")
        self.assertIn("json.dumps(excluded, ensure_ascii=False)", source)
        self.assertIn("script_urls.issubset(allowed_urls)", source)
        self.assertIn("_topic_is_duplicate(obj[\"topic\"], history", source)


if __name__ == "__main__":
    unittest.main()
