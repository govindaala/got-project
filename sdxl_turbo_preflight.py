#!/usr/bin/env python3
"""Offline SDXL-Turbo installation preflight; never loads weights or generates images."""
from __future__ import annotations

import argparse
import importlib.metadata as metadata
import json
import os
import platform
from pathlib import Path


def inspect_model(model_path: str | Path) -> dict:
    path = Path(model_path).expanduser()
    report = {
        "mode": "SDXL_TURBO_PREFLIGHT_ONLY",
        "weights_downloaded": False,
        "inference_started": False,
        "image_rendered": False,
        "youtube_upload_attempted": False,
        "python": platform.python_version(),
        "model_path": str(path),
        "model_directory_exists": path.is_dir(),
        "model_index_exists": False,
        "pipeline_class": None,
        "components": {},
        "missing_components": [],
    }
    if path.is_dir():
        index_path = path / "model_index.json"
        report["model_index_exists"] = index_path.is_file()
        if index_path.is_file():
            try:
                index = json.loads(index_path.read_text(encoding="utf-8"))
                report["pipeline_class"] = index.get("_class_name")
                for name, spec in index.items():
                    if name.startswith("_") or not isinstance(spec, list) or len(spec) < 2:
                        continue
                    component = path / name
                    present = component.is_dir()
                    report["components"][name] = present
                    if not present:
                        report["missing_components"].append(name)
            except Exception as exc:
                report["model_index_error"] = repr(exc)
    try:
        report["diffusers_version"] = metadata.version("diffusers")
    except metadata.PackageNotFoundError:
        report["diffusers_version"] = None
    try:
        import torch
        report["torch_version"] = torch.__version__
        report["cuda_available"] = torch.cuda.is_available()
        report["gpu_count"] = torch.cuda.device_count()
        report["gpus"] = [
            {
                "name": torch.cuda.get_device_name(i),
                "vram_gib": round(torch.cuda.get_device_properties(i).total_memory / 1024**3, 2),
            }
            for i in range(torch.cuda.device_count())
        ]
    except Exception as exc:
        report["torch_error"] = repr(exc)
    report["model_layout_valid"] = bool(
        report["model_directory_exists"]
        and report["model_index_exists"]
        and report["pipeline_class"] in {"StableDiffusionXLPipeline", "AutoPipelineForText2Image"}
        and not report["missing_components"]
    )
    report["pass"] = bool(report["model_layout_valid"] and report["diffusers_version"] is not None)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model-path",
        default=os.getenv("LOCAL_IMAGE_MODEL_PATH", "models/sdxl-turbo"),
    )
    parser.add_argument("--report", default="sdxl_turbo_preflight.json")
    args = parser.parse_args()
    report = inspect_model(args.model_path)
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
