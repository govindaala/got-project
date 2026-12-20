#!/usr/bin/env python3
"""Build a research-grounded Hindi science storyboard and precise FLUX.2 Klein shot prompts."""
import json, os, re
from pathlib import Path
import z_image_base_pipeline as base

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "z_image_output"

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
            "Camera and framing: use a medium-wide documentary shot at a natural eye-level "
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


def build():
    OUT.mkdir(parents=True, exist_ok=True)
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
                "scene_no": scene_no,
                "shot_id": shot_id,
                "script_text": _clean(shot.get("script_text") or scene.get("narration_excerpt")),
                "visual_description": _clean(shot.get("visual_description") or scene.get("visual_description")),
                "duration_seconds": float(shot.get("duration_seconds") or 6),
                "motion": shot.get("motion") or "slow_zoom_in"
            })

    # Ask Gemini for image-making instructions, not a second story. Every prompt is
    # tied to the exact narration beat and visual description for its shot.
    prompt = (
        "You are a senior science-documentary cinematographer and an expert prompt writer "
        "for FLUX.2 Klein 4B. Convert each supplied shot into ONE immediately renderable "
        "image prompt. The image model should not have to invent missing scene logic. "
        "Write in clear, concrete English, normally 120-170 words per prompt. "
        "For EACH shot, explicitly specify: (1) the exact primary subject and its visible "
        "physical features; (2) the single action/state frozen in this frame; (3) the "
        "scientifically plausible location and only the essential surrounding objects; "
        "(4) foreground, midground and background placement; (5) shot size and camera "
        "angle chosen for this beat; (6) natural, motivated lighting; (7) a restrained "
        "colour palette, material textures and depth; and (8) what must remain visually "
        "consistent with recurring subjects/locations from other shots. Put the main "
        "subject in a clear focal position and make the intended event instantly readable. "
        "Do not use vague directions such as 'futuristic science', 'beautiful', 'amazing' "
        "or generic cinematic filler. Do not add decorative objects that are not in the "
        "script or evidence. Do not depict a scientific claim, mechanism, instrument, "
        "species, place, or result that the supplied research does not support. If a scene "
        "is a conceptual reconstruction, describe it as a plausible editorial reconstruction, "
        "not as documentary evidence or an actual photograph. Avoid illegible tiny detail. "
        "One continuous full-bleed vertical 9:16 composition; no collage, split-screen, "
        "poster, infographic, chart, text, letters, numbers, labels, captions, logos, "
        "watermarks, borders, frames or UI. Do not request text inside the image. "
        "Prompts must be distinct: never reuse one generic prompt with only the subject "
        "name changed. Preserve exact scene/shot IDs and return every ID exactly once. "
        "Return strict JSON only with keys visual_style, continuity_guide, prompts; each "
        "prompts item has scene_no, shot_id, image_prompt. The visual_style should be "
        "short and consistent across the whole reel. The continuity_guide should identify "
        "recurring subjects and stable appearance details, but must not invent any.\n"
        "SHOT JOBS:\n" + json.dumps(jobs, ensure_ascii=False) +
        "\nRESEARCH EVIDENCE (use only to check factual plausibility):\n" +
        json.dumps(research, ensure_ascii=False) +
        "\nSTORY TOPIC AND TITLE:\n" +
        json.dumps({"topic": script.get("topic"), "title": script.get("title")}, ensure_ascii=False)
    )
    result, model = base._generate_json(prompt, "FLUX2_KLEIN_PROMPTS", task="image_prompt")
    returned = result.get("prompts")
    if not isinstance(returned, list):
        raise RuntimeError("Gemini image prompts are not a JSON list.")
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
            if len(value.split()) < 90 or len(value) < 500:
                raise RuntimeError(f"Prompt lacks sufficient concrete detail: scene {no}, shot {shot['shot_id']}")
            # Do not discard an otherwise valid, detailed shot because the model
            # omitted one literal camera/framing keyword. Complete those cues
            # deterministically so FLUX receives a fully specified prompt.
            value = _complete_prompt_framing(value, str(shot["shot_id"]))
            shot["image_prompt"] = value

    plan["visual_style"] = _clean(result.get("visual_style")) or "Photorealistic, research-grounded cinematic science documentary"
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
    (OUT / "production_input.json").write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "visual_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print("FULL_SYSTEM_READY scenes=", len(scenes), "shots=", len(final_jobs), "prompt_model=", model, flush=True)
    print("IMAGE_SEARCH_DISABLED: all shot images are generated by FLUX.2 Klein.", flush=True)
    return OUT / "production_input.json"

if __name__ == "__main__":
    build()
