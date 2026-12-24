#!/usr/bin/env python3
"""Build a research-grounded Hindi science storyboard and precise FLUX.2 Klein shot prompts."""
import json, os, re
from pathlib import Path
import z_image_base_pipeline as base

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "z_image_output"

def _clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()

def _shot_narration(shot: dict, scene: dict) -> str:
    """Return the narration beat attached to a shot, with a scene-level fallback."""
    narration = _clean(shot.get("script_text") or scene.get("narration_excerpt"))
    if len(narration) < 20:
        shot_id = str(shot.get("shot_id") or "unknown")
        scene_no = scene.get("scene_no", "unknown")
        raise RuntimeError(
            f"Storyboard narration is missing or too short: scene {scene_no}, shot {shot_id}"
        )
    return narration

def _complete_prompt_framing(value: str, shot_id: str) -> str:
    """Add explicit camera and spatial cues when the model omits required keywords.

    The generated visual idea is retained; this is a deterministic production
    instruction, not a replacement or shortening of the shot prompt.
    """
    prompt = _clean(value)
    lower = prompt.casefold()
    additions = []
    if not any(term in lower for term in ("camera", "shot", "angle", "close-up", "wide")):
        additions.append(
            "Camera and framing: choose the most informative close-up, medium shot, or wide view "
            "for this exact subject; use a clear three-quarter or top-down viewpoint when it explains "
            "the structure better, and keep the primary subject dominant and sharply readable."
        )
    if not any(term in lower for term in ("foreground", "midground", "background", "composition")):
        additions.append(
            "Spatial composition: keep one relevant contextual element in the foreground, "
            "the primary subject in the midground, and a simple unobtrusive environment in the background."
        )
    if additions:
        prompt = (prompt + " " + " ".join(additions)).strip()
        print("PROMPT_FRAMING_AUTOCOMPLETED:", shot_id, flush=True)
    return prompt


def _enforce_educational_style(value: str) -> str:
    """Remove contradictory film/photo styling, then enforce the educational visual contract."""
    prompt = _clean(value)
    replacements = (
        (r"\b(?:cinematic|cinematographic)\s+(?:lighting|light|look|style|treatment)\b", "simple explanatory lighting"),
        (r"\bdramatic\s+rim\s+light(?:ing)?\b", "even explanatory lighting"),
        (r"\brim\s+light(?:ing)?\b", "even explanatory lighting"),
        (r"\b(?:film|movie)[- ]like\s+(?:lighting|look|style|treatment)\b", "educational visual style"),
        (r"\b(?:photorealistic|photo-realistic|hyperrealistic|photographic realism)\b", "clear 3D illustrative"),
        (r"\b(?:film grain|lens flare)\b", ""),
        (r"\bdramatic lighting\b", "simple explanatory lighting"),
        (r"\bcinematic\b", "educational"),
    )
    for pattern, replacement in replacements:
        prompt = re.sub(pattern, replacement, prompt, flags=re.IGNORECASE)
    prompt = _clean(prompt)
    suffix = (
        "Mandatory visual treatment: research-grounded 3D educational infographic / scientific explainer; "
        "use an isometric educational diagram for systems or processes, or a 3D cutaway cross-section "
        "for hidden structures when scientifically appropriate; otherwise use a clear 3D illustrative scene. "
        "Matte surfaces, simple colour-coded layers only when useful, clean uncluttered background, "
        "simple explanatory lighting. No cinematic or photorealistic-photo treatment, no dramatic rim light, "
        "no film grain, no lens flare. Absolutely no text, letters, numbers, labels, captions, titles, "
        "legends, logos or watermark; typography and all explanatory overlays are added only during video rendering."
    )
    if suffix.casefold() not in prompt.casefold():
        prompt = (prompt + " " + suffix).strip()
    return prompt


def _flux_prompt_engineering_brief() -> str:
    """Shared, shot-specific visual rules for generation, review, and revision."""
    return (
        "VISUAL INTELLIGENCE RULES: Treat each narration beat as the exact meaning to visualize; "
        "do not merely repeat keywords and do not substitute a loosely related stock-like scene. "
        "Identify the one scientific subject, the specific action or process, and the fact the viewer "
        "must understand. Choose the visual form that explains that beat best: use a 3D cutaway only "
        "for a genuinely hidden/internal structure; use an isometric educational diagram for a system, "
        "mechanism, flow, or connected components; use a close macro/microscopic view for tiny subjects; "
        "use a grounded real-world 3D illustrative scene for field observations, experiments, organisms, "
        "people, or places. Do not force every shot into the same diagram style. "
        "Make one unmistakable primary subject/action occupy the visual focus, with at most two useful "
        "supporting elements. Describe the exact visible shape, position, interaction, and relevant scale. "
        "Show a single coherent moment with physically plausible relationships and clear depth; avoid "
        "random floating objects, decorative science icons, unrelated lab equipment, clutter, collages, "
        "split screens, multiple competing focal points, and vague abstract imagery. "
        "Use only details supported by the supplied research. If an internal mechanism or appearance is "
        "not established by the evidence, depict it as a restrained conceptual educational illustration, "
        "not as a claimed photograph or invented factual detail. "
        "Vary shot size and viewpoint according to the narration, while maintaining a consistent visual "
        "language and recurring subject identity across the reel. Compose for vertical 9:16 with the main "
        "subject large, unobstructed, and safely inside the frame. Use precise concrete English, not "
        "style-word stuffing or repetitive filler. No text, letters, numbers, labels, captions, logos, "
        "watermarks, UI, borders, or panels inside the generated image."
    )


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    cached = base.load_checkpoint("production_input")
    cached_path = OUT / "production_input.json"
    if isinstance(cached, dict) and cached.get("jobs"):
        cached_path.write_text(json.dumps(cached, ensure_ascii=False, indent=2), encoding="utf-8")
        print("PRODUCTION_INPUT_SKIPPED: completed checkpoint already exists", flush=True)
        return cached_path

    history = base.load_published_history()
    research, script = base.discover_unique_script(history)
    plan = base.make_visual_plan(script, research)
    scenes = plan.get("scenes") or []
    if not scenes:
        raise RuntimeError("Storyboard has no scenes")

    jobs = []
    for scene_index, scene in enumerate(scenes, 1):
        scene_no = int(scene.get("scene_no") or scene_index)
        shots = scene.get("shots") or []
        if not shots:
            shots = [{
                "shot_id": f"{scene_no:02d}A",
                "script_text": scene.get("narration_excerpt", ""),
                "visual_description": scene.get("visual_description", ""),
                "duration_seconds": 6
            }]
            scene["shots"] = shots
        for shot_index, shot in enumerate(shots, 1):
            shot_id = str(shot.get("shot_id") or f"{scene_no:02d}{chr(64 + shot_index)}")
            shot["shot_id"] = shot_id
            shot["asset_type"] = "image"
            jobs.append({
                "scene_no": scene_no, "shot_id": shot_id,
                "script_text": _shot_narration(shot, scene),
                "visual_description": _clean(shot.get("visual_description") or scene.get("visual_description")),
                "duration_seconds": float(shot.get("duration_seconds") or 6),
                "motion": shot.get("motion") or "slow_zoom_in"
            })

    result = base.load_checkpoint("flux_prompts_initial")
    if not isinstance(result, dict):
        prompt = (
            "ROLE: FLUX.2 Klein 4B visual prompt engineer for a research-grounded Hindi science video. "
            "The supplied Hindi narration is the source of truth. Translate each shot's intended meaning "
            "into one complete image-model-ready prompt in precise English. Keep wording efficient but NEVER make it too short. "
            "IMPORTANT PER-SHOT LENGTH: target 45-75 meaningful English words for EVERY image_prompt; absolute minimum "
            "is 35 words AND 240 characters. Never add filler just to reach a word count. Do not rely on later code "
            "to expand an incomplete prompt. Before returning JSON, count each prompt and rewrite any prompt below either minimum. "
            "Each prompt must independently describe: (1) exact visible subject and physical action, "
            "(2) scientifically supported setting and relevant details, (3) shot size and camera viewpoint, "
            "(4) foreground, midground and background composition, (5) simple even explanatory lighting, "
            "(6) matte surfaces and restrained palette, and (7) vertical 9:16 framing. "
            "Use compact technical English, but include enough concrete visual detail for FLUX.2 Klein to render "
            "the intended shot without guessing. " + _flux_prompt_engineering_brief() + " "
            "Use clean 3D educational infographic style, isometric educational diagrams, 3D cutaway cross-sections, matte surfaces, clean background, "
            "diagrams for systems, cutaway cross-sections for hidden structures, and clear 3D illustrative "
            "scenes otherwise. Full-bleed vertical 9:16. Absolutely NO text of any kind: no letters, numbers, labels, captions; all Hindi typography and overlays are added only during the later video-rendering stage. "
            "titles, legends, logos, watermarks, borders or UI. No cinematic or photorealistic-photo styling, "
            "dramatic rim lighting, film grain or lens flare. Do not invent scientific details. Ensure every prompt matches its matching narration beat. Silently correct weak prompts before returning. Return every "
            "scene_no and shot_id exactly once. Return strict JSON only: visual_style, continuity_guide, prompts; "
            "each prompt has scene_no, shot_id, image_prompt.\nSHOT JOBS:\n"
            + json.dumps(jobs, ensure_ascii=False)
            + "\nRESEARCH:\n" + json.dumps(research, ensure_ascii=False)
            + "\nSTORY:\n" + json.dumps({"topic": script.get("topic"), "title": script.get("title")}, ensure_ascii=False)
        )
        result, prompt_model = base._generate_json(prompt, "FLUX2_KLEIN_PROMPTS", task="image_prompt")
        if not isinstance(result.get("prompts"), list):
            raise RuntimeError("Gemini image prompts are not a JSON list.")
        save = {"result": result, "model": prompt_model}
        base.save_checkpoint("flux_prompts_initial", save)
    else:
        result, prompt_model = result["result"], result["model"]
        print("FLUX_PROMPT_GENERATION_SKIPPED: completed checkpoint already exists", flush=True)
    returned = result["prompts"]

    review = base.load_checkpoint("flux_prompt_review")
    if not isinstance(review, dict):
        review_prompt = (
            "You are an independent QA reviewer for FLUX educational images. Review every prompt against "
            "its exact shot job and research. Check narration match, scientific plausibility, one clear subject/action, "
            "camera/composition, whether the chosen visual form actually suits the narration (cutaway, isometric, macro, "
            "or grounded scene), one clear focal subject/action, uncluttered spatial logic, educational 3D style, matte surfaces, "
            "no cinematic/photo styling, no text/logos/watermarks/UI, no unsupported detail, and prompt completeness. "
            "Flag any image_prompt under 35 words or 240 characters; target 45-75 meaningful words without filler. "
            + _flux_prompt_engineering_brief() + " Return strict JSON with approved boolean and issues array. "
            "If all pass, approved=true and issues=[].\nSHOT JOBS:\n" + json.dumps(jobs, ensure_ascii=False)
            + "\nPROMPTS:\n" + json.dumps(returned, ensure_ascii=False)
            + "\nRESEARCH:\n" + json.dumps(research, ensure_ascii=False)
        )
        review, review_model = base._generate_json(review_prompt, "FLUX_PROMPT_INDEPENDENT_REVIEW", task="image_prompt_review")
        review["model_used"] = review_model
        if not isinstance(review.get("approved"), bool) or not isinstance(review.get("issues"), list):
            raise RuntimeError("Gemini FLUX prompt review returned an invalid schema.")
        base.save_checkpoint("flux_prompt_review", review)
    else:
        review_model = review.get("model_used", "")
        print("FLUX_PROMPT_REVIEW_SKIPPED: completed checkpoint already exists", flush=True)

    if not review["approved"] or review["issues"]:
        revised = base.load_checkpoint("flux_prompts_revised")
        if not isinstance(revised, dict):
            revision_prompt = (
                "Revise these FLUX image prompts using the QA findings. Preserve every scene_no and shot_id exactly once, "
                "the narration beat, scientific accuracy, the most suitable visual form for each shot, matte surfaces, "
                "a clean background and absolutely no text/logos. Each image_prompt should target 45-75 meaningful English words, "
                "and MUST be at least 35 words AND 240 characters. Expand short prompts with concrete shot-specific subject/action, "
                "visible structure, setting, camera viewpoint, spatial composition, and material details; do not use generic filler. "
                + _flux_prompt_engineering_brief() + " Count and correct each prompt before returning. Use precise compact English. Return strict JSON with "
                "visual_style, continuity_guide, prompts.\nSHOT JOBS:\n" + json.dumps(jobs, ensure_ascii=False)
                + "\nORIGINAL PROMPTS:\n" + json.dumps(returned, ensure_ascii=False)
                + "\nINDEPENDENT QA FINDINGS:\n" + json.dumps(review["issues"], ensure_ascii=False)
            )
            revised, revision_model = base._generate_json(revision_prompt, "FLUX_PROMPT_REVISION", task="image_prompt_revision")
            if not isinstance(revised.get("prompts"), list):
                raise RuntimeError("Gemini FLUX prompt revision did not return a prompt list.")
            base.save_checkpoint("flux_prompts_revised", {"result": revised, "model": revision_model})
        else:
            revised, revision_model = revised["result"], revised["model"]
        final_review = base.load_checkpoint("flux_prompt_final_review")
        if not isinstance(final_review, dict):
            final_prompt = (
                "Independently verify revised FLUX prompts against jobs and research. Return strict JSON "
                "with approved boolean and issues array; approve only if all prompts pass scientific, visual, "
                "composition, and no-text requirements.\nJOBS:\n" + json.dumps(jobs, ensure_ascii=False)
                + "\nREVISED PROMPTS:\n" + json.dumps(revised["prompts"], ensure_ascii=False)
                + "\nRESEARCH:\n" + json.dumps(research, ensure_ascii=False)
            )
            final_review, final_model = base._generate_json(final_prompt, "FLUX_PROMPT_FINAL_REVIEW", task="image_prompt_review")
            final_review["model_used"] = final_model
            base.save_checkpoint("flux_prompt_final_review", final_review)
        if (not final_review.get("approved") or final_review.get("issues")):
            raise RuntimeError("Revised FLUX prompts did not pass the final independent Gemini review; checkpoints retained.")
        returned = revised["prompts"]
        prompt_model = f"{prompt_model} + reviewed:{review_model} + revised:{revision_model} + final_reviewed:{final_review.get('model_used','')}"

    lookup = {}
    for item in returned:
        if not isinstance(item, dict):
            raise RuntimeError("Gemini returned a malformed shot prompt.")
        key = (int(item.get("scene_no", 0)), str(item.get("shot_id", "")))
        if key in lookup:
            raise RuntimeError(f"Duplicate Gemini prompt for {key}.")
        lookup[key] = _clean(item.get("image_prompt"))
    expected = {(int(x["scene_no"]), str(x["shot_id"])) for x in jobs}
    if set(lookup) != expected:
        missing, extra = expected - set(lookup), set(lookup) - expected
        raise RuntimeError(f"Gemini shot prompt IDs mismatch; missing={sorted(missing)}, extra={sorted(extra)}")

    for scene in scenes:
        no = int(scene.get("scene_no") or 0)
        for shot in scene.get("shots", []):
            value = lookup[(no, str(shot["shot_id"]))]
            # Normalize first: Gemini may return a concise but relevant prompt.
            # Deterministic framing and the mandatory educational-style contract
            # expand it before the final FLUX-readiness length check.
            value = _complete_prompt_framing(value, str(shot["shot_id"]))
            value = _enforce_educational_style(value)
            if len(value.split()) < 35 or len(value) < 240:
                raise RuntimeError(
                    f"Normalized FLUX prompt is still too short: scene {no}, shot {shot['shot_id']}"
                )
            shot["image_prompt"] = value

    plan["visual_style"] = "Research-grounded 3D educational infographic and scientific explainer; matte surfaces, clean background, restrained colour-coded layers; no text in generated images"
    plan["continuity_guide"] = _clean(result.get("continuity_guide")) or "Keep recurring subjects and locations visually consistent."
    plan["prompt_model"] = prompt_model
    script["visual_plan"] = plan
    final_jobs = []
    for scene in scenes:
        for shot in scene.get("shots", []):
            final_jobs.append({
                "scene_no": int(scene.get("scene_no")), "shot_id": str(shot["shot_id"]),
                "image_prompt": shot["image_prompt"],
                "script_text": _shot_narration(shot, scene),
                "visual_description": shot.get("visual_description", ""),
                "duration_seconds": float(shot.get("duration_seconds") or 6),
                "motion": shot.get("motion", "slow_zoom_in")
            })
    package = {
        "script": script, "research": research, "visual_plan": plan, "jobs": final_jobs,
        "settings": {"enable_chatterbox": os.getenv("CHATTERBOX_ENABLED", "true").lower() == "true"}
    }
    cached_path.write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "visual_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    base.save_checkpoint("production_input", package)
    print("FULL_SYSTEM_READY scenes=", len(scenes), "shots=", len(final_jobs), "prompt_model=", prompt_model, flush=True)
    print("IMAGE_SEARCH_DISABLED: all shot images are generated by FLUX.2 Klein.", flush=True)
    return cached_path

if __name__ == "__main__":
    build()
