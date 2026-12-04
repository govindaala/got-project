"""Optional AnimateDiff backend for short image-conditioned motion clips.

Requires a compatible local SD 1.5 checkpoint and AnimateDiff motion adapter.
This module imports Diffusers only when called and refuses CPU diffusion.
"""
from __future__ import annotations

import os
from pathlib import Path


def generate_animatediff_clip(
    prompt: str,
    output_path: str | Path,
    *,
    base_model_id: str | None = None,
    motion_adapter_id: str | None = None,
    num_frames: int = 16,
    steps: int = 20,
    seed: int = 20261204,
) -> Path:
    import torch
    from diffusers import AnimateDiffPipeline, MotionAdapter
    from diffusers.utils import export_to_video

    if not torch.cuda.is_available():
        raise RuntimeError("AnimateDiff requires CUDA in this project; CPU fallback is disabled.")
    memory = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
    if memory < 8:
        raise RuntimeError(f"AnimateDiff requires at least 8 GiB VRAM; detected {memory:.1f} GiB.")

    base = base_model_id or os.getenv(
        "ANIMATEDIFF_BASE_MODEL", "runwayml/stable-diffusion-v1-5"
    )
    adapter = motion_adapter_id or os.getenv(
        "ANIMATEDIFF_MOTION_ADAPTER", "guoyww/animatediff-motion-adapter-v1-5-2"
    )
    dtype = torch.float16
    motion = MotionAdapter.from_pretrained(adapter, torch_dtype=dtype)
    pipe = AnimateDiffPipeline.from_pretrained(
        base, motion_adapter=motion, torch_dtype=dtype
    )
    if memory < 12:
        pipe.enable_model_cpu_offload()
    else:
        pipe.to("cuda")
    pipe.enable_vae_slicing()
    generator = torch.Generator(device="cuda").manual_seed(seed)
    result = pipe(
        prompt=prompt, num_frames=num_frames, num_inference_steps=steps,
        guidance_scale=7.5, generator=generator,
    )
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    export_to_video(result.frames[0], str(target), fps=8)
    if not target.is_file() or target.stat().st_size < 20_000:
        raise RuntimeError("AnimateDiff did not produce a valid video file.")
    del result, pipe, motion
    torch.cuda.empty_cache()
    return target
