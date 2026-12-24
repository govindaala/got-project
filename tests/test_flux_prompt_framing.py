import inspect
import unittest
from pathlib import Path

import z_image_full_pipeline as pipeline


class FluxPromptEngineeringTests(unittest.TestCase):
    def test_framing_uses_subject_appropriate_camera_not_fixed_medium_wide(self):
        source = "A detailed view of a farmer irrigating a wheat field. " * 8
        result = pipeline._complete_prompt_framing(source, "shot_01A")
        self.assertIn(source.strip(), result)
        self.assertIn("most informative close-up, medium shot, or wide view", result)
        self.assertNotIn("medium-wide educational view", result)

    def test_educational_style_is_enforced_without_text(self):
        result = pipeline._enforce_educational_style("A plant root system in soil.")
        lowered = result.casefold()
        for phrase in ("3d educational infographic", "isometric educational diagram",
                       "3d cutaway cross-section", "matte surfaces",
                       "clean uncluttered background", "absolutely no text",
                       "only during video rendering"):
            self.assertIn(phrase, lowered)

    def test_conflicting_photo_and_cinematic_terms_are_removed(self):
        source = ("Cinematic lighting, dramatic rim light, photorealistic cinematic look, "
                  "film grain and lens flare. " + "A clear scientific scene with useful detail. " * 8)
        result = pipeline._enforce_educational_style(source).casefold()
        cleaned = result.split("mandatory visual treatment:", 1)[0]
        for phrase in ("cinematic", "photorealistic", "dramatic rim", "film grain", "lens flare"):
            self.assertNotIn(phrase, cleaned)

    def test_visual_brief_routes_each_shot_to_a_relevant_visual_form(self):
        brief = pipeline._flux_prompt_engineering_brief().casefold()
        for phrase in ("3d cutaway", "isometric educational diagram", "macro/microscopic",
                       "grounded real-world 3d illustrative scene",
                       "do not force every shot into the same diagram style",
                       "one unmistakable primary subject/action",
                       "random floating objects", "supplied research", "vertical 9:16"):
            self.assertIn(phrase, brief)

    def test_generation_review_and_revision_share_visual_brief(self):
        source = inspect.getsource(pipeline.build)
        self.assertIn("FLUX.2 Klein 4B visual prompt engineer", source)
        self.assertIn("matching narration beat", source)
        self.assertIn("_flux_prompt_engineering_brief()", source)
        self.assertIn("FLUX_PROMPT_INDEPENDENT_REVIEW", source)
        self.assertIn("FLUX_PROMPT_REVISION", source)
        self.assertIn("FLUX_PROMPT_FINAL_REVIEW", source)

    def test_prompt_length_is_practical_and_has_a_hard_floor(self):
        source = inspect.getsource(pipeline.build)
        self.assertIn("45-75 meaningful English words", source)
        self.assertIn("35 words AND 240 characters", source)
        self.assertIn("Flag any image_prompt under 35 words or 240 characters", source)
        self.assertIn("if len(value.split()) < 35 or len(value) < 240", source)

    def test_narration_is_preserved_and_missing_narration_is_rejected(self):
        shot = {"shot_id": "01A", "script_text": "The roots absorb water from the soil."}
        self.assertEqual(pipeline._shot_narration(shot, {"scene_no": 1}),
                         shot["script_text"])
        with self.assertRaisesRegex(RuntimeError, "scene 3, shot 03A"):
            pipeline._shot_narration({"shot_id": "03A", "script_text": "Short"},
                                     {"scene_no": 3})

    def test_parallel_production_keeps_existing_flux_and_chatterbox_flow(self):
        workflow = (Path(__file__).resolve().parents[1] /
                    ".github/workflows/space-reels-parallel-production.yml").read_text()
        self.assertIn("notebooks/flux2_klein_image_only.ipynb", workflow)
        self.assertIn("notebooks/chatterbox_hindi_voice_only.ipynb", workflow)
        self.assertNotIn("notebooks/z_image_chatterbox_production.ipynb", workflow)
        self.assertIn("--submit-only", workflow)
        self.assertIn("--wait-only", workflow)
        self.assertIn("len(x.get('image_prompt','').split())<35 or len(x.get('image_prompt',''))<240", workflow)


if __name__ == "__main__":
    unittest.main()
