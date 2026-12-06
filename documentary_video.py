"""Free, API-keyless documentary renderer for GitHub Actions.

Fetches openly licensed stills from Wikimedia Commons and uses FFmpeg for
Ken-Burns motion, scene assembly and Hindi subtitle burn-in. No diffusion model,
hosted LLM, paid stock API or GPU is required.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import textwrap
from pathlib import Path
from urllib.parse import quote

import requests

API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "GovindaalaHindiShorts/1.0 (open-source educational video renderer)"}
ALLOWED_LICENSES = {
    "CC0", "Public domain", "Public domain mark", "CC BY 4.0",
    "CC BY-SA 4.0", "CC BY 3.0", "CC BY-SA 3.0",
}
FPS = 24
WIDTH, HEIGHT = 1080, 1920


def split_sentences(script: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[।!?])\s+", script.strip()) if p.strip()]
    return parts or [script.strip()]


def _commons_search(query: str, session=requests) -> dict | None:
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"filetype:bitmap {query}", "gsrnamespace": 6,
        "gsrlimit": 12, "prop": "imageinfo", "iiprop": "url|extmetadata",
        "iiurlwidth": 1600,
    }
    response = session.get(API, params=params, headers=HEADERS, timeout=35)
    response.raise_for_status()
    pages = response.json().get("query", {}).get("pages", {})
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        license_name = (meta.get("LicenseShortName") or {}).get("value", "")
        license_name = re.sub(r"<[^>]+>", "", license_name).strip()
        if license_name not in ALLOWED_LICENSES:
            continue
        url = info.get("thumburl") or info.get("url")
        if not url:
            continue
        return {
            "title": page.get("title", ""),
            "url": url,
            "license": license_name,
            "artist": re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", "")).strip(),
            "credit": re.sub(r"<[^>]+>", "", (meta.get("Credit") or {}).get("value", "")).strip(),
            "description": re.sub(r"<[^>]+>", "", (meta.get("ImageDescription") or {}).get("value", "")).strip(),
            "page": "https://commons.wikimedia.org/wiki/" + quote(page.get("title", "").replace(" ", "_")),
        }
    return None


def fetch_assets(fact: dict, out_dir: Path, session=requests) -> list[Path]:
    scenes = fact.get("visual_scenes") or []
    queries = []
    for scene in scenes[:6]:
        cleaned = re.sub(r"(?i)vertical|9:16|cinematic|documentary|realistic|slow|camera|lighting|no readable text|no logos|no party symbols", " ", scene)
        cleaned = re.sub(r"[^A-Za-z0-9 ]", " ", cleaned)
        terms = [w for w in cleaned.split() if len(w) > 3]
        queries.append(" ".join(terms[:7]))
    if not queries:
        queries = [fact.get("topic", "India news documentary")]

    asset_dir = out_dir / "documentary_assets"
    asset_dir.mkdir(parents=True, exist_ok=True)
    records, paths, seen = [], [], set()
    fallback_query = "India Parliament building" if "india" in str(fact).lower() else str(fact.get("topic", "documentary"))
    for index, query in enumerate(queries, 1):
        asset = None
        for candidate in (query, fallback_query):
            try:
                asset = _commons_search(candidate, session=session)
            except Exception as exc:
                print(f"Wikimedia Commons search failed for {candidate!r}: {exc}")
            if asset and asset["url"] not in seen:
                break
            asset = None
        if not asset:
            if records:
                print(f"No new Commons image for scene {index}; reusing available licensed image.")
                paths.append(paths[index % len(paths)])
                continue
            raise RuntimeError("No openly licensed Wikimedia Commons image could be found; refusing to create a misleading cartoon fallback.")
        seen.add(asset["url"])
        target = asset_dir / f"scene_{index:02d}.jpg"
        response = session.get(asset["url"], headers=HEADERS, timeout=60)
        response.raise_for_status()
        target.write_bytes(response.content)
        if target.stat().st_size < 10_000:
            raise RuntimeError(f"Commons image download was unexpectedly small: {asset['title']}")
        records.append(asset)
        paths.append(target)
        print(f"Licensed visual {index}/{len(queries)}: {asset['title']} ({asset['license']})")

    attribution = out_dir / "ASSET_ATTRIBUTION.txt"
    lines = ["Wikimedia Commons image attribution", "These images are used under the individual licenses below.", ""]
    for item in records:
        lines.extend([
            item["title"], f"License: {item['license']}",
            f"Author: {item['artist'] or 'Not specified'}",
            f"Source: {item['page']}", ""
        ])
    attribution.write_text("\n".join(lines), encoding="utf-8")
    (out_dir / "asset_manifest.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    return paths


def _srt_timestamp(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"


def make_captions(audio_path: Path, script: str, duration: float, out_dir: Path) -> Path:
    sentences = split_sentences(script)
    timings = []
    try:
        from speech_timing import align_narration
        aligned = align_narration(str(audio_path), script, model_size="tiny")
        timings = [(max(0.0, x["start"]), min(duration, x["end"]), x["sentence"]) for x in aligned["sentences"]]
        if len(timings) != len(sentences):
            timings = []
    except Exception as exc:
        print(f"Whisper word alignment unavailable; using deterministic sentence timing: {exc}")

    if not timings:
        weights = [max(1, len(re.sub(r"\s", "", s))) for s in sentences]
        total = sum(weights)
        cursor = 0.0
        for sentence, weight in zip(sentences, weights):
            end = cursor + duration * weight / total
            timings.append((cursor, end, sentence))
            cursor = end

    cues, cue_id = [], 1
    for start, end, sentence in timings:
        # Split long Hindi lines into readable 2-line caption cards.
        chunks = textwrap.wrap(sentence, width=34, break_long_words=False, break_on_hyphens=False) or [sentence]
        groups = ["\n".join(chunks[i:i + 2]) for i in range(0, len(chunks), 2)]
        span = max(0.5, end - start)
        for i, group in enumerate(groups):
            a = start + span * i / len(groups)
            b = start + span * (i + 1) / len(groups)
            cues.append(f"{cue_id}\n{_srt_timestamp(a)} --> {_srt_timestamp(b)}\n{group}\n")
            cue_id += 1
    target = out_dir / "captions.srt"
    target.write_text("\n".join(cues), encoding="utf-8")
    return target


def render_documentary(fact: dict, audio_path: str | Path, output_path: str | Path, work_dir: str | Path) -> dict:
    work = Path(work_dir)
    audio = Path(audio_path)
    output = Path(output_path)
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(audio)
    ], capture_output=True, text=True, check=True)
    duration = float(probe.stdout.strip())
    if duration <= 0:
        raise RuntimeError("Narration has no duration.")

    ai_dir = work / "ai_scenes"
    ai_clips = sorted(ai_dir.glob("scene_*.mp4")) if ai_dir.is_dir() else []
    require_ai = os.getenv("REQUIRE_CINEMATIC_VIDEO", "").lower() == "true"
    if require_ai and len(ai_clips) < 15:
        raise RuntimeError(f"Only {len(ai_clips)} AI-generated video clips found; at least 15 are required for 3-4 second scene cuts.")
    images = []
    if not ai_clips:
        # Optional image-first path: create a character reference sheet before
        # scene stills, then use the generated stills as the actual video inputs.
        use_image_first = os.getenv("GENERATE_IMAGE_FIRST", "false").strip().lower() in {"1", "true", "yes", "on"}
        if use_image_first:
            try:
                from image_character_pipeline import generate_image_first_assets
                images = generate_image_first_assets(fact, work)
                if images:
                    print(f"Image-first pipeline produced {len(images)} scene stills after its character sheet.")
            except Exception as exc:
                if os.getenv("REQUIRE_IMAGE_FIRST", "false").strip().lower() in {"1", "true", "yes", "on"}:
                    raise RuntimeError(f"Required image-first/character pipeline failed: {exc}") from exc
                print(f"Image-first pipeline unavailable; using licensed Commons stills: {exc}")
        if not images:
            images = fetch_assets(fact, work)
    if not ai_clips and require_ai:
        raise RuntimeError("No generated video clips found; refusing still-image fallback.")
    sentences = split_sentences(fact.get("script", ""))
    # Allocate the timeline by sentence length, then cycle through the licensed stills.
    if ai_clips:
        # Use each short AI-generated clip once; the target is a 3-4 second visual beat.
        base_duration = duration / len(ai_clips)
        if base_duration > 4.5:
            raise RuntimeError(
                f"Each generated scene would need {base_duration:.1f}s; create more 3-4 second LTX clips."
            )
        durations = [base_duration] * len(ai_clips)
        durations[-1] += duration - sum(durations)
    else:
        weights = [max(1, len(re.sub(r"\s", "", s))) for s in sentences]
        total_weight = sum(weights)
        durations = [duration * weight / total_weight for weight in weights]
    segment_dir = work / "documentary_segments"
    segment_dir.mkdir(parents=True, exist_ok=True)
    segment_paths = []
    for index, segment_duration in enumerate(durations):
        segment = segment_dir / f"scene_{index:03d}.mp4"
        if ai_clips:
            clip = ai_clips[index % len(ai_clips)]
            vf = (
                f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
                f"crop={WIDTH}:{HEIGHT},fps={FPS},setsar=1,format=yuv420p"
            )
            subprocess.run([
                "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(clip),
                "-t", f"{segment_duration:.3f}", "-vf", vf, "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-pix_fmt", "yuv420p", str(segment)
            ], check=True)
        else:
            image = images[index % len(images)]
            frames = max(1, round(segment_duration * FPS))
            vf = (
                f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
                f"crop={WIDTH}:{HEIGHT},"
                f"zoompan=z='min(zoom+0.0007,1.08)':"
                f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS},setsar=1,format=yuv420p"
            )
            subprocess.run([
                "ffmpeg", "-y", "-loop", "1", "-i", str(image), "-t", f"{segment_duration:.3f}",
                "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-pix_fmt", "yuv420p", str(segment)
            ], check=True)
        segment_paths.append(segment)

    concat_file = segment_dir / "concat.txt"
    concat_file.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in segment_paths), encoding="utf-8")
    silent = Path(output_path)
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", str(silent)
    ], check=True)
    captions = make_captions(audio, fact.get("script", ""), duration, work)
    (work / "headline.txt").write_text(str(fact.get("headline") or fact.get("topic") or ""), encoding="utf-8")
    return {"video": str(silent), "captions": str(captions), "duration": duration, "assets": len(images), "video_scenes": len(ai_clips)}
