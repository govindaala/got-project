"""ComfyUI + LTX-Video generation on Kaggle GPU."""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
import shutil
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
    f5_adapter_source = (root / "f5_tts_adapter.py").read_text(encoding="utf-8")
    (kernel_dir / "scene_prompts.json").write_text(
        json.dumps(prompts, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    kernel_code = r'''import json, os, subprocess, sys, time, urllib.request, base64, gc, shutil
from pathlib import Path

reference_audio_source = Path("/kaggle/working/aavaj.mp3")
urllib.request.urlretrieve("https://raw.githubusercontent.com/govindaala/got-project/2ed37664312860c50ba6cccb530271fa53688c31/aavaj.mp3", str(reference_audio_source))
if not reference_audio_source.is_file() or reference_audio_source.stat().st_size < 100000:
    raise RuntimeError("Pinned aavaj.mp3 download is missing or incomplete.")
adapter_source = base64.b64decode("__F5_ADAPTER_SOURCE_B64__").decode("utf-8")
Path("/kaggle/working/f5_tts_adapter.py").write_text(adapter_source, encoding="utf-8")
narration_text = __NARRATION_TEXT_LITERAL__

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

# Generate a scene still for every LTX clip, then release SDXL before loading LTX.
prompts = json.loads(__SCENE_PROMPTS_JSON__)
subprocess.check_call([
    sys.executable, "-m", "pip", "install", "--quiet",
    "diffusers==0.35.1", "transformers==4.57.6", "accelerate==1.2.1",
    "safetensors", "sentencepiece"
])
from diffusers import AutoPipelineForText2Image
image_dir = Path("/kaggle/working/ltx_reference_images")
image_dir.mkdir(parents=True, exist_ok=True)
image_pipe = AutoPipelineForText2Image.from_pretrained(
    "stabilityai/sdxl-turbo", torch_dtype=torch.float16,
    variant="fp16", use_safetensors=True
)
image_pipe.enable_model_cpu_offload()
reference_images = []
for index, prompt in enumerate(prompts, start=1):
    image_path = image_dir / f"scene_{index:02d}.png"
    result = image_pipe(
        prompt=prompt, height=1024, width=576,
        num_inference_steps=4, guidance_scale=0.0,
        generator=torch.Generator(device="cpu").manual_seed(7300 + index)
    )
    result.images[0].save(image_path)
    if image_path.stat().st_size < 20000:
        raise RuntimeError(f"SDXL-Turbo scene image {index} is unexpectedly small.")
    reference_images.append(image_path)
    del result
    gc.collect()
    torch.cuda.empty_cache()
del image_pipe
gc.collect()
torch.cuda.empty_cache()
shutil.rmtree(Path.home() / ".cache" / "huggingface" / "hub" / "models--stabilityai--sdxl-turbo", ignore_errors=True)
print(f"SDXL-Turbo produced {len(reference_images)} scene reference images.", flush=True)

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

# Skip 4x frame upscaling: final output is 480x854, so upscaling every frame wastes GPU time and VRAM.
workflow = {
 "6":{"class_type":"CLIPTextEncode","inputs":{"clip":["38",0],"text":"__PROMPT__"}},
 "7":{"class_type":"CLIPTextEncode","inputs":{"clip":["38",0],"text":"low quality, worst quality, deformed, distorted, disfigured, motion smear, motion artifacts, fused fingers, bad anatomy, weird hands, text, watermark, logo"}},
 "8":{"class_type":"VAEDecode","inputs":{"samples":["72",0],"vae":["44",2]}},
 "38":{"class_type":"CLIPLoader","inputs":{"clip_name":encoder_name,"device":"default","type":"ltxv"}},
 "44":{"class_type":"CheckpointLoaderSimple","inputs":{"ckpt_name":"ltx-video-2b-v0.9.5.safetensors"}},
 "69":{"class_type":"LTXVConditioning","inputs":{"frame_rate":12,"negative":["77",1],"positive":["77",0]}},
 "71":{"class_type":"LTXVScheduler","inputs":{"base_shift":0.95,"latent":["77",2],"max_shift":2.05,"steps":20,"stretch":True,"terminal":0.1}},
 "72":{"class_type":"SamplerCustom","inputs":{"add_noise":True,"cfg":3,"latent_image":["77",2],"model":["44",0],"negative":["69",1],"noise_seed":7301,"positive":["69",0],"sampler":["73",0],"sigmas":["71",0]}},
 "73":{"class_type":"KSamplerSelect","inputs":{"sampler_name":"euler"}},
 "77":{"class_type":"LTXVImgToVideo","inputs":{"positive":["6",0],"negative":["7",0],"vae":["44",2],"image":["78",0],"width":384,"height":672,"length":49,"batch_size":1,"strength":0.15}},
 "78":{"class_type":"LoadImage","inputs":{"image":"scene_01.png"}},
 "80":{"class_type":"CreateVideo","inputs":{"fps":12,"images":["8",0]}},
 "81":{"class_type":"SaveVideo","inputs":{"filename_prefix":"ltx_scenes/scene","format":"mp4","codec":"h264","video":["80",0]}}
}
workflow["6"]["inputs"]["text"] = prompts[0]

# Start ComfyUI with low-VRAM mode; all inference stays on this Kaggle GPU.
server_log = open("/kaggle/working/comfyui.log", "w")
comfy_env = os.environ.copy()
if gpu_count >= 2:
    comfy_env["CUDA_VISIBLE_DEVICES"] = "1"
    print("GPU split: ComfyUI/LTX on physical GPU 1; SDXL/F5-TTS on physical GPU 0.", flush=True)
else:
    print("GPU split: one visible GPU; SDXL, LTX and F5-TTS will run sequentially.", flush=True)
server = subprocess.Popen(
 [sys.executable, str(repo/"main.py"), "--listen", "127.0.0.1", "--port", "8188", "--disable-auto-launch", "--lowvram", "--cpu-vae"],
 cwd=str(repo), stdout=server_log, stderr=subprocess.STDOUT, env=comfy_env
)
import atexit
def _stop_comfyui():
    if server.poll() is None:
        server.terminate()
        try:
            server.wait(timeout=60)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=30)
    server_log.close()
atexit.register(_stop_comfyui)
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
                  "LTXVConditioning", "LTXVImgToVideo", "LoadImage", "LTXVScheduler",
                  "SamplerCustom", "KSamplerSelect", "VAEDecode", "CreateVideo", "SaveVideo"]
missing_nodes = [name for name in required_nodes if name not in node_info]
if missing_nodes:
    raise RuntimeError("ComfyUI is missing required LTX nodes: " + ", ".join(missing_nodes))

# Check the workflow input contract, not just whether node names exist.
for node_id, node in workflow.items():
    class_name = node["class_type"]
    schema = node_info.get(class_name, {}).get("input", {})
    required = schema.get("required", {})
    required_names = set(required.keys()) if isinstance(required, dict) else set()
    supplied_names = set(node.get("inputs", {}).keys())
    absent = sorted(required_names - supplied_names)
    if absent:
        raise RuntimeError(
            f"ComfyUI workflow node {node_id} ({class_name}) is missing required inputs: {absent}"
        )
print("COMFYUI NODE AND INPUT-SCHEMA PREFLIGHT PASSED: " + ", ".join(required_nodes), flush=True)
out = Path("/kaggle/working/ltx_scenes")
out.mkdir(parents=True, exist_ok=True)
manifest = {"model":"Lightricks/LTX-Video 0.9.5 2B","engine":"ComfyUI","gpu":props.name,"vram_gib":round(props.total_memory/1024**3,2),"encoder":encoder_name,"upscaler":"none (native LTX frames; final output is 480x854)","clips":[]}
for index, prompt in enumerate(prompts, start=1):
    image_path = reference_images[index - 1]
    with open(image_path, "rb") as image_file:
        upload = requests.post(
            base + "/upload/image",
            files={"image": (image_path.name, image_file, "image/png")},
            data={"type": "input", "overwrite": "true"},
            timeout=180
        )
    upload.raise_for_status()
    uploaded_image = upload.json()["name"]
    graph = json.loads(json.dumps(workflow))
    graph["6"]["inputs"]["text"] = prompt
    graph["78"]["inputs"]["image"] = uploaded_image
    graph["72"]["inputs"]["noise_seed"] = 7300 + index
    queued = requests.post(base + "/prompt", json={"prompt":graph}, timeout=180)
    queued.raise_for_status()
    prompt_id = queued.json().get("prompt_id")
    if not prompt_id:
        raise RuntimeError("ComfyUI returned no prompt_id.")
    print(f"ComfyUI/LTX scene {index}/{len(prompts)} queued: {prompt_id}", flush=True)
    deadline = time.monotonic() + 1200
    history = None
    while time.monotonic() < deadline:
        response = requests.get(base + "/history/" + prompt_id, timeout=60)
        response.raise_for_status()
        payload = response.json()
        history = payload.get(prompt_id)
        if history:
            status_info = history.get("status") or {}
            status_text = str(status_info.get("status_str", "")).lower()
            outputs = history.get("outputs") or {}
            if status_text in {"error", "failed"} or (status_info.get("completed") and not outputs):
                raise RuntimeError(
                    f"ComfyUI scene {index} failed early: "
                    + json.dumps(status_info, ensure_ascii=False)[:4000]
                )
            if outputs:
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
    target = out / f"scene_{index:04d}.mp4"
    target.write_bytes(response.content)
    if target.stat().st_size < 20000:
        raise RuntimeError(f"Scene {index} MP4 is unexpectedly small.")
    clip_duration = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(target)
    ], text=True).strip())
    if not 3.5 <= clip_duration <= 4.5:
        raise RuntimeError(f"Scene {index} duration is {clip_duration:.2f}s; expected a 3-4 second scene.")
    manifest["clips"].append({"file":target.name,"bytes":target.stat().st_size,"duration_seconds":round(clip_duration,2),"prompt":prompt})
    (out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    print(f"VERIFIED scene {index}: {target.stat().st_size} bytes",flush=True)
    gc.collect()
    torch.cuda.empty_cache()

(out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
server.terminate()
server.wait(timeout=60)
server_log.close()
gc.collect()
torch.cuda.empty_cache()

# Voice generation is performed on the same Kaggle GPU after LTX has released it.
subprocess.check_call([
    sys.executable, "-m", "pip", "install", "--quiet",
    "f5-tts==1.2.0", "huggingface_hub==0.36.0",
    "soundfile>=0.12.1,<1", "faster-whisper==1.1.0"
])
import torch
assert torch.cuda.is_available(), "CUDA was lost before F5-TTS voice synthesis."
reference_wav = Path("/kaggle/working/aavaj_reference_24k.wav")
subprocess.run([
    "ffmpeg", "-y", "-i", str(reference_audio_source), "-t", "15",
    "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(reference_wav)
], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
from faster_whisper import WhisperModel
whisper = WhisperModel("base", device="cpu", compute_type="int8")
segments, _ = whisper.transcribe(str(reference_wav), language="hi", beam_size=5, vad_filter=True)
reference_text = " ".join(segment.text.strip() for segment in segments).strip()
if len(reference_text) < 8:
    raise RuntimeError("Could not transcribe aavaj.mp3; F5-TTS cannot safely clone this voice.")
del whisper, segments
gc.collect()
sys.path.insert(0, "/kaggle/working")
from f5_tts_adapter import synthesize_hindi
voice_path = out / "voice.wav"
synthesize_hindi(narration_text, voice_path, reference_wav, reference_text, out / "f5_tts")
if not voice_path.is_file() or voice_path.stat().st_size < 10000:
    raise RuntimeError("F5-TTS did not produce a valid narration WAV.")
voice_duration = float(subprocess.check_output([
    "ffprobe", "-v", "error", "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1", str(voice_path)
], text=True).strip())
if voice_duration < 28:
    raise RuntimeError(f"F5-TTS narration is too short ({voice_duration:.1f}s); refusing a broken Short.")
manifest["voice"] = {
    "file": "voice.wav",
    "duration_seconds": round(voice_duration, 2),
    "model": "SPRINGLab/F5-Hindi-24KHz",
    "reference": "aavaj.mp3",
    "reference_transcript": reference_text
}

# Generate a quiet, original instrumental bed with MusicGen-small.
from transformers import AutoProcessor, MusicgenForConditionalGeneration
music_processor = AutoProcessor.from_pretrained("facebook/musicgen-small")
music_model = MusicgenForConditionalGeneration.from_pretrained(
    "facebook/musicgen-small", torch_dtype=torch.float16
).to("cuda")
music_inputs = music_processor(
    text=["Subtle instrumental cinematic documentary underscore for a serious Indian current affairs news explainer, restrained orchestral strings, gentle low percussion, warm ambient pulse, no vocals, no singing, no speech, no recognizable melody."],
    padding=True, return_tensors="pt"
).to("cuda")
music_audio = music_model.generate(
    **music_inputs, max_new_tokens=768, do_sample=True, guidance_scale=3.0
)
import soundfile as sf
music_array = music_audio[0].detach().float().cpu().numpy()
if music_array.ndim == 2:
    music_array = music_array.T
music_path = out / "music.wav"
sf.write(str(music_path), music_array, int(music_model.config.audio_encoder.sampling_rate))
if not music_path.is_file() or music_path.stat().st_size < 100_000:
    raise RuntimeError("MusicGen did not produce a valid background music track.")
manifest["music"] = {
    "file": "music.wav",
    "model": "facebook/musicgen-small",
    "sample_rate": int(music_model.config.audio_encoder.sampling_rate)
}
del music_model, music_processor, music_inputs, music_audio
gc.collect()
torch.cuda.empty_cache()
(out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
print(json.dumps(manifest,ensure_ascii=False,indent=2))
'''
    kernel_code = kernel_code.replace("__SCENE_PROMPTS_JSON__", _embed_scene_prompts(prompts))
    kernel_code = kernel_code.replace("__F5_ADAPTER_SOURCE_B64__", base64.b64encode(f5_adapter_source.encode("utf-8")).decode("ascii"))
    kernel_code = kernel_code.replace("__NARRATION_TEXT_LITERAL__", repr(fact["script"]))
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

    # Kaggle queue time is not inference time. Track the two independently so
    # a GPU allocation delay cannot consume the entire 150-minute render budget.
    max_total_wait = max(45, int(os.getenv("KAGGLE_MAX_WAIT_MINUTES", "150")))
    max_queue_wait = max(10, int(os.getenv("KAGGLE_QUEUE_WAIT_MINUTES", "30")))
    max_run_wait = max(30, int(os.getenv("KAGGLE_RUN_WAIT_MINUTES", str(max_total_wait - max_queue_wait))))
    started_at = time.monotonic()
    queue_started_at = started_at
    execution_started_at = None
    last_status = ""
    last_state = "UNKNOWN"

    def _capture_kaggle_logs(label: str) -> None:
        try:
            logs = _run(["kaggle", "kernels", "logs", handle], timeout=180, env=env)
            (result_dir / f"kaggle_kernel_{label}.log").write_text(logs, encoding="utf-8")
        except Exception as log_exc:
            print(f"Could not retrieve Kaggle {label} logs: {log_exc}", flush=True)

    while time.monotonic() - started_at < max_total_wait * 60:
        last_status = _run(["kaggle", "kernels", "status", handle], timeout=90, env=env)
        normalized = last_status.upper()
        if "KERNELWORKERSTATUS.QUEUED" in normalized or "QUEUED" in normalized:
            last_state = "QUEUED"
            if execution_started_at is None:
                queued_minutes = (time.monotonic() - queue_started_at) / 60
                print(
                    f"KAGGLE_QUEUE_WAIT: {queued_minutes:.1f}/{max_queue_wait} minutes; "
                    "GPU has not been allocated yet.",
                    flush=True,
                )
                if queued_minutes >= max_queue_wait:
                    _capture_kaggle_logs("queue_timeout")
                    raise TimeoutError(
                        f"Kaggle GPU allocation queue exceeded {max_queue_wait} minutes. "
                        "The kernel has not started inference; this is a Kaggle capacity/quota "
                        "or accelerator-availability issue, not an LTX model error. "
                        "Do not blindly resubmit while this kernel is still queued. "
                        f"Last Kaggle status: {last_status.strip()}"
                    )
        elif any(token in normalized for token in (
            "KERNELWORKERSTATUS.RUNNING", "KERNELWORKERSTATUS.COMPLETE",
            "KERNELWORKERSTATUS.COMPLETED", "RUNNING"
        )):
            if execution_started_at is None:
                execution_started_at = time.monotonic()
                print(
                    f"KAGGLE_GPU_ALLOCATED after {(execution_started_at - queue_started_at)/60:.1f} minutes; "
                    "inference timer started.",
                    flush=True,
                )
            last_state = "RUNNING"
            if "COMPLETE" in normalized or "COMPLETED" in normalized:
                break
            running_minutes = (time.monotonic() - execution_started_at) / 60
            if running_minutes >= max_run_wait:
                _capture_kaggle_logs("execution_timeout")
                raise TimeoutError(
                    f"Kaggle GPU was allocated, but inference exceeded {max_run_wait} minutes. "
                    "This is an execution/model/runtime problem, not a queue delay. "
                    f"Last Kaggle status: {last_status.strip()}"
                )
        elif any(token in normalized for token in ("ERROR", "FAILED", "CANCEL")):
            _capture_kaggle_logs("failure")
            raise RuntimeError(
                "Kaggle kernel entered a failed/cancelled state; refusing still-image fallback. "
                + last_status.strip()
            )
        elif "COMPLETE" in normalized or "SUCCESS" in normalized:
            last_state = "COMPLETE"
            break
        else:
            print(f"KAGGLE_STATUS_UNRECOGNIZED: {last_status.strip()}", flush=True)

        time.sleep(45)

    else:
        _capture_kaggle_logs("total_timeout")
        raise TimeoutError(
            f"Kaggle total wait exceeded {max_total_wait} minutes; last state={last_state}. "
            + last_status.strip()
        )

    if last_state not in {"COMPLETE", "RUNNING"} and not any(
        token in last_status.upper() for token in ("COMPLETE", "SUCCESS")
    ):
        raise RuntimeError(f"Kaggle kernel did not reach a successful terminal state: {last_status.strip()}")

    _run(["kaggle", "kernels", "output", handle, "-p", str(result_dir), "--force"], timeout=1800, env=env)

    # Kaggle may preserve the /kaggle/working/ltx_scenes directory in its
    # downloaded output. Flatten that one level because the rest of this
    # application expects scene_*.mp4, voice.wav and music.wav in result_dir.
    nested_output = result_dir / "ltx_scenes"
    if nested_output.is_dir():
        for item in nested_output.iterdir():
            destination = result_dir / item.name
            if item.is_file():
                shutil.copy2(item, destination)
            elif item.is_dir():
                shutil.copytree(item, destination, dirs_exist_ok=True)

    manifest_path = result_dir / "manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError("Kaggle completed without a ComfyUI/LTX manifest.")
    clips = sorted(result_dir.glob("scene_*.mp4"))
    if len(clips) < 15:
        raise RuntimeError(f"Only {len(clips)} ComfyUI/LTX clips returned; at least 15 required.")
    voice_path = result_dir / "voice.wav"
    if not voice_path.is_file() or voice_path.stat().st_size < 10_000:
        raise RuntimeError("Kaggle did not return the required F5-TTS voice.wav.")
    returned_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if len(returned_manifest.get("clips", [])) < 15 or not returned_manifest.get("voice", {}).get("duration_seconds"):
        raise RuntimeError("Kaggle output manifest failed the clip/voice completeness gate.")
    print(f"Verified {len(clips)} ComfyUI/LTX video clips and F5-Hindi voice from Kaggle GPU.")
    return clips
