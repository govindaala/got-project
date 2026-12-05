#!/usr/bin/env python3
"""Run a Kaggle GPU/dependency preflight for CogVideoX without downloading weights or rendering video."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SLUG = "got-project-cogvideox-preflight"
MAX_WAIT_SECONDS = 45 * 60

REMOTE_PREFLIGHT = r'''
import importlib.metadata as metadata
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

# Install only the pinned Python inference stack; no model repository is fetched.
subprocess.check_call([
    sys.executable, "-m", "pip", "install", "--quiet", "--no-cache-dir",
    "diffusers==0.35.1", "transformers==4.57.6", "accelerate==1.2.1",
    "huggingface_hub<1.0", "safetensors", "sentencepiece", "imageio-ffmpeg"
])

report = {
    "mode": "COGVIDEOX_PREFLIGHT_ONLY",
    "weights_downloaded": False,
    "inference_started": False,
    "video_rendered": False,
    "youtube_upload_attempted": False,
    "python": platform.python_version(),
    "platform": platform.platform(),
}
try:
    import torch
    report["torch"] = torch.__version__
    report["cuda_available"] = torch.cuda.is_available()
    report["cuda_version"] = torch.version.cuda
    report["gpu_count"] = torch.cuda.device_count()
    report["gpus"] = []
    for i in range(torch.cuda.device_count()):
        p = torch.cuda.get_device_properties(i)
        free, total = torch.cuda.mem_get_info(i)
        report["gpus"].append({
            "index": i, "name": p.name,
            "total_vram_gib": round(p.total_memory / 1024**3, 2),
            "free_vram_gib": round(free / 1024**3, 2),
            "compute_capability": list(torch.cuda.get_device_capability(i)),
        })
    if torch.cuda.is_available():
        a = torch.ones((256, 256), device="cuda")
        b = a @ a
        torch.cuda.synchronize()
        report["cuda_compute_test"] = "passed" if float(b[0, 0].item()) == 256.0 else "failed"
        del a, b
        torch.cuda.empty_cache()
    else:
        report["cuda_compute_test"] = "failed"
except Exception as exc:
    report["torch_error"] = repr(exc)

for package in ("diffusers", "transformers", "accelerate", "huggingface-hub",
                "safetensors", "sentencepiece", "imageio-ffmpeg"):
    try:
        report.setdefault("packages", {})[package] = metadata.version(package)
    except metadata.PackageNotFoundError:
        report.setdefault("packages", {})[package] = None

try:
    from diffusers import CogVideoXPipeline
    report["cogvideox_pipeline_import"] = "passed"
except Exception as exc:
    report["cogvideox_pipeline_import"] = "failed"
    report["cogvideox_import_error"] = repr(exc)

report["ffmpeg_path"] = shutil.which("ffmpeg")
try:
    report["nvidia_smi"] = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=name,memory.total,memory.free,driver_version",
         "--format=csv,noheader"], text=True, stderr=subprocess.STDOUT, timeout=20
    )
except Exception as exc:
    report["nvidia_smi_error"] = repr(exc)

report["pass"] = bool(
    report.get("cuda_available")
    and report.get("gpu_count", 0) >= 1
    and report.get("cuda_compute_test") == "passed"
    and report.get("cogvideox_pipeline_import") == "passed"
)
Path("/kaggle/working/cogvideox_preflight.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
)
print(json.dumps(report, ensure_ascii=False, indent=2))
if not report["pass"]:
    raise SystemExit("CogVideoX preflight failed; no inference was attempted.")
'''

def run(command: list[str], env: dict[str, str], timeout: int = 300) -> str:
    p = subprocess.run(command, env=env, text=True, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=timeout)
    print(p.stdout, flush=True)
    if p.returncode:
        raise RuntimeError(f"Command failed ({p.returncode}): {' '.join(command)}")
    return p.stdout

def main() -> int:
    username = os.getenv("KAGGLE_USERNAME", "").strip()
    token = os.getenv("KAGGLE_API_TOKEN", "").strip()
    if not username or not token:
        raise RuntimeError("KAGGLE_USERNAME and KAGGLE_API_TOKEN are required.")
    env = os.environ.copy()
    env["KAGGLE_USERNAME"] = username
    env["KAGGLE_API_TOKEN"] = token

    with tempfile.TemporaryDirectory(prefix="cogvideox-preflight-") as tmp:
        root = Path(tmp)
        (root / "preflight.py").write_text(REMOTE_PREFLIGHT, encoding="utf-8")
        metadata = {
            "id": f"{username}/{SLUG}",
            "title": SLUG,
            "code_file": "preflight.py",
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
        (root / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2))
        run([sys.executable, "-m", "pip", "install", "--quiet", "kaggle"], env, 600)
        handle = f"{username}/{SLUG}"
        run(["kaggle", "kernels", "push", "-p", str(root)], env, 300)

        deadline = time.monotonic() + MAX_WAIT_SECONDS
        last_status = ""
        while time.monotonic() < deadline:
            last_status = run(["kaggle", "kernels", "status", handle], env, 90)
            status = last_status.lower()
            if "complete" in status or "success" in status:
                break
            if "error" in status or "failed" in status:
                run(["kaggle", "kernels", "logs", handle], env, 180)
                raise RuntimeError("Kaggle preflight kernel failed.")
            time.sleep(30)
        else:
            raise TimeoutError(
                f"Kaggle preflight did not finish in {MAX_WAIT_SECONDS // 60} minutes. "
                f"Last status: {last_status.strip()}. Check Kaggle Active Sessions."
            )

        output = root / "output"
        output.mkdir()
        run(["kaggle", "kernels", "output", handle, "-p", str(output), "--force"], env, 300)
        report_path = output / "cogvideox_preflight.json"
        if not report_path.is_file():
            raise RuntimeError("Kaggle completed but did not return cogvideox_preflight.json.")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        Path("cogvideox_preflight.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print("PREFLIGHT_RESULT:", json.dumps(report, ensure_ascii=False))
        if not report.get("pass"):
            raise RuntimeError("CogVideoX preflight report did not pass.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
