"""LatentSync 1.5 read-only preflight adapter.

Does not clone repositories, download weights, run inference, or publish media.
The upstream project is isolated because its pinned ML stack can conflict with
the project's Diffusers/CogVideoX environment.
"""
from __future__ import annotations

import importlib.metadata as metadata
import json
import os
import platform
import shutil
from pathlib import Path
from typing import Any

MODEL_ID = "ByteDance/LatentSync-1.5"
UPSTREAM_REPO = "https://github.com/bytedance/LatentSync"
MIN_INFERENCE_VRAM_GIB = 8.0
REQUIRED_CHECKPOINTS = ("latentsync_unet.pt", "whisper/tiny.pt")


def _version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def inspect_latentsync(
    repo_path: str | Path | None = None,
    checkpoint_path: str | Path | None = None,
) -> dict[str, Any]:
    """Check local source, checkpoint files, FFmpeg and per-GPU VRAM only."""
    repo = Path(repo_path or os.getenv("LATENTSYNC_REPO", "third_party/LatentSync")).expanduser()
    checkpoints = Path(
        checkpoint_path or os.getenv("LATENTSYNC_CHECKPOINT_DIR", str(repo / "checkpoints"))
    ).expanduser()
    report: dict[str, Any] = {
        "mode": "LATENTSYNC_15_PREFLIGHT_ONLY",
        "model_id": MODEL_ID,
        "upstream_repo": UPSTREAM_REPO,
        "repo_path": str(repo),
        "checkpoint_path": str(checkpoints),
        "weights_downloaded": False,
        "weights_loaded": False,
        "inference_started": False,
        "video_rendered": False,
        "youtube_upload_attempted": False,
        "python": platform.python_version(),
        "torch_version": None,
        "cuda_available": False,
        "gpu_count": 0,
        "gpus": [],
        "minimum_inference_vram_gib_per_gpu": MIN_INFERENCE_VRAM_GIB,
        "eligible_gpu_indices": [],
        "repo_exists": repo.is_dir(),
        "inference_script_exists": (repo / "inference.sh").is_file(),
        "missing_checkpoints": [
            name for name in REQUIRED_CHECKPOINTS if not (checkpoints / name).is_file()
        ],
        "ffmpeg_available": shutil.which("ffmpeg") is not None,
        "diffusers_version": _version("diffusers"),
        "transformers_version": _version("transformers"),
        "notes": [
            "LatentSync 1.5 inference minimum is 8 GiB on one GPU per the upstream README.",
            "This adapter audits existing files only; it does not install the upstream environment.",
            "Install LatentSync in an isolated environment using the upstream setup_env.sh.",
        ],
    }
    try:
        import torch
        report["torch_version"] = torch.__version__
        report["cuda_available"] = bool(torch.cuda.is_available())
        report["gpu_count"] = int(torch.cuda.device_count())
        for index in range(torch.cuda.device_count()):
            props = torch.cuda.get_device_properties(index)
            total = float(props.total_memory) / 1024**3
            free, _ = torch.cuda.mem_get_info(index)
            free_gib = float(free) / 1024**3
            report["gpus"].append({
                "index": index,
                "name": props.name,
                "total_vram_gib": round(total, 2),
                "free_vram_gib": round(free_gib, 2),
            })
            if total >= MIN_INFERENCE_VRAM_GIB and free_gib >= 7.0:
                report["eligible_gpu_indices"].append(index)
    except Exception as exc:
        report["torch_error"] = repr(exc)

    report["pass"] = bool(
        report["repo_exists"]
        and report["inference_script_exists"]
        and not report["missing_checkpoints"]
        and report["ffmpeg_available"]
        and report["eligible_gpu_indices"]
    )
    return report


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-path", default=None)
    parser.add_argument("--checkpoint-path", default=None)
    parser.add_argument("--report", default="latentsync_preflight.json")
    args = parser.parse_args()
    report = inspect_latentsync(args.repo_path, args.checkpoint_path)
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
