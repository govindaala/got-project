#!/usr/bin/env python3
"""Research science topics and build Hindi Reels from downloaded original media files."""
from __future__ import annotations
import argparse, json, os, re, sys, time, random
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
SCIENCE_TAXONOMY_PATH = ROOT / "data" / "science_taxonomy.json"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "GOT-SpaceReels/1.0 (research and education)"})


def get_json(url: str, **kwargs):
    last = None
    for attempt in range(3):
        try:
            response = SESSION.get(url, timeout=45, **kwargs)
            response.raise_for_status()
            return response.json()
        except requests.HTTPError as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (403, 429):
                raise
            last = exc
            print("HTTP_GET_RETRY:", attempt + 1, type(exc).__name__, str(exc)[:160], flush=True)
            if attempt < 2: time.sleep(10)
        except Exception as exc:
            last = exc
            print("HTTP_GET_RETRY:", attempt + 1, type(exc).__name__, str(exc)[:160], flush=True)
            if attempt < 2: time.sleep(10)
    raise RuntimeError(f"GET failed after 3 attempts: {url}") from last


def choose_science_branch(history: list[dict], attempted: set[str] | None = None) -> dict:
    """Choose a random main branch, avoiding the previous run's branch."""
    taxonomy = json.loads(SCIENCE_TAXONOMY_PATH.read_text(encoding="utf-8"))
    branches = taxonomy.get("branches", {})
    recent = []
    for item in history:
        if isinstance(item, dict):
            branch_id = str(item.get("science_branch_id") or item.get("branch_id") or "")
            if branch_id: recent.append(branch_id)
    blocked = set(attempted or set())
    if recent: blocked.add(recent[-1])
    eligible = [key for key in branches if key not in blocked]
    if not eligible:
        eligible = [key for key in branches if key not in set(attempted or set())]
    if not eligible:
        eligible = list(branches)
    branch_id = random.SystemRandom().choice(eligible)
    branch = branches[branch_id]
    subgroups = branch.get("subbranches", {})
    subgroup_id = random.SystemRandom().choice(list(subgroups))
    subbranch = random.SystemRandom().choice(subgroups[subgroup_id])
    return {"science_branch_id": branch_id, "science_branch": branch.get("name_hi", branch_id),
            "science_subbranch_group": subgroup_id, "science_subbranch": subbranch,
            "all_subbranches": subgroups}

def exa_topic(excluded_topics: list[str] | None = None, selected_branch: dict | None = None) -> dict:
    key = os.getenv("EXA_AI", "").strip()
    if not key: raise RuntimeError("EXA_AI is missing; Exa is required for current science-topic discovery.")
    excluded = []
    for item in (excluded_topics or []):
        if isinstance(item, dict):
            title = str(item.get("title") or "").strip()
            topic = str(item.get("topic") or "").strip()
            urls = [str(x).strip() for x in (item.get("source_urls") or []) if str(x).strip()]
            descriptor = " | ".join(x for x in [title, topic, *urls[:3]] if x)
        else:
            descriptor = str(item).strip()
        if descriptor: excluded.append(descriptor)
    excluded = excluded[-80:]
    branch = selected_branch or {}
    focus = f"{branch.get('science_branch', 'science')} / {branch.get('science_subbranch', 'new research')}"
    payload = {"query": f"latest important trending scientific discoveries and primary research specifically in {focus}; prioritize credible recent reporting; {date.today():%B %Y}. Do not repeat previously published stories, titles, or source articles, even with reworded titles: " + "; ".join(excluded[-30:]), "type": "auto", "numResults": 10, "contents": {"text": {"maxCharacters": 1600}}}
    last = None
    for attempt in range(3):
        try:
            response = SESSION.post(EXA_SEARCH, json=payload, headers={"x-api-key": key, "Content-Type": "application/json"}, timeout=60)
            response.raise_for_status()
            results = response.json().get("results", [])
            if not results: raise RuntimeError("Exa returned no current science results.")
            return {"results": [{"title": x.get("title",""), "url": x.get("url",""), "published_date": x.get("publishedDate"), "text": (x.get("text") or "")[:1600]} for x in results[:10]], "excluded_recent_topics": excluded[-30:], "selected_branch": {k:v for k,v in branch.items() if k != "all_subbranches"}}
        except Exception as exc:
            last = exc; print("EXA_TOPIC_RETRY:", attempt + 1, type(exc).__name__, str(exc)[:180], flush=True)
            if attempt < 2: time.sleep(10)
    raise RuntimeError("Exa science-topic discovery failed after 3 attempts.") from last


def _gemini_client():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key: raise RuntimeError("GEMINI_API_KEY is missing.")
    return genai.Client(api_key=key)


def _gemini_models() -> list[str]:
    """Use the requested fixed Gemini fallback order for Hindi script generation."""
    return [
        "gemini-3.7-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
    ]


def _generate_json(prompt: str, label: str) -> tuple[dict, str]:
    client = _gemini_client()
    models = _gemini_models()
    cycle = 0
    last = None

    # Keep cycling through every configured model until one returns valid JSON.
    # Each model receives exactly three attempts per cycle; retries are fixed at 10s.
    while True:
        cycle += 1
        print(f"GEMINI_{label}_FALLBACK_CYCLE_START:", cycle, flush=True)
        for model in models:
            for attempt in range(1, 4):
                try:
                    result = client.models.generate_content(
                        model=model,
                        contents=prompt,
                        config=types.GenerateContentConfig(response_mime_type="application/json"),
                    )
                    raw = (result.text or "").strip()
                    if not raw:
                        raise ValueError("Gemini returned an empty response.")
                    parsed = json.loads(raw)
                    if not isinstance(parsed, dict):
                        raise ValueError("Gemini response JSON must be an object.")
                    print(f"GEMINI_{label}_SUCCESS:", model, "cycle", cycle, "attempt", attempt, flush=True)
                    return parsed, model
                except Exception as exc:
                    last = exc
                    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                    print(
                        f"GEMINI_{label}_FAILED:",
                        model,
                        "cycle", cycle,
                        "attempt", attempt, "of 3",
                        "status", status,
                        type(exc).__name__,
                        str(exc)[:180],
                        flush=True,
                    )
                    # Fixed wait between every attempt, including model switches and cycles.
                    time.sleep(10)
        print(f"GEMINI_{label}_ALL_MODELS_FAILED_RESTARTING:", "cycle", cycle, flush=True)


def _normal_topic(value: str) -> str:
    stopwords = {
        "the", "and", "for", "with", "from", "into", "new", "latest", "study",
        "research", "scientists", "science", "discovery", "breakthrough", "reveals",
        "finds", "found", "a", "an", "of", "in", "on", "to", "by", "is", "are",
        "how", "what", "why", "this", "that", "का", "की", "के", "में", "से", "और",
        "एक", "नया", "नई", "नए", "द्वारा", "है", "हैं", "पर", "को", "विज्ञान",
        "अध्ययन", "खोज", "शोध", "भौतिकी", "जीवविज्ञान", "रसायन", "चिकित्सा",
        "जलवायु", "अंतरिक्ष", "खगोल", "ऊर्जा", "रोबोटिक्स", "गणित", "biology",
        "physics", "chemistry", "medicine", "climate", "space", "astronomy",
        "energy", "robotics", "mathematics", "materials", "artificial", "intelligence"
    }
    words = re.findall(r"[a-z0-9]+|[\\u0900-\\u097f]+", (value or "").casefold())
    return " ".join(x for x in words if x not in stopwords and len(x) > 1)


def _normalized_source_urls(values) -> set[str]:
    output = set()
    for value in values or []:
        parsed = urlparse(str(value).strip())
        if parsed.scheme and parsed.netloc:
            output.add((parsed.netloc.casefold() + parsed.path.rstrip("/")).casefold())
    return output


def _topic_is_duplicate(topic: str, history: list[dict] | list[str],
                        title: str = "", source_urls=None) -> bool:
    current_text = (str(topic or "") + " " + str(title or "")).strip()
    normalized = _normal_topic(current_text)
    current = set(normalized.split())
    current_urls = _normalized_source_urls(source_urls)
    if not current and not current_urls: return False
    for item in history:
        if isinstance(item, str):
            old_topic, old_title, old_urls = item, "", []
        else:
            old_topic = str(item.get("topic", ""))
            old_title = str(item.get("title", ""))
            old_urls = item.get("source_urls", [])
        old_text = (old_topic + " " + old_title).strip()
        old_normalized = _normal_topic(old_text)
        previous = set(old_normalized.split())
        shared = len(current & previous)
        overlap = shared / max(1, min(len(current), len(previous)))
        jaccard = shared / max(1, len(current | previous))
        shared_urls = current_urls & _normalized_source_urls(old_urls)
        if (normalized and normalized == old_normalized) or shared_urls or (
            shared >= 3 and overlap >= 0.70 and jaccard >= 0.45
        ):
            print("PUBLISHED_TOPIC_DUPLICATE_BLOCKED:", current_text, "matches", old_text,
                  "shared_source_urls=", len(shared_urls), flush=True)
            return True
    return False


def make_script(research: dict, published_history: list[dict] | None = None) -> dict:
    history = published_history or []
    excluded = [{"topic": x.get("topic", ""), "title": x.get("title", ""),
                 "source_urls": x.get("source_urls", [])}
                for x in history if isinstance(x, dict)]
    prompt = (
        "आप अनुभवी हिंदी विज्ञान पत्रकार, SEO संपादक और IndicF5-अनुकूल कथावाचक हैं। निर्धारित विज्ञान शाखा और उपशाखा के भीतर से एक विशिष्ट, सीमित और स्पष्ट वैज्ञानिक खोज/घटना चुनें; केवल physics, biology या space जैसे सामान्य क्षेत्र को topic न बनाएं। उसी खोज को शीर्षक बदलकर दोबारा न लें। चैनल केवल अंतरिक्ष नहीं, पूरे विज्ञान क्षेत्र की ताज़ा खबरें कवर करता है: भौतिकी, जीवविज्ञान, चिकित्सा, रसायन, जलवायु, पृथ्वी-विज्ञान, रोबोटिक्स, कृत्रिम बुद्धिमत्ता, ऊर्जा, सामग्री-विज्ञान, गणित और अंतरिक्ष विज्ञान। शोध में सबसे नया, महत्वपूर्ण और दर्शकों के लिए उपयोगी विषय चुनें। "
        "IndicF5 के लिए ऐसी स्वाभाविक हिंदी narration लिखें जिसकी अवधि विषय के अनुसार हो; कोई अधिकतम समय या शब्द-सीमा नहीं है। कम से कम 200 शब्द। कोई अधिकतम शब्द-सीमा नहीं। विषय की जटिलता और जरूरी तथ्यों के अनुसार जितनी narration स्वाभाविक रूप से आवश्यक हो उतनी लिखें; केवल शब्द बढ़ाने के लिए दोहराव न करें। वाक्यों की कोई निश्चित शब्द-सीमा न रखें; हर वाक्य की लंबाई उसके विचार, वैज्ञानिक स्पष्टता और स्वाभाविक बोलचाल के अनुसार स्वयं तय करें। एक वाक्य में जहाँ संभव हो एक मुख्य विचार रखें; जरूरत पड़ने पर जटिल बात को छोटे, सहज वाक्यों में बाँटें। IndicF5 में साफ उच्चारण के लिए सरल देवनागरी शब्द, स्वाभाविक विराम और उचित पूर्णविराम/अल्पविराम रखें। कठिन संयुक्ताक्षर, लंबे अंग्रेज़ी शब्द, अंग्रेज़ी संक्षिप्त रूप, कोष्ठक, स्लैश, इमोजी, बुलेट और दृश्य निर्देश न लिखें। वैज्ञानिक नामों का आसान देवनागरी उच्चारण दें। अंक, तारीख और इकाइयाँ शब्दों में लिखें। अनावश्यक अल्पविराम न लगाएँ। "
        "स्थापित तथ्य, वैज्ञानिक सिद्धांत, परिकल्पना और शुरुआती/अप्रमाणित शोध को स्पष्ट रूप से अलग करें; hypothesis को सिद्ध तथ्य न बताएं। शोध से बाहर तथ्य न गढ़ें। "
        "NARRATION की शुरुआत अनिवार्य रूप से एक स्वाभाविक, विषय-विशिष्ट दर्शक-प्रश्न से करें, जैसे ‘क्या आप जानते हैं...?’ या ‘क्या आपको पता है...?’। पहला वाक्य प्रश्न होना चाहिए और उसका उत्तर आगे narration में स्पष्ट रूप से देना चाहिए। प्रश्न उपलब्ध शोध और स्रोतों पर आधारित हो; भ्रामक, अतिरंजित या clickbait दावा न हो। हर Reel में शुरुआती प्रश्न का ढाँचा और शब्दावली बदलें; एक ही template बार-बार न दोहराएँ। शीर्षक या caption से narration शुरू न करें। सरल व्याख्या और यादगार निष्कर्ष रखें। "
        "पहले प्रकाशित विषयों को दोबारा न चुनें, उसी घटना को नए शब्दों में भी न दोहराएँ। Facebook Reel के लिए caption SEO-अनुकूल हो: मुख्य वैज्ञानिक कीवर्ड शुरुआती पंक्ति में, खोज/खबर का स्पष्ट लाभ, सरल हिंदी, स्वाभाविक प्रश्न या चर्चा आमंत्रण, अनावश्यक keyword stuffing नहीं। hashtags में 5-8 टैग हों: विषय-विशिष्ट हिंदी/अंग्रेज़ी टैग, शाखा टैग और व्यापक विज्ञान/रील टैग का संतुलन; केवल संबंधित और प्रचलित विज्ञान टैग, असंबंधित वायरल टैग नहीं। caption और hashtags पोस्ट के लिए हों, narration में नहीं। JSON लौटाएँ: topic, title (80 अक्षर तक), narration (कम से कम 200 शब्द; कोई अधिकतम सीमा नहीं), caption, hashtags (5-8), seo_keywords (5-8), source_notes, source_urls (केवल दिए स्रोत), visual_search_queries (खाली array)। Research: "
        + json.dumps(research, ensure_ascii=False) + "\nपहले प्रकाशित विषय: " + json.dumps(excluded[-80:], ensure_ascii=False)
    )
    last = None
    for correction in range(3):
        try:
            obj, model = _generate_json(prompt, "SCRIPT")
            if any(not str(obj.get(k, "")).strip() for k in ("topic", "title", "narration", "caption")):
                raise ValueError("Gemini script JSON is missing required fields.")
            words = len(obj["narration"].split())
            if words < 200: raise ValueError(f"IndicF5 narration must contain at least 200 words; got {words}. There is no maximum word limit.")
            sentences = [x.strip() for x in re.split(r"(?<=[।?!])\s*", obj["narration"]) if x.strip()]
            if not sentences or not re.search(r"[?？]\s*$", sentences[0]):
                raise ValueError("Narration must begin with a clear, topic-specific question ending in ?; answer it later in the narration.")
            longest_sentence = max((len(x.split()) for x in sentences), default=0)
            # No sentence-length ceiling: short sentences are a narration style preference only.
            if _topic_is_duplicate(obj["topic"], history, obj.get("title", ""), obj.get("source_urls", [])): raise ValueError("Gemini selected a previously generated, published, or near-duplicate story. Choose a different scientific event and different source article.")
            if not isinstance(obj.get("hashtags"), list) or not 5 <= len(obj["hashtags"]) <= 8:
                raise ValueError("hashtags must contain 5-8 topic-relevant tags.")
            tags = []
            for tag in obj["hashtags"]:
                clean = re.sub(r"[^\w]", "", str(tag).lstrip("#"))
                if clean and ("#" + clean) not in tags: tags.append("#" + clean)
            if len(tags) < 5: raise ValueError("At least five valid topic-related hashtags are required.")
            obj["hashtags"] = tags[:8]
            keywords = obj.get("seo_keywords", [])
            obj["seo_keywords"] = [str(x).strip() for x in keywords if str(x).strip()][:8] if isinstance(keywords, list) else []
            branch = research.get("selected_branch", {})
            obj["science_branch_id"] = branch.get("science_branch_id", "")
            obj["science_branch"] = branch.get("science_branch", "")
            obj["science_subbranch"] = branch.get("science_subbranch", "")
            obj["model_used"] = model
            obj["narration_word_count"] = words
            obj["tts_style"] = "Hindi conversational for IndicF5; no fixed sentence word-count; natural sentence length; clear Devanagari pronunciation; natural pauses and punctuation; numbers written as words"
            print("SCRIPT_VALIDATED:", words, "words; model:", model, flush=True)
            return obj
        except Exception as exc:
            last = exc; print("SCRIPT_VALIDATION_RETRY:", correction + 1, type(exc).__name__, str(exc)[:200], flush=True)
            prompt += "\nपिछला उत्तर स्वीकार नहीं हुआ: " + str(exc)[:240] + ". उसी शोध से सही JSON और कम से कम 200 शब्द की आसान IndicF5 narration फिर से दें। narration का पहला वाक्य विषय-विशिष्ट प्रश्न होना चाहिए और आगे उसका उत्तर देना चाहिए। कोई अधिकतम शब्द-सीमा नहीं है।"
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
    # Fallback is generated only after the approved script exists. Choose scene count
    # from narration length; do not impose a prebuilt 15-scene storyboard.
    scene_count = max(5, min(30, (len(sentences) + 2) // 3))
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
        # Keep a small number of motion scenes while allowing Gemini's plan to
        # remain authoritative whenever Gemini is available.
        video_slots = max(1, min(5, round(scene_count * 0.20)))
        asset_type = "video" if i < video_slots else "image"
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
        "आप अनुभवी science-Reel video editor और visual researcher हैं। स्वीकृत हिंदी narration बदले बिना vertical 9:16 का दृश्य storyboard, जिसकी अवधि पूरी narration को कवर करे बनाइए। विषय की जटिलता, narration की लंबाई, दृश्य बदलाव और दर्शकों की समझ के अनुसार स्वयं तय करें कि कितने still-image scenes और कितने video-clip scenes चाहिए। इमेज या वीडियो की कोई पूर्व-निर्धारित संख्या नहीं है; 8, 12, 15 या जितनी संख्या कहानी के लिए उचित हो चुनें। शुरुआत में जरूरत के अनुसार छोटे video shots रखें और narration के महत्वपूर्ण हिस्सों में images तथा clips का संतुलित उपयोग करें। हर दृश्य narration के उसी हिस्से से जुड़ा हो; असंबंधित space imagery न डालें। जहाँ खबर/शोध के स्रोतों को दर्शकों के सामने प्रमाण के रूप में दिखाना उपयोगी हो, वहाँ उपयुक्त scene में article_screenshot_collage=true दें; अन्य scenes में false रखें। यह collage केवल 2–3 उन्हीं मूल article webpages के screenshots से बनेगा जिनका उपयोग research में हुआ है। वास्तविक फुटेज/तस्वीर न मिले तो साफ तौर पर illustrative/animation/concept-art दृश्य सुझाएँ; कल्पनात्मक चित्र को वास्तविक वैज्ञानिक फोटो या प्रमाण न बताएं। "
        "हर scene में scene_no, narration_excerpt, asset_type (image/video), search_query, alternate_search_queries, visual_description, illustrative, duration_seconds और article_screenshot_collage (true/false) दें। image_search_queries में हर image scene का एक सटीक English keyword query और video_search_queries में हर video scene का एक query दें; इन arrays की संख्या scenes की चुनी हुई संख्या से मेल खानी चाहिए। fallback_search_queries कम से कम 8 दें। scenes की संख्या आप स्वयं तय करें; कोई fixed minimum/maximum नहीं। JSON object लौटाएँ। Approved script: "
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
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required to read published-topic history.")
    url = f"https://api.github.com/repos/{repo}/contents/data/published_science_topics.json"
    response = requests.get(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}, params={"ref": "main"}, timeout=30)
    if response.status_code == 404:
        history = []
    else:
        response.raise_for_status()
        import base64
        data = json.loads(base64.b64decode(response.json().get("content", "")).decode("utf-8"))
        if isinstance(data, dict):
            history = list(data.get("published", [])) + list(data.get("generated", []))
        else:
            history = []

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


def record_topic_selection(script: dict) -> None:
    """Persist every accepted topic before rendering, even when Facebook publishing is disabled."""
    token = os.getenv("GH_HISTORY_TOKEN") or os.getenv("GITHUB_TOKEN", "")
    repo = os.getenv("GITHUB_REPOSITORY", "govindaala/got-project")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required to persist generated-topic history.")
    import base64
    url = f"https://api.github.com/repos/{repo}/contents/data/published_science_topics.json"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    for attempt in range(3):
        current = requests.get(url, headers=headers, params={"ref": "main"}, timeout=30)
        if current.status_code == 404:
            state, sha = {"published": [], "generated": []}, None
        else:
            current.raise_for_status()
            payload = current.json()
            state = json.loads(base64.b64decode(payload.get("content", "")).decode("utf-8"))
            sha = payload.get("sha")
        generated = state.setdefault("generated", [])
        title = str(script.get("title", "")).strip()
        source_urls = list(script.get("source_urls", []) or [])
        if any(_topic_is_duplicate(title, [entry], source_urls) for entry in generated):
            raise RuntimeError("Selected topic already exists in generated-topic history; rejecting repeat before rendering: " + title[:180])
        generated.append({
            "topic": title or str(script.get("topic", "")),
            "topic_category": str(script.get("topic", "")),
            "science_branch_id": script.get("science_branch_id", ""),
            "science_branch": script.get("science_branch", ""),
            "science_subbranch": script.get("science_subbranch", ""),
            "title": title,
            "selected_at": datetime.now(timezone.utc).isoformat(),
            "source_urls": source_urls,
            "status": "generated_not_yet_published",
        })
        state["generated"] = generated[-500:]
        body = {
            "message": "Record generated science Reel topic before rendering",
            "content": base64.b64encode(json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii"),
            "branch": "main",
        }
        if sha:
            body["sha"] = sha
        saved = requests.put(url, headers=headers, json=body, timeout=30)
        if saved.status_code in (409, 422) and attempt < 2:
            print("GENERATED_TOPIC_HISTORY_WRITE_CONFLICT_RETRY:", attempt + 1, flush=True)
            time.sleep(10)
            continue
        saved.raise_for_status()
        print("GENERATED_TOPIC_HISTORY_SAVED:", title, "source_urls=", len(source_urls), flush=True)
        return
    raise RuntimeError("Could not persist generated topic history after 3 attempts.")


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
        if _topic_is_duplicate(script.get("topic", ""), history, script.get("title", ""), script.get("source_urls", [])):
            print("PUBLISHED_TOPIC_HISTORY_ALREADY_CONTAINS_TOPIC", script.get("topic"), flush=True)
            return
        history.append({
            "topic": script.get("topic", ""), "title": script.get("title", ""),
            "published_at": datetime.now(timezone.utc).isoformat(),
            "facebook_video_id": facebook_video_id,
            "source_urls": script.get("source_urls", []),
            "science_branch_id": script.get("science_branch_id", ""),
            "science_branch": script.get("science_branch", ""),
            "science_subbranch": script.get("science_subbranch", "")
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
    rejected_candidates = []
    attempted_branches = set()
    for attempt in range(5):
        try:
            excluded = [{"topic": x.get("topic", ""), "title": x.get("title", ""),
                         "source_urls": x.get("source_urls", [])}
                        for x in history if isinstance(x, dict)] + rejected_candidates
            selected_branch = choose_science_branch(history, attempted_branches)
            attempted_branches.add(selected_branch["science_branch_id"])
            print("SCIENCE_BRANCH_SELECTED:", selected_branch["science_branch"], "/", selected_branch["science_subbranch"], flush=True)
            research = exa_topic(excluded, selected_branch)
            script = make_script(research, history)
            record_topic_selection(script)
            return research, script
        except Exception as exc:
            last = exc
            print("TOPIC_DISCOVERY_RETRY:", attempt + 1, type(exc).__name__, str(exc)[:220], flush=True)
            if "previously published" in str(exc).lower() or "near-duplicate" in str(exc).lower():
                rejected_candidates.extend(str(x.get("title", "")) for x in research.get("results", [])
                                           if x.get("title")) if "research" in locals() else None
            if attempt < 4:
                time.sleep(10)
    raise RuntimeError("Could not discover a new, non-duplicate science topic and valid narration after 5 fresh research rounds.") from last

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


def _download_media(url: str, destination: Path, media_type: str, max_bytes: int) -> dict | None:
    """Download and lightly validate a real media file; no browser/search-page captures."""
    import hashlib
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_suffix(destination.suffix + ".part")
    dimensions = None
    try:
        with SESSION.get(url, stream=True, timeout=(20, 90), allow_redirects=True) as response:
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").split(";")[0].lower()
            total = 0
            with temp.open("wb") as handle:
                for chunk in response.iter_content(1024 * 512):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"media exceeds {max_bytes} byte safety limit")
                    handle.write(chunk)
        if total < 8_000:
            raise ValueError("downloaded media is too small")
        if media_type == "image":
            from PIL import Image
            with Image.open(temp) as image:
                image.verify()
            with Image.open(temp) as image:
                if image.width < 160 or image.height < 120:
                    raise ValueError("image dimensions are too small")
                dimensions = [image.width, image.height]
                ext = (image.format or "").lower()
                ext = {"jpeg": ".jpg", "png": ".png", "webp": ".webp", "gif": ".gif"}.get(ext, "")
                if not ext:
                    raise ValueError("unsupported image format")
        else:
            with temp.open("rb") as handle:
                head = handle.read(32)
            if not (b"ftyp" in head or head.startswith(b"\x1aE\xdf\xa3") or head.startswith(b"OggS")):
                if not content_type.startswith("video/"):
                    raise ValueError("download is not recognized as a video file")
            path_ext = Path(urlparse(url).path).suffix.lower()
            ext = path_ext if path_ext in {".mp4", ".m4v", ".webm", ".ogv", ".mov"} else ".mp4"
        digest = hashlib.sha256(temp.read_bytes()).hexdigest()
        destination = destination.with_suffix(ext)
        temp.replace(destination)
        return {
            "file": str(destination.relative_to(ROOT)),
            "bytes": total,
            "sha256": digest,
            "media_type": media_type,
            "width": dimensions[0] if dimensions else None,
            "height": dimensions[1] if dimensions else None,
            "url": url,
        }
    except requests.HTTPError as exc:
        temp.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        if getattr(exc.response, "status_code", None) in (403, 429):
            raise
        print("MEDIA_DOWNLOAD_SKIPPED:", media_type, type(exc).__name__, str(exc)[:140], flush=True)
        return None
    except Exception as exc:
        temp.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        print("MEDIA_DOWNLOAD_SKIPPED:", media_type, type(exc).__name__, str(exc)[:140], flush=True)
        return None


def _commons_results(query: str, media_type: str) -> list[dict]:
    filetype = "bitmap" if media_type == "image" else "video"
    payload = get_json("https://commons.wikimedia.org/w/api.php", params={
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"filetype:{filetype} {query}", "gsrnamespace": 6,
        "gsrlimit": 30, "prop": "imageinfo", "iiprop": "url|mime|size"
    })
    pages = (payload.get("query") or {}).get("pages") or {}
    output = []
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        url = info.get("url")
        mime = str(info.get("mime", "")).lower()
        if not url:
            continue
        if media_type == "image" and not mime.startswith("image/"):
            continue
        if media_type == "video" and not mime.startswith("video/"):
            continue
        output.append({"url": url, "title": page.get("title", ""), "description": page.get("title", "")})
    return output


def _archive_results(query: str, media_type: str) -> list[dict]:
    mediatype = "image" if media_type == "image" else "movies"
    search = get_json("https://archive.org/advancedsearch.php", params={
        "q": f'({query}) AND mediatype:{mediatype}',
        "fl[]": ["identifier", "title"], "rows": 20, "page": 1, "output": "json"
    })
    docs = (search.get("response") or {}).get("docs") or []
    output = []
    allowed = {".jpg", ".jpeg", ".png", ".webp"} if media_type == "image" else {".mp4", ".m4v", ".webm", ".ogv"}
    for doc in docs:
        identifier = str(doc.get("identifier", "")).strip()
        if not identifier:
            continue
        try:
            metadata = get_json(f"https://archive.org/metadata/{requests.utils.quote(identifier, safe='')}")
            files = metadata.get("files") or []
            candidates = []
            for item in files:
                name = str(item.get("name", ""))
                ext = Path(name).suffix.lower()
                if ext not in allowed or item.get("private") == "true":
                    continue
                try:
                    size = int(item.get("size", 0) or 0)
                except Exception:
                    size = 0
                limit = 30 * 1024 * 1024 if media_type == "image" else 100 * 1024 * 1024
                if size and size > limit:
                    continue
                candidates.append(name)
            if candidates:
                name = candidates[0]
                output.append({
                    "url": "https://archive.org/download/" + requests.utils.quote(identifier, safe="") + "/" + requests.utils.quote(name, safe="/"),
                    "title": doc.get("title") or identifier,
                    "description": doc.get("title") or identifier
                })
        except Exception as exc:
            print("ARCHIVE_ITEM_SKIPPED:", identifier, type(exc).__name__, flush=True)
    return output


def _openverse_results(query: str) -> list[dict]:
    payload = get_json("https://api.openverse.org/v1/images/", params={"q": query, "page_size": 20})
    return [
        {"url": x.get("url"), "title": x.get("title", ""), "description": x.get("title", "")}
        for x in payload.get("results", []) if x.get("url")
    ]


def _pixabay_results(query: str, media_type: str) -> list[dict]:
    key = os.getenv("PIXABAY_API_KEY", "").strip()
    if not key:
        return []
    endpoint = "https://pixabay.com/api/" if media_type == "image" else "https://pixabay.com/api/videos/"
    payload = get_json(endpoint, params={"key": key, "q": query, "per_page": 50, "safesearch": "true"})
    output = []
    for item in payload.get("hits", []):
        if media_type == "image":
            url = item.get("largeImageURL") or item.get("webformatURL")
        else:
            variants = item.get("videos") or {}
            best = variants.get("large") or variants.get("medium") or variants.get("small") or {}
            url = best.get("url")
        if url:
            output.append({"url": url, "title": item.get("tags", query), "description": item.get("tags", query)})
    return output


def _pexels_results(query: str, media_type: str) -> list[dict]:
    key = os.getenv("PEXELS_API_KEY", "").strip()
    if not key:
        return []
    if media_type == "image":
        payload = get_json("https://api.pexels.com/v1/search", params={"query": query, "per_page": 40},
                           headers={"Authorization": key})
        return [{"url": (x.get("src") or {}).get("large2x") or (x.get("src") or {}).get("large"),
                 "title": x.get("alt") or query, "description": x.get("alt") or query}
                for x in payload.get("photos", []) if (x.get("src") or {}).get("large")]
    payload = get_json("https://api.pexels.com/videos/search", params={"query": query, "per_page": 30},
                       headers={"Authorization": key})
    output = []
    for item in payload.get("videos", []):
        files = sorted(item.get("video_files", []), key=lambda x: (x.get("width", 0) * x.get("height", 0)), reverse=True)
        if files and files[0].get("link"):
            output.append({"url": files[0]["link"], "title": item.get("url", query), "description": query})
    return output


def _nasa_results(query: str, media_type: str) -> list[dict]:
    payload = get_json(NASA_SEARCH, params={"q": query, "media_type": media_type, "page_size": 30, "page": 1})
    items = (payload.get("collection") or {}).get("items") or []
    output = []
    allowed = {".jpg", ".jpeg", ".png"} if media_type == "image" else {".mp4"}
    for item in items:
        data = (item.get("data") or [{}])[0]
        nasa_id = data.get("nasa_id")
        if not nasa_id:
            continue
        try:
            manifest = get_json(NASA_ASSET + requests.utils.quote(nasa_id, safe=""))
            assets = (manifest.get("collection") or {}).get("items") or []
            for asset in assets:
                url = asset.get("href", "")
                if Path(urlparse(url).path).suffix.lower() in allowed:
                    output.append({"url": url, "title": data.get("title", query),
                                   "description": data.get("description", "")})
                    break
        except Exception as exc:
            print("NASA_ASSET_SKIPPED:", nasa_id, type(exc).__name__, flush=True)
    return output



def _article_page_images(article_urls: list[str] | None) -> list[dict]:
    """Extract original image URLs embedded in research article pages."""
    from html.parser import HTMLParser
    from urllib.parse import urljoin
    class ImageParser(HTMLParser):
        def __init__(self):
            super().__init__(); self.items=[]
        def handle_starttag(self, tag, attrs):
            if tag.lower() not in {"img", "meta"}: return
            a={str(k).lower():str(v) for k,v in attrs if k and v}
            if tag.lower()=="meta":
                key=(a.get("property") or a.get("name") or "").lower()
                if key in {"og:image","og:image:url","twitter:image","twitter:image:src"}:
                    self.items.append((a.get("content",""), a.get("content","")))
                return
            raw=a.get("src") or a.get("data-src") or a.get("data-original") or a.get("data-lazy-src") or ""
            srcset=a.get("srcset") or a.get("data-srcset") or ""
            if srcset:
                candidates=[]
                for part in srcset.split(","):
                    pieces=part.strip().split()
                    if not pieces: continue
                    descriptor=pieces[1] if len(pieces)>1 else "1x"
                    match=re.match(r"([0-9.]+)(w|x)$",descriptor)
                    score=float(match.group(1))*(1 if match.group(2)=="w" else 1000) if match else 1
                    candidates.append((score,pieces[0]))
                if candidates: raw=max(candidates,key=lambda x:x[0])[1]
            if raw: self.items.append((raw, a.get("alt") or a.get("title") or ""))
    output=[]; seen=set()
    for page_url in list(dict.fromkeys(str(x).strip() for x in (article_urls or []) if str(x).startswith(("http://","https://"))))[:20]:
        try:
            response=SESSION.get(page_url,timeout=(15,35),allow_redirects=True)
            response.raise_for_status()
            if "html" not in response.headers.get("Content-Type","").lower(): continue
            parser=ImageParser(); parser.feed(response.text[:3_000_000])
            added=0
            for raw,alt in parser.items:
                url=urljoin(response.url,raw.strip())
                if not url.startswith(("http://","https://")) or url in seen: continue
                if any(x in url.lower() for x in ("favicon","sprite","logo","avatar","icon")): continue
                if urlparse(url).netloc.lower() == urlparse(response.url).netloc.lower() and urlparse(url).path.lower().endswith((".svg",".ico")): continue
                seen.add(url)
                output.append({"url":url,"title":alt or "Research article image","description":alt or page_url,
                               "article_url":page_url,"source":"Research article page"})
                added+=1
                if added>=12: break
            print("RESEARCH_ARTICLE_IMAGES_FOUND:",page_url,"count=",added,flush=True)
        except Exception as exc:
            print("RESEARCH_ARTICLE_IMAGE_EXTRACTION_FAILED:",page_url,type(exc).__name__,str(exc)[:140],flush=True)
    return output



def _screenshot_public_page_image(page_url: str, image_url: str, destination: Path) -> dict | None:
    """Capture a matching image as rendered by its publicly accessible source page when direct download fails."""
    import hashlib
    import io
    from PIL import Image
    from playwright.sync_api import sync_playwright

    destination = Path(destination).with_suffix(".jpg")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
            page.goto(page_url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1200)
            image_locator = None
            for locator in page.locator("img").all():
                try:
                    info = locator.evaluate("(el) => ({src: el.src || '', currentSrc: el.currentSrc || '', width: el.naturalWidth || 0, height: el.naturalHeight || 0, complete: !!el.complete})")
                    rendered = info.get("currentSrc") or info.get("src") or ""
                    if info.get("complete") and info.get("width", 0) >= 160 and info.get("height", 0) >= 120:
                        if rendered == image_url or image_url in rendered or rendered in image_url:
                            image_locator = locator
                            break
                except Exception:
                    continue
            if image_locator is None:
                browser.close()
                print("IMAGE_SCREENSHOT_FALLBACK_NOT_FOUND:", page_url, flush=True)
                return None
            raw = image_locator.screenshot(type="jpeg", quality=92, timeout=15000)
            browser.close()

        with Image.open(io.BytesIO(raw)) as captured:
            captured = captured.convert("RGB")
            if captured.width < 160 or captured.height < 120:
                print("IMAGE_SCREENSHOT_FALLBACK_TOO_SMALL:", captured.width, captured.height, flush=True)
                return None
            captured.save(destination, format="JPEG", quality=92, optimize=True)
            width, height = captured.size
        payload = destination.read_bytes()
        if len(payload) < 8000:
            destination.unlink(missing_ok=True)
            print("IMAGE_SCREENSHOT_FALLBACK_FILE_TOO_SMALL:", len(payload), flush=True)
            return None
        digest = hashlib.sha256(payload).hexdigest()
        print("IMAGE_SCREENSHOT_FALLBACK_SUCCESS:", page_url, width, height, len(payload), flush=True)
        return {
            "file": str(destination.relative_to(ROOT)), "bytes": len(payload),
            "sha256": digest, "media_type": "image", "width": width,
            "height": height, "url": image_url, "captured_from_page": page_url,
        }
    except Exception as exc:
        destination.unlink(missing_ok=True)
        print("IMAGE_SCREENSHOT_FALLBACK_FAILED:", type(exc).__name__, str(exc)[:160], flush=True)
        return None


def collect_media(topic: str, search_queries: list[str] | None = None,
                  desired_image_count: int = 10, desired_video_count: int = 3,
                  article_urls: list[str] | None = None, file_prefix: str = "") -> list[dict]:
    """Download real topic-matched media files from open/public media libraries."""
    queries, seen = [], set()
    for query in [topic, *(search_queries or [])]:
        query = re.sub(r"\s+", " ", str(query)).strip()
        if query and query.casefold() not in seen:
            queries.append(query)
            seen.add(query.casefold())
    if not queries:
        queries = [topic]

    topic_text = " ".join(queries).casefold()
    is_space_topic = any(word in topic_text for word in (
        "space", "nasa", "astronomy", "astronomical", "planet", "galaxy",
        "black hole", "solar", "moon", "mars", "satellite", "अंतरिक्ष", "ग्रह", "चंद्र"
    ))
    capture_dir = OUT / "media" / "downloads"
    capture_dir.mkdir(parents=True, exist_ok=True)
    safe_prefix = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(file_prefix)).strip("_")
    file_prefix_text = (safe_prefix + "_") if safe_prefix else ""
    records, source_counts, blocked, hashes = [], {}, set(), set()
    image_total, video_total = 0, 0
    print("DIRECT_MEDIA_SEARCH_MODE: original media files; browser screenshots only for Gemini-requested source-page evidence collages", flush=True)
    # Images embedded in the exact research articles are first-class candidates.
    article_images = _article_page_images(article_urls)
    for item in article_images:
        if image_total >= desired_image_count: break
        url=item["url"]
        if url in {x.get("url") for x in records}: continue
        target=capture_dir / f"{file_prefix_text}image_research_article_{len(records)+1:04d}.jpg"
        try:
            downloaded = None
            try:
                downloaded = _download_media(url, target, "image", 30 * 1024 * 1024)
            except Exception as exc:
                print("RESEARCH_ARTICLE_IMAGE_DIRECT_DOWNLOAD_FAILED:", url, type(exc).__name__, str(exc)[:140], flush=True)
            if not downloaded:
                screenshot_target = target.with_name(target.stem + "_page_capture.jpg")
                downloaded = _screenshot_public_page_image(item["article_url"], url, screenshot_target)
            if not downloaded:
                continue
            if downloaded["sha256"] in hashes:
                Path(downloaded["file"]).unlink(missing_ok=True)
                continue
            hashes.add(downloaded["sha256"])
            records.append({**item, "file": downloaded["file"], "media_type": "image", "bytes": downloaded["bytes"],
                "sha256": downloaded["sha256"], "natural_dimensions": [downloaded["width"], downloaded["height"]],
                "downloaded_original_media": bool(not downloaded.get("captured_from_page")),
                "captured_from_page": downloaded.get("captured_from_page")})
            image_total += 1
            print("RESEARCH_ARTICLE_IMAGE_DOWNLOADED:" if not downloaded.get("captured_from_page") else "RESEARCH_ARTICLE_IMAGE_SCREENSHOT_CAPTURED:",
                  item["article_url"], downloaded["file"], flush=True)
        except Exception as exc:
            print("RESEARCH_ARTICLE_IMAGE_DOWNLOAD_FAILED:", url, type(exc).__name__, str(exc)[:140], flush=True)

    for query_index, query in enumerate(queries, 1):
        for media_type in ("image", "video"):
            if media_type == "image" and image_total >= desired_image_count:
                continue
            if media_type == "video" and video_total >= desired_video_count:
                continue
            providers = [
                ("Science source websites (Exa)", lambda q, mt=media_type: _exa_source_images(q, mt)),
                ("Openverse", _openverse_results if media_type == "image" else None),
                ("Wikimedia Commons", lambda q, mt=media_type: _commons_results(q, mt)),
                ("Internet Archive", lambda q, mt=media_type: _archive_results(q, mt)),
                ("Pixabay", lambda q, mt=media_type: _pixabay_results(q, mt)),
                ("Pexels", lambda q, mt=media_type: _pexels_results(q, mt)),
                ("Library of Congress", lambda q, mt=media_type: _loc_results(q, mt)),
                ("GBIF biodiversity media", lambda q, mt=media_type: _gbif_results(q, mt)),
                ("NLM Open-i", lambda q, mt=media_type: _openi_results(q, mt)),
                ("Smithsonian Open Access", lambda q, mt=media_type: _smithsonian_results(q, mt)),
                ("Europeana", lambda q, mt=media_type: _europeana_results(q, mt)),
            ]
            if is_space_topic:
                providers.append(("NASA Image and Video Library", lambda q, mt=media_type: _nasa_results(q, mt)))
            for source_name, search_fn in providers:
                if search_fn is None:
                    continue
                if media_type == "image" and image_total >= desired_image_count:
                    break
                if media_type == "video" and video_total >= desired_video_count:
                    break
                if source_name in blocked:
                    continue
                try:
                    print("MEDIA_SEARCH:", source_name, media_type, query[:110], flush=True)
                    results = search_fn(query) or []
                    added_here = 0
                    for result in results:
                        if media_type == "image" and image_total >= desired_image_count:
                            break
                        if media_type == "video" and video_total >= desired_video_count:
                            break
                        url = str(result.get("url", "")).strip()
                        if not url or url in {x.get("url") for x in records}:
                            continue
                        slug = re.sub(r"[^a-z0-9]+", "_", source_name.lower()).strip("_")
                        ext = Path(urlparse(url).path).suffix.lower()
                        if media_type == "image":
                            ext = ext if ext in {".jpg", ".jpeg", ".png", ".webp", ".gif"} else ".jpg"
                            limit = 30 * 1024 * 1024
                        else:
                            ext = ext if ext in {".mp4", ".m4v", ".webm", ".ogv", ".mov"} else ".mp4"
                            limit = 100 * 1024 * 1024
                        target = capture_dir / f"{file_prefix_text}{media_type}_{slug}_{query_index:03d}_{len(records)+1:04d}{ext}"
                        downloaded = None
                        try:
                            downloaded = _download_media(url, target, media_type, limit)
                        except Exception as exc:
                            print("MEDIA_DIRECT_DOWNLOAD_FAILED:", source_name, media_type, type(exc).__name__, str(exc)[:140], flush=True)
                        if not downloaded and media_type == "image":
                            source_page = str(result.get("page_url") or result.get("source_page_url") or result.get("webpage_url") or "").strip()
                            if source_page.startswith(("http://", "https://")):
                                screenshot_target = target.with_name(target.stem + "_page_capture.jpg")
                                downloaded = _screenshot_public_page_image(source_page, url, screenshot_target)
                        if not downloaded:
                            continue
                        if downloaded["sha256"] in hashes:
                            Path(downloaded["file"]).unlink(missing_ok=True)
                            continue
                        hashes.add(downloaded["sha256"])
                        records.append({
                            "source": source_name,
                            "title": str(result.get("title") or query),
                            "description": str(result.get("description") or query),
                            "url": url,
                            "file": downloaded["file"],
                            "media_type": media_type,
                            "bytes": downloaded["bytes"],
                            "sha256": downloaded["sha256"],
                            "natural_dimensions": ([downloaded["width"], downloaded["height"]] if downloaded.get("width") and downloaded.get("height") else None),
                            "downloaded_original_media": True,
                        })
                        if media_type == "image":
                            image_total += 1
                        else:
                            video_total += 1
                        added_here += 1
                        print("MEDIA_FILE_DOWNLOADED:", source_name, media_type, downloaded["file"], downloaded["bytes"], flush=True)
                    source_counts[source_name] = source_counts.get(source_name, 0) + added_here
                except Exception as exc:
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    print("MEDIA_SOURCE_FAILED_CONTINUING:", source_name, media_type, status, type(exc).__name__, str(exc)[:160], flush=True)
                    if status in (403, 429):
                        blocked.add(source_name)
        if image_total >= desired_image_count and video_total >= desired_video_count:
            break

    print("MEDIA_SOURCE_TOTALS:", json.dumps(source_counts, ensure_ascii=False, sort_keys=True), flush=True)
    print("MEDIA_SOURCE_BLOCKED:", json.dumps(sorted(blocked)), flush=True)
    print("DOWNLOADED_MEDIA_TOTALS:", "images=", image_total, "videos=", video_total, flush=True)
    if not records:
        print("NO_REAL_MEDIA_DOWNLOADED: Gemini image fallback may still create storyboard stills.", flush=True)
    return records


def _loc_results(query: str, media_type: str) -> list[dict]:
    if media_type != "image": return []
    payload=get_json("https://www.loc.gov/photos/",params={"q":query,"fo":"json","c":30})
    out=[]
    for item in payload.get("results",[]):
        resources=item.get("image_url") or []; url=resources[-1] if resources else ""
        if url: out.append({"url":url,"title":item.get("title") or query,"description":item.get("description") or query,"page_url":item.get("id","")})
    return out

def _gbif_results(query: str, media_type: str) -> list[dict]:
    if media_type != "image": return []
    payload=get_json("https://api.gbif.org/v1/occurrence/search",params={"media_type":"StillImage","q":query,"limit":40})
    out=[]
    for item in payload.get("results",[]):
        for media in item.get("media") or []:
            url=media.get("identifier","")
            if url.startswith("http"): out.append({"url":url,"title":item.get("scientificName") or query,"description":media.get("title") or item.get("scientificName") or query,"license":media.get("license","")})
    return out

def _openi_results(query: str, media_type: str) -> list[dict]:
    if media_type != "image": return []
    payload=get_json("https://openi.nlm.nih.gov/api/search",params={"query":query,"m":40,"it":"x"})
    out=[]
    for item in payload.get("list") or payload.get("results") or []:
        url=item.get("imgLarge") or item.get("img") or item.get("image_url") or ""
        if url and not url.startswith("http"): url="https://openi.nlm.nih.gov"+url
        if url.startswith("http"): out.append({"url":url,"title":item.get("title") or query,"description":item.get("caption") or query})
    return out

def _smithsonian_results(query: str, media_type: str) -> list[dict]:
    if media_type != "image": return []
    key=os.getenv("SMITHSONIAN_API_KEY","").strip()
    if not key: return []
    payload=get_json("https://api.si.edu/openaccess/api/v1.0/search",params={"q":query,"api_key":key})
    out=[]
    for item in (payload.get("response") or {}).get("rows",[]):
        content=item.get("content") or {}; desc=content.get("descriptiveNonRepeating") or {}; online=desc.get("online_media") or {}
        for asset in online.get("media") or []:
            url=asset.get("content","")
            if url.startswith("http"): out.append({"url":url,"title":content.get("title") or query,"description":query,"page_url":desc.get("record_link","")})
    return out

def _europeana_results(query: str, media_type: str) -> list[dict]:
    if media_type != "image": return []
    key=os.getenv("EUROPEANA_API_KEY","").strip()
    if not key: return []
    payload=get_json("https://api.europeana.eu/record/v2/search.json",params={"wskey":key,"query":query,"media":True,"rows":30})
    out=[]
    for item in payload.get("items",[]):
        url=item.get("edmPreview") or ""
        if url.startswith("http"): out.append({"url":url,"title":(item.get("title") or [query])[0],"description":(item.get("dcDescription") or [query])[0],"page_url":item.get("guid","")})
    return out

def _exa_source_images(query: str, media_type: str) -> list[dict]:
    """Search all registered science-source domains through Exa, then extract page images."""
    if media_type != "image": return []
    key=os.getenv("EXA_AI","").strip()
    if not key: return []
    try:
        registry=json.loads(SCIENCE_TAXONOMY_PATH.with_name("science_media_sources.json").read_text(encoding="utf-8"))
        domains=list(dict.fromkeys(x.get("domain","") for x in registry.get("sources",[]) if x.get("domain")))
        payload=SESSION.post(EXA_SEARCH,json={"query":query,"type":"auto","numResults":12,"includeDomains":domains,"contents":{"text":{"maxCharacters":500}}},headers={"x-api-key":key,"Content-Type":"application/json"},timeout=55)
        payload.raise_for_status()
        pages=[x.get("url","") for x in payload.json().get("results",[]) if x.get("url","").startswith("http")][:12]
        images=_article_page_images(pages)
        for item in images: item["source"]="Science source websites via Exa"
        print("EXA_SOURCE_DOMAIN_SEARCH:",len(domains),"domains; pages=",len(pages),"images=",len(images),flush=True)
        return images
    except Exception as exc:
        print("EXA_SOURCE_DOMAIN_SEARCH_FAILED:",type(exc).__name__,str(exc)[:160],flush=True)
        return []

def collect_media_for_scenes(script: dict, research: dict) -> list[dict]:
    plan=script.get("visual_plan") or {}; scenes=plan.get("scenes") or []
    article_urls=[x.get("url","") for x in research.get("results",[]) if isinstance(x,dict) and x.get("url")]
    merged=[]; hashes=set(); urls=set(); article_urls_searched=False
    for index,scene in enumerate(scenes,1):
        kind=scene.get("asset_type")
        if kind not in {"image","video"}: continue
        queries=[str(q).strip() for q in [scene.get("search_query",""),*(scene.get("alternate_search_queries") or [])] if str(q).strip()]
        if not queries: continue
        use_article_urls=article_urls if kind=="image" and not article_urls_searched else []
        if use_article_urls: article_urls_searched=True
        found=collect_media(queries[0],queries[1:],desired_image_count=3 if kind=="image" else 0,desired_video_count=2 if kind=="video" else 0,article_urls=use_article_urls,file_prefix=f"scene_{int(scene.get('scene_no') or index):03d}")
        for item in found:
            digest=item.get("sha256",""); url=item.get("url","")
            if (digest and digest in hashes) or (url and url in urls): continue
            if digest: hashes.add(digest)
            if url: urls.add(url)
            item["scene_no"]=scene.get("scene_no",index); item["scene_search_query"]=queries[0]; merged.append(item)
        print("PER_SCENE_MEDIA_SEARCH_DONE:",scene.get("scene_no",index),"assets=",len(found),flush=True)
    return merged

def capture_article_screenshot_collage(article_urls: list[str], destination: Path) -> dict | None:
    urls=list(dict.fromkeys(str(x).strip() for x in article_urls if str(x).startswith(("http://","https://"))))[:3]
    if len(urls)<2: return None
    try:
        from playwright.sync_api import sync_playwright
        from PIL import Image,ImageDraw,ImageFont
        import io
        shots=[]
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            for url in urls:
                try:
                    page=browser.new_page(viewport={"width":1280,"height":760})
                    page.goto(url,wait_until="domcontentloaded",timeout=25000); page.wait_for_timeout(1000)
                    shots.append((page.screenshot(type="jpeg",quality=78),str(page.title() or "")[:100],urlparse(page.url).netloc)); page.close()
                except Exception as exc: print("ARTICLE_SCREENSHOT_FAILED:",type(exc).__name__,str(exc)[:120],flush=True)
            browser.close()
        if len(shots)<2: return None
        canvas=Image.new("RGB",(1080,1920),(12,20,34)); draw=ImageDraw.Draw(canvas)
        try: font=ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",26)
        except Exception: font=ImageFont.load_default()
        draw.text((50,55),"मूल शोध और समाचार स्रोत",font=font,fill="white")
        for i,(raw,title,host) in enumerate(shots):
            im=Image.open(io.BytesIO(raw)).convert("RGB"); im.thumbnail((980,430)); y=190+i*560
            canvas.paste(im,(50,y)); draw.text((55,y+440),(host+" | "+title)[:95],font=font,fill=(230,235,245))
        destination=Path(destination); destination.parent.mkdir(parents=True,exist_ok=True); canvas.save(destination,quality=88)
        return {"source":"Research article screenshot collage","title":"Original research article webpages","description":"Screenshots of source pages used in research","url":urls[0],"file":str(destination),"media_type":"image","is_article_screenshot_collage":True}
    except Exception as exc: print("ARTICLE_SCREENSHOT_COLLAGE_FAILED:",type(exc).__name__,str(exc)[:160],flush=True); return None

def _gemini_cookie_list(raw: str) -> list[dict]:
    """Parse browser JSON exports, Netscape cookies.txt files, or a Cookie header."""
    import http.cookies
    raw = (raw or "").strip()
    if not raw:
        return []

    # Browser extensions commonly export a JSON array (or a wrapper object).
    try:
        parsed = json.loads(raw)
    except Exception:
        parsed = None
    if isinstance(parsed, dict):
        parsed = parsed.get("cookies") or parsed.get("items")
    if isinstance(parsed, list):
        output = []
        for item in parsed:
            if not isinstance(item, dict) or not item.get("name") or item.get("value") is None:
                continue
            cookie = {
                "name": str(item["name"]), "value": str(item["value"]),
                "domain": str(item.get("domain") or ".google.com"),
                "path": str(item.get("path") or "/"),
                "secure": bool(item.get("secure", True)),
                "httpOnly": bool(item.get("httpOnly", False)),
            }
            expiry = item.get("expirationDate", item.get("expires"))
            try:
                if expiry is not None and float(expiry) > 0:
                    cookie["expires"] = float(expiry)
            except Exception:
                pass
            same_site = str(item.get("sameSite") or "").lower()
            if same_site in {"lax", "strict", "none"}:
                cookie["sameSite"] = same_site.capitalize()
            output.append(cookie)
        return output

    # Netscape cookies.txt: domain, include-subdomains, path, secure,
    # expiry, name and value are tab-separated. #HttpOnly_ is a domain prefix,
    # not a comment, and must be retained as the cookie's httpOnly flag.
    netscape = []
    for line in raw.splitlines():
        line = line.strip("\\r")
        if not line or line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue
        http_only = line.startswith("#HttpOnly_")
        if http_only:
            line = line[len("#HttpOnly_"):]
        fields = line.split("\\t")
        if len(fields) != 7:
            continue
        domain, include_subdomains, path, secure, expiry, name, value = fields
        if not domain or not name:
            continue
        cookie = {
            "name": name, "value": value, "domain": domain,
            "path": path or "/", "secure": secure.upper() == "TRUE",
            "httpOnly": http_only,
        }
        try:
            expires = int(expiry)
            if expires > 0:
                cookie["expires"] = expires
        except (TypeError, ValueError):
            pass
        netscape.append(cookie)
    if netscape:
        return netscape

    # Last fallback: a raw HTTP Cookie header.
    header = raw.removeprefix("Cookie:").strip()
    jar = http.cookies.SimpleCookie()
    try:
        jar.load(header)
    except Exception:
        return []
    return [
        {"name": name, "value": morsel.value, "domain": ".google.com",
         "path": "/", "secure": True, "httpOnly": False}
        for name, morsel in jar.items()
    ]


def generate_missing_gemini_images(script: dict, media: list[dict], max_images: int = 5) -> list[dict]:
    """Use the signed-in Gemini web app for storyboard scenes lacking a relevant image."""
    raw_cookies = os.getenv("GEMINI_COOKIES", "").strip()
    if not raw_cookies:
        print("GEMINI_WEB_IMAGE_FALLBACK_SKIPPED: GEMINI_COOKIES secret is empty", flush=True)
        return []
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        print("GEMINI_WEB_IMAGE_FALLBACK_SKIPPED: Playwright unavailable:", type(exc).__name__, flush=True)
        return []

    cookies = _gemini_cookie_list(raw_cookies)
    if not cookies:
        print("GEMINI_WEB_IMAGE_FALLBACK_SKIPPED: cookie value is not a supported JSON cookie array or Cookie header", flush=True)
        return []

    scenes = (script.get("visual_plan") or {}).get("scenes", [])
    missing = []
    for scene in scenes:
        if scene.get("asset_type") != "image":
            continue
        queries = [str(scene.get("search_query", ""))] + [str(x) for x in (scene.get("alternate_search_queries") or [])]
        candidates = [x for x in media if x.get("media_type") == "image" and x.get("scene_no") == scene.get("scene_no")]
        best_score = max((_relevance(x.get("title", ""), x.get("description", ""), queries) for x in candidates), default=0.0)
        if best_score < 0.18:
            missing.append(scene)
    if not missing:
        print("GEMINI_WEB_IMAGE_FALLBACK_NOT_NEEDED: every image scene has a matching downloaded image", flush=True)
        return []

    generated = []
    output_dir = OUT / "media" / "gemini_generated"
    output_dir.mkdir(parents=True, exist_ok=True)
    print("GEMINI_WEB_IMAGE_FALLBACK_START:", "missing_scenes=", len(missing), "generation_limit=", max_images, flush=True)

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            try:
                context = browser.new_context(viewport={"width": 1440, "height": 1200}, device_scale_factor=1)
                context.add_cookies(cookies)
                page = context.new_page()
                page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=90000)
                page.wait_for_timeout(7000)
                if "accounts.google.com" in page.url or "ServiceLogin" in page.url:
                    raise RuntimeError("Gemini did not accept the supplied session; check that the exported cookies are current.")
                completed = 0
                for scene in missing[:max_images]:
                    query = str(scene.get("search_query") or script.get("topic") or "science research").strip()
                    description = str(scene.get("visual_description") or scene.get("narration_excerpt") or query).strip()
                    prompt = (
                        "Generate one original, highly relevant, photorealistic editorial science image for a Hindi educational vertical video. "
                        "Visual subject: " + query + ". Scene details: " + description[:700] + ". "
                        "Make the central scientific subject unmistakable, visually rich, realistic and factually plausible. "
                        "Create a true edge-to-edge full-bleed 9:16 image, not a poster, card, slide, screenshot, or framed illustration. "
                        "Absolutely no text, letters, numbers, captions, title, header, top banner, top strip, footer, watermark, logo, UI, "
                        "border, outline, frame, picture frame, rectangular box, inset panel, rounded card, white margin, black margin, "
                        "split-screen, collage, or decorative corner marks. Do not place any separate object or graphic bar at the top. "
                        "The scientific scene itself must fill the entire canvas naturally from edge to edge, with no visible enclosing box. "
                        "Compose for a 9:16 portrait video frame, with the main subject centered and enough visual detail."
                    )
                    before = set(page.locator("img").evaluate_all("(els) => els.map(e => e.currentSrc || e.src).filter(Boolean)"))
                    editor = page.locator("rich-textarea [contenteditable='true']").last
                    if editor.count() == 0:
                        editor = page.locator("[contenteditable='true']").last
                    if editor.count() == 0:
                        raise RuntimeError("Could not find Gemini's message composer; the web app layout may have changed.")
                    editor.fill(prompt)
                    editor.press("Enter")
                    chosen = None
                    for poll in range(90):
                        page.wait_for_timeout(2000)
                        items = page.locator("img").evaluate_all(
                            "(els) => els.map((e,i) => ({i,src:e.currentSrc||e.src,alt:e.alt||'',w:e.naturalWidth||0,h:e.naturalHeight||0}))"
                        )
                        fresh = [x for x in items if x["src"] and x["src"] not in before and x["w"] >= 400 and x["h"] >= 400]
                        if fresh:
                            fresh.sort(key=lambda x: (("generated" in x["alt"].lower()) * 10, x["w"] * x["h"]), reverse=True)
                            chosen = fresh[0]
                            break
                    if not chosen:
                        print("GEMINI_IMAGE_SCENE_TIMEOUT:", scene.get("scene_no"), flush=True)
                        continue
                    destination = output_dir / f"gemini_scene_{int(scene.get('scene_no') or completed+1):03d}.png"
                    page.locator("img").nth(chosen["i"]).screenshot(path=str(destination), timeout=45000)
                    from PIL import Image
                    with Image.open(destination) as image:
                        image.verify()
                    with Image.open(destination) as image:
                        width, height = image.size
                    if width < 300 or height < 300:
                        destination.unlink(missing_ok=True)
                        print("GEMINI_IMAGE_REJECTED_SMALL:", scene.get("scene_no"), width, height, flush=True)
                        continue
                    import hashlib
                    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
                    record = {
                        "source": "Gemini web image generation",
                        "title": query,
                        "description": description,
                        "url": "https://gemini.google.com/app",
                        "file": str(destination.relative_to(ROOT)),
                        "media_type": "image",
                        "bytes": destination.stat().st_size,
                        "sha256": digest,
                        "natural_dimensions": [width, height],
                        "downloaded_original_media": False,
                        "ai_generated": True,
                        "scene_no": scene.get("scene_no"),
                    }
                    generated.append(record)
                    scene["gemini_generated_image"] = record["file"]
                    completed += 1
                    print("GEMINI_IMAGE_GENERATED:", scene.get("scene_no"), record["file"], width, height, flush=True)
                    page.wait_for_timeout(8000)
                context.close()
            finally:
                browser.close()
    except Exception as exc:
        print("GEMINI_WEB_IMAGE_FALLBACK_FAILED_CONTINUING:", type(exc).__name__, str(exc)[:180], flush=True)
    print("GEMINI_WEB_IMAGE_FALLBACK_TOTAL:", len(generated), flush=True)
    return generated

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
        scene_no = scene.get("scene_no")
        scene_candidates = [x for x in candidates if x.get("scene_no") == scene_no]
        available = [x for x in scene_candidates if x["file"] not in used]
        if not available: available = scene_candidates
        if not available: return None
        best = max(available, key=lambda x: _relevance(x.get("title", ""), x.get("description", ""), query_list))
        used.add(best["file"])
        return best
    if plan_scenes:
        for scene in plan_scenes:
            kind = scene.get("asset_type")
            collage_file = str(scene.get("article_collage_file") or "").strip()
            if collage_file and (ROOT / collage_file).is_file():
                base_sequence.append((ROOT / collage_file, True))
                continue
            if kind == "video":
                asset = choose_asset([x for x in media if x["media_type"] == "video"], scene, used_videos)
                if asset:
                    base_sequence.append((ROOT / asset["file"], False))
                    continue
                from dual_visual_judge import create_stat_card
                card_path=create_stat_card(scene,OUT/"media"/"stat_cards"/f"scene_{int(scene.get('scene_no') or 0):03d}_video_fallback.png")
                base_sequence.append((card_path,True))
                continue
            selected_file = str(scene.get("selected_media_file") or "").strip()
            if selected_file:
                asset = next((x for x in media if x.get("file") == selected_file), None)
                if asset:
                    used_images.add(asset["file"])
                    base_sequence.append((ROOT / asset["file"], True))
                    continue
            generated_file = scene.get("gemini_generated_image")
            asset = next((x for x in media if x.get("file") == generated_file), None) if generated_file else None
            if asset:
                used_images.add(asset["file"])
                base_sequence.append((ROOT / asset["file"], True))
                continue
            if scene.get("visual_selection_status") in {"stat_card_no_dual_consensus", "stat_card_no_scene_media"}:
                from dual_visual_judge import create_stat_card
                card_path = create_stat_card(scene, OUT / "media" / "stat_cards" / f"scene_{int(scene.get('scene_no') or 0):03d}.png")
                base_sequence.append((card_path, True))
                continue
            asset = choose_asset([x for x in media if x["media_type"] == "image"], scene, used_images)
            if asset: base_sequence.append((ROOT / asset["file"], True))
    else:
        base_sequence = [(p, False) for p in clips] + [(p, True) for p in images]
    # When a storyboard exists, only its scene-matched assets are rendered; do not append unrelated leftovers.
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
        # Keep the complete original photo/video visible without stretching or cropping.
        # Fill unused portrait space with a softly blurred, cover-scaled copy behind it.
        filters.append(
            f"[{i}:v]split=2[bgraw{i}][fgraw{i}];"
            f"[bgraw{i}]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,boxblur=24:12[bg{i}];"
            f"[fgraw{i}]scale=1080:1920:force_original_aspect_ratio=decrease[fg{i}];"
            f"[bg{i}][fg{i}]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,"
            f"format=yuv420p,trim=duration=5,settb=AVTB,setpts=PTS-STARTPTS[v{i}]"
        )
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
    script["visual_plan"] = plan
    queries = plan.get("image_search_queries", []) + plan.get("video_search_queries", []) + plan.get("fallback_search_queries", [])
    media = collect_media(script["topic"], queries)
    generated = generate_missing_gemini_images(script, media)
    media.extend(generated)
    if not media: raise RuntimeError("No usable downloaded or Gemini-generated visual assets are available.")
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