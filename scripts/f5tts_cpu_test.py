from pathlib import Path
import sys
import subprocess

# Make repository-root modules (including f5_tts_adapter.py) importable when
# this script is launched as `python scripts/f5tts_cpu_test.py`.
ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))
import torch
from faster_whisper import WhisperModel
from PIL import Image, ImageDraw, ImageFont
from f5_tts_adapter import synthesize_hindi

ROOT = Path("output/f5tts-cpu-test")
ROOT.mkdir(parents=True, exist_ok=True)

if torch.cuda.is_available():
    raise RuntimeError("Expected CPU-only PyTorch, but CUDA is available.")

reference = ROOT / "reference.wav"
subprocess.run([
    "ffmpeg", "-y", "-i", "aavaj.mp3", "-t", "15", "-vn",
    "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(reference)
], check=True)

print("Transcribing aavaj.mp3 on CPU...", flush=True)
whisper = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=2)
segments, _ = whisper.transcribe(str(reference), language="hi", beam_size=1, vad_filter=True)
reference_text = " ".join(segment.text.strip() for segment in segments).strip()
del whisper, segments
print("Reference transcript:", reference_text, flush=True)
if len(reference_text) < 8:
    raise RuntimeError("Could not transcribe reference sample; do not guess its transcript.")
# F5-TTS needs actual Hindi words, not a Latin-script phonetic guess.
devanagari_chars = sum("\u0900" <= ch <= "\u097f" for ch in reference_text)
if devanagari_chars < 8:
    raise RuntimeError(
        "Hindi ASR returned too little Devanagari text. Supply a verified Hindi "
        "transcript for the reference clip rather than conditioning F5-TTS on a bad transcript."
    )

narration = "क्या आप जानते हैं? ऑक्टोपस के तीन दिल होते हैं। दो दिल खून को गलफड़ों तक पहुँचाते हैं, जबकि तीसरा पूरे शरीर में खून भेजता है।"
wav = ROOT / "voice.wav"
synthesize_hindi(narration, wav, reference, reference_text, ROOT / "f5-work")
if not wav.exists() or wav.stat().st_size < 10000:
    raise RuntimeError("F5-TTS did not produce valid audio.")

subprocess.run([
    "ffmpeg", "-y", "-i", str(wav), "-codec:a", "libmp3lame",
    "-b:a", "192k", str(ROOT / "voice.mp3")
], check=True)

font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
poster = Image.new("RGB", (480, 854), (18, 32, 55))
draw = ImageDraw.Draw(poster)
draw.text((30, 110), "क्या आप जानते हैं?", font=ImageFont.truetype(font_path, 34), fill="white")
for y, line in zip((290, 370, 450, 530), ("ऑक्टोपस के", "तीन दिल होते हैं।", "दो दिल गलफड़ों तक", "खून पहुँचाते हैं।")):
    draw.text((30, y), line, font=ImageFont.truetype(font_path, 30), fill="#FDE68A")
poster_path = ROOT / "poster.png"
poster.save(poster_path)

video = ROOT / "f5tts-cpu-test.mp4"
subprocess.run([
    "ffmpeg", "-y", "-loop", "1", "-framerate", "24", "-i", str(poster_path),
    "-i", str(wav), "-t", "15", "-vf", "scale=480:854,format=yuv420p",
    "-af", "apad=pad_dur=15", "-c:v", "libx264", "-preset", "veryfast",
    "-crf", "25", "-c:a", "aac", "-b:a", "128k", "-shortest",
    "-movflags", "+faststart", str(video)
], check=True)

print("CPU F5-TTS sample completed:", wav, video, flush=True)
