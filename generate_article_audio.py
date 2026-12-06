from pathlib import Path
import subprocess
from faster_whisper import WhisperModel
from f5_tts_adapter import synthesize_hindi

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)
REFERENCE = ROOT / "aavaj.mp3"
ARTICLE = ROOT / "audio_request" / "parents_are_not_a_debt.txt"
WAV = OUT / "parents_are_not_a_debt.wav"
MP3 = OUT / "parents_are_not_a_debt.mp3"

if not REFERENCE.is_file():
    raise FileNotFoundError("The user's aavaj.mp3 reference recording is missing.")
text = ARTICLE.read_text(encoding="utf-8").strip()
print("Transcribing the supplied voice reference in Hindi...")
whisper = WhisperModel("small", device="cpu", compute_type="int8")
segments, info = whisper.transcribe(str(REFERENCE), language="hi", beam_size=5, vad_filter=True)
reference_text = " ".join(s.text.strip() for s in segments).strip()
if len(reference_text) < 20:
    raise RuntimeError("Could not obtain a reliable transcript of aavaj.mp3; refusing to use another voice.")
print(f"Reference transcript ready ({len(reference_text)} characters).")
synthesize_hindi(text, WAV, REFERENCE, reference_text, OUT / "f5_work")
subprocess.run([
    "ffmpeg", "-y", "-i", str(WAV), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
    "-codec:a", "libmp3lame", "-b:a", "192k", str(MP3)
], check=True)
for path in (WAV, MP3):
    if not path.is_file() or path.stat().st_size < 20_000:
        raise RuntimeError(f"Audio validation failed: {path}")
print(f"READY: {MP3} ({MP3.stat().st_size} bytes)")
