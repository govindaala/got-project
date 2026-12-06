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
    words = len(str(fact.get("script", "")).split())
    if count is None:
        count = max(15, min(25, round(words / 8)))
    source = fact.get("visual_scenes") or []
    prompts = []
    for item in source:
        prompt = " ".join(str(item).split())
        if prompt and prompt not in prompts:
            prompts.append(prompt)
        if len(prompts) == count:
            break
    base_prompts = list(prompts)
    variations = [
        "wide establishing shot, slow dolly-in",
        "medium shot, slow lateral tracking camera",
        "low-angle shot, subtle crane movement",
        "close-up details, shallow depth of field",
        "aerial establishing shot, smooth forward motion",
    ]
    while len(prompts) < count:
        scene_number = len(prompts) + 1
        base = base_prompts[len(prompts) % len(base_prompts)] if base_prompts else (
            f"A cinematic Indian current-affairs documentary scene, sequence beat {scene_number:02d}"
        )
        prompts.append(
            f"{base}, {variations[len(prompts) % len(variations)]}, "
            f"distinct sequence beat {scene_number:02d}"
        )
    style_lock = (
        "cinematic Indian current-affairs documentary, photorealistic natural lighting, "
        "consistent muted teal-and-amber grade, 35mm documentary lens, subtle film grain, "
        "realistic Indian locations, physically plausible movement, no captions, no logos, "
        "no watermarks, vertical 9:16 composition"
    )
    return [f"{prompt}, {style_lock}" for prompt in prompts]


def _embed_scene_prompts(prompts: list[str]) -> str:
    return json.dumps(json.dumps(prompts, ensure_ascii=False), ensure_ascii=False)
