"""ComfyUI API adapter for image-to-video workflows (including LTX-2.5).

Provide an API-format workflow exported from ComfyUI and configure the node IDs
for LoadImage, the prompt/text input, and the video save node. No model weights
are downloaded by this adapter.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

import requests


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required when ComfyUI LTX generation is enabled.")
    return value


def _video_from_history(history: dict) -> dict:
    outputs = history.get("outputs", {})
    for node_id, node in outputs.items():
        for key in ("videos", "gifs", "images"):
            for item in node.get(key, []) or []:
                filename = item.get("filename")
                if filename and Path(filename).suffix.lower() in {".mp4", ".webm", ".mov"}:
                    return item
    raise RuntimeError("ComfyUI finished but no video file was found in the workflow outputs.")


def generate_i2v_clip(image_path: str | Path, prompt: str, output_path: str | Path,
                      workflow_path: str | Path | None = None) -> Path:
    base = os.getenv("COMFYUI_URL", "http://127.0.0.1:8188").rstrip("/")
    workflow_file = Path(workflow_path or _required("COMFYUI_LTX_WORKFLOW")).expanduser()
    if not workflow_file.is_file():
        raise FileNotFoundError(f"ComfyUI API workflow not found: {workflow_file}")
    image = Path(image_path).resolve()
    if not image.is_file():
        raise FileNotFoundError(f"Image-to-video source image missing: {image}")
    workflow = json.loads(workflow_file.read_text(encoding="utf-8"))
    image_node = _required("COMFYUI_IMAGE_NODE_ID")
    prompt_node = _required("COMFYUI_PROMPT_NODE_ID")
    if image_node not in workflow or prompt_node not in workflow:
        raise KeyError("Configured ComfyUI node IDs are absent from the API workflow JSON.")
    if "image" not in workflow[image_node].get("inputs", {}):
        raise KeyError("Configured image node has no 'image' input.")
    prompt_inputs = workflow[prompt_node].get("inputs", {})
    prompt_key = os.getenv("COMFYUI_PROMPT_INPUT", "text")
    if prompt_key not in prompt_inputs:
        raise KeyError(f"Configured prompt input '{prompt_key}' is absent from the prompt node.")

    with image.open("rb") as handle:
        upload = requests.post(
            base + "/upload/image",
            files={"image": (image.name, handle, "image/png")},
            data={"type": "input", "overwrite": "true"},
            timeout=180,
        )
    upload.raise_for_status()
    uploaded_name = upload.json().get("name")
    if not uploaded_name:
        raise RuntimeError("ComfyUI image upload returned no input filename.")
    workflow[image_node]["inputs"]["image"] = uploaded_name
    workflow[prompt_node]["inputs"][prompt_key] = prompt
    client_id = str(uuid.uuid4())
    queued = requests.post(
        base + "/prompt", json={"prompt": workflow, "client_id": client_id}, timeout=180
    )
    queued.raise_for_status()
    prompt_id = queued.json().get("prompt_id")
    if not prompt_id:
        raise RuntimeError("ComfyUI did not return a prompt_id.")
    deadline = time.monotonic() + int(os.getenv("COMFYUI_TIMEOUT", "2400"))
    history = None
    while time.monotonic() < deadline:
        response = requests.get(base + f"/history/{prompt_id}", timeout=60)
        response.raise_for_status()
        payload = response.json()
        history = payload.get(prompt_id)
        if history and history.get("outputs"):
            break
        time.sleep(5)
    if not history or not history.get("outputs"):
        raise TimeoutError(f"ComfyUI workflow {prompt_id} did not finish before timeout.")
    item = _video_from_history(history)
    params = {
        "filename": item["filename"],
        "subfolder": item.get("subfolder", ""),
        "type": item.get("type", "output"),
    }
    video_response = requests.get(base + "/view?" + urlencode(params), timeout=600)
    video_response.raise_for_status()
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(video_response.content)
    if target.stat().st_size < 20_000:
        raise RuntimeError("Downloaded ComfyUI video is unexpectedly small.")
    return target


def generate_i2v_clips(images: list[str | Path], prompts: list[str],
                       output_dir: str | Path) -> list[Path]:
    if not images:
        raise ValueError("At least one scene image is required for ComfyUI I2V.")
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    clips = []
    for index, image in enumerate(images):
        prompt = prompts[index % len(prompts)] if prompts else (
            "Animate this image with subtle natural motion, cinematic camera movement, "
            "preserve the same character identity, clothing, scene composition and lighting."
        )
        target = out / f"scene_{index + 1:02d}.mp4"
        clips.append(generate_i2v_clip(image, prompt, target))
    return clips
