#!/usr/bin/env python3
"""Offline Hindi roundtable: generate AI dialogue and browser-rendered speaker cards.

No Facebook, YouTube, streaming, or publishing code is called from this module.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

import worker


PROVIDER_NAMES = {
    "GEMINI": "जेमिनी",
    "NVIDIA": "एनवीडिया",
    "GROQ": "ग्रोक",
    "OPENROUTER": "ओपनराउटर",
    "ZAI": "ज़ेडएआई",
}


def clean_speech(value: str) -> str:
    value = re.sub(r"\s+", " ", str(value or "")).strip()
    return value


def render_speaker_screenshots(turns: list[dict], output_dir: Path, topic: str) -> None:
    """Render each speaker's Hindi turn in Chromium and save a real browser screenshot."""
    output_dir.mkdir(parents=True, exist_ok=True)
    template = """<!doctype html>
<html lang="hi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
@font-face{font-family:Noto;src:url(file:///usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf)}
@font-face{font-family:Noto;src:url(file:///usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf);font-weight:700}
*{box-sizing:border-box}body{margin:0;width:1280px;height:720px;background:radial-gradient(circle at 80% 15%,#263c63,#101827 58%,#090e18);color:#f8fafc;font-family:Noto,'Noto Sans Devanagari',sans-serif;overflow:hidden}
.top{height:88px;padding:28px 54px;border-bottom:1px solid #3d4b63;display:flex;justify-content:space-between;color:#9fb7d8;font-size:23px}
.brand{font-weight:700;color:#7dd3fc;letter-spacing:1px}.episode{max-width:740px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
main{padding:42px 68px}.tag{display:inline-block;padding:10px 20px;border-radius:30px;background:#164e63;color:#a5f3fc;font-size:22px;margin-bottom:26px}
h1{font-size:52px;margin:0 0 24px;color:#fff}.speech{font-size:37px;line-height:1.7;max-height:430px;overflow:hidden;white-space:normal}
.bottom{position:absolute;bottom:0;left:0;right:0;padding:20px 54px;border-top:1px solid #334155;display:flex;justify-content:space-between;color:#a9b6c8;font-size:20px}
.mark{color:#fbbf24;font-weight:700}
</style></head><body><div class="top"><span class="brand">GOT • HINDI ROUND TABLE</span><span class="episode" id="topic"></span></div>
<main><div class="tag" id="speaker"></div><h1>चर्चा में आपकी बात</h1><div class="speech" id="speech"></div></main>
<div class="bottom"><span>किसान विरोधी नीतियां और फसल बीमा का सच</span><span class="mark" id="turn"></span></div>
<script>
const data = __DATA__;
document.getElementById('topic').textContent = data.topic;
document.getElementById('speaker').textContent = data.speaker;
document.getElementById('speech').textContent = data.text;
document.getElementById('turn').textContent = 'वक्ता ' + data.turn;
</script></body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
        for turn in turns:
            data = {
                "topic": topic,
                "speaker": PROVIDER_NAMES.get(turn["speaker"], turn["speaker"]),
                "text": turn["text"],
                "turn": turn["turn"],
            }
            html = template.replace("__DATA__", json.dumps(data, ensure_ascii=False))
            page.set_content(html, wait_until="load")
            page.screenshot(path=str(output_dir / f"speaker_{turn['turn']:02d}_{turn['speaker'].lower()}.png"))
        browser.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--topic", required=True)
    parser.add_argument("--turns", type=int, default=20)
    parser.add_argument("--question-count", type=int, default=10)
    parser.add_argument("--tone", default="debate")
    parser.add_argument("--output", default="podcast_offline_output")
    args = parser.parse_args()

    if args.turns < 10:
        raise ValueError("Use at least 10 dialogue turns so every participant can contribute more than once.")
    providers = worker.available_ai_providers()
    if len(providers) < 4:
        raise RuntimeError("Offline Hindi roundtable requires at least four configured AI providers; found: " + ", ".join(providers))
    print("OFFLINE_ROUNDTABLE_PROVIDERS: " + ", ".join(providers), flush=True)

    output = Path(args.output)
    screenshots = output / "browser_screenshots"
    output.mkdir(parents=True, exist_ok=True)

    research = json.dumps(worker.research_bundle(args.topic), ensure_ascii=False)
    questions = worker.generate_question_plan(args.topic, research, args.question_count, "hi-IN")
    history: list[dict] = []
    turns: list[dict] = []
    moderator = providers[0]

    for index in range(args.turns):
        preferred = worker.choose_next_speaker(index, providers, moderator, history)
        order = [preferred] + [name for name in providers if name != preferred]
        speech = ""
        selected = ""
        for candidate in order:
            try:
                speech = clean_speech(worker.make_turn(
                    candidate, args.topic, history, research,
                    host_model=moderator,
                    discussion_mode="debate",
                    host_ideology="किसान-केंद्रित आलोचनात्मक दृष्टिकोण; नीति और प्रशासन की जवाबदेही पर तीखे सवाल",
                    guest_ideology="सरकार और बीमा कंपनी के संभावित तर्क ईमानदारी से रखें; रिकॉर्ड से जांचें",
                    language="hi-IN",
                    tone=args.tone,
                    main_questions=questions,
                ))
                if speech:
                    selected = candidate
                    break
            except Exception as exc:
                print(f"PARTICIPANT_RETRY: turn={index+1}; provider={candidate}; error={type(exc).__name__}", flush=True)
        if not speech:
            raise RuntimeError(f"All configured AIs failed on dialogue turn {index+1}.")
        item = {"turn": index + 1, "speaker": selected, "speaker_name": PROVIDER_NAMES.get(selected, selected), "text": speech}
        history.append({"speaker": selected, "text": speech})
        turns.append(item)
        print(f"DIALOGUE_TURN_READY: {index+1}/{args.turns}; speaker={selected}", flush=True)
        time.sleep(1)

    payload = {
        "topic": args.topic,
        "language": "hi-IN",
        "providers": providers,
        "moderator": moderator,
        "turn_count": len(turns),
        "turns": turns,
    }
    (output / "dialogue.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    transcript = ["# " + args.topic, "", "भाषा: हिंदी", "प्रतिभागी: " + ", ".join(PROVIDER_NAMES.get(p, p) for p in providers), ""]
    for item in turns:
        transcript.extend(["## " + str(item["turn"]) + ". " + item["speaker_name"], "", item["text"], ""])
    (output / "transcript.md").write_text("\n".join(transcript), encoding="utf-8")
    render_speaker_screenshots(turns, screenshots, args.topic)
    (output / "README.txt").write_text(
        "यह ऑफलाइन पॉडकास्ट का पहला चरण है। इसमें AI चर्चा का transcript और हर वक्ता के लिए Chromium browser screenshot हैं। "
        "इस चरण में आवाज, MP4, Reels या कोई live/public publishing नहीं की जाती। अगला चरण Kaggle में F5-TTS से आवाज बनाना है।\n",
        encoding="utf-8",
    )
    print(f"OFFLINE_DIALOGUE_READY: turns={len(turns)}; screenshots={len(turns)}; output={output}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("OFFLINE_PODCAST_FAILED: " + type(exc).__name__ + ": " + str(exc), file=sys.stderr, flush=True)
        raise
