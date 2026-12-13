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


def parse_review_json(raw:str, reviewer:str)->dict[str,Any]:
    """Parse a strict JSON decision from either independent code reviewer."""
    text=(raw or "").strip()
    fence=chr(96)*3
    text=re.sub("^"+re.escape(fence)+r"(?:json)?\s*","",text,flags=re.I)
    text=re.sub(r"\s*"+re.escape(fence)+"$","",text)
    match=re.search(r"\{.*\}",text,re.S)
    if not match:
        raise ValueError(f"{reviewer} code reviewer did not return valid JSON")
    review=json.loads(match.group(0))
    if not isinstance(review,dict) or not isinstance(review.get("approved"),bool):
        raise ValueError(f"{reviewer} code review must contain a boolean approved field")
    issues=review.get("issues",[])
    if not isinstance(issues,list):
        raise ValueError(f"{reviewer} code review issues must be an array")
    review["issues"]=[str(x) for x in issues]
    review["fix_instructions"]=str(review.get("fix_instructions","")).strip()
    return review


def nvidia_review_code(s:dict[str,Any], code:str)->dict[str,Any]:
    """NVIDIA independently reviews source code only; no screenshot or rendered scene."""
    client=OpenAI(api_key=os.environ["NVIDIA_API_KEY"],
                  base_url="https://integrate.api.nvidia.com/v1",timeout=180)
    prompt=f"""You are an independent senior software engineer performing a SOURCE-CODE-ONLY review.
Do not request, infer, or judge screenshots, rendered frames, visual previews, or actual scene appearance.
Review the complete HTML/CSS/JavaScript source below.
Story visual specification: {s['visual']}
Exact Hindi narration/subtitle: {s['narration']}
Viewport: {W}x{H}; intended duration: {s['duration']} seconds.

Inspect:
1. HTML structure, valid element nesting, canvas setup and safe DOM usage.
2. JavaScript syntax, undefined variables/functions, incomplete functions, missing braces/parentheses, unreachable code and runtime exceptions.
3. Animation loop correctness, requestAnimationFrame scheduling, time progression, resize and devicePixelRatio handling.
4. Whether the source code logically implements the supplied story brief with meaningful characters, objects, backgrounds and motion; judge the implementation logic, NOT its rendered appearance.
5. CSS correctness, responsiveness, layout sizing and subtitle styling.
6. Performance: expensive work in every animation frame, repeated random geometry, unbounded arrays, memory leaks and excessive draw calls.
7. Offline/security requirements: no remote images, fonts, libraries, imports, fetch, XHR, sockets or other network access.
8. Whether the code is complete and self-contained for the supplied HTML shell.

Be strict and independent. Do not approve merely because the code is long or looks plausible. If any important issue exists, approved=false and provide actionable corrections.
Return JSON only with: approved (boolean), issues (array of strings), fix_instructions (string).
SOURCE CODE:
{code}"""
    response=api_call_with_retry("NVIDIA source-code review",client.chat.completions.create,
        model=NVIDIA_MODEL,messages=[{"role":"user","content":prompt}],
        temperature=.1,max_tokens=3500,
        extra_body={"chat_template_kwargs":{"enable_thinking":False}})
    raw=nvidia_response_text(response,"NVIDIA code review scene "+str(s["scene"]))
    return parse_review_json(raw,"NVIDIA")


def gemini_review_code(s:dict[str,Any], code:str)->dict[str,Any]:
    """Gemini independently reviews the same source code only; no image input."""
    key=os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is required for independent scene-code review")
    client=genai.Client(api_key=key)
    schema=types.Schema(type=types.Type.OBJECT,properties={
        "approved":types.Schema(type=types.Type.BOOLEAN),
        "issues":types.Schema(type=types.Type.ARRAY,items=types.Schema(type=types.Type.STRING)),
        "fix_instructions":types.Schema(type=types.Type.STRING)
    },required=["approved","issues","fix_instructions"])
    prompt=f"""आप स्वतंत्र वरिष्ठ HTML/CSS/JavaScript software code reviewer हैं।
यह SOURCE-CODE-ONLY समीक्षा है। कोई screenshot, rendered frame या दृश्य देखकर निर्णय नहीं लेना है।
नीचे दिए गए पूरे HTML/CSS/JavaScript source code को स्वयं स्वतंत्र रूप से जाँचें। NVIDIA की राय उपलब्ध नहीं कराई गई है—उससे प्रभावित हुए बिना अपना निर्णय दें।

कहानी का visual specification: {s['visual']}
हिंदी narration/subtitle: {s['narration']}
Viewport: {W}x{H}; अवधि: {s['duration']} seconds.

इन बिंदुओं की जाँच करें:
1. HTML structure, tags की nesting, canvas initialization और DOM selectors।
2. JavaScript syntax, undefined variables/functions, अधूरे functions, missing braces/parentheses और संभावित runtime errors।
3. requestAnimationFrame loop, animation timing, resize और devicePixelRatio logic।
4. क्या source code कहानी के दिए गए क्षण को implement करने के लिए पर्याप्त पात्र, वस्तुएँ, background और motion logic बनाता है? केवल code logic देखें, rendered output नहीं।
5. CSS rules, responsive layout, canvas sizing और subtitle styling।
6. Performance: हर frame में अनावश्यक calculations, बार-बार random geometry, memory leak, unbounded arrays और बहुत अधिक draw calls।
7. Offline/security: remote images/fonts/libraries, import, fetch, XHR, WebSocket या किसी network dependency का उपयोग न हो।
8. क्या source complete, self-contained और production render के लिए पर्याप्त है?

सिर्फ इसलिए approve न करें कि code लंबा है या पहली नजर में सही लगता है। किसी भी महत्वपूर्ण समस्या पर approved=false दें और स्पष्ट सुधार निर्देश दें।
केवल JSON schema के अनुसार उत्तर दें।
SOURCE CODE:
{code}"""
    result=api_call_with_retry("Gemini source-code review",client.models.generate_content,
        model=GEMINI_MODEL,contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json",
            response_schema=schema,temperature=.1,max_output_tokens=3500))
    return parse_review_json(result.text or "","Gemini")


def review_scene_html(s:dict[str,Any], html:Path)->Path:
    """Require unanimous independent NVIDIA + Gemini source-code approval.
    Reviewers receive HTML source only; screenshots and visual inspection are not used.
    """
    nvidia_key=os.getenv("NVIDIA_API_KEY")
    gemini_key=os.getenv("GEMINI_API_KEY")
    if not nvidia_key:
        raise RuntimeError("NVIDIA_API_KEY is required for independent scene-code review")
    if not gemini_key:
        raise RuntimeError("GEMINI_API_KEY is required for independent scene-code review")

    for round_no in range(1,4):
        code=html.read_text(encoding="utf-8")
        if not code.strip():
            raise RuntimeError(f"Scene {s['scene']} generated an empty HTML source file")

        # Both reviewers independently receive exactly the same source, without screenshots.
        nvidia_review=nvidia_review_code(s,code)
        gemini_review=gemini_review_code(s,code)
        nvidia_ok=nvidia_review["approved"] is True
        gemini_ok=gemini_review["approved"] is True
        log.info("Scene %s code-review round %s: NVIDIA approved=%s issues=%s",
                 s["scene"],round_no,nvidia_ok,nvidia_review["issues"])
        log.info("Scene %s code-review round %s: Gemini approved=%s issues=%s",
                 s["scene"],round_no,gemini_ok,gemini_review["issues"])

        # Unanimous approval is mandatory. One approval cannot overrule the other.
        if nvidia_ok and gemini_ok:
            log.info("Scene %s unanimously approved by NVIDIA and Gemini source-code review",
                     s["scene"])
            return html

        combined_issues={
            "NVIDIA":nvidia_review["issues"],
            "Gemini":gemini_review["issues"]
        }
        combined_instructions={
            "NVIDIA":nvidia_review["fix_instructions"],
            "Gemini":gemini_review["fix_instructions"]
        }
        log.warning("Scene %s not approved unanimously in round %s: %s",
                    s["scene"],round_no,json.dumps(combined_issues,ensure_ascii=False))

        if round_no==3:
            raise RuntimeError(
                f"Scene {s['scene']} did not receive unanimous NVIDIA + Gemini code approval "
                f"after 3 rounds; refusing to render/publish. Reviews: "
                f"{json.dumps(combined_issues,ensure_ascii=False)}"
            )

        # Keep SDK clients in named variables for the full request lifetime.
        # Do not create a temporary client inline in the bound-method expression:
        # the Google GenAI transport can otherwise be finalized/closed mid-request.
        nvidia_dialogue_client=OpenAI(
            api_key=nvidia_key,base_url="https://integrate.api.nvidia.com/v1",timeout=180
        )
        gemini_dialogue_client=genai.Client(api_key=gemini_key)

        # Structured peer-to-peer technical discussion before any code correction.
        # NVIDIA first responds to Gemini's findings; Gemini then sees that response
        # and can accept, rebut, or refine the technical arguments.
        debate_schema=types.Schema(type=types.Type.OBJECT,properties={
            "assessment":types.Schema(type=types.Type.STRING),
            "accepted_findings":types.Schema(type=types.Type.ARRAY,items=types.Schema(type=types.Type.STRING)),
            "disputed_findings":types.Schema(type=types.Type.ARRAY,items=types.Schema(type=types.Type.STRING)),
            "final_fix_instructions":types.Schema(type=types.Type.STRING)
        },required=["assessment","accepted_findings","disputed_findings","final_fix_instructions"])

        nvidia_dialogue_prompt=f"""You are NVIDIA, acting as a senior software engineer in a peer code-review discussion with Gemini.
You have both independent review reports for the EXACT SAME HTML/CSS/JavaScript source.
Do not inspect screenshots or rendered images. Respond to Gemini's findings one by one:
- identify which findings are technically correct and why;
- identify any incorrect, duplicate, or unsupported findings and explain why;
- add any issues Gemini missed;
- propose concrete, technically justified fixes.
Do not simply agree to be polite. Do not dismiss valid findings.
Return JSON only with assessment, accepted_findings (array), disputed_findings (array), final_fix_instructions (string).
NVIDIA's original review:
{json.dumps(nvidia_review,ensure_ascii=False)}
Gemini's original review:
{json.dumps(gemini_review,ensure_ascii=False)}
SOURCE CODE:
{code}"""
        nvidia_dialogue_response=api_call_with_retry("NVIDIA peer-review discussion",nvidia_dialogue_client.chat.completions.create,
            model=NVIDIA_MODEL,messages=[{"role":"user","content":nvidia_dialogue_prompt}],
            temperature=.15,max_tokens=3500,
            extra_body={"chat_template_kwargs":{"enable_thinking":False}})
        nvidia_dialogue=json.loads(nvidia_response_text(
            nvidia_dialogue_response,"NVIDIA peer discussion scene "+str(s["scene"])))
        if not isinstance(nvidia_dialogue,dict):
            raise ValueError("NVIDIA peer discussion must return a JSON object")
        log.info("Scene %s NVIDIA discussion response: %s",s["scene"],
                 json.dumps(nvidia_dialogue,ensure_ascii=False))

        gemini_dialogue_prompt=f"""आप NVIDIA के साथ एक तकनीकी code-review चर्चा में स्वतंत्र वरिष्ठ इंजीनियर हैं।
आपको दोनों की मूल समीक्षा और NVIDIA का आपके निष्कर्षों पर दिया गया तर्क दिया जा रहा है।
उसी HTML/CSS/JavaScript source code को ध्यान में रखकर NVIDIA के हर तर्क का तकनीकी मूल्यांकन करें:
- सही तर्क स्वीकार करें और कारण बताएं;
- गलत/अधूरे तर्कों का तथ्य व कोड के आधार पर खंडन करें;
- यदि NVIDIA ने कोई महत्वपूर्ण समस्या सही पकड़ी है तो उसे स्वीकार करें;
- यदि कोई मतभेद बाकी है तो उसका स्पष्ट तकनीकी समाधान सुझाएँ।
सिर्फ सहमति बनाने के लिए सहमत न हों। किसी वैध समस्या को न छोड़ें।
JSON में assessment, accepted_findings (array), disputed_findings (array), final_fix_instructions (string) लौटाएँ।
NVIDIA की मूल समीक्षा:
{json.dumps(nvidia_review,ensure_ascii=False)}
Gemini की मूल समीक्षा:
{json.dumps(gemini_review,ensure_ascii=False)}
NVIDIA का आपके निष्कर्षों पर जवाब:
{json.dumps(nvidia_dialogue,ensure_ascii=False)}
SOURCE CODE:
{code}"""
        gemini_dialogue_result=api_call_with_retry("Gemini peer-review discussion",gemini_dialogue_client.models.generate_content,
            model=GEMINI_MODEL,contents=gemini_dialogue_prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json",
                response_schema=debate_schema,temperature=.15,max_output_tokens=3500))
        gemini_dialogue=json.loads(gemini_dialogue_result.text or "")
        if not isinstance(gemini_dialogue,dict):
            raise ValueError("Gemini peer discussion must return a JSON object")
        log.info("Scene %s Gemini discussion response: %s",s["scene"],
                 json.dumps(gemini_dialogue,ensure_ascii=False))

        # NVIDIA implements the jointly discussed findings. The next loop iteration
        # makes BOTH models independently verify the complete revised source again.
        fixer=OpenAI(api_key=nvidia_key,base_url="https://integrate.api.nvidia.com/v1",timeout=180)
        fix_prompt=f"""You are the implementation engineer. Apply the conclusions of a peer-to-peer review discussion to the complete HTML/CSS/JavaScript source.
Both reviewers must independently approve the corrected source in the next verification round.
Resolve every technically valid issue. Use the discussion to resolve disagreements; do not blindly accept or reject either model's claim. If a dispute remains, choose the solution supported by the actual code and browser JavaScript/CSS/HTML rules, and document the choice in code comments only if useful.
NVIDIA original review:
{json.dumps(nvidia_review,ensure_ascii=False)}
Gemini original review:
{json.dumps(gemini_review,ensure_ascii=False)}
NVIDIA's response to Gemini:
{json.dumps(nvidia_dialogue,ensure_ascii=False)}
Gemini's reply to NVIDIA:
{json.dumps(gemini_dialogue,ensure_ascii=False)}
Keep the exact Hindi subtitle and story meaning unchanged.
Keep all content offline: no external images, URLs, fonts, libraries, imports, fetch, XHR, sockets or network requests.
Return ONLY one complete corrected HTML document beginning with <!DOCTYPE html>. Do not return Markdown fences or explanations.
Current complete HTML source:
{code}"""
        response=api_call_with_retry("NVIDIA discussion-based code correction",fixer.chat.completions.create,
            model=NVIDIA_MODEL,messages=[{"role":"user","content":fix_prompt}],
            temperature=.15,max_tokens=16000,
            extra_body={"chat_template_kwargs":{"enable_thinking":False}})
        corrected=extract_html(nvidia_response_text(response,"NVIDIA corrected scene "+str(s["scene"])))
        html.write_text(corrected,encoding="utf-8")
        log.info("Scene %s source code updated from combined NVIDIA/Gemini feedback; re-reviewing both",
                 s["scene"])

    raise RuntimeError(f"Scene {s['scene']} failed unanimous source-code review")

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
