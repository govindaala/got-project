"""Image-first scene pipeline with a reusable character bible.

This creates a character reference sheet before scene stills, then repeats the
same visual identity description and seed policy across the scene prompts.
It is a prompt-consistency workflow; strict identity locking requires a
reference-conditioned ComfyUI/IP-Adapter or LTX Ingredients workflow.
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def build_character_bible(fact: dict) -> dict:
    supplied = fact.get("characters") or []
    if supplied:
        characters = supplied
    else:
        characters = [{
            "id": "recurring_documentary_citizen",
            "description": (
                "A fictional, non-identifiable Indian adult citizen, early 30s, "
                "medium-brown skin, short dark hair, simple neutral everyday clothing; "
                "same face, hairstyle, age and clothing in every scene"
            ),
        }]
    return {
        "style": "cinematic Indian documentary realism, natural skin texture, consistent lighting and color grade",
        "characters": characters,
        "negative_prompt": "different face, changing age, changing hairstyle, extra fingers, distorted hands, text, watermark, logo, celebrity likeness",
        "identity_lock": "prompt_level_only",
    }


def generate_image_first_assets(fact: dict, output_dir: str | Path) -> list[Path]:
    """Generate character sheet first, then scene images with shared character prompts."""
    model_path = Path(os.getenv("LOCAL_IMAGE_MODEL_PATH", "models/sdxl-turbo")).expanduser()
    if not model_path.is_dir():
        raise RuntimeError(f"Local image model is not installed: {model_path}")
    import torch
    from diffusers import AutoPipelineForText2Image

    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu" and os.getenv("ALLOW_CPU_DIFFUSION", "").lower() not in {"1", "true"}:
        raise RuntimeError("Image generation requires CUDA; CPU diffusion is disabled.")
    pipe = AutoPipelineForText2Image.from_pretrained(
        str(model_path), torch_dtype=torch.float16 if device == "cuda" else torch.float32,
        local_files_only=True, use_safetensors=True,
    )
    if device == "cuda":
        if torch.cuda.get_device_properties(0).total_memory < 8 * 1024**3:
            pipe.enable_model_cpu_offload()
        else:
            pipe.to("cuda")
    else:
        pipe.to("cpu")
    pipe.enable_attention_slicing()
    out = Path(output_dir) / "image_first"
    out.mkdir(parents=True, exist_ok=True)
    bible = build_character_bible(fact)
    (out / "character_bible.json").write_text(
        json.dumps(bible, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    character_text = "; ".join(str(c.get("description", "")) for c in bible["characters"])
    style = bible["style"]
    sheet = out / "character_reference_sheet.png"
    if not sheet.exists():
        prompt = (
            "Character design reference sheet, three consistent views of the same "
            "fictional person: front portrait, three-quarter portrait, full body, "
            f"{character_text}. {style}. Plain neutral background, no text."
        )
        pipe(prompt=prompt, height=1024, width=768, num_inference_steps=4,
             guidance_scale=0.0, generator=torch.Generator(device=device).manual_seed(81501)
        ).images[0].save(sheet)
    generated = []
    for index, scene in enumerate((fact.get("visual_scenes") or [])[:8], 1):
        target = out / f"scene_{index:02d}.png"
        if not target.exists():
            prompt = (
                f"{scene}. Character identity must match the reference bible: "
                f"{character_text}. {style}. {bible['negative_prompt']}."
            )
            pipe(prompt=prompt, height=1024, width=576, num_inference_steps=4,
                 guidance_scale=0.0, generator=torch.Generator(device=device).manual_seed(81501 + index)
            ).images[0].save(target)
        generated.append(target)
    del pipe
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return generated
