"""Runtime CPU/GPU selection shared by inference and FFmpeg rendering."""
from __future__ import annotations

import os
import shutil
import subprocess
from functools import lru_cache


@lru_cache(maxsize=1)
def detect_device() -> str:
    requested = os.getenv("EXECUTION_DEVICE", "auto").strip().lower()
    if requested in {"cpu", "cuda", "mps"}:
        if requested == "cpu":
            return "cpu"
        try:
            import torch
            if requested == "cuda" and torch.cuda.is_available():
                return "cuda"
            if requested == "mps" and getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
                return "mps"
        except Exception:
            pass
        if requested == "cuda" and shutil.which("nvidia-smi"):
            try:
                probe = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10)
                if probe.returncode == 0 and probe.stdout.strip():
                    return "cuda"
            except Exception:
                pass
        print(f"Requested device {requested!r} is unavailable; falling back to CPU.")
        return "cpu"

    try:
        import torch
        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except Exception as exc:
        print(f"PyTorch device probe skipped: {exc}")
    # faster-whisper uses CTranslate2 and can use CUDA without PyTorch installed.
    if shutil.which("nvidia-smi"):
        try:
            probe = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10)
            if probe.returncode == 0 and probe.stdout.strip():
                return "cuda"
        except Exception:
            pass
    return "cpu"


def move_to_device(value, device: str | None = None):
    """Move a tensor/model to the selected device when it supports .to()."""
    target = device or detect_device()
    mover = getattr(value, "to", None)
    return mover(target) if callable(mover) else value


@lru_cache(maxsize=1)
def ffmpeg_video_encoder() -> str:
    if not shutil.which("ffmpeg"):
        return "libx264"
    try:
        encoders = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"],
            capture_output=True, text=True, timeout=15, check=True
        ).stdout
    except Exception:
        return "libx264"

    if shutil.which("nvidia-smi") and "h264_nvenc" in encoders:
        try:
            probe = subprocess.run(
                ["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10
            )
            if probe.returncode == 0 and probe.stdout.strip():
                return "h264_nvenc"
        except Exception:
            pass
    return "libx264"


def ffmpeg_encoder_args(force_cpu: bool = False) -> list[str]:
    encoder = "libx264" if force_cpu else ffmpeg_video_encoder()
    if encoder == "h264_nvenc":
        return ["-c:v", encoder, "-preset", "p4", "-cq", "21", "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"]


def log_hardware_plan() -> dict:
    plan = {"inference_device": detect_device(), "video_encoder": ffmpeg_video_encoder()}
    print(f"CPU/GPU execution plan: {plan}")
    return plan
