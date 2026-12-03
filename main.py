import base64
import json
import os
import random
import re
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


def get_nvidia_api_key():
    """
    Accept either a raw NVIDIA API key or the complete JSON file downloaded
    from NVIDIA Build. Extract the nvapi-... value without logging the secret.
    """
    raw = require_env("NVIDIA_API_KEY").strip()

    matches = re.findall(r"nvapi-[A-Za-z0-9_-]+", raw)
    if not matches:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                "NVIDIA_API_KEY must contain either the raw nvapi-... key "
                "or the complete NVIDIA downloaded JSON file."
            ) from exc

        def collect(value):
            found = []
            if isinstance(value, dict):
                for nested in value.values():
                    found.extend(collect(nested))
            elif isinstance(value, list):
                for nested in value:
                    found.extend(collect(nested))
            elif isinstance(value, str):
                found.extend(re.findall(r"nvapi-[A-Za-z0-9_-]+", value))
            return found

        matches = collect(data)

    # De-duplicate in case the same credential appears in more than one field.
    matches = list(dict.fromkeys(matches))
    if len(matches) != 1:
        raise RuntimeError(
            "Could not identify exactly one NVIDIA nvapi-... credential "
            "inside NVIDIA_API_KEY. Check that the GitHub Secret contains "
            "the downloaded NVIDIA JSON file or one raw API key."
        )
    return matches[0]

def choose_fact():
    preset = os.getenv("CONTENT_PRESET", "").strip()
    if preset == "delimitation_sc_review_2026":
        return {
            "topic": "परिसीमन विधेयक: सुप्रीम कोर्ट में चुनौती के रास्ते",
            "script": "परिसीमन के तीनों विधेयक लोकसभा और राज्यसभा से पारित हो चुके हैं। लेकिन संविधान संशोधन को कानून बनने से पहले कम-से-कम चौदह राज्यों की मंजूरी और राष्ट्रपति की सहमति चाहिए। इसके बाद चुनौती के दो मुख्य आधार हो सकते हैं। पहला, संविधान संशोधन की वैधता—क्या यह संघीय ढांचे या संविधान के मूल ढांचे को नुकसान पहुंचाता है? दूसरा, लागू करने में अधिकार क्षेत्र से बाहर जाना, दुर्भावना या स्पष्ट मनमानी। अनुच्छेद 32 और 226 के तहत संवैधानिक अदालतों का दरवाजा खटखटाया जा सकता है। 2024 में सुप्रीम कोर्ट ने परिसीमन आदेशों पर सीमित न्यायिक समीक्षा की गुंजाइश मानी थी। लेकिन चुनौती अपने-आप बिल रद्द नहीं कराती।",
            "headline": "परिसीमन: सुप्रीम कोर्ट में चुनौती कैसे?",
            "source": "https://prsindia.org/billtrack/the-constitution-132nd-amendment-bill-2026 | https://indianexpress.com/article/opinion/columns/can-courts-offer-challenge-delimitation-states-lok-sabha-seats-10988142/lite/ | https://theindianlaw.in/judgments/2024_INSC_579",
            "visual_scenes": [
                "Vertical 9:16 cinematic documentary shot of India's Supreme Court building in New Delhi, slow smooth camera push-in, realistic stone architecture, dignified legal documentary lighting, no readable text, no logos",
                "Vertical 9:16 cinematic 3D visualization of Indian Constitution book on a dark wooden judicial desk, balanced scales of justice in background, camera glides slowly, realistic paper and brass details, no readable text, no logos",
                "Vertical 9:16 cinematic documentary scene of a constitutional courtroom with judges seen only from behind as non-identifiable silhouettes, lawyers presenting arguments, slow lateral camera movement, respectful neutral tone, no recognizable people, no readable text"
            ]
        }
    if preset == "delimitation_2026":
        return {
            "topic": "परिसीमन और महिला आरक्षण विधेयक 2026",
            "script": "परिसीमन से जुड़े तीन विधेयक संसद के दोनों सदनों से पारित हो गए। लोकसभा में संविधान संशोधन विधेयक के पक्ष में 363 और विरोध में 166 वोट पड़े। राज्यसभा में यह 177 के मुकाबले 65 मतों से पारित हुआ। प्रस्ताव के अनुसार पहली परिसीमन प्रक्रिया में लोकसभा और हर राज्य विधानसभा की सीटें 50 प्रतिशत बढ़ेंगी; लोकसभा की अधिकतम क्षमता 850 होगी। राज्यों के बीच मौजूदा सीट-अनुपात 2051 तक सुरक्षित रखने का प्रस्ताव है। साथ ही महिलाओं के लिए 33 प्रतिशत आरक्षण लागू करने का रास्ता खुलेगा। राष्ट्रपति की मंजूरी और अधिसूचना के बाद ही प्रावधान लागू होंगे।",
            "headline": "परिसीमन बिल: संसद में क्या बदला?",
            "source": "https://prsindia.org/billtrack/the-constitution-132nd-amendment-bill-2026 | https://www.jansatta.com/national/pm-modi-said-on-three-bills-are-passed-by-parliament-day-will-always-be-remembered-delimitation-bill-loksabha-rajyasabha/4808852/",
            "visual_scenes": [
                "Vertical 9:16 cinematic documentary establishing shot of the Parliament of India in New Delhi at golden hour, Indian national flag moving gently, slow smooth camera push-in, realistic architectural details, dignified neutral news documentary style, no readable text, no logos, no political party symbols",
                "Vertical 9:16 cinematic interior view of a grand Indian parliamentary chamber with rows of elected representatives seen as generic non-identifiable silhouettes, wide sweeping camera movement, warm dramatic institutional lighting, realistic documentary cinematography, no recognizable politicians, no readable text",
                "Vertical 9:16 cinematic 3D educational visualization of an illuminated map of India with state boundaries and parliamentary seat markers expanding uniformly, then a diverse group of women representatives entering a modern legislative chamber, polished realistic 3D documentary animation, smooth camera movement, no labels, no numbers, no text"
            ]
        }
    facts = json.loads((ROOT / "facts.json").read_text(encoding="utf-8"))
    day = datetime.now().strftime("%Y-%m-%d")
    index = int(hashlib.sha256(day.encode()).hexdigest(), 16) % len(facts)
    return facts[index]


def generate_cosmos_video(fact):
    api_key = get_nvidia_api_key()
    endpoint = "https://ai.api.nvidia.com/v1/cosmos/nvidia/cosmos3-nano"
    clips = []
    scenes = fact.get("visual_scenes", [])
    if not scenes:
        scenes = [fact["visual_prompt"]] * 3

    for index, prompt in enumerate(scenes[:3], start=1):
        print(f"Generating NVIDIA Cosmos motion scene {index}/3...")
        payload = {
            "model_mode": "text2video",
            "prompt": prompt,
            "negative_prompt": "blurry, low quality, flicker, warped architecture, distorted people, extra limbs, unreadable text, watermark, logos, political party symbols",
            "resolution": "480_9_16",
            "num_frames": 240,
            "fps": 24,
            "num_inference_steps": 35,
            "guidance_scale": 4
        }
        response = requests.post(
            endpoint,
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            json=payload,
            timeout=900
        )
        response.raise_for_status()
        result = response.json()
        encoded = result.get("b64_video")
        if not encoded:
            raise RuntimeError(f"NVIDIA Cosmos returned no video for scene {index}: {list(result.keys())}")
        clip_path = OUT / f"cosmos_scene_{index}.mp4"
        clip_path.write_bytes(base64.b64decode(encoded, validate=True))
        clips.append(clip_path)

    concat_file = OUT / "cosmos_concat.txt"
    concat_file.write_text("".join(f"file '{p.name}'\n" for p in clips), encoding="utf-8")
    raw_video = OUT / "cosmos_raw.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-c", "copy", str(raw_video)
    ], check=True)
    print("Visual: three real AI-generated NVIDIA Cosmos motion clips")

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
    if (OUT / "cosmos_raw.mp4").exists():
        captions = OUT / "captions.srt"
        if os.getenv("CONTENT_PRESET", "").strip() == "delimitation_sc_review_2026":
            caption_lines = [
                "तीनों विधेयक दोनों सदनों से पारित",
                "संशोधन: 14 राज्यों की मंजूरी और राष्ट्रपति की सहमति",
                "चुनौती 1: संविधान का मूल ढांचा और संघीय व्यवस्था",
                "चुनौती 2: अधिकार क्षेत्र, दुर्भावना या स्पष्ट मनमानी",
                "अनुच्छेद 32 और 226 के तहत न्यायिक चुनौती",
                "2024 का फैसला: सीमित समीक्षा; रद्द होना तय नहीं"
            ]
        else:
            caption_lines = [
                "तीन विधेयक संसद के दोनों सदनों से पारित",
                "लोकसभा: 363 पक्ष में, 166 विरोध में",
                "राज्यसभा: 177 पक्ष में, 65 विरोध में",
                "लोकसभा और विधानसभाओं की सीटें 50% बढ़ाने का प्रस्ताव",
                "राज्यों का मौजूदा सीट-अनुपात 2051 तक सुरक्षित रखने का प्रस्ताव",
                "महिलाओं के लिए 33% आरक्षण; राष्ट्रपति की मंजूरी बाकी"
            ]
        srt = []
        for i, line in enumerate(caption_lines):
            start = i * 5
            end = (i + 1) * 5
            srt.append(f"{i+1}\n00:00:{start:02d},000 --> 00:00:{end:02d},000\n{line}\n")
        captions.write_text("\n".join(srt), encoding="utf-8")
        subtitle_filter = "subtitles=captions.srt:force_style='FontName=Noto Sans Devanagari,FontSize=20,Outline=2,Shadow=1,MarginV=170'"
        subprocess.run([
            "ffmpeg", "-y", "-i", str(OUT / "cosmos_raw.mp4"), "-i", str(AUDIO),
            "-vf", f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,{subtitle_filter},format=yuv420p",
            "-af", "apad,atrim=0:30,loudnorm=I=-16:TP=-1.5:LRA=11",
            "-t", "30", "-r", "24", "-c:v", "libx264", "-preset", "medium",
            "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-shortest", str(VIDEO)
        ], check=True)
        print("Rendered 30-second vertical AI-motion Short with Hindi captions.")
        return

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
    if fact.get("visual_scenes"):
        generate_cosmos_video(fact)
    else:
        generate_image(fact)
    make_voice(fact)
    render_video()
    upload(fact)

if __name__ == "__main__":
    main()

# One-time publication trigger for the constitutional-review explainer Short.

# One-time publication trigger for corrected constitutional-review Short.
