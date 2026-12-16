#!/usr/bin/env python3
"""Research and collect rights-aware NASA image/video assets for a Hindi space Reel.

This stage deliberately stops before TTS/render/publishing unless a validated
IndicF5 WAV is supplied. It never substitutes a still image for a missing clip.
"""
from __future__ import annotations
import argparse, json, os, re, sys, time
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
import requests
from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "space_reels_output"
NASA_SEARCH = "https://images-api.nasa.gov/search"
NASA_ASSET = "https://images-api.nasa.gov/asset/"
EXA_SEARCH = "https://api.exa.ai/search"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "GOT-SpaceReels/1.0 (research and education)"})


def get_json(url: str, **kwargs):
    response = SESSION.get(url, timeout=45, **kwargs)
    response.raise_for_status()
    return response.json()


def exa_topic() -> dict:
    key = os.getenv("EXA_API_KEY", "").strip()
    if not key:
        raise RuntimeError("EXA_API_KEY is missing; Exa is required for current-topic discovery.")
    payload = {
        "query": f"latest trending space astronomy NASA ESA ISRO planetary science nature science discovery {date.today():%B %Y}",
        "type": "auto", "numResults": 8,
        "contents": {"text": {"maxCharacters": 1400}}
    }
    response = SESSION.post(EXA_SEARCH, json=payload,
        headers={"x-api-key": key, "Content-Type": "application/json"}, timeout=60)
    response.raise_for_status()
    results = response.json().get("results", [])
    if not results:
        raise RuntimeError("Exa returned no current research results.")
    return {"results": [{"title": x.get("title",""), "url": x.get("url",""),
                         "published_date": x.get("publishedDate"),
                         "text": (x.get("text") or "")[:1200]} for x in results[:8]]}


def make_script(research: dict) -> dict:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is missing.")
    client = genai.Client(api_key=key)
    prompt = (
        "आप हिंदी में 45-60 सेकंड की तथ्य-जाँची हुई Facebook Reel लिखें। "
        "केवल दिए गए शोध पर आधारित रहें; अपुष्ट दावे, सनसनी और काल्पनिक तारीख/आँकड़े न जोड़ें। "
        "ऐसा एक विषय चुनें जिसके लिए NASA Images and Video Library में दृश्य उपलब्ध हों। "
        "JSON object लौटाएँ: topic, title (अधिकतम 80 अक्षर), narration (110-140 हिंदी शब्द), "
        "caption (2-3 वाक्य), hashtags (5-8), source_notes, visual_search_queries (8-12 छोटे English search queries). "
        "सभी source_urls शोध से ही लें। "
        "Research:\n" + json.dumps(research, ensure_ascii=False)
    )
    last = None
    for model in [os.getenv("GEMINI_MODEL", "gemini-2.5-flash"), "gemini-2.5-flash-lite"]:
        try:
            result = client.models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.35)
            )
            obj = json.loads((result.text or "").strip())
            required = ("topic", "title", "narration", "caption")
            if any(not str(obj.get(k, "")).strip() for k in required):
                raise ValueError("Gemini returned incomplete script fields.")
            if not isinstance(obj.get("hashtags"), list):
                raise ValueError("Gemini hashtags must be a JSON array.")
            obj["model_used"] = model
            return obj
        except Exception as exc:
            last = exc
            print("GEMINI_MODEL_FAILED:", model, type(exc).__name__, flush=True)
            time.sleep(5)
    raise RuntimeError("Gemini script generation failed on both configured models.") from last


def nasa_items(query: str, media_type: str):
    data = get_json(NASA_SEARCH, params={"q": query, "media_type": media_type, "page_size": 30})
    return data.get("collection", {}).get("items", [])


def nasa_video_download(item: dict, destination: Path) -> dict | None:
    data = item.get("data", [{}])[0]
    nasa_id = data.get("nasa_id")
    if not nasa_id:
        return None
    manifest = get_json(NASA_ASSET + requests.utils.quote(nasa_id, safe=""))
    urls = manifest.get("collection", {}).get("items", [])
    candidates = [x.get("href", "") for x in urls if str(x.get("href","")).lower().split("?")[0].endswith(".mp4")]
    for url in candidates:
        try:
            with SESSION.get(url, stream=True, timeout=120) as response:
                response.raise_for_status()
                size = 0
                with destination.open("wb") as handle:
                    for chunk in response.iter_content(1024 * 1024):
                        if chunk:
                            handle.write(chunk); size += len(chunk)
                if size > 100_000:
                    return {"nasa_id": nasa_id, "title": data.get("title",""), "url": url,
                            "bytes": size, "media_type": "video", "source": "NASA Image and Video Library",
                            "rights_note": "NASA media; verify embedded third-party credits before reuse."}
                destination.unlink(missing_ok=True)
        except Exception as exc:
            print("NASA_VIDEO_DOWNLOAD_FAILED:", type(exc).__name__, flush=True)
            destination.unlink(missing_ok=True)
    return None


def collect_media(topic: str, search_queries: list[str] | None = None) -> list[dict]:
    media_dir = OUT / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    records = []
    # Exact phrase is only the first search. Related scientific concepts and synonyms
    # help find relevant visuals when NASA has no exact-keyword match.
    queries = []
    for query in [topic, *(search_queries or [])]:
        query = re.sub(r"\s+", " ", str(query)).strip()
        if query and query.casefold() not in {x.casefold() for x in queries}:
            queries.append(query)
    if not queries:
        queries = [topic]
    image_seen, video_seen = set(), set()
    image_items, video_items = [], []
    for query in queries[:12]:
        try:
            for item in nasa_items(query, "image"):
                nasa_id = (item.get("data") or [{}])[0].get("nasa_id")
                if nasa_id and nasa_id not in image_seen:
                    image_seen.add(nasa_id)
                    image_items.append(item)
            for item in nasa_items(query, "video"):
                nasa_id = (item.get("data") or [{}])[0].get("nasa_id")
                if nasa_id and nasa_id not in video_seen:
                    video_seen.add(nasa_id)
                    video_items.append(item)
        except Exception as exc:
            print("NASA_QUERY_FAILED:", query, type(exc).__name__, flush=True)
        if len(image_items) >= 12 and len(video_items) >= 5:
            break
    print("NASA_VISUAL_SEARCH_QUERIES:", json.dumps(queries[:12], ensure_ascii=False), flush=True)
    # Collect a broad candidate pool, then validate the actual downloadable files.
    for item in image_items[:30]:
        data = item.get("data", [{}])[0]
        links = item.get("links", [])
        url = next((x.get("href") for x in links if x.get("rel") == "preview" and x.get("href")), None)
        if not url:
            continue
        ext = Path(urlparse(url).path).suffix.lower()
        if ext not in {".jpg", ".jpeg", ".png"}:
            continue
        dest = media_dir / f"nasa_image_{len([r for r in records if r['media_type']=='image'])+1:02d}{ext}"
        try:
            response = SESSION.get(url, timeout=60); response.raise_for_status()
            if len(response.content) < 20_000:
                continue
            dest.write_bytes(response.content)
            records.append({"file": str(dest.relative_to(ROOT)), "nasa_id": data.get("nasa_id"),
                "title": data.get("title",""), "url": url, "bytes": len(response.content),
                "media_type": "image", "source": "NASA Image and Video Library",
                "rights_note": "NASA media; verify embedded third-party credits before reuse."})
        except Exception as exc:
            print("NASA_IMAGE_DOWNLOAD_FAILED:", type(exc).__name__, flush=True)
    for item in video_items[:30]:
        data = item.get("data", [{}])[0]
        nasa_id = data.get("nasa_id", "clip")
        dest = media_dir / f"nasa_video_{len([r for r in records if r['media_type']=='video'])+1:02d}.mp4"
        record = nasa_video_download(item, dest)
        if record:
            record["file"] = str(dest.relative_to(ROOT))
            records.append(record)
            if len([r for r in records if r["media_type"] == "video"]) >= 2:
                break
    images = [x for x in records if x["media_type"] == "image"]
    videos = [x for x in records if x["media_type"] == "video"]
    if len(images) < 3 or not videos:
        raise RuntimeError(f"Media preflight failed: need >=3 real images and >=1 real video clip; found images={len(images)}, videos={len(videos)}. No still-image substitution allowed.")
    return records


def validate_audio(path: Path):
    if not path.is_file() or path.stat().st_size < 1000:
        raise RuntimeError("IndicF5 WAV is missing or empty.")
    import subprocess
    info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)], text=True))
    streams = [x for x in info.get("streams", []) if x.get("codec_type") == "audio"]
    if not streams:
        raise RuntimeError("IndicF5 output has no audio stream.")
    return streams[0]


def render(script: dict, media: list[dict], audio_path: Path):
    import subprocess
    validate_audio(audio_path)
    target = OUT / "final_space_reel.mp4"
    clips = [ROOT / x["file"] for x in media if x["media_type"] == "video"]
    images = [ROOT / x["file"] for x in media if x["media_type"] == "image"]
    base_sequence = clips[:2] + images[:4]
    if not base_sequence:
        raise RuntimeError("No validated visual assets are available for rendering.")
    # Extend the visual timeline to cover the complete narration. Reuse available
    # relevant assets in a shuffled deterministic order instead of truncating audio.
    audio_info = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(audio_path)], text=True
    ))
    audio_duration = float(audio_info["format"]["duration"])
    shot_duration, transition_duration = 8.0, 0.7
    count_needed = max(1, int(__import__("math").ceil((audio_duration - shot_duration) / (shot_duration - transition_duration))) + 1)
    sequence = []
    while len(sequence) < count_needed:
        cycle = base_sequence if len(sequence) % 2 == 0 else list(reversed(base_sequence))
        sequence.extend(cycle)
    sequence = sequence[:count_needed]
    inputs = []
    for p in sequence:
        inputs += ["-stream_loop", "-1", "-i", str(p)]
    inputs += ["-i", str(audio_path)]
    count = len(sequence)
    filters = []
    labels = []
    for i in range(count):
        filters.append(f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p,trim=duration=8,settb=AVTB,setpts=PTS-STARTPTS[v{i}]")
        labels.append(f"[v{i}]")
    # CapCut-style transitions between shots; vary subtle effects rather than forcing one cut style.
    transition_names = ["fade", "smoothleft", "dissolve", "wipeleft", "circleopen"]
    current = labels[0]
    for i in range(1, count):
        next_label = f"[vx{i}]"
        transition = transition_names[(i - 1) % len(transition_names)]
        offset = i * (shot_duration - transition_duration)
        filters.append(f"{current}{labels[i]}xfade=transition={transition}:duration={transition_duration}:offset={offset:.3f}{next_label}")
        current = next_label
    filters.append(f"{current}format=yuv420p[vout]")
    command = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs,
        "-filter_complex", ";".join(filters), "-map", "[vout]", "-map", f"{count}:a:0",
        "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(target)]
    subprocess.run(command, check=True)
    probe = json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(target)],text=True))
    v = next(x for x in probe["streams"] if x["codec_type"] == "video")
    if (v.get("width"),v.get("height")) != (1080,1920):
        raise RuntimeError("Rendered Reel is not 1080x1920.")
    return target


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", help="Validated IndicF5 WAV returned by Kaggle; omit for research/media-only stage.")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    research = exa_topic()
    (OUT / "exa_research.json").write_text(json.dumps(research,ensure_ascii=False,indent=2),encoding="utf-8")
    script = make_script(research)
    (OUT / "script.json").write_text(json.dumps(script,ensure_ascii=False,indent=2),encoding="utf-8")
    media = collect_media(script["topic"], script.get("visual_search_queries", []))
    (OUT / "media_manifest.json").write_text(json.dumps(media,ensure_ascii=False,indent=2),encoding="utf-8")
    print("RESEARCH_AND_MEDIA_PREFLIGHT_OK", "images=",sum(x["media_type"]=="image" for x in media),
          "videos=",sum(x["media_type"]=="video" for x in media), flush=True)
    if args.audio:
        video = render(script, media, Path(args.audio).resolve())
        print("SPACE_REEL_READY:", video, flush=True)
    else:
        print("WAITING_FOR_INDICF5_KAGGLE_AUDIO: no Piper fallback; no video published.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("SPACE_REEL_PIPELINE_FAILED:", str(exc), file=sys.stderr)
        raise
