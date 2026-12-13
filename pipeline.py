#!/usr/bin/env python3
from __future__ import annotations
import asyncio, base64, json, logging, os, re, shutil, subprocess, time, wave
from pathlib import Path
from typing import Any
from io import BytesIO
import numpy as np
from PIL import Image
import edge_tts
from concurrent.futures import ThreadPoolExecutor
import requests
from google import genai
from google.genai import types
from mutagen.mp3 import MP3
from openai import OpenAI
from playwright.async_api import async_playwright

ROOT=Path(__file__).resolve().parent
BUILD=ROOT/"build"; AUDIO=BUILD/"audio"; HTML=BUILD/"html"; CLIPS=BUILD/"clips"; REC=BUILD/"recordings"; IMAGES=BUILD/"images"; PROMPTS=ROOT/"prompts"
GEMINI_MODEL=os.getenv("GEMINI_MODEL","gemini-3.5-flash-lite")
NVIDIA_MODEL=os.getenv("NVIDIA_MODEL","nvidia/nemotron-3.5-super-vl-120b-a12b")
VOICE=os.getenv("TTS_VOICE","hi-IN-MadhurNeural")
TOPIC=os.getenv("STORY_TOPIC","An honest farmer and a magical well")
duration_match=re.search(r"(\d+)\s*(?:minutes?|mins?|मिनट)",TOPIC,re.I)
MINUTES=max(1,min(10,int(duration_match.group(1) if duration_match else os.getenv("TARGET_MINUTES","5").strip().lstrip("\\"))))
ORIENTATION=os.getenv("VIDEO_ORIENTATION","vertical").lower()
W,H=(1080,1920) if ORIENTATION=="vertical" else (1920,1080)
COUNT=MINUTES*8
CHARACTER_BIBLE:dict[str,Any]={}
logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
log=logging.getLogger("got-story")

def run(cmd:list[str],timeout:int=900)->None: subprocess.run(cmd,check=True,timeout=timeout)
def prompt(name:str)->str: return (PROMPTS/name).read_text(encoding="utf-8")

def parse_json_response(raw:str)->Any:
    text=(raw or "").strip()
    fence=chr(96)*3
    if text.startswith(fence):
        text=re.sub(r"^"+re.escape(fence)+r"(?:json)?\s*","",text,flags=re.I)
    if text.endswith(fence): text=text[:-3].strip()
    starts=[i for i in (text.find("{"),text.find("[")) if i>=0]
    if not starts: raise ValueError("AI response did not contain JSON")
    start=min(starts)
    end=max(text.rfind("}"),text.rfind("]"))
    if end<start: raise ValueError("AI response contained incomplete JSON")
    return json.loads(text[start:end+1])
def retry(label:str,fn,*args,**kwargs):
    """Retry transient AI/API failures at a fixed 10-second interval.

    There is deliberately no exponential backoff: every retry waits exactly
    10 seconds. MAX_API_ATTEMPTS bounds the wait when a provider is offline.
    """
    max_attempts=max(1,int(os.getenv("MAX_API_ATTEMPTS","12")))
    for attempt in range(1,max_attempts+1):
        try:
            return fn(*args,**kwargs)
        except Exception as e:
            msg=str(e).lower()
            transient=any(x in msg for x in (
                "429","rate limit","resource_exhausted","503","502","504",
                "overloaded","temporarily unavailable","deadline exceeded",
                "connection reset","timed out","timeout"
            ))
            if not transient or attempt>=max_attempts:
                raise
            delay=10
            log.warning("%s failed (attempt %s/%s); retrying in %ss: %s",
                        label,attempt,max_attempts,delay,e)
            time.sleep(delay)
    raise RuntimeError(f"{label}: retry loop ended unexpectedly")
def gemini():
    key=os.getenv("GEMINI_API_KEY")
    if not key: raise RuntimeError("GEMINI_API_KEY secret is missing")
    return genai.Client(api_key=key)

def nvidia_text(prompt_text:str,label:str)->str:
    key=os.getenv("NVIDIA_API_KEY")
    if not key: raise RuntimeError("NVIDIA_API_KEY is not configured")
    client=OpenAI(api_key=key,base_url="https://integrate.api.nvidia.com/v1",timeout=180)
    models=list(dict.fromkeys([os.getenv("NVIDIA_CODING_MODEL","moonshotai/kimi-k3.1-pro"),NVIDIA_MODEL]))
    last=None
    for model in models:
        try:
            r=retry(label+f" (NVIDIA {model})",client.chat.completions.create,
              model=model,messages=[{"role":"user","content":prompt_text}],
              temperature=.25,max_tokens=14000,
              extra_body={"chat_template_kwargs":{"enable_thinking":False}})
            return r.choices[0].message.content or ""
        except Exception as e:
            last=e; log.warning("NVIDIA model %s failed; trying next model: %s",model,e)
    raise RuntimeError(f"All NVIDIA text models failed: {last}")

def meta_text(prompt_text:str,label:str)->str:
    # META_AI is mapped from the YT_TOKEN_ID GitHub Environment secret.
    key=os.getenv("META_AI_API_KEY") or os.getenv("MODEL_API_KEY")
    if not key: raise RuntimeError("Meta AI secret META_AI is not configured")
    client=OpenAI(api_key=key,base_url="https://api.meta.ai/v1",timeout=180)
    r=retry(label+" (Meta AI fallback)",client.chat.completions.create,
      model=os.getenv("META_AI_MODEL","muse-spark-1.3"),
      messages=[{"role":"user","content":prompt_text}],
      temperature=.25,max_tokens=14000)
    return r.choices[0].message.content or ""

def generate_text(label:str,gemini_call,prompt_text:str)->str:
    """Gemini stays primary; NVIDIA then Meta are fallback text/code agents."""
    try:
        return retry(label+" (Gemini)",gemini_call).text or ""
    except Exception as gemini_error:
        log.warning("%s: Gemini unavailable after retries; trying NVIDIA: %s",label,gemini_error)
    try:
        return nvidia_text(prompt_text,label)
    except Exception as nvidia_error:
        log.warning("%s: NVIDIA fallback unavailable; trying Meta AI: %s",label,nvidia_error)
    try:
        return meta_text(prompt_text,label)
    except Exception as meta_error:
        raise RuntimeError(f"{label}: Gemini, NVIDIA and Meta AI all failed. Last error: {meta_error}") from meta_error
def setup():
    for p in (BUILD,AUDIO,HTML,CLIPS,REC,IMAGES): p.mkdir(parents=True,exist_ok=True)

def make_story()->list[dict[str,Any]]:
    global CHARACTER_BIBLE
    character_schema=types.Schema(type=types.Type.OBJECT,properties={
      "characters":types.Schema(type=types.Type.ARRAY,items=types.Schema(type=types.Type.OBJECT,properties={
        "name":types.Schema(type=types.Type.STRING),
        "exact_appearance":types.Schema(type=types.Type.STRING)},required=["name","exact_appearance"]))},
      required=["characters"])
    scene_schema=types.Schema(type=types.Type.ARRAY,items=types.Schema(type=types.Type.OBJECT,properties={
      "scene":types.Schema(type=types.Type.INTEGER),"narration":types.Schema(type=types.Type.STRING),
      "visual":types.Schema(type=types.Type.STRING),"mood":types.Schema(type=types.Type.STRING),
      "duration_seconds":types.Schema(type=types.Type.NUMBER)},
      required=["scene","narration","visual","mood","duration_seconds"]))
    root_schema=types.Schema(type=types.Type.OBJECT,properties={
      "character_bible":character_schema,"scenes":scene_schema},required=["character_bible","scenes"])
    p=prompt("story.md").format(topic=TOPIC,minutes=MINUTES,scene_count=COUNT)
    cfg=types.GenerateContentConfig(response_mime_type="application/json",response_schema=root_schema,temperature=.7,max_output_tokens=14000)
    raw=generate_text("Story + locked character bible",lambda:gemini().models.generate_content(model=GEMINI_MODEL,contents=p,config=cfg),p)
    data=parse_json_response(raw)
    CHARACTER_BIBLE=data.get("character_bible") or {"characters":[]}
    bible_text=json.dumps(CHARACTER_BIBLE,ensure_ascii=False,separators=(",",":"))
    rows=data.get("scenes",[])
    if not isinstance(rows,list) or len(rows)!=COUNT: raise ValueError(f"Expected {COUNT} scenes")
    allowed={"bright_day","magical_glow","tense_forest","happy_ending"}
    scenes=[{"scene":i,"narration_en":str(x["narration"]).strip(),"visual":str(x["visual"]).strip(),
      "mood":str(x.get("mood","bright_day")).strip().lower() if str(x.get("mood","bright_day")).strip().lower() in allowed else "bright_day",
      "character_bible":bible_text,
      "duration_seconds":max(4,min(20,float(x["duration_seconds"])))} for i,x in enumerate(rows,1)]
    if scenes: scenes[-1]["mood"]="happy_ending"
    (BUILD/"character_bible.json").write_text(json.dumps(CHARACTER_BIBLE,ensure_ascii=False,indent=2),encoding="utf-8")
    (BUILD/"story_english.json").write_text(json.dumps(scenes,ensure_ascii=False,indent=2),encoding="utf-8")
    return scenes

def extract_html(raw:str)->str:
    doc=(raw or "").strip(); fence=chr(96)*3
    if doc.startswith(fence): doc=re.sub("^"+re.escape(fence)+r"(?:html)?\s*","",doc,flags=re.I)
    if doc.endswith(fence): doc=doc[:-3].rstrip()
    m=re.search(r"<!doctype\s+html",doc,re.I)
    if not m: raise ValueError("AI fallback did not return a complete HTML document")
    doc=doc[m.start():]
    if re.search(r"""(?:src|href)\s*=\s*["']https?://|@import\s+url|https?://""",doc,re.I): raise ValueError("External URL is forbidden")
    if "<canvas" not in doc.lower() and "<svg" not in doc.lower(): raise ValueError("No Canvas or SVG visual layer")
    return doc

def nvidia_review(s:dict[str,Any],code:str)->str:
    key=os.getenv("NVIDIA_API_KEY")
    if not key: return ""
    client=OpenAI(api_key=key,base_url="https://integrate.api.nvidia.com/v1",timeout=180)
    p=prompt("nvidia_review.md").format(scene=s["scene"],visual=s["visual"],narration=s["narration_en"],
      duration=s["duration_seconds"],width=W,height=H,source=code)
    r=retry("NVIDIA optional review",client.chat.completions.create,model=NVIDIA_MODEL,
      messages=[{"role":"user","content":p}],temperature=.15,max_tokens=3500,
      extra_body={"chat_template_kwargs":{"enable_thinking":False}})
    return r.choices[0].message.content or ""

def make_html(s:dict[str,Any])->Path:
    p=prompt("scene_code.md").format(scene=s["scene"],visual=s["visual"],narration=s["narration_en"],
      character_bible=s.get("character_bible","{}"),mood=s.get("mood","bright_day"),
      duration=s["duration_seconds"],width=W,height=H)
    cfg=types.GenerateContentConfig(temperature=.3,max_output_tokens=14000)
    raw=generate_text("Scene HTML",lambda:gemini().models.generate_content(model=GEMINI_MODEL,contents=p,config=cfg),p)
    original=extract_html(raw); final=original
    try:
        advice=nvidia_review(s,original)
        if advice.strip():
            discussion=f"""You are Gemini, lead author. Discuss NVIDIA's advisory review in ENGLISH. Assess each suggestion independently: accept technically valid/useful suggestions, reject incorrect or unnecessary ones with reasons. Then return ONLY the complete revised HTML document starting <!DOCTYPE html>. Preserve the story and offline-only constraints; do not render any text or subtitles inside the scene. NVIDIA suggestions:\n{advice}\nYour original code:\n{original}"""
            revised=retry("Gemini evaluates NVIDIA suggestions",gemini().models.generate_content,model=GEMINI_MODEL,
              contents=discussion,config=types.GenerateContentConfig(temperature=.2,max_output_tokens=16000))
            final=extract_html(revised.text or "")
    except Exception as e:
        log.warning("Optional NVIDIA/Gemini discussion failed for scene %s; continuing with Gemini's original code: %s",s["scene"],e)
    out=HTML/f"scene_{s['scene']}.html"; out.write_text(final,encoding="utf-8"); return out

def scene_image_prompt(s:dict[str,Any])->str:
    mood=s.get("mood","bright_day")
    light=("golden sunlight, clear sky blue #87CEEB, warm sunlit village and fields, bright cheerful colors, never dark or black"
      if mood in ("bright_day","happy_ending") else
      "soft magical glow, rich luminous colors, readable subjects and gentle atmospheric lighting" if mood=="magical_glow" else
      "cinematic suspense in a forest, visible subjects, controlled shadows, detailed blue-green atmosphere")
    return ("Create one premium, highly detailed 3D animated storybook film frame, expressive believable characters, "
      "cinematic composition, physically rich materials, beautiful depth, carefully lit environment. "
      "Do not add text, captions, logos or watermarks. Maintain the exact character designs below in every scene.\n"
      "CHARACTER BIBLE (verbatim lock):\n"+s["character_bible"]+
      "\nSCENE VISUAL:\n"+s["visual"]+"\nMOOD: "+mood+". LIGHTING: "+light+
      f"\nVertical/horizontal film frame {W}x{H}, full-bleed composition.")

def generate_scene_image(s:dict[str,Any])->Path|None:
    out=IMAGES/f"scene_{s['scene']}.png"
    if out.exists() and out.stat().st_size>2048: return out
    description=scene_image_prompt(s)
    nkey=os.getenv("NVIDIA_API_KEY")
    if nkey:
        try:
            def request_nvidia():
                response=requests.post("https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.1-schnell",
                  headers={"Authorization":f"Bearer {nkey}","Accept":"application/json","Content-Type":"application/json"},
                  json={"prompt":description,"steps":4,"seed":int(s["scene"])},timeout=180)
                response.raise_for_status()
                return response.json()
            payload=retry(f"NVIDIA image scene {s['scene']}",request_nvidia)
            encoded=(payload.get("data") or [{}])[0].get("b64_json") or (payload.get("artifacts") or [{}])[0].get("base64")
            if encoded:
                out.write_bytes(base64.b64decode(encoded)); Image.open(out).verify()
                log.info("NVIDIA cinematic image generated for scene %s",s["scene"]); return out
            raise RuntimeError("NVIDIA image response did not contain base64 image data")
        except Exception as e: log.warning("NVIDIA image unavailable for scene %s; trying Gemini: %s",s["scene"],e)
    try:
        client=gemini()
        def request_gemini():
            return client.models.generate_content(model=os.getenv("GEMINI_IMAGE_MODEL","gemini-2.5-flash-image"),
              contents=description,config=types.GenerateContentConfig(response_modalities=["TEXT","IMAGE"]))
        response=retry(f"Gemini image scene {s['scene']}",request_gemini)
        for candidate in (response.candidates or []):
            for part in (candidate.content.parts or []):
                if getattr(part,"inline_data",None) and part.inline_data.data:
                    out.write_bytes(part.inline_data.data); Image.open(out).verify()
                    log.info("Gemini cinematic image generated for scene %s",s["scene"]); return out
        raise RuntimeError("Gemini image response contained no image")
    except Exception as e:
        log.warning("Image APIs unavailable for scene %s; using AI HTML/Canvas fallback: %s",s["scene"],e)
        return None

def cinematic_html(s:dict[str,Any],image_path:Path)->str:
    encoded=base64.b64encode(image_path.read_bytes()).decode("ascii")
    mood=s.get("mood","bright_day")
    particles=70 if mood in ("magical_glow","happy_ending") else 42
    duration_ms=int(float(s["duration_seconds"])*1000)
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    *{{box-sizing:border-box}}html,body{{margin:0;width:100%;height:100%;overflow:hidden;background:#172b3a}}
    canvas{{width:100vw;height:100vh;display:block}}
    </style></head><body><canvas id="film"></canvas><script>
    const c=document.getElementById('film'),x=c.getContext('2d'),im=new Image();
    const src='data:image/png;base64,{encoded}'; let start=performance.now(),dust=[];
    function resize(){{c.width={W};c.height={H};}}
    window.addEventListener('resize',resize);resize();
    for(let i=0;i<{particles};i++)dust.push({{x:Math.random()*c.width,y:Math.random()*c.height,r:1+Math.random()*3,v:.15+Math.random()*.55,a:.15+Math.random()*.5}});
    im.onload=()=>requestAnimationFrame(draw);im.src=src;
    function draw(now){{const t=Math.min(1,(now-start)/{max(1,duration_ms)});
      x.clearRect(0,0,c.width,c.height);const z=1+.12*t,sw=c.width/z,sh=c.height/z;
      const ox=(c.width-sw)*(.5+.12*Math.sin(t*2)),oy=(c.height-sh)*(.5+.08*Math.cos(t*1.5));
      x.drawImage(im,ox,oy,sw,sh);
      // Soft animated golden sunbeams, layered over the generated artwork.
      x.save();x.globalCompositeOperation='screen';
      for(let i=0;i<6;i++){{
        const bx=c.width*(.18+i*.13), drift=Math.sin(t*2+i)*c.width*.025;
        const beam=x.createLinearGradient(bx+drift,0,bx+drift+c.width*.10,c.height*.78);
        beam.addColorStop(0,'rgba(255,236,174,.12)');beam.addColorStop(1,'rgba(255,236,174,0)');
        x.fillStyle=beam;x.beginPath();x.moveTo(bx+drift,0);x.lineTo(bx+drift+c.width*.10,0);
        x.lineTo(bx+drift+c.width*.42,c.height*.78);x.lineTo(bx+drift+c.width*.30,c.height*.78);x.closePath();x.fill();
      }}x.restore();
      const g=x.createRadialGradient(c.width*.5,c.height*.42,c.width*.12,c.width*.5,c.height*.5,c.width*.8);
      g.addColorStop(0,'rgba(255,226,150,0)');g.addColorStop(1,'rgba(8,15,28,.24)');x.fillStyle=g;x.fillRect(0,0,c.width,c.height);
      dust.forEach(p=>{{p.y-=p.v;if(p.y<0)p.y=c.height;x.beginPath();x.arc(p.x,p.y,p.r,0,Math.PI*2);x.fillStyle='rgba(255,215,0,'+p.a+')';x.fill();}});
      requestAnimationFrame(draw);}}
    </script></body></html>"""

def safe_fallback_html(s:dict[str,Any])->str:
    bg="#87CEEB" if s.get("mood") in ("bright_day","happy_ending") else "#31536b"
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    html,body{{margin:0;width:100%;height:100%;overflow:hidden;background:{bg}}}canvas{{width:100%;height:100%}}
    </style></head><body><canvas id="c"></canvas><script>
    const c=document.getElementById('c'),x=c.getContext('2d');c.width={W};c.height={H};
    let t=0;function draw(){{t+=.01;x.clearRect(0,0,c.width,c.height);
    const g=x.createLinearGradient(0,0,0,c.height);g.addColorStop(0,'{bg}');g.addColorStop(1,'#e9bd78');x.fillStyle=g;x.fillRect(0,0,c.width,c.height);
    x.fillStyle='#f8d36b';x.beginPath();x.arc(c.width*.78,c.height*.18,90,0,7);x.fill();
    x.fillStyle='#6ca66a';x.fillRect(0,c.height*.67,c.width,c.height*.33);
    x.fillStyle='#8d5634';x.fillRect(c.width*.35,c.height*.38,c.width*.3,c.height*.34);
    x.fillStyle='#d7a24b';x.beginPath();x.moveTo(c.width*.3,c.height*.4);x.lineTo(c.width*.5,c.height*.22);x.lineTo(c.width*.7,c.height*.4);x.fill();
    x.fillStyle='#f2c28e';x.beginPath();x.arc(c.width*.5,c.height*.48,48,0,7);x.fill();
    x.fillStyle='#222';x.fillRect(c.width*.46,c.height*.47,8,8);x.fillRect(c.width*.54,c.height*.47,8,8);
    requestAnimationFrame(draw)}}draw();</script></body></html>"""

def render_silent(s:dict[str,Any])->Path:
    idx=s["scene"]; folder=REC/f"scene_{idx}"; folder.mkdir(parents=True,exist_ok=True)
    webm=folder/f"scene_{idx}.webm"
    image_path=generate_scene_image(s)
    if image_path:
        html_path=HTML/f"scene_{idx}.html"; html_path.write_text(cinematic_html(s,image_path),encoding="utf-8")
    else:
        html_path=make_html(s)
    async def capture():
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
            context=await browser.new_context(viewport={"width":W,"height":H},device_scale_factor=1,
              record_video_dir=str(folder),record_video_size={"width":W,"height":H})
            page=await context.new_page(); errors=[]
            page.on("pageerror",lambda exc:errors.append(str(exc)))
            await page.goto(html_path.resolve().as_uri(),wait_until="load",timeout=60000)
            await page.wait_for_timeout(1000)
            shot=folder/"validation.png"; await page.screenshot(path=str(shot))
            pixels=np.asarray(Image.open(shot).convert("RGB"))
            if errors or float(pixels.std())<8.0:
                log.warning("Scene %s failed Playwright visual guard (JS errors=%s, std=%.2f); loading safe fallback",
                            idx,len(errors),float(pixels.std()))
                await page.set_content(safe_fallback_html(s),wait_until="load")
            await page.wait_for_timeout(max(0,int(s["duration_seconds"]*1000)-1000))
            video=page.video; await context.close(); await browser.close()
            if video is None: raise RuntimeError("Playwright recording missing")
            recorded=Path(await video.path())
            if recorded.resolve()!=webm.resolve(): shutil.move(str(recorded),str(webm))
    asyncio.run(capture())
    out=CLIPS/f"silent_{idx}.mp4"
    run(["ffmpeg","-y","-i",str(webm),"-vf",f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,fps=30,minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir,format=yuv420p",
      "-an","-r","60","-c:v","libx264","-preset","fast","-pix_fmt","yuv420p",str(out)],300)
    return out

def media_duration(path:Path)->float:
    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)],
      check=True,capture_output=True,text=True)
    return float(probe.stdout.strip())

def concat_video(scenes:list[dict[str,Any]],prefix:str,out:Path):
    clips=[CLIPS/f"{prefix}_{s['scene']}.mp4" for s in scenes]
    if not clips: raise ValueError("No scene clips to join")
    if len(clips)==1:
        shutil.copy2(clips[0],out); return
    durations=[media_duration(x) for x in clips]
    cmd=["ffmpeg","-y"]
    for clip in clips: cmd.extend(["-i",str(clip)])
    filters=[]
    vprev="0:v"
    aprev="0:a"
    for i in range(1,len(clips)):
        offset=sum(durations[:i])-.4*i
        vout=f"v{i}"
        filters.append(f"[{vprev}][{i}:v]xfade=transition=fade:duration=0.4:offset={max(0,offset):.3f}[{vout}]")
        vprev=vout
        if prefix=="final":
            aout=f"a{i}"
            filters.append(f"[{aprev}][{i}:a]acrossfade=d=0.4:c1=tri:c2=tri[{aout}]")
            aprev=aout
    graph=";".join(filters)
    cmd.extend(["-filter_complex",graph,"-map",f"[{vprev}]"])
    if prefix=="final": cmd.extend(["-map",f"[{aprev}]","-c:a","aac","-b:a","192k"])
    else: cmd.append("-an")
    cmd.extend(["-c:v","libx264","-preset","fast","-pix_fmt","yuv420p","-movflags","+faststart",str(out)])
    run(cmd,timeout=1800)

def translate(scenes:list[dict[str,Any]]):
    schema=types.Schema(type=types.Type.ARRAY,items=types.Schema(type=types.Type.OBJECT,
      properties={"scene":types.Schema(type=types.Type.INTEGER),"narration_hi":types.Schema(type=types.Type.STRING)},
      required=["scene","narration_hi"]))
    source=[{"scene":s["scene"],"narration_en":s["narration_en"]} for s in scenes]
    p=prompt("translate_hi.md").format(story_json=json.dumps(source,ensure_ascii=False))
    cfg=types.GenerateContentConfig(response_mime_type="application/json",response_schema=schema,temperature=.2,max_output_tokens=10000)
    raw=generate_text("Final Hindi translation",lambda:gemini().models.generate_content(model=GEMINI_MODEL,contents=p,config=cfg),p)
    data=parse_json_response(raw); mapping={int(x["scene"]):str(x["narration_hi"]).strip() for x in data}
    if set(mapping)!={s["scene"] for s in scenes}: raise ValueError("Hindi translation scene mapping incomplete")
    for s in scenes: s["narration_hi"]=mapping[s["scene"]]
    (BUILD/"story_final_hindi.json").write_text(json.dumps(scenes,ensure_ascii=False,indent=2),encoding="utf-8")

async def tts(text:str,path:Path)->tuple[float,list[dict[str,Any]]]:
    voices=list(dict.fromkeys([VOICE,"hi-IN-SwaraNeural" if VOICE!="hi-IN-SwaraNeural" else "hi-IN-MadhurNeural"]))
    last=None
    for voice in voices:
        for attempt in range(4):
            try:
                if path.exists(): path.unlink()
                communicate=edge_tts.Communicate(text,voice,boundary="WordBoundary")
                boundaries=[]
                with path.open("wb") as audio_file:
                    async for chunk in communicate.stream():
                        if chunk.get("type")=="audio":
                            audio_file.write(chunk.get("data",b""))
                        elif chunk.get("type")=="WordBoundary":
                            boundaries.append({"text":str(chunk.get("text","")),
                              "start":float(chunk.get("offset",0))/10_000_000,
                              "duration":float(chunk.get("duration",0))/10_000_000})
                if not path.exists() or path.stat().st_size<1024: raise RuntimeError("Empty TTS audio")
                audio_len=MP3(str(path)).info.length
                if not boundaries:
                    words=re.findall(r"\S+",text)
                    step=audio_len/max(1,len(words))
                    boundaries=[{"text":word,"start":i*step,"duration":step} for i,word in enumerate(words)]
                return audio_len,boundaries
            except Exception as e:
                last=e
                if path.exists(): path.unlink()
                if attempt<3: await asyncio.sleep(10)
    raise RuntimeError(f"Hindi TTS failed: {last}") from last

def create_bgm(duration:float)->Path:
    path=AUDIO/"bgm.wav"; rate=44100
    count=max(rate,int(rate*duration)); t=np.arange(count,dtype=np.float64)/rate
    # Gentle tanpura-like drone with a flute-like upper harmonic and slow breathing envelope.
    pad=(0.34*np.sin(2*np.pi*110*t)+0.22*np.sin(2*np.pi*164.81*t)+
         0.12*np.sin(2*np.pi*220*t)+0.055*np.sin(2*np.pi*(440+1.2*np.sin(2*np.pi*.12*t))*t))
    swell=.72+.28*np.sin(2*np.pi*.035*t)**2
    fade=np.minimum(1,np.minimum(t/2,(duration-t)/2)).clip(0,1)
    signal=np.clip(pad*swell*fade*.20,-1,1)
    stereo=np.column_stack((signal,signal*.985))
    pcm=(stereo*32767).astype(np.int16)
    with wave.open(str(path),"wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(rate); wf.writeframes(pcm.tobytes())
    return path

def add_hindi_subtitles(html:str,words:list[dict[str,Any]])->str:
    safe=json.dumps(words,ensure_ascii=False).replace("</","<\\/")
    overlay=f"""
    <style>
    #subtitle-box{{position:fixed;bottom:7%;left:7%;width:86%;box-sizing:border-box;
      background:rgba(0,0,0,.78);backdrop-filter:blur(6px);padding:24px 30px;
      border-radius:22px;border:2px solid rgba(255,215,0,.35);color:#fff;
      font-family:'Noto Sans Devanagari',sans-serif;font-size:42px;font-weight:700;
      line-height:1.45;text-align:center;white-space:normal;word-wrap:break-word;
      overflow-wrap:break-word;z-index:9999;}}
    #subtitle-box .word{{display:inline-block;margin:0 .12em;transition:color .08s,transform .08s;}}
    #subtitle-box .word.active{{color:#FFD700;transform:scale(1.06);text-shadow:0 0 12px rgba(255,215,0,.5);}}
    @media(max-width:700px){{#subtitle-box{{font-size:clamp(24px,4vw,42px);padding:16px 18px;}}}}
    </style>
    <div id="subtitle-box"></div>
    <script>
    (()=>{{const data={safe};const box=document.getElementById('subtitle-box');
      box.innerHTML=data.map((w,i)=>'<span class="word" data-i="'+i+'">'+
        String(w.text).replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]))+'</span>').join(' ');
      const spans=[...box.querySelectorAll('.word')],begin=performance.now();
      function tick(){{const now=(performance.now()-begin)/1000;let active=-1;
        data.forEach((w,i)=>{{if(now>=w.start && now<=w.start+Math.max(w.duration,.08))active=i;}});
        spans.forEach((el,i)=>el.classList.toggle('active',i===active));requestAnimationFrame(tick);}}
      tick();}})();
    </script>
    """
    if "</body>" in html.lower():
        pos=html.lower().rfind("</body>")
        return html[:pos]+overlay+html[pos:]
    return html+overlay

async def render_hindi_scene(html_path:Path,s:dict[str,Any],words:list[dict[str,Any]],duration:float)->Path:
    folder=REC/f"hindi_{s['scene']}"; folder.mkdir(parents=True,exist_ok=True)
    webm=folder/f"hindi_{s['scene']}.webm"
    source=html_path.read_text(encoding="utf-8")
    rendered=add_hindi_subtitles(source,words)
    final_html=HTML/f"hindi_scene_{s['scene']}.html"
    final_html.write_text(rendered,encoding="utf-8")
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        context=await browser.new_context(viewport={"width":W,"height":H},device_scale_factor=1,
          record_video_dir=str(folder),record_video_size={"width":W,"height":H})
        page=await context.new_page(); errors=[]
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        await page.goto(final_html.resolve().as_uri(),wait_until="load",timeout=60000)
        await page.wait_for_timeout(1000)
        shot=folder/"validation.png"; await page.screenshot(path=str(shot))
        pixels=np.asarray(Image.open(shot).convert("RGB"))
        if errors or float(pixels.std())<8.0:
            log.warning("Hindi scene %s failed visual guard; using safe fallback",s["scene"])
            safe=add_hindi_subtitles(safe_fallback_html(s),words)
            await page.set_content(safe,wait_until="load")
        await page.wait_for_timeout(max(0,int(duration*1000)-1000))
        video=page.video; await context.close(); await browser.close()
        if video is None: raise RuntimeError("Hindi Playwright recording missing")
        recorded=Path(await video.path())
        if recorded.resolve()!=webm.resolve(): shutil.move(str(recorded),str(webm))
    return webm

def final_hindi_video(scenes:list[dict[str,Any]]):
    # Hindi translation/TTS/subtitles are applied only after silent English video assembly.
    bgm=create_bgm(180)
    for s in scenes:
        audio=AUDIO/f"scene_{s['scene']}.mp3"
        audio_len,words=asyncio.run(tts(s["narration_hi"],audio))
        silent=CLIPS/f"silent_{s['scene']}.mp4"
        video_len=media_duration(silent)
        duration=max(video_len,audio_len+.35)
        base_html=HTML/f"scene_{s['scene']}.html"
        webm=asyncio.run(render_hindi_scene(base_html,s,words,duration))
        rendered_len=media_duration(webm)
        out=CLIPS/f"final_{s['scene']}.mp4"
        run(["ffmpeg","-y","-i",str(webm),"-i",str(audio),"-stream_loop","-1","-i",str(bgm),
          "-filter_complex","[2:a]volume=0.07943[bg];[1:a][bg]amix=inputs=2:duration=first:dropout_transition=2[a]",
          "-map","0:v","-map","[a]","-vf",
          f"tpad=stop_mode=clone:stop_duration={max(0,duration-rendered_len):.3f},fps=30,minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir,format=yuv420p",
          "-t",f"{duration:.3f}","-c:v","libx264","-preset","fast","-pix_fmt","yuv420p",
          "-c:a","aac","-b:a","192k",str(out)],600)
        log.info("Scene %s Hindi voice %.2fs, word highlights %s, final duration %.2fs",
                 s["scene"],audio_len,len(words),duration)
    concat_video(scenes,"final",ROOT/"final_video.mp4")


def main():
    setup()
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"): raise RuntimeError("ffmpeg and ffprobe are required")
    scenes=make_story()
    with ThreadPoolExecutor(max_workers=2) as pool:
        for done, _ in enumerate(pool.map(render_silent,scenes),1):
            log.info("Silent English scene %s/%s rendered",done,len(scenes))
    concat_video(scenes,"silent",ROOT/"english_silent_video.mp4")
    log.info("Complete silent English video assembled. Starting final Hindi translation and voice stage.")
    translate(scenes)
    final_hindi_video(scenes)

if __name__=="__main__": main()
