#!/usr/bin/env python3
from __future__ import annotations
import asyncio, concurrent.futures, json, logging, os, random, re, shutil, subprocess, time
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
    response=client.models.generate_content(model=GEMINI_MODEL,contents=prompt,config=types.GenerateContentConfig(response_mime_type="application/json",response_schema=schema,temperature=.8))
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

def make_html(s:dict[str,Any])->Path:
    out=HTML/f"scene_{s['scene']}.html"; key=os.getenv("NVIDIA_API_KEY")
    if not key:
        log.warning("No NVIDIA_API_KEY; fallback scene %s",s["scene"]);out.write_text(fallback(s),encoding="utf-8");return out
    client=OpenAI(api_key=key,base_url="https://integrate.api.nvidia.com/v1",timeout=150)
    prompt=f"""Return ONLY a complete offline HTML5 document starting <!DOCTYPE html>.
Create a polished animated story scene. Visual: {s['visual']}
Exact Hindi subtitle: {s['narration']}
Duration: {s['duration']} seconds. Viewport: {W}x{H}.
Use only inline HTML/CSS/JavaScript and canvas 2D. No external URL, image, font CDN, library, import, or network request. Layered gradient background, atmospheric particles/sunbeams, expressive vector characters/objects, continuous requestAnimationFrame camera pan/zoom. Keep character design consistent with description. Exact subtitle near bottom, readable rounded rgba(0,0,0,0.65) box, font-family 'Noto Sans Devanagari', sans-serif. Full viewport, no scrolling."""
    error=None
    for attempt in range(3):
        try:
            r=client.chat.completions.create(model=NVIDIA_MODEL,messages=[{"role":"user","content":prompt}],temperature=.65,max_tokens=6000,extra_body={"reasoning_effort":"low"})
            doc=(r.choices[0].message.content or "").strip()
            fence=chr(96)*3
            if doc.startswith(fence): doc=re.sub("^"+re.escape(fence)+r"(?:html)?\s*","",doc,flags=re.I)
            if doc.endswith(fence): doc=doc[:-3].rstrip()
            m=re.search(r"<!doctype\s+html",doc,re.I)
            if not m: raise ValueError("Response is not a full HTML document")
            doc=doc[m.start():]
            if re.search(r"""(?:src|href)\s*=\s*["']https?://|@import\s+url|https?://""",doc,re.I): raise ValueError("External URL found in HTML")
            out.write_text(doc,encoding="utf-8");return out
        except Exception as e:
            error=e;wait=min(20,2**attempt+random.random());log.warning("NIM scene %s attempt %s failed: %s",s["scene"],attempt+1,e)
            if attempt<2: time.sleep(wait)
    log.error("NIM failed; fallback scene %s: %s",s["scene"],error);out.write_text(fallback(s),encoding="utf-8");return out

def render(s:dict[str,Any])->Path:
    idx=s["scene"];html=make_html(s);tmp=BUILD/"recordings"/f"scene_{idx}";tmp.mkdir(parents=True,exist_ok=True)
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
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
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
