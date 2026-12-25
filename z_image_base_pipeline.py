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

CHECKPOINT_BRANCH = os.getenv("GITHUB_CHECKPOINT_BRANCH", "science-reel-checkpoints").strip()
CHECKPOINT_RUN_ID = os.getenv("GITHUB_RUN_ID", "").strip()

def _checkpoint_local_path(name: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", str(name))
    return OUT / "checkpoints" / f"{safe}.json"

def load_checkpoint(name: str):
    """Load this workflow run's stage output, preferring the durable GitHub checkpoint."""
    local = _checkpoint_local_path(name)
    token = (os.getenv("GH_HISTORY_TOKEN") or os.getenv("GITHUB_TOKEN") or "").strip()
    repository = os.getenv("GITHUB_REPOSITORY", "").strip()
    if token and repository and CHECKPOINT_RUN_ID:
        path = f"runs/{CHECKPOINT_RUN_ID}/{local.name}"
        url = f"https://api.github.com/repos/{repository}/contents/{path}"
        try:
            response = requests.get(url, headers={"Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
                params={"ref": CHECKPOINT_BRANCH}, timeout=30)
            if response.status_code == 200:
                import base64
                value = json.loads(base64.b64decode(response.json()["content"]).decode("utf-8"))
                local.parent.mkdir(parents=True, exist_ok=True)
                local.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
                print("CHECKPOINT_RESTORED_FROM_GITHUB:", name, "run", CHECKPOINT_RUN_ID, flush=True)
                return value
            if response.status_code not in (404, 409):
                response.raise_for_status()
        except Exception as exc:
            print("CHECKPOINT_REMOTE_READ_WARNING:", name, type(exc).__name__, str(exc)[:180], flush=True)
    if local.is_file():
        try:
            value = json.loads(local.read_text(encoding="utf-8"))
            print("CHECKPOINT_RESTORED_LOCAL:", name, flush=True)
            return value
        except Exception as exc:
            print("CHECKPOINT_LOCAL_READ_WARNING:", name, type(exc).__name__, str(exc)[:180], flush=True)
    return None

def save_checkpoint(name: str, value) -> None:
    """Atomically save a stage and mirror it to a run-scoped GitHub branch."""
    import base64
    local = _checkpoint_local_path(name)
    local.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2)
    temporary = local.with_suffix(".json.tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(local)
    token = (os.getenv("GH_HISTORY_TOKEN") or os.getenv("GITHUB_TOKEN") or "").strip()
    repository = os.getenv("GITHUB_REPOSITORY", "").strip()
    if not (token and repository and CHECKPOINT_RUN_ID):
        return
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    api = f"https://api.github.com/repos/{repository}"
    try:
        ref = requests.get(f"{api}/git/ref/heads/{CHECKPOINT_BRANCH}", headers=headers, timeout=30)
        if ref.status_code == 404:
            main_ref = requests.get(f"{api}/git/ref/heads/main", headers=headers, timeout=30)
            main_ref.raise_for_status()
            created = requests.post(f"{api}/git/refs", headers=headers,
                json={"ref": f"refs/heads/{CHECKPOINT_BRANCH}", "sha": main_ref.json()["object"]["sha"]},
                timeout=30)
            if created.status_code not in (201, 422):
                created.raise_for_status()
        elif not ref.ok:
            ref.raise_for_status()
        path = f"runs/{CHECKPOINT_RUN_ID}/{local.name}"
        content_url = f"{api}/contents/{path}"
        existing = requests.get(content_url, headers=headers, params={"ref": CHECKPOINT_BRANCH}, timeout=30)
        sha = existing.json().get("sha") if existing.status_code == 200 else None
        if existing.status_code not in (200, 404):
            existing.raise_for_status()
        body = {"message": f"checkpoint: {CHECKPOINT_RUN_ID} {name}",
                "content": base64.b64encode(payload.encode("utf-8")).decode("ascii"),
                "branch": CHECKPOINT_BRANCH}
        if sha: body["sha"] = sha
        written = requests.put(content_url, headers=headers, json=body, timeout=30)
        written.raise_for_status()
        print("CHECKPOINT_PERSISTED_TO_GITHUB:", name, "run", CHECKPOINT_RUN_ID, flush=True)
    except Exception as exc:
        print("CHECKPOINT_REMOTE_WRITE_WARNING:", name, type(exc).__name__, str(exc)[:220], flush=True)




def clear_checkpoint(name: str) -> None:
    """Remove a rejected candidate's checkpoint locally and from the run-scoped GitHub branch."""
    local = _checkpoint_local_path(name)
    try:
        local.unlink(missing_ok=True)
    except Exception as exc:
        print("CHECKPOINT_LOCAL_CLEAR_WARNING:", name, type(exc).__name__, str(exc)[:160], flush=True)
    token = (os.getenv("GH_HISTORY_TOKEN") or os.getenv("GITHUB_TOKEN") or "").strip()
    repository = os.getenv("GITHUB_REPOSITORY", "").strip()
    if not (token and repository and CHECKPOINT_RUN_ID):
        return
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    path = f"runs/{CHECKPOINT_RUN_ID}/{local.name}"
    url = f"https://api.github.com/repos/{repository}/contents/{path}"
    try:
        response = requests.get(url, headers=headers, params={"ref": CHECKPOINT_BRANCH}, timeout=30)
        if response.status_code == 404:
            return
        response.raise_for_status()
        payload = response.json()
        deleted = requests.delete(url, headers=headers, json={
            "message": f"discard rejected science candidate checkpoint: {name}",
            "sha": payload["sha"], "branch": CHECKPOINT_BRANCH,
        }, timeout=30)
        if deleted.status_code != 404:
            deleted.raise_for_status()
        print("REJECTED_CANDIDATE_CHECKPOINT_CLEARED:", name, flush=True)
    except Exception as exc:
        raise RuntimeError(f"Could not clear rejected candidate checkpoint {name}: {type(exc).__name__}: {str(exc)[:180]}") from exc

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
    history = [x for x in (excluded_topics or []) if isinstance(x, dict)]
    excluded = []
    for item in history:
        title = str(item.get("title") or "").strip()
        topic = str(item.get("topic") or "").strip()
        urls = [str(x).strip() for x in (item.get("source_urls") or []) if str(x).strip()]
        descriptor = " | ".join(x for x in [title, topic, *urls[:3]] if x)
        if descriptor: excluded.append(descriptor)
    branch = selected_branch or {}
    focus = f"{branch.get('science_branch', 'science')} / {branch.get('science_subbranch', 'new research')}"
    # Keep the full history in the exclusion context. The candidate gate below is
    # authoritative and checks every result against every stored published/generated topic.
    exclusion_context = "; ".join(excluded[-40:])
    base_query = (
        f"Find genuinely NEW scientific discoveries, peer-reviewed research, or science news "
        f"first reported within the last 7 days, specifically in {focus}. Current date: {date.today():%Y-%m-%d}. "
        "Prioritize newly published primary research and recent discoveries. Do NOT return a new article "
        "about an old discovery, a retrospective, an anniversary, an update that merely rephrases an old story, "
        "or any event already covered in the exclusion list. Previously covered topics and source URLs: "
        + exclusion_context
    )
    last = None
    for attempt in range(3):
        try:
            payload = {
                "query": base_query + (
                    "" if attempt == 0 else
                    f". Search for a completely different, distinct discovery not related to any earlier result; search attempt {attempt + 1}."
                ),
                "type": "auto", "numResults": 20,
                "contents": {"text": {"maxCharacters": 1600}},
            }
            response = SESSION.post(EXA_SEARCH, json=payload,
                                    headers={"x-api-key": key, "Content-Type": "application/json"}, timeout=60)
            response.raise_for_status()
            raw_results = response.json().get("results", [])
            if not raw_results:
                raise RuntimeError("Exa returned no current science results.")
            accepted = []
            rejected = 0
            for item in raw_results:
                title = str(item.get("title") or "").strip()
                url = str(item.get("url") or "").strip()
                published = item.get("publishedDate")
                if not title or not url:
                    rejected += 1
                    continue
                # Reject dated articles older than seven days. Missing dates are
                # retained only if the topic/source does not match prior history.
                if published:
                    try:
                        published_dt = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
                        if published_dt.tzinfo is None:
                            published_dt = published_dt.replace(tzinfo=timezone.utc)
                        age_days = (datetime.now(timezone.utc) - published_dt.astimezone(timezone.utc)).total_seconds() / 86400
                        if age_days > 7 or age_days < -1:
                            rejected += 1
                            print("EXA_STALE_RESULT_REJECTED:", title[:140], "published=", published, flush=True)
                            continue
                    except (TypeError, ValueError):
                        print("EXA_RESULT_DATE_UNPARSEABLE:", title[:120], "published=", published, flush=True)
                if _topic_is_duplicate(title, history, title, [url]):
                    rejected += 1
                    print("EXA_DUPLICATE_RESULT_REJECTED:", title[:160], flush=True)
                    continue
                accepted.append({
                    "title": title, "url": url, "published_date": published,
                    "text": (item.get("text") or "")[:1600],
                })
            print("EXA_CANDIDATES_FILTERED:", "received", len(raw_results),
                  "accepted", len(accepted), "rejected", rejected, "history", len(history), flush=True)
            if accepted:
                return {
                    "results": accepted[:10],
                    "excluded_recent_topics": excluded,
                    "selected_branch": {k: v for k, v in branch.items() if k != "all_subbranches"},
                }
            last = RuntimeError("All Exa candidates were stale or matched previously covered topics.")
            print("EXA_NO_UNSEEN_FRESH_CANDIDATE_RETRY:", attempt + 1, flush=True)
        except Exception as exc:
            last = exc
            print("EXA_TOPIC_RETRY:", attempt + 1, type(exc).__name__, str(exc)[:180], flush=True)
            if attempt < 2: time.sleep(10)
    raise RuntimeError("Exa could not find a fresh, unpublished science topic after 3 searches; no old story was accepted.") from last

def _gemini_client():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is missing.")
    # No application-level request timeout: let the provider finish its response.
    # A fresh client is created for every attempt so failed transports are not reused.
    return genai.Client(api_key=key)


def _model_routes(task: str) -> list[tuple[str, str]]:
    """Use only the two requested Gemini models, always in the same order."""
    return [
        ("gemini", "gemini-3.5-flash-lite"),
        ("gemini", "gemini-3.5-flash"),
    ]

def _generate_json(prompt: str, label: str, task: str = "visual") -> tuple[dict, str]:
    """Retry Lite three times, Flash three times, then repeat the same cycle until success.

    No model is permanently blacklisted. A provider-side 4xx/5xx response does not
    cause a completed upstream stage to run again; callers checkpoint each stage.
    """
    if not os.getenv("GEMINI_API_KEY", "").strip():
        raise RuntimeError("GEMINI_API_KEY is missing; both configured routes use Gemini.")
    routes = _model_routes(task)
    cycle = 0
    while True:
        cycle += 1
        print(f"MODEL_{label}_CYCLE_START:", cycle, "task", task, "models",
              ",".join(model for _, model in routes), flush=True)
        for provider, model in routes:
            for attempt in range(1, 4):
                client = None
                try:
                    client = _gemini_client()
                    result = client.models.generate_content(
                        model=model, contents=prompt,
                        config=types.GenerateContentConfig(response_mime_type="application/json"),
                    )
                    raw = (result.text or "").strip()
                    if not raw:
                        raise ValueError("Model returned an empty response.")
                    parsed = json.loads(raw)
                    if not isinstance(parsed, dict):
                        raise ValueError("Model response JSON must be an object.")
                    print(f"MODEL_{label}_SUCCESS:", provider, model, "cycle", cycle,
                          "attempt", attempt, "task", task, flush=True)
                    return parsed, model
                except Exception as exc:
                    response = getattr(exc, "response", None)
                    status = (getattr(response, "status_code", None) or getattr(exc, "code", None)
                              or getattr(exc, "status_code", None) or getattr(exc, "status", None))
                    print(f"MODEL_{label}_FAILED:", model, "cycle", cycle, "attempt", attempt,
                          "of 3", "status", status, type(exc).__name__, str(exc)[:220], flush=True)
                    if attempt < 3:
                        print(f"MODEL_{label}_IMMEDIATE_RETRY:", model, "next_attempt", attempt + 1, flush=True)
                finally:
                    if client is not None:
                        close = getattr(client, "close", None)
                        if callable(close):
                            try: close()
                            except Exception as close_exc:
                                print("GEMINI_CLIENT_CLOSE_WARNING:", type(close_exc).__name__,
                                      str(close_exc)[:160], flush=True)
            print(f"MODEL_{label}_SWITCHING_MODEL:", model, "after 3 attempts", flush=True)

def review_research(research: dict) -> dict:
    """Review Exa evidence and flag uncertainty without adding unsupported facts."""
    prompt = (
        "You are a careful science-research editor. Review ONLY the supplied Exa results. "
        "Do not browse, invent facts, infer missing measurements, or treat headlines as proof. "
        "Separate claims directly supported by the supplied source text from claims that need "
        "verification. Note publication-date gaps, weak/secondary sourcing, disagreements, and "
        "limitations. If the evidence is insufficient, say so plainly. Return strict JSON only "
        "with keys: supported_findings (array of concise strings), uncertain_or_unverified "
        "(array), source_quality_notes (array), contradictions (array), safe_topic_angle (string). "
        "Every statement must be traceable to the supplied result title, URL, date, or text.\n"
        "EXA RESULTS:\n" + json.dumps(research, ensure_ascii=False)
    )
    review, model = _generate_json(prompt, "RESEARCH_REVIEW", task="research_review")
    for key in ("supported_findings", "uncertain_or_unverified", "source_quality_notes", "contradictions"):
        if not isinstance(review.get(key), list):
            raise ValueError(f"Research review field {key} must be a list.")
    review["model_used"] = model
    research["model_review"] = review
    print("RESEARCH_REVIEW_VALIDATED:", model, flush=True)
    return research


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
        "आप अनुभवी हिंदी विज्ञान पत्रकार, SEO संपादक और Chatterbox-अनुकूल कथावाचक हैं। निर्धारित विज्ञान शाखा और उपशाखा के भीतर से एक विशिष्ट, सीमित और स्पष्ट वैज्ञानिक खोज/घटना चुनें; केवल physics, biology या space जैसे सामान्य क्षेत्र को topic न बनाएं। उसी खोज को शीर्षक बदलकर दोबारा न लें। चैनल केवल अंतरिक्ष नहीं, पूरे विज्ञान क्षेत्र की ताज़ा खबरें कवर करता है: भौतिकी, जीवविज्ञान, चिकित्सा, रसायन, जलवायु, पृथ्वी-विज्ञान, रोबोटिक्स, कृत्रिम बुद्धिमत्ता, ऊर्जा, सामग्री-विज्ञान, गणित और अंतरिक्ष विज्ञान। शोध में सबसे नया, महत्वपूर्ण और दर्शकों के लिए उपयोगी विषय चुनें। "
        "Chatterbox के लिए ऐसी स्वाभाविक हिंदी narration लिखें जिसकी अवधि विषय के अनुसार हो; कोई अधिकतम समय या शब्द-सीमा नहीं है। कम से कम 200 शब्द। कोई अधिकतम शब्द-सीमा नहीं। विषय की जटिलता और जरूरी तथ्यों के अनुसार जितनी narration स्वाभाविक रूप से आवश्यक हो उतनी लिखें; केवल शब्द बढ़ाने के लिए दोहराव न करें। वाक्यों की कोई निश्चित शब्द-सीमा न रखें; हर वाक्य की लंबाई उसके विचार, वैज्ञानिक स्पष्टता और स्वाभाविक बोलचाल के अनुसार स्वयं तय करें। एक वाक्य में जहाँ संभव हो एक मुख्य विचार रखें; जरूरत पड़ने पर जटिल बात को छोटे, सहज वाक्यों में बाँटें। Chatterbox में साफ उच्चारण के लिए सरल देवनागरी शब्द, स्वाभाविक विराम और उचित पूर्णविराम/अल्पविराम रखें। कठिन संयुक्ताक्षर, लंबे अंग्रेज़ी शब्द, अंग्रेज़ी संक्षिप्त रूप, कोष्ठक, स्लैश, इमोजी, बुलेट और दृश्य निर्देश न लिखें। वैज्ञानिक नामों का आसान देवनागरी उच्चारण दें। अंक, तारीख और इकाइयाँ शब्दों में लिखें। अनावश्यक अल्पविराम न लगाएँ। "
        "स्थापित तथ्य, वैज्ञानिक सिद्धांत, परिकल्पना और शुरुआती/अप्रमाणित शोध को स्पष्ट रूप से अलग करें; hypothesis को सिद्ध तथ्य न बताएं। शोध से बाहर तथ्य न गढ़ें। "
        "NARRATION की शुरुआत अनिवार्य रूप से एक स्वाभाविक, विषय-विशिष्ट दर्शक-प्रश्न से करें, जैसे ‘क्या आप जानते हैं...?’ या ‘क्या आपको पता है...?’। पहला वाक्य प्रश्न होना चाहिए और उसका उत्तर आगे narration में स्पष्ट रूप से देना चाहिए। प्रश्न उपलब्ध शोध और स्रोतों पर आधारित हो; भ्रामक, अतिरंजित या clickbait दावा न हो। हर Reel में शुरुआती प्रश्न का ढाँचा और शब्दावली बदलें; एक ही template बार-बार न दोहराएँ। शीर्षक या caption से narration शुरू न करें। सरल व्याख्या और यादगार निष्कर्ष रखें। "
        "केवल दिए गए Exa research.results में मौजूद एक नई खोज पर स्क्रिप्ट लिखें। Exa स्रोतों से बाहर कोई दूसरी घटना, पुरानी प्रसिद्ध खोज या अपनी याददाश्त से विषय न चुनें। विषय और मूल घटना पिछले सभी प्रकाशित/generated विषयों से अलग होना अनिवार्य है। दिए गए शोध में कोई नया विषय न हो तो साफ बताएं; पुरानी घटना को नए शीर्षक से प्रस्तुत न करें। पहले प्रकाशित विषयों को दोबारा न चुनें, उसी घटना को नए शब्दों में भी न दोहराएँ। Facebook Reel के लिए caption SEO-अनुकूल हो: मुख्य वैज्ञानिक कीवर्ड शुरुआती पंक्ति में, खोज/खबर का स्पष्ट लाभ, सरल हिंदी, स्वाभाविक प्रश्न या चर्चा आमंत्रण, अनावश्यक keyword stuffing नहीं। hashtags में 5-8 टैग हों: विषय-विशिष्ट हिंदी/अंग्रेज़ी टैग, शाखा टैग और व्यापक विज्ञान/रील टैग का संतुलन; केवल संबंधित और प्रचलित विज्ञान टैग, असंबंधित वायरल टैग नहीं। caption और hashtags पोस्ट के लिए हों, narration में नहीं। JSON लौटाएँ: topic, title (80 अक्षर तक), narration (कम से कम 200 शब्द; कोई अधिकतम सीमा नहीं), caption, hashtags (5-8), seo_keywords (5-8), source_notes, source_urls (केवल दिए स्रोत), visual_search_queries (खाली array)। Research: "
        + json.dumps(research, ensure_ascii=False) + "\nपहले प्रकाशित और generate किए गए सभी विषय (पूरी history; कोई recent-only सीमा नहीं): " + json.dumps(excluded, ensure_ascii=False)
    )
    last = None
    for correction in range(3):
        try:
            obj, model = _generate_json(prompt, "SCRIPT", task="narration")
            if any(not str(obj.get(k, "")).strip() for k in ("topic", "title", "narration", "caption")):
                raise ValueError("Gemini script JSON is missing required fields.")
            words = len(obj["narration"].split())
            if words < 200: raise ValueError(f"Chatterbox narration must contain at least 200 words; got {words}. There is no maximum word limit.")
            sentences = [x.strip() for x in re.split(r"(?<=[।?!])\s*", obj["narration"]) if x.strip()]
            if not sentences or not re.search(r"[?？]\s*$", sentences[0]):
                raise ValueError("Narration must begin with a clear, topic-specific question ending in ?; answer it later in the narration.")
            longest_sentence = max((len(x.split()) for x in sentences), default=0)
            # No sentence-length ceiling: short sentences are a narration style preference only.
            allowed_urls = {str(x.get("url") or "").rstrip("/").casefold() for x in (research.get("results") or []) if isinstance(x, dict) and x.get("url")}
            script_urls = {str(x).rstrip("/").casefold() for x in (obj.get("source_urls") or []) if str(x).strip()}
            if not script_urls or not script_urls.issubset(allowed_urls):
                raise ValueError("Script source_urls must come only from the current Exa research results.")
            if _topic_is_duplicate(obj["topic"], history, obj.get("title", ""), obj.get("source_urls", [])):
                raise ValueError("Gemini selected a previously generated, published, or near-duplicate story. Request a completely different Exa discovery; do not rewrite the same event.")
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
            obj["tts_style"] = "Hindi conversational for Chatterbox; no fixed sentence word-count; natural sentence length; clear Devanagari pronunciation; natural pauses and punctuation; numbers written as words"
            print("SCRIPT_VALIDATED:", words, "words; model:", model, flush=True)
            return obj
        except Exception as exc:
            last = exc; print("SCRIPT_VALIDATION_RETRY:", correction + 1, type(exc).__name__, str(exc)[:200], flush=True)
            prompt += "\nपिछला उत्तर स्वीकार नहीं हुआ: " + str(exc)[:240] + ". उसी शोध से सही JSON और कम से कम 200 शब्द की आसान Chatterbox narration फिर से दें। narration का पहला वाक्य विषय-विशिष्ट प्रश्न होना चाहिए और आगे उसका उत्तर देना चाहिए। कोई अधिकतम शब्द-सीमा नहीं है।"
            # Retry the corrected prompt immediately; do not add model wait time.
    raise RuntimeError("Gemini could not produce a valid, non-duplicate Chatterbox script after 3 correction attempts.") from last


def _fallback_visual_plan(script: dict, research: dict) -> dict:
    """Create a useful, shot-level fallback storyboard without model access."""
    narration = str(script.get("narration", "")).strip()
    sentences = [x.strip() for x in re.split(r"(?<=[।?!])\\s*", narration) if x.strip()]
    if not sentences:
        sentences = [narration or str(script.get("title", "Science discovery"))]
    topic = str(script.get("topic") or script.get("title") or "science research").strip()
    title = next((str(x.get("title","")).strip() for x in research.get("results",[]) if isinstance(x,dict) and x.get("title")), topic)
    count = max(5, min(30, (len(sentences)+2)//3))
    scenes=[]
    for i in range(count):
        a=round(i*len(sentences)/count); b=round((i+1)*len(sentences)/count)
        excerpt=" ".join(sentences[a:b]).strip() or sentences[min(a,len(sentences)-1)]
        kind="video" if i < max(1,min(5,round(count*.2))) else "image"
        query=f"{topic} {title} scientific research"
        scenes.append({
            "scene_no":i+1,"narration_excerpt":excerpt,"asset_type":kind,
            "visual_description":f"Science visual directly illustrating: {excerpt[:220]}",
            "duration_seconds":6,"illustrative":True,
            "shots":[{
                "shot_id":f"{i+1:02d}A","script_text":excerpt,"duration_seconds":6,
                "asset_type":kind,"visual_description":f"Clear, literal visual for {excerpt[:180]}",
                "search_queries":[query, f"{topic} laboratory research visual", f"{topic} scientific illustration"],
                "preferred_sources":["Wikimedia Commons","Openverse","Pexels","Pixabay","NIH"],
                "fallback_queries":[f"{topic} educational animation",f"{topic} microscopy"],
                "motion":"slow_zoom_in" if kind=="image" else "steady_motion",
                "overlay_text":""
            }]
        })
    return {"scenes":scenes,"image_search_queries":[x["shots"][0]["search_queries"][0] for x in scenes if x["asset_type"]=="image"],
            "video_search_queries":[x["shots"][0]["search_queries"][0] for x in scenes if x["asset_type"]=="video"],
            "fallback_search_queries":[f"{topic} scientific research photographs",f"{topic} laboratory",f"{topic} scientific illustration"],
            "model_used":"local_storyboard_fallback","fallback_reason":"Gemini storyboard unavailable or invalid"}


def _normalize_visual_plan(plan: dict) -> dict:
    """Normalize Gemini's scene/shot JSON into a stable machine-readable schema."""
    normalized=[]
    for scene_index, raw in enumerate(plan.get("scenes",[]),1):
        if not isinstance(raw,dict): continue
        scene=dict(raw); scene_no=int(scene.get("scene_no") or scene_index)
        raw_shots=scene.get("shots")
        if not isinstance(raw_shots,list) or not raw_shots:
            raw_shots=[{
                "shot_id":f"{scene_no:02d}A","script_text":scene.get("narration_excerpt",""),
                "duration_seconds":scene.get("duration_seconds",5),"asset_type":scene.get("asset_type","image"),
                "visual_description":scene.get("visual_description",""),
                "search_queries":[scene.get("search_query","")]+list(scene.get("alternate_search_queries") or []),
                "preferred_sources":scene.get("preferred_sources",[]),
                "fallback_queries":scene.get("fallback_search_queries",[]),
                "motion":scene.get("motion","slow_zoom_in"),"overlay_text":scene.get("overlay_text","")
            }]
        shots=[]
        for shot_index, raw_shot in enumerate(raw_shots,1):
            if not isinstance(raw_shot,dict): continue
            shot=dict(raw_shot); kind=str(shot.get("asset_type") or scene.get("asset_type") or "image").lower()
            if kind not in {"image","video"}: kind="image"
            queries=shot.get("search_queries")
            if not isinstance(queries,list): queries=[shot.get("search_query","")]+list(shot.get("alternate_search_queries") or [])
            queries=list(dict.fromkeys(str(q).strip() for q in queries if str(q).strip()))
            if not queries:
                raise ValueError(f"Scene {scene_no} shot {shot_index} has no search query.")
            shot.update({"shot_id":str(shot.get("shot_id") or f"{scene_no:02d}{chr(64+shot_index)}"),
                         "asset_type":kind,"search_queries":queries[:6],
                         "duration_seconds":max(1.0,min(20.0,float(shot.get("duration_seconds") or 5))),
                         "visual_description":str(shot.get("visual_description") or scene.get("visual_description") or ""),
                         "preferred_sources":shot.get("preferred_sources") if isinstance(shot.get("preferred_sources"),list) else [],
                         "fallback_queries":shot.get("fallback_queries") if isinstance(shot.get("fallback_queries"),list) else [],
                         "motion":str(shot.get("motion") or "slow_zoom_in"),
                         "overlay_text":str(shot.get("overlay_text") or "")})
            shots.append(shot)
        if not shots: continue
        scene.update({"scene_no":scene_no,"shots":shots,
                      "asset_type":shots[0]["asset_type"],
                      "search_query":shots[0]["search_queries"][0],
                      "alternate_search_queries":shots[0]["search_queries"][1:]})
        normalized.append(scene)
    if not normalized: raise ValueError("Storyboard has no valid scenes or shots.")
    plan["scenes"]=normalized
    plan["image_search_queries"]=[q for sc in normalized for sh in sc["shots"] if sh["asset_type"]=="image" for q in sh["search_queries"][:1]]
    plan["video_search_queries"]=[q for sc in normalized for sh in sc["shots"] if sh["asset_type"]=="video" for q in sh["search_queries"][:1]]
    plan.setdefault("fallback_search_queries",[])
    return plan


def make_visual_plan(script: dict, research: dict, correction: str = "") -> dict:
    cached = load_checkpoint("visual_plan")
    if isinstance(cached, dict) and cached.get("scenes"):
        print("VISUAL_PLAN_SKIPPED: completed checkpoint already exists", flush=True)
        return cached
    prompt = (
        "आप science Reel के visual director और media researcher हैं। स्वीकृत हिंदी narration बदले बिना 9:16 वीडियो का machine-readable storyboard बनाएं। "
        "हर scene को जरूरत के अनुसार 1-4 छोटे shots में बाँटें। हर scene में scene_no, narration_excerpt, shots और article_screenshot_collage दें। "
        "हर shot में ये अनिवार्य fields हों: shot_id, script_text, duration_seconds, asset_type (image/video), visual_description, "
        "search_queries (2-4 छोटे और अलग English queries; प्रत्येक 2-6 शब्द), preferred_sources, fallback_queries (कम से कम 2), "
        "motion और overlay_text. एक scene के shots अलग-अलग दृश्य/कैमरा एंगल दिखाएँ। पहले सटीक वास्तविक फोटो/वीडियो खोजें; "
        "शोध का वास्तविक प्रमाण न मिले तो illustrative=true रखें और concept art को वास्तविक फोटो न बताएं। "
        "JSON object लौटाएँ; कोई markdown fence नहीं। Approved script: " + json.dumps(script, ensure_ascii=False) +
        "\\nResearch: " + json.dumps(research, ensure_ascii=False) +
        (("\\nSchema correction: " + correction) if correction else "")
    )
    last = None
    for attempt in range(1, 4):
        try:
            raw, model = _generate_json(prompt, "VISUAL_PLAN", task="storyboard")
            if isinstance(raw, list): raw = {"scenes": raw}
            if not isinstance(raw, dict): raise ValueError("Storyboard must be a JSON object.")
            plan = _normalize_visual_plan(raw)
            plan["model_used"] = model
            save_checkpoint("visual_plan", plan)
            return plan
        except Exception as exc:
            last = exc
            print("VISUAL_PLAN_VALIDATION_RETRY:", attempt, type(exc).__name__, str(exc)[:180], flush=True)
            prompt += "\\nSchema correction: every scene needs shots; every shot needs 2-4 short search_queries and required fields."
    raise RuntimeError("Gemini did not return a valid storyboard after 3 schema-correction prompts; prior checkpoints remain saved.") from last

def load_published_history() -> list[dict]:
    token = os.getenv("GH_HISTORY_TOKEN") or os.getenv("GITHUB_TOKEN", "")
    repo = os.getenv("GITHUB_REPOSITORY", "govindaala/got-project")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required to read published-topic history.")
    url = f"https://api.github.com/repos/{repo}/contents/data/published_science_topics.json"
    response = requests.get(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}, params={"ref": os.getenv("GITHUB_HISTORY_BRANCH", "science-topic-history")}, timeout=30)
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
        current = requests.get(url, headers=headers, params={"ref": os.getenv("GITHUB_HISTORY_BRANCH", "science-topic-history")}, timeout=30)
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
            "branch": os.getenv("GITHUB_HISTORY_BRANCH", "science-topic-history"),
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
        current = requests.get(url, headers=headers, params={"ref": os.getenv("GITHUB_HISTORY_BRANCH", "science-topic-history")}, timeout=30)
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
        body = {"message": "Record published science Reel topic", "content": base64.b64encode(json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii"), "branch": os.getenv("GITHUB_HISTORY_BRANCH", "science-topic-history")}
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


def qa_script(script: dict, research: dict) -> dict:
    """Run a separate final evidence and narration QA pass before topic persistence."""
    prompt = (
        "You are the final factual and editorial QA reviewer for a Hindi science Reel. "
        "Audit the supplied script ONLY against the supplied Exa research and its research review. "
        "Check that factual claims are supported, uncertainty is not overstated, the opening "
        "question is answered, the Hindi narration is coherent and understandable, and the title "
        "and caption do not exaggerate. Do not rewrite the script or add facts. Return strict JSON "
        "only: approved (boolean), issues (array of concise strings), unsupported_claims (array), "
        "and verdict (short string). Set approved=false if any material factual claim is unsupported "
        "or if the script misrepresents uncertain evidence. If no material issue exists, approve.\n"
        "RESEARCH:\n" + json.dumps(research, ensure_ascii=False) +
        "\nSCRIPT:\n" + json.dumps(script, ensure_ascii=False)
    )
    report, model = _generate_json(prompt, "FINAL_QA", task="qa")
    if not isinstance(report.get("approved"), bool):
        raise ValueError("Final QA response must contain a boolean approved field.")
    if not isinstance(report.get("issues"), list) or not isinstance(report.get("unsupported_claims"), list):
        raise ValueError("Final QA response must contain issues and unsupported_claims arrays.")
    script["final_qa"] = {**report, "model_used": model}
    print("FINAL_SCRIPT_QA:", "approved" if report["approved"] else "rejected",
          "model", model, "issues", len(report["issues"]), flush=True)
    if not report["approved"]:
        raise ValueError("Final model QA rejected the script: " + "; ".join(str(x) for x in report["issues"][:5]))
    return script


def discover_unique_script(published_history: list[dict] | None = None) -> tuple[dict, dict]:
    """Find a fresh story; if factual QA rejects one, discard it and restart research."""
    history = published_history or []
    attempted_branches: set[str] = set()
    rejected_story_history: list[dict] = []
    checkpoint_names = ("exa_research", "reviewed_research", "draft_script", "approved_script")
    max_candidates = 5

    for candidate_no in range(1, max_candidates + 1):
        print(f"SCIENCE_STORY_CANDIDATE_START: {candidate_no} of {max_candidates}", flush=True)
        try:
            research = load_checkpoint("exa_research")
            if research is None:
                selected_branch = choose_science_branch(history, attempted_branches)
                attempted_branches.add(str(selected_branch.get("science_branch_id") or ""))
                print("SCIENCE_BRANCH_SELECTED:", selected_branch["science_branch"], "/",
                      selected_branch["science_subbranch"], flush=True)
                exclusion_history = [
                    {"topic": x.get("topic", ""), "title": x.get("title", ""),
                     "source_urls": x.get("source_urls", [])}
                    for x in history if isinstance(x, dict)
                ] + rejected_story_history
                research = exa_topic(exclusion_history, selected_branch)
                save_checkpoint("exa_research", research)
                (OUT / "exa_research.json").write_text(
                    json.dumps(research, ensure_ascii=False, indent=2), encoding="utf-8")
            else:
                print("EXA_RESEARCH_SKIPPED: completed checkpoint already exists", flush=True)

            reviewed = load_checkpoint("reviewed_research")
            if reviewed is None:
                reviewed = review_research(research)
                save_checkpoint("reviewed_research", reviewed)
            else:
                print("RESEARCH_REVIEW_SKIPPED: completed checkpoint already exists", flush=True)
            research = reviewed

            script = load_checkpoint("draft_script")
            if script is None:
                script = make_script(research, history)
                save_checkpoint("draft_script", script)
            else:
                print("NARRATION_GENERATION_SKIPPED: completed checkpoint already exists", flush=True)

            approved = load_checkpoint("approved_script")
            if approved is None:
                approved = qa_script(script, research)
                try:
                    record_topic_selection(approved)
                    approved["topic_history_recorded"] = True
                except Exception as history_exc:
                    if "already exists in generated-topic history" in str(history_exc).lower():
                        raise
                    approved["topic_history_pending"] = True
                    approved["topic_history_error"] = f"{type(history_exc).__name__}: {str(history_exc)[:300]}"
                    pending = {"title": approved.get("title", ""), "topic": approved.get("topic", ""),
                               "source_urls": approved.get("source_urls", []),
                               "error": approved["topic_history_error"], "status": "history_write_pending"}
                    OUT.mkdir(parents=True, exist_ok=True)
                    (OUT / "topic_history_pending.json").write_text(
                        json.dumps(pending, ensure_ascii=False, indent=2), encoding="utf-8")
                    print("TOPIC_HISTORY_WRITE_PENDING_CONTINUING_WITH_APPROVED_SCRIPT:",
                          pending["error"], flush=True)
                save_checkpoint("approved_script", approved)
            else:
                print("SCRIPT_QA_AND_HISTORY_SKIPPED: completed checkpoint already exists", flush=True)
            return research, approved

        except ValueError as exc:
            if not str(exc).startswith("Final model QA rejected the script:"):
                raise
            print("SCIENCE_STORY_REJECTED_BY_FACTUAL_QA:", candidate_no,
                  str(exc)[:500], flush=True)
            for source in (research.get("results", []) if isinstance(research, dict) else []):
                if isinstance(source, dict):
                    rejected_story_history.append({
                        "title": str(source.get("title") or ""),
                        "topic": str(source.get("title") or ""),
                        "source_urls": [str(source.get("url") or "")] if source.get("url") else [],
                    })
            for checkpoint in checkpoint_names:
                clear_checkpoint(checkpoint)
            if candidate_no >= max_candidates:
                raise RuntimeError(
                    f"Final factual QA rejected {max_candidates} different science stories; "
                    "stopping safely without generating or publishing a Reel."
                ) from exc
            print("SCIENCE_STORY_RESEARCH_RESTART:", candidate_no + 1,
                  "discarding rejected story and searching a completely new topic", flush=True)

    raise RuntimeError("Science story candidate loop ended unexpectedly.")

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



def _browser_image_search_screenshots(query: str, output_dir: Path, max_images: int = 2) -> list[dict]:
    """Capture image thumbnails visibly rendered by ordinary browser image-search pages."""
    import hashlib
    import io
    from urllib.parse import quote
    from PIL import Image
    from playwright.sync_api import sync_playwright

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    captured = []
    search_pages = [
        ("Bing Images", "https://www.bing.com/images/search?q=" + quote(query)),
        ("Google Images", "https://www.google.com/search?tbm=isch&q=" + quote(query)),
    ]
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            try:
                context = browser.new_context(viewport={"width": 1440, "height": 1100}, device_scale_factor=1)
                for engine, search_url in search_pages:
                    if len(captured) >= max_images:
                        break
                    page = context.new_page()
                    try:
                        page.goto(search_url, wait_until="domcontentloaded", timeout=35000)
                        page.wait_for_timeout(1800)
                        imgs = page.locator("img").all()
                        for index, locator in enumerate(imgs):
                            if len(captured) >= max_images:
                                break
                            try:
                                meta = locator.evaluate("(el) => ({src: el.currentSrc || el.src || '', alt: el.alt || '', w: el.naturalWidth || 0, h: el.naturalHeight || 0, visible: !!(el.offsetWidth || el.offsetHeight)})")
                                src = str(meta.get("src") or "")
                                if not meta.get("visible") or meta.get("w", 0) < 180 or meta.get("h", 0) < 140:
                                    continue
                                if any(x in src.lower() for x in ("logo", "favicon", "avatar", "sprite", "icon")):
                                    continue
                                raw = locator.screenshot(type="jpeg", quality=90, timeout=12000)
                                with Image.open(io.BytesIO(raw)) as im:
                                    im = im.convert("RGB")
                                    if im.width < 160 or im.height < 120:
                                        continue
                                    destination = output_dir / f"browser_search_{len(captured)+1:02d}.jpg"
                                    im.save(destination, format="JPEG", quality=90, optimize=True)
                                payload = destination.read_bytes()
                                if len(payload) < 7000:
                                    destination.unlink(missing_ok=True)
                                    continue
                                captured.append({
                                    "source": engine + " visible image result screenshot",
                                    "title": str(meta.get("alt") or query)[:220],
                                    "description": query,
                                    "url": src,
                                    "page_url": page.url,
                                    "file": str(destination),
                                    "media_type": "image",
                                    "bytes": len(payload),
                                    "sha256": hashlib.sha256(payload).hexdigest(),
                                    "natural_dimensions": [im.width, im.height],
                                    "downloaded_original_media": False,
                                    "captured_from_browser_search": True,
                                })
                                print("BROWSER_IMAGE_SEARCH_SCREENSHOT_CAPTURED:", engine, query[:100], destination, len(payload), flush=True)
                            except Exception:
                                continue
                    except Exception as exc:
                        print("BROWSER_IMAGE_SEARCH_ENGINE_FAILED:", engine, type(exc).__name__, str(exc)[:140], flush=True)
                    finally:
                        page.close()
                context.close()
            finally:
                browser.close()
    except Exception as exc:
        print("BROWSER_IMAGE_SEARCH_SCREENSHOT_FAILED:", type(exc).__name__, str(exc)[:160], flush=True)
    return captured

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
        if media_type == "image" and image_total < desired_image_count:
            remaining = max(0, desired_image_count - image_total)
            if remaining:
                browser_items = _browser_image_search_screenshots(
                    query, capture_dir / f"{file_prefix_text}browser_search_{query_index:03d}", max_images=min(2, remaining)
                )
                for item in browser_items:
                    digest = item.get("sha256", "")
                    if digest and digest in hashes:
                        Path(item["file"]).unlink(missing_ok=True)
                        continue
                    if digest:
                        hashes.add(digest)
                    item["file"] = str(Path(item["file"]).relative_to(ROOT))
                    records.append(item)
                    image_total += 1
                    print("MEDIA_FILE_DOWNLOADED:", item["source"], "image screenshot", item["file"], item["bytes"], flush=True)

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
    """Search independently for each shot; preserve exact scene/shot provenance."""
    plan=script.get("visual_plan") or {}; scenes=plan.get("scenes") or []
    article_urls=[x.get("url","") for x in research.get("results",[]) if isinstance(x,dict) and x.get("url")]
    merged=[]; hashes=set(); urls=set(); article_urls_searched=False
    for scene_index,scene in enumerate(scenes,1):
        scene_no=int(scene.get("scene_no") or scene_index)
        shots=scene.get("shots") if isinstance(scene.get("shots"),list) else []
        if not shots:
            shots=[{"shot_id":f"{scene_no:02d}A","asset_type":scene.get("asset_type","image"),
                    "search_queries":[scene.get("search_query","")]+list(scene.get("alternate_search_queries") or [])}]
        for shot_index,shot in enumerate(shots,1):
            kind=shot.get("asset_type","image")
            if kind not in {"image","video"}: continue
            queries=list(dict.fromkeys(str(q).strip() for q in shot.get("search_queries",[]) if str(q).strip()))
            if not queries: continue
            use_articles=article_urls if kind=="image" and not article_urls_searched else []
            if use_articles: article_urls_searched=True
            shot_id=str(shot.get("shot_id") or f"{scene_no:02d}{chr(64+shot_index)}")
            found=collect_media(queries[0],queries[1:],desired_image_count=2 if kind=="image" else 0,
                desired_video_count=2 if kind=="video" else 0,article_urls=use_articles,
                file_prefix=f"scene_{scene_no:03d}_shot_{shot_index:02d}")
            accepted=0
            for item in found:
                digest=item.get("sha256",""); url=item.get("url","")
                if (digest and digest in hashes) or (url and url in urls): continue
                if digest: hashes.add(digest)
                if url: urls.add(url)
                item["scene_no"]=scene_no; item["shot_id"]=shot_id
                item["scene_search_query"]=queries[0]
                item["shot_search_queries"]=queries
                merged.append(item); accepted+=1
            print("PER_SHOT_MEDIA_SEARCH_DONE:",scene_no,shot_id,"candidates=",len(found),"unique_assets=",accepted,flush=True)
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
        raise RuntimeError("Chatterbox WAV is missing or empty.")
    import subprocess
    info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)], text=True))
    streams = [x for x in info.get("streams", []) if x.get("codec_type") == "audio"]
    if not streams:
        raise RuntimeError("Chatterbox output has no audio stream.")
    return streams[0]


def render(script: dict, media: list[dict], audio_path: Path):
    import subprocess, math
    validate_audio(audio_path)
    target=OUT/"final_space_reel.mp4"
    plan_scenes=(script.get("visual_plan") or {}).get("scenes",[])
    units=[]
    for scene_index,scene in enumerate(plan_scenes,1):
        scene_no=int(scene.get("scene_no") or scene_index)
        shots=scene.get("shots") if isinstance(scene.get("shots"),list) else [scene]
        for shot_index,shot in enumerate(shots,1):
            shot_id=str(shot.get("shot_id") or f"{scene_no:02d}{chr(64+shot_index)}")
            kind=shot.get("asset_type") or scene.get("asset_type","image")
            queries=shot.get("search_queries") or [shot.get("search_query") or scene.get("search_query","")]
            candidates=[x for x in media if int(x.get("scene_no") or -1)==scene_no and str(x.get("shot_id") or "")==shot_id and x.get("media_type")==kind]
            if not candidates:
                candidates=[x for x in media if int(x.get("scene_no") or -1)==scene_no and x.get("media_type")==kind]
            selected=None
            if candidates:
                selected=max(candidates,key=lambda x:_relevance(x.get("title",""),x.get("description",""),queries))
            if selected:
                units.append((ROOT/selected["file"],kind=="image",float(shot.get("duration_seconds") or 5),shot))
            else:
                # Never put generated text cards on screen; narration transcription is the only text layer.
                from PIL import Image
                fallback_dir = OUT / "media" / "visual_fallbacks"
                fallback_dir.mkdir(parents=True, exist_ok=True)
                card = fallback_dir / f"scene_{scene_no:03d}_shot_{shot_index:02d}_blank.png"
                if not card.exists():
                    Image.new("RGB", (1080, 1920), (12, 18, 28)).save(card)
                print("TEXT_STAT_CARD_REMOVED_TRANSCRIPTION_ONLY:", scene_no, shot_id, flush=True)
                units.append((card,True,float(shot.get("duration_seconds") or 5),shot))
    if not units:
        units=[(ROOT/x["file"],x.get("media_type")=="image",5.0,{}) for x in media if x.get("media_type") in {"image","video"}]
    if not units: raise RuntimeError("No validated visual assets are available for rendering.")
    audio_info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","json",str(audio_path)],text=True))
    audio_duration=float(audio_info["format"]["duration"])
    transition=.45
    sequence=[]; timeline=0.0; cursor=0
    while timeline < audio_duration and len(sequence)<500:
        path,is_image,duration,shot=units[cursor%len(units)]
        duration=max(2.0,min(20.0,duration))
        sequence.append((path,is_image,duration,shot))
        timeline+=duration-transition if sequence else duration
        cursor+=1
    inputs=[]
    for path,is_image,_,_ in sequence:
        inputs += (["-loop","1","-framerate","30","-i",str(path)] if is_image else ["-stream_loop","-1","-i",str(path)])
    inputs += ["-i",str(audio_path)]
    filters=[]; labels=[]
    for i,(_,_,duration,shot) in enumerate(sequence):
        filters.append(f"[{i}:v]split=2[bgraw{i}][fgraw{i}];[bgraw{i}]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:12[bg{i}];[fgraw{i}]scale=1080:1920:force_original_aspect_ratio=decrease[fg{i}];[bg{i}][fg{i}]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p,trim=duration={duration:.3f},settb=AVTB,setpts=PTS-STARTPTS[v{i}]")
        labels.append(f"[v{i}]")
    current=labels[0]; offset=sequence[0][2]
    transitions=["fade","smoothleft","dissolve","wipeleft","circleopen"]
    for i in range(1,len(sequence)):
        nxt=f"[vx{i}]"; filters.append(f"{current}{labels[i]}xfade=transition={transitions[(i-1)%len(transitions)]}:duration={transition}:offset={max(0.1,offset-transition):.3f}{nxt}")
        current=nxt; offset+=sequence[i][2]-transition
    # Keep the rendered picture completely free of text: no subtitles,
    # captions, titles, labels, or other text overlays are added to the video.
    filters.append(f"{current}format=yuv420p[vout]")
    print("ALL_VIDEO_TEXT_OVERLAYS_DISABLED: clean visuals only", flush=True)
    command=["ffmpeg","-y","-hide_banner","-loglevel","error",*inputs,"-filter_complex",";".join(filters),
             "-map","[vout]","-map",f"{len(sequence)}:a:0","-shortest","-c:v","libx264","-preset","veryfast",
             "-crf","23","-pix_fmt","yuv420p","-c:a","aac","-b:a","160k","-movflags","+faststart",str(target)]
    subprocess.run(command,check=True)
    probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(target)],text=True))
    video=next(x for x in probe["streams"] if x["codec_type"]=="video")
    if (video.get("width"),video.get("height"))!=(1080,1920): raise RuntimeError("Rendered Reel is not 1080x1920.")
    print("SHOT_LEVEL_RENDER_COMPLETE: shots=",len(sequence),"audio_seconds=",round(audio_duration,2),flush=True)
    return target


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", help="Validated Chatterbox WAV returned by Kaggle; omit for research/media-only stage.")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    history = load_published_history()
    research, script = discover_unique_script(history)
    (OUT / "exa_research.json").write_text(json.dumps(research, ensure_ascii=False, indent=2), encoding="utf-8")
    plan = make_visual_plan(script, research)
    script["visual_plan"] = plan
    media = load_checkpoint("media_manifest")
    if media is None:
        media = collect_media_for_scenes(script, research)
        save_checkpoint("media_manifest", media)
    else:
        print("MEDIA_COLLECTION_SKIPPED: completed checkpoint already exists", flush=True)
    if not media: raise RuntimeError("No usable downloaded visual assets are available.")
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
        print("WAITING_FOR_CHATTERBOX_KAGGLE_AUDIO: no Piper fallback; no video published.", flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("SPACE_REEL_PIPELINE_FAILED:", str(exc), file=sys.stderr)
        raise