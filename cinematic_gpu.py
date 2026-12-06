"""Run LTX-Video text-to-video inference on a Kaggle GPU and fetch clips.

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
    # Aim for roughly 3-4 seconds per generated clip across the finished narration.
    # Whitespace token count is a practical duration proxy for the Hindi script.
    if count is None:
        count = max(15, min(25, round(len(str(fact.get('script', '')).split()) / 8)))
    source = fact.get("visual_scenes") or []
    prompts = []
    for item in source:
        text = " ".join(str(item).split())
        if text and text not in prompts:
            prompts.append(text)
        if len(prompts) == count:
            break
    base_prompts = list(prompts)
    while len(prompts) < count:
        base = base_prompts[len(prompts) % len(base_prompts)] if base_prompts else (
            "A cinematic Indian current-affairs documentary scene"
        )
        variation = [
            "wide establishing shot, slow dolly-in",
            "medium shot, slow lateral tracking camera",
            "low-angle shot, subtle crane movement",
            "close-up details, shallow depth of field",
            "aerial establishing shot, smooth forward motion",
        ][len(prompts) % 5]
        prompts.append(f"{base}, {variation}, realistic motion, coherent natural movement, 9:16 vertical composition")
    style_lock = (
        "cinematic Indian current-affairs documentary, photorealistic natural lighting, "
        "consistent muted teal-and-amber grade, 35mm documentary lens, subtle film grain, "
        "realistic Indian locations, physically plausible movement, no captions, no logos, "
        "no watermarks, vertical 9:16 composition"
    )
    return [f"{prompt}, {style_lock}" for prompt in prompts]


def _embed_scene_prompts(prompts: list[str]) -> str:
    """Return a safely quoted JSON string literal for the remote Kaggle script."""
    return json.dumps(json.dumps(prompts, ensure_ascii=False), ensure_ascii=False)


def generate_cinematic_scenes(fact: dict, output_dir: str | Path) -> list[Path]:
    username = os.getenv("KAGGLE_USERNAME", "").strip()
    token = os.getenv("KAGGLE_API_TOKEN", "").strip()
    if not username or not token:
        raise RuntimeError(
            "Cinematic GPU generation requires KAGGLE_USERNAME and KAGGLE_KEY1 "
            "secrets in the YT_TOKEN_ID GitHub environment."
        )

    root = Path(__file__).resolve().parent
    kernel_dir = root / "kaggle-cinematic-kernel"
    result_dir = Path(output_dir)
    kernel_dir.mkdir(parents=True, exist_ok=True)
    result_dir.mkdir(parents=True, exist_ok=True)

    prompts = _scene_prompts(fact)
    (kernel_dir / "scene_prompts.json").write_text(
        json.dumps(prompts, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    kernel_code = r'''import json, subprocess, sys, time
from pathlib import Path

# Kaggle's base image supplies CUDA/PyTorch. Install only the inference stack.
subprocess.check_call([
    sys.executable, "-m", "pip", "install", "--quiet",
    "six==1.17.0", "diffusers==0.35.1", "transformers==4.57.6",
    "accelerate==1.2.1", "huggingface_hub<1.0", "imageio-ffmpeg",
    "sentencepiece", "safetensors"
])

# Fail before downloading model weights if the pinned stack is incompatible.
import transformers
import torch
from diffusers import LTXPipeline
from diffusers.utils import export_to_video

assert torch.cuda.is_available(), "Kaggle GPU is unavailable; refusing CPU fallback."
gpu_count = torch.cuda.device_count()
props = torch.cuda.get_device_properties(0)
print(
    f"GPU PREFLIGHT PASSED: {props.name}, {props.total_memory / 1024**3:.1f} GiB VRAM, "
    f"visible CUDA devices={gpu_count}"
)
import diffusers
print(f"VERSIONS: torch={torch.__version__}, transformers={transformers.__version__}, diffusers={diffusers.__version__}")

prompts = json.loads(__SCENE_PROMPTS_JSON__)
out = Path("/kaggle/working")
out.mkdir(parents=True, exist_ok=True)

pipe = LTXPipeline.from_pretrained(
    "Lightricks/LTX-Video",
    torch_dtype=torch.float16,
    use_safetensors=True,
)
# T4 has 16 GiB-class VRAM and does not support BF16. FP16 + model CPU offload
# keeps the LTX 2B pipeline within the available memory budget.
pipe.enable_model_cpu_offload()
pipe.vae.enable_slicing()
pipe.vae.enable_tiling()

manifest = {
    "model": "Lightricks/LTX-Video",
    "gpu": props.name,
    "vram_gib": round(props.total_memory / 1024**3, 2),
    "clips": []
}
for index, prompt in enumerate(prompts, start=1):
    print(f"Generating LTX scene {index}/{len(prompts)}")
    torch.manual_seed(7300 + index)
    result = pipe(
        prompt=prompt,
        num_videos_per_prompt=1,
        num_inference_steps=30,
        num_frames=49,
        width=512,
        height=896,
        guidance_scale=5.0,
    )
    target = out / f"scene_{index:02d}.mp4"
    export_to_video(result.frames[0], str(target), fps=12)
    if not target.exists() or target.stat().st_size < 100_000:
        raise RuntimeError(f"Generated scene {index} is missing or unexpectedly small")
    manifest["clips"].append({
        "file": target.name, "bytes": target.stat().st_size, "prompt": prompt
    })
    del result
    import gc
    gc.collect()
    torch.cuda.empty_cache()

(out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
print(json.dumps(manifest, ensure_ascii=False, indent=2))
'''
    kernel_code = kernel_code.replace("__SCENE_PROMPTS_JSON__", _embed_scene_prompts(prompts))
    (kernel_dir / "generate.py").write_text(kernel_code, encoding="utf-8")
    metadata = {
        "id": f"{username}/{KAGGLE_KERNEL_NAME}",
        "title": KAGGLE_KERNEL_NAME,
        "code_file": "generate.py",
        "language": "python",
        "kernel_type": "script",
        "is_private": True,
        "enable_gpu": True,
        "machine_shape": os.getenv("KAGGLE_ACCELERATOR", "NvidiaTeslaT4"),
        "enable_internet": True,
        "dataset_sources": [],
        "competition_sources": [],
        "kernel_sources": [],
        "model_sources": [],
    }
    (kernel_dir / "kernel-metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )

    _run([sys.executable, "-m", "pip", "install", "--quiet", "--upgrade", "six==1.17.0", "kaggle"], timeout=900)
    env = os.environ.copy()
    env["KAGGLE_USERNAME"] = username
    env["KAGGLE_API_TOKEN"] = token
    handle = f"{username}/{KAGGLE_KERNEL_NAME}"
    _run(
        ["kaggle", "kernels", "push", "-p", str(kernel_dir)],
        timeout=900, env=env,
    )

    completed = False
    # Bound GitHub runner time. Kaggle CLI currently has no supported cancel command;
    # on timeout, report the last status and stop a queued session in Kaggle UI.
    last_status = ""
    deadline = time.monotonic() + 60 * 60
    while time.monotonic() < deadline:
        last_status = _run(["kaggle", "kernels", "status", handle], timeout=90, env=env)
        normalized = last_status.lower()
        if "complete" in normalized or "success" in normalized:
            completed = True
            break
        if "error" in normalized or "failed" in normalized:
            _run(["kaggle", "kernels", "logs", handle], timeout=180, env=env)
            raise RuntimeError("Kaggle LTX-Video inference failed; no slideshow fallback is allowed.")
        time.sleep(30)
    if not completed:
        raise TimeoutError(
            "Kaggle GPU job did not complete within 60 minutes. Last status: "
            + last_status.strip()
            + ". Kaggle CLI does not expose a supported cancel command; stop any queued "
              "session from Kaggle's Active Sessions UI before retrying."
        )

    _run(
        ["kaggle", "kernels", "output", handle, "-p", str(result_dir), "--force"],
        timeout=1800, env=env,
    )
    manifest_path = result_dir / "manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError("Kaggle completed without returning the AI scene manifest.")
    clips = sorted(result_dir.glob("scene_*.mp4"))
    if len(clips) < 15:
        raise RuntimeError(f"Only {len(clips)} AI clips returned; at least fifteen are required.")
    print(f"Verified {len(clips)} generated LTX-Video clips on Kaggle GPU.")
    return clips
