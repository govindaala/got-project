#!/usr/bin/env python3
"""Exa research + Gemini Hindi scripts + NASA real media Shorts pipeline."""
import argparse, json, os, re, subprocess, urllib.request, urllib.error
from pathlib import Path
from urllib.parse import urlencode, quote

from google import genai

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"space_shorts_output"
HISTORY=ROOT/"space_shorts_history.json"
VOICE=Path("voices/hi_IN-pratham-medium.onnx")
NASA_API="https://images-api.nasa.gov"

def run(args, text=None):
    subprocess.run(args, input=text, text=True, check=True)

def http_json(url, headers=None, timeout=45):
    req=urllib.request.Request(url, headers=headers or {"User-Agent":"GOT-SpaceShorts/1.0"})
    with urllib.request.urlopen(req,timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))

def exa_research(count):
    api_key=os.environ.get("EXA_API_KEY")
    if not api_key:
        raise RuntimeError("Missing EXA_API_KEY. Check YT_TOKEN_ID environment secret EXA_AI.")
    queries=[
      "Recent space science discoveries, astronomy research, NASA ISRO ESA missions and telescope findings",
      "Important upcoming or recently completed space missions, planetary science and astrophysics results",
      "Recent discoveries from James Webb Space Telescope, Hubble, Mars, Moon and solar science"
    ]
    results=[]
    seen=set()
    for query in queries:
        payload={"query":query,"type":"auto","numResults":max(12,count+8),
                 "contents":{"text":{"maxCharacters":3500}}}
        request=urllib.request.Request("https://api.exa.ai/search",data=json.dumps(payload).encode("utf-8"),
          headers={"x-api-key":api_key,"Content-Type":"application/json"},method="POST")
        try:
            with urllib.request.urlopen(request,timeout=45) as response:
                data=json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail=exc.read().decode("utf-8","replace")[:1000]
            raise RuntimeError(f"Exa Search API returned HTTP {exc.code}: {detail}") from exc
        for item in data.get("results",[]):
            url=str(item.get("url","")).strip()
            if not url.startswith("https://") or url in seen: continue
            seen.add(url)
            results.append({"title":item.get("title",""),"url":url,
              "published_date":item.get("publishedDate"),"text":(item.get("text") or "")[:3500]})
    if len(results)<4:
        raise RuntimeError(f"Exa returned only {len(results)} usable source pages; refusing to invent research.")
    return results

def nasa_search(query):
    # images.nasa.gov is public; no API key is required for this library endpoint.
    # The supported pagination parameter is page, not page_size.
    params={"q":query,"media_type":"image,video","page":1}
    try:
        data=http_json(NASA_API+"/search?"+urlencode(params))
    except urllib.error.HTTPError as exc:
        detail=exc.read().decode("utf-8","replace")[:800]
        raise RuntimeError(f"NASA Image Library search HTTP {exc.code}: {detail}") from exc
    return data.get("collection",{}).get("items",[])

def nasa_assets_for_story(item, story_dir):
    """Search several English phrases; download up to 7 relevant NASA library assets."""
    phrases=item.get("media_search_terms",[])
    if isinstance(phrases,str): phrases=[phrases]
    phrases=[str(x).strip() for x in phrases if str(x).strip()]
    # NASA's library search is primarily English; Hindi story titles often return no hits.
    for fallback in (item.get("topic",""), item.get("title","")):
        fallback=str(fallback).strip()
        if fallback and fallback not in phrases and fallback.isascii():
            phrases.append(fallback)
    if not phrases:
        phrases=["NASA space telescope", "space mission spacecraft"]
    candidates=[]; seen=set()
    for query in phrases[:5]:
        try:
            found=nasa_search(query)
            print("NASA_SEARCH",repr(query),"RESULTS",len(found))
            for entry in found:
                meta=(entry.get("data") or [{}])[0]
                nid=meta.get("nasa_id")
                if nid and nid not in seen:
                    seen.add(nid); candidates.append(entry)
        except Exception as exc:
            print("NASA_SEARCH_ERROR",repr(query),str(exc)[:250])
    print("NASA_TOTAL_CANDIDATES",len(candidates))
    assets=[]; seen=set()
    for entry in candidates:
        meta=(entry.get("data") or [{}])[0]
        nasa_id=meta.get("nasa_id")
        if not nasa_id or nasa_id in seen: continue
        seen.add(nasa_id)
        title=str(meta.get("title",""))
        description=str(meta.get("description",""))
        creator=str(meta.get("secondary_creator") or meta.get("photographer") or "NASA")
        # NASA library can contain third-party material. Exclude records explicitly marked with copyright.
        rights_text=(title+" "+description+" "+creator).lower()
        # Do not reject a NASA record merely because its descriptive text mentions copyright in general.
        # Exclude only explicit item-level restrictions.
        if re.search(r"all rights reserved|used with permission|copyrighted material|©\s*(?:19|20)\d{2}",rights_text):
            print("NASA_RIGHTS_SKIP",nasa_id)
            continue
        try:
            manifest=http_json(NASA_API+"/asset/"+quote(nasa_id,safe=""))
            files=manifest.get("collection",{}).get("items",[])
            media_type=(meta.get("media_type") or "").lower()
            choices=[]
            for f in files:
                href=f.get("href","")
                low=href.lower().split("?")[0]
                if not href.startswith("https://"): continue
                if media_type=="image" and low.endswith((".jpg",".jpeg",".png")):
                    choices.append(href)
                elif media_type=="video" and low.endswith(".mp4"):
                    choices.append(href)
            if not choices: continue
            # Prefer a moderate-size image/video file to avoid huge workflow downloads.
            chosen=choices[0]
            if media_type=="image":
                preferred=[u for u in choices if not re.search(r"thumb|small|medium",u.lower())]
                chosen=preferred[0] if preferred else choices[0]
            else:
                preferred=[u for u in choices if "1080" in u.lower() or "720" in u.lower()]
                chosen=preferred[0] if preferred else choices[-1]
            ext=".mp4" if media_type=="video" else (".png" if ".png" in chosen.lower() else ".jpg")
            target=story_dir/(f"nasa_{len(assets)+1}{ext}")
            req=urllib.request.Request(chosen,headers={"User-Agent":"GOT-SpaceShorts/1.0"})
            with urllib.request.urlopen(req,timeout=90) as response:
                blob=response.read(28*1024*1024+1)
            if len(blob)>28*1024*1024 or len(blob)<2048: continue
            target.write_bytes(blob)
            assets.append({
              "nasa_id":nasa_id,"title":title,"media_type":media_type,
              "file":target.name,"source_page":f"https://images.nasa.gov/details/{nasa_id}",
              "creator":creator,"credit":f"NASA / {creator}" if creator!="NASA" else "NASA",
              "rights_check":"NASA library record contained no explicit copyright restriction; verify item page before publication"
            })
            if len(assets)>=7: break
        except Exception as exc:
            print("NASA_ASSET_SKIP",nasa_id,str(exc)[:180])
            continue
    return assets


def commons_assets_for_story(item, story_dir, existing_count=0):
    """Fallback to Wikimedia Commons files with reuse-compatible per-file licenses."""
    terms=item.get("media_search_terms",[])
    if isinstance(terms,str): terms=[terms]
    queries=[str(x).strip() for x in terms if str(x).strip()]
    if not queries:
        queries=[str(item.get("topic","")),str(item.get("title",""))]
    allowed=re.compile(r"^(public domain|cc0|cc by(?:-sa)?(?: 2\.0| 3\.0| 4\.0)?)$",re.I)
    assets=[]
    for query in queries[:4]:
        params={"action":"query","generator":"search","gsrsearch":'filetype:bitmap "'+query+'"',
          "gsrnamespace":6,"gsrlimit":12,"prop":"imageinfo","iiprop":"url|extmetadata",
          "iiurlwidth":1800,"format":"json"}
        try:
            data=http_json("https://commons.wikimedia.org/w/api.php?"+urlencode(params),
              headers={"User-Agent":"GOT-SpaceShorts/1.0 (media attribution workflow)"})
        except Exception as exc:
            print("COMMONS_SEARCH_ERROR",repr(query),str(exc)[:180]); continue
        pages=(data.get("query") or {}).get("pages") or {}
        for page in pages.values():
            info=(page.get("imageinfo") or [{}])[0]
            meta=info.get("extmetadata") or {}
            license_name=str((meta.get("LicenseShortName") or {}).get("value","")).strip()
            license_url=str((meta.get("LicenseUrl") or {}).get("value","")).strip()
            if not allowed.match(license_name) or not license_url:
                continue
            file_url=info.get("url","")
            if not file_url.startswith("https://") or not re.search(r"\.(?:jpe?g|png|webp)(?:$|\?)",file_url,re.I):
                continue
            target=story_dir/(f"commons_{existing_count+len(assets)+1}.jpg")
            try:
                req=urllib.request.Request(file_url,headers={"User-Agent":"GOT-SpaceShorts/1.0"})
                with urllib.request.urlopen(req,timeout=90) as response:
                    blob=response.read(20*1024*1024+1)
                if len(blob)>20*1024*1024 or len(blob)<2048: continue
                target.write_bytes(blob)
                artist=str((meta.get("Artist") or {}).get("value","")).strip()
                credit=re.sub(r"<[^>]+>","",artist) if artist else "Wikimedia Commons contributor"
                assets.append({"title":page.get("title",""),"media_type":"image","file":target.name,
                  "source_page":"https://commons.wikimedia.org/wiki/"+quote(page.get("title","").replace(" ","_")),
                  "creator":credit,"credit":credit,"license":license_name,"license_url":license_url,
                  "rights_check":"Per-file Wikimedia Commons license metadata captured; attribution/share-alike terms must be followed"})
                print("COMMONS_ASSET_OK",page.get("title"),license_name)
                if existing_count+len(assets)>=7: return assets
            except Exception as exc:
                print("COMMONS_ASSET_SKIP",page.get("title"),str(exc)[:160])
    return assets



def internet_archive_assets_for_story(item, story_dir, max_assets=3):
    """Find and download Internet Archive videos only when item-level reuse rights are explicit."""
    terms=item.get("media_search_terms",[])
    if isinstance(terms,str): terms=[terms]
    terms=[str(x).strip() for x in terms if str(x).strip()]
    for fallback in (item.get("topic",""),item.get("title","")):
        fallback=str(fallback).strip()
        if fallback and fallback.isascii() and fallback not in terms:
            terms.append(fallback)
    if not terms:
        terms=["space science astronomy"]
    candidates=[]; seen=set()
    for term in terms[:4]:
        safe=term.replace("\\"," ").replace('"',' ').strip()
        if not safe: continue
        query='mediatype:movies AND (title:"'+safe+'" OR subject:"'+safe+'" OR description:"'+safe+'")'
        params=[("q",query),("fl[]","identifier"),("fl[]","title"),("fl[]","licenseurl"),
                ("fl[]","rights"),("fl[]","creator"),("rows","8"),("output","json")]
        try:
            data=http_json("https://archive.org/advancedsearch.php?"+urlencode(params),
              headers={"User-Agent":"GOT-SpaceShorts/1.0 (automated media search)"})
            docs=data.get("response",{}).get("docs",[])
            print("IA_SEARCH",repr(term),"RESULTS",len(docs))
            for doc in docs:
                ident=str(doc.get("identifier","")).strip()
                if ident and ident not in seen:
                    seen.add(ident); candidates.append(doc)
        except Exception as exc:
            print("IA_SEARCH_ERROR",repr(term),str(exc)[:200])
    assets=[]
    for doc in candidates:
        ident=doc["identifier"]
        try:
            metadata=http_json("https://archive.org/metadata/"+quote(ident,safe=""),
              headers={"User-Agent":"GOT-SpaceShorts/1.0 (automated media metadata)"})
            meta=metadata.get("metadata") or {}
            license_url=str(meta.get("licenseurl") or doc.get("licenseurl") or "").strip()
            rights=str(meta.get("rights") or doc.get("rights") or "").strip()
            license_url=license_url.replace("http://creativecommons.org/","https://creativecommons.org/")
            license_low=license_url.lower().rstrip("/")
            license_name=""
            if "creativecommons.org/publicdomain/mark/" in license_low or "creativecommons.org/publicdomain/zero/" in license_low:
                license_name="Public Domain" if "mark/" in license_low else "CC0"
            else:
                match=re.search(r"creativecommons\\.org/licenses/(by|by-sa)/(2\\.0|3\\.0|4\\.0)",license_low)
                if match:
                    license_name="CC "+match.group(1).upper()+" "+match.group(2)
            if not license_name or not license_url.startswith("https://creativecommons.org/"):
                print("IA_RIGHTS_SKIP",ident,"No approved item-level reuse licence",license_url or rights[:100])
                continue
            files=(metadata.get("files") or [])
            choices=[]
            for file_info in files:
                filename=str(file_info.get("name",""))
                low=filename.lower()
                if file_info.get("private")=="true" or not low.endswith((".mp4",".webm",".m4v",".mov")):
                    continue
                try: size=int(file_info.get("size") or 0)
                except (TypeError,ValueError): size=0
                if size and size>80*1024*1024: continue
                choices.append((0 if low.endswith(".mp4") else 1,size,filename))
            if not choices:
                print("IA_NO_VIDEO_FILE",ident); continue
            choices.sort(key=lambda x:(x[0],x[1] or 10**12))
            filename=choices[0][2]
            download_url="https://archive.org/download/"+quote(ident,safe="")+"/"+quote(filename,safe="/")
            target=story_dir/(f"internet_archive_{len(assets)+1}"+Path(filename).suffix.lower())
            req=urllib.request.Request(download_url,headers={"User-Agent":"GOT-SpaceShorts/1.0 (automated media download)"})
            with urllib.request.urlopen(req,timeout=120) as response:
                blob=response.read(80*1024*1024+1)
            if len(blob)>80*1024*1024 or len(blob)<2048:
                print("IA_FILE_SIZE_SKIP",ident,len(blob)); continue
            target.write_bytes(blob)
            creator=str(meta.get("creator") or doc.get("creator") or "Internet Archive contributor")
            assets.append({
              "identifier":ident,"title":str(meta.get("title") or doc.get("title") or ident),
              "media_type":"video","file":target.name,
              "source_page":"https://archive.org/details/"+quote(ident,safe=""),
              "creator":creator,"credit":creator+" / Internet Archive",
              "license":license_name,"license_url":license_url,
              "rights_check":"Item-level Internet Archive metadata supplied an approved Public Domain, CC0, CC BY or CC BY-SA licence."
            })
            print("IA_ASSET_OK",ident,license_name,filename)
            if len(assets)>=max_assets: break
        except Exception as exc:
            print("IA_ASSET_SKIP",ident,str(exc)[:200])
    return assets


def screenshot_source_pages(item, story_dir, max_pages=2):
    """Capture the visible article/news page as a last-resort visual, with source attribution."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        print("SCREENSHOT_DEPENDENCY_MISSING", str(exc)[:180])
        return []
    assets=[]
    urls=item.get("source_urls",[])
    with sync_playwright() as p:
        browser=None
        try:
            browser=p.chromium.launch(headless=True, args=["--no-sandbox"])
            page=browser.new_page(viewport={"width":900,"height":1600}, device_scale_factor=1)
            page.set_extra_http_headers({"User-Agent":"Mozilla/5.0 (compatible; GOT-SpaceShorts/1.0; +https://github.com/govindaala/got-project)"})
            for url in urls[:max_pages]:
                if not str(url).startswith("https://"):
                    continue
                try:
                    response=page.goto(url, wait_until="domcontentloaded", timeout=35000)
                    if response and response.status >= 400:
                        print("SOURCE_SCREENSHOT_HTTP_SKIP",url,response.status); continue
                    page.wait_for_timeout(1800)
                    # Hide common cookie/consent overlays where possible without altering article content.
                    page.evaluate("""() => {
                      for (const el of document.querySelectorAll('[id*="cookie" i],[class*="cookie" i],[id*="consent" i],[class*="consent" i]')) {
                        const s=getComputedStyle(el);
                        if (s.position==='fixed' && (s.zIndex==='9999' || s.zIndex==='10000')) el.style.display='none';
                      }
                    }""")
                    host=re.sub(r"[^a-z0-9]+","-",page.url.split("/")[2].lower()).strip("-")[:35] or "source"
                    target=story_dir/f"source_screenshot_{len(assets)+1}_{host}.png"
                    page.screenshot(path=str(target), full_page=False, animations="disabled")
                    if target.is_file() and target.stat().st_size>5000:
                        assets.append({
                          "title":str(page.title())[:180],
                          "media_type":"image",
                          "asset_kind":"news_page_screenshot",
                          "file":target.name,
                          "source_page":page.url,
                          "creator":host,
                          "credit":f"Screenshot of article/page from {host}",
                          "rights_check":"Copyright status not established by attribution; manual review required before publication"
                        })
                        print("SOURCE_SCREENSHOT_OK",page.url)
                except Exception as exc:
                    print("SOURCE_SCREENSHOT_SKIP",url,str(exc)[:220])
        finally:
            if browser:
                browser.close()
    return assets

def render_media_reel(assets, folder, voice, output, title, caption):
    """Build a vertical multi-scene reel from downloaded NASA photos/videos."""
    clips=[]
    for index,asset in enumerate(assets,1):
        source=folder/asset["file"]
        clip=folder/f"scene_{index:02d}.mp4"
        if asset["media_type"]=="image":
            vf=("scale=1200:2134:force_original_aspect_ratio=increase,"
                "crop=1080:1920,zoompan=z='min(zoom+0.0008,1.08)':d=75:"
                "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=25,"
                "format=yuv420p")
            run(["ffmpeg","-y","-loglevel","error","-loop","1","-i",str(source),
                 "-vf",vf,"-t","3","-an","-c:v","libx264","-preset","veryfast",str(clip)])
        else:
            vf=("scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,setsar=1,fps=25,format=yuv420p")
            run(["ffmpeg","-y","-loglevel","error","-i",str(source),"-t","3",
                 "-vf",vf,"-an","-c:v","libx264","-preset","veryfast",str(clip)])
        clips.append(clip)
    concat_file=folder/"concat.txt"
    concat_file.write_text("".join("file '"+p.name+"'\n" for p in clips),encoding="utf-8")
    silent=folder/"reel.mp4"
    run(["ffmpeg","-y","-loglevel","error","-f","concat","-safe","0","-i",str(concat_file),
         "-c","copy",str(silent)])
    # Narration-led output. The video is extended by looping the montage if narration runs longer.
    probe=subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration",
      "-of","default=noprint_wrappers=1:nokey=1",str(voice)],text=True)
    duration=float(probe.strip())+0.5
    # Pass Unicode title through a UTF-8 text file. Inline drawtext text= breaks
    # on filter-special characters such as colon, comma, percent and backslash.
    title_file=folder/"overlay_title.txt"
    title_file.write_text(str(title).replace("\\n"," ").strip(),encoding="utf-8")
    vf=("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        "drawbox=x=35:y=1350:w=1010:h=480:color=black@0.58:t=fill,"
        "drawtext=fontfile=/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf:"
        "textfile="+str(title_file)+":fontcolor=white:fontsize=48:x=70:y=1430:"
        "line_spacing=12,format=yuv420p")
    run(["ffmpeg","-y","-loglevel","error","-stream_loop","-1","-i",str(silent),"-i",str(voice),
      "-vf",vf,"-t",str(duration),"-c:v","libx264","-preset","veryfast","-c:a","aac",
      "-shortest",str(output)])

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--count",type=int,choices=[1,10,12,15],default=1)
    parser.add_argument("--model",default=os.getenv("GEMINI_MODEL","gemini-3.1-flash-lite"))
    args=parser.parse_args()
    sources=exa_research(args.count)
    client=genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    try: used={x.lower() for x in json.loads(HISTORY.read_text()).get("used_topics",[])}
    except Exception: used=set()
    prompt=("You are the Hindi science editor for factual YouTube Shorts. Use ONLY supplied Exa source records; "
      "do not invent facts, dates, URLs, quotes or statistics. Return a JSON array of up to "+str(args.count)+
      " distinct supported stories about space, ISRO, NASA, astronomy, planetary science, telescopes or space research. "
      "Each item: topic; title (Hindi, <=70 chars); narration (85-115 Hindi words); caption; description; "
      "tags array; hashtags array; source_urls (at least two exact supplied URLs); source_notes; "
      "media_search_terms: 3-5 concise ENGLISH search phrases for finding matching NASA photos/videos (e.g. exact mission name, telescope, planet, spacecraft). "
      "Do not repeat these topics: "+json.dumps(sorted(used)[-150:],ensure_ascii=False)+
      ". Return fewer if sources do not support the stories. JSON only.\nEXA SOURCE RECORDS:\n"+
      json.dumps(sources,ensure_ascii=False))
    result=client.models.generate_content(model=args.model,contents=prompt,
      config={"response_mime_type":"application/json"})
    items=json.loads((result.text or "").strip())
    if not isinstance(items,list): raise RuntimeError("Gemini response was not a JSON array.")
    allowed={s["url"] for s in sources}; cleaned=[]
    for item in items:
        if not isinstance(item,dict): continue
        topic=str(item.get("topic","")).strip()
        if not topic or topic.lower() in used: continue
        urls=[]
        for url in item.get("source_urls",[]):
            if url in allowed and url not in urls: urls.append(url)
        if len(urls)<2: continue
        item["source_urls"]=urls[:4]; cleaned.append(item)
    if not cleaned: raise RuntimeError("Gemini returned no distinct stories supported by two exact Exa URLs.")
    OUT.mkdir(exist_ok=True)
    (OUT/"exa_sources.json").write_text(json.dumps(sources,ensure_ascii=False,indent=2),encoding="utf-8")
    (OUT/"research.json").write_text(json.dumps(cleaned,ensure_ascii=False,indent=2),encoding="utf-8")
    rendered=0
    for i,item in enumerate(cleaned[:args.count],1):
        name=re.sub(r"[^a-z0-9]+","-",item.get("topic","space").lower()).strip("-")[:40] or str(i)
        folder=OUT/name; folder.mkdir(parents=True,exist_ok=True)
        # Prefer per-file licensed Wikimedia Commons media so the upload gate
        # can verify reuse rights. NASA media is fallback-only and may require review.
        assets=commons_assets_for_story(item,folder)
        if not assets:
            assets=nasa_assets_for_story(item,folder)
        if not assets:
            # Internet Archive is a further fallback; accept only item-level reusable licences.
            assets=internet_archive_assets_for_story(item,folder,max_assets=3)
        if not assets:
            # Last resort: capture the actual source pages already cited by Exa/Gemini.
            assets=screenshot_source_pages(item,folder,max_pages=2)
        if len(assets)==0:
            print("VIDEO_SKIPPED",name,"No related media or source-page screenshot could be captured.")
            continue
        # One or two related assets are enough; pan/zoom creates multiple scenes.
        print("MEDIA_ACCEPTED",name,"assets",len(assets),"; minimum is 1")
        (folder/"media_assets.json").write_text(json.dumps(assets,ensure_ascii=False,indent=2),encoding="utf-8")
        wav=folder/"voice.wav"
        run(["piper","--model",str(VOICE),"--output_file",str(wav)],str(item["narration"]))
        mp4=OUT/(name+".mp4")
        render_media_reel(assets,folder,wav,mp4,str(item.get("title",""))[:55],str(item.get("caption",""))[:90])
        item["media_credits"]=[a["credit"]+" — "+a["source_page"] for a in assets]
        item["media_assets_file"]=str((folder/"media_assets.json").relative_to(ROOT))
        print("VIDEO_READY",mp4,"NASA_ASSETS",len(assets)); rendered+=1
        used.add(str(item.get("topic","")).strip().lower())
    (OUT/"research.json").write_text(json.dumps(cleaned,ensure_ascii=False,indent=2),encoding="utf-8")
    HISTORY.write_text(json.dumps({"used_topics":sorted(used)[-500:]},ensure_ascii=False,indent=2),encoding="utf-8")
    print("RESEARCH_READY",len(cleaned),"stories; rendered",rendered,"videos.")

if __name__=="__main__": main()
