from pathlib import Path
import json
import os
import subprocess
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

import torch
from sarvamai import SarvamAI
from PIL import Image, ImageDraw
from f5_tts_adapter import synthesize_hindi

ROOT = Path("output/f5tts-cpu-test")
ROOT.mkdir(parents=True, exist_ok=True)

if torch.cuda.is_available():
    raise RuntimeError("Expected CPU-only PyTorch, but CUDA is available.")

reference = ROOT / "reference.wav"
# Use the COMPLETE source recording. Do not trim it to a short preview.
subprocess.run([
    "ffmpeg", "-y", "-i", "aavaj.mp3", "-vn",
    "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(reference)
], check=True)

reference_duration = float(subprocess.check_output([
    "ffprobe", "-v", "error", "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1", str(reference)
], text=True).strip())
print(f"Using FULL reference recording: {reference_duration:.2f} seconds", flush=True)

api_key = os.getenv("SARVAM_API_KEY")
if not api_key:
    raise RuntimeError(
        "SARVAM_API_KEY GitHub Actions secret is missing. Add it in "
        "Settings > Secrets and variables > Actions before running this workflow."
    )

print("Transcribing the COMPLETE reference recording with Sarvam Saaras v4 Batch API...", flush=True)
client = SarvamAI(api_subscription_key=api_key)
job = client.speech_to_text_job.create_job(
    model="saaras:v4",
    mode="transcribe",
    language_code="hi-IN",
    keyterms=["F5-TTS", "Hindi", "YouTube", "voice cloning"],
)
job.upload_files(file_paths=[str(reference)])
job.start()
job.wait_until_complete(poll_interval=5, timeout=1800)
file_results = job.get_file_results()
if not file_results.get("successful"):
    raise RuntimeError(f"Sarvam transcription failed: {file_results.get('failed')}")
transcript_dir = ROOT / "sarvam-transcript"
transcript_dir.mkdir(parents=True, exist_ok=True)
job.download_outputs(output_dir=str(transcript_dir))
transcript_files = sorted(transcript_dir.glob("*.json"))
if not transcript_files:
    raise RuntimeError("Sarvam completed but did not provide a transcript JSON file.")
transcript_data = json.loads(transcript_files[0].read_text(encoding="utf-8"))
reference_text = (transcript_data.get("transcript") or "").strip()
language_code = transcript_data.get("language_code")
print("Sarvam detected language:", language_code, flush=True)
print("Sarvam reference transcript:", reference_text, flush=True)
if len(reference_text) < 40:
    raise RuntimeError("Sarvam transcript is suspiciously short; refusing to condition F5-TTS.")
devanagari_chars = sum("\u0900" <= ch <= "\u097f" for ch in reference_text)
if devanagari_chars < 30:
    raise RuntimeError("Sarvam did not return enough Devanagari Hindi text; refusing unsafe F5-TTS conditioning.")
if language_code and not language_code.lower().startswith("hi"):
    raise RuntimeError(f"Expected Hindi reference audio, but Sarvam detected {language_code}.")
(ROOT / "reference_transcript.txt").write_text(reference_text, encoding="utf-8")

narration = (
    "क्या आप जानते हैं? हमारे सौरमंडल में एक ऐसा ग्रह है, जिसका एक दिन उसके एक साल से भी लंबा होता है। "
    "यह ग्रह है शुक्र। शुक्र को अपनी धुरी पर एक चक्कर पूरा करने में लगभग 243 पृथ्वी-दिन लगते हैं, "
    "जबकि सूर्य की एक परिक्रमा वह लगभग 225 पृथ्वी-दिन में पूरी कर लेता है। "
    "यानी शुक्र पर साल पहले पूरा हो जाता है, दिन बाद में। "
    "और एक दिलचस्प बात, शुक्र अपनी धुरी पर अधिकतर ग्रहों की उलटी दिशा में घूमता है।"
)
wav = ROOT / "voice.wav"
synthesize_hindi(narration, wav, reference, reference_text, ROOT / "f5-work")
if not wav.exists() or wav.stat().st_size < 10000:
    raise RuntimeError("F5-TTS did not produce valid audio.")

def probe_duration(path):
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path)
    ], text=True).strip())

duration = probe_duration(wav)
if duration <= 0:
    raise RuntimeError("Generated narration duration is invalid.")

mp3 = ROOT / "voice.mp3"
subprocess.run([
    "ffmpeg", "-y", "-i", str(wav), "-vn", "-codec:a", "libmp3lame",
    "-b:a", "96k", "-ar", "24000", "-ac", "1", str(mp3)
], check=True)

# Create a clean background only. Devanagari text is rendered by FFmpeg/libass,
# not Pillow's basic text renderer, which can mishandle Indic shaping.
font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
poster = Image.new("RGB", (480, 854), (18, 32, 55))
draw = ImageDraw.Draw(poster)
draw.rectangle((0, 0, 480, 14), fill=(245, 184, 45))
poster_path = ROOT / "poster.png"
poster.save(poster_path)

headline = ROOT / "headline.txt"
headline.write_text("शुक्र ग्रह का दिन उसके साल से लंबा!", encoding="utf-8")

# Keep captions within the actual narration duration; never pad the audio
# to an arbitrary 15 seconds. Sentence text remains the original script.
sentences = [
    "क्या आप जानते हैं? हमारे सौरमंडल में एक ऐसा ग्रह है,",
    "जिसका एक दिन उसके एक साल से भी लंबा होता है।",
    "यह ग्रह है शुक्र। इसे अपनी धुरी पर घूमने में लगभग 243 पृथ्वी-दिन लगते हैं,",
    "जबकि सूर्य की परिक्रमा यह लगभग 225 पृथ्वी-दिन में पूरी करता है।",
    "यानी शुक्र पर साल पहले पूरा हो जाता है, दिन बाद में।",
    "शुक्र अपनी धुरी पर अधिकतर ग्रहों की उलटी दिशा में घूमता है।",
]
weights = [len(s.replace(" ", "")) for s in sentences]
total = sum(weights)
cursor = 0.0
srt = []
for i, (sentence, weight) in enumerate(zip(sentences, weights), start=1):
    end = duration if i == len(sentences) else cursor + duration * weight / total
    def stamp(value):
        ms = max(0, round(value * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        sec, ms = divmod(ms, 1000)
        return f"{h:02}:{m:02}:{sec:02},{ms:03}"
    srt.append(f"{i}\n{stamp(cursor)} --> {stamp(end)}\n{sentence}\n")
    cursor = end
captions = ROOT / "captions.srt"
captions.write_text("\n".join(srt), encoding="utf-8")

video = ROOT / "f5tts-cpu-test.mp4"
subprocess.run([
    "ffmpeg", "-y", "-loop", "1", "-framerate", "24", "-i", str(poster_path),
    "-i", str(wav),
    "-vf",
    f"drawtext=fontfile={font_path}:textfile={headline}:fontcolor=white:fontsize=36:"
    "text_shaping=1:box=1:boxcolor=black@0.45:boxborderw=18:"
    "x=(w-text_w)/2:y=100,"
    f"subtitles={captions}:fontsdir=/usr/share/fonts/truetype/noto:"
    "force_style='FontName=Noto Sans Devanagari,FontSize=16,Outline=2,Shadow=1,Alignment=2,MarginV=90',"
    "scale=480:854:flags=lanczos,format=yuv420p",
    "-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "medium",
    "-crf", "27", "-c:a", "aac", "-b:a", "96k", "-shortest",
    "-movflags", "+faststart", str(video)
], check=True)

video_duration = probe_duration(video)
if abs(video_duration - duration) > 0.35:
    raise RuntimeError(f"Audio/video duration mismatch: audio={duration:.2f}s, video={video_duration:.2f}s.")
if video.stat().st_size > 12_000_000:
    raise RuntimeError(f"MP4 unexpectedly large: {video.stat().st_size} bytes.")

manifest = {
    "status": "success",
    "reference_audio_duration_seconds": round(reference_duration, 2),
    "reference_audio_used_in_full": True,
    "audio_duration_seconds": round(duration, 2),
    "video_duration_seconds": round(video_duration, 2),
    "video_bytes": video.stat().st_size,
    "audio_bytes": mp3.stat().st_size,
    "voice_speed": 0.88,
    "topic": "Venus: a day is longer than its year",
    "captions": "script text, timed to narration duration",
    "video": "480x854 H.264 CRF27, AAC 96 kbps",
}
(ROOT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)
print("CPU F5-TTS sample completed:", wav, video, flush=True)
