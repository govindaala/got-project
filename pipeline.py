#!/usr/bin/env python3
from __future__ import annotations
import asyncio, json, logging, os, re, shutil, subprocess, time
from pathlib import Path
from typing import Any
import edge_tts
from google import genai
from google.genai import types
from mutagen.mp3 import MP3
from openai import OpenAI
from playwright.async_api import async_playwright

ROOT=Path(__file__).resolve().parent
BUILD=ROOT/"build"; AUDIO=BUILD/"audio"; HTML=BUILD/"html"; CLIPS=BUILD/"clips"; REC=BUILD/"recordings"; PROMPTS=ROOT/"prompts"
GEMINI_MODEL=os.getenv("GEMINI_MODEL","gemini-3.5-flash-lite")
NVIDIA_MODEL=os.getenv("NVIDIA_MODEL","nvidia/nemotron-3.5-super-vl-120b-a12b")
VOICE=os.getenv("TTS_VOICE","hi-IN-MadhurNeural")
TOPIC=os.getenv("STORY_TOPIC","An honest farmer and a magical well")
duration_match=re.search(r"(\d+)\s*(?:minutes?|mins?|मिनट)",TOPIC,re.I)
MINUTES=max(1,min(10,int(duration_match.group(1) if duration_match else os.getenv("TARGET_MINUTES","5").strip().lstrip("\\"))))
ORIENTATION=os.getenv("VIDEO_ORIENTATION","vertical").lower()
W,H=(1080,1920) if ORIENTATION=="vertical" else (1920,1080)
COUNT=MINUTES*8
logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
log=logging.getLogger("got-story")

def run(cmd:list[str],timeout:int=900)->None: subprocess.run(cmd,check=True,timeout=timeout)
def prompt(name:str)->str: return (PROMPTS/name).read_text(encoding="utf-8")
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
    r=retry(label+" (NVIDIA fallback)",client.chat.completions.create,
      model=NVIDIA_MODEL,messages=[{"role":"user","content":prompt_text}],
      temperature=.25,max_tokens=14000,
      extra_body={"chat_template_kwargs":{"enable_thinking":False}})
    return r.choices[0].message.content or ""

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
    for p in (BUILD,AUDIO,HTML,CLIPS,REC): p.mkdir(parents=True,exist_ok=True)

def make_story()->list[dict[str,Any]]:
    client=gemini()
    schema=types.Schema(type=types.Type.ARRAY,items=types.Schema(type=types.Type.OBJECT,properties={
      "scene":types.Schema(type=types.Type.INTEGER),"narration":types.Schema(type=types.Type.STRING),
      "visual":types.Schema(type=types.Type.STRING),"duration_seconds":types.Schema(type=types.Type.NUMBER)},
      required=["scene","narration","visual","duration_seconds"]))
    p=prompt("story.md").format(topic=TOPIC,minutes=MINUTES,scene_count=COUNT)
    cfg=types.GenerateContentConfig(response_mime_type="application/json",response_schema=schema,temperature=.7,max_output_tokens=10000)
    raw=generate_text("Story + character plan",lambda:client.models.generate_content(model=GEMINI_MODEL,contents=p,config=cfg),p)
    data=json.loads(raw or "[]")
    if not isinstance(data,list) or len(data)!=COUNT: raise ValueError(f"Expected {COUNT} scenes")
    scenes=[{"scene":i,"narration_en":str(x["narration"]).strip(),"visual":str(x["visual"]).strip(),
      "duration_seconds":max(4,min(20,float(x["duration_seconds"])))} for i,x in enumerate(data,1)]
    (BUILD/"story_english.json").write_text(json.dumps(scenes,ensure_ascii=False,indent=2),encoding="utf-8")
    return scenes

def extract_html(raw:str)->str:
    doc=(raw or "").strip(); fence=chr(96)*3
    if doc.startswith(fence): doc=re.sub("^"+re.escape(fence)+r"(?:html)?\s*","",doc,flags=re.I)
    if doc.endswith(fence): doc=doc[:-3].rstrip()
    m=re.search(r"<!doctype\s+html",doc,re.I)
    if not m: raise ValueError("Gemini did not return a complete HTML document")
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
    client=gemini()
    p=prompt("scene_code.md").format(scene=s["scene"],visual=s["visual"],narration=s["narration_en"],
      duration=s["duration_seconds"],width=W,height=H)
    cfg=types.GenerateContentConfig(temperature=.3,max_output_tokens=14000)
    raw=generate_text("Scene HTML",lambda:client.models.generate_content(model=GEMINI_MODEL,contents=p,config=cfg),p)
    original=extract_html(raw); final=original
    try:
        advice=nvidia_review(s,original)
        if advice.strip():
            discussion=f"""You are Gemini, lead author. Discuss NVIDIA's advisory review in ENGLISH. Assess each suggestion independently: accept technically valid/useful suggestions, reject incorrect or unnecessary ones with reasons. Then return ONLY the complete revised HTML document starting <!DOCTYPE html>. Preserve the story, exact English subtitle, and offline-only constraints. NVIDIA suggestions:\n{advice}\nYour original code:\n{original}"""
            revised=retry("Gemini evaluates NVIDIA suggestions",client.models.generate_content,model=GEMINI_MODEL,
              contents=discussion,config=types.GenerateContentConfig(temperature=.2,max_output_tokens=16000))
            final=extract_html(revised.text or "")
    except Exception as e:
        log.warning("Optional NVIDIA/Gemini discussion failed for scene %s; continuing with Gemini's original code: %s",s["scene"],e)
    out=HTML/f"scene_{s['scene']}.html"; out.write_text(final,encoding="utf-8"); return out

def render_silent(s:dict[str,Any])->Path:
    idx=s["scene"]; html=make_html(s); folder=REC/f"scene_{idx}"; folder.mkdir(parents=True,exist_ok=True)
    webm=folder/f"scene_{idx}.webm"
    async def capture():
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
            context=await browser.new_context(viewport={"width":W,"height":H},device_scale_factor=1,
              record_video_dir=str(folder),record_video_size={"width":W,"height":H})
            page=await context.new_page(); await page.goto(html.resolve().as_uri(),wait_until="load",timeout=60000)
            await page.wait_for_timeout(int(s["duration_seconds"]*1000)); video=page.video
            await context.close(); await browser.close()
            if video is None: raise RuntimeError("Playwright recording missing")
            recorded=Path(await video.path())
            if recorded.resolve()!=webm.resolve(): shutil.move(str(recorded),str(webm))
    asyncio.run(capture())
    out=CLIPS/f"silent_{idx}.mp4"
    run(["ffmpeg","-y","-i",str(webm),"-vf",f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p",
      "-an","-r","30","-c:v","libx264","-preset","fast","-pix_fmt","yuv420p",str(out)],300)
    return out

def concat_video(scenes:list[dict[str,Any]],prefix:str,out:Path):
    listing=BUILD/f"{prefix}_concat.txt"
    with listing.open("w",encoding="utf-8") as f:
        for s in scenes:
            p=(CLIPS/f"{prefix}_{s['scene']}.mp4").resolve()
            f.write("file '"+str(p).replace("'","'\\''")+"'\n")
    run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(listing),"-c","copy","-movflags","+faststart",str(out)])

def translate(scenes:list[dict[str,Any]]):
    client=gemini()
    schema=types.Schema(type=types.Type.ARRAY,items=types.Schema(type=types.Type.OBJECT,
      properties={"scene":types.Schema(type=types.Type.INTEGER),"narration_hi":types.Schema(type=types.Type.STRING)},
      required=["scene","narration_hi"]))
    source=[{"scene":s["scene"],"narration_en":s["narration_en"]} for s in scenes]
    p=prompt("translate_hi.md").format(story_json=json.dumps(source,ensure_ascii=False))
    cfg=types.GenerateContentConfig(response_mime_type="application/json",response_schema=schema,temperature=.2,max_output_tokens=10000)
    raw=generate_text("Final Hindi translation",lambda:client.models.generate_content(model=GEMINI_MODEL,contents=p,config=cfg),p)
    data=json.loads(raw or "[]"); mapping={int(x["scene"]):str(x["narration_hi"]).strip() for x in data}
    if set(mapping)!={s["scene"] for s in scenes}: raise ValueError("Hindi translation scene mapping incomplete")
    for s in scenes: s["narration_hi"]=mapping[s["scene"]]
    (BUILD/"story_final_hindi.json").write_text(json.dumps(scenes,ensure_ascii=False,indent=2),encoding="utf-8")

async def tts(text:str,path:Path)->float:
    voices=list(dict.fromkeys([VOICE,"hi-IN-SwaraNeural" if VOICE!="hi-IN-SwaraNeural" else "hi-IN-MadhurNeural"]))
    last=None
    for voice in voices:
        for attempt in range(4):
            try:
                if path.exists(): path.unlink()
                await edge_tts.Communicate(text,voice).save(str(path))
                if not path.exists() or path.stat().st_size<1024: raise RuntimeError("Empty TTS audio")
                return MP3(str(path)).info.length
            except Exception as e:
                last=e
                if path.exists(): path.unlink()
                if attempt<3: await asyncio.sleep(3*2**attempt)
    raise RuntimeError(f"Hindi TTS failed: {last}") from last

def final_hindi_video(scenes:list[dict[str,Any]]):
    # This runs only after the complete silent English video has been assembled.
    for s in scenes:
        audio=AUDIO/f"scene_{s['scene']}.mp3"; audio_len=asyncio.run(tts(s["narration_hi"],audio))
        silent=CLIPS/f"silent_{s['scene']}.mp4"
        probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(silent)],
          check=True,capture_output=True,text=True)
        video_len=float(probe.stdout.strip()); duration=max(video_len,audio_len+.15)
        out=CLIPS/f"final_{s['scene']}.mp4"
        run(["ffmpeg","-y","-i",str(silent),"-i",str(audio),"-vf",
          f"tpad=stop_mode=clone:stop_duration={max(0,duration-video_len):.3f},fps=30,format=yuv420p",
          "-af","apad","-t",f"{duration:.3f}","-c:v","libx264","-preset","fast","-pix_fmt","yuv420p",
          "-c:a","aac","-b:a","192k",str(out)],300)
        log.info("Scene %s Hindi voice %.2fs; final duration %.2fs",s["scene"],audio_len,duration)
    concat_video(scenes,"final",ROOT/"final_video.mp4")

def main():
    setup()
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"): raise RuntimeError("ffmpeg and ffprobe are required")
    scenes=make_story()
    for s in scenes:
        render_silent(s); log.info("Silent English scene %s/%s rendered",s["scene"],len(scenes))
    concat_video(scenes,"silent",ROOT/"english_silent_video.mp4")
    log.info("Complete silent English video assembled. Starting final Hindi translation and voice stage.")
    translate(scenes)
    final_hindi_video(scenes)

if __name__=="__main__": main()
