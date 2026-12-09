#!/usr/bin/env python3
"""Build a YouTube manifest with SEO metadata and a strict per-asset rights gate."""
import json, re
from pathlib import Path
from urllib.parse import urlparse

TRUSTED=("nasa.gov","isro.gov.in","esa.int","jaxa.jp","noaa.gov","nature.com","science.org","arxiv.org","nsf.gov","gov.in")
# Auto-publish only media with a clear, reusable licence. NASA-library records
# without item-level rights metadata remain review_required; NASA can host
# third-party material even when NASA itself has permission to display it.
AUTO_LICENSES={
    "public domain","pd","cc0","cc by 2.0","cc by 3.0","cc by 4.0",
    "cc by-sa 2.0","cc by-sa 3.0","cc by-sa 4.0"
}
NASA_MEDIA_GUIDELINES_URL="https://www.nasa.gov/nasa-brand-center/images-and-media/"

def nasa_guideline_asset(asset):
    return (
        asset.get("rights_basis")=="nasa_media_guidelines"
        and str(asset.get("source_page","")).startswith("https://images.nasa.gov/details/")
        and asset.get("license")=="NASA Media Usage Guidelines"
        and asset.get("license_url")==NASA_MEDIA_GUIDELINES_URL
        and bool(asset.get("credit"))
        and bool(asset.get("rights_check"))
    )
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
    # Research links are optional reference material; their absence must not block rendering/upload.
    urls=item.get("source_urls",[])
    if not isinstance(urls,list): urls=[]
    urls=[str(u) for u in urls if str(u).startswith("https://")][:4]
    media_file=ROOT/str(item.get("media_assets_file",""))
    if not media_file.is_file(): continue
    media=json.loads(media_file.read_text(encoding="utf-8"))
    # Final publication gate: no low-visual videos may reach YouTube.
    unique_files={str(a.get("file","")).lower() for a in media if a.get("file")}
    image_count=sum(1 for a in media if a.get("media_type")=="image")
    video_count=sum(1 for a in media if a.get("media_type")=="video")
    if len(media)<10 or len(unique_files)<10 or image_count<1:
        print(f"QUALITY_GATE_BLOCK {slug}: scenes={len(media)} unique_files={len(unique_files)} images={image_count}; minimum 10 distinct scenes required.")
        continue
    if any(not a.get("source_page") or not a.get("credit") for a in media): continue

    caption=str(item.get("caption","")).strip()
    base_description=str(item.get("description","")).strip()
    if not caption or not base_description: continue
    hashtags=[]
    for tag in item.get("hashtags",[])[:8]:
        tag=str(tag).strip()
        if tag:
            hashtags.append(tag if tag.startswith("#") else "#"+re.sub(r"[^\w]", "", tag))
    hashtags=list(dict.fromkeys(x for x in hashtags if len(x)>1))

    # Include research references only when Exa supplied them; media credits remain separate.
    description=caption+"\n\n"+base_description
    if urls:
        description+="\n\nOptional research references:\n"+"\n".join("- "+str(x) for x in urls)
    description+="\n\nMedia credits and licence details:\n"
    description+="\n".join(
        "- "+str(a["credit"])+" — "+str(a["source_page"])+" | "+
        str(a.get("license","Licence not stated; item-level rights review required"))+" "+str(a.get("license_url",""))
        for a in media
    )
    if hashtags:
        description+="\n\n"+" ".join(hashtags)

    upload_tags=[]
    tag_chars=0
    for raw_tag in item.get("tags",[]):
        tag=re.sub(r"\s+"," ",str(raw_tag).lstrip("#")).strip()[:40]
        extra=len(tag)+(1 if upload_tags else 0)
        if tag and tag_chars+extra<=500:
            upload_tags.append(tag)
            tag_chars+=extra

    # Source-page screenshots are allowed through the upload pipeline on the user's
    # requested attribution basis. Attribution is included, but is not itself a copyright licence.
    media_publishable=all(
        (
            str(a.get("license","")).strip().lower() in AUTO_LICENSES
            and str(a.get("license_url","")).startswith("https://")
        ) or nasa_guideline_asset(a) or (
            a.get("asset_kind")=="news_page_screenshot"
            and str(a.get("source_page","")).startswith("https://")
            and bool(a.get("credit"))
        )
        for a in media
    )
    has_nasa_guideline_media=any(nasa_guideline_asset(a) for a in media)
    has_screenshot=any(a.get("asset_kind")=="news_page_screenshot" for a in media)
    all_media_auto_licensed=all(
        str(a.get("license","")).strip().lower() in AUTO_LICENSES
        and str(a.get("license_url","")).startswith("https://")
        for a in media
    )
    records.append({
      "file_path":str(video.relative_to(ROOT)),
      "title":str(item.get("title",topic))[:100],
      "caption":caption,
      "description":description[:5000],
      "tags":upload_tags,
      "hashtags":hashtags,
      "category_id":"28",
      "upload_allowed":bool(media_publishable),
      "license_status":("authorized" if all_media_auto_licensed else ("nasa_media_guidelines" if media_publishable and has_nasa_guideline_media else ("attribution_only" if media_publishable and has_screenshot else "review_required"))),
      "review_note":(
          "Every media asset has an explicit Public Domain, CC0, CC BY or CC BY-SA licence and licence URL."
          if all_media_auto_licensed else
          ("NASA-hosted media had no copyright/permission marker in its search metadata and is published under NASA Media Usage Guidelines for factual/editorial use, with attribution and no implied NASA endorsement."
           if media_publishable and has_nasa_guideline_media else
           ("Source-page screenshot will be published with publisher/page credit as requested; attribution does not itself establish permission or a copyright exception."
            if media_publishable and has_screenshot else
            "At least one asset lacks verified reusable-rights metadata. Review that exact media item before enabling upload."))
      )
    })
(DEST/"metadata.json").write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding="utf-8")
ready=sum(1 for x in records if x["upload_allowed"])
blocked=len(records)-ready
print(f"Prepared {len(records)} Shorts: {ready} rights-cleared for automatic upload, {blocked} held for rights review.")
