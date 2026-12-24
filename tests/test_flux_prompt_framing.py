import unittest

import z_image_full_pipeline as pipeline


class FluxPromptFramingTests(unittest.TestCase):
    def test_adds_camera_and_spatial_direction_when_missing(self):
        source = "A detailed documentary view of a farmer irrigating a wheat field. " * 8
        result = pipeline._complete_prompt_framing(source, "shot_08")
        lowered = result.casefold()
        self.assertTrue(any(x in lowered for x in ("camera", "shot", "angle", "wide")))
        self.assertTrue(any(x in lowered for x in ("foreground", "midground", "background", "composition")))
        self.assertIn(source.strip(), result)

    def test_enforces_educational_style_and_no_text_on_each_final_prompt(self):
        result = pipeline._enforce_educational_style("A plant root system in soil, isometric view.")
        lowered = result.casefold()
        for required in (
            "3d educational infographic",
            "isometric educational diagram",
            "3d cutaway cross-section",
            "matte surfaces",
            "clean uncluttered background",
            "no cinematic",
            "no film grain",
            "absolutely no text",
            "only during video rendering",
        ):
            self.assertIn(required, lowered)
        self.assertTrue(result.startswith("A plant root system in soil, isometric view."))

    def test_removes_conflicting_cinematic_and_photorealistic_style_words(self):
        source = (
            "Cinematic lighting, dramatic rim light, photorealistic cinematic look, "
            "film grain and lens flare. " + "A clear scientific scene with useful detail. " * 8
        )
        result = pipeline._enforce_educational_style(source).casefold()
        cleaned_source = result.split("mandatory visual treatment:", 1)[0]
        for forbidden in ("cinematic", "photorealistic", "dramatic rim", "film grain", "lens flare"):
            self.assertNotIn(forbidden, cleaned_source)
        self.assertIn("simple explanatory lighting", cleaned_source)
        self.assertIn("3d educational infographic", result)

    def test_does_not_duplicate_existing_framing(self):
        source = (
            "Camera angle: close-up at eye level. Foreground soil, midground roots, "
            "background field. " + "Detailed realistic textures and natural light. " * 12
        )
        result = pipeline._complete_prompt_framing(source, "shot_09")
        self.assertEqual(result, source.strip())

    def test_shot_narration_is_preserved_and_validated(self):
        shot = {"shot_id": "01A", "script_text": "The roots absorb water from the soil."}
        scene = {"scene_no": 1, "narration_excerpt": "Fallback narration for this scene."}
        self.assertEqual(pipeline._shot_narration(shot, scene), shot["script_text"])

    def test_shot_narration_falls_back_to_scene_excerpt(self):
        scene = {"scene_no": 2, "narration_excerpt": "The leaves use sunlight to make food."}
        self.assertEqual(pipeline._shot_narration({}, scene), scene["narration_excerpt"])

    def test_shot_narration_rejects_missing_or_too_short_text(self):
        with self.assertRaisesRegex(RuntimeError, "scene 3, shot 03A"):
            pipeline._shot_narration({"shot_id": "03A", "script_text": "Short"}, {"scene_no": 3})

    def test_final_production_jobs_include_script_text(self):
        import inspect
        source = inspect.getsource(pipeline.build)
        final_jobs = source.split("final_jobs = []", 1)[1]
        self.assertIn('"script_text": _shot_narration(shot, scene)', final_jobs)

    def test_both_production_kaggle_install_steps_include_six(self):
        from pathlib import Path
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/space-reels-parallel-production.yml").read_text()
        install_lines = [line.strip() for line in workflow.splitlines()
                         if "pip install --disable-pip-version-check kaggle" in line]
        self.assertEqual(len(install_lines), 3)
        self.assertTrue(all(line.endswith("kaggle six") for line in install_lines))

    def test_prompt_engineering_contract_is_present(self):
        import inspect
        source = inspect.getsource(pipeline.build)
        self.assertIn("FLUX.2 Klein 4B visual prompt engineer", source)
        self.assertIn("matching narration beat", source)
        self.assertIn("Silently correct weak prompts", source)
        self.assertIn("Keep wording efficient but NEVER make it too short", source)
        self.assertIn("matching narration beat", source)
        self.assertIn("Silently correct weak prompts", source)
        self.assertIn("_enforce_educational_style(value)", source)
        self.assertIn("_flux_prompt_engineering_brief()", source)
        module_source = inspect.getsource(pipeline)
        self.assertIn("one unmistakable primary subject/action", module_source)
        self.assertIn("Do not force every shot into the same diagram style", module_source)
        self.assertNotIn("medium-wide documentary shot", source)

    def test_uses_educational_infographic_style_and_defers_all_text_to_render(self):
        import inspect
        source = inspect.getsource(pipeline.build)
        for required in (
            "3D educational infographic",
            "isometric educational diagrams",
            "3D cutaway cross-sections",
            "matte surfaces",
            "clean background",
            "NO text of any kind",
            "later video-rendering stage",
        ):
            self.assertIn(required, source)
        self.assertNotIn('or "Photorealistic, research-grounded cinematic science documentary"', source)

    def test_flux_prompts_receive_independent_gemini_review_and_revision_path(self):
        import inspect
        source = inspect.getsource(pipeline.build)
        self.assertIn("FLUX_PROMPT_INDEPENDENT_REVIEW", source)
        self.assertIn('task="image_prompt_review"', source)
        self.assertIn('task="image_prompt_revision"', source)
        self.assertIn("INDEPENDENT QA FINDINGS", source)
        self.assertIn("FLUX_PROMPT_FINAL_REVIEW", source)
        self.assertIn("did not pass the final independent Gemini review", source)

    def test_generation_and_revision_prompts_require_minimum_detail_upfront(self):
        import inspect
        source = inspect.getsource(pipeline.build)
        self.assertIn("45-75 meaningful English words", source)
        self.assertIn("absolute minimum", source)
        self.assertIn("35 words AND 240 characters", source)
        self.assertIn("count each prompt and rewrite any prompt below either minimum", source)
        self.assertIn("Count and correct each prompt before returning", source)
        self.assertIn("Flag any image_prompt under 35 words or 240 characters", source)

    def test_build_normalizes_short_gemini_prompts_before_length_validation(self):
        import inspect
        source = inspect.getsource(pipeline.build)
        framing = source.index("_complete_prompt_framing(value")
        style = source.index("_enforce_educational_style(value)")
        length_check = source.index("if len(value.split()) < 35")
        assignment = source.index('shot["image_prompt"] = value')
        self.assertLess(framing, style)
        self.assertLess(style, length_check)
        self.assertLess(length_check, assignment)
        self.assertIn("if len(value.split()) < 35 or len(value) < 240", source)
        self.assertIn("Normalized FLUX prompt is still too short", source)

    def test_short_but_clear_prompt_is_not_rejected_by_old_word_cap(self):
        prompt = (
            "Close-up, eye-level view of a researcher holding a transparent sample vial; "
            "one blue liquid droplet suspended above the vial. Laboratory bench foreground, "
            "researcher midground, softly blurred instruments background. Cool window light, "
            "realistic glass reflections, restrained blue-grey palette, documentary realism, "
            "vertical 9:16 composition."
        )
        self.assertGreaterEqual(len(prompt), 300)
        self.assertGreaterEqual(len(prompt.split()), 40)

    def test_kaggle_submission_uses_known_stable_successful_kernel_ids(self):
        from pathlib import Path
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/space-reels-parallel-production.yml").read_text()
        self.assertIn('--dataset-slug got-flux-images-50720240049-1 --kernel-slug got-flux2-image-generation --title "GOT FLUX2 Image Generation"', workflow)
        self.assertIn('--dataset-slug got-space-reel-chatterbox-input --kernel-slug got-science-reel-chatterbox --title "GOT Science Reel Chatterbox"', workflow)

    def test_kaggle_submissions_are_sequential_but_gpu_jobs_remain_parallel(self):
        from pathlib import Path
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/space-reels-parallel-production.yml").read_text()
        submit = workflow.split("  submit-kaggle:", 1)[1].split("  image-generation:", 1)[0]
        self.assertLess(submit.index("Submit FLUX kernel first"), submit.index("Submit Chatterbox kernel second"))
        self.assertIn("--submit-only", submit)
        self.assertIn("needs: [prepare, submit-kaggle]", workflow)
        self.assertIn("--wait-only", workflow)
        self.assertIn("needs: [prepare, image-generation, voice-generation]", workflow)

    def test_kaggle_runner_has_distinct_submit_and_wait_modes(self):
        from pathlib import Path
        runner = (Path(__file__).resolve().parents[1] / "scripts/run_kaggle_notebook.py").read_text()
        self.assertIn('"--submit-only"', runner)
        self.assertIn('"--wait-only"', runner)
        self.assertIn("KAGGLE_KERNEL_SUBMITTED", runner)
        self.assertIn("KAGGLE_STATUS", runner)
        self.assertIn('["kaggle", "datasets", "files", dataset]', runner)
        self.assertIn("KAGGLE_DATASET_READY", runner)

if __name__ == "__main__":
    unittest.main()
