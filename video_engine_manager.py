"""Resource-aware registry for optional open video engines.

No model weights are downloaded at import time. Heavy engines are loaded only
inside a GPU worker, one at a time. Registration is not proof of a successful
inference run on the current accelerator.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CONFIG_PATH = Path(__file__).with_name("video_engine_config.json")


@dataclass(frozen=True)
class Engine:
    id: str
    task: str
    model_id: str
    pipeline_class: str
    min_vram_gib: float
    recommended_vram_gib: float
    enabled: bool = False
    notes: str = ""


def load_config(path: str | Path = CONFIG_PATH) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as stream:
        return json.load(stream)


def engine_catalog(config: dict[str, Any] | None = None) -> dict[str, Engine]:
    data = config or load_config()
    entries = [data.get("primary_broll", {})] + data.get("video_backends", [])
    result: dict[str, Engine] = {}
    for item in entries:
        if not item or not item.get("id"):
            continue
        result[item["id"]] = Engine(
            id=item["id"], task=item.get("task", "text-to-video"),
            model_id=item.get("model_id", ""),
            pipeline_class=item.get("pipeline_class", ""),
            min_vram_gib=float(item.get("min_vram_gib", 0)),
            recommended_vram_gib=float(item.get("recommended_vram_gib", item.get("min_vram_gib", 0))),
            enabled=bool(item.get("enabled", False)), notes=item.get("notes", ""),
        )
    return result


def detect_gpu_memory_gib() -> float:
    try:
        import torch
        if not torch.cuda.is_available():
            return 0.0
        return float(torch.cuda.get_device_properties(0).total_memory) / (1024 ** 3)
    except Exception:
        return 0.0


def plan_video_engine(vram_gib: float | None = None,
                      config: dict[str, Any] | None = None,
                      preferred: str | None = None) -> dict[str, Any]:
    """Choose an enabled backend without loading weights or allocating VRAM."""
    data = config or load_config()
    catalog = engine_catalog(data)
    memory = detect_gpu_memory_gib() if vram_gib is None else float(vram_gib)
    requested = preferred or os.getenv("VIDEO_ENGINE", "").strip() or ("ltx-video-2b" if "ltx-video-2b" in catalog and catalog["ltx-video-2b"].enabled else data.get("primary_broll", {}).get("id", ""))
    ordered = ([catalog[requested]] if requested in catalog else [])
    ordered.extend(item for key, item in catalog.items() if key != requested)
    for engine in ordered:
        if engine.enabled and engine.min_vram_gib <= memory:
            return {
                "selected": engine.id, "model_id": engine.model_id,
                "pipeline_class": engine.pipeline_class, "task": engine.task,
                "detected_vram_gib": round(memory, 2),
                "reason": "enabled backend fits the detected GPU memory floor",
            }
    return {
        "selected": None, "model_id": None, "pipeline_class": None, "task": None,
        "detected_vram_gib": round(memory, 2),
        "reason": "no enabled video backend fits; CPU diffusion fallback is disabled",
    }


def load_diffusers_pipeline(engine_id: str, *,
                            config: dict[str, Any] | None = None,
                            torch_dtype: str = "float16",
                            lora_path: str | None = None):
    """Load one configured Diffusers backend lazily."""
    import torch
    import diffusers

    catalog = engine_catalog(config)
    if engine_id not in catalog:
        raise KeyError(f"Unknown video engine: {engine_id}")
    engine = catalog[engine_id]
    if not engine.enabled:
        raise RuntimeError(f"Video engine {engine_id} is registered but disabled.")
    if not engine.model_id or not engine.pipeline_class:
        raise RuntimeError(f"Engine {engine_id} needs a verified model_id and pipeline_class.")
    if not torch.cuda.is_available():
        raise RuntimeError("Video diffusion requires CUDA; CPU fallback is disabled.")
    memory = detect_gpu_memory_gib()
    if memory < engine.min_vram_gib:
        raise RuntimeError(
            f"{engine_id} requires at least {engine.min_vram_gib:.1f} GiB VRAM; "
            f"detected {memory:.1f} GiB."
        )
    pipeline_type = getattr(diffusers, engine.pipeline_class, None)
    if pipeline_type is None:
        raise RuntimeError(
            f"Installed Diffusers does not expose {engine.pipeline_class}. "
            "Use the model's isolated upstream runtime; do not upgrade the shared project environment."
        )
    dtype = getattr(torch, torch_dtype)
    pipe = pipeline_type.from_pretrained(engine.model_id, torch_dtype=dtype)
    if memory < engine.recommended_vram_gib and hasattr(pipe, "enable_model_cpu_offload"):
        pipe.enable_model_cpu_offload()
    else:
        pipe.to("cuda")
    if lora_path:
        if not hasattr(pipe, "load_lora_weights"):
            raise RuntimeError(f"{engine_id} pipeline does not support Diffusers LoRA loading.")
        pipe.load_lora_weights(lora_path)
    return pipe


def release_pipeline(pipe: Any) -> None:
    """Release a model before loading another engine into the same GPU."""
    del pipe
    try:
        import gc
        import torch
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception:
        pass


def engine_status(config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Return a machine-readable inventory for diagnostics and CI."""
    return [
        {
            "id": engine.id, "task": engine.task, "enabled": engine.enabled,
            "model_id_configured": bool(engine.model_id),
            "pipeline_class_configured": bool(engine.pipeline_class),
            "min_vram_gib": engine.min_vram_gib,
            "recommended_vram_gib": engine.recommended_vram_gib,
            "notes": engine.notes,
        }
        for engine in engine_catalog(config).values()
    ]
