"""Generate script-driven still images on Kaggle GPU for a 30/60 FPS image-sequence video."""
from __future__ import annotations
import json, os, subprocess, sys, time
from pathlib import Path

KERNEL = "got-project-image-sequence-generator"

def _run(cmd, *, env=None, timeout=1800):
    p = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       env=env, timeout=timeout)
    print(p.stdout)
    if p.returncode:
        raise RuntimeError(f"Command failed ({p.returncode}): {' '.join(cmd)}")
    return p.stdout

def _prompts(fact: dict, count: int = 20) -> list[str]:
    scenes = fact.get("visual_scenes") or [fact.get("topic", "Indian public life documentary")]
    # Use scene-specific prompts, not generic unrelated stock prompts.
    angles = [
        "wide establishing composition, environmental context",
        "medium documentary composition, human-scale details",
        "tight editorial close-up, tactile details",
        "low-angle cinematic composition, natural perspective",
        "overhead or aerial composition, clear visual geography",
    ]
    style = ("photorealistic high-end Indian documentary photography, vertical portrait 9:16, "
             "natural skin and material textures, coherent neutral cinematic color grade, "
             "realistic light, crisp focus, detailed foreground and background, "
             "no text, no watermark, no logos, no fabricated recognizable public figures")
    result = []
    for i in range(count):
        scene = scenes[i % len(scenes)]
        angle = angles[(i // max(1, len(scenes))) % len(angles)]
        result.append(f"{scene}. {angle}. {style}.")
    return result

def generate_image_scenes(fact: dict, output_dir: str | Path) -> list[Path]:
    username = os.getenv("KAGGLE_USERNAME", "").strip()
    token = os.getenv("KAGGLE_API_TOKEN", "").strip()
    if not username or not token:
        raise RuntimeError("Image sequence generation requires KAGGLE_USERNAME and KAGGLE_KEY1 secrets.")
    root = Path(__file__).resolve().parent
    kernel_dir = root / "kaggle-image-sequence-kernel"
    result_dir = Path(output_dir)
    kernel_dir.mkdir(parents=True, exist_ok=True)
    result_dir.mkdir(parents=True, exist_ok=True)
    prompts = _prompts(fact, count=int(os.getenv("IMAGE_SCENE_COUNT", "20")))
    payload = json.dumps(json.dumps(prompts, ensure_ascii=False))
    code = r'''import json, subprocess, sys
from pathlib import Path
subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet",
                       "diffusers==0.35.1", "transformers==4.57.6",
                       "accelerate==1.2.1", "safetensors", "sentencepiece",
                       "huggingface_hub<1.0", "pillow<13"])
import torch
from diffusers import AutoPipelineForText2Image
from PIL import Image
assert torch.cuda.is_available(), "Kaggle GPU unavailable; CPU diffusion is disabled."
props = torch.cuda.get_device_properties(0)
print(f"IMAGE GPU: {props.name}; VRAM={props.total_memory/1024**3:.1f} GiB")
prompts = json.loads(__PROMPTS__)
pipe = AutoPipelineForText2Image.from_pretrained(
    "stabilityai/sdxl-turbo", torch_dtype=torch.float16, variant="fp16",
    use_safetensors=True
)
if hasattr(pipe, "enable_model_cpu_offload"):
    pipe.enable_model_cpu_offload()
else:
    pipe.to("cuda")
if hasattr(pipe, "enable_vae_slicing"):
    pipe.enable_vae_slicing()
out = Path("/kaggle/working/images")
out.mkdir(parents=True, exist_ok=True)
manifest = []
for i, prompt in enumerate(prompts, 1):
    print(f"GENERATING STILL {i}/{len(prompts)}")
    with torch.inference_mode():
        image = pipe(prompt=prompt, num_inference_steps=4,
                     guidance_scale=0.0, height=1344, width=768).images[0]
    target = out / f"image_{i:03d}.jpg"
    image.save(target, "JPEG", quality=94, optimize=True)
    if target.stat().st_size < 15000:
        raise RuntimeError(f"Generated image {i} is unexpectedly small.")
    manifest.append({"file": target.name, "prompt": prompt,
                     "width": image.width, "height": image.height,
                     "bytes": target.stat().st_size})
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    del image
    import gc
    gc.collect()
    torch.cuda.empty_cache()
    try:
        import psutil
        print(f"HOST RAM RSS: {psutil.Process().memory_info().rss/1024**3:.2f} GiB; "
              f"GPU allocated: {torch.cuda.memory_allocated()/1024**3:.2f} GiB")
    except Exception:
        pass
print("IMAGE_SEQUENCE_COMPLETE", len(manifest))
'''
    code = code.replace("__PROMPTS__", payload)
    (kernel_dir / "generate.py").write_text(code, encoding="utf-8")
    metadata = {
        "id": f"{username}/{KERNEL}", "title": KERNEL, "code_file": "generate.py",
        "language": "python", "kernel_type": "script", "is_private": True,
        "enable_gpu": True, "machine_shape": os.getenv("KAGGLE_ACCELERATOR", "NvidiaL4"),
        "enable_internet": True, "dataset_sources": [], "competition_sources": [],
        "kernel_sources": [], "model_sources": []
    }
    (kernel_dir / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    _run([sys.executable, "-m", "pip", "install", "--quiet", "--upgrade", "six==1.17.0", "kaggle"], timeout=900)
    env = os.environ.copy()
    env["KAGGLE_USERNAME"], env["KAGGLE_API_TOKEN"] = username, token
    handle = f"{username}/{KERNEL}"
    _run(["kaggle", "kernels", "push", "-p", str(kernel_dir)], env=env, timeout=900)
    deadline = time.monotonic() + 150 * 60
    last = ""
    while time.monotonic() < deadline:
        last = _run(["kaggle", "kernels", "status", handle], env=env, timeout=90)
        state = last.lower()
        if "complete" in state or "success" in state:
            break
        if "error" in state or "failed" in state:
            _run(["kaggle", "kernels", "logs", handle], env=env, timeout=180)
            raise RuntimeError("Kaggle still-image generation failed.")
        time.sleep(30)
    else:
        raise TimeoutError("Kaggle image-generation job did not finish in 150 minutes: " + last.strip())
    _run(["kaggle", "kernels", "output", handle, "-p", str(result_dir), "--force"], env=env, timeout=1800)
    images = sorted(result_dir.rglob("image_*.jpg"))
    manifests = list(result_dir.rglob("manifest.json"))
    manifest = manifests[0] if manifests else None
    if manifest is None or len(images) != len(prompts):
        raise RuntimeError(f"Expected {len(prompts)} generated images and manifest; received {len(images)}.")
    print(f"Verified {len(images)} generated still images.")
    return images
