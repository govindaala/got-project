#!/usr/bin/env python3
"""Capture paginated Hindi-translated speaker panels in landscape and vertical layouts."""
import json
import re
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "discussion_artifact"
DATA = json.loads((OUT / "discussion.json").read_text(encoding="utf-8"))
PAGES = OUT / "browser_screenshots"
PAGES.mkdir(parents=True, exist_ok=True)

def esc(value):
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))

def split_text(value, limit=330):
    words = re.findall(r"\S+", str(value))
    pages, current = [], ""
    for word in words:
        candidate = (current + " " + word).strip()
        if len(candidate) > limit and current:
            pages.append(current)
            current = word
        else:
            current = candidate
    if current:
        pages.append(current)
    return pages or [str(value)]

def render_html(item, page_text, page_index, page_count, vertical=False):
    width, height = (1080, 1920) if vertical else (1920, 1080)
    title_size, speech_size = (42, 42) if vertical else (50, 36)
    return f"""<!doctype html><html lang="hi"><meta charset="utf-8">
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#071426;color:#f7fbff;font-family:'Noto Sans Devanagari','Nirmala UI',sans-serif}}
main{{width:{width}px;height:{height}px;padding:{'76px 64px' if vertical else '72px 100px'};background:radial-gradient(circle at 85% 15%,#163a62,#071426 55%)}}
.brand{{font:700 25px Arial;color:#76d7ff;letter-spacing:3px}} .tag{{margin-top:36px;color:#ffd166;font-size:26px}}
h1{{font-size:{title_size}px;margin:18px 0 30px;line-height:1.35}} .panel{{border:2px solid #398fc1;border-radius:28px;background:#0c2038;padding:42px 48px;min-height:{'1040px' if vertical else '550px'}}}
.speaker{{font-size:30px;color:#80d9ff;font-weight:700;margin-bottom:24px}} .speech{{font-size:{speech_size}px;line-height:1.75;white-space:pre-wrap;overflow-wrap:anywhere}}
.footer{{margin-top:24px;color:#a9bed2;font:20px Arial}}
</style><main><div class="brand">GOT AI ROUND TABLE · हिंदी चर्चा</div>
<div class="tag">किसान और फसल बीमा पर विशेष संवाद</div><h1>{esc(DATA['title'])}</h1>
<section class="panel"><div class="speaker">{esc(item['speaker_label'])} · {esc(item['speaker'])}</div>
<div class="speech">{esc(page_text)}</div></section>
<div class="footer">संवाद {item['turn']} / {DATA['turn_count']} · पृष्ठ {page_index}/{page_count} · दस्तावेज़-आधारित चर्चा</div></main></html>"""

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width":1920,"height":1080},device_scale_factor=1)
    total = 0
    for item in DATA["turns"]:
        texts = split_text(item.get("hindi_text") or item["text"])
        for index, chunk in enumerate(texts, start=1):
            page.set_viewport_size({"width":1920,"height":1080})
            page.set_content(render_html(item,chunk,index,len(texts)),wait_until="networkidle")
            base=f"turn_{int(item['turn']):02d}_{item['speaker'].lower()}"
            page.screenshot(path=str(PAGES/f"{base}_page_{index:02d}.png"),full_page=True)
            if index == 1:
                page.screenshot(path=str(PAGES/f"{base}.png"),full_page=True)
            page.set_viewport_size({"width":1080,"height":1920})
            page.set_content(render_html(item,chunk,index,len(texts),vertical=True),wait_until="networkidle")
            rbase=f"reel_turn_{int(item['turn']):02d}_{item['speaker'].lower()}"
            page.screenshot(path=str(PAGES/f"{rbase}_page_{index:02d}.png"),full_page=True)
            if index == 1:
                page.screenshot(path=str(PAGES/f"{rbase}.png"),full_page=True)
            total += 1
    browser.close()
print(f"BROWSER_SCREENSHOTS_READY: turns={len(DATA['turns'])}; slides={total}")
