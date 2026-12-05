"""Open-Sora 1.3 read-only preflight adapter.

Audits an existing checkout and local checkpoint directories only. It never
clones, downloads weights, installs packages, runs inference, or publishes media.
Open-Sora 2.0 is deliberately not selected: this adapter targets the 1.3 1.1B
checkpoint family so hardware compatibility can be measured before inference.
"""
from __future__ import annotations

import importlib.metadata as metadata
import json
import os
import platform
import shutil
from pathlib import Path
from typing import Any

MODEL_ID = "hpcai-tech/OpenSora-STDiT-v4"
I2V_MODEL_ID = "hpcai-tech/OpenSora-STDiT-v4-i2v"
VAE_MODEL_ID = "hpcai-tech/OpenSora-VAE-v1.3"
UPSTREAM_REPO = "https://github.com/hpcaitech/Open-Sora"
UPSTREAM_REF = "opensora/v1.3"
CONFIG_RELATIVE_PATH = Path("configs/opensora-v1-3/inference/t2v.py")


def _version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def inspect_open_sora(
    repo_path: str | Path | None = None,
    checkpoint_path: str | Path | None = None,
) -> dict[str, Any]:
    repo = Path(repo_path or os.getenv("OPEN_SORA_REPO", "third_party/Open-Sora")).expanduser()
    checkpoints = Path(
        checkpoint_path or os.getenv("OPEN_SORA_CHECKPOINT_DIR", "models/Open-Sora-v1.3")
    ).expanduser()
    report: dict[str, Any] = {
        "mode": "OPEN_SORA_13_PREFLIGHT_ONLY",
        "model_id": MODEL_ID,
        "image_to_video_model_id": I2V_MODEL_ID,
        "vae_model_id": VAE_MODEL_ID,
        "upstream_repo": UPSTREAM_REPO,
        "upstream_ref": UPSTREAM_REF,
        "repo_path": str(repo),
        "checkpoint_path": str(checkpoints),
        "weights_downloaded": False,
        "weights_loaded": False,
        "inference_started": False,
        "video_rendered": False,
        "youtube_upload_attempted": False,
        "python": platform.python_version(),
        "repo_exists": repo.is_dir(),
        "inference_script_exists": (repo / "scripts/inference.py").is_file(),
        "config_exists": (repo / CONFIG_RELATIVE_PATH).is_file(),
        "checkpoint_files": sorted(p.name for p in checkpoints.glob("*") if p.is_file()) if checkpoints.is_dir() else [],
        "ffmpeg_available": shutil.which("ffmpeg") is not None,
        "torch_version": None,
        "cuda_available": False,
        "gpu_count": 0,
        "gpus": [],
        "colossalai_version": _version("colossalai"),
        "xformers_version": _version("xformers"),
        "timm_version": _version("timm"),
        "eligible_gpu_indices": [],
        "notes": [
            "Open-Sora 1.3 uses 1.1B diffusion checkpoints; official T2V, I2V and VAE repositories are recorded above.",
            "Upstream installation uses a dedicated Python environment and CUDA-matched PyTorch/xformers.",
            "Upstream documentation does not provide a single universal VRAM minimum; this preflight reports each physical GPU separately.",
            "No multi-GPU VRAM pooling is assumed. Runtime and memory fit remain unverified until a controlled GPU test.",
        ],
    }
    try:
        import torch
        report["torch_version"] = torch.__version__
        report["cuda_available"] = bool(torch.cuda.is_available())
        report["gpu_count"] = int(torch.cuda.device_count())
        for index in range(torch.cuda.device_count()):
            props = torch.cuda.get_device_properties(index)
            free, _ = torch.cuda.mem_get_info(index)
            report["gpus"].append({
                "index": index,
                "name": props.name,
                "total_vram_gib": round(float(props.total_memory) / 1024**3, 2),
                "free_vram_gib": round(float(free) / 1024**3, 2),
            })
            report["eligible_gpu_indices"].append(index)
    except Exception as exc:
        report["torch_error"] = repr(exc)

    report["pass"] = bool(
        report["repo_exists"]
        and report["inference_script_exists"]
        and report["config_exists"]
        and report["cuda_available"]
        and report["gpu_count"] > 0
        and report["colossalai_version"]
        and report["timm_version"]
    )
    return report


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-path", default=None)
    parser.add_argument("--checkpoint-path", default=None)
    parser.add_argument("--report", default="open_sora_preflight.json")
    args = parser.parse_args()
    report = inspect_open_sora(args.repo_path, args.checkpoint_path)
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
