#!/usr/bin/env python3
"""Build a review-gated manifest; research citations do not grant media reuse rights."""
import json, re
from pathlib import Path
from urllib.parse import urlparse

TRUSTED=("nasa.gov","isro.gov.in","esa.int","jaxa.jp","noaa.gov","nature.com","science.org","arxiv.org","nsf.gov","gov.in")
ROOT=Path(__file__).resolve().parent
OUT=ROOT/"space_shorts_output"
DEST=ROOT/"output_videos"
research=json.loads((OUT/"research.json").read_text(encoding="utf-8"))
DEST.mkdir(exist_ok=True)
records=[]
for index,item in enumerate(research,1):
    topic=str(item.get("topic","")).strip()
    slug=re.sub(r"[^a-z0-9]+","-",topic.lower()).strip("-")[:40] or str(index)
    video=OUT/(slug+".mp4")
    if not topic or not video.is_file(): continue
    urls=item.get("source_urls",[])
    if not isinstance(urls,list) or len(urls)<2: continue
    hosts=[(urlparse(str(u)).hostname or "").lower() for u in urls]
    if any(urlparse(str(u)).scheme!="https" or not any(h==d or h.endswith("."+d) for d in TRUSTED) for u,h in zip(urls,hosts)):
        continue
    media_file=ROOT/str(item.get("media_assets_file",""))
    if not media_file.is_file(): continue
    media=json.loads(media_file.read_text(encoding="utf-8"))
    if len(media)<1 or any(not a.get("source_page") or not a.get("credit") for a in media): continue
    description=str(item.get("description","")).strip()
    if not description: continue
    description=description[:3500]+"\n\nResearch sources:\n"+"\n".join("- "+str(x) for x in urls)
    description+="\n\nMedia credits and licenses (verify each asset's usage terms before publishing):\n"
    description+="\n".join("- "+str(a["credit"])+" — "+str(a["source_page"])+" | "+str(a.get("license","NASA usage guidelines"))+" "+str(a.get("license_url","")) for a in media)
    description+="\n\n"+" ".join(item.get("hashtags",[])[:5])
    records.append({
      "file_path":str(video.relative_to(ROOT)),
      "title":str(item.get("title",topic))[:100],
      "description":description[:5000],
      "tags":[str(t)[:40] for t in item.get("tags",[])[:15]],
      "category_id":"28",
      "upload_allowed":False,
      "license_status":"review_required",
      "review_note":"NASA library record must be checked for third-party copyright and applicable usage restrictions before manual authorization."
    })
(DEST/"metadata.json").write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding="utf-8")
print("Prepared",len(records),"Shorts for manual media-rights review. Upload is blocked until each asset is verified.")
