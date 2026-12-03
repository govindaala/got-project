import json
import os
import random
import subprocess
import hashlib
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import requests
from PIL import Image, ImageDraw, ImageFont
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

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
    facts = json.loads((ROOT / "facts.json").read_text(encoding="utf-8"))
    day = datetime.now().strftime("%Y-%m-%d")
    index = int(hashlib.sha256(day.encode()).hexdigest(), 16) % len(facts)
    return facts[index]

def generate_image(fact):
    image_path = OUT / "ai_scene.jpg"
    api_key = os.getenv("POLLINATIONS_API_KEY", "").strip()

    # Use the AI image service when a key is configured. If it is not configured
    # or the provider is temporarily unavailable, create a local illustrated
    # background so the daily pipeline can still render without another secret.
    if api_key:
        try:
            prompt = quote(fact["visual_prompt"], safe="")
            url = f"https://gen.pollinations.ai/image/{prompt}?model=black-forest-labs/flux.1-schnell&width=1080&height=1920&seed={datetime.now().strftime('%Y%m%d')}"
            response = requests.get(url, headers={"Authorization": f"Bearer {api_key}"}, timeout=180)
            response.raise_for_status()
            image_path.write_bytes(response.content)
            image = Image.open(image_path).convert("RGB").resize((1080, 1920))
            print("Visual: Pollinations AI image")
        except Exception as exc:
            print(f"AI image unavailable; using local artwork: {exc}")
            image = None
    else:
        image = None

    if image is None:
        # Deterministic abstract science/documentary artwork, generated locally.
        import math
        seed = int(hashlib.sha256(fact["topic"].encode("utf-8")).hexdigest()[:8], 16)
        top = (8 + seed % 22, 20 + (seed >> 5) % 35, 55 + (seed >> 9) % 70)
        bottom = (4, 8, 25)
        image = Image.new("RGB", (1080, 1920))
        pixels = image.load()
        for y in range(1920):
            t = y / 1919
            c = tuple(int(top[i] * (1-t) + bottom[i] * t) for i in range(3))
            for x in range(1080):
                glow = max(0, 1 - math.sqrt(((x-540)/700)**2 + ((y-820)/1000)**2))
                pixels[x, y] = tuple(min(255, int(c[i] + glow * (18 if i == 2 else 8))) for i in range(3))
        art = ImageDraw.Draw(image, "RGBA")
        for i in range(18):
            x = (seed * (i + 13) * 37) % 1080
            y = (seed * (i + 7) * 53) % 1920
            r = 20 + ((seed >> (i % 16)) % 110)
            art.ellipse((x-r, y-r, x+r, y+r), outline=(100, 190, 255, 55), width=3)
        art.arc((130, 520, 950, 1340), 190, 350, fill=(120, 205, 255, 120), width=8)
        print("Visual: locally generated science artwork (no image API key)")
    draw = ImageDraw.Draw(image, "RGBA")
    draw.rectangle((0, 0, 1080, 420), fill=(0, 0, 0, 150))
    font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    if not Path(font_path).exists():
        font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
    font = ImageFont.truetype(font_path, 66)
    words = fact["headline"].split()
    lines, line = [], ""
    for word in words:
        candidate = (line + " " + word).strip()
        if draw.textbbox((0, 0), candidate, font=font)[2] > 940 and line:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    y = 95
    for line in lines[:3]:
        draw.text((70, y), line, font=font, fill="white", stroke_width=3, stroke_fill=(0,0,0,220))
        y += 95
    image.save(POSTER, quality=94)

def make_voice(fact):
    model = MODEL_DIR / "hi_IN-pratham-medium.onnx"
    config = MODEL_DIR / "hi_IN-pratham-medium.onnx.json"
    base = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/hi/hi_IN/pratham/medium/"
    for path, name in [(model, "hi_IN-pratham-medium.onnx"), (config, "hi_IN-pratham-medium.onnx.json")]:
        if not path.exists():
            response = requests.get(base + name, timeout=180)
            response.raise_for_status()
            path.write_bytes(response.content)
    subprocess.run(
        ["python", "-m", "piper", "--model", str(model), "--config", str(config), "--output_file", str(AUDIO)],
        input=fact["script"], text=True, check=True
    )

def render_video():
    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-i", str(POSTER), "-i", str(AUDIO),
        "-vf", "scale=1080:1920,zoompan=z='min(zoom+0.0007,1.10)':d=500:s=1080x1920:fps=25,format=yuv420p",
        "-af", "apad,atrim=0:20, loudnorm=I=-16:TP=-1.5:LRA=11",
        "-t", "20", "-r", "25", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "23", "-c:a", "aac", "-b:a", "128k", "-shortest", str(VIDEO)
    ], check=True)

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
    body = {
        "snippet": {
            "title": fact["headline"][:95] + " #Shorts",
            "description": f'{fact["script"]}\n\nस्रोत: {fact["source"]}\n\n#Shorts #HindiFacts #AmazingFacts',
            "categoryId": "27",
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi"
        },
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
    generate_image(fact)
    make_voice(fact)
    render_video()
    upload(fact)

if __name__ == "__main__":
    main()
