"""Daily India news discovery from RSS sources with conservative verification.

This module does not invent missing facts or generate political claims. It selects
a recent story reported by at least two distinct publisher domains, or by one
official primary-source feed, and keeps the source URLs in the video description.
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import feedparser
import requests

IST = ZoneInfo("Asia/Kolkata")
FEEDS = [
    ("BBC Hindi", "https://feeds.bbci.co.uk/hindi/rss.xml", False, "hi"),
    ("Dainik Bhaskar", "https://www.bhaskar.com/rss-feed/1061/", False, "hi"),
    ("Amar Ujala", "https://www.amarujala.com/rss/breaking-news.xml", False, "hi"),
    ("Aaj Tak", "https://www.aajtak.in/rssfeeds?id=home", False, "hi"),
    ("Live Hindustan", "https://feed.livehindustan.com/rss/3127", False, "hi"),
    ("Google News India", "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en", False, "en"),
    ("Google News Politics", "https://news.google.com/rss/search?q=India+politics+OR+Parliament+OR+government&hl=en-IN&gl=IN&ceid=IN:en", False, "en"),
    ("Google News Economy", "https://news.google.com/rss/search?q=India+economy+OR+farmers+OR+jobs+OR+inflation&hl=en-IN&gl=IN&ceid=IN:en", False, "en"),
    ("Indian Express", "https://indianexpress.com/section/india/feed/", False, "en"),
    ("The Hindu", "https://www.thehindu.com/news/national/feeder/default.rss", False, "en"),
    ("PIB", "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3", True, "en"),
]
HEADERS = {"User-Agent": "DailyIndiaNewsBot/1.0 (+https://github.com/govindaala/got-project)"}
STOP = {
    "india","indian","the","and","for","with","from","that","this","will","has","have",
    "into","after","over","under","says","said","about","news","today","latest","में",
    "का","की","के","और","को","से","पर","है","हैं","ने","एक","अब","लिए","बड़ा","बड़ी"
}


def clean(value: str, limit: int = 700) -> str:
    value = re.sub(r"<[^>]+>", " ", html.unescape(value or ""))
    value = re.sub(r"https?://\S+", "", value)
    return re.sub(r"\s+", " ", value).strip()[:limit]


def tokens(text: str) -> set[str]:
    return {x.lower() for x in re.findall(r"[\w]{3,}", text, flags=re.UNICODE) if x.lower() not in STOP}


def published_at(entry) -> datetime | None:
    raw = entry.get("published") or entry.get("updated")
    if raw:
        try:
            dt = parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(IST)
        except Exception:
            try:
                dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(IST)
            except Exception:
                pass
    return None


def collect_items(now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(IST)
    cutoff = now - timedelta(hours=30)
    items = []
    session = requests.Session()
    session.headers.update(HEADERS)
    for publisher, url, official, language in FEEDS:
        try:
            response = session.get(url, timeout=(8, 18))
            response.raise_for_status()
            parsed = feedparser.parse(response.content)
            for entry in parsed.entries[:35]:
                title = clean(entry.get("title", ""), 220)
                summary = clean(entry.get("summary", "") or entry.get("description", ""), 650)
                link = entry.get("link", "")
                source_meta = entry.get("source", {}) or {}
                source_url = source_meta.get("href", "") if hasattr(source_meta, "get") else ""
                source_name = source_meta.get("title", "") if hasattr(source_meta, "get") else ""
                when = published_at(entry)
                if not title or not link or not when or when < cutoff:
                    continue
                publisher_name = clean(source_name, 100) or publisher
                source_domain = urlparse(source_url).netloc.lower() if source_url else ""
                if not source_domain or "news.google." in source_domain:
                    source_domain = re.sub(r"[^a-z0-9]+", "-", publisher_name.lower()).strip("-") + ".publisher"
                domain = source_domain.removeprefix("www.")
                items.append({
                    "publisher": publisher_name,
                    "domain": domain, "official": official, "language": language,
                    "title": title, "summary": summary, "url": link, "published": when,
                })
        except Exception as exc:
            print(f"News feed unavailable ({publisher}): {exc}")
    return items


def _similarity(a: dict, b: dict) -> float:
    left, right = tokens(a["title"]), tokens(b["title"])
    if not left or not right:
        return 0.0
    return len(left & right) / max(1, len(left | right))


IMPORTANCE_TERMS = [
    "संसद", "लोकसभा", "राज्यसभा", "सरकार", "प्रधानमंत्री", "सुप्रीम कोर्ट",
    "उच्चतम न्यायालय", "बजट", "आरबीआई", "रिजर्व बैंक", "चुनाव", "किसान",
    "रोजगार", "महंगाई", "अर्थव्यवस्था", "नीति", "योजना", "रक्षा", "सुरक्षा",
    "बाढ़", "भूकंप", "रेल", "जीएसटी", "शिक्षा", "स्वास्थ्य", "cabinet",
    "parliament", "supreme court", "budget", "reserve bank", "election",
    "farmers", "jobs", "inflation", "economy", "policy", "defence", "defense",
    "minister", "ministry", "government", "court", "cabinet",
    "लोकतंत्र", "अदालत", "मंत्रालय", "मंत्री", "विधेयक", "संसदीय",
]


LOW_VALUE_TERMS = [
    "hotel", "booking", "girls", "trip", "travel", "tourism", "restaurant",
    "astrology", "horoscope", "recipe", "fashion", "beauty", "celebrity",
    "movie", "film review", "web series", "ott", "viral video", "wedding",
    "lottery", "coupon", "discount", "shopping", "weekend getaway",
]


def select_verified_story(items: list[dict]) -> dict:
    # Rank corroborated public-interest reporting; reject SEO/travel/lifestyle
    # content even when a publisher's generic India feed happens to include it.
    now = datetime.now(IST)
    candidates = []
    ranked = sorted(items, key=lambda x: x["published"], reverse=True)
    for candidate in ranked:
        related = [x for x in ranked if x["domain"] != candidate["domain"] and _similarity(candidate, x) >= 0.22]
        sources = {candidate["domain"]} | {x["domain"] for x in related}
        if len(sources) >= 2 or candidate["official"]:
            text = (candidate["title"] + " " + candidate.get("summary", "")).lower()
            if any(term in text for term in LOW_VALUE_TERMS):
                continue
            importance = sum(1 for term in IMPORTANCE_TERMS if term in text)
            if importance == 0:
                continue
            age_hours = max(0.0, (now - candidate["published"]).total_seconds() / 3600)
            score = min(len(sources), 4) * 4 + min(importance, 6) * 1.5 + max(0.0, 30 - age_hours) / 30
            if candidate.get("language") == "hi":
                score += 0.25
            candidates.append((score, candidate, related, len(sources)))
    if candidates:
        _score, lead, related, source_count = max(candidates, key=lambda item: item[0])
        return {"lead": lead, "corroborating": related[:3], "source_count": source_count}
    raise RuntimeError(
        "आज की खबरों के लिए दो स्वतंत्र प्रकाशक नहीं मिले और कोई उपयुक्त आधिकारिक प्राथमिक स्रोत भी उपलब्ध नहीं है। "
        "असत्यापित खबर पर वीडियो प्रकाशित नहीं किया गया।"
    )


def build_daily_news(now: datetime | None = None) -> dict:
    now = now or datetime.now(IST)
    story = select_verified_story(collect_items(now))
    lead = story["lead"]
    corroborating = story["corroborating"]
    source_lines = [f'{lead["publisher"]}: {lead["url"]}']
    source_lines.extend(f'{item["publisher"]}: {item["url"]}' for item in corroborating)
    summary = lead["summary"]
    if len(summary) < 70:
        summary = "इस खबर की उपलब्ध रिपोर्ट में विस्तृत जानकारी सीमित है। प्रकाशित स्रोतों में दी गई जानकारी के आधार पर ही इसे समझना जरूरी है।"
    source_claim = (
        "हमने इस खबर को कम-से-कम दो स्वतंत्र प्रकाशकों की रिपोर्ट से मिलाया है।"
        if story["source_count"] >= 2
        else "इस खबर के लिए सरकारी प्राथमिक स्रोत को आधार बनाया गया है।"
    )
    script = (
        f"आज देश की एक बड़ी खबर पर बात करते हैं। {lead['title']}। "
        f"उपलब्ध रिपोर्ट के मुताबिक, {summary}। "
        "इस खबर को समझते समय दो बातें जरूरी हैं—पहली, आधिकारिक पुष्टि और मूल दस्तावेज क्या कहते हैं; "
        "दूसरी, इसका आम लोगों, राज्यों और देश की अर्थव्यवस्था पर क्या असर पड़ सकता है। "
        "जहाँ असर का ठोस प्रमाण उपलब्ध नहीं है, वहाँ अनुमान को तथ्य नहीं मानना चाहिए। "
        f"{source_claim} "
        "नई आधिकारिक जानकारी आने पर इस खबर का आकलन भी अपडेट होना चाहिए।"
    )
    result = {
        "topic": lead["title"],
        "headline": lead["title"][:78],
        "script": script,
        "source": " | ".join(source_lines),
        "news_date": now.strftime("%Y-%m-%d"),
        "visual_scenes": [
            "Vertical 9:16 cinematic editorial documentary visual illustrating the verified Indian national news headline, realistic Indian setting, no invented people, no readable text, no party symbols",
            "Vertical 9:16 cinematic newsroom visual with a journalist reviewing source documents and public records, serious factual documentary lighting, no readable text",
            "Vertical 9:16 cinematic visual representing the public impact of the reported development in India, grounded realistic documentary style, no logos, no readable text",
        ],
        "verification": {
            "independent_source_count": story["source_count"],
            "sources": source_lines,
            "official_primary_source": lead["official"],
        },
    }

    from editorial import edit_news_story
    try:
        result = edit_news_story(result)
    except Exception as exc:
        print(f"AI news editor unavailable; retaining conservative draft: {exc}")
    return result
