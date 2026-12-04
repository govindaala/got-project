"""Optional local Ollama editorial pass; never calls a hosted AI API."""
from __future__ import annotations

import json
import os
import shutil
import subprocess


SYSTEM = """तुम भारत-केंद्रित हिंदी न्यूज़ डेस्क के वरिष्ठ तथ्य-जाँच संपादक हो।
केवल दिए गए headline, RSS draft और verification metadata का उपयोग करो।
किसी लिंक को पढ़ लेने का दावा मत करो। नया तथ्य, तारीख, संख्या, उद्धरण,
सरकारी/विपक्षी पक्ष या जन-प्रभाव मत गढ़ो। उपलब्ध इनपुट में जो नहीं है,
उसे साफ तौर पर अनुपलब्ध बताओ। आरोप को आरोप ही कहो।
45-60 सेकंड की बोलचाल वाली हिंदी स्क्रिप्ट लिखो: तेज hook, क्या हुआ,
संदर्भ, उपलब्ध पक्ष, और धारदार लेकिन तथ्य-आधारित समापन।
केवल वैध JSON लौटाओ: headline, script, editorial_notes, claims_to_verify."""


def _extract_json(raw: str) -> dict:
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Local editor did not return a JSON object")
    return json.loads(raw[start:end + 1])


def edit_news_story(story: dict) -> dict:
    """Use a locally installed Ollama model if configured; otherwise keep RSS draft."""
    model = os.getenv("LOCAL_LLM_MODEL", "").strip()
    ollama = shutil.which("ollama")
    if not model or not ollama:
        print("Local Ollama model not configured; retaining source-based Hindi draft.")
        return story

    payload = {
        "headline": story.get("headline", ""),
        "rss_script_draft": story.get("script", ""),
        "source_links": story.get("verification", {}).get("sources", []),
        "verification": story.get("verification", {}),
    }
    prompt = (
        SYSTEM + "\n\nइनपुट JSON:\n"
        + json.dumps(payload, ensure_ascii=False) + "\n\nआउटपुट JSON:"
    )
    try:
        completed = subprocess.run(
            [ollama, "run", model], input=prompt, capture_output=True,
            text=True, timeout=int(os.getenv("LOCAL_LLM_TIMEOUT_SECONDS", "240")),
            check=True,
        )
        result = _extract_json(completed.stdout)
        script = str(result.get("script", "")).strip()
        if not script or len(script) > 6000:
            raise ValueError("Local editor returned an empty or oversized script")
        story["headline"] = str(result.get("headline") or story["headline"])[:95]
        story["script"] = script
        story["editorial_notes"] = result.get("editorial_notes", [])
        story["claims_to_verify"] = result.get("claims_to_verify", [])
        story["ai_editor"] = "ollama-local"
    except Exception as exc:
        print(f"Local Ollama editorial pass failed; retaining safe draft: {exc}")
    return story
