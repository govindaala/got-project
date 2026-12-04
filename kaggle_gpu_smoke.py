#!/usr/bin/env python3
"""One-clip CogVideoX CUDA smoke test on Kaggle T4 x2 before full production run.

The smoke workflow never publishes to YouTube.
"""
from __future__ import annotations
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

SLUG = "got-project-cogvideox-gpu-smoke"

def run(cmd, env, timeout=300):
    p = subprocess.run(cmd, env=env, text=True, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=timeout)
    print(p.stdout, flush=True)
    if p.returncode:
        raise RuntimeError(f"Command failed ({p.returncode}): {' '.join(cmd)}")
    return p.stdout

def main():
    user = os.getenv("KAGGLE_USERNAME", "").strip()
    token = os.getenv("KAGGLE_API_TOKEN", "").strip()
    if not user or not token:
        raise RuntimeError("Missing Kaggle credentials.")
    env = os.environ.copy()
    env["KAGGLE_USERNAME"], env["KAGGLE_API_TOKEN"] = user, token

    with tempfile.TemporaryDirectory(prefix="cogvideo-gpu-smoke-") as td:
        root = Path(td)
        code = r'''import json, subprocess, sys, gc
from pathlib import Path
subprocess.check_call([
    sys.executable, "-m", "pip", "install", "--quiet",
    "six==1.17.0", "diffusers==0.32.2", "transformers==4.46.3",
    "accelerate==1.1.1", "imageio-ffmpeg", "sentencepiece"
])
import transformers, torch
from transformers.utils import FLAX_WEIGHTS_NAME
from diffusers import CogVideoXPipeline
from diffusers.utils import export_to_video
assert torch.cuda.is_available(), "CUDA unavailable; refusing CPU fallback"
props = torch.cuda.get_device_properties(0)
print("GPU:", props.name, "VRAM_GiB:", round(props.total_memory / 1024**3, 2))
print("CUDA_VISIBLE_DEVICES:", torch.cuda.device_count())
print("VERSIONS:", torch.__version__, transformers.__version__)
pipe = CogVideoXPipeline.from_pretrained(
    "zai-org/CogVideoX-2b", torch_dtype=torch.float16, use_safetensors=True
)
pipe.enable_sequential_cpu_offload()
pipe.vae.enable_slicing()
pipe.vae.enable_tiling()
result = pipe(
    prompt="Cinematic documentary shot of an Indian city at sunrise, realistic movement, vertical composition",
    num_videos_per_prompt=1, num_inference_steps=8, num_frames=13, guidance_scale=6
)
target = Path("/kaggle/working/gpu_smoke.mp4")
export_to_video(result.frames[0], str(target), fps=8)
if not target.exists() or target.stat().st_size < 30000:
    raise RuntimeError("Smoke video missing or too small")
report = {
    "status": "COGVIDEOX_CUDA_SMOKE_OK",
    "gpu": props.name,
    "vram_gib": round(props.total_memory / 1024**3, 2),
    "cuda_devices_visible": torch.cuda.device_count(),
    "torch": torch.__version__,
    "transformers": transformers.__version__,
    "diffusers": "0.32.2",
    "video_bytes": target.stat().st_size,
    "model": "zai-org/CogVideoX-2b",
}
Path("/kaggle/working/gpu_smoke_report.json").write_text(json.dumps(report, indent=2))
print("GPU_SMOKE_REPORT:", json.dumps(report))
'''
        (root / "smoke.py").write_text(code)
        metadata = {
            "id": f"{user}/{SLUG}", "title": "GOT Project CogVideoX GPU Smoke Test",
            "code_file": "smoke.py", "language": "python", "kernel_type": "script",
            "is_private": True, "enable_gpu": True, "machine_shape": "NvidiaTeslaT4",
            "enable_internet": True, "dataset_sources": [], "competition_sources": [],
            "kernel_sources": [], "model_sources": []
        }
        (root / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2))
        run([sys.executable, "-m", "pip", "install", "--quiet", "--upgrade",
             "six==1.17.0", "kaggle"], env)
        handle = f"{user}/{SLUG}"
        run(["kaggle", "kernels", "push", "-p", str(root),
             "--accelerator", "NvidiaTeslaT4"], env, timeout=300)
        deadline = time.monotonic() + 600
        last = ""
        while time.monotonic() < deadline:
            last = run(["kaggle", "kernels", "status", handle], env, timeout=90)
            low = last.lower()
            if "complete" in low or "success" in low:
                break
            if "error" in low or "failed" in low:
                run(["kaggle", "kernels", "logs", handle], env, timeout=180)
                raise RuntimeError("Kaggle CogVideoX GPU smoke test failed.")
            time.sleep(20)
        else:
            raise TimeoutError("Kaggle GPU job exceeded 10-minute wait cap. Last status: " + last.strip())
        run(["kaggle", "kernels", "logs", handle], env, timeout=180)
        out = root / "output"
        out.mkdir()
        run(["kaggle", "kernels", "output", handle, "-p", str(out), "--force"], env, timeout=300)
        report = out / "gpu_smoke_report.json"
        video = out / "gpu_smoke.mp4"
        if not report.exists() or not video.exists():
            raise RuntimeError("Kaggle run completed but smoke video/report was not returned.")
        workspace = Path(os.getenv("GITHUB_WORKSPACE", "."))
        shutil.copy2(report, workspace / "gpu_smoke_report.json")
        shutil.copy2(video, workspace / "gpu_smoke.mp4")
        print("VERIFIED_REPORT:", report.read_text(), flush=True)

if __name__ == "__main__":
    main()
