"""Offline local image generation with optional ControlNet and LoRA.

All weights are loaded from local paths. No hosted inference or paid API is used.
ControlNet and LoRA remain opt-in because their checkpoints must match the base
model family and their licenses must be checked independently.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).parent
DEFAULT_MODEL = ROOT / "models" / "sdxl-turbo"


def _truthy(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


@lru_cache(maxsize=4)
def _load_pipeline(model_path: str, controlnet_path: str = "", lora_path: str = ""):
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
            "No CUDA/MPS accelerator detected. CPU diffusion is disabled by default."
        )

    if controlnet_path:
        from diffusers import ControlNetModel, StableDiffusionXLControlNetPipeline
        controlnet = ControlNetModel.from_pretrained(
            controlnet_path, torch_dtype=dtype, local_files_only=True,
            use_safetensors=True,
        )
        pipe = StableDiffusionXLControlNetPipeline.from_pretrained(
            str(path), controlnet=controlnet, torch_dtype=dtype,
            local_files_only=True, use_safetensors=True,
        )
    else:
        pipe = AutoPipelineForText2Image.from_pretrained(
            str(path), torch_dtype=dtype, local_files_only=True,
            use_safetensors=True,
        )

    if device == "cuda":
        vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
        if vram_gb < 8:
            pipe.enable_model_cpu_offload()
        else:
            pipe.to("cuda")
    else:
        pipe.to(device)
    if hasattr(pipe, "enable_attention_slicing"):
        pipe.enable_attention_slicing()
    if hasattr(pipe, "enable_vae_slicing"):
        pipe.enable_vae_slicing()
    if lora_path:
        pipe.load_lora_weights(lora_path)
    return pipe, device


def generate_news_stills(fact: dict, output_dir: str | Path) -> list[str]:
    """Generate up to four vertical stills; optionally apply ControlNet and LoRA."""
    prompts = fact.get("visual_scenes", [])
    if not prompts:
        return []

    model_path = os.getenv("LOCAL_IMAGE_MODEL_PATH", str(DEFAULT_MODEL)).strip()
    if not Path(model_path).is_dir():
        print("Local SDXL-Turbo model is not installed; using offline documentary graphics.")
        return []

    controlnet_path = os.getenv("LOCAL_CONTROLNET_MODEL_PATH", "").strip()
    control_image_path = os.getenv("CONTROL_IMAGE_PATH", "").strip()
    lora_path = os.getenv("LOCAL_IMAGE_LORA_PATH", "").strip()
    if controlnet_path and not Path(controlnet_path).is_dir():
        print("Configured ControlNet path is missing; disabling ControlNet for this run.")
        controlnet_path = ""
    if lora_path and not Path(lora_path).exists():
        print("Configured LoRA path is missing; disabling LoRA for this run.")
        lora_path = ""
    if controlnet_path and not control_image_path:
        print("ControlNet is configured without CONTROL_IMAGE_PATH; disabling ControlNet.")
        controlnet_path = ""

    try:
        pipe, device = _load_pipeline(model_path, controlnet_path, lora_path)
    except Exception as exc:
        print(f"Local image model unavailable; using offline graphics: {exc}")
        return []

    from PIL import Image, ImageFilter
    import torch

    control_image = None
    if controlnet_path:
        source = Path(control_image_path)
        if source.is_file():
            control_image = Image.open(source).convert("RGB").resize((1024, 1024))
            control_image = control_image.filter(ImageFilter.FIND_EDGES).convert("RGB")
        else:
            print("Control image not found; disabling ControlNet for this run.")
            controlnet_path = ""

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
        generator = torch.Generator(device=device).manual_seed(20261204 + index)
        kwargs = {
            "prompt": full_prompt, "height": 1024, "width": 576,
            "num_inference_steps": 4, "guidance_scale": 0.0,
            "generator": generator,
        }
        if control_image is not None:
            kwargs["image"] = control_image
            kwargs["controlnet_conditioning_scale"] = 0.65
        result = pipe(**kwargs)
        result.images[0].save(target, format="PNG", optimize=True)
        paths.append(str(target))
        print(f"Generated local still {index}/{min(len(prompts), 4)}")
    return paths
