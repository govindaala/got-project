"""Episode-specific visual assets: NVIDIA FLUX thumbnail and Hindi subtitles."""
import base64
from io import BytesIO
from pathlib import Path
import requests


def decode_nvidia_image_response(payload):
    """Decode and validate the JPEG returned by NVIDIA FLUX before saving it."""
    artifacts = payload.get("artifacts") or []
    if not artifacts:
        raise RuntimeError("NVIDIA FLUX returned no image artifacts.")
    artifact = artifacts[0]
    finish_reason = str(artifact.get("finishReason", "UNKNOWN")).upper()
    if finish_reason != "SUCCESS":
        raise RuntimeError("NVIDIA FLUX did not complete image generation: " + finish_reason)
    encoded = artifact.get("base64")
    if not isinstance(encoded, str) or not encoded.strip():
        raise RuntimeError("NVIDIA FLUX returned an empty image payload.")
    try:
        image_bytes = base64.b64decode(encoded, validate=True)
        from PIL import Image
        with Image.open(BytesIO(image_bytes)) as image:
            image.verify()
    except Exception as exc:
        raise RuntimeError("NVIDIA FLUX returned invalid image bytes.") from exc
    return image_bytes


def generate_thumbnail_background(topic, output_path, api_key):
    endpoint = "https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.2-klein-4b"
    prompt = ("Premium 16:9 editorial podcast thumbnail background, no text, no letters, no logos. "
              "Topic: " + topic + ". Create a visual metaphor clearly related to this exact topic, "
              "cinematic newsroom lighting, dramatic but credible documentary journalism, empty space for Hindi headline.")
    response = requests.post(endpoint, headers={"Authorization": "Bearer " + api_key,
        "Accept": "application/json", "Content-Type": "application/json"},
        json={"prompt": prompt, "width": 1024, "height": 1024, "steps": 4}, timeout=180)
    response.raise_for_status()
    image_bytes = decode_nvidia_image_response(response.json())
    Path(output_path).write_bytes(image_bytes)
    return output_path


def build_thumbnail(background_path, output_path, topic):
    from PIL import Image, ImageDraw, ImageFont
    if background_path and Path(background_path).exists():
        source = Image.open(background_path).convert("RGB")
        sw, sh = source.size
        scale = max(1280 / sw, 720 / sh)
        source = source.resize((int(sw * scale), int(sh * scale)))
        x, y = (source.width - 1280) // 2, (source.height - 720) // 2
        image = source.crop((x, y, x + 1280, y + 720))
    else:
        image = Image.new("RGB", (1280, 720), (8, 16, 40))
    shade = Image.new("RGBA", image.size, (0, 0, 0, 110))
    image = Image.alpha_composite(image.convert("RGBA"), shade).convert("RGB")
    draw = ImageDraw.Draw(image)
    latin = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    hindi = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    small = ImageFont.truetype(latin, 32)
    headline = ImageFont.truetype(hindi if Path(hindi).exists() else latin, 48)
    draw.rounded_rectangle((35, 35, 1245, 685), radius=30, outline=(0, 190, 255), width=5)
    draw.text((75, 80), "GOT HINDI PODCAST  |  LIVE DEBATE", font=small, fill=(90, 210, 255))
    draw.text((75, 250), topic[:25], font=headline, fill="white", stroke_width=2, stroke_fill=(0, 0, 0))
    words = topic[25:50]
    if words:
        draw.text((75, 345), words, font=headline, fill=(255, 220, 70), stroke_width=2, stroke_fill=(0, 0, 0))
    draw.text((75, 610), "तथ्य • सवाल • विश्लेषण", font=small, fill="white")
    image.save(output_path, "JPEG", quality=92)
    return output_path


def write_hindi_srt(history, durations, output_path, playback_speed=1.0, language="hi-IN"):
    import re

    def stamp(value):
        ms = max(0, int(value * 1000))
        hh, rem = divmod(ms, 3600000)
        mm, rem = divmod(rem, 60000)
        ss, milli = divmod(rem, 1000)
        return f"{hh:02}:{mm:02}:{ss:02},{milli:03}"

    cursor, rows, cue = 0.0, [], 1
    for index, item in enumerate(history):
        duration = (durations[index] if index < len(durations) else 0) / playback_speed
        provider = str(item.get("speaker") or "")
        speaker_names = {
            "GEMINI": "जेमिनी", "NVIDIA": "एनवीडिया", "GROK": "ग्रोक",
            "META": "मेटा", "ZAI": "ज़ेडएआई", "GROQ": "ग्रोक",
        }
        speaker = speaker_names.get(provider, provider or ("होस्ट" if index % 2 == 0 else "गेस्ट"))
        spoken = str(item.get("text", "")).strip()
        if spoken:
            sentences = [part.strip() for part in re.split(r"(?<=[।!?])\s+", spoken) if part.strip()]
            chunks = []
            for sentence in sentences:
                words, current = sentence.split(), ""
                for word in words:
                    candidate = (current + " " + word).strip()
                    if len(candidate) > 88 and current:
                        chunks.append(current)
                        current = word
                    else:
                        current = candidate
                if current:
                    chunks.append(current)
            weights = [max(1, len(part)) for part in chunks]
            total = sum(weights) or 1
            offset = 0.0
            for part, weight in zip(chunks, weights):
                part_duration = duration * weight / total
                rows.extend([str(cue), stamp(cursor + offset) + " --> " + stamp(cursor + offset + part_duration),
                             speaker + ": " + part, ""])
                cue += 1
                offset += part_duration
        cursor += duration
    Path(output_path).write_text("\n".join(rows), encoding="utf-8")
    return output_path
