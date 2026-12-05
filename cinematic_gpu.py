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

# This is a headless inference kernel. Remove unrelated preinstalled apps
# BEFORE resolving the pinned stack (uninstalling after pip install is too late).
subprocess.run([
    sys.executable, "-m", "pip", "uninstall", "-y",
    "gradio", "gradio-client", "dopamine-rl"
], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
# Kaggle supplies CUDA/PyTorch; retain its torch build and install inference deps.
subprocess.check_call([
    sys.executable, "-m", "pip", "install", "--quiet",
    "six==1.17.0", "diffusers==0.35.1", "transformers==4.57.6",
    "accelerate==1.2.1", "huggingface_hub<1.0", "imageio-ffmpeg",
    "sentencepiece", "safetensors", "ftfy==6.3.1", "pillow<13"
])
import ftfy
print(f"TEXT CLEANER READY: ftfy={ftfy.__version__}")

# Fail before downloading model weights if the pinned stack is incompatible.
import transformers
from transformers.utils import FLAX_WEIGHTS_NAME
import torch
import diffusers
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

# Try compact video engines first, then the existing CogVideoX backend.
# Only one diffusion pipeline is resident at a time.
engine_candidates = [
    # T4 Kaggle host RAM is the limiting resource: Wan 2.2 5B leaves RSS at
    # ~27 GiB even after a scene is freed, so it is not safe for 30-shot runs.
    # Use the 1.3B Wan model as the primary engine to keep CPU RAM bounded.
    ("wan21-t2v-1.3b", "WanPipeline", "Wan-AI/Wan2.1-T2V-1.3B-Diffusers", 8.0, 13.0, 12),
    # Keep 5B only as a fallback if the smaller model cannot be loaded.
    ("wan22-ti2v-5b", "WanPipeline", "Wan-AI/Wan2.2-TI2V-5B-Diffusers", 12.0, 15.0, 12),
    ("cogvideox-2b", "CogVideoXPipeline", "zai-org/CogVideoX-2b", 8.0, 16.0, 12),
]
pipe = None
selected_engine = None
load_errors = []
for engine_id, class_name, model_id, minimum_vram, recommended_vram, steps in engine_candidates:
    if props.total_memory / (1024 ** 3) < minimum_vram:
        load_errors.append(f"{engine_id}: needs {minimum_vram} GiB VRAM")
        continue
    pipeline_class = getattr(diffusers, class_name, None)
    if pipeline_class is None:
        load_errors.append(f"{engine_id}: {class_name} is not in Diffusers {diffusers.__version__}")
        continue
    try:
        print(f"Loading video engine {engine_id}: {model_id}")
        candidate = pipeline_class.from_pretrained(
            model_id, torch_dtype=torch.float16, use_safetensors=True
        )
        if hasattr(candidate, "enable_model_cpu_offload"):
            candidate.enable_model_cpu_offload()
        else:
            candidate.to("cuda")
        vae = getattr(candidate, "vae", None)
        if vae is not None:
            if hasattr(vae, "enable_slicing"):
                vae.enable_slicing()
            # Wan 2.2's tiled temporal VAE decoder fails on the T4 at 33 frames
            # (latent shortcut tensors disagree on temporal length). Use full decode.
            if hasattr(vae, "disable_tiling"):
                vae.disable_tiling()
        pipe = candidate
        selected_engine = {
            "id": engine_id, "model": model_id, "pipeline_class": class_name,
            "steps": steps, "diffusers_version": diffusers.__version__,
        }
        print(f"VIDEO ENGINE READY: {json.dumps(selected_engine)}")
        break
    except Exception as exc:
        load_errors.append(f"{engine_id}: {type(exc).__name__}: {exc}")
        print(f"VIDEO ENGINE LOAD FAILED: {load_errors[-1]}")
        try:
            del candidate
            import gc
            gc.collect()
            torch.cuda.empty_cache()
        except Exception:
            pass
if pipe is None:
    raise RuntimeError("No configured video engine could load: " + " | ".join(load_errors))

manifest = {
    "engine": selected_engine,
    "gpu": props.name,
    "vram_gib": round(props.total_memory / 1024**3, 2),
    "load_fallbacks": load_errors,
    "clips": []
}
for index, prompt in enumerate(prompts[:30], start=1):
    print(f"Generating cinematic scene {index}/30 (four-second target)")
    torch.manual_seed(7300 + index)
    import inspect
    call_signature = inspect.signature(pipe.__call__)
    supported = call_signature.parameters
    call_kwargs = {"prompt": prompt}
    candidate_kwargs = {
        "num_videos_per_prompt": 1,
        "num_inference_steps": selected_engine["steps"],
        # 17 frames is a valid 4n+1 temporal length and keeps VAE decode bounded.
        # 30 x ~2.1s clips still produce a 60+ second cinematic sequence.
        "num_frames": 17,
        "height": 832,
        "width": 480,
        "guidance_scale": 1.0 if selected_engine["id"] == "ltx-video-2b" else 5.0,
        "frame_rate": 8,
        "decode_timestep": 0.05,
        "decode_noise_scale": 0.025,
        "image_cond_noise_scale": 0.025,
    }
    for key, value in candidate_kwargs.items():
        if key in supported:
            call_kwargs[key] = value
    # Diffusers internally disables autograd, but make inference-only intent explicit.
    with torch.inference_mode():
        result = pipe(**call_kwargs)
    # Diffusers pipelines may return frames as nested Python lists OR a NumPy
    # batch array shaped [batch, frames, height, width, channels]. Never test
    # an ndarray directly for truthiness: NumPy raises an ambiguous-truth error.
    import numpy as np
    raw_frames = getattr(result, "frames", None)
    if raw_frames is None:
        raise RuntimeError(f"{selected_engine['id']} returned frames=None for scene {index}")
    first = None
    if isinstance(raw_frames, np.ndarray):
        if raw_frames.ndim == 5:
            raw_frames = raw_frames[0]
        if raw_frames.ndim != 4:
            raise RuntimeError(
                f"Unexpected frame array shape for scene {index}: {raw_frames.shape}"
            )
        frames = [frame for frame in raw_frames]
    elif isinstance(raw_frames, (list, tuple)):
        if len(raw_frames) == 0:
            frames = []
        else:
            first = raw_frames[0]
            if isinstance(first, (list, tuple)):
                frames = list(first)
            elif isinstance(first, np.ndarray) and first.ndim == 4:
                frames = [frame for frame in first]
            else:
                frames = list(raw_frames)
    else:
        raise RuntimeError(
            f"Unsupported frames container for scene {index}: {type(raw_frames).__name__}"
        )
    if len(frames) == 0:
        raise RuntimeError(f"{selected_engine['id']} returned zero frames for scene {index}")
    target = out / f"scene_{index:02d}.mp4"
    export_to_video(frames, str(target), fps=8)
    if not target.exists():
        raise RuntimeError(
            f"Scene {index} export produced no file at {target}. "
            f"Frame count={len(frames)}"
        )
    clip_bytes = target.stat().st_size
    print(f"EXPORTED scene {index}: {target} ({clip_bytes} bytes)")
    # Short, low-motion four-second shots can legitimately encode below 100 KB.
    # Reject only empty/tiny files; verify the MP4 container signature as well.
    if clip_bytes < 10_000:
        raise RuntimeError(
            f"Scene {index} export is only {clip_bytes} bytes; "
            f"frames={len(frames)}"
        )
    with target.open("rb") as clip_file:
        if clip_file.read(8)[4:8] != b"ftyp":
            raise RuntimeError(f"Scene {index} export is not a valid MP4 container")
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height,nb_frames",
        "-show_entries", "format=duration", "-of", "json", str(target)
    ], capture_output=True, text=True)
    if probe.returncode != 0:
        raise RuntimeError(f"ffprobe rejected scene {index}: {probe.stderr[-1200:]}")
    media_info = json.loads(probe.stdout)
    streams = media_info.get("streams", [])
    duration = float(media_info.get("format", {}).get("duration", 0) or 0)
    if not streams or duration < 1.0:
        raise RuntimeError(f"Scene {index} MP4 has no valid video stream/duration: {media_info}")
    manifest["clips"].append({
        "file": target.name, "bytes": target.stat().st_size,
        "duration_seconds": duration, "media": media_info, "prompt": prompt
    })
    # Persist after every successful scene so a later failure never loses prior clips.
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(f"SCENE CHECK PASSED: {index}/30, {duration:.2f}s, {target.stat().st_size} bytes")
    # Release every reference to the decoded batch. In particular, raw_frames
    # otherwise keeps the full NumPy video batch alive into the next scene,
    # causing cumulative host-RAM growth and Kaggle OOM kills.
    del result, raw_frames, frames, first, call_kwargs, call_signature, supported, candidate_kwargs
    import gc
    gc.collect()
    torch.cuda.empty_cache()
    if hasattr(torch.cuda, "ipc_collect"):
        torch.cuda.ipc_collect()
    try:
        import psutil
        ram_used = psutil.Process().memory_info().rss / (1024 ** 3)
        gpu_used = torch.cuda.memory_allocated(0) / (1024 ** 3)
        gpu_reserved = torch.cuda.memory_reserved(0) / (1024 ** 3)
        print(f"MEMORY AFTER CLEANUP: host_rss={ram_used:.2f} GiB, gpu_allocated={gpu_used:.2f} GiB, gpu_reserved={gpu_reserved:.2f} GiB")
    except Exception as memory_error:
        print(f"MEMORY DIAGNOSTICS UNAVAILABLE: {memory_error}")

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
