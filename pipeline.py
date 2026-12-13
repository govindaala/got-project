#!/usr/bin/env python3
from __future__ import annotations
import asyncio, base64, concurrent.futures, json, logging, os, random, re, shutil, subprocess, time
from pathlib import Path
from typing import Any
import edge_tts
from google import genai
from google.genai import types
from mutagen.mp3 import MP3
from openai import OpenAI
from playwright.async_api import async_playwright

ROOT=Path(__file__).resolve().parent
BUILD=ROOT/"build"; AUDIO=BUILD/"audio"; HTML=BUILD/"html"; CLIPS=BUILD/"clips"
GEMINI_MODEL=os.getenv("GEMINI_MODEL","gemini-3.5-flash-lite")
NVIDIA_MODEL=os.getenv("NVIDIA_MODEL","nvidia/nemotron-3.5-super-vl-120b-a12b")
VOICE=os.getenv("TTS_VOICE","hi-IN-MadhurNeural")
TOPIC=os.getenv("STORY_TOPIC","एक ईमानदार किसान और जादुई कुएं की कहानी")
raw_minutes=os.getenv("TARGET_MINUTES","5").strip().lstrip("\\")
MINUTES=max(1,min(10,int(raw_minutes)))
ORIENTATION=os.getenv("VIDEO_ORIENTATION","vertical").lower()
W,H=(1080,1920) if ORIENTATION=="vertical" else (1920,1080)
COUNT=8 if MINUTES==1 else 40
logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
log=logging.getLogger("got-story")

def run(cmd:list[str],timeout:int=900)->None:
    subprocess.run(cmd,check=True,timeout=timeout)

def api_call_with_retry(label:str, call, *args, **kwargs):
    """Conservative retry for transient rate limits and provider overload."""
    last_error=None
    for attempt in range(5):
        try:
            if attempt:
                log.info("%s retry attempt %s/5",label,attempt+1)
            return call(*args,**kwargs)
        except Exception as exc:
            last_error=exc
            message=str(exc).lower()
            if any(term in message for term in ("requests per day","per day quota","daily quota","quota exceeded for today")):
                raise RuntimeError(f"{label}: provider daily free-tier quota is exhausted; stop and retry after quota reset. Original error: {exc}") from exc
            transient=any(term in message for term in ("429","rate limit","resource_exhausted","503","502","504","overloaded","temporarily unavailable"))
            if not transient or attempt==4:
                raise
            delay=min(120,15*(2**attempt))
            log.warning("%s temporarily rate-limited/unavailable; waiting %ss (attempt %s/5): %s",label,delay,attempt+1,exc)
            time.sleep(delay)
    raise RuntimeError(f"{label} failed after retries: {last_error}") from last_error


def setup()->None:
    for p in (BUILD,AUDIO,HTML,CLIPS): p.mkdir(parents=True,exist_ok=True)

def make_story()->list[dict[str,Any]]:
    key=os.getenv("GEMINI_API_KEY")
    if not key: raise RuntimeError("GEMINI_API_KEY secret is missing")
    client=genai.Client(api_key=key)
    schema=types.Schema(type=types.Type.ARRAY,items=types.Schema(type=types.Type.OBJECT,
      properties={"scene":types.Schema(type=types.Type.INTEGER),"narration":types.Schema(type=types.Type.STRING),"visual":types.Schema(type=types.Type.STRING)},
      required=["scene","narration","visual"]))
    prompt=f"""मौलिक, भावनात्मक, रोचक और क्रमबद्ध हिंदी कहानी लिखें।
विषय: {TOPIC}; अवधि: लगभग {MINUTES} मिनट; ठीक {COUNT} दृश्य।
हर narration में 2-3 छोटे वाक्य हों, बोलने में लगभग 7-8 सेकंड लगें। शुरुआत, समस्या, संघर्ष, चरमबिंदु और संतोषजनक अंत हो।
हर visual में मुख्य पात्रों का चेहरा, उम्र, कपड़े, रंग और बनावट दोहराएं ताकि निरंतरता रहे। स्थान, प्रकाश, रंग, मुद्रा, वस्तुएं और कैमरा मूवमेंट विस्तार से लिखें।
केवल JSON array लौटाएं।"""
    response=api_call_with_retry("Gemini story generation",client.models.generate_content,model=GEMINI_MODEL,contents=prompt,config=types.GenerateContentConfig(response_mime_type="application/json",response_schema=schema,temperature=.7,max_output_tokens=2600))
    raw=json.loads(response.text or "[]")
    if not isinstance(raw,list) or len(raw)!=COUNT: raise ValueError(f"Expected {COUNT} scenes; received {len(raw) if isinstance(raw,list) else 'non-array'}")
    scenes=[{"scene":i,"narration":str(x["narration"]).strip(),"visual":str(x["visual"]).strip()} for i,x in enumerate(raw,1)]
    (BUILD/"story.json").write_text(json.dumps(scenes,ensure_ascii=False,indent=2),encoding="utf-8")
    return scenes

async def tts(text:str,path:Path)->float:
    # Retry transient Edge TTS disconnects, then try the other supported Hindi voice.
    voices=list(dict.fromkeys([VOICE,"hi-IN-SwaraNeural" if VOICE!="hi-IN-SwaraNeural" else "hi-IN-MadhurNeural"]))
    last_error=None
    for voice in voices:
        for attempt in range(4):
            try:
                if path.exists(): path.unlink()
                await edge_tts.Communicate(text,voice).save(str(path))
                if not path.exists() or path.stat().st_size < 1024:
                    raise RuntimeError(f"Edge TTS produced an empty/invalid audio file for {voice}")
                return round(MP3(str(path)).info.length+.4,2)
            except Exception as e:
                last_error=e
                if path.exists(): path.unlink()
                wait=min(20,3*(2**attempt))
                log.warning("TTS voice %s attempt %s/4 failed: %s; retrying in %ss",voice,attempt+1,e,wait)
                if attempt<3: await asyncio.sleep(wait)
        log.warning("TTS voice %s exhausted retries; trying alternate Hindi voice",voice)
    raise RuntimeError(f"All Hindi TTS attempts failed. Last error: {last_error}") from last_error

def make_audio(scenes:list[dict[str,Any]])->None:
    for s in scenes:
        audio_path=AUDIO/f"scene_{s['scene']}.mp3"
        s["duration"]=asyncio.run(tts(s["narration"],audio_path))
        log.info("Scene %s audio %.2fs",s["scene"],s["duration"])
    (BUILD/"story.json").write_text(json.dumps(scenes,ensure_ascii=False,indent=2),encoding="utf-8")

def fallback(s:dict[str,Any])->str:
    duration=float(s["duration"])
    return f"""<!DOCTYPE html><html lang="hi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>
*{{box-sizing:border-box}}html,body{{margin:0;width:100%;height:100%;overflow:hidden;background:#14233c;font-family:'Noto Sans Devanagari',sans-serif}}canvas{{width:100%;height:100%}}
.caption{{position:absolute;left:5%;right:5%;bottom:7%;padding:24px;border-radius:22px;background:rgba(0,0,0,.65);color:white;text-align:center;font-size:clamp(22px,3.2vw,42px);line-height:1.55}}</style></head><body><canvas id="c"></canvas><div class="caption">{s['narration']}</div><script>
const c=document.getElementById('c'),x=c.getContext('2d');let w,h,start=performance.now();function size(){{c.width=innerWidth*devicePixelRatio;c.height=innerHeight*devicePixelRatio;w=c.width;h=c.height}}addEventListener('resize',size);size();
function draw(now){{let t=(now-start)/1000,p=t/{duration};let g=x.createLinearGradient(0,0,w,h);g.addColorStop(0,'#132d50');g.addColorStop(.55,'#a75e4c');g.addColorStop(1,'#f0c17b');x.fillStyle=g;x.fillRect(0,0,w,h);x.save();x.translate(w/2,h*.52);let z=1+.06*Math.sin(p*6.28);x.scale(z,z);
for(let i=0;i<65;i++){{let a=i*2.4+t*.12,r=(.12+(i%10)*.045)*Math.min(w,h);x.fillStyle='rgba(255,235,170,.6)';x.beginPath();x.arc(Math.cos(a)*r,Math.sin(a)*r,Math.max(2,w*.002),0,6.28);x.fill()}}
x.fillStyle='#293b35';x.beginPath();x.ellipse(0,h*.2,w*.35,h*.1,0,0,6.28);x.fill();x.fillStyle='#e6a45d';x.beginPath();x.arc(0,-h*.1,Math.min(w,h)*.1,0,6.28);x.fill();x.fillStyle='#29344d';x.fillRect(-w*.065,-h*.01,w*.13,h*.27);x.restore();requestAnimationFrame(draw)}}requestAnimationFrame(draw);
</script></body></html>"""

def extract_component(text:str, kind:str)->str:
    """Extract one CSS or JavaScript component from an AI response."""
    code=(text or "").strip()
    fence=chr(96)*3
    if code.startswith(fence):
        code=re.sub("^"+re.escape(fence)+r"(?:css|javascript|js)?\s*","",code,flags=re.I)
    if code.endswith(fence):
        code=code[:-3].rstrip()
    if not code:
        raise ValueError(f"NVIDIA returned empty {kind}")
    # Reject wrappers/explanations instead of silently embedding malformed code.
    if kind=="CSS":
        if re.search(r"<\s*/?\s*(?:html|head|body|style)\b",code,re.I):
            raise ValueError("NVIDIA CSS response contains HTML tags")
        if re.search(r"@import\b|url\s*\(|https?://|expression\s*\(",code,re.I):
            raise ValueError("External or unsafe CSS dependency found")
        if not re.search(r"[{}]",code):
            raise ValueError("NVIDIA CSS response contains no CSS rules")
    else:
        if re.search(r"<\s*/?\s*(?:html|head|body|script)\b",code,re.I):
            raise ValueError("NVIDIA JavaScript response contains HTML/script tags")
        if re.search(r"\b(?:import\s*\(|import\s+.+?\s+from|fetch\s*\(|XMLHttpRequest|WebSocket|EventSource|https?://)\b",code,re.I):
            raise ValueError("External module or network access found in JavaScript")
        if not re.search(r"\b(?:requestAnimationFrame|function|const|let|var)\b",code):
            raise ValueError("NVIDIA JavaScript response does not look like animation code")
    return code

def nvidia_response_text(response:Any, label:str)->str:
    """Log safe response diagnostics; never treat hidden reasoning as executable code."""
    try:
        choice=response.choices[0]
        message=choice.message
    except Exception as exc:
        log.error("%s malformed response object: %s",label,exc)
        raise RuntimeError(f"{label}: NVIDIA response has no first choice/message") from exc

    content=getattr(message,"content",None)
    reasoning=getattr(message,"reasoning_content",None)
    finish_reason=getattr(choice,"finish_reason",None)
    usage=getattr(response,"usage",None)
    prompt_tokens=getattr(usage,"prompt_tokens",None) if usage else None
    completion_tokens=getattr(usage,"completion_tokens",None) if usage else None
    total_tokens=getattr(usage,"total_tokens",None) if usage else None
    if isinstance(content,str):
        content_len=len(content)
        excerpt=repr(content[:350])
    elif content is None:
        content_len=0
        excerpt="None"
    else:
        content_len=-1
        excerpt=repr(content)[:350]
    reasoning_len=len(reasoning) if isinstance(reasoning,str) else (0 if reasoning is None else -1)
    log.info(
        "%s diagnostics: finish_reason=%r content_type=%s content_length=%s content_excerpt=%s "
        "reasoning_content_type=%s reasoning_content_length=%s usage(prompt=%s, completion=%s, total=%s)",
        label,finish_reason,type(content).__name__,content_len,excerpt,
        type(reasoning).__name__ if reasoning is not None else "None",
        reasoning_len,prompt_tokens,completion_tokens,total_tokens
    )
    if finish_reason=="length":
        raise RuntimeError(
            f"{label}: output hit max_tokens (finish_reason='length', "
            f"content_length={content_len}, completion_tokens={completion_tokens}); retry with a larger output budget"
        )
    if not isinstance(content,str) or not content.strip():
        raise RuntimeError(
            f"{label}: empty/non-text message.content (finish_reason={finish_reason!r}, "
            f"reasoning_content_length={reasoning_len}, completion_tokens={completion_tokens})"
        )
    return content

def make_html(s:dict[str,Any])->Path:
    """Generate CSS and JS separately, then assemble them into a Python-owned HTML shell."""
    out=HTML/f"scene_{s['scene']}.html"
    key=os.getenv("NVIDIA_API_KEY")
    if not key:
        raise RuntimeError("NVIDIA_API_KEY is required; refusing to create a generic fallback scene")
    client=OpenAI(api_key=key,base_url="https://integrate.api.nvidia.com/v1",timeout=180)
    brief=f"""Story visual: {s['visual']}
Exact Hindi subtitle: {s['narration']}
Scene duration: {s['duration']} seconds.
Viewport: {W}x{H} pixels.
The scene must visually tell this exact story moment, with detailed recognizable characters, expressive faces, clothing, environment and props. Use a polished cinematic composition, atmospheric lighting, layered depth, subtle particles and camera movement. Keep all character details consistent with the visual brief."""
    css_prompt=f"""Write ONLY production-ready CSS for the story scene described below. Do not return HTML tags, <style> tags, Markdown fences, explanations or JavaScript.
{brief}
The Python program will supply this exact HTML structure:
<div id="stage"><canvas id="scene-canvas"></canvas><div id="subtitle">Hindi narration</div></div>
Requirements:
- Style the stage and canvas to fill the viewport exactly, with no scrollbars.
- Use responsive CSS for the supplied {W}x{H} viewport and other viewport sizes.
- Style #subtitle as a highly readable rounded dark translucent caption near the bottom, with white Hindi text, generous padding, safe margins and suitable responsive font size.
- Set a cinematic base background and useful canvas sizing.
- Use only local CSS. No URL(), @import, remote fonts, images, libraries or network resources.
- Return CSS rules only."""
    js_prompt=f"""Write ONLY a complete JavaScript program for an animated 2D Canvas story scene. Do not return HTML tags, <script> tags, Markdown fences, explanations or CSS.
{brief}
Python supplies this HTML structure:
<div id="stage"><canvas id="scene-canvas"></canvas><div id="subtitle">Hindi narration</div></div>
Requirements:
- Use canvas 2D and continuously animate with requestAnimationFrame.
- Get the canvas with document.getElementById("scene-canvas"); draw the complete scene, not a generic placeholder.
- Build detailed recognizable characters and story props using layered vector paths, shapes, gradients and expressive details. Use the visual brief to decide what to draw.
- Include atmospheric depth, lighting, subtle particles and gentle cinematic camera movement.
- Handle devicePixelRatio and window resize correctly.
- Keep animation running smoothly for at least {s['duration']} seconds.
- Use plain browser JavaScript only; no imports, libraries, fetch, XHR, WebSocket, external URLs or network access.
- Do not modify or replace the subtitle text.
- Return JavaScript source only."""
    last_error=None
    css=None
    js=None
    # Disable internal reasoning for code-generation requests so the output budget
    # is spent on executable CSS/JavaScript rather than hidden reasoning tokens.
    code_generation_options={"chat_template_kwargs":{"enable_thinking":False}}
    for attempt in range(3):
        try:
            if css is None:
                css_response=api_call_with_retry("NVIDIA CSS generation",client.chat.completions.create,
                    model=NVIDIA_MODEL,messages=[{"role":"user","content":css_prompt}],
                    temperature=.25,max_tokens=6000*(attempt+1),extra_body=code_generation_options)
                css=extract_component(nvidia_response_text(css_response,"NVIDIA CSS scene "+str(s["scene"])),"CSS")
            if js is None:
                js_response=api_call_with_retry("NVIDIA JavaScript generation",client.chat.completions.create,
                    model=NVIDIA_MODEL,messages=[{"role":"user","content":js_prompt}],
                    temperature=.25,max_tokens=12000*(attempt+1),extra_body=code_generation_options)
                js=extract_component(nvidia_response_text(js_response,"NVIDIA JavaScript scene "+str(s["scene"])),"JavaScript")
            (HTML/f"scene_{s['scene']}.css").write_text(css,encoding="utf-8")
            (HTML/f"scene_{s['scene']}.js").write_text(js,encoding="utf-8")
            import html as html_module
            subtitle=html_module.escape(str(s["narration"]),quote=False)
            document=f"""<!DOCTYPE html>
<html lang="hi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Scene {s['scene']}</title>
<style>
*{{box-sizing:border-box}}
html,body{{margin:0;width:100%;height:100%;overflow:hidden}}
{css}
</style>
</head>
<body>
<div id="stage">
<canvas id="scene-canvas"></canvas>
<div id="subtitle">{subtitle}</div>
</div>
<script>
"use strict";
{js}
</script>
</body>
</html>"""
            out.write_text(document,encoding="utf-8")
            return out
        except Exception as exc:
            last_error=exc
            wait=min(20,2**attempt+random.random())
            log.warning("NIM scene %s CSS/JS generation attempt %s failed: %s",s["scene"],attempt+1,exc)
            if attempt<2: time.sleep(wait)
    raise RuntimeError(f"NVIDIA could not generate CSS/JavaScript for scene {s['scene']} after 3 attempts: {last_error}") from last_error


def extract_html(text:str)->str:
    doc=(text or "").strip()
    fence=chr(96)*3
    if doc.startswith(fence): doc=re.sub("^"+re.escape(fence)+r"(?:html)?\s*","",doc,flags=re.I)
    if doc.endswith(fence): doc=doc[:-3].rstrip()
    m=re.search(r"<!doctype\s+html",doc,re.I)
    if not m: raise ValueError("AI response is not a complete HTML document")
    doc=doc[m.start():]
    if re.search(r"""(?:src|href)\s*=\s*["']https?://|@import\s+url|https?://""",doc,re.I):
        raise ValueError("External network URL found; scenes must be fully offline")
    if "<canvas" not in doc.lower() and "<svg" not in doc.lower():
        raise ValueError("Scene has no Canvas or SVG visual layer")
    return doc

def preview_screenshot(html:Path, scene_no:int)->bytes:
    async def capture()->bytes:
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
            page=await browser.new_page(viewport={"width":W,"height":H},device_scale_factor=1)
            await page.goto(html.resolve().as_uri(),wait_until="load",timeout=60000)
            await page.wait_for_timeout(1200)
            shot=await page.screenshot(type="png")
            await browser.close()
            return shot
    try:
        return asyncio.run(capture())
    except Exception as e:
        raise RuntimeError(f"Scene {scene_no} preview render failed: {e}") from e


def nvidia_review_scene(s:dict[str,Any], code:str, screenshot:bytes)->dict[str,Any]:
    """NVIDIA independently reviews the rendered screenshot and source before Gemini adjudicates."""
    client=OpenAI(api_key=os.environ["NVIDIA_API_KEY"],
                  base_url="https://integrate.api.nvidia.com/v1",timeout=180)
    image_url="data:image/png;base64,"+base64.b64encode(screenshot).decode("ascii")
    prompt=f"""You are an independent visual and engineering reviewer, not the scene generator.
Review this actual Chromium screenshot and the source code.
Story visual brief: {s['visual']}
Exact Hindi narration/subtitle: {s['narration']}
Viewport: {W}x{H}
Check story accuracy, detailed recognizable characters/props (not primitive circles/rectangles), composition, readable subtitle, animation code, likely JS errors, and offline-only HTML/CSS/JS Canvas/SVG.
Do not blindly approve. Flag ambiguities and technical risks, and propose practical fixes.
Return ONLY JSON with keys approved (boolean), issues (array), risks (array), suggested_fixes (array)."""
    response=api_call_with_retry("NVIDIA visual review",client.chat.completions.create,
        model=NVIDIA_MODEL,
        messages=[{"role":"user","content":[
            {"type":"text","text":prompt+"\\nSOURCE CODE:\\n"+code[:10000]},
            {"type":"image_url","image_url":{"url":image_url}}
        ]}],
        temperature=.1,max_tokens=3000,extra_body={"chat_template_kwargs":{"enable_thinking":False}})
    raw=(response.choices[0].message.content or "").strip()
    ticks=chr(96)*3
    raw=re.sub("^"+re.escape(ticks)+r"(?:json)?\s*","",raw,flags=re.I)
    raw=re.sub(r"\s*"+re.escape(ticks)+"$","",raw)
    match=re.search(r"\{.*\}",raw,re.S)
    if not match: raise ValueError("NVIDIA visual reviewer did not return valid JSON")
    review=json.loads(match.group(0))
    if not isinstance(review,dict): raise ValueError("NVIDIA review is not a JSON object")
    return review

def review_scene_html(s:dict[str,Any], html:Path)->Path:
    """Gemini inspects both source code and an actual Chromium screenshot.
    NVIDIA then applies the review notes. A scene is rejected if it remains unapproved.
    """
    key=os.getenv("GEMINI_API_KEY")
    nvidia_key=os.getenv("NVIDIA_API_KEY")
    if not key: raise RuntimeError("GEMINI_API_KEY is required for scene code review")
    if not nvidia_key: raise RuntimeError("NVIDIA_API_KEY is required to apply Gemini's scene-code corrections")
    client=genai.Client(api_key=key)
    for round_no in range(1,4):
        code=html.read_text(encoding="utf-8")
        screenshot=preview_screenshot(html,int(s["scene"]))
        nim_review=nvidia_review_scene(s,code,screenshot)
        log.info("NVIDIA independent review scene %s round %s: %s",s["scene"],round_no,nim_review)
        review_schema=types.Schema(type=types.Type.OBJECT,properties={
            "approved":types.Schema(type=types.Type.BOOLEAN),
            "issues":types.Schema(type=types.Type.ARRAY,items=types.Schema(type=types.Type.STRING)),
            "fix_instructions":types.Schema(type=types.Type.STRING)
        },required=["approved","issues","fix_instructions"])
        review_prompt=f"""आप इस वीडियो प्रोजेक्ट के स्वतंत्र वरिष्ठ HTML/CSS/JavaScript दृश्य-गुणवत्ता समीक्षक हैं।
नीचे वास्तविक Chromium screenshot और उसी दृश्य का पूरा source code दिया गया है।\nNVIDIA की स्वतंत्र समीक्षा (इसे बिना जाँचे सही न मानें):\n{json.dumps(nim_review,ensure_ascii=False)}
कहानी का visual brief: {s['visual']}
हिंदी narration: {s['narration']}
वीडियो आकार: {W}x{H}
जाँचें:
1. क्या दृश्य brief और narration से मेल खाता है?
2. क्या दृश्य में केवल साधारण गोला/आयत जैसे placeholder पात्र तो नहीं हैं? पात्रों के चेहरे, शरीर, हाथ-पैर, कपड़े और वस्तुओं में पर्याप्त पहचानने योग्य विवरण हों।
3. क्या composition साफ है, पात्र कटे नहीं हैं, subtitle पढ़ने योग्य है?
4. क्या animation requestAnimationFrame से चलता है और कोई JavaScript त्रुटि/खाली दृश्य होने की आशंका है?
5. क्या code offline है और कोई बाहरी URL/network dependency नहीं है?
6. क्या यह दृश्य कहानी के इस खास क्षण को दिखाता है, generic background नहीं?
यदि कोई गंभीर कमी हो तो approved=false करें और fix_instructions में NVIDIA code generator को स्पष्ट, ठोस सुधार निर्देश दें। यदि दृश्य अच्छा और उपयोग योग्य है तभी approved=true करें।
केवल दिए गए JSON schema के अनुसार उत्तर दें।
SOURCE CODE:
{code[:12000]}"""
        result=api_call_with_retry("Gemini scene review",client.models.generate_content,
            model=GEMINI_MODEL,
            contents=[review_prompt,types.Part.from_bytes(data=screenshot,mime_type="image/png")],
            config=types.GenerateContentConfig(response_mime_type="application/json",response_schema=review_schema,temperature=.2,max_output_tokens=1600))
        review=json.loads(result.text or "{}")
        issues=review.get("issues",[])
        log.info("Gemini review scene %s round %s: approved=%s issues=%s",
                 s["scene"],round_no,review.get("approved"),issues)
        if review.get("approved") is True:
            return html
        instructions=str(review.get("fix_instructions","")).strip()
        if not instructions:
            raise RuntimeError(f"Gemini rejected scene {s['scene']} but returned no actionable corrections")
        if round_no == 3:
            raise RuntimeError(f"Scene {s['scene']} is still not approved after 3 Gemini reviews; refusing to publish it")
        fixer=OpenAI(api_key=nvidia_key,base_url="https://integrate.api.nvidia.com/v1",timeout=180)
        fix_prompt=f"""You are NVIDIA, the implementation partner. Apply Gemini's adjudicated corrections and address valid risks from your independent review. Return ONLY the complete corrected HTML document.\nNVIDIA independent review:\n{json.dumps(nim_review,ensure_ascii=False)}
Keep all visuals generated using HTML/CSS/JavaScript Canvas or SVG. Do not use external images, image APIs, URLs, fonts, libraries, or network requests.
Preserve the exact Hindi subtitle and scene meaning. Improve character anatomy, environment, props, composition and animation as instructed.
Gemini reviewer feedback:
{json.dumps(issues,ensure_ascii=False)}
Required corrections:
{instructions}
Original HTML (trimmed to limit input tokens):
{code[:16000]}"""
        response=api_call_with_retry("NVIDIA scene correction",fixer.chat.completions.create,
            model=NVIDIA_MODEL,
            messages=[{"role":"user","content":fix_prompt}],
            temperature=.2,max_tokens=10000,extra_body={"chat_template_kwargs":{"enable_thinking":False}}
        )
        corrected=extract_html(response.choices[0].message.content or "")
        html.write_text(corrected,encoding="utf-8")
    raise RuntimeError(f"Scene {s['scene']} failed Gemini visual/code review after 3 rounds; refusing to publish a poor scene")

def render(s:dict[str,Any])->Path:
    idx=s["scene"];html=make_html(s);html=review_scene_html(s,html);tmp=BUILD/"recordings"/f"scene_{idx}";tmp.mkdir(parents=True,exist_ok=True)
    webm=tmp/f"scene_{idx}.webm"
    async def capture():
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
            context=await browser.new_context(viewport={"width":W,"height":H},device_scale_factor=1,record_video_dir=str(tmp),record_video_size={"width":W,"height":H})
            page=await context.new_page();await page.goto(html.resolve().as_uri(),wait_until="load")
            await page.wait_for_timeout(int(float(s["duration"])*1000))
            video=page.video;await context.close();await browser.close()
            if video is None: raise RuntimeError("Playwright video recording missing")
            recorded=Path(await video.path())
            if recorded.resolve()!=webm.resolve(): shutil.move(str(recorded),str(webm))
    asyncio.run(capture())
    clip=CLIPS/f"scene_{idx}.mp4"
    run(["ffmpeg","-y","-i",str(webm),"-i",str(AUDIO/f"scene_{idx}.mp3"),
      "-vf",f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p",
      "-r","30","-c:v","libx264","-preset","fast","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-shortest",str(clip)],timeout=300)
    return clip

def main()->None:
    setup()
    if not shutil.which("ffmpeg"): raise RuntimeError("ffmpeg is not installed")
    scenes=make_story();make_audio(scenes)
    # Free-tier safety: serialize scene generation/review instead of bursting parallel API calls.
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        jobs={pool.submit(render,s):s["scene"] for s in scenes}
        for f in concurrent.futures.as_completed(jobs): log.info("Rendered scene %s: %s",jobs[f],f.result())
    concat=BUILD/"concat.txt"
    with concat.open("w",encoding="utf-8") as f:
        for s in sorted(scenes,key=lambda x:x["scene"]):
            p=(CLIPS/f"scene_{s['scene']}.mp4").resolve()
            f.write("file '"+str(p).replace("'","'\\''")+"'\n")
    run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(concat),"-c","copy","-movflags","+faststart",str(ROOT/"final_video.mp4")])
    log.info("Created %s",ROOT/"final_video.mp4")

if __name__=="__main__": main()
