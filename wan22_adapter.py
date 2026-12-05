"""Wan 2.2 TI2V-5B adapter.

Default operation is a read-only local checkpoint and hardware preflight.
Inference is deliberately gated and is never invoked by this module at import time.
"""
from __future__ import annotations

import argparse
import importlib.metadata as metadata
import json
import os
import platform
from pathlib import Path
from typing import Any

MODEL_ID = "Wan-AI/Wan2.2-TI2V-5B-Diffusers"
MIN_SINGLE_GPU_VRAM_GIB = 24.0
DEFAULT_SIZE = (704, 1280)  # height, width; official 720p landscape size
DEFAULT_FRAMES = 121
DEFAULT_FPS = 24


def _package_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def inspect_wan22(model_path: str | Path | None = None) -> dict[str, Any]:
    """Inspect local checkpoint and GPU capability without loading weights."""
    path = Path(model_path or os.getenv("WAN22_MODEL_PATH", "models/Wan2.2-TI2V-5B-Diffusers")).expanduser()
    report: dict[str, Any] = {
        "mode": "WAN22_TI2V_5B_PREFLIGHT_ONLY",
        "model_id": MODEL_ID,
        "model_path": str(path),
        "weights_downloaded": False,
        "model_weights_loaded": False,
        "inference_started": False,
        "video_rendered": False,
        "youtube_upload_attempted": False,
        "python": platform.python_version(),
        "diffusers_version": _package_version("diffusers"),
        "transformers_version": _package_version("transformers"),
        "accelerate_version": _package_version("accelerate"),
        "safetensors_version": _package_version("safetensors"),
        "torch_version": None,
        "cuda_available": False,
        "gpu_count": 0,
        "gpus": [],
        "model_directory_exists": path.is_dir(),
        "model_index_exists": (path / "model_index.json").is_file(),
        "required_subfolders": ["transformer", "vae", "text_encoder", "tokenizer", "scheduler"],
        "missing_subfolders": [],
        "single_gpu_vram_requirement_gib": MIN_SINGLE_GPU_VRAM_GIB,
        "eligible_single_gpu_indices": [],
        "notes": [
            "VRAM is evaluated per physical CUDA device; memory across two T4 cards is not added.",
            "No model weights are downloaded or loaded during preflight.",
            "Wan 2.2 TI2V-5B requires a compatible Diffusers main-branch build.",
        ],
    }
    if path.is_dir():
        report["missing_subfolders"] = [
            name for name in report["required_subfolders"] if not (path / name).is_dir()
        ]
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
            item = {
                "index": index,
                "name": props.name,
                "total_vram_gib": round(total, 2),
                "free_vram_gib": round(free_gib, 2),
                "compute_capability": list(torch.cuda.get_device_capability(index)),
                "bfloat16_supported": bool(
                    torch.cuda.is_bf16_supported()
                    if hasattr(torch.cuda, "is_bf16_supported") else False
                ),
            }
            report["gpus"].append(item)
            if total >= MIN_SINGLE_GPU_VRAM_GIB and free_gib >= 20:
                report["eligible_single_gpu_indices"].append(index)
    except Exception as exc:
        report["torch_error"] = repr(exc)

    report["diffusers_wan_import"] = "not_checked"
    if report["diffusers_version"]:
        try:
            from diffusers import WanPipeline, AutoencoderKLWan  # noqa: F401
            report["diffusers_wan_import"] = "passed"
        except Exception as exc:
            report["diffusers_wan_import"] = "failed"
            report["diffusers_wan_import_error"] = repr(exc)

    report["checkpoint_layout_valid"] = bool(
        report["model_directory_exists"]
        and report["model_index_exists"]
        and not report["missing_subfolders"]
    )
    report["pass"] = bool(
        report["checkpoint_layout_valid"]
        and report["diffusers_wan_import"] == "passed"
        and report["eligible_single_gpu_indices"]
    )
    return report


def generate_wan22(
    prompt: str,
    output_path: str | Path,
    *,
    image_path: str | Path | None = None,
    model_path: str | Path | None = None,
    height: int = DEFAULT_SIZE[0],
    width: int = DEFAULT_SIZE[1],
    num_frames: int = DEFAULT_FRAMES,
    fps: int = DEFAULT_FPS,
    steps: int = 50,
    guidance_scale: float = 5.0,
    seed: int = 42,
) -> Path:
    """Generate only when explicitly enabled and a local checkpoint is present."""
    if os.getenv("ALLOW_WAN22_INFERENCE") != "true":
        raise RuntimeError("Wan 2.2 inference is disabled. Set ALLOW_WAN22_INFERENCE=true only for an explicitly approved test.")
    if not prompt.strip():
        raise ValueError("prompt must not be empty")
    if height < 64 or width < 64 or num_frames < 1 or fps < 1 or steps < 1:
        raise ValueError("Invalid video dimensions, frame count, FPS, or inference steps.")

    report = inspect_wan22(model_path)
    if not report["pass"]:
        raise RuntimeError("Wan 2.2 preflight failed: " + json.dumps(report, ensure_ascii=False))

    import torch
    from diffusers import AutoencoderKLWan, WanPipeline
    from diffusers.utils import export_to_video, load_image

    checkpoint = Path(model_path or os.getenv("WAN22_MODEL_PATH", "models/Wan2.2-TI2V-5B-Diffusers")).expanduser()
    gpu_index = report["eligible_single_gpu_indices"][0]
    torch.cuda.set_device(gpu_index)
    use_bf16 = bool(torch.cuda.is_bf16_supported())
    dtype = torch.bfloat16 if use_bf16 else torch.float16

    vae = AutoencoderKLWan.from_pretrained(
        str(checkpoint), subfolder="vae", torch_dtype=torch.float32, local_files_only=True
    )
    pipe = WanPipeline.from_pretrained(
        str(checkpoint), vae=vae, torch_dtype=dtype, local_files_only=True
    )
    pipe.enable_model_cpu_offload(device=torch.device(f"cuda:{gpu_index}"))
    pipe.vae.enable_slicing()
    pipe.vae.enable_tiling()

    generator = torch.Generator(device=f"cuda:{gpu_index}").manual_seed(seed)
    kwargs: dict[str, Any] = {
        "prompt": prompt,
        "height": height,
        "width": width,
        "num_frames": num_frames,
        "guidance_scale": guidance_scale,
        "num_inference_steps": steps,
        "generator": generator,
    }
    if image_path is not None:
        source_image = Path(image_path)
        if not source_image.is_file():
            raise FileNotFoundError(f"Input image not found: {source_image}")
        kwargs["image"] = load_image(str(source_image))

    frames = pipe(**kwargs).frames[0]
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    export_to_video(frames, str(target), fps=fps)
    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError("Wan 2.2 returned without a valid video file.")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-path", default=None)
    parser.add_argument("--report", default="wan22_preflight.json")
    args = parser.parse_args()
    report = inspect_wan22(args.model_path)
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    # Preflight returns success only if local weights, Diffusers support and one
    # sufficiently large GPU are all present; it never performs inference.
    return 0 if report["pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
