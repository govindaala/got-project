"""Optional photorealistic cinematic still generation using OpenAI Images API.

If OPENAI_API_KEY is not configured or image generation fails, the renderer keeps
its existing local illustrated scenes. No remote service is silently required.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path

import requests


def generate_news_stills(fact: dict, output_dir: str | Path) -> list[str]:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        print("OPENAI_API_KEY absent; using local illustrated scene renderer.")
        return []
    prompts = fact.get("visual_scenes", [])
    if not prompts:
        return []
    out = Path(output_dir) / "cinematic_stills"
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for index, prompt in enumerate(prompts[:5], start=1):
        target = out / f"scene_{index:02d}.png"
        if target.exists() and target.stat().st_size > 20_000:
            paths.append(str(target))
            continue
        response = requests.post(
            "https://api.openai.com/v1/images/generations",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": os.getenv("NEWS_IMAGE_MODEL", "gpt-image-1"),
                "prompt": (
                    "Create a photorealistic editorial documentary still for a Hindi Indian news video. "
                    "Vertical 9:16, cinematic natural lighting, realistic details, no text, no watermark. "
                    "Do not depict identifiable real politicians or fabricate documentary evidence. "
                    + str(prompt)
                ),
                "size": "1024x1536",
                "quality": "medium",
                "n": 1,
            },
            timeout=(20, 180),
        )
        response.raise_for_status()
        data = response.json()["data"][0]
        encoded = data.get("b64_json")
        if not encoded:
            raise RuntimeError("Image API response did not include b64_json")
        target.write_bytes(base64.b64decode(encoded))
        paths.append(str(target))
        print(f"Generated cinematic still {index}/{min(len(prompts),5)}")
    return paths
