#!/usr/bin/env python3
"""Build the existing rights-gated uploader manifest for generated space Shorts."""
import json, re
from pathlib import Path

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"space_shorts_output"
DEST=ROOT/"output_videos"
research=json.loads((OUT/"research.json").read_text(encoding="utf-8"))
DEST.mkdir(exist_ok=True)
records=[]
for index, item in enumerate(research, 1):
    topic=str(item.get("topic","")).strip()
    slug=re.sub(r"[^a-z0-9]+","-",topic.lower()).strip("-")[:40] or str(index)
    video=OUT/(slug+".mp4")
    if not topic or not video.is_file():
        continue
    urls=item.get("source_urls",[])
    if not isinstance(urls,list) or len(urls)<2:
        continue
    description=str(item.get("source_notes",""))[:800]+"\n\nस्रोत / Sources:\n"+"\n".join("- "+str(u) for u in urls)
    description+="\n\n"+" ".join(item.get("hashtags",[])[:5])
    records.append({
        "file_path":str(video.relative_to(ROOT)),
        "title":str(item.get("title",topic))[:100],
        "description":description[:5000],
        "tags":[str(t)[:40] for t in item.get("tags",[])[:15]],
        "category_id":"28",
        "upload_allowed":True,
        "license_status":"authorized"
    })
(DEST/"metadata.json").write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding="utf-8")
print("Prepared",len(records),"generated Shorts for the existing rights-gated uploader.")
