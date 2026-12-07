"""Build deterministic scene prompts for the Kaggle ComfyUI/LTX image-to-video pipeline.

This module deliberately fails closed: when cinematic generation is requested,
missing credentials, GPU inference errors, or fewer than five clips stop the
build instead of silently falling back to a still-image slideshow.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path


KAGGLE_KERNEL_NAME = "got-project-cinematic-scene-generator"


def _run(
    command: list[str], *, cwd: Path | None = None,
    timeout: int = 1800, env: dict[str, str] | None = None,
) -> str:
    result = subprocess.run(
        command, cwd=str(cwd) if cwd else None, env=env, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
    )
    print(result.stdout)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}")
    return result.stdout
def _scene_prompts(fact: dict, count: int | None = None) -> list[str]:
    """Create enough distinct visual beats for the complete narration.

    LTX clips are approximately four seconds each. The narration is typically
    spoken at 2–3 words/second, so one visual beat per seven script words is a
    conservative estimate. There is deliberately no 25-scene ceiling: long
    scripts must not silently stretch a short fixed set of clips over the audio.
    """
    words = len(str(fact.get("script", "")).split())
    if count is None:
        count = max(15, (words + 6) // 7)
    if count < 1:
        raise ValueError("Scene count must be at least one.")

    source = fact.get("visual_scenes") or []
    base_prompts = []
    for item in source:
        prompt = " ".join(str(item).split())
        if prompt and prompt not in base_prompts:
            base_prompts.append(prompt)

    if not base_prompts:
        topic = " ".join(str(fact.get("topic", "Indian current affairs")).split())
        base_prompts = [f"Documentary visual about {topic}"]

    variations = [
        "wide establishing shot, slow dolly-in",
        "medium shot, slow lateral tracking camera",
        "low-angle shot, subtle crane movement",
        "close-up details, shallow depth of field",
        "aerial establishing shot, smooth forward motion",
        "over-the-shoulder documentary shot, gentle camera drift",
    ]
    prompts = []
    for index in range(count):
        base = base_prompts[index % len(base_prompts)]
        variation = variations[index % len(variations)]
        beat = index + 1
        prompts.append(f"{base}, {variation}, distinct sequence beat {beat:03d}")

    style_lock = (
        "cinematic Indian current-affairs documentary, photorealistic natural lighting, "
        "consistent muted teal-and-amber grade, 35mm documentary lens, subtle film grain, "
        "realistic Indian locations, physically plausible movement, no captions, no logos, "
        "no watermarks, vertical 9:16 composition"
    )
    return [f"{prompt}, {style_lock}" for prompt in prompts]


def _embed_scene_prompts(prompts: list[str]) -> str:
    return json.dumps(json.dumps(prompts, ensure_ascii=False), ensure_ascii=False)
