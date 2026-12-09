#!/usr/bin/env python3
"""Standalone space Shorts pipeline; separate from all Live Relay files."""
import argparse, json, os, re, subprocess
from pathlib import Path
from google import genai
from google.genai import types
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"space_shorts_output"
HISTORY=ROOT/"space_shorts_history.json"
VOICE=Path("voices/hi_IN-pratham-medium.onnx")

def run(args, text=None):
    subprocess.run(args, input=text, text=True, check=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--count", type=int, choices=[10,12,15], default=10)
    parser.add_argument("--model", default=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"))
    args=parser.parse_args()
    client=genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    try: used={x.lower() for x in json.loads(HISTORY.read_text()).get("used_topics",[])}
    except Exception: used=set()
    prompt=("Use Google Search grounding. Return a JSON array of exactly "+str(args.count)+
      " distinct Hindi YouTube Shorts ideas only about space, ISRO, NASA, astronomy and related scientific research. "
      "Each object must have topic, title (Hindi catchy but factual, <=70 characters), narration (85-115 Hindi words), caption (Hindi on-screen caption), description (complete YouTube description in Hindi), tags (YouTube search tags), hashtags (relevant #hashtags), source_urls (at least two direct HTTPS links), "
      "source_notes (brief source context). You must write ALL metadata yourself: title, caption, description, tags and hashtags. Never leave these blank. Use confirmed facts, avoid speculation, prefer NASA/ISRO/ESA/science journals. "
      "Do not invent facts or links. Do not repeat these previously used topics: "+json.dumps(sorted(used)[-150:],ensure_ascii=False)+". Return JSON only.")
    result=client.models.generate_content(model=args.model, contents=prompt,
      config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())],
      response_mime_type="application/json"))
    items=json.loads((result.text or "").strip())
    items=[x for x in items if str(x.get("topic","")).strip().lower() not in used]
    OUT.mkdir(exist_ok=True)
    font_path="/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    if not Path(font_path).exists(): font_path="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    font=ImageFont.truetype(font_path,58)
    for i,item in enumerate(items[:args.count],1):
        if len(item.get("source_urls",[]))<2: continue
        name=re.sub(r"[^a-z0-9]+","-",item.get("topic","space").lower()).strip("-")[:40] or str(i)
        folder=OUT/name
        folder.mkdir(exist_ok=True)
        image=Image.new("RGB",(1080,1920),(5,10,35))
        draw=ImageDraw.Draw(image)
        import random
        rng=random.Random(name)
        for _ in range(180):
            x,y=rng.randrange(1080),rng.randrange(1920)
            draw.ellipse((x,y,x+3,y+3),fill=(210,220,255))
        draw.ellipse((290,400,790,900),fill=(55,125,205))
        draw.rounded_rectangle((60,1120,1020,1740),radius=35,fill=(0,0,0))
        y=1190
        for line in [item.get("title","")[:60],item.get("caption","")[:100]]:
            draw.text((90,y),line,font=font,fill="white")
            y+=170
        jpg=folder/"visual.jpg"; image.save(jpg)
        wav=folder/"voice.wav"
        run(["piper","--model",str(VOICE),"--output_file",str(wav)],item["narration"])
        probe=subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(wav)],text=True)
        seconds=float(probe.strip())+0.5
        mp4=OUT/(name+".mp4")
        run(["ffmpeg","-y","-loglevel","error","-loop","1","-i",str(jpg),"-i",str(wav),
          "-vf","scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,format=yuv420p",
          "-t",str(seconds),"-c:v","libx264","-preset","veryfast","-c:a","aac","-shortest",str(mp4)])
        print("VIDEO_READY",mp4)
        used.add(str(item.get("topic","")).strip().lower())
    HISTORY.write_text(json.dumps({"used_topics":sorted(used)[-500:]},ensure_ascii=False,indent=2))
    (OUT/"research.json").write_text(json.dumps(items,ensure_ascii=False,indent=2))
if __name__=="__main__": main()
