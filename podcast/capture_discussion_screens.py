#!/usr/bin/env python3
"""Render each Hindi speaker turn in Chromium and capture real browser screenshots."""
import json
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

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
    for item in DATA["turns"]:
        html = f"""<!doctype html><html lang="hi"><meta charset="utf-8">
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#071426;color:#f7fbff;font-family:'Noto Sans Devanagari','Nirmala UI',sans-serif}}
main{{height:1080px;padding:72px 100px;background:radial-gradient(circle at 85% 15%,#163a62,#071426 55%)}}
.brand{{font:700 25px Arial;color:#76d7ff;letter-spacing:3px}} .tag{{margin-top:44px;color:#ffd166;font-size:26px}}
h1{{font-size:50px;margin:18px 0 32px}} .panel{{border:2px solid #398fc1;border-radius:28px;background:#0c2038;padding:48px 56px;min-height:550px}}
.speaker{{font-size:30px;color:#80d9ff;font-weight:700;margin-bottom:28px}} .speech{{font-size:36px;line-height:1.75;white-space:pre-wrap}}
.footer{{margin-top:28px;color:#a9bed2;font:20px Arial}}
@media(max-width:1200px){main{height:auto;min-height:1920px;padding:84px 64px}.brand{font-size:28px}.tag{font-size:30px}h1{font-size:44px}.panel{min-height:1200px;padding:48px 42px}.speaker{font-size:30px}.speech{font-size:35px;line-height:1.8}.footer{font-size:22px}}\n</style><main><div class="brand">GOT AI ROUND TABLE · हिंदी चर्चा</div>
<div class="tag">किसान और फसल बीमा पर विशेष संवाद</div><h1>{esc(DATA['title'])}</h1>
<section class="panel"><div class="speaker">{esc(item['speaker_label'])} · {esc(item['speaker'])}</div>
<div class="speech">{esc(item['text'])}</div></section>
<div class="footer">संवाद {item['turn']} / {DATA['turn_count']} · हिंदी · दस्तावेज़-आधारित चर्चा</div></main></html>"""
        page.set_content(html, wait_until="networkidle")
        page.screenshot(path=str(PAGES / f"turn_{item['turn']:02d}_{item['speaker'].lower()}.png"), full_page=True)
        page.set_viewport_size({"width": 1080, "height": 1920})
        page.set_content(html, wait_until="networkidle")
        page.screenshot(path=str(PAGES / f"reel_turn_{item['turn']:02d}_{item['speaker'].lower()}.png"), full_page=True)
        page.set_viewport_size({"width": 1920, "height": 1080})
    browser.close()
print(f"BROWSER_SCREENSHOTS_READY: {len(DATA['turns'])}")
