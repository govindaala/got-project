"""Topic-aware YouTube metadata optimizer."""
import re
from collections import Counter

HI_STOP = set("और या है हैं था थी थे को की के का में से पर यह वह इस उस एक भी तो ही कि लिए साथ तक अब फिर लेकिन तथा अगर मगर सभी कोई कुछ".split())
EN_STOP = set("the a an and or is are was were to of in on for with from by how what why who when where this that these those it its be been as at into about".split())
TOPIC_MAP = {
    "परिसीमन": ["परिसीमन", "Delimitation India", "लोकसभा सीटें", "संघवाद"],
    "किसान": ["किसान", "भारतीय किसान", "कृषि समाचार", "कृषि नीति"],
    "महंगाई": ["महंगाई", "भारतीय अर्थव्यवस्था", "आर्थिक समाचार"],
    "चुनाव": ["चुनाव", "भारतीय चुनाव", "Election India"],
    "संविधान": ["भारतीय संविधान", "Constitution of India"],
    "सुप्रीम कोर्ट": ["सुप्रीम कोर्ट", "Supreme Court of India"],
    "महिला आरक्षण": ["महिला आरक्षण", "Women Reservation"],
    "सोना": ["Gold Price India", "Indian Gold Prices", "Gold Import Duty"],
    "रुपया": ["USD INR", "Indian Rupee", "Rupee vs Dollar"],
    "प्रवासी भारतीय": ["Indian diaspora", "Indian Americans", "NRI India"],
}

def tokens(text):
    return re.findall(r"[\u0900-\u097F]{2,}|[A-Za-z][A-Za-z0-9'-]{2,}", text or "")

def build_youtube_metadata(fact, asset_credits=""):
    topic = re.sub(r"\s+", " ", str(fact.get("topic", "भारत की खबर"))).strip()
    headline = re.sub(r"\s+", " ", str(fact.get("headline", topic))).strip()
    script = str(fact.get("script", "")).strip()
    source = str(fact.get("source", "")).strip()
    if not script:
        raise ValueError("SEO engine: empty script; refusing generic metadata")
    title = re.sub(r"\s+#Shorts$", "", headline, flags=re.I).strip()
    if len(title) < 24 and topic.casefold() not in title.casefold():
        title = f"{title}: {topic}"
    if len(title) > 95:
        title = title[:92].rsplit(" ", 1)[0].rstrip(" -:") + "…"
    corpus = " ".join([topic, headline, script[:5000]])
    counts = Counter(t.lower() for t in tokens(corpus) if t.lower() not in HI_STOP and t.lower() not in EN_STOP and not t.isdigit())
    phrases = [topic, headline] + [w for w, _ in counts.most_common(15)]
    tags, seen = [], set()
    def add(value):
        value = re.sub(r"\s+", " ", str(value)).strip(" ,#")
        key = value.casefold()
        if value and key not in seen and len(value) <= 100:
            if sum(len(x) for x in tags) + len(tags) + len(value) <= 480:
                tags.append(value); seen.add(key)
    for phrase in phrases:
        add(phrase)
    lower = (topic + " " + headline + " " + script[:1200]).casefold()
    for key, values in TOPIC_MAP.items():
        if key.casefold() in lower:
            for value in values:
                add(value)
    for value in ["Hindi news", "India news", "Hindi analysis", "Indian politics"]:
        add(value)
    hashtags = []
    for phrase in [topic] + [w for w, _ in counts.most_common(4)] + ["HindiNews"]:
        words = re.findall(r"[\u0900-\u097F]+|[A-Za-z0-9]+", phrase)
        h = "#" + "".join(words[:4])
        if len(h) > 2 and h.casefold() not in [x.casefold() for x in hashtags]:
            hashtags.append(h)
        if len(hashtags) == 3:
            break
    parts = [f"{topic} पर तथ्य-आधारित हिंदी विश्लेषण।", "", script]
    if "प्रवासी भारतीय" in corpus:
        parts += [
            "",
            "For Indians in the United States and the wider Indian diaspora: a Hindi explainer on India's gold prices, the USD-INR exchange rate, import duties, family savings and remittances. The narration is in Indian Hindi; the figures and sources are linked below."
        ]
    if source:
        parts += ["", "स्रोत / आगे पढ़ें:", source]
    verify = fact.get("claims_to_verify", [])
    if verify:
        parts += ["", "संपादकीय सत्यापन के बिंदु:", " | ".join(map(str, verify))]
    parts += ["", "आपकी राय क्या है? तथ्य और तर्क के साथ टिप्पणी में लिखें।",
              "ऐसी ही हिंदी व्याख्याओं के लिए चैनल को सब्सक्राइब करें।", "", " ".join(hashtags)]
    if asset_credits:
        parts += ["", asset_credits.strip()]
    description = "\n".join(parts).strip()[:5000]
    checks = [bool(script), 0 < len(title) <= 100, bool(description), bool(tags),
              topic.casefold() in (title + " " + description + " " + " ".join(tags)).casefold(),
              bool(source) and source in description]
    print(f"SEO_ENGINE_SCORE={round(100 * sum(checks) / len(checks))}/100")
    print("SEO_ENGINE_TITLE=" + title)
    print("SEO_ENGINE_TAGS=" + str(len(tags)))
    return {"title": title, "description": description, "tags": tags,
            "categoryId": "25", "defaultLanguage": "hi", "defaultAudioLanguage": "hi"}
