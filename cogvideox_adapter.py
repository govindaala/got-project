"""Local CogVideoX-2B adapter with read-only preflight by default.

No model download or inference occurs unless ALLOW_COGVIDEOX_INFERENCE=true.
"""
from __future__ import annotations

import argparse
import importlib.metadata as metadata
import json
import os
from pathlib import Path
from typing import Any

MODEL_ID = "zai-org/CogVideoX-2b"
MIN_SINGLE_GPU_VRAM_GIB = 8.0
DEFAULT_HEIGHT = 480
DEFAULT_WIDTH = 720
DEFAULT_FRAMES = 49
DEFAULT_FPS = 8


def _version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def inspect_cogvideox(model_path: str | Path | None = None) -> dict[str, Any]:
    path = Path(model_path or os.getenv("COGVIDEOX_MODEL_PATH", "models/CogVideoX-2b")).expanduser()
    report: dict[str, Any] = {
        "mode": "COGVIDEOX_2B_PREFLIGHT_ONLY",
        "model_id": MODEL_ID,
        "model_path": str(path),
        "weights_downloaded": False,
        "weights_loaded": False,
        "inference_started": False,
        "video_rendered": False,
        "youtube_upload_attempted": False,
        "model_directory_exists": path.is_dir(),
        "model_index_exists": (path / "model_index.json").is_file(),
        "diffusers_version": _version("diffusers"),
        "transformers_version": _version("transformers"),
        "accelerate_version": _version("accelerate"),
        "torch_version": None,
        "cuda_available": False,
        "gpu_count": 0,
        "gpus": [],
        "minimum_vram_gib_per_gpu": MIN_SINGLE_GPU_VRAM_GIB,
        "eligible_gpu_indices": [],
        "pipeline_import": "not_checked",
        "notes": [
            "CogVideoX-2B is the smaller text-to-video checkpoint.",
            "T4-class devices may require sequential CPU offload and can be very slow.",
            "Preflight does not download model weights or start inference.",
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
                "index": index, "name": props.name,
                "total_vram_gib": round(total, 2),
                "free_vram_gib": round(free_gib, 2),
            })
            if total >= MIN_SINGLE_GPU_VRAM_GIB and free_gib >= 6.0:
                report["eligible_gpu_indices"].append(index)
    except Exception as exc:
        report["torch_error"] = repr(exc)

    if report["diffusers_version"]:
        try:
            from diffusers import CogVideoXPipeline  # noqa: F401
            report["pipeline_import"] = "passed"
        except Exception as exc:
            report["pipeline_import"] = "failed"
            report["pipeline_import_error"] = repr(exc)

    report["pass"] = bool(
        report["model_directory_exists"]
        and report["model_index_exists"]
        and report["pipeline_import"] == "passed"
        and report["eligible_gpu_indices"]
    )
    return report


def generate_cogvideox(
    prompt: str,
    output_path: str | Path,
    *,
    model_path: str | Path | None = None,
    height: int = DEFAULT_HEIGHT,
    width: int = DEFAULT_WIDTH,
    num_frames: int = DEFAULT_FRAMES,
    fps: int = DEFAULT_FPS,
    steps: int = 20,
    guidance_scale: float = 6.0,
    seed: int = 42,
) -> Path:
    """Run local weights only, and only after explicit environment opt-in."""
    if os.getenv("ALLOW_COGVIDEOX_INFERENCE") != "true":
        raise RuntimeError("CogVideoX inference is disabled; set ALLOW_COGVIDEOX_INFERENCE=true only for an approved test.")
    if not prompt.strip():
        raise ValueError("prompt must not be empty")
    if height < 64 or width < 64 or num_frames < 1 or fps < 1 or steps < 1:
        raise ValueError("Invalid output dimensions, frame count, FPS, or inference steps.")
    report = inspect_cogvideox(model_path)
    if not report["pass"]:
        raise RuntimeError("CogVideoX preflight failed: " + json.dumps(report, ensure_ascii=False))

    import torch
    from diffusers import CogVideoXPipeline
    from diffusers.utils import export_to_video

    checkpoint = Path(model_path or os.getenv("COGVIDEOX_MODEL_PATH", "models/CogVideoX-2b")).expanduser()
    gpu_index = report["eligible_gpu_indices"][0]
    torch.cuda.set_device(gpu_index)
    pipe = CogVideoXPipeline.from_pretrained(
        str(checkpoint), torch_dtype=torch.float16, local_files_only=True,
    )
    pipe.enable_sequential_cpu_offload()
    pipe.vae.enable_slicing()
    pipe.vae.enable_tiling()
    generator = torch.Generator(device=f"cuda:{gpu_index}").manual_seed(seed)
    result = pipe(
        prompt=prompt, height=height, width=width, num_frames=num_frames,
        num_inference_steps=steps, guidance_scale=guidance_scale,
        num_videos_per_prompt=1, generator=generator,
    )
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    export_to_video(result.frames[0], str(target), fps=fps)
    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError("CogVideoX returned without a valid video file.")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-path", default=None)
    parser.add_argument("--report", default="cogvideox_adapter_preflight.json")
    args = parser.parse_args()
    report = inspect_cogvideox(args.model_path)
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
