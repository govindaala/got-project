"""Run real CogVideoX text-to-video inference on a Kaggle GPU and fetch clips.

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


def _scene_prompts(fact: dict, count: int = 30) -> list[str]:
    # Thirty independent four-second shots: one Kaggle kernel, one model load.
    shots = [
        "Establishing aerial view of India's Parliament complex at dawn, Indian flag moving gently, slow cinematic push-in",
        "Close-up of the Indian Constitution resting on a dark wooden desk, warm side light, slow focus pull",
        "Wide view of Lok Sabha chamber before a constitutional debate, members as distant non-identifiable figures",
        "Close-up of a large printed map of India on a legislative committee table, hands carefully unfolding it",
        "Animated editorial map of India with state boundaries appearing one by one, restrained neutral colors",
        "Parliament seat icons multiplying uniformly across a clean India map, precise broadcast infographic animation",
        "Close-up of a calculator, population tables and census documents on a policy analyst's desk",
        "Documentary street scene in a northern Indian town, citizens walking past public buildings, natural movement",
        "Documentary street scene in a southern Indian city, busy public square and state transport, natural movement",
        "Two generic state assembly buildings shown in balanced split screen, slow lateral camera move",
        "A balanced brass weighing scale with two miniature state maps on either side, subtle movement",
        "Close-up of a hand tracing state borders on a transparent map sheet, careful measured movement",
        "Wide view of a state legislative assembly hall, empty seats and central speaker's chair",
        "Citizens from different regions watching a public news display, faces not individually identifiable",
        "Close-up of women entering a modern legislative chamber, dignified documentary framing",
        "A row of empty parliamentary seats with nameplates out of focus, slow tracking shot",
        "Election officials examining constituency boundary maps and public records at a large table",
        "Close-up of a pen marking a proposed constituency boundary on a paper map",
        "A public consultation room with citizens and officials discussing a large wall map",
        "Aerial view of a long Indian parliamentary avenue with traffic moving slowly, overcast light",
        "Close-up of a ballot box and inked voter finger as symbolic democratic imagery, no party marks",
        "A large transparent map overlay across a neutral Indian city skyline, cinematic slow pan",
        "Judicial gavel and Constitution book on a courtroom desk, dignified light, slow push-in",
        "Exterior of India's Supreme Court in New Delhi, realistic architecture, slow forward camera movement",
        "Courtroom silhouettes listening to arguments, judges and lawyers not identifiable, respectful documentary style",
        "Close-up of constitutional text and handwritten annotations, shallow depth of field",
        "A group of diverse citizens standing together outside a public institution, hopeful serious mood",
        "Parliament building at sunset, national flag in foreground, slow cinematic pull-back",
        "India map with balanced scales and equal-sized state outlines, clean editorial motion graphic",
        "Final wide cinematic shot of the Constitution of India before the Parliament silhouette, dignified hopeful finish"
    ]
    style = "Vertical 9:16, photorealistic high-end Indian political documentary, coherent natural motion, cinematic lighting, subtle camera movement, accurate architecture, no fabricated identifiable politicians, no party logos, no readable generated text."
    prompts = [f"{shot}. {style}" for shot in shots]
    if count <= len(prompts):
        return prompts[:count]
    return prompts + [f"{prompts[i % len(prompts)]} Alternate documentary camera angle, {style}" for i in range(count - len(prompts))]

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

    prompts = _scene_prompts(fact, count=30)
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
from transformers.utils import FLAX_WEIGHTS_NAME
import torch
from diffusers import CogVideoXPipeline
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

pipe = CogVideoXPipeline.from_pretrained(
    "zai-org/CogVideoX-2b",
    torch_dtype=torch.float16,
    use_safetensors=True,
)
pipe.enable_sequential_cpu_offload()
pipe.vae.enable_slicing()
pipe.vae.enable_tiling()

manifest = {
    "model": "zai-org/CogVideoX-2b",
    "gpu": props.name,
    "vram_gib": round(props.total_memory / 1024**3, 2),
    "clips": []
}
for index, prompt in enumerate(prompts[:30], start=1):
    print(f"Generating cinematic scene {index}/30 (four-second target)")
    torch.manual_seed(7300 + index)
    result = pipe(
        prompt=prompt,
        num_videos_per_prompt=1,
        num_inference_steps=12,
        num_frames=33,
        guidance_scale=6,
    )
    target = out / f"scene_{index:02d}.mp4"
    export_to_video(result.frames[0], str(target), fps=8)
    if not target.exists():
        raise RuntimeError(
            f"Scene {index} export produced no file at {target}. "
            f"Frame count={len(result.frames[0]) if result.frames else 0}"
        )
    clip_bytes = target.stat().st_size
    print(f"EXPORTED scene {index}: {target} ({clip_bytes} bytes)")
    # Short, low-motion four-second shots can legitimately encode below 100 KB.
    # Reject only empty/tiny files; verify the MP4 container signature as well.
    if clip_bytes < 10_000:
        raise RuntimeError(
            f"Scene {index} export is only {clip_bytes} bytes; "
            f"frames={len(result.frames[0]) if result.frames else 0}"
        )
    with target.open("rb") as clip_file:
        if clip_file.read(8)[4:8] != b"ftyp":
            raise RuntimeError(f"Scene {index} export is not a valid MP4 container")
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
        # Kaggle script kernels do not reliably package arbitrary sidecar files.
    # Embed the small prompt payload directly in generate.py so the kernel is self-contained.
    prompt_payload = json.dumps(json.dumps(prompts, ensure_ascii=False))
    kernel_code = kernel_code.replace("__SCENE_PROMPTS_JSON__", prompt_payload)
    (kernel_dir / "generate.py").write_text(kernel_code, encoding="utf-8")
    metadata = {
        "id": f"{username}/{KAGGLE_KERNEL_NAME}",
        "title": KAGGLE_KERNEL_NAME,
        "code_file": "generate.py",
        "language": "python",
        "kernel_type": "script",
        "is_private": True,
        "enable_gpu": True,
        "machine_shape": os.getenv("KAGGLE_ACCELERATOR", "NvidiaL4"),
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
    deadline = time.monotonic() + 165 * 60
    while time.monotonic() < deadline:
        last_status = _run(["kaggle", "kernels", "status", handle], timeout=90, env=env)
        normalized = last_status.lower()
        if "complete" in normalized or "success" in normalized:
            completed = True
            break
        if "error" in normalized or "failed" in normalized:
            _run(["kaggle", "kernels", "logs", handle], timeout=180, env=env)
            raise RuntimeError("Kaggle CogVideoX inference failed; no slideshow fallback is allowed.")
        time.sleep(30)
    if not completed:
        raise TimeoutError(
            "Kaggle GPU job did not complete within 165 minutes. Last status: "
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
    if len(clips) != 30:
        raise RuntimeError(f"Only {len(clips)} AI clips returned; exactly 30 are required.")
    print(f"Verified all {len(clips)} four-second CogVideoX clips on Kaggle GPU.")
    return clips
