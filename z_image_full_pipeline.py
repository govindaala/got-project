#!/usr/bin/env python3
"""Build a research-grounded Hindi science storyboard and precise FLUX.2 Klein shot prompts."""
import json, os, re
from pathlib import Path
import z_image_base_pipeline as base

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "z_image_output"


def _checkpoint_file(name: str) -> Path:
    path = OUT / "checkpoints" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _load_checkpoint(name: str):
    path = _checkpoint_file(name)
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        print("CHECKPOINT_RESUMED:", name, flush=True)
        return value
    except (OSError, json.JSONDecodeError) as exc:
        print("CHECKPOINT_INVALID_REBUILDING_ONLY_THIS_STAGE:", name, type(exc).__name__, str(exc)[:160], flush=True)
        return None


def _save_checkpoint(name: str, value) -> None:
    path = _checkpoint_file(name)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    print("CHECKPOINT_SAVED:", name, flush=True)

def _clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()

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
            "Camera and framing: use a medium-wide educational view at a natural eye-level "
            "three-quarter angle, with the primary subject clearly framed and in sharp focus."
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


def build():
    OUT.mkdir(parents=True, exist_ok=True)

    # Stage 1: Exa research + Hindi script. Reuse the saved result after a restart.
    research_script = _load_checkpoint("01_research_script.json")
    if research_script is None:
        history = base.load_published_history()
        research, script = base.discover_unique_script(history)
        research_script = {"research": research, "script": script}
        _save_checkpoint("01_research_script.json", research_script)
    research = research_script["research"]
    script = research_script["script"]

    # Stage 2: storyboard. Never rerun it if a valid checkpoint already exists.
    plan = _load_checkpoint("02_visual_plan.json")
    if plan is None:
        plan = base.make_visual_plan(script, research)
        _save_checkpoint("02_visual_plan.json", plan)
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
                "scene_no": scene_no,
                "shot_id": shot_id,
                "script_text": _clean(shot.get("script_text") or scene.get("narration_excerpt")),
                "visual_description": _clean(shot.get("visual_description") or scene.get("visual_description")),
                "duration_seconds": float(shot.get("duration_seconds") or 6),
                "motion": shot.get("motion") or "slow_zoom_in"
            })

    prompt = (
        "ROLE: FLUX.2 Klein 4B visual prompt engineer for a research-grounded Hindi science video. "
        "The supplied Hindi narration is the source of truth. Your job is NOT to rewrite the story; "
        "translate each shot's intended meaning into one image-model-ready prompt in precise English. "
        "Use compact technical/telegraphic phrasing, not literary prose or keyword soup. Target roughly "
        "45-95 words when that is enough; use more only when essential facts or continuity require it. "
        "For every shot specify: (1) exact visible subject and one frozen action/state; "
        "(2) essential setting and scientifically supported objects; (3) shot size, viewpoint and "
        "camera angle; (4) clear foreground/midground/background or equivalent spatial layout; "
        "(5) simple, even explanatory lighting, matte surfaces and a restrained colour palette; "
        "(6) continuity details only where a subject/location recurs. Make the central action instantly "
        "readable at phone size. Use a clean 3D educational infographic / scientific explainer style: "
        "isometric educational diagrams for systems and processes; 3D cutaway cross-sections for hidden "
        "structures; simple colour-coded layers where they clarify the science; uncluttered clean background. "
        "Choose the diagram form only when it accurately explains the narration; use a clear 3D illustrative "
        "scene for events that are better shown as scenes. Keep one coherent full-bleed vertical 9:16 image. "
        "The generated image must contain NO text of any kind: no letters, words, numbers, labels, captions, "
        "titles, legends, arrows with text, logos, watermark, border or UI. Do not render typography; all "
        "Hindi titles, labels, callouts, arrows and subtitles are reserved for the later video-rendering stage. "
        "Avoid cinematic/film styling, photorealistic-photo styling, dramatic rim lighting, film grain, "
        "lens flares, poster layouts, collage, split-screen, charts with text, vague adjectives, redundant "
        "phrases, conflicting instructions, tiny incidental details and invented decorations. Never add "
        "a scientific claim, mechanism, species, instrument, place or result unsupported by the supplied "
        "shot and research. If conceptual, make it an educational 3D illustration, not claimed photographic "
        "evidence. Do not invent missing story details; express uncertainty conservatively. "
        "Before returning, internally verify for EACH prompt: it depicts the matching narration beat; "
        "subject/action are unambiguous; the visual is scientifically plausible; camera and composition "
        "are usable; no contradiction or irrelevant detail remains; recurring visual identity is stable. "
        "Silently correct weak prompts before returning. Do not return a review, score, rejection list or "
        "second-stage approval request. Preserve exact scene_no and shot_id and return every supplied ID "
        "exactly once. Return strict JSON only: visual_style, continuity_guide, prompts; each prompt item "
        "contains scene_no, shot_id, image_prompt. Do not change or expose the Hindi narration.\n"
        "SHOT JOBS:\n" + json.dumps(jobs, ensure_ascii=False) +
        "\nRESEARCH EVIDENCE (use only to check factual plausibility):\n" +
        json.dumps(research, ensure_ascii=False) +
        "\nSTORY TOPIC AND TITLE:\n" +
        json.dumps({"topic": script.get("topic"), "title": script.get("title")}, ensure_ascii=False)
    )

    # Stage 3: generate shot prompts once; retries stay inside the same model request.
    prompt_checkpoint = _load_checkpoint("03_flux_prompts.json")
    if prompt_checkpoint is None:
        result, model = base._generate_json(prompt, "FLUX2_KLEIN_PROMPTS", task="image_prompt")
        prompt_checkpoint = {"result": result, "model": model}
        _save_checkpoint("03_flux_prompts.json", prompt_checkpoint)
    result = prompt_checkpoint["result"]
    model = prompt_checkpoint["model"]
    returned = result.get("prompts")
    if not isinstance(returned, list):
        raise RuntimeError("Gemini image prompts are not a JSON list.")

    # Stage 4: QA uses the same two-model Gemini rotation; it is not a separate provider.
    review_prompt = (
        "You are a careful visual QA reviewer for FLUX.2 Klein educational images. "
        "Review every prompt against its exact shot job and supplied research. Check narration-beat "
        "match, scientific plausibility, one clear subject/action, camera and spatial composition, "
        "educational 3D diagram style, matte surfaces, clean background, no cinematic/photorealistic "
        "photo styling, no text/labels/logos/watermarks/borders/UI, and no unsupported details. "
        "Return strict JSON only with approved (boolean) and issues (array). Each issue identifies "
        "scene_no, shot_id and a specific correction. If all pass, approved=true and issues=[]. "
        "Do not assume detailed prompts are correct.\nSHOT JOBS:\n"
        + json.dumps(jobs, ensure_ascii=False)
        + "\nGEMINI PROMPTS:\n" + json.dumps(returned, ensure_ascii=False)
        + "\nRESEARCH:\n" + json.dumps(research, ensure_ascii=False)
    )
    review = _load_checkpoint("04_prompt_review.json")
    if review is None:
        review, reviewer_model = base._generate_json(
            review_prompt, "FLUX_PROMPT_REVIEW", task="image_prompt_review"
        )
        _save_checkpoint("04_prompt_review.json", {"review": review, "model": reviewer_model})
    else:
        reviewer_model = review["model"]
        review = review["review"]
    if not isinstance(review.get("approved"), bool) or not isinstance(review.get("issues"), list):
        raise RuntimeError("Gemini FLUX prompt review returned an invalid review schema.")
    print("FLUX_PROMPT_REVIEW:", reviewer_model,
          "approved=", review["approved"], "issues=", len(review["issues"]), flush=True)

    if not review["approved"] or review["issues"]:
        revision_checkpoint = _load_checkpoint("05_prompt_revision.json")
        if revision_checkpoint is None:
            revision_prompt = (
                "Revise the supplied FLUX image prompts using the QA findings. "
                "Keep every scene_no and shot_id exactly once. Preserve the narration beat, scientific "
                "accuracy, educational 3D diagram/cutaway style where appropriate, matte surfaces, clean "
                "background, and absolutely no text or logos. Use precise compact English technical phrasing. "
                "Do not add unsupported details. Return strict JSON only with visual_style, continuity_guide, "
                "prompts; each prompt item contains scene_no, shot_id, image_prompt.\nSHOT JOBS:\n"
                + json.dumps(jobs, ensure_ascii=False)
                + "\nORIGINAL PROMPTS:\n" + json.dumps(returned, ensure_ascii=False)
                + "\nQA FINDINGS:\n" + json.dumps(review["issues"], ensure_ascii=False)
                + "\nRESEARCH:\n" + json.dumps(research, ensure_ascii=False)
            )
            revised, revision_model = base._generate_json(
                revision_prompt, "FLUX_PROMPT_REVISION", task="image_prompt_revision"
            )
            revision_checkpoint = {"result": revised, "model": revision_model}
            _save_checkpoint("05_prompt_revision.json", revision_checkpoint)
        revised_prompts = revision_checkpoint["result"].get("prompts")
        revision_model = revision_checkpoint["model"]
        if not isinstance(revised_prompts, list):
            raise RuntimeError("Gemini FLUX prompt revision did not return a prompt list.")

        final_review_checkpoint = _load_checkpoint("06_final_prompt_review.json")
        if final_review_checkpoint is None:
            final_review_prompt = review_prompt.replace(
                json.dumps(returned, ensure_ascii=False),
                json.dumps(revised_prompts, ensure_ascii=False),
            )
            final_review, final_reviewer_model = base._generate_json(
                final_review_prompt, "FLUX_PROMPT_FINAL_REVIEW", task="image_prompt_review"
            )
            final_review_checkpoint = {"review": final_review, "model": final_reviewer_model}
            _save_checkpoint("06_final_prompt_review.json", final_review_checkpoint)
        final_review = final_review_checkpoint["review"]
        final_reviewer_model = final_review_checkpoint["model"]
        if (not isinstance(final_review.get("approved"), bool)
                or not isinstance(final_review.get("issues"), list)
                or not final_review["approved"] or final_review["issues"]):
            raise RuntimeError("Revised FLUX prompts did not pass Gemini's final review.")
        returned = revised_prompts
        model = (f"{model} + reviewed:{reviewer_model} + revised:{revision_model} "
                 f"+ final_reviewed:{final_reviewer_model}")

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
            if len(value.split()) < 45 or len(value) < 300:
                raise RuntimeError(f"Prompt is too short to communicate the shot clearly: scene {no}, shot {shot['shot_id']}")
            value = _complete_prompt_framing(value, str(shot["shot_id"]))
            value = _enforce_educational_style(value)
            shot["image_prompt"] = value

    plan["visual_style"] = "Research-grounded 3D educational infographic and scientific explainer; matte surfaces, clean background, restrained colour-coded layers; no text in generated images"
    plan["continuity_guide"] = _clean(result.get("continuity_guide")) or "Keep recurring subjects and locations visually consistent."
    plan["prompt_model"] = model
    script["visual_plan"] = plan

    final_jobs = []
    for scene in scenes:
        for shot in scene.get("shots", []):
            final_jobs.append({
                "scene_no": int(scene.get("scene_no")),
                "shot_id": str(shot["shot_id"]),
                "image_prompt": shot["image_prompt"],
                "visual_description": shot.get("visual_description", ""),
                "duration_seconds": float(shot.get("duration_seconds") or 6),
                "motion": shot.get("motion", "slow_zoom_in")
            })
    package = {
        "script": script, "research": research, "visual_plan": plan,
        "jobs": final_jobs,
        "settings": {"enable_chatterbox": os.getenv("CHATTERBOX_ENABLED", "true").lower() == "true"}
    }
    _save_checkpoint("07_production_input.json", package)
    (OUT / "production_input.json").write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "visual_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print("FULL_SYSTEM_READY scenes=", len(scenes), "shots=", len(final_jobs), "prompt_model=", model, flush=True)
    print("IMAGE_SEARCH_DISABLED: all shot images are generated by FLUX.2 Klein.", flush=True)
    return OUT / "production_input.json"

if __name__ == "__main__":
    build()
