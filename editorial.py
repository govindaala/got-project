"""Optional AI-assisted Hindi news editor with source-grounded output."""
from __future__ import annotations

import json
import os
import re
import requests


def edit_news_story(story: dict) -> dict:
    """Create a concise Hindi explainer; never invent facts beyond supplied sources.

    Requires OPENAI_API_KEY. Without it, returns the conservative RSS-based draft.
    """
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        return story

    sources = story.get("verification", {}).get("sources", [])
    payload = {
        "headline": story.get("headline", ""),
        "rss_script_draft": story.get("script", ""),
        "source_links": sources,
        "verification": story.get("verification", {}),
    }
    system = """तुम भारत-केंद्रित हिंदी न्यूज़ डेस्क के वरिष्ठ तथ्य-जाँच संपादक हो।
दिए गए RSS headline/draft और source links के बाहर कोई तथ्य मत जोड़ना।
यदि स्रोतों में सरकार का पक्ष, आलोचना/विपक्ष का पक्ष या जनता पर असर दर्ज नहीं है,
तो साफ लिखो कि उपलब्ध स्रोतों में इसकी पुष्टि नहीं मिली; पक्ष गढ़ना मना है।
आरोप को आरोप कहो, सिद्ध तथ्य नहीं। तारीख, संख्या, नाम या उद्धरण तभी रखो जब
इनपुट में साफ मौजूद हों। सनसनी, अपुष्ट निष्कर्ष और पार्टी प्रचार नहीं।
45-60 सेकंड की बोलचाल वाली हिंदी स्क्रिप्ट लिखो: तेज hook, क्या हुआ, संदर्भ,
सरकारी पक्ष (यदि उपलब्ध), आलोचना (यदि उपलब्ध), आम लोगों पर प्रमाणित असर,
और एक निष्पक्ष लेकिन धारदार समापन। Output केवल JSON हो: headline, script,
editorial_notes, claims_to_verify. claims_to_verify में वे दावे हों जिनके
लिए पूर्ण लेख/आधिकारिक दस्तावेज खोलकर जाँच जरूरी है।"""
    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={
            "model": os.getenv("NEWS_EDITOR_MODEL", "gpt-4.1-mini"),
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
        },
        timeout=(15, 90),
    )
    response.raise_for_status()
    result = json.loads(response.json()["choices"][0]["message"]["content"])
    script = str(result.get("script", "")).strip()
    if not script or len(script) > 6000:
        raise ValueError("AI editor returned an empty or unexpectedly long script")
    story["headline"] = str(result.get("headline") or story["headline"])[:95]
    story["script"] = script
    story["editorial_notes"] = result.get("editorial_notes", [])
    story["claims_to_verify"] = result.get("claims_to_verify", [])
    story["ai_editor"] = True
    return story
