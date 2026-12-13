from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

import edge_tts
import numpy as np
from mutagen.mp3 import MP3
from PIL import Image
from playwright.async_api import async_playwright

from animation_agents import ProviderPool, parse_json

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
HTML_DIR = BUILD / "html"
RAW_DIR = BUILD / "browser_recordings"
CLIP_DIR = BUILD / "clips"
AUDIO_DIR = BUILD / "audio"
PROMPT_DIR = ROOT / "prompts"
LOG = logging.getLogger("got.animation")
FPS = 30
VOICE = os.getenv("TTS_VOICE", "hi-IN-MadhurNeural")
TOPIC = os.getenv("STORY_TOPIC", "एक किसान और जादुई पेड़ की कहानी")
ORIENTATION = os.getenv("VIDEO_ORIENTATION", "vertical").lower()
WIDTH, HEIGHT = (1080, 1920) if ORIENTATION == "vertical" else (1920, 1080)


def command(args: list[str], timeout: int = 900) -> None:
    subprocess.run(args, check=True, timeout=timeout)


def read_prompt(name: str) -> str:
    return (PROMPT_DIR / name).read_text(encoding="utf-8")


def duration_minutes() -> int:
    match = re.search(r"(\d+)\s*(?:minutes?|mins?|मिनट)", TOPIC, re.I)
    raw = match.group(1) if match else os.getenv("TARGET_MINUTES", "1")
    return max(1, min(10, int(raw)))


def prepare() -> None:
    if BUILD.exists():
        shutil.rmtree(BUILD)
    for folder in (HTML_DIR, RAW_DIR, CLIP_DIR, AUDIO_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("FFmpeg and FFprobe are required")


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def make_story(agents: ProviderPool) -> list[dict[str, Any]]:
    minutes = duration_minutes()
    count = minutes * 8
    prompt = read_prompt("animation_story.md").format(
        topic=TOPIC, minutes=minutes, count=count
    )
    raw, author = agents.ask("Story and character bible", prompt, preferred="gemini", max_tokens=12000)
    data = parse_json(raw)
    characters = data.get("characters", [])
    rows = data.get("scenes", [])
    if not isinstance(characters, list) or not characters:
        raise ValueError("Story has no character bible")
    if not isinstance(rows, list) or len(rows) != count:
        raise ValueError(f"Expected exactly {count} scenes; received {len(rows) if isinstance(rows, list) else 'invalid'}")
    bible = []
    for character in characters:
        bible.append({
            "name": str(character.get("name", "Character")).strip(),
            "face": str(character.get("face", "")).strip(),
            "hair": str(character.get("hair", "")).strip(),
            "body": str(character.get("body", "")).strip(),
            "clothing": str(character.get("clothing", "")).strip(),
            "palette": str(character.get("palette", "")).strip(),
            "signature_details": str(character.get("signature_details", "")).strip(),
        })
    scenes = []
    for index, row in enumerate(rows, 1):
        scenes.append({
            "scene": index,
            "title": str(row.get("title", f"Scene {index}")).strip(),
            "narration_en": str(row.get("narration_en", "")).strip(),
            "visual": str(row.get("visual", "")).strip(),
            "character_action": str(row.get("character_action", "")).strip(),
            "camera": str(row.get("camera", "gentle cinematic push-in")).strip(),
            "mood": str(row.get("mood", "warm")).strip(),
            "duration_seconds": max(5.0, min(18.0, float(row.get("duration_seconds", 7.5)))),
        })
    if any(not s["narration_en"] or not s["visual"] for s in scenes):
        raise ValueError("One or more scenes are missing narration or visual direction")
    write_json(BUILD / "character_bible.json", {"characters": bible, "created_by": author})
    write_json(BUILD / "story_english.json", {"topic": TOPIC, "minutes": minutes, "characters": bible, "scenes": scenes})
    LOG.info("Story locked: %s scenes; character bible contains %s characters", len(scenes), len(bible))
    return scenes


def validate_html(source: str) -> str:
    code = (source or "").strip()
    code = re.sub(r"^\s*```(?:html)?\s*", "", code, flags=re.I)
    code = re.sub(r"\s*```\s*$", "", code)
    match = re.search(r"<!doctype\s+html", code, re.I)
    if not match:
        raise ValueError("Scene code must be a complete HTML document")
    code = code[match.start():]
    if not re.search(r"<(svg|canvas)\b", code, re.I):
        raise ValueError("Scene must use SVG or Canvas for its 2D artwork")
    forbidden = (
        r"<script[^>]+src\s*=", r"<link[^>]+href\s*=\s*['\"]https?://",
        r"@import\s+url", r"\bfetch\s*\(", r"XMLHttpRequest",
        r"\bWebSocket\s*\(", r"\beval\s*\(", r"new\s+Function\s*\(",
    )
    if any(re.search(pattern, code, re.I) for pattern in forbidden):
        raise ValueError("External network access or dynamic code execution is forbidden in scene HTML")
    return code


def generate_scene_code(agents: ProviderPool, scene: dict[str, Any], bible: list[dict[str, Any]]) -> str:
    scene_json = json.dumps(scene, ensure_ascii=False, indent=2)
    bible_json = json.dumps(bible, ensure_ascii=False, indent=2)
    prompt = read_prompt("animation_scene.md").format(
        width=WIDTH, height=HEIGHT, fps=FPS, character_bible=bible_json, scene=scene_json
    )
    preferred = ("gemini", "nvidia", "meta")[(scene["scene"] - 1) % 3]
    raw, author = agents.ask(f"Scene {scene['scene']} HTML CSS JavaScript", prompt,
                             preferred=preferred, temperature=0.35, max_tokens=15000)
    code = validate_html(raw)

    reviewer = ("nvidia", "meta", "gemini")[("gemini", "nvidia", "meta").index(author)]
    review_prompt = read_prompt("animation_review.md").format(
        character_bible=bible_json, scene=scene_json, html=code
    )
    try:
        review, reviewer_name = agents.ask(f"Scene {scene['scene']} independent code review",
                                            review_prompt, preferred=reviewer, max_tokens=3500)
        if review.strip() and "NO_CHANGES" not in review.upper():
            revision_prompt = (
                "You are the original animation code author. Evaluate this independent review. "
                "Apply only technically correct improvements. Preserve character identity, scene story, "
                "offline operation and complete HTML. Return ONLY the complete revised HTML document.\n\n"
                f"REVIEWER ({reviewer_name}):\n{review}\n\nORIGINAL HTML:\n{code}"
            )
            revised, _ = agents.ask(f"Scene {scene['scene']} reviewed code revision",
                                    revision_prompt, preferred=author, temperature=0.2, max_tokens=16000)
            code = validate_html(revised)
    except Exception as exc:
        LOG.warning("Optional peer review/revision failed for scene %s; keeping validated original code: %s",
                    scene["scene"], exc)
    LOG.info("Scene %s code ready (author=%s)", scene["scene"], author)
    return code


def fallback_html(scene: dict[str, Any]) -> str:
    # A deterministic, animated SVG fallback keeps the film moving if every model fails.
    title = json.dumps(scene.get("title", "A new beginning"))
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
    *{{box-sizing:border-box}}html,body{{margin:0;width:100%;height:100%;overflow:hidden}}
    body{{background:linear-gradient(#80c8ee 0%,#e7e7b2 66%,#65a66b 67%);font-family:sans-serif}}
    svg{{width:100%;height:100%;display:block}}
    .sun{{fill:#ffe38a;filter:drop-shadow(0 0 35px #fff0a8);animation:pulse 4s ease-in-out infinite}}
    .person{{transform-box:fill-box;transform-origin:50% 100%;animation:bob 1.3s ease-in-out infinite}}
    .arm{{transform-box:fill-box;transform-origin:15% 15%;animation:wave 1.7s ease-in-out infinite}}
    .cloud{{animation:drift 18s linear infinite}}
    @keyframes pulse{{50%{{opacity:.72;transform:scale(1.05)}}}}
    @keyframes bob{{50%{{transform:translateY(-12px)}}}}
    @keyframes wave{{50%{{transform:rotate(-24deg)}}}}
    @keyframes drift{{from{{transform:translateX(-8%)}}to{{transform:translateX(8%)}}}}
    </style></head><body><svg viewBox="0 0 1080 1920" preserveAspectRatio="xMidYMid slice">
    <circle class="sun" cx="840" cy="300" r="120"/>
    <g class="cloud" fill="#fff" opacity=".8"><ellipse cx="230" cy="330" rx="130" ry="42"/><ellipse cx="300" cy="300" rx="85" ry="55"/></g>
    <path d="M0 1250 Q250 1050 500 1250 T1080 1210 V1920 H0Z" fill="#78a85d"/>
    <path d="M0 1450 Q250 1300 520 1450 T1080 1400 V1920 H0Z" fill="#4d8a54"/>
    <g class="person" transform="translate(420 780)">
      <path d="M-65 420 L-95 700 L-20 700 L0 500 L25 700 L100 700 L65 420Z" fill="#594331"/>
      <path d="M-100 180 Q0 110 100 180 L120 450 Q0 520 -120 450Z" fill="#d58b35" stroke="#754c28" stroke-width="12"/>
      <circle cx="0" cy="95" r="105" fill="#b8754a"/>
      <path d="M-100 55 Q-90 -80 35 -35 Q110 -10 100 65 Q35 20 -100 55Z" fill="#30251f"/>
      <circle cx="-38" cy="100" r="10" fill="#211b18"/><circle cx="38" cy="100" r="10" fill="#211b18"/>
      <path d="M-28 145 Q0 170 30 145" fill="none" stroke="#6f3429" stroke-width="9" stroke-linecap="round"/>
      <path class="arm" d="M-95 210 Q-210 300 -165 420" fill="none" stroke="#b8754a" stroke-width="48" stroke-linecap="round"/>
      <path d="M95 210 Q210 300 165 420" fill="none" stroke="#b8754a" stroke-width="48" stroke-linecap="round"/>
    </g></svg></body></html>"""


async def record_browser(html_path: Path, output_webm: Path, seconds: float, scene: dict[str, Any]) -> None:
    folder = output_webm.parent
    folder.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        context = await browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT},
            device_scale_factor=1,
            record_video_dir=str(folder),
            record_video_size={"width": WIDTH, "height": HEIGHT},
        )
        page = await context.new_page()
        page_errors: list[str] = []
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        await page.goto(html_path.resolve().as_uri(), wait_until="load", timeout=60000)
        await page.wait_for_timeout(700)
        validation = folder / "validation.png"
        await page.screenshot(path=str(validation))
        pixels = np.asarray(Image.open(validation).convert("RGB"))
        if page_errors or float(pixels.std()) < 5.0:
            LOG.warning("Scene %s browser validation failed; using vector fallback (errors=%s, variance=%.2f)",
                        scene["scene"], len(page_errors), float(pixels.std()))
            await page.set_content(fallback_html(scene), wait_until="load")
        await page.wait_for_timeout(max(1000, int(seconds * 1000) - 700))
        video = page.video
        await context.close()
        await browser.close()
        if video is None:
            raise RuntimeError("Playwright did not create a browser video")
        recorded = Path(await video.path())
        if output_webm.exists():
            output_webm.unlink()
        shutil.move(str(recorded), str(output_webm))


def render_silent_scene(agents: ProviderPool, scene: dict[str, Any], bible: list[dict[str, Any]]) -> Path:
    html_path = HTML_DIR / f"scene_{scene['scene']:03d}.html"
    try:
        code = generate_scene_code(agents, scene, bible)
    except Exception as exc:
        LOG.error("All AI code providers failed for scene %s; deterministic SVG fallback: %s",
                  scene["scene"], exc)
        code = fallback_html(scene)
    html_path.write_text(code, encoding="utf-8")
    webm = RAW_DIR / f"scene_{scene['scene']:03d}.webm"
    asyncio.run(record_browser(html_path, webm, scene["duration_seconds"], scene))
    mp4 = CLIP_DIR / f"silent_{scene['scene']:03d}.mp4"
    command(["ffmpeg", "-y", "-i", str(webm), "-an", "-vf",
             f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,fps={FPS},format=yuv420p",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-movflags", "+faststart", str(mp4)], 600)
    LOG.info("Silent scene %s/%s rendered", scene["scene"], len(list(BUILD.glob("story_english.json"))))
    return mp4


def probe_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True,
    )
    return float(result.stdout.strip())


def concat_clips(paths: list[Path], output: Path) -> None:
    concat_file = BUILD / f"{output.stem}_concat.txt"
    concat_file.write_text("".join(f"file '{p.resolve()}'\n" for p in paths), encoding="utf-8")
    command(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
             "-c", "copy", "-movflags", "+faststart", str(output)], 1800)


def translate_story(agents: ProviderPool, scenes: list[dict[str, Any]]) -> None:
    source = [{"scene": s["scene"], "narration_en": s["narration_en"]} for s in scenes]
    prompt = read_prompt("animation_translate_hi.md").format(
        story=json.dumps(source, ensure_ascii=False, indent=2)
    )
    raw, translator = agents.ask("Hindi narration translation", prompt, preferred="gemini", max_tokens=10000)
    data = parse_json(raw)
    mapping = {int(row["scene"]): str(row["narration_hi"]).strip() for row in data}
    if set(mapping) != {s["scene"] for s in scenes}:
        raise ValueError("Hindi translation does not contain every scene")
    for scene in scenes:
        scene["narration_hi"] = mapping[scene["scene"]]
    write_json(BUILD / "story_final_hindi.json", {"translator": translator, "scenes": scenes})


async def create_tts(text: str, output: Path) -> tuple[float, list[dict[str, Any]]]:
    voices = [VOICE, "hi-IN-SwaraNeural" if VOICE != "hi-IN-SwaraNeural" else "hi-IN-MadhurNeural"]
    last_error: Exception | None = None
    for voice in voices:
        for attempt in range(2):
            try:
                boundaries: list[dict[str, Any]] = []
                communicate = edge_tts.Communicate(text, voice, boundary="WordBoundary")
                with output.open("wb") as audio:
                    async for chunk in communicate.stream():
                        if chunk.get("type") == "audio":
                            audio.write(chunk.get("data", b""))
                        elif chunk.get("type") == "WordBoundary":
                            boundaries.append({
                                "text": str(chunk.get("text", "")),
                                "start": float(chunk.get("offset", 0)) / 10_000_000,
                                "duration": float(chunk.get("duration", 0)) / 10_000_000,
                            })
                if output.stat().st_size < 1024:
                    raise RuntimeError("TTS produced an empty audio file")
                length = float(MP3(str(output)).info.length)
                if not boundaries:
                    words = re.findall(r"\S+", text)
                    step = length / max(1, len(words))
                    boundaries = [{"text": word, "start": i * step, "duration": step}
                                  for i, word in enumerate(words)]
                return length, boundaries
            except Exception as exc:
                last_error = exc
                if output.exists():
                    output.unlink()
                if attempt == 0:
                    await asyncio.sleep(5)
    raise RuntimeError(f"Hindi TTS failed: {last_error}") from last_error


def ass_timestamp(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    whole = int(seconds % 60)
    centiseconds = int((seconds - math.floor(seconds)) * 100)
    return f"{hours}:{minutes:02d}:{whole:02d}.{centiseconds:02d}"


def make_ass(path: Path, words: list[dict[str, Any]], audio_length: float) -> None:
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {WIDTH}
PlayResY: {HEIGHT}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans Devanagari,52,&H00FFFFFF,&H0000D7FF,&H00101010,&H99000000,-1,0,0,0,100,100,0,0,1,3,1,2,70,70,145,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    karaoke = []
    for item in words:
        word = str(item["text"]).replace("\\", "").replace("{", "").replace("}", "").replace("\n", " ").strip()
        if not word:
            continue
        duration_cs = max(1, int(float(item["duration"]) * 100))
        karaoke.append(f"{{\\kf{duration_cs}}}{word}")
    text = " ".join(karaoke)
    start = min((float(w["start"]) for w in words), default=0.0)
    end = max((float(w["start"]) + float(w["duration"]) for w in words), default=audio_length)
    path.write_text(header + f"Dialogue: 0,{ass_timestamp(start)},{ass_timestamp(max(end, audio_length))},Default,,0,0,0,,{text}\n",
                    encoding="utf-8-sig")


def make_bgm(seconds: float) -> Path:
    sample_rate = 44100
    total = max(1, int(seconds * sample_rate))
    t = np.arange(total, dtype=np.float64) / sample_rate
    # Original soft ambient pad; no external music file or copyrighted melody.
    chord = (0.19 * np.sin(2 * np.pi * 110.0 * t) +
             0.13 * np.sin(2 * np.pi * 164.81 * t) +
             0.09 * np.sin(2 * np.pi * 220.0 * t) +
             0.035 * np.sin(2 * np.pi * 329.63 * t))
    swell = 0.65 + 0.35 * np.sin(2 * np.pi * 0.045 * t) ** 2
    fade = np.minimum(1.0, np.minimum(t / 2.0, (seconds - t) / 2.0)).clip(0, 1)
    signal = np.clip(chord * swell * fade * 0.18, -1, 1)
    stereo = np.column_stack((signal, signal * 0.985))
    output = AUDIO_DIR / "original_ambient_bgm.wav"
    with wave.open(str(output), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes((stereo * 32767).astype(np.int16).tobytes())
    return output


def make_final_video(scenes: list[dict[str, Any]]) -> None:
    final_clips: list[Path] = []
    bgm = make_bgm(sum(s["duration_seconds"] for s in scenes) + 60)
    for scene in scenes:
        index = scene["scene"]
        audio = AUDIO_DIR / f"hi_{index:03d}.mp3"
        audio_length, words = asyncio.run(create_tts(scene["narration_hi"], audio))
        silent = CLIP_DIR / f"silent_{index:03d}.mp4"
        video_length = probe_duration(silent)
        final_length = max(video_length, audio_length + 0.35)
        ass = AUDIO_DIR / f"hi_{index:03d}.ass"
        make_ass(ass, words, audio_length)
        output = CLIP_DIR / f"final_{index:03d}.mp4"
        extra = max(0.0, final_length - video_length)
        subtitle_filter = f"subtitles={ass.as_posix()}:fontsdir=/usr/share/fonts/truetype/noto"
        command([
            "ffmpeg", "-y", "-i", str(silent), "-i", str(audio), "-stream_loop", "-1", "-i", str(bgm),
            "-filter_complex", f"[1:a]volume=1.0[voice];[2:a]volume=0.075[bg];[voice][bg]amix=inputs=2:duration=first:dropout_transition=2[a]",
            "-vf", f"tpad=stop_mode=clone:stop_duration={extra:.3f},{subtitle_filter},fps={FPS},format=yuv420p",
            "-map", "0:v", "-map", "[a]", "-t", f"{final_length:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(output),
        ], 900)
        final_clips.append(output)
        LOG.info("Hindi voice scene %s: %.2fs; %s timed words; final clip %.2fs",
                 index, audio_length, len(words), final_length)
    concat_clips(final_clips, ROOT / "final_video.mp4")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    prepare()
    agents = ProviderPool()
    scenes = make_story(agents)
    bible = json.loads((BUILD / "character_bible.json").read_text(encoding="utf-8"))["characters"]
    silent_clips = [render_silent_scene(agents, scene, bible) for scene in scenes]
    concat_clips(silent_clips, ROOT / "english_silent_video.mp4")
    LOG.info("Silent English animation assembled. Hindi translation, narration and karaoke captions start now.")
    translate_story(agents, scenes)
    make_final_video(scenes)
    LOG.info("FINAL VIDEO READY: %s", ROOT / "final_video.mp4")


if __name__ == "__main__":
    main()
