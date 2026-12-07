import json
import os
import subprocess
import hashlib
import shutil
from datetime import datetime
from pathlib import Path

import requests
from seo_engine import build_youtube_metadata
from PIL import Image, ImageDraw, ImageFont
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from documentary_video import render_documentary
from comfyui_ltx_gpu import generate_comfyui_ltx_scenes
from presenter_engine import render_talking_presenter
from hardware import ffmpeg_encoder_args, ffmpeg_video_encoder, log_hardware_plan

ROOT = Path(__file__).parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)
VIDEO = OUT / "daily-facts-short.mp4"
AUDIO = OUT / "voice.wav"
POSTER = OUT / "poster.jpg"
MODEL_DIR = OUT / "voice"
MODEL_DIR.mkdir(exist_ok=True)

def require_env(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing GitHub Secret: {name}")
    return value


def choose_fact():
    """Select one editorial script from scripts.md.

    CONTENT_PRESET may name a script explicitly. Empty/auto and legacy
    daily_news/daily_fact values select a deterministic daily rotation.
    """
    import ast
    import re

    scripts_path = ROOT / "scripts.md"
    if not scripts_path.is_file():
        raise RuntimeError("Missing scripts.md; editorial content must live outside main.py.")
    content = scripts_path.read_text(encoding="utf-8")
    blocks = re.findall(
        r"^## ([^\n]+)\s+```python\s+([\s\S]*?)^```\s*$",
        content,
        flags=re.MULTILINE,
    )
    scripts = {}
    for name, code in blocks:
        try:
            item = ast.literal_eval(code.strip())
        except (SyntaxError, ValueError) as exc:
            raise RuntimeError(f"Invalid Python-dictionary block for script '{name.strip()}' in scripts.md") from exc
        if not isinstance(item, dict) or not item.get("script") or not item.get("visual_scenes"):
            raise RuntimeError(f"Script '{name.strip()}' must contain script and visual_scenes.")
        scripts[name.strip()] = item

    if not scripts:
        raise RuntimeError("No valid script entries found in scripts.md.")
    requested = os.getenv("CONTENT_PRESET", "").strip()
    if requested and requested not in {"auto", "daily_news", "daily_fact"}:
        if requested not in scripts:
            raise RuntimeError(
                f"CONTENT_PRESET '{requested}' not found. Available scripts: {', '.join(sorted(scripts))}"
            )
        print(f"Selected script preset: {requested}")
        return scripts[requested]

    # Stable date-based rotation: same script for repeated retries on the same day.
    names = sorted(scripts)
    day = datetime.now().strftime("%Y-%m-%d")
    index = int(hashlib.sha256(day.encode()).hexdigest(), 16) % len(names)
    selected = names[index]
    print(f"Automatic daily script selection: {selected} ({index + 1}/{len(names)})")
    return scripts[selected]


def make_voice(fact):
    """Use the F5-Hindi WAV generated on Kaggle; no alternate voice is allowed."""
    kaggle_voice = OUT / "ai_scenes" / "voice.wav"
    if not kaggle_voice.is_file() or kaggle_voice.stat().st_size < 10_000:
        raise RuntimeError("Kaggle did not return the required F5-TTS voice.wav; refusing a different voice.")
    shutil.copy2(kaggle_voice, AUDIO)
    print(f"Using Kaggle GPU F5-TTS narration: {AUDIO} ({AUDIO.stat().st_size} bytes)")


def render_video(fact):
    log_hardware_plan()
    silent = OUT / "cartoon_silent.mp4"
    narration = AUDIO
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(AUDIO)
    ], capture_output=True, text=True, check=True)
    audio_duration = float(probe.stdout.strip())
    if audio_duration <= 0:
        raise RuntimeError("Generated narration is empty; refusing to render.")
    # Duration is content-driven: the complete F5-TTS narration determines
    # the video length. Do not stretch, truncate, or enforce a fixed minimum.
    print(f"Content-driven target duration: {audio_duration:.1f}s from the generated script narration.")
    presenter_video = None
    if os.getenv("PRESENTER_ENABLED", "false").lower() == "true":
        presenter_video = render_talking_presenter(
            narration, OUT / "presenter", os.getenv("PRESENTER_IMAGE")
        )
    documentary = render_documentary(fact, narration, silent, OUT)
    if presenter_video:
        composite = OUT / "presenter_composite.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-i", str(silent), "-i", str(presenter_video),
            "-filter_complex",
            "[1:v]scale=400:-2,setsar=1[anchor];"
            "[0:v][anchor]overlay=x=W-w-36:y=H-h-230:shortest=1[v]",
            "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-pix_fmt", "yuv420p", str(composite)
        ], check=True)
        silent = composite
    print(
        f"Documentary render ready: {documentary['duration']:.1f}s, "
        f"{documentary.get('video_scenes', 0)} AI motion scenes, "
        f"{documentary['assets']} still assets, captions: {documentary['captions']}"
    )
    final_probe = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(narration)
    ], capture_output=True, text=True, check=True)
    final_duration = float(final_probe.stdout.strip())
    if final_duration <= 0:
        raise RuntimeError("Narration duration is invalid; refusing to publish.")
    print(f"Final narration duration: {final_duration:.1f}s; duration is determined by script content.")
    music = OUT / "ai_scenes" / "music.wav"
    has_music = music.is_file() and music.stat().st_size > 100_000

    def build_encode_command(force_cpu=False):
        command = ["ffmpeg", "-y", "-i", str(silent), "-i", str(narration)]
        if has_music:
            # MusicGen output is looped to narration length and mixed quietly under speech.
            command += ["-stream_loop", "-1", "-i", str(music)]
            audio_map = [
                "-filter_complex",
                "[2:a]volume=0.10[bg];[1:a][bg]amix=inputs=2:duration=first:dropout_transition=2,loudnorm=I=-16:TP=-1.5:LRA=11[a]",
                "-map", "0:v:0", "-map", "[a]"
            ]
        else:
            audio_map = ["-map", "0:v:0", "-map", "1:a:0", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
        command += [
            "-vf", f"subtitles={OUT / 'captions.srt'}:fontsdir=/usr/share/fonts/truetype/noto:force_style='FontName=Noto Sans Devanagari,FontSize=15,Outline=2,Shadow=1,Alignment=2,MarginV=76',drawtext=fontfile=/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf:textfile={OUT / 'headline.txt'}:fontcolor=white:fontsize=27:box=1:boxcolor=black@0.55:boxborderw=18:x=(w-text_w)/2:y=70,fps=24,scale=480:854:flags=lanczos,format=yuv420p",
            *audio_map,
            *ffmpeg_encoder_args(force_cpu=force_cpu),
            "-c:a", "aac", "-b:a", "128k", "-shortest",
            "-movflags", "+faststart", str(VIDEO)
        ]
        return command

    # Never let a previous run's MP4 masquerade as the current render.
    VIDEO.unlink(missing_ok=True)
    encode_command = build_encode_command()
    try:
        subprocess.run(encode_command, check=True)
    except subprocess.CalledProcessError:
        if ffmpeg_video_encoder() == "libx264":
            raise
        print("GPU video encoding failed; retrying the same render with CPU/libx264.")
        subprocess.run(build_encode_command(force_cpu=True), check=True)
    if not VIDEO.is_file() or VIDEO.stat().st_size < 100_000:
        raise RuntimeError("Final MP4 is missing or unexpectedly small; refusing to publish.")
    probe = subprocess.run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,width,height",
        "-of", "json", str(VIDEO)
    ], capture_output=True, text=True, check=True)
    media = json.loads(probe.stdout)
    streams = media.get("streams", [])
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not video_streams or not audio_streams:
        raise RuntimeError("Final MP4 must contain both video and narration audio.")
    video_stream = video_streams[0]
    if (video_stream.get("width"), video_stream.get("height")) != (480, 854):
        raise RuntimeError(
            f"Final MP4 resolution is {video_stream.get('width')}x{video_stream.get('height')}; expected 480x854."
        )
    rendered_duration = float(media.get("format", {}).get("duration", 0))
    if rendered_duration <= 0 or abs(rendered_duration - final_duration) > 2.0:
        raise RuntimeError(
            f"Audio/video duration mismatch: rendered {rendered_duration:.2f}s, narration {final_duration:.2f}s."
        )
    print(
        f"FINAL QA PASSED: {VIDEO.stat().st_size} bytes, 480x854, "
        f"{rendered_duration:.1f}s, video+audio streams verified."
    )
    print(f"Finished: content-driven {final_duration:.1f}s documentary video with Hindi narration and burned-in captions.")

def youtube_client():
    # OAuth Playground returns access_token; google-auth expects token.
    client_info = json.loads(require_env("YT_CLIENT_SECRETS_JSON"))
    token_raw = require_env("YT_TOKEN_JSON").strip()

    if "web" in client_info:
        client_info = client_info["web"]
    elif "installed" in client_info:
        client_info = client_info["installed"]

    # Accept either the full OAuth Playground token JSON or just the refresh token.
    try:
        token_info = json.loads(token_raw)
    except json.JSONDecodeError:
        token_info = {}

    if isinstance(token_info, dict):
        access_token = token_info.get("token") or token_info.get("access_token")
        refresh_token = token_info.get("refresh_token")
    else:
        access_token = None
        refresh_token = None

    if not refresh_token and token_raw and not token_raw.startswith("{"):
        refresh_token = token_raw

    if not refresh_token:
        raise RuntimeError("YT_TOKEN_JSON must contain a refresh_token or be the raw refresh token.")

    token_uri = token_info.get("token_uri") or client_info.get("token_uri") or "https://oauth2.googleapis.com/token"
    client_id = token_info.get("client_id") or client_info.get("client_id")
    client_secret = token_info.get("client_secret") or client_info.get("client_secret")
    scopes = token_info.get("scopes") or ["https://www.googleapis.com/auth/youtube.upload"]

    creds = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri=token_uri,
        client_id=client_id,
        client_secret=client_secret,
        scopes=scopes,
    )
    # Refresh on each scheduled run so the short-lived Playground access token
    # never blocks a daily upload.
    creds.refresh(Request())
    if not creds.valid:
        raise RuntimeError("YouTube OAuth token invalid; regenerate YT_TOKEN_JSON.")
    return build("youtube", "v3", credentials=creds)

def upload(fact):
    youtube = youtube_client()
    today = datetime.now().strftime("%Y-%m-%d")
    credits_file = OUT / "ASSET_ATTRIBUTION.txt"
    asset_credits = (
        "\n\nVisual asset credits:\n" + credits_file.read_text(encoding="utf-8")
        if credits_file.exists() else ""
    )
    optimized_snippet = build_youtube_metadata(fact, asset_credits)
    body = {
        "snippet": optimized_snippet,
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
    }
    media = MediaFileUpload(str(VIDEO), mimetype="video/mp4", chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Upload progress: {int(status.progress() * 100)}%")
    print("Published:", "https://www.youtube.com/watch?v=" + response["id"])

def main():
    if os.getenv("CHECK_CONNECTION_ONLY", "").lower() == "true":
        youtube_client()
        print("YouTube OAuth connection check passed. No video was generated or uploaded.")
        return

    fact = choose_fact()
    print("Today's topic:", fact["topic"])
    if os.getenv("CINEMATIC_GPU", "").lower() == "true":
        print("Stage 1/3: generating 3-4 second scenes with ComfyUI + LTX-Video on Kaggle GPU.")
        generate_comfyui_ltx_scenes(fact, OUT / "ai_scenes")
    print("Stage 3/3: generating Hindi narration with the required F5-TTS voice reference.")
    make_voice(fact)
    render_video(fact)
    if os.getenv("PREVIEW_ONLY", "").lower() == "true":
        print(f"PREVIEW READY: {VIDEO}")
        print("Upload skipped. Inspect the output artifact before choosing publish.")
        return
    upload(fact)

if __name__ == "__main__":
    main()

# One-time publication trigger for the constitutional-review explainer Short.

# One-time publication trigger for corrected constitutional-review Short.
