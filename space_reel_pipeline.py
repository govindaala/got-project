#!/usr/bin/env python3
"""Research and rank rights-aware NASA, Wikimedia Commons and Internet Archive media for Hindi science Reels.

This stage creates a science-news script and visual storyboard, then searches
rights-aware image/video libraries. Still images are a supported video fallback.
"""
from __future__ import annotations
import argparse, json, os, re, sys, time
from datetime import date, datetime, timezone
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
BRAVE_WEB_SEARCH = "https://search.brave.com"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "GOT-SpaceReels/1.0 (research and education)"})


def get_json(url: str, **kwargs):
    last = None
    for attempt in range(3):
        try:
            response = SESSION.get(url, timeout=45, **kwargs)
            response.raise_for_status()
            return response.json()
        except Exception as exc:
            last = exc
            print("HTTP_GET_RETRY:", attempt + 1, type(exc).__name__, str(exc)[:160], flush=True)
            if attempt < 2: time.sleep(10)
    raise RuntimeError(f"GET failed after 3 attempts: {url}") from last


def exa_topic(excluded_topics: list[str] | None = None) -> dict:
    key = os.getenv("EXA_AI", "").strip()
    if not key: raise RuntimeError("EXA_AI is missing; Exa is required for current science-topic discovery.")
    excluded = [str(x).strip() for x in (excluded_topics or []) if str(x).strip()][-80:]
    domains = "physics biology chemistry medicine climate earth science robotics AI materials energy neuroscience mathematics space astronomy"
    payload = {"query": f"latest important trending science research discoveries across {domains}; prioritize credible recent reporting and primary research; {date.today():%B %Y}. Avoid previously published topics: " + "; ".join(excluded[-30:]), "type": "auto", "numResults": 10, "contents": {"text": {"maxCharacters": 1600}}}
    last = None
    for attempt in range(3):
        try:
            response = SESSION.post(EXA_SEARCH, json=payload, headers={"x-api-key": key, "Content-Type": "application/json"}, timeout=60)
            response.raise_for_status()
            results = response.json().get("results", [])
            if not results: raise RuntimeError("Exa returned no current science results.")
            return {"results": [{"title": x.get("title",""), "url": x.get("url",""), "published_date": x.get("publishedDate"), "text": (x.get("text") or "")[:1600]} for x in results[:10]], "excluded_recent_topics": excluded[-30:]}
        except Exception as exc:
            last = exc; print("EXA_TOPIC_RETRY:", attempt + 1, type(exc).__name__, str(exc)[:180], flush=True)
            if attempt < 2: time.sleep(10)
    raise RuntimeError("Exa science-topic discovery failed after 3 attempts.") from last


def _gemini_client():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key: raise RuntimeError("GEMINI_API_KEY is missing.")
    return genai.Client(api_key=key)


def _gemini_models() -> list[str]:
    models = []
    for candidate in [os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"), "gemini-3.5-flash-lite", "gemini-3.5-flash"]:
        candidate = candidate.strip()
        if candidate and candidate not in models: models.append(candidate)
    return models


def _generate_json(prompt: str, label: str) -> tuple[dict, str]:
    client = _gemini_client()
    last = None
    for model in _gemini_models():
        for attempt in range(3):
            try:
                result = client.models.generate_content(model=model, contents=prompt, config=types.GenerateContentConfig(response_mime_type="application/json"))
                raw = (result.text or "").strip()
                if not raw: raise ValueError("Gemini returned an empty response.")
                return json.loads(raw), model
            except Exception as exc:
                last = exc
                status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                print(f"GEMINI_{label}_FAILED:", model, "attempt", attempt + 1, "status", status, type(exc).__name__, str(exc)[:180], flush=True)
                if attempt < 2: time.sleep(10)
                else: break
    raise RuntimeError(f"Gemini {label} failed on all configured fallback models.") from last


def _normal_topic(value: str) -> str:
    stopwords = {"the", "and", "for", "with", "from", "into", "new", "latest", "study", "research", "scientists", "science", "discovery", "breakthrough", "reveals", "finds", "found"}
    words = re.findall(r"[a-z0-9]+|[\u0900-\u097f]+", (value or "").casefold())
    return " ".join(x for x in words if x not in stopwords)


def _topic_is_duplicate(topic: str, history: list[dict] | list[str]) -> bool:
    normalized = _normal_topic(topic)
    current = set(normalized.split())
    if not current: return False
    for item in history:
        old = item if isinstance(item, str) else str(item.get("topic", "") + " " + item.get("title", ""))
        old_normalized = _normal_topic(old)
        previous = set(old_normalized.split())
        shared = len(current & previous)
        overlap = shared / max(1, min(len(current), len(previous)))
        # Exact short titles are duplicates; fuzzy matches need at least three
        # meaningful shared terms to avoid blocking unrelated stories in one field.
        if normalized == old_normalized or (shared >= 3 and overlap >= 0.75):
            print("PUBLISHED_TOPIC_DUPLICATE_BLOCKED:", topic, "matches", old, flush=True)
            return True
    return False


def make_script(research: dict, published_history: list[dict] | None = None) -> dict:
    history = published_history or []
    excluded = [str(x.get("topic", "")) for x in history if isinstance(x, dict)]
    prompt = (
        "आप अनुभवी हिंदी विज्ञान पत्रकार और IndicF5-अनुकूल कथावाचक हैं। चैनल केवल अंतरिक्ष नहीं, पूरे विज्ञान क्षेत्र की ताज़ा खबरें कवर करता है: भौतिकी, जीवविज्ञान, चिकित्सा, रसायन, जलवायु, पृथ्वी-विज्ञान, रोबोटिक्स, कृत्रिम बुद्धिमत्ता, ऊर्जा, सामग्री-विज्ञान, गणित और अंतरिक्ष विज्ञान। शोध में सबसे नया, महत्वपूर्ण और दर्शकों के लिए उपयोगी विषय चुनें। "
        "IndicF5 के लिए ऐसी स्वाभाविक हिंदी narration लिखें जिसकी अवधि विषय के अनुसार हो; कोई अधिकतम समय या शब्द-सीमा नहीं है। कम से कम 125 शब्द। कोई अधिकतम शब्द-सीमा नहीं। विषय की जटिलता और जरूरी तथ्यों के अनुसार जितनी narration स्वाभाविक रूप से आवश्यक हो उतनी लिखें; केवल शब्द बढ़ाने के लिए दोहराव न करें। छोटे वाक्य, आमतौर पर 8-14 शब्द; सरल बोलचाल की देवनागरी हिंदी; एक वाक्य में एक विचार। कठिन संयुक्ताक्षर, लंबे अंग्रेज़ी शब्द, अंग्रेज़ी संक्षिप्त रूप, कोष्ठक, स्लैश, इमोजी, बुलेट और दृश्य निर्देश न लिखें। वैज्ञानिक नामों का आसान देवनागरी उच्चारण दें। अंक, तारीख और इकाइयाँ शब्दों में लिखें। अनावश्यक अल्पविराम न लगाएँ। "
        "स्थापित तथ्य, वैज्ञानिक सिद्धांत, परिकल्पना और शुरुआती/अप्रमाणित शोध को स्पष्ट रूप से अलग करें; hypothesis को सिद्ध तथ्य न बताएं। शोध से बाहर तथ्य न गढ़ें। हुक, सरल व्याख्या और यादगार निष्कर्ष रखें। "
        "पहले प्रकाशित विषयों को दोबारा न चुनें, उसी घटना को नए शब्दों में भी न दोहराएँ। JSON लौटाएँ: topic, title (80 अक्षर तक), narration (कम से कम 125 शब्द; कोई अधिकतम सीमा नहीं), caption, hashtags (5-8), source_notes, source_urls (केवल दिए स्रोत), visual_search_queries (खाली array)। Research: "
        + json.dumps(research, ensure_ascii=False) + "\nपहले प्रकाशित विषय: " + json.dumps(excluded[-80:], ensure_ascii=False)
    )
    last = None
    for correction in range(3):
        try:
            obj, model = _generate_json(prompt, "SCRIPT")
            if any(not str(obj.get(k, "")).strip() for k in ("topic", "title", "narration", "caption")):
                raise ValueError("Gemini script JSON is missing required fields.")
            words = len(obj["narration"].split())
            if words < 125: raise ValueError(f"IndicF5 narration must contain at least 125 words; got {words}. There is no maximum word limit.")
            sentences = [x.strip() for x in re.split(r"(?<=[।?!])\s*", obj["narration"]) if x.strip()]
            longest_sentence = max((len(x.split()) for x in sentences), default=0)
            if longest_sentence > 20: raise ValueError(f"IndicF5 sentence too long: {longest_sentence} words; keep each sentence at 8-14 words and never over 20.")
            if _topic_is_duplicate(obj["topic"], history): raise ValueError("Gemini selected a previously published or near-duplicate topic.")
            if not isinstance(obj.get("hashtags"), list): raise ValueError("hashtags must be a JSON array.")
            obj["model_used"] = model
            obj["narration_word_count"] = words
            obj["tts_style"] = "Hindi conversational; short 8-14 word sentences; simple Devanagari pronunciation; numbers written as words"
            print("SCRIPT_VALIDATED:", words, "words; model:", model, flush=True)
            return obj
        except Exception as exc:
            last = exc; print("SCRIPT_VALIDATION_RETRY:", correction + 1, type(exc).__name__, str(exc)[:200], flush=True)
            prompt += "\nपिछला उत्तर स्वीकार नहीं हुआ: " + str(exc)[:240] + ". उसी शोध से सही JSON और कम से कम 125 शब्द की आसान IndicF5 narration फिर से दें। कोई अधिकतम शब्द-सीमा नहीं है।"
            if correction < 2: time.sleep(10)
    raise RuntimeError("Gemini could not produce a valid, non-duplicate IndicF5 script after 3 correction attempts.") from last


def _fallback_visual_plan(script: dict, research: dict) -> dict:
    """Build a valid usable storyboard locally when Gemini is unavailable or malformed."""
    narration = str(script.get("narration", "")).strip()
    sentences = [s.strip() for s in re.split(r"(?<=[।?!])\\s*", narration) if s.strip()]
    if not sentences:
        sentences = [narration or str(script.get("title", "Science discovery"))]
    topic = str(script.get("topic") or script.get("title") or "science research").strip()
    source_titles = [str(x.get("title", "")).strip() for x in research.get("results", []) if isinstance(x, dict) and x.get("title")]
    base = source_titles[0] if source_titles else topic
    # Distribute the complete narration across 15 scenes without dropping its ending.
    scene_count = 15
    chunks = []
    for i in range(scene_count):
        start = round(i * len(sentences) / scene_count)
        end = round((i + 1) * len(sentences) / scene_count)
        excerpt = " ".join(sentences[start:end]).strip()
        if not excerpt:
            excerpt = sentences[min(start, len(sentences)-1)]
        chunks.append(excerpt)
    scenes, image_queries, video_queries = [], [], []
    for i, excerpt in enumerate(chunks):
        asset_type = "video" if i < 3 else "image"
        # Prefer source-specific English titles when available; use narration excerpts
        # only as a secondary clue so the fallback still targets the actual discovery.
        query_seed = base if base.casefold() != topic.casefold() else topic
        query = f"{query_seed} {topic} scientific research visual scene {i+1}"
        alternates = [f"{query_seed} science illustration scene {i+1}", f"{query_seed} experiment laboratory research visual"]
        scene = {
            "scene_no": i + 1, "narration_excerpt": excerpt,
            "asset_type": asset_type, "search_query": query,
            "alternate_search_queries": alternates,
            "visual_description": f"Relevant science visual illustrating: {excerpt[:240]}",
            "illustrative": True, "duration_seconds": 6
        }
        scenes.append(scene)
        if asset_type == "video": video_queries.append(query)
        else: image_queries.append(query)
    fallback_queries = list(dict.fromkeys(
        [f"{topic} scientific research photographs", f"{base} research laboratory",
         f"{topic} scientific illustration", f"{topic} experiment footage",
         f"{topic} microscopy or data visualization", f"{base} university research",
         f"{topic} educational animation", f"{topic} scientific equipment"]
    ))
    return {
        "scenes": scenes, "image_search_queries": image_queries,
        "video_search_queries": video_queries, "fallback_search_queries": fallback_queries,
        "model_used": "local_storyboard_fallback",
        "fallback_reason": "Gemini storyboard unavailable or returned invalid JSON structure"
    }


def make_visual_plan(script: dict, research: dict, correction: str = "") -> dict:
    prompt = (
        "आप अनुभवी science-Reel video editor और visual researcher हैं। स्वीकृत हिंदी narration बदले बिना vertical 9:16 का दृश्य storyboard, जिसकी अवधि पूरी narration को कवर करे बनाइए। विषय की जटिलता, narration की लंबाई, दृश्य बदलाव और दर्शकों की समझ के अनुसार स्वयं तय करें कि कितने still-image scenes और कितने video-clip scenes चाहिए। इमेज या वीडियो की कोई पूर्व-निर्धारित संख्या नहीं है; 8, 12, 15 या जितनी संख्या कहानी के लिए उचित हो चुनें। शुरुआत में जरूरत के अनुसार छोटे video shots रखें और narration के महत्वपूर्ण हिस्सों में images तथा clips का संतुलित उपयोग करें। हर दृश्य narration के उसी हिस्से से जुड़ा हो; असंबंधित space imagery न डालें। वास्तविक फुटेज/तस्वीर न मिले तो साफ तौर पर illustrative/animation/concept-art दृश्य सुझाएँ; कल्पनात्मक चित्र को वास्तविक वैज्ञानिक फोटो या प्रमाण न बताएं। "
        "हर scene में scene_no, narration_excerpt, asset_type (image/video), search_query, alternate_search_queries, visual_description, illustrative, duration_seconds दें। image_search_queries में हर image scene का एक सटीक English keyword query और video_search_queries में हर video scene का एक query दें; इन arrays की संख्या scenes की चुनी हुई संख्या से मेल खानी चाहिए। fallback_search_queries कम से कम 8 दें। scenes की संख्या आप स्वयं तय करें; कोई fixed minimum/maximum नहीं। JSON object लौटाएँ। Approved script: "
        + json.dumps(script, ensure_ascii=False) + "\nResearch: " + json.dumps(research, ensure_ascii=False)
        + (("\nपहली media खोज में पर्याप्त matching assets नहीं मिले। keywords व्यापक और अलग बनाएं: " + correction) if correction else "")
    )
    last = None
    for attempt in range(3):
        try:
            raw_plan, model = _generate_json(prompt, "VISUAL_PLAN")
            # Some Gemini responses are a bare scene array instead of the requested object.
            if isinstance(raw_plan, list):
                raw_plan = {"scenes": raw_plan}
            if not isinstance(raw_plan, dict):
                raise ValueError(f"Storyboard JSON must be an object or scene array, got {type(raw_plan).__name__}.")
            plan = raw_plan
            scenes = plan.get("scenes", [])
            if not isinstance(scenes, list):
                raise ValueError("Storyboard scenes must be an array.")
            scenes = [x for x in scenes if isinstance(x, dict)]
            plan["scenes"] = scenes
            # The scene list is authoritative: derive one query per scene so
            # missing or malformed summary arrays cannot invalidate Gemini's plan.
            images = [x.get("search_query", "") for x in scenes if x.get("asset_type") == "image"]
            videos = [x.get("search_query", "") for x in scenes if x.get("asset_type") == "video"]
            images = [str(x).strip() for x in images if str(x).strip()]
            videos = [str(x).strip() for x in videos if str(x).strip()]
            image_scenes = sum(x.get("asset_type") == "image" for x in scenes)
            video_scenes = sum(x.get("asset_type") == "video" for x in scenes)
            if not scenes:
                raise ValueError("Storyboard must contain at least one scene.")
            if image_scenes < 1:
                raise ValueError("Storyboard must include at least one image scene.")
            if len(images) != image_scenes:
                raise ValueError(f"Image query count ({len(images)}) must match Gemini's image scene count ({image_scenes}).")
            if len(videos) != video_scenes:
                raise ValueError(f"Video query count ({len(videos)}) must match Gemini's video scene count ({video_scenes}).")
            plan["image_search_queries"] = images
            plan["video_search_queries"] = videos
            if not isinstance(plan.get("fallback_search_queries"), list):
                plan["fallback_search_queries"] = []
            plan["model_used"] = model
            return plan
        except Exception as exc:
            last = exc
            print("VISUAL_PLAN_VALIDATION_RETRY:", attempt + 1, type(exc).__name__, str(exc)[:180], flush=True)
            # _generate_json already exhausted all model fallbacks with fixed waits.
            # Do not repeat the same provider outage three more times.
            if isinstance(exc, RuntimeError) and "failed on all configured fallback models" in str(exc):
                break
            prompt += "\nStoryboard त्रुटि: " + str(exc)[:200] + ". JSON object में सही गिनतियाँ और scenes array दें।"
            if attempt < 2: time.sleep(10)
    print("VISUAL_PLAN_LOCAL_FALLBACK_ACTIVATED:", type(last).__name__ if last else "unknown", str(last)[:200] if last else "", flush=True)
    return _fallback_visual_plan(script, research)




def load_published_history() -> list[dict]:
    token = os.getenv("GH_HISTORY_TOKEN") or os.getenv("GITHUB_TOKEN", "")
    repo = os.getenv("GITHUB_REPOSITORY", "govindaala/got-project")
    if not token: raise RuntimeError("GITHUB_TOKEN is required to read published-topic history.")
    url = f"https://api.github.com/repos/{repo}/contents/data/published_science_topics.json"
    response = requests.get(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}, params={"ref": "main"}, timeout=30)
    if response.status_code == 404:
        history = []
    else:
        response.raise_for_status()
        import base64
        data = json.loads(base64.b64decode(response.json().get("content", "")).decode("utf-8"))
        history = data.get("published", []) if isinstance(data, dict) else []

    # Best-effort first-run/backfill: include Page videos already published
    # outside this workflow so old topics are not accidentally repeated.
    fb_token = os.getenv("FB_TOKEN", "").strip()
    page_id = os.getenv("FB_PAGE_ID", "300322056968342").strip()
    if fb_token and page_id:
        try:
            endpoint = f"https://graph.facebook.com/v27.0/{page_id}/videos"
            params = {"fields": "id,title,description,created_time", "limit": 100, "access_token": fb_token}
            known_ids = {str(x.get("facebook_video_id")) for x in history if isinstance(x, dict)}
            imported = 0
            for page_no in range(5):
                page_response = requests.get(endpoint, params=params, timeout=30)
                page_response.raise_for_status()
                payload = page_response.json()
                for item in payload.get("data", []):
                    video_id = str(item.get("id", ""))
                    if not video_id or video_id in known_ids: continue
                    title = str(item.get("title") or "").strip()
                    caption = str(item.get("description") or "").strip()
                    topic_text = title or caption[:500]
                    if not topic_text: continue
                    history.append({"topic": topic_text, "title": title, "published_at": item.get("created_time", ""),
                                    "facebook_video_id": video_id, "source_urls": [], "history_source": "existing_facebook_page"})
                    known_ids.add(video_id); imported += 1
                next_url = (payload.get("paging") or {}).get("next")
                if not next_url: break
                endpoint, params = next_url, {}
            print("EXISTING_FACEBOOK_PAGE_VIDEOS_IMPORTED_TO_DEDUP_CONTEXT:", imported, flush=True)
        except Exception as exc:
            print("FACEBOOK_HISTORY_BACKFILL_WARNING: existing Page videos could not be read; using repository history only:", type(exc).__name__, str(exc)[:180], flush=True)
    print("PUBLISHED_TOPIC_HISTORY_TOTAL:", len(history), flush=True)
    return history


def record_published_topic(script: dict, facebook_video_id: str) -> None:
    token = os.getenv("GH_HISTORY_TOKEN") or os.getenv("GITHUB_TOKEN", "")
    repo = os.getenv("GITHUB_REPOSITORY", "govindaala/got-project")
    if not token: raise RuntimeError("GITHUB_TOKEN is required to save published-topic history.")
    import base64
    url = f"https://api.github.com/repos/{repo}/contents/data/published_science_topics.json"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    for attempt in range(3):
        current = requests.get(url, headers=headers, params={"ref": "main"}, timeout=30)
        if current.status_code == 404:
            state, sha = {"published": []}, None
        else:
            current.raise_for_status()
            payload = current.json()
            state = json.loads(base64.b64decode(payload.get("content", "")).decode("utf-8"))
            sha = payload.get("sha")
        history = state.setdefault("published", [])
        if _topic_is_duplicate(script.get("topic", ""), history):
            print("PUBLISHED_TOPIC_HISTORY_ALREADY_CONTAINS_TOPIC", script.get("topic"), flush=True)
            return
        history.append({
            "topic": script.get("topic", ""), "title": script.get("title", ""),
            "published_at": datetime.now(timezone.utc).isoformat(),
            "facebook_video_id": facebook_video_id,
            "source_urls": script.get("source_urls", [])
        })
        state["published"] = history
        body = {"message": "Record published science Reel topic", "content": base64.b64encode(json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii"), "branch": "main"}
        if sha: body["sha"] = sha
        saved = requests.put(url, headers=headers, json=body, timeout=30)
        if saved.status_code in (409, 422) and attempt < 2:
            print("TOPIC_HISTORY_WRITE_CONFLICT_RETRY:", attempt + 1, flush=True)
            time.sleep(10)
            continue
        saved.raise_for_status()
        print("PUBLISHED_TOPIC_HISTORY_SAVED:", script.get("topic"), "facebook_video_id:", facebook_video_id, flush=True)
        return
    raise RuntimeError("Could not persist published topic history after 3 attempts.")


def discover_unique_script(published_history: list[dict] | None = None) -> tuple[dict, dict]:
    history = published_history or []
    last = None
    for attempt in range(3):
        try:
            research = exa_topic([str(x.get("topic", "")) for x in history if isinstance(x, dict)])
            return research, make_script(research, history)
        except Exception as exc:
            last = exc; print("TOPIC_DISCOVERY_RETRY:", attempt + 1, type(exc).__name__, str(exc)[:200], flush=True)
            if attempt < 2: time.sleep(10)
    raise RuntimeError("Could not discover a new science topic and valid narration after 3 rounds.") from last

def nasa_items(query: str, media_type: str, page: int = 1):
    data = get_json(NASA_SEARCH, params={"q": query, "media_type": media_type, "page_size": 100, "page": page})
    collection = data.get("collection", {})
    return collection.get("items", []), int(collection.get("metadata", {}).get("total_pages", 1) or 1)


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
    for query in queries:
        for kind, target, seen in [("image", images, seen_i), ("video", videos, seen_v)]:
            try:
                page = 1
                while True:
                    items, total_pages = nasa_items(query, kind, page)
                    for item in items:
                        nasa_id = (item.get("data") or [{}])[0].get("nasa_id")
                        if nasa_id and nasa_id not in seen:
                            seen.add(nasa_id); target.append(item)
                    if not items or page >= total_pages: break
                    page += 1
            except Exception as exc:
                print("NASA_QUERY_FAILED:", query, type(exc).__name__, str(exc)[:150], flush=True)
    print("NASA_SEARCH_TOTALS:", len(images), "images;", len(videos), "videos", flush=True)
    return images, videos


def _commons_search_all(queries: list[str]) -> tuple[list[dict], list[dict]]:
    images, videos, seen = [], [], set()
    endpoint = "https://commons.wikimedia.org/w/api.php"
    image_exts, video_exts = {".jpg", ".jpeg", ".png", ".webp"}, {".mp4", ".webm", ".ogv", ".ogg", ".mov"}
    for query in queries:
        try:
            params = {"action": "query", "generator": "search", "gsrsearch": query,
                      "gsrnamespace": 6, "gsrlimit": 50, "prop": "imageinfo",
                      "iiprop": "url|size", "iiurlwidth": 2200, "format": "json"}
            while True:
                data = get_json(endpoint, params=params)
                for page in (data.get("query", {}).get("pages", {}) or {}).values():
                    info = (page.get("imageinfo") or [{}])[0]
                    original = info.get("url", "")
                    if not original or original in seen: continue
                    ext = Path(urlparse(original).path).suffix.lower()
                    if ext not in image_exts | video_exts: continue
                    seen.add(original)
                    kind = "video" if ext in video_exts else "image"
                    record = {"source": "Wikimedia Commons", "title": page.get("title", ""),
                              "url": original, "download_url": original, "width": info.get("width", 0),
                              "height": info.get("height", 0), "license": "Search result",
                              "description": page.get("title", ""), "media_type": kind}
                    (videos if kind == "video" else images).append(record)
                more = data.get("continue")
                if not more: break
                params = {**params, **more}
        except Exception as exc:
            print("WIKIMEDIA_QUERY_FAILED:", query, type(exc).__name__, str(exc)[:150], flush=True)
    print("WIKIMEDIA_TOTALS:", len(images), "images;", len(videos), "videos", flush=True)
    return images, videos


def _archive_search_all(queries: list[str]) -> tuple[list[dict], list[dict]]:
    images, videos, seen = [], [], set()
    endpoint = "https://archive.org/advancedsearch.php"
    for query in queries:
        page = 1
        while True:
            try:
                data = get_json(endpoint, params={
                    "q": f'({query}) AND (mediatype:image OR mediatype:movies)',
                    "fl[]": ["identifier", "title", "description", "mediatype"],
                    "rows": 100, "page": page, "output": "json"
                })
                docs = data.get("response", {}).get("docs", [])
                for doc in docs:
                    ident = doc.get("identifier")
                    if not ident or ident in seen: continue
                    seen.add(ident)
                    try:
                        meta = get_json(f"https://archive.org/metadata/{requests.utils.quote(ident, safe='')}")
                        image_exts, video_exts = {".jpg", ".jpeg", ".png", ".webp"}, {".mp4", ".webm", ".ogv", ".mov"}
                        for file in (meta.get("files", []) or []):
                            name = file.get("name", "")
                            ext = Path(name).suffix.lower()
                            if ext not in image_exts | video_exts or file.get("private"): continue
                            kind = "video" if ext in video_exts else "image"
                            record = {"source": "Internet Archive", "identifier": ident,
                                      "title": str(doc.get("title", ""))[:300],
                                      "description": str(doc.get("description", ""))[:700],
                                      "url": f"https://archive.org/download/{ident}/{requests.utils.quote(name)}",
                                      "license": "Search result", "bytes": int(file.get("size", 0) or 0), "media_type": kind}
                            (videos if kind == "video" else images).append(record)
                    except Exception as exc:
                        print("ARCHIVE_METADATA_FAILED:", ident, type(exc).__name__, str(exc)[:130], flush=True)
                if len(docs) < 100: break
                page += 1
            except Exception as exc:
                print("ARCHIVE_QUERY_FAILED:", query, type(exc).__name__, str(exc)[:150], flush=True)
                break
    print("ARCHIVE_TOTALS:", len(images), "images;", len(videos), "videos", flush=True)
    return images, videos


def _brave_browser_search_all(queries: list[str]) -> tuple[list[dict], list[dict]]:
    """Sequentially search public image/video pages across multiple engines; keep every usable result."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        print("BROWSER_SEARCH_UNAVAILABLE:", type(exc).__name__, str(exc)[:160], flush=True)
        return [], []

    # Each engine is attempted in order. A 429, CAPTCHA, or page error only
    # skips that engine; the next engine and the public media libraries continue.
    engines = [
        ("Brave", "https://search.brave.com/images?q={q}", "https://search.brave.com/videos?q={q}", ("search.brave.com",)),
        ("Bing", "https://www.bing.com/images/search?q={q}", "https://www.bing.com/videos/search?q={q}", ("bing.com",)),
        ("Yahoo", "https://images.search.yahoo.com/search/images?p={q}", "https://video.search.yahoo.com/search/video?p={q}", ("yahoo.com",)),
        ("Google", "https://www.google.com/search?tbm=isch&q={q}", "https://www.google.com/search?tbm=vid&q={q}", ("google.com",)),
        ("DuckDuckGo", "https://duckduckgo.com/?iax=images&ia=images&q={q}", "https://duckduckgo.com/?iax=videos&ia=videos&q={q}", ("duckduckgo.com",)),
        ("Ecosia", "https://www.ecosia.org/images?q={q}", "https://www.ecosia.org/videos?q={q}", ("ecosia.org",)),
        ("Qwant", "https://www.qwant.com/?t=images&q={q}", "https://www.qwant.com/?t=videos&q={q}", ("qwant.com",)),
        ("Yandex", "https://yandex.com/images/search?text={q}", "https://yandex.com/video/search?text={q}", ("yandex.com",)),
        ("Mojeek", "https://www.mojeek.com/search?q={q}+images", "https://www.mojeek.com/search?q={q}+videos", ("mojeek.com",)),
        ("Startpage", "https://www.startpage.com/sp/search?query={q}+images", "https://www.startpage.com/sp/search?query={q}+videos", ("startpage.com",)),
        ("Yep", "https://yep.com/web?q={q}+images", "https://yep.com/web?q={q}+videos", ("yep.com",)),
        ("You.com", "https://you.com/search?q={q}+images", "https://you.com/search?q={q}+videos", ("you.com",)),
    ]
    images, videos, seen_images, seen_videos = [], [], set(), set()
    capture_dir = OUT / "media" / "browser_captures"
    capture_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1440, "height": 1100})
        page.set_default_navigation_timeout(18000)
        # A topic query plus three storyboard queries per engine keeps sequential fallback within the 30-minute research job.
        # There is no cap on the number of assets collected from those result pages.
        engine_queries = queries[:4]
        print("MULTI_ENGINE_QUERY_SET:", len(engine_queries), "queries per engine; all returned assets retained", flush=True)
        for engine_name, image_template, video_template, engine_domains in engines:
            engine_images_before, engine_videos_before = len(images), len(videos)
            engine_blocked = False
            print("BROWSER_SEARCH_ENGINE_START:", engine_name, flush=True)
            for query in engine_queries:
                q = re.sub(r"\s+", " ", f"{query} Creative Commons CC0 open source").strip()[:350]
                encoded = requests.utils.quote(q)
                for kind, template in (("images", image_template), ("videos", video_template)):
                    if engine_blocked:
                        break
                    try:
                        url = template.format(q=encoded)
                        print("BROWSER_SEARCH_REQUEST:", engine_name, kind, q[:120], flush=True)
                        response = page.goto(url, wait_until="domcontentloaded", timeout=18000)
                        page.wait_for_timeout(1200)
                        status = response.status if response else 0
                        if status == 429:
                            print("BROWSER_SEARCH_RATE_LIMITED:", engine_name, kind, "HTTP 429; skipping this engine", flush=True)
                            engine_blocked = True
                            break
                        if status >= 400:
                            print("BROWSER_SEARCH_HTTP_STATUS:", engine_name, kind, status, flush=True)
                            continue
                        page_text = (page.title() or "") + " " + (page.url or "")
                        if re.search(r"captcha|unusual traffic|verify you are human|robot check", page_text, re.I):
                            print("BROWSER_SEARCH_CHALLENGE:", engine_name, kind, "skipping this engine", flush=True)
                            engine_blocked = True
                            break

                        if kind == "images":
                            rows = page.locator("img").evaluate_all("""els => els.map(e => ({
                                src:e.currentSrc || e.src || e.getAttribute('data-src') || e.getAttribute('data-original') || '',
                                alt:e.alt || '', width:e.naturalWidth || 0, height:e.naturalHeight || 0
                            }))""")
                            for row in rows:
                                src = str(row.get("src") or "")
                                width, height = int(row.get("width") or 0), int(row.get("height") or 0)
                                if not src.startswith(("http://", "https://")) or width < 500 or height < 350 or src in seen_images:
                                    continue
                                if any(domain in urlparse(src).netloc.lower() for domain in engine_domains):
                                    continue
                                seen_images.add(src)
                                item = {"source": f"{engine_name} Browser Image Search", "title": str(row.get("alt") or q)[:300],
                                    "description": str(row.get("alt") or q)[:500], "url": src, "download_url": src,
                                    "width": width, "height": height, "license": "Search result", "media_type": "image"}
                                if width >= 1200 and height >= 700:
                                    try:
                                        idx = page.locator("img").evaluate_all("(els, target) => els.findIndex(e => (e.currentSrc || e.src) === target)", src)
                                        if idx >= 0:
                                            path = capture_dir / f"{engine_name.lower().replace(' ', '_')}_visible_{len(images)+1:05d}.png"
                                            page.locator("img").nth(idx).screenshot(path=str(path), timeout=10000)
                                            if path.is_file() and path.stat().st_size > 20000:
                                                item["local_capture"] = str(path.relative_to(ROOT))
                                    except Exception as cap_exc:
                                        print("BROWSER_IMAGE_CAPTURE_SKIPPED:", engine_name, type(cap_exc).__name__, flush=True)
                                images.append(item)
                        else:
                            rows = page.locator("a[href]").evaluate_all("""els => els.map(a => ({
                                href:a.href, text:(a.innerText || a.getAttribute('aria-label') || '').trim(),
                                title:a.title || '', imgAlt:(a.querySelector('img')?.alt || '')
                            }))""")
                            for row in rows:
                                href = str(row.get("href") or "")
                                label = " ".join([str(row.get("text") or ""), str(row.get("title") or ""), str(row.get("imgAlt") or "")]).strip()
                                if not href.startswith(("http://", "https://")) or not label or href in seen_videos:
                                    continue
                                host = urlparse(href).netloc.lower()
                                if any(domain in host for domain in engine_domains):
                                    continue
                                if re.search(r"^(mailto:|javascript:)", href, re.I):
                                    continue
                                seen_videos.add(href)
                                videos.append({"source": f"{engine_name} Browser Video Search", "title": label[:300],
                                    "description": label[:700] or q, "url": href, "download_url": href,
                                    "license": "Search result", "media_type": "video"})
                    except Exception as exc:
                        print("BROWSER_SEARCH_FAILED:", engine_name, kind, q[:100], type(exc).__name__, str(exc)[:150], flush=True)
                        continue
            print("BROWSER_SEARCH_ENGINE_TOTALS:", engine_name, len(images)-engine_images_before, "images;", len(videos)-engine_videos_before, "video pages", flush=True)
        browser.close()
    print("MULTI_ENGINE_BROWSER_TOTALS:", len(images), "images;", len(videos), "video pages", flush=True)
    return images, videos

def _brave_image_search_all(queries: list[str]) -> list[dict]:
    return _brave_browser_search_all(queries)[0]


def _brave_video_search_all(queries: list[str]) -> list[dict]:
    return _brave_browser_search_all(queries)[1]


def _download_record(record: dict, destination: Path) -> dict | None:
    url = record.get("download_url") or record.get("url")
    limit = 120 * 1024 * 1024 if record["media_type"] == "video" else 12 * 1024 * 1024
    last = None
    if record["media_type"] == "video" and Path(urlparse(url).path).suffix.lower() not in {".mp4", ".webm", ".ogv", ".mov", ".m4v"}:
        try:
            import subprocess
            destination.parent.mkdir(parents=True, exist_ok=True)
            template = str(destination.with_suffix(".%(ext)s"))
            subprocess.run(["python", "-m", "yt_dlp", "--no-warnings", "--no-playlist",
                "-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*/b",
                "--merge-output-format", "mp4", "-o", template, url], check=True, timeout=240)
            produced = next((x for x in destination.parent.glob(destination.stem + ".*")
                             if x.is_file() and x.suffix.lower() in {".mp4", ".webm", ".mkv", ".mov"}), None)
            if produced and produced.stat().st_size >= 100_000:
                if produced != destination: produced.replace(destination)
                record["file"] = str(destination.relative_to(ROOT))
                record["downloaded_bytes"] = destination.stat().st_size
                return record
        except Exception as exc:
            print("VIDEO_PAGE_DOWNLOAD_FAILED:", type(exc).__name__, str(exc)[:180], flush=True)

    for attempt in range(3):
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
                                destination.unlink(missing_ok=True)
                                print("MEDIA_SKIP_TOO_LARGE:", record.get("source"), total, "limit", limit, flush=True)
                                return None
                            handle.write(chunk)
                minimum = 100_000 if record["media_type"] == "video" else 25_000
                if total < minimum:
                    raise ValueError(f"Downloaded media too small: {total} bytes")
            record["file"] = str(destination.relative_to(ROOT))
            record["downloaded_bytes"] = total
            return record
        except Exception as exc:
            last = exc
            destination.unlink(missing_ok=True)
            print("MEDIA_DOWNLOAD_RETRY:", record.get("source"), attempt + 1, type(exc).__name__, str(exc)[:150], flush=True)
            if attempt < 2: time.sleep(10)
    print("MEDIA_DOWNLOAD_GAVE_UP:", record.get("title", ""), type(last).__name__ if last else "unknown", flush=True)
    return None


def collect_media(topic: str, search_queries: list[str] | None = None, desired_image_count: int = 10, desired_video_count: int = 3) -> list[dict]:
    from concurrent.futures import ThreadPoolExecutor
    media_dir = OUT / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    queries, seen = [], set()
    for query in [topic, *(search_queries or [])]:
        query = re.sub(r"\s+", " ", str(query)).strip()
        if query and query.casefold() not in seen:
            queries.append(query); seen.add(query.casefold())
    queries = queries or [topic]
    print("SEQUENTIAL_MULTI_ENGINE_MEDIA_SEARCH: Brave -> Bing -> Yahoo -> Google -> DuckDuckGo -> Ecosia -> Qwant -> Yandex -> Mojeek -> Startpage -> Yep -> You.com; then NASA + Wikimedia Commons + Internet Archive", flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        brave_future = pool.submit(_brave_browser_search_all, queries)
        nasa_future = pool.submit(_nasa_search_all, queries)
        commons_future = pool.submit(_commons_search_all, queries)
        archive_future = pool.submit(_archive_search_all, queries)
        brave_images, brave_videos = brave_future.result()
        nasa_images, nasa_videos = nasa_future.result()
        commons_images, commons_videos = commons_future.result()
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
    for item in brave_images:
        image_candidates.append(item)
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

    # Keep every relevant candidate; do not cap by storyboard image count.
    chosen, urls = [], set()
    for record in image_candidates:
        if record["url"] in urls: continue
        if record["relevance_score"] < 0.015: continue
        urls.add(record["url"]); chosen.append(record)

    video_candidates = []
    for item in nasa_videos:
        data = (item.get("data") or [{}])[0]
        ident = data.get("nasa_id")
        if ident:
            video_candidates.append({"source": "NASA Image and Video Library", "title": data.get("title", ""),
                "description": data.get("description", ""), "nasa_id": ident, "media_type": "video",
                "license": "NASA media; check third-party credits"})
    for item in commons_videos:
        video_candidates.append(item)
    for item in archive_videos:
        video_candidates.append(item)
    for item in brave_videos:
        video_candidates.append(item)
    for record in video_candidates:
        record["relevance_score"] = round(_relevance(record.get("title", ""), record.get("description", ""), queries), 4)
    video_candidates = [x for x in video_candidates if x["relevance_score"] >= 0.015]
    video_candidates.sort(key=lambda x: x["relevance_score"], reverse=True)

    records = []
    for index, record in enumerate(chosen, 1):
        if record.get("local_capture"):
            capture = ROOT / record["local_capture"]
            if capture.is_file() and capture.stat().st_size > 20_000:
                record["file"] = record["local_capture"]
                record["downloaded_bytes"] = capture.stat().st_size
                records.append(record)
                continue
        ext = Path(urlparse(record.get("url", "")).path).suffix.lower()
        if ext not in {".jpg", ".jpeg", ".png", ".webp"}: ext = ".jpg"
        downloaded = _download_record(record, media_dir / f"best_image_{index:02d}{ext}")
        if downloaded: records.append(downloaded)

    # Download every relevant video returned by the configured media libraries.
    for record in video_candidates:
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
            ext = Path(urlparse(record.get("url", "")).path).suffix.lower() or ".mp4"
            path = media_dir / f"open_media_clip_{len(records)+1:04d}{ext}"
            got = _download_record(record, path)
            if got: records.append(got)

    images = [x for x in records if x["media_type"] == "image"]
    videos = [x for x in records if x["media_type"] == "video"]
    if not images and not videos:
        raise RuntimeError("No usable image or video was found across Brave browser search, NASA, Wikimedia Commons and Internet Archive.")
    if not images and videos:
        print("MEDIA_IMAGE_FALLBACK: using video-only visual package.", flush=True)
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
    # Follow Gemini's storyboard scene order. Each scene receives the best
    # matching downloaded asset; a missing MP4 scene is filled with a still.
    plan_scenes = (script.get("visual_plan") or {}).get("scenes", [])
    base_sequence = []
    used_images, used_videos = set(), set()
    def choose_asset(candidates, scene, used):
        query_list = [scene.get("search_query", "")] + list(scene.get("alternate_search_queries", []) or [])
        available = [x for x in candidates if x["file"] not in used]
        if not available: available = candidates
        if not available: return None
        best = max(available, key=lambda x: _relevance(x.get("title", ""), x.get("description", ""), query_list))
        used.add(best["file"])
        return best
    if plan_scenes:
        for scene in plan_scenes:
            kind = scene.get("asset_type")
            if kind == "video":
                asset = choose_asset([x for x in media if x["media_type"] == "video"], scene, used_videos)
                if asset:
                    base_sequence.append((ROOT / asset["file"], False))
                    continue
            asset = choose_asset([x for x in media if x["media_type"] == "image"], scene, used_images)
            if asset: base_sequence.append((ROOT / asset["file"], True))
    else:
        base_sequence = [(p, False) for p in clips] + [(p, True) for p in images]
    # Include every remaining downloaded video first, even beyond Gemini's planned video scenes.
    used_video_paths = {str(p.relative_to(ROOT)) for p, is_image in base_sequence if not is_image}
    for p in clips:
        if str(p.relative_to(ROOT)) not in used_video_paths:
            base_sequence.append((p, False))
    # Then include every remaining downloaded image; all selected media is used.
    used_paths = {str(p.relative_to(ROOT)) for p, is_image in base_sequence if is_image}
    for p in images:
        if str(p.relative_to(ROOT)) not in used_paths:
            base_sequence.append((p, True))
    if not base_sequence:
        raise RuntimeError("No validated visual assets are available for rendering.")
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
    for p, is_image in sequence:
        if is_image:
            inputs += ["-loop", "1", "-framerate", "30", "-i", str(p)]
        else:
            inputs += ["-stream_loop", "-1", "-i", str(p)]
    inputs += ["-i", str(audio_path)]
    count = len(sequence)
    filters = []
    labels = []
    for i, (_, is_image) in enumerate(sequence):
        if is_image:
            # Ken Burns movement keeps still-image scenes visually alive.
            if i % 3 == 0:
                motion = "zoompan=z='min(zoom+0.0012,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"
            elif i % 3 == 1:
                motion = "zoompan=z='if(eq(on,1),1.12,max(1.0,zoom-0.0012))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"
            else:
                motion = "zoompan=z='min(zoom+0.001,1.10)':x='(iw-iw/zoom)*on/149':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"
            filters.append(f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,{motion},setsar=1,format=yuv420p,trim=duration=5,settb=AVTB,setpts=PTS-STARTPTS[v{i}]")
        else:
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
    history = load_published_history()
    research, script = discover_unique_script(history)
    (OUT / "exa_research.json").write_text(json.dumps(research, ensure_ascii=False, indent=2), encoding="utf-8")
    plan = make_visual_plan(script, research)
    media = None
    for attempt in range(3):
        queries = plan.get("image_search_queries", []) + plan.get("video_search_queries", []) + plan.get("fallback_search_queries", [])
        try:
            planned_image_count = sum(1 for scene in plan.get("scenes", []) if scene.get("asset_type") == "image")
            planned_video_count = sum(1 for scene in plan.get("scenes", []) if scene.get("asset_type") == "video")
            media = collect_media(script["topic"], queries, desired_image_count=planned_image_count, desired_video_count=planned_video_count)
            break
        except RuntimeError as exc:
            print("MEDIA_KEYWORD_RETRY:", attempt + 1, str(exc)[:240], flush=True)
            if attempt == 2: raise
            plan = make_visual_plan(script, research, correction=str(exc) + "; change and broaden search keywords")
    if media is None: raise RuntimeError("No validated media package was returned.")
    script["visual_plan"] = plan
    (OUT / "visual_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "media_manifest.json").write_text(json.dumps(media, ensure_ascii=False, indent=2), encoding="utf-8")
    print("RESEARCH_AND_MEDIA_PREFLIGHT_OK", "images=", sum(x["media_type"] == "image" for x in media),
          "videos=", sum(x["media_type"] == "video" for x in media), flush=True)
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
