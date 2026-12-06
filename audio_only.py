"""Generate one standalone Hindi narration on Kaggle GPU; no video or music stages."""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

KERNEL_NAME = "got-project-hindi-audio-only"
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
KERNEL_DIR = ROOT / "kaggle-audio-only-kernel"
RESULT_DIR = OUT / "kaggle-audio-result"
NARRATION_TITLE = "बच्चे एहसानमंद हैं, या हम उनके भी ऋणी हैं?"
NARRATION_TEXT = """आज मेरे बेटे का जन्मदिन है। ऐसे दिन अक्सर सुनने को मिलता है—माता-पिता ने बच्चों को पाला, कितने कष्ट उठाए, कितने त्याग किए। लेकिन एक सवाल है: क्या बच्चे ने कभी आवेदन दिया था कि मुझे जन्म दीजिए, फिर मेरे पालन-पोषण का हिसाब मुझसे लीजिएगा? माता-पिता ने बच्चे को जीवन दिया, यह सच है। लेकिन उसी बच्चे ने भी तो उन्हें मुस्कुराने की वजह दी, उनके भीतर ममता-पितृत्व जगाया, घर को नई आवाज़ और नए अर्थ दिए। रातों की नींद माता-पिता ने खोई, तो बच्चे ने भी अपनी पूरी दुनिया उन्हीं दो चेहरों में खोजी। फिर त्याग का हिसाब सिर्फ एक तरफ क्यों? बच्चा कोई कर्ज़ नहीं, जिसे बड़ा होकर ब्याज समेत चुकाना हो। वह कोई निवेश नहीं, जिससे बुढ़ापे में लाभांश माँगा जाए। पालन-पोषण प्रेम है, सौदा नहीं। और जन्मदिन पर असली खुशी यह नहीं कि हमने एक बच्चा बड़ा किया—यह है कि उसके साथ हम भी इंसान के रूप में कुछ बड़े हुए।"""


def run(command: list[str], *, timeout: int = 1800, env=None) -> str:
    result = subprocess.run(
        command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=timeout, env=env,
    )
    print(result.stdout, flush=True)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}")
    return result.stdout


def main() -> None:
    username = os.getenv("KAGGLE_USERNAME", "").strip()
    token = os.getenv("KAGGLE_API_TOKEN", "").strip()
    if not username or not token:
        raise RuntimeError("Missing KAGGLE_USERNAME or KAGGLE_API_TOKEN.")
    reference_path = ROOT / "aavaj.mp3"
    if not reference_path.is_file() or reference_path.stat().st_size < 10_000:
        raise FileNotFoundError("The repository's original aavaj.mp3 reference is missing.")

    adapter_path = ROOT / "f5_tts_adapter.py"
    if not adapter_path.is_file():
        raise FileNotFoundError("f5_tts_adapter.py is missing.")
    print(f"Audio-only topic: {NARRATION_TITLE}", flush=True)

    kernel_code = r'''import base64, json, subprocess, sys, gc
from pathlib import Path

reference_audio = Path("/kaggle/working/aavaj.mp3")
reference_audio.write_bytes(base64.b64decode("__REFERENCE_AUDIO_B64__"))
adapter_source = base64.b64decode("__F5_ADAPTER_B64__").decode("utf-8")
Path("/kaggle/working/f5_tts_adapter.py").write_text(adapter_source, encoding="utf-8")
narration_text = __NARRATION_TEXT__

subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet",
    "f5-tts==1.2.0", "huggingface_hub==0.36.0",
    "soundfile>=0.12.1,<1", "faster-whisper==1.1.0"])

import torch
if not torch.cuda.is_available():
    raise RuntimeError("Kaggle GPU is unavailable; CPU fallback is forbidden.")
gpu = torch.cuda.get_device_properties(0)
print(f"GPU: {gpu.name}, {gpu.total_memory / 1024**3:.1f} GiB", flush=True)
if gpu.total_memory < 10 * 1024**3:
    raise RuntimeError("The selected GPU has insufficient VRAM for F5-Hindi.")

reference_wav = Path("/kaggle/working/aavaj_reference_24k.wav")
subprocess.run(["ffmpeg", "-y", "-i", str(reference_audio), "-t", "15",
    "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(reference_wav)],
    check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

from faster_whisper import WhisperModel
whisper = WhisperModel("base", device="cpu", compute_type="int8")
segments, _ = whisper.transcribe(str(reference_wav), language="hi", beam_size=5, vad_filter=True)
reference_text = " ".join(segment.text.strip() for segment in segments).strip()
if len(reference_text) < 8:
    raise RuntimeError("Could not transcribe the original aavaj.mp3 reference.")
del whisper, segments
gc.collect()

sys.path.insert(0, "/kaggle/working")
from f5_tts_adapter import synthesize_hindi
out = Path("/kaggle/working/audio_only_output")
out.mkdir(parents=True, exist_ok=True)
wav_path = out / "narration.wav"
synthesize_hindi(narration_text, wav_path, reference_wav, reference_text, out / "f5_tts")

mp3_path = out / "bachche_ehsaan_ya_rin.mp3"
subprocess.run(["ffmpeg", "-y", "-i", str(wav_path), "-vn",
    "-codec:a", "libmp3lame", "-b:a", "192k", "-ar", "24000", "-ac", "1",
    "-metadata", "title=बच्चे एहसानमंद हैं, या हम उनके भी ऋणी हैं?",
    "-metadata", "artist=Govind", str(mp3_path)],
    check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

duration = float(subprocess.check_output(["ffprobe", "-v", "error",
    "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
    str(mp3_path)], text=True).strip())
if mp3_path.stat().st_size < 20_000 or duration < 25:
    raise RuntimeError(f"MP3 validation failed: {mp3_path.stat().st_size} bytes, {duration:.1f}s")
manifest = {
    "status": "success",
    "file": mp3_path.name,
    "bytes": mp3_path.stat().st_size,
    "duration_seconds": round(duration, 2),
    "format": "MP3, 192 kbps, mono, 24 kHz",
    "model": "SPRINGLab/F5-Hindi-24KHz",
    "reference": "aavaj.mp3",
    "reference_transcript": reference_text,
    "gpu": gpu.name,
    "music": False,
    "video": False
}
(out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)
'''
    reference_clip = OUT / "aavaj_reference_15s.mp3"
    OUT.mkdir(parents=True, exist_ok=True)
    run([
        "ffmpeg", "-y", "-i", str(reference_path), "-t", "15", "-vn",
        "-ac", "1", "-ar", "24000", "-codec:a", "libmp3lame", "-b:a", "96k",
        str(reference_clip)
    ], timeout=180)
    if not reference_clip.is_file() or reference_clip.stat().st_size < 10_000:
        raise RuntimeError("Could not prepare the 15-second original voice reference clip.")

    kernel_code = kernel_code.replace(
        "__REFERENCE_AUDIO_B64__", base64.b64encode(reference_clip.read_bytes()).decode("ascii")
    )
    kernel_code = kernel_code.replace(
        "__F5_ADAPTER_B64__", base64.b64encode(adapter_path.read_bytes()).decode("ascii")
    )
    kernel_code = kernel_code.replace("__NARRATION_TEXT__", repr(NARRATION_TEXT))

    KERNEL_DIR.mkdir(parents=True, exist_ok=True)
    (KERNEL_DIR / "generate.py").write_text(kernel_code, encoding="utf-8")
    metadata = {
        "id": f"{username}/{KERNEL_NAME}",
        "title": KERNEL_NAME,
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
    (KERNEL_DIR / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    run([sys.executable, "-m", "pip", "install", "--quiet", "--upgrade", "six==1.17.0", "kaggle"], timeout=900)
    env = os.environ.copy()
    env["KAGGLE_USERNAME"] = username
    env["KAGGLE_API_TOKEN"] = token
    handle = f"{username}/{KERNEL_NAME}"
    run(["kaggle", "kernels", "push", "-p", str(KERNEL_DIR)], timeout=900, env=env)

    wait_minutes = max(30, int(os.getenv("KAGGLE_MAX_WAIT_MINUTES", "150")))
    deadline = time.monotonic() + wait_minutes * 60
    last_status = ""
    while time.monotonic() < deadline:
        last_status = run(["kaggle", "kernels", "status", handle], timeout=90, env=env)
        state = last_status.lower()
        if "complete" in state or "success" in state:
            break
        if "error" in state or "failed" in state:
            logs = run(["kaggle", "kernels", "logs", handle], timeout=180, env=env)
            OUT.mkdir(parents=True, exist_ok=True)
            (OUT / "kaggle_audio_failure.log").write_text(logs, encoding="utf-8")
            raise RuntimeError("Kaggle F5-TTS audio generation failed.")
        time.sleep(30)
    else:
        try:
            logs = run(["kaggle", "kernels", "logs", handle], timeout=180, env=env)
            OUT.mkdir(parents=True, exist_ok=True)
            (OUT / "kaggle_audio_timeout.log").write_text(logs, encoding="utf-8")
        except Exception as exc:
            print(f"Could not fetch Kaggle timeout logs: {exc}")
        raise TimeoutError(f"Kaggle audio generation exceeded {wait_minutes} minutes: {last_status.strip()}")

    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    run(["kaggle", "kernels", "output", handle, "-p", str(RESULT_DIR), "--force"], timeout=1800, env=env)
    mp3_source = RESULT_DIR / "bachche_ehsaan_ya_rin.mp3"
    manifest_source = RESULT_DIR / "manifest.json"
    if not mp3_source.is_file() or mp3_source.stat().st_size < 20_000 or not manifest_source.is_file():
        raise RuntimeError("Kaggle completed but did not return a validated MP3 and manifest.")
    manifest = json.loads(manifest_source.read_text(encoding="utf-8"))
    if manifest.get("status") != "success" or manifest.get("model") != "SPRINGLab/F5-Hindi-24KHz":
        raise RuntimeError("Returned audio manifest does not match the requested F5-Hindi model.")
    OUT.mkdir(parents=True, exist_ok=True)
    final_mp3 = OUT / mp3_source.name
    shutil.copy2(mp3_source, final_mp3)
    shutil.copy2(manifest_source, OUT / "audio_manifest.json")
    print(f"READY: {final_mp3} ({final_mp3.stat().st_size} bytes)", flush=True)


if __name__ == "__main__":
    main()
