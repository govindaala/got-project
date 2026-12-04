"""Offline, local-model cinematic still generation.

No hosted inference, paid API, API key, or network request is used here.
If a local Diffusers model is installed and a supported accelerator is available,
it generates editorial stills. Otherwise the existing procedural renderer is used.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).parent
DEFAULT_MODEL = ROOT / "models" / "sdxl-turbo"


def _truthy(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


@lru_cache(maxsize=1)
def _load_pipeline(model_path: str):
    import torch
    from diffusers import AutoPipelineForText2Image

    path = Path(model_path)
    if not path.is_dir():
        raise FileNotFoundError(f"Local image model not found: {path}")

    if torch.cuda.is_available():
        dtype, device = torch.float16, "cuda"
    elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        dtype, device = torch.float16, "mps"
    elif _truthy("ALLOW_CPU_DIFFUSION"):
        dtype, device = torch.float32, "cpu"
    else:
        raise RuntimeError(
            "No CUDA/MPS accelerator detected. CPU diffusion is disabled by default; "
            "set ALLOW_CPU_DIFFUSION=1 only if you accept very slow generation."
        )

    pipe = AutoPipelineForText2Image.from_pretrained(
        str(path), torch_dtype=dtype, local_files_only=True, use_safetensors=True
    )
    if device == "cuda":
        try:
            vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
        except Exception:
            vram_gb = 0
        if vram_gb and vram_gb < 8:
            pipe.enable_model_cpu_offload()
        else:
            pipe.to("cuda")
    else:
        pipe.to(device)
    pipe.enable_attention_slicing()
    if hasattr(pipe, "enable_vae_slicing"):
        pipe.enable_vae_slicing()
    return pipe, device


def generate_news_stills(fact: dict, output_dir: str | Path) -> list[str]:
    """Generate up to four vertical stills from a locally installed SDXL-Turbo model."""
    prompts = fact.get("visual_scenes", [])
    if not prompts:
        return []

    model_path = os.getenv("LOCAL_IMAGE_MODEL_PATH", str(DEFAULT_MODEL)).strip()
    if not Path(model_path).is_dir():
        print("Local SDXL-Turbo model is not installed; using offline documentary graphics.")
        return []

    try:
        pipe, device = _load_pipeline(model_path)
    except Exception as exc:
        print(f"Local image model unavailable; using offline graphics: {exc}")
        return []

    import torch

    out = Path(output_dir) / "cinematic_stills"
    out.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []
    for index, prompt in enumerate(prompts[:4], start=1):
        target = out / f"local_scene_{index:02d}.png"
        if target.exists() and target.stat().st_size > 20_000:
            paths.append(str(target))
            continue

        full_prompt = (
            "High-end Indian current-affairs documentary cinematography, "
            "photorealistic editorial illustration, vertical composition, "
            "natural cinematic lighting, rich but realistic color grading, "
            "professional camera lens, detailed environment, coherent geometry, "
            "no words, no typography, no watermark, no logos, no identifiable "
            "real politicians, do not depict an invented event as real footage. "
            + str(prompt)
        )
        try:
            generator = torch.Generator(device=device).manual_seed(20261204 + index)
        except Exception:
            generator = None
        result = pipe(
            prompt=full_prompt, height=1024, width=576,
            num_inference_steps=4, guidance_scale=0.0, generator=generator,
        )
        result.images[0].save(target, format="PNG", optimize=True)
        paths.append(str(target))
        print(f"Generated local SDXL-Turbo still {index}/{min(len(prompts), 4)}")
    return paths
