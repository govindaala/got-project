"""Read-only film-stack audit. Never downloads weights, starts GPU inference or renders video."""
from __future__ import annotations

import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STACK_FILE = ROOT / "film_stack.json"

MODULES = {
    "torch": "PyTorch/CUDA runtime",
    "diffusers": "Diffusers image/video pipelines",
    "transformers": "Transformers model runtime",
    "accelerate": "Model placement/offload",
    "safetensors": "Safe model weights",
    "faster_whisper": "Whisper transcription/alignment",
    "piper": "Piper TTS",
    "PIL": "Pillow image composition",
    "imageio_ffmpeg": "Video export helper",
    "kaggle": "Kaggle execution client",
    "google.colab": "Colab runtime (present only inside Colab)",
    "ollama": "Ollama Python client (optional)",
}

def _run(command: list[str], timeout: int = 15) -> dict:
    try:
        p = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        return {"returncode": p.returncode, "stdout": p.stdout[-12000:], "stderr": p.stderr[-4000:]}
    except Exception as exc:
        return {"error": repr(exc)}

def inspect_hardware() -> dict:
    report = {
        "platform": platform.platform(),
        "python": sys.version,
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "is_colab": bool(os.getenv("COLAB_RELEASE_TAG") or Path("/content").exists()),
        "is_kaggle": bool(os.getenv("KAGGLE_KERNEL_RUN_TYPE") or Path("/kaggle").exists()),
        "cuda": {"available": False, "devices": []},
        "memory": {},
        "disk": {},
    }
    try:
        import psutil
        report["memory"] = {
            "total_gib": round(psutil.virtual_memory().total / 1024**3, 2),
            "available_gib": round(psutil.virtual_memory().available / 1024**3, 2),
        }
    except Exception as exc:
        report["memory_error"] = repr(exc)
    try:
        usage = shutil.disk_usage(ROOT)
        report["disk"] = {"total_gib": round(usage.total / 1024**3, 2), "free_gib": round(usage.free / 1024**3, 2)}
    except Exception as exc:
        report["disk_error"] = repr(exc)
    try:
        import torch
        report["cuda"].update({
            "available": bool(torch.cuda.is_available()),
            "torch_version": torch.__version__,
            "torch_cuda_version": torch.version.cuda,
            "device_count": torch.cuda.device_count(),
        })
        for index in range(torch.cuda.device_count()):
            props = torch.cuda.get_device_properties(index)
            report["cuda"]["devices"].append({
                "index": index, "name": props.name,
                "vram_gib": round(props.total_memory / 1024**3, 2),
                "compute_capability": list(torch.cuda.get_device_capability(index)),
            })
        if torch.cuda.is_available():
            # Small real operation only; no model weights and no video generation.
            a = torch.ones((512, 512), device="cuda")
            b = a @ a
            torch.cuda.synchronize()
            report["cuda"]["smoke_test"] = "passed" if float(b[0, 0].item()) == 512.0 else "failed"
            del a, b
            torch.cuda.empty_cache()
    except Exception as exc:
        report["cuda"]["error"] = repr(exc)
    if shutil.which("nvidia-smi"):
        report["nvidia_smi"] = _run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free,driver_version", "--format=csv,noheader"])
    else:
        report["nvidia_smi"] = {"available": False}
    if shutil.which("ffmpeg"):
        enc = _run(["ffmpeg", "-hide_banner", "-encoders"])
        output = enc.get("stdout", "")
        report["ffmpeg"] = {
            "available": enc.get("returncode") == 0,
            "nvenc_h264": "h264_nvenc" in output,
            "software_h264": "libx264" in output,
        }
    else:
        report["ffmpeg"] = {"available": False}
    return report

def _module_installed(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        # Dotted optional modules (e.g. google.colab) may have no parent package.
        return False

def build_report() -> dict:
    stack = json.loads(STACK_FILE.read_text(encoding="utf-8"))
    modules = {
        name: {"installed": _module_installed(name), "purpose": purpose}
        for name, purpose in MODULES.items()
    }
    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "READ_ONLY_AUDIT_NO_VIDEO_NO_UPLOAD",
        "runtime": {"python": platform.python_version(), "modules": modules},
        "hardware": inspect_hardware(),
        "stack": stack,
        "safety": {
            "model_weights_downloaded": False,
            "video_inference_started": False,
            "video_rendered": False,
            "youtube_upload_attempted": False,
        },
    }

def main() -> int:
    report = build_report()
    output = Path(os.getenv("FILM_BENCHMARK_OUTPUT", "film_quality_report.json"))
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    cuda = report["hardware"]["cuda"]
    print("\nAUDIT_RESULT:", "CUDA_READY" if cuda.get("available") and cuda.get("smoke_test") == "passed" else "CPU_OR_GPU_UNAVAILABLE")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
