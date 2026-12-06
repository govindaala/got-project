"""ComfyUI + LTX-Video generation on Kaggle GPU."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from cinematic_gpu import KAGGLE_KERNEL_NAME, _run, _scene_prompts, _embed_scene_prompts


def generate_comfyui_ltx_scenes(fact: dict, output_dir: str | Path) -> list[Path]:
    username = os.getenv("KAGGLE_USERNAME", "").strip()
    token = os.getenv("KAGGLE_API_TOKEN", "").strip()
    if not username or not token:
        raise RuntimeError("ComfyUI/LTX requires Kaggle username and API token.")

    root = Path(__file__).resolve().parent
    kernel_dir = root / "kaggle-comfyui-ltx-kernel"
    result_dir = Path(output_dir)
    kernel_dir.mkdir(parents=True, exist_ok=True)
    result_dir.mkdir(parents=True, exist_ok=True)
    prompts = _scene_prompts(fact)
    (kernel_dir / "scene_prompts.json").write_text(
        json.dumps(prompts, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    kernel_code = r'''import json, os, subprocess, sys, time, urllib.request
from pathlib import Path

# ComfyUI runs locally on the Kaggle T4; no paid Comfy Cloud/API is used.
repo = Path("/kaggle/working/ComfyUI")
if not repo.exists():
    subprocess.check_call(["git", "clone", "--depth", "1", "https://github.com/comfyanonymous/ComfyUI.git", str(repo)])
subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "-r", str(repo / "requirements.txt")])
subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "huggingface_hub", "imageio-ffmpeg"])

import torch, gc
assert torch.cuda.is_available(), "Kaggle GPU unavailable; refusing CPU fallback."
gpu_count = torch.cuda.device_count()
props = torch.cuda.get_device_properties(0)
print(f"GPU PREFLIGHT: {gpu_count} CUDA device(s); primary={props.name}, {props.total_memory/1024**3:.1f} GiB per device")
if props.total_memory < 12 * 1024**3:
    raise RuntimeError("LTX-Video 2B requires a T4-class GPU with at least 12 GiB device memory.")

# Official LTX 0.9.5 2B checkpoint: chosen to fit the available T4 class GPU.
from huggingface_hub import hf_hub_download
ckpt_dir = repo / "models" / "checkpoints"
text_dir = repo / "models" / "text_encoders"
ckpt_dir.mkdir(parents=True, exist_ok=True)
text_dir.mkdir(parents=True, exist_ok=True)
ckpt = hf_hub_download("Lightricks/LTX-Video", "ltx-video-2b-v0.9.5.safetensors")
import shutil
shutil.copy2(ckpt, ckpt_dir / "ltx-video-2b-v0.9.5.safetensors")
try:
    encoder = hf_hub_download("comfyanonymous/flux_text_encoders", "t5xxl_fp8_e4m3fn_scaled.safetensors")
    shutil.copy2(encoder, text_dir / "t5xxl_fp8_e4m3fn_scaled.safetensors")
    encoder_name = "t5xxl_fp8_e4m3fn_scaled.safetensors"
except Exception as exc:
    print("FP8 T5 download unavailable; using official FP16 T5:", repr(exc))
    encoder = hf_hub_download("comfyanonymous/flux_text_encoders", "t5xxl_fp16.safetensors")
    shutil.copy2(encoder, text_dir / "t5xxl_fp16.safetensors")
    encoder_name = "t5xxl_fp16.safetensors"

prompts = json.loads(__SCENE_PROMPTS_JSON__)
workflow = {
 "6":{"class_type":"CLIPTextEncode","inputs":{"clip":["38",0],"text":"__PROMPT__"}},
 "7":{"class_type":"CLIPTextEncode","inputs":{"clip":["38",0],"text":"low quality, worst quality, deformed, distorted, disfigured, motion smear, motion artifacts, fused fingers, bad anatomy, weird hands, text, watermark, logo"}},
 "8":{"class_type":"VAEDecode","inputs":{"samples":["72",0],"vae":["44",2]}},
 "38":{"class_type":"CLIPLoader","inputs":{"clip_name":encoder_name,"device":"default","type":"ltxv"}},
 "44":{"class_type":"CheckpointLoaderSimple","inputs":{"ckpt_name":"ltx-video-2b-v0.9.5.safetensors"}},
 "69":{"class_type":"LTXVConditioning","inputs":{"frame_rate":12,"negative":["7",0],"positive":["6",0]}},
 "70":{"class_type":"EmptyLTXVLatentVideo","inputs":{"batch_size":1,"height":672,"length":49,"width":384}},
 "71":{"class_type":"LTXVScheduler","inputs":{"base_shift":0.95,"latent":["70",0],"max_shift":2.05,"steps":20,"stretch":True,"terminal":0.1}},
 "72":{"class_type":"SamplerCustom","inputs":{"add_noise":True,"cfg":3,"latent_image":["70",0],"model":["44",0],"negative":["69",1],"noise_seed":7301,"positive":["69",0],"sampler":["73",0],"sigmas":["71",0]}},
 "73":{"class_type":"KSamplerSelect","inputs":{"sampler_name":"euler"}},
 "78":{"class_type":"CreateVideo","inputs":{"bit_depth":"auto","codec":"none","color_space":"sRGB","fps":12,"images":["8",0]}},
 "79":{"class_type":"SaveVideo","inputs":{"filename_prefix":"ltx_scenes/scene","format":"mp4","format.codec":"h264","video":["78",0]}}
}
workflow["6"]["inputs"]["text"] = prompts[0]

# Start ComfyUI with low-VRAM mode; all inference stays on this Kaggle GPU.
server_log = open("/kaggle/working/comfyui.log", "w")
server = subprocess.Popen(
 [sys.executable, str(repo/"main.py"), "--listen", "127.0.0.1", "--port", "8188", "--disable-auto-launch", "--lowvram", "--cpu-vae"],
 cwd=str(repo), stdout=server_log, stderr=subprocess.STDOUT
)
base = "http://127.0.0.1:8188"
ready = False
for _ in range(180):
    try:
        urllib.request.urlopen(base + "/system_stats", timeout=5)
        ready = True
        break
    except Exception:
        if server.poll() is not None:
            server_log.flush()
            print(Path("/kaggle/working/comfyui.log").read_text(errors="replace")[-12000:])
            raise RuntimeError("ComfyUI server exited during startup.")
        time.sleep(5)
if not ready:
    raise TimeoutError("ComfyUI did not start within 15 minutes.")

import requests
node_info_response = requests.get(base + "/object_info", timeout=60)
node_info_response.raise_for_status()
node_info = node_info_response.json()
required_nodes = ["CLIPLoader", "CheckpointLoaderSimple", "CLIPTextEncode",
                  "LTXVConditioning", "EmptyLTXVLatentVideo", "LTXVScheduler",
                  "SamplerCustom", "KSamplerSelect", "VAEDecode", "CreateVideo", "SaveVideo"]
missing_nodes = [name for name in required_nodes if name not in node_info]
if missing_nodes:
    raise RuntimeError("ComfyUI is missing required LTX nodes: " + ", ".join(missing_nodes))
print("COMFYUI NODE PREFLIGHT PASSED: " + ", ".join(required_nodes), flush=True)
out = Path("/kaggle/working/ltx_scenes")
out.mkdir(parents=True, exist_ok=True)
manifest = {"model":"Lightricks/LTX-Video 0.9.5 2B","engine":"ComfyUI","gpu":props.name,"vram_gib":round(props.total_memory/1024**3,2),"encoder":encoder_name,"clips":[]}
for index, prompt in enumerate(prompts, start=1):
    graph = json.loads(json.dumps(workflow))
    graph["6"]["inputs"]["text"] = prompt
    graph["72"]["inputs"]["noise_seed"] = 7300 + index
    queued = requests.post(base + "/prompt", json={"prompt":graph}, timeout=180)
    queued.raise_for_status()
    prompt_id = queued.json().get("prompt_id")
    if not prompt_id:
        raise RuntimeError("ComfyUI returned no prompt_id.")
    print(f"ComfyUI/LTX scene {index}/{len(prompts)} queued: {prompt_id}", flush=True)
    deadline = time.monotonic() + 3600
    history = None
    while time.monotonic() < deadline:
        response = requests.get(base + "/history/" + prompt_id, timeout=60)
        response.raise_for_status()
        payload = response.json()
        history = payload.get(prompt_id)
        if history and history.get("outputs"):
            break
        time.sleep(5)
    if not history or not history.get("outputs"):
        raise TimeoutError(f"ComfyUI LTX scene {index} timed out.")
    video_item = None
    for node in history["outputs"].values():
        for key in ("videos","gifs","images"):
            for item in node.get(key,[]) or []:
                if Path(item.get("filename","")).suffix.lower() in (".mp4",".webm",".mov"):
                    video_item = item
                    break
            if video_item: break
        if video_item: break
    if not video_item:
        raise RuntimeError(f"ComfyUI scene {index} completed without a video output.")
    response = requests.get(base + "/view", params={"filename":video_item["filename"],"subfolder":video_item.get("subfolder",""),"type":video_item.get("type","output")}, timeout=600)
    response.raise_for_status()
    target = out / f"scene_{index:02d}.mp4"
    target.write_bytes(response.content)
    if target.stat().st_size < 20000:
        raise RuntimeError(f"Scene {index} MP4 is unexpectedly small.")
    manifest["clips"].append({"file":target.name,"bytes":target.stat().st_size,"prompt":prompt})
    (out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    print(f"VERIFIED scene {index}: {target.stat().st_size} bytes",flush=True)
    gc.collect()
    torch.cuda.empty_cache()

(out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
server.terminate()
server.wait(timeout=60)
print(json.dumps(manifest,ensure_ascii=False,indent=2))
'''
    kernel_code = kernel_code.replace("__SCENE_PROMPTS_JSON__", _embed_scene_prompts(prompts))
    (kernel_dir / "generate.py").write_text(kernel_code, encoding="utf-8")
    metadata = {
        "id": f"{username}/{KAGGLE_KERNEL_NAME}",
        "title": KAGGLE_KERNEL_NAME,
        "code_file": "generate.py",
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
    (kernel_dir / "kernel-metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    _run([sys.executable, "-m", "pip", "install", "--quiet", "--upgrade", "six==1.17.0", "kaggle"], timeout=900)
    env = os.environ.copy()
    env["KAGGLE_USERNAME"] = username
    env["KAGGLE_API_TOKEN"] = token
    handle = f"{username}/{KAGGLE_KERNEL_NAME}"
    _run(["kaggle", "kernels", "push", "-p", str(kernel_dir)], timeout=900, env=env)

    max_wait_minutes = max(30, int(os.getenv("KAGGLE_MAX_WAIT_MINUTES", "150")))
    deadline = time.monotonic() + max_wait_minutes * 60
    last_status = ""
    while time.monotonic() < deadline:
        last_status = _run(["kaggle", "kernels", "status", handle], timeout=90, env=env)
        normalized = last_status.lower()
        if "complete" in normalized or "success" in normalized:
            break
        if "error" in normalized or "failed" in normalized:
            _run(["kaggle", "kernels", "logs", handle], timeout=180, env=env)
            raise RuntimeError("Kaggle ComfyUI/LTX inference failed; refusing still-image fallback.")
        time.sleep(30)
    else:
        try:
            logs = _run(["kaggle", "kernels", "logs", handle], timeout=180, env=env)
            (result_dir / "kaggle_kernel_timeout.log").write_text(logs, encoding="utf-8")
        except Exception as log_exc:
            print(f"Could not retrieve Kaggle logs after timeout: {log_exc}")
        raise TimeoutError(
            f"Kaggle ComfyUI/LTX generation exceeded {max_wait_minutes} minutes: "
            + last_status.strip()
        )

    _run(["kaggle", "kernels", "output", handle, "-p", str(result_dir), "--force"], timeout=1800, env=env)
    manifest_path = result_dir / "manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError("Kaggle completed without a ComfyUI/LTX manifest.")
    clips = sorted(result_dir.glob("scene_*.mp4"))
    if len(clips) < 15:
        raise RuntimeError(f"Only {len(clips)} ComfyUI/LTX clips returned; at least 15 required.")
    print(f"Verified {len(clips)} ComfyUI/LTX video clips from Kaggle GPU.")
    return clips
