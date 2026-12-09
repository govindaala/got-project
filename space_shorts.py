#!/usr/bin/env python3
"""Standalone space Shorts pipeline: Exa researches; Gemini writes and packages."""
import argparse, json, os, re, subprocess, urllib.request, urllib.error
from pathlib import Path
from google import genai
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"space_shorts_output"
HISTORY=ROOT/"space_shorts_history.json"
VOICE=Path("voices/hi_IN-pratham-medium.onnx")

def run(args, text=None):
    subprocess.run(args, input=text, text=True, check=True)

def exa_research(count):
    api_key=os.environ.get("EXA_API_KEY")
    if not api_key:
        raise RuntimeError("Missing EXA_API_KEY. Check YT_TOKEN_ID environment secret EXA_AI.")
    queries=[
      "Recent space science discoveries, astronomy research, NASA ISRO ESA missions and telescope findings",
      "Important upcoming or recently completed space missions, planetary science and astrophysics results"
    ]
    results=[]
    seen=set()
    for query in queries:
        payload={
          "query":query,
          "type":"auto",
          "numResults":max(10, count+5),
          "contents":{"text":{"maxCharacters":3500}}
        }
        request=urllib.request.Request(
          "https://api.exa.ai/search",
          data=json.dumps(payload).encode("utf-8"),
          headers={"x-api-key":api_key,"Content-Type":"application/json"},
          method="POST")
        try:
            with urllib.request.urlopen(request,timeout=45) as response:
                data=json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail=exc.read().decode("utf-8","replace")[:1000]
            raise RuntimeError(f"Exa Search API returned HTTP {exc.code}: {detail}") from exc
        for item in data.get("results",[]):
            url=str(item.get("url","")).strip()
            if not url.startswith("https://") or url in seen:
                continue
            seen.add(url)
            results.append({
              "title":item.get("title",""),
              "url":url,
              "published_date":item.get("publishedDate"),
              "text":(item.get("text") or "")[:3500]
            })
    if len(results)<4:
        raise RuntimeError(f"Exa returned only {len(results)} usable source pages; refusing to invent research.")
    return results

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--count", type=int, choices=[10,12,15], default=10)
    parser.add_argument("--model", default=os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"))
    args=parser.parse_args()

    sources=exa_research(args.count)
    client=genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    try:
        used={x.lower() for x in json.loads(HISTORY.read_text()).get("used_topics",[])}
    except Exception:
        used=set()

    prompt=(
      "You are the Hindi science editor for factual YouTube Shorts. Exa has already performed web research. "
      "Use ONLY the supplied source records; do not claim live browsing and do not invent facts, dates, URLs, quotes or statistics. "
      "Return a JSON array of exactly "+str(args.count)+" distinct story ideas, exclusively about space, ISRO, NASA, astronomy, planetary science, telescopes or space-related scientific research. "
      "Each item must contain: topic; title (catchy factual Hindi, <=70 characters); narration (85-115 Hindi words); caption (short Hindi on-screen text); "
      "description (complete Hindi YouTube description); tags (array of search tags); hashtags (array); source_urls (at least two exact URLs copied from supplied source records); "
      "source_notes (briefly explain which supplied source supports the story). "
      "Do not repeat these previously used topics: "+json.dumps(sorted(used)[-150:],ensure_ascii=False)+". "
      "If the sources do not support 10-15 distinct stories, return only the supported stories rather than fabricate. Return JSON only.\n\n"
      "EXA SOURCE RECORDS:\n"+json.dumps(sources,ensure_ascii=False)
    )
    result=client.models.generate_content(
      model=args.model, contents=prompt,
      config={"response_mime_type":"application/json"})
    items=json.loads((result.text or "").strip())
    if not isinstance(items,list):
        raise RuntimeError("Gemini response was not a JSON array.")
    allowed={s["url"] for s in sources}
    cleaned=[]
    for item in items:
        if not isinstance(item,dict):
            continue
        topic=str(item.get("topic","")).strip()
        if not topic or topic.lower() in used:
            continue
        urls=[]
        for url in item.get("source_urls",[]):
            if url in allowed and url not in urls:
                urls.append(url)
        if len(urls)<2:
            continue
        item["source_urls"]=urls[:4]
        cleaned.append(item)
    if not cleaned:
        raise RuntimeError("Gemini did not return any non-repeated stories supported by at least two exact Exa URLs.")
    OUT.mkdir(exist_ok=True)
    (OUT/"exa_sources.json").write_text(json.dumps(sources,ensure_ascii=False,indent=2),encoding="utf-8")
    (OUT/"research.json").write_text(json.dumps(cleaned,ensure_ascii=False,indent=2),encoding="utf-8")

    font_path="/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    if not Path(font_path).exists():
        font_path="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    font=ImageFont.truetype(font_path,58)
    for i,item in enumerate(cleaned[:args.count],1):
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
        jpg=folder/"visual.jpg"
        image.save(jpg)
        wav=folder/"voice.wav"
        run(["piper","--model",str(VOICE),"--output_file",str(wav)],item["narration"])
        probe=subprocess.check_output(
          ["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(wav)],
          text=True)
        seconds=float(probe.strip())+0.5
        mp4=OUT/(name+".mp4")
        run(["ffmpeg","-y","-loglevel","error","-loop","1","-i",str(jpg),"-i",str(wav),
          "-vf","scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,format=yuv420p",
          "-t",str(seconds),"-c:v","libx264","-preset","veryfast","-c:a","aac","-shortest",str(mp4)])
        print("VIDEO_READY",mp4)
        used.add(str(item.get("topic","")).strip().lower())
    HISTORY.write_text(json.dumps({"used_topics":sorted(used)[-500:]},ensure_ascii=False,indent=2))
    print("RESEARCH_READY",len(cleaned),"stories; rendered",min(len(cleaned),args.count),"videos.")

if __name__=="__main__":
    main()
