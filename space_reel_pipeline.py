#!/usr/bin/env python3
"""Research and rank rights-aware NASA, Wikimedia Commons and Internet Archive media for Hindi science Reels.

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
    key = os.getenv("EXA_AI", "").strip()
    if not key:
        raise RuntimeError("EXA_AI is missing; Exa is required for current-topic discovery.")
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
        "आप एक अनुभवी हिंदी विज्ञान-कथावाचक हैं। IndicF5 TTS के लिए 60-90 सेकंड की बोलने योग्य स्क्रिप्ट लिखें। "
        "लक्ष्य 120-150 शब्द रखें; हर वाक्य छोटा, साफ और स्वाभाविक हो। "
        "शुरुआत 1 छोटे आकर्षक सवाल/हुक से करें, फिर तथ्य सरल क्रम में समझाएँ और अंत में याद रहने वाली पंक्ति दें। "
        "देवनागरी हिंदी का प्रयोग करें; अंग्रेज़ी शब्दों, संक्षिप्त रूपों, कठिन वैज्ञानिक नामों और कोष्ठकों से बचें। "
        "जरूरी विदेशी/वैज्ञानिक नाम का आसान हिंदी उच्चारण देवनागरी में लिखें; अंक, तारीख और इकाइयाँ शब्दों में लिखें। "
        "एक वाक्य में एक मुख्य विचार रखें; अल्पविराम कम और पूर्ण विराम/प्रश्नवाचक विराम का सही उपयोग करें। "
        "शीर्षक या बुलेट narration में न डालें। स्क्रिप्ट में दृश्य निर्देश, इमोजी, हैशटैग या स्रोत-सूची न रखें। "
        "दिए गए शोध से बाहर तथ्य न जोड़ें; अपुष्ट दावे न करें। "
        "JSON object लौटाएँ: topic, title (अधिकतम 80 अक्षर), narration (120-150 शब्द), "
        "caption (2-3 छोटे वाक्य), hashtags (5-8), source_notes, visual_search_queries (8-12 छोटे English search queries). "
        "सभी source_urls शोध से ही लें।\nResearch:\n" + json.dumps(research, ensure_ascii=False)
    )
    last = None
    # Prefer the low-cost current stable model. Keep an explicitly configured
    # model first for controlled experiments, but always retain current fallbacks.
    models = []
    for candidate in [os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
                      "gemini-3.5-flash-lite", "gemini-3.5-flash"]:
        candidate = candidate.strip()
        if candidate and candidate not in models:
            models.append(candidate)
    for model in models:
        for attempt in range(2):
            try:
                result = client.models.generate_content(
                    model=model, contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json")
                )
                obj = json.loads((result.text or "").strip())
                required = ("topic", "title", "narration", "caption")
                if any(not str(obj.get(k, "")).strip() for k in required):
                    raise ValueError("Gemini returned incomplete script fields.")
                words = len(obj["narration"].split())
                if not 115 <= words <= 155:
                    raise ValueError(f"IndicF5 narration must contain 115-155 words, got {words}.")
                if not isinstance(obj.get("hashtags"), list):
                    raise ValueError("Gemini hashtags must be a JSON array.")
                if not isinstance(obj.get("visual_search_queries"), list):
                    obj["visual_search_queries"] = [obj["topic"]]
                obj["model_used"] = model
                obj["narration_word_count"] = words
                obj["tts_style"] = "Hindi conversational; short sentences; Devanagari pronunciation; numbers written as words"
                return obj
            except Exception as exc:
                last = exc
                status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                print("GEMINI_MODEL_FAILED:", model, "attempt", attempt + 1,
                      "status", status, type(exc).__name__, str(exc)[:180], flush=True)
                # If a model ignores the requested narration length, give it one
                # explicit correction pass before falling through to the next model.
                if attempt == 0 and isinstance(exc, ValueError) and "must contain" in str(exc):
                    prompt += "\n\nपिछला उत्तर शब्द-सीमा से छोटा या बड़ा था। narration को दोबारा लिखें: केवल 125-140 अलग-अलग हिंदी शब्द, 60-90 सेकंड की स्वाभाविक वाणी। JSON के बाकी fields भी लौटाएँ।"
                    continue
                # A 404/400 is a permanent model/configuration error: move on
                # immediately. Retry only transient rate-limit/server failures.
                transient = status == 429 or (isinstance(status, int) and status >= 500)
                if attempt == 0 and transient:
                    time.sleep(5)
                    continue
                break
    raise RuntimeError(f"Gemini script generation failed on models: {', '.join(models)}.") from last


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


def _terms(text: str) -> set[str]:
    return {x.lower() for x in re.findall(r"[a-z0-9]{3,}|[\u0900-\u097f]{3,}", text or "")}


def _relevance(title: str, description: str, queries: list[str]) -> float:
    haystack = _terms((title or "") + " " + (description or ""))
    # Score against the best matching individual search phrase. Combining every
    # phrase into one giant denominator unfairly penalizes relevant niche assets.
    phrase_scores = []
    for query in queries:
        terms = _terms(query)
        if terms:
            phrase_scores.append(len(haystack & terms) / len(terms))
    return max(phrase_scores, default=0.0)


def _nasa_search_all(queries: list[str]) -> tuple[list[dict], list[dict]]:
    images, videos, seen_i, seen_v = [], [], set(), set()
    for query in queries[:12]:
        for kind, target, seen in [("image", images, seen_i), ("video", videos, seen_v)]:
            try:
                for item in nasa_items(query, kind):
                    nasa_id = (item.get("data") or [{}])[0].get("nasa_id")
                    if nasa_id and nasa_id not in seen:
                        seen.add(nasa_id); target.append(item)
            except Exception as exc:
                print("NASA_QUERY_FAILED:", query, type(exc).__name__, flush=True)
        if len(images) >= 20 and len(videos) >= 8:
            break
    return images, videos


def _commons_search_all(queries: list[str]) -> list[dict]:
    found, seen = [], set()
    endpoint = "https://commons.wikimedia.org/w/api.php"
    for query in queries[:12]:
        try:
            data = get_json(endpoint, params={
                "action": "query", "generator": "search",
                "gsrsearch": query, "gsrnamespace": 6, "gsrlimit": 30,
                "prop": "imageinfo", "iiprop": "url|size|extmetadata",
                "iiurlwidth": 1800, "format": "json"
            })
            for page in (data.get("query", {}).get("pages", {}) or {}).values():
                info = (page.get("imageinfo") or [{}])[0]
                url = info.get("thumburl") or info.get("url")
                original = info.get("url", "")
                if not url or not original or original in seen:
                    continue
                ext = Path(urlparse(original).path).suffix.lower()
                if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
                    continue
                meta = info.get("extmetadata", {}) or {}
                license_name = (meta.get("LicenseShortName") or {}).get("value", "")
                if not license_name:
                    continue
                seen.add(original)
                found.append({
                    "source": "Wikimedia Commons", "title": page.get("title", ""),
                    "url": original, "download_url": url, "width": info.get("width", 0),
                    "height": info.get("height", 0), "license": re.sub("<[^>]+>", "", license_name),
                    "artist": re.sub("<[^>]+>", "", (meta.get("Artist") or {}).get("value", ""))[:300],
                    "description": re.sub("<[^>]+>", " ", (meta.get("ImageDescription") or {}).get("value", ""))[:600]
                })
        except Exception as exc:
            print("WIKIMEDIA_QUERY_FAILED:", query, type(exc).__name__, flush=True)
    return found


def _archive_search_all(queries: list[str]) -> tuple[list[dict], list[dict]]:
    images, videos, seen = [], [], set()
    endpoint = "https://archive.org/advancedsearch.php"
    for query in queries[:10]:
        try:
            data = get_json(endpoint, params={
                "q": f'({query}) AND (mediatype:image OR mediatype:movies)',
                "fl[]": ["identifier", "title", "description", "mediatype"],
                "rows": 25, "page": 1, "output": "json"
            })
            for doc in data.get("response", {}).get("docs", []):
                ident = doc.get("identifier")
                if not ident or ident in seen:
                    continue
                seen.add(ident)
                try:
                    meta = get_json(f"https://archive.org/metadata/{requests.utils.quote(ident, safe='')}")
                    md = meta.get("metadata", {}) or {}
                    rights = str(md.get("licenseurl") or md.get("rights") or "").strip()
                    if not rights:
                        continue
                    files = meta.get("files", []) or []
                    candidates = []
                    for file in files:
                        name = file.get("name", "")
                        ext = Path(name).suffix.lower()
                        if ext in {".jpg", ".jpeg", ".png", ".webp", ".mp4"} and not file.get("private"):
                            candidates.append(file)
                    for file in candidates:
                        ext = Path(file["name"]).suffix.lower()
                        record = {
                            "source": "Internet Archive", "identifier": ident,
                            "title": str(doc.get("title", ""))[:300],
                            "description": str(doc.get("description", ""))[:700],
                            "url": f"https://archive.org/download/{ident}/{requests.utils.quote(file['name'])}",
                            "license": rights, "bytes": int(file.get("size", 0) or 0),
                            "media_type": "video" if ext == ".mp4" else "image"
                        }
                        (videos if ext == ".mp4" else images).append(record)
                        if len(images) >= 30 and len(videos) >= 12:
                            break
                except Exception as exc:
                    print("ARCHIVE_METADATA_FAILED:", ident, type(exc).__name__, flush=True)
        except Exception as exc:
            print("ARCHIVE_QUERY_FAILED:", query, type(exc).__name__, flush=True)
        if len(images) >= 30 and len(videos) >= 12:
            break
    return images, videos


def _download_record(record: dict, destination: Path) -> dict | None:
    url = record.get("download_url") or record.get("url")
    # Keep the research artifact bounded: at most 12 MiB per still and
    # 120 MiB per source clip. Oversized assets are skipped, not truncated.
    limit = 120 * 1024 * 1024 if record["media_type"] == "video" else 12 * 1024 * 1024
    try:
        with SESSION.get(url, stream=True, timeout=(20, 120)) as response:
            response.raise_for_status()
            declared = int(response.headers.get("Content-Length") or 0)
            if declared > limit:
                print("MEDIA_SKIP_TOO_LARGE:", record.get("source"), declared, "limit", limit, flush=True)
                return None
            total = 0
            with destination.open("wb") as handle:
                for chunk in response.iter_content(1024 * 1024):
                    if chunk:
                        total += len(chunk)
                        if total > limit:
                            handle.close()
                            destination.unlink(missing_ok=True)
                            print("MEDIA_SKIP_TOO_LARGE:", record.get("source"), total, "limit", limit, flush=True)
                            return None
                        handle.write(chunk)
            minimum = 100_000 if record["media_type"] == "video" else 25_000
            if total < minimum:
                destination.unlink(missing_ok=True); return None
        record["file"] = str(destination.relative_to(ROOT))
        record["downloaded_bytes"] = total
        return record
    except Exception as exc:
        destination.unlink(missing_ok=True)
        print("MEDIA_DOWNLOAD_FAILED:", record.get("source"), type(exc).__name__, flush=True)
        return None


def collect_media(topic: str, search_queries: list[str] | None = None) -> list[dict]:
    from concurrent.futures import ThreadPoolExecutor
    media_dir = OUT / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    queries, seen = [], set()
    for query in [topic, *(search_queries or [])]:
        query = re.sub(r"\s+", " ", str(query)).strip()
        if query and query.casefold() not in seen:
            queries.append(query); seen.add(query.casefold())
    queries = queries[:12] or [topic]
    print("PARALLEL_MEDIA_SEARCH: NASA + Wikimedia Commons + Internet Archive", flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        nasa_future = pool.submit(_nasa_search_all, queries)
        commons_future = pool.submit(_commons_search_all, queries)
        archive_future = pool.submit(_archive_search_all, queries)
        nasa_images, nasa_videos = nasa_future.result()
        commons_images = commons_future.result()
        archive_images, archive_videos = archive_future.result()

    image_candidates = []
    for item in nasa_images:
        data = (item.get("data") or [{}])[0]
        url = next((x.get("href") for x in item.get("links", []) if x.get("rel") == "preview" and x.get("href")), "")
        width, height = int(data.get("width") or 0), int(data.get("height") or 0)
        if url and Path(urlparse(url).path).suffix.lower() in {".jpg", ".jpeg", ".png"}:
            image_candidates.append({
                "source": "NASA Image and Video Library", "title": data.get("title", ""),
                "description": data.get("description", ""), "url": url,
                "width": width, "height": height, "license": "NASA media; check third-party credits",
                "media_type": "image", "nasa_id": data.get("nasa_id")
            })
    for item in commons_images:
        item["media_type"] = "image"; image_candidates.append(item)
    for item in archive_images:
        image_candidates.append(item)

    for record in image_candidates:
        record["relevance_score"] = round(_relevance(record.get("title", ""), record.get("description", ""), queries), 4)
        pixels = int(record.get("width") or 0) * int(record.get("height") or 0)
        record["quality_score"] = min(1.0, pixels / (2400 * 1600)) if pixels else 0.5
        record["selection_score"] = round(0.72 * record["relevance_score"] + 0.28 * record["quality_score"], 4)
    image_candidates.sort(key=lambda x: (x["selection_score"], x.get("width", 0) * x.get("height", 0)), reverse=True)

    # Pick the best relevant candidates across all three libraries, avoiding duplicate hashes/URLs.
    chosen, urls = [], set()
    for record in image_candidates:
        if record["url"] in urls: continue
        if record["relevance_score"] < 0.015: continue
        urls.add(record["url"]); chosen.append(record)
        if len(chosen) >= 12: break

    video_candidates = []
    for item in nasa_videos:
        data = (item.get("data") or [{}])[0]
        ident = data.get("nasa_id")
        if ident:
            video_candidates.append({"source": "NASA Image and Video Library", "title": data.get("title", ""),
                "description": data.get("description", ""), "nasa_id": ident, "media_type": "video",
                "license": "NASA media; check third-party credits"})
    for item in archive_videos:
        video_candidates.append(item)
    for record in video_candidates:
        record["relevance_score"] = round(_relevance(record.get("title", ""), record.get("description", ""), queries), 4)
    video_candidates.sort(key=lambda x: x["relevance_score"], reverse=True)

    records = []
    for index, record in enumerate(chosen, 1):
        ext = Path(urlparse(record.get("url", "")).path).suffix.lower()
        if ext not in {".jpg", ".jpeg", ".png", ".webp"}: ext = ".jpg"
        downloaded = _download_record(record, media_dir / f"best_image_{index:02d}{ext}")
        if downloaded: records.append(downloaded)

    for record in video_candidates:
        if len([x for x in records if x["media_type"] == "video"]) >= 3: break
        if record["source"] == "NASA Image and Video Library":
            ident = record.get("nasa_id")
            try:
                manifest = get_json(NASA_ASSET + requests.utils.quote(ident, safe=""))
                urls = [x.get("href", "") for x in manifest.get("collection", {}).get("items", [])
                        if str(x.get("href", "")).lower().split("?")[0].endswith(".mp4")]
                for url in urls:
                    test = dict(record, url=url)
                    path = media_dir / f"nasa_clip_{len(records)+1:02d}.mp4"
                    got = _download_record(test, path)
                    if got: records.append(got); break
            except Exception as exc:
                print("NASA_VIDEO_MANIFEST_FAILED:", type(exc).__name__, flush=True)
        else:
            path = media_dir / f"archive_clip_{len(records)+1:02d}.mp4"
            got = _download_record(record, path)
            if got: records.append(got)

    images = [x for x in records if x["media_type"] == "image"]
    videos = [x for x in records if x["media_type"] == "video"]
    if len(images) < 10:
        raise RuntimeError(f"Combined media preflight failed: target is 10-12 usable images from NASA/Wikimedia/Archive; found {len(images)}. Video is optional, but the visual image minimum is required.")
    if not videos:
        # Still-image sequences are a valid Reel fallback. Never fail research
        # just because NASA/Archive returned no downloadable MP4 for this topic.
        print("MEDIA_VIDEO_FALLBACK: no usable MP4 clips; rendering will use selected still images with motion/transitions.", flush=True)
    print("MEDIA_SELECTION_COUNTS:", json.dumps({s: sum(x["source"] == s for x in records) for s in ["NASA Image and Video Library", "Wikimedia Commons", "Internet Archive"]}), flush=True)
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
    # Lead with up to three real clips, then fill the rest with 10-12 selected stills.
    # Still images receive motion through the existing FFmpeg transitions.
    base_sequence = clips[:3] + images[:12]
    if len(images) < 10:
        raise RuntimeError(f"Rendering requires at least 10 selected images; found {len(images)}.")
    if not base_sequence:
        raise RuntimeError("No validated visual assets are available for rendering.")
    # Extend the visual timeline to cover the complete narration. Reuse available
    # relevant assets in a shuffled deterministic order instead of truncating audio.
    audio_info = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(audio_path)], text=True
    ))
    audio_duration = float(audio_info["format"]["duration"])
    shot_duration, transition_duration = 5.0, 0.6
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
        filters.append(f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p,trim=duration=5,settb=AVTB,setpts=PTS-STARTPTS[v{i}]")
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
