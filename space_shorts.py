#!/usr/bin/env python3
"""Exa research + Gemini Hindi scripts + NASA real media Shorts pipeline."""
import argparse, difflib, json, os, re, subprocess, time, urllib.request, urllib.error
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

def gemini_generate_with_retry(client, model, prompt, attempts=4):
    """Retry temporary Gemini overload/rate-limit/server errors with backoff."""
    for attempt in range(attempts):
        try:
            return client.models.generate_content(
                model=model,
                contents=prompt,
                config={"response_mime_type":"application/json"}
            )
        except Exception as exc:
            code=getattr(exc,"code",None) or getattr(exc,"status_code",None)
            message=str(exc)
            transient=(code in (429,500,502,503,504) or
                       any(token in message for token in
                           ("429 RESOURCE_EXHAUSTED","500 INTERNAL","502 BAD_GATEWAY",
                            "503 UNAVAILABLE","504 DEADLINE_EXCEEDED")))
            if not transient or attempt==attempts-1:
                raise
            delay=15*(2**attempt)
            print("GEMINI_TEMPORARY_ERROR",code or "server/rate-limit",
                  "attempt",attempt+1,"of",attempts,
                  "retrying_in_seconds",delay,flush=True)
            time.sleep(delay)

def nvidia_generate(prompt, model=None, attempts=2):
    """OpenAI-compatible NVIDIA NIM fallback for the same JSON story-generation task."""
    api_key=os.environ.get("NVIDIA_API_KEY","").strip()
    if not api_key:
        raise RuntimeError("NVIDIA_API_KEY is not configured")
    model=model or os.getenv("NVIDIA_MODEL","nvidia/nemotron-3.5-bolt-e4b")
    endpoint=os.getenv("NVIDIA_API_BASE","https://integrate.api.nvidia.com/v1/chat/completions").rstrip("/")
    payload={
      "model":model,
      "messages":[
        {"role":"system","content":"Follow the user's instructions exactly. Return valid JSON only, with no Markdown fences or commentary."},
        {"role":"user","content":prompt}
      ],
      "temperature":0.3,
      "max_tokens":8192
    }
    for attempt in range(attempts):
        request=urllib.request.Request(endpoint,data=json.dumps(payload).encode("utf-8"),
          headers={"Authorization":"Bearer "+api_key,"Content-Type":"application/json","Accept":"application/json"},
          method="POST")
        try:
            with urllib.request.urlopen(request,timeout=120) as response:
                data=json.loads(response.read().decode("utf-8"))
            choices=data.get("choices") or []
            text=(choices[0].get("message") or {}).get("content") if choices else None
            if not isinstance(text,str) or not text.strip():
                raise RuntimeError("NVIDIA returned an empty response")
            print("AI_PROVIDER_SUCCESS: NVIDIA",model,flush=True)
            return text.strip()
        except urllib.error.HTTPError as exc:
            status=exc.code
            detail=exc.read().decode("utf-8","replace")[:400]
            print("NVIDIA_API_ERROR",status,detail,flush=True)
            transient=status in (408,409,425,429,500,502,503,504)
            if not transient or attempt==attempts-1:
                raise
            delay=10*(attempt+1)
            print("NVIDIA_RETRY_IN_SECONDS",delay,flush=True)
            time.sleep(delay)
        except Exception as exc:
            if attempt==attempts-1:
                raise
            print("NVIDIA_TEMPORARY_ERROR",type(exc).__name__,"retrying",flush=True)
            time.sleep(10*(attempt+1))
    raise RuntimeError("NVIDIA generation failed")

def generate_stories_with_fallback(prompt, gemini_model):
    """Try Gemini first; after its retry budget, fall back to NVIDIA for the same task."""
    gemini_key=os.environ.get("GEMINI_API_KEY","").strip()
    if gemini_key:
        try:
            client=genai.Client(api_key=gemini_key)
            response=gemini_generate_with_retry(client,gemini_model,prompt,attempts=4)
            result=(response.text or "").strip()
            if not result:
                raise RuntimeError("Gemini returned an empty response")
            print("AI_PROVIDER_SUCCESS: Gemini",gemini_model,flush=True)
            return result
        except Exception as exc:
            print("GEMINI_PROVIDER_FAILED; switching_to_NVIDIA",type(exc).__name__,str(exc)[:300],flush=True)
    else:
        print("GEMINI_SKIPPED: GEMINI_API_KEY is missing; trying NVIDIA",flush=True)
    try:
        return nvidia_generate(prompt)
    except Exception as exc:
        raise RuntimeError("All configured text-generation providers failed. Gemini and NVIDIA could not complete story generation.") from exc

def topic_key(value):
    """Normalize a topic label for repeat detection across separate runs."""
    words=re.findall(r"\w+",str(value).casefold(),flags=re.UNICODE)
    ignored={"the","a","an","of","in","on","and","for","how","why","what","is","are","का","की","के","में","और","से","पर"}
    return " ".join(word for word in words if word not in ignored)

def topic_is_duplicate(topic, previous_topics):
    """Reject exact and near-duplicate topics, not just identical wording."""
    candidate=topic_key(topic)
    if not candidate:
        return True
    candidate_words=set(candidate.split())
    for previous in previous_topics:
        old=topic_key(previous)
        if not old:
            continue
        if candidate==old:
            return True
        old_words=set(old.split())
        overlap=len(candidate_words & old_words)/max(1,len(candidate_words | old_words))
        similarity=difflib.SequenceMatcher(None,candidate,old).ratio()
        if overlap>=0.65 or similarity>=0.82:
            return True
    return False

def parse_json_array(text):
    """Parse provider JSON, tolerating common Markdown fences without accepting other formats."""
    cleaned=text.strip()
    if cleaned.startswith("```"):
        cleaned=re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.I)
    data=json.loads(cleaned)
    if not isinstance(data,list):
        raise RuntimeError("AI response was not a JSON array.")
    return data

def http_json(url, headers=None, timeout=45):
    req=urllib.request.Request(url, headers=headers or {"User-Agent":"GOT-SpaceShorts/1.0"})
    with urllib.request.urlopen(req,timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))

def exa_research(count):
    api_key=os.environ.get("EXA_API_KEY")
    if not api_key:
        print("EXA_SKIPPED: no API key; Gemini will use evergreen, well-established topics only.")
        return []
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
            detail=exc.read().decode("utf-8","replace")[:500]
            print("EXA_QUERY_ERROR",exc.code,detail)
            continue
        except Exception as exc:
            print("EXA_QUERY_ERROR",str(exc)[:300])
            continue
        for item in data.get("results",[]):
            url=str(item.get("url","")).strip()
            if not url.startswith("https://") or url in seen: continue
            seen.add(url)
            results.append({"title":item.get("title",""),"url":url,
              "published_date":item.get("publishedDate"),"text":(item.get("text") or "")[:3500]})
    if not results:
        print("EXA_NO_RESULTS: continuing without web references; avoid time-sensitive or unsupported claims.")
    return results

def nasa_search(query):
    # images.nasa.gov is public; no API key is required for this library endpoint.
    # The supported pagination parameter is page, not page_size.
    params={"q":query,"media_type":"image","page":1}
    try:
        data=http_json(NASA_API+"/search?"+urlencode(params))
    except urllib.error.HTTPError as exc:
        detail=exc.read().decode("utf-8","replace")[:800]
        raise RuntimeError(f"NASA Image Library search HTTP {exc.code}: {detail}") from exc
    return data.get("collection",{}).get("items",[])

def nasa_assets_for_story(item, story_dir, max_assets=12):
    """Download NASA stills; fall back to search preview if the asset manifest is unavailable."""
    prompts=item.get("visual_scene_prompts",[]) or item.get("media_search_terms",[])
    if isinstance(prompts,str): prompts=[prompts]
    prompts=[str(x).strip() for x in prompts if str(x).strip()]
    broad=[
      "galaxies deep space astronomy", "nebula star formation telescope",
      "Earth planet from space", "Mars surface rover landscape",
      "Moon surface lunar landscape", "astronaut spacewalk",
      "space telescope observatory", "solar flare Sun",
      "spacecraft orbit planet", "rocket launch space",
      "Saturn rings planet", "Jupiter atmosphere planet"
    ]
    queries=[]
    for q in prompts+broad:
        if q and q.lower() not in {x.lower() for x in queries}: queries.append(q)
    candidates=[]; seen=set()
    for query in queries[:24]:
        if len(candidates)>=max_assets*5: break
        try:
            found=nasa_search(query)
            print("NASA_SEARCH",repr(query),"RESULTS",len(found))
            added_for_query=0
            for entry in found:
                meta=(entry.get("data") or [{}])[0]
                nid=meta.get("nasa_id")
                if nid and nid not in seen and (meta.get("media_type") or "").lower()=="image":
                    seen.add(nid); candidates.append(entry); added_for_query+=1
                    if added_for_query>=2: break
        except Exception as exc:
            print("NASA_SEARCH_ERROR",repr(query),str(exc)[:250])
    print("NASA_TOTAL_IMAGE_CANDIDATES",len(candidates))
    assets=[]; seen=set()
    for entry in candidates:
        meta=(entry.get("data") or [{}])[0]
        nasa_id=meta.get("nasa_id")
        if not nasa_id or nasa_id in seen: continue
        seen.add(nasa_id)
        title=str(meta.get("title",""))
        description=str(meta.get("description",""))
        creator=str(meta.get("secondary_creator") or meta.get("photographer") or "NASA")
        rights_text=(title+" "+description+" "+creator+" "+
                     str(meta.get("photographer",""))+" "+
                     str(meta.get("secondary_creator",""))).lower()
        # NASA permits factual/editorial reuse of its own material, but excludes
        # third-party copyrighted items. Keep any explicit rights warning blocked.
        if re.search(r"copyright|all rights?|used with permission|permission granted|©",rights_text):
            print("NASA_RIGHTS_SKIP",nasa_id,"explicit copyright/permission marker"); continue

        choices=[]
        manifest_items=[]
        manifest_error=None
        try:
            manifest=http_json(NASA_API+"/asset/"+quote(nasa_id,safe=""),timeout=60)
            manifest_items=manifest.get("collection",{}).get("items",[])
            for file_item in manifest_items:
                href=str(file_item.get("href","")).strip()
                low=href.lower().split("?")[0]
                if href.startswith("https://") and low.endswith((".jpg",".jpeg",".png",".webp",".gif",".tif",".tiff")):
                    choices.append(href)
        except Exception as exc:
            manifest_error=str(exc)[:220]
            print("NASA_MANIFEST_ERROR",nasa_id,manifest_error,flush=True)

        # A search-result preview is still a NASA-hosted image. Use it when the
        # full asset manifest fails or contains no supported still-image URL.
        if not choices:
            for link in entry.get("links",[]):
                href=str(link.get("href","")).strip()
                rel=str(link.get("rel","")).lower()
                low=href.lower().split("?")[0]
                if rel=="preview" and href.startswith("https://") and low.endswith((".jpg",".jpeg",".png",".webp",".gif",".tif",".tiff")):
                    choices.append(href)
        if not choices:
            sample=[str(x.get("href",""))[-90:] for x in manifest_items[:3]]
            print("NASA_NO_IMAGE_URL",nasa_id,"manifest_error",manifest_error,"files",len(manifest_items),"preview_links",len(entry.get("links",[])),"sample",sample,flush=True)
            continue

        preferred=[u for u in choices if not re.search(r"thumb|small|medium",u.lower())]
        ordered=(preferred or choices)
        downloaded=False
        for chosen in ordered[:3]:
            try:
                req=urllib.request.Request(chosen,headers={
                    "User-Agent":"Mozilla/5.0 (compatible; GOT-SpaceShorts/1.2; +https://github.com/govindaala/got-project)",
                    "Accept":"image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8"
                })
                with urllib.request.urlopen(req,timeout=90) as response:
                    blob=response.read(28*1024*1024+1)
                    content_type=response.headers.get("Content-Type","").split(";")[0].lower()
                if len(blob)>28*1024*1024 or len(blob)<1024:
                    raise RuntimeError("image payload size invalid: "+str(len(blob)))
                signatures=[
                    (blob.startswith(b"\xff\xd8\xff"),".jpg"),
                    (blob.startswith(b"\x89PNG\r\n\x1a\n"),".png"),
                    (blob.startswith(b"RIFF") and blob[8:12]==b"WEBP",".webp"),
                    (blob.startswith((b"GIF87a",b"GIF89a")),".gif"),
                    (blob.startswith((b"II*\x00",b"MM\x00*")),".tif")
                ]
                ext=next((suffix for ok,suffix in signatures if ok),None)
                if not ext:
                    mime_ext={"image/jpeg":".jpg","image/png":".png","image/webp":".webp","image/gif":".gif","image/tiff":".tif"}
                    ext=mime_ext.get(content_type)
                if not ext:
                    raise RuntimeError("response is not a recognized image; content-type="+content_type)
                target=story_dir/("nasa_"+str(len(assets)+1)+ext)
                target.write_bytes(blob)
                assets.append({
                  "nasa_id":nasa_id,"title":title,"media_type":"image",
                  "file":target.name,"source_page":"https://images.nasa.gov/details/"+nasa_id,
                  "creator":creator,"credit":"NASA / "+creator if creator!="NASA" else "NASA",
                  "license":"NASA Media Usage Guidelines",
                  "license_url":"https://www.nasa.gov/nasa-brand-center/images-and-media/",
                  "rights_basis":"nasa_media_guidelines",
                  "rights_check":"NASA search metadata contained no explicit copyright or permission marker; factual/editorial reuse follows NASA Media Usage Guidelines, with source credit and no implied NASA endorsement."
                })
                print("NASA_IMAGE_OK",nasa_id,title[:100],"source","preview" if "links" in entry and chosen in [x.get("href") for x in entry.get("links",[]) if x.get("rel")=="preview"] else "asset",flush=True)
                downloaded=True
                break
            except Exception as exc:
                print("NASA_IMAGE_DOWNLOAD_ERROR",nasa_id,str(exc)[:220],flush=True)
        if not downloaded:
            print("NASA_ASSET_FAILED",nasa_id,"attempted_urls",len(ordered[:3]),flush=True)
        if len(assets)>=max_assets: break
    print("NASA_IMAGES_DOWNLOADED",len(assets),"TARGET",max_assets)
    return assets

def commons_assets_for_story(item, story_dir, existing_count=0):
    """Fallback to Wikimedia Commons files with reuse-compatible per-file licenses."""
    terms=item.get("visual_scene_prompts",[]) or item.get("media_search_terms",[])
    if isinstance(terms,str): terms=[terms]
    queries=[]
    for value in terms:
        words=re.findall(r"[A-Za-z0-9-]+",str(value))
        phrase=" ".join(words[:5]).strip()
        if phrase and phrase.lower() not in {x.lower() for x in queries}:
            queries.append(phrase)
    for value in (item.get("topic",""),item.get("title",""),
                  "galaxy nebula stars", "space telescope", "planet surface",
                  "astronaut spacewalk", "Earth from space", "Saturn Jupiter"):
        phrase=re.sub(r"[^A-Za-z0-9 -]"," ",str(value)).strip()
        if phrase and phrase.lower() not in {x.lower() for x in queries}:
            queries.append(phrase)
    allowed=re.compile(r"^(public domain|cc0|cc by(?:-sa)?(?: 2\.0| 3\.0| 4\.0)?)$",re.I)
    assets=[]
    rate_limited=False
    for query in queries[:8]:
        params={"action":"query","generator":"search","gsrsearch":'filetype:bitmap '+query,
          "gsrnamespace":6,"gsrlimit":12,"prop":"imageinfo","iiprop":"url|extmetadata",
          "iiurlwidth":1800,"format":"json"}
        data=None
        for attempt in range(3):
            try:
                data=http_json("https://commons.wikimedia.org/w/api.php?"+urlencode(params),
                  headers={"User-Agent":"GOT-SpaceShorts/1.1 (https://github.com/govindaala/got-project)"})
                break
            except urllib.error.HTTPError as exc:
                if exc.code==429 and attempt<2:
                    delay=8*(attempt+1)
                    print("COMMONS_RATE_LIMIT_RETRY",repr(query),"attempt",attempt+1,"sleep",delay,flush=True)
                    time.sleep(delay)
                    rate_limited=True
                    continue
                print("COMMONS_SEARCH_ERROR",repr(query),str(exc)[:180])
                data=None
                break
            except Exception as exc:
                print("COMMONS_SEARCH_ERROR",repr(query),str(exc)[:180])
                data=None
                break
        if data is None:
            if rate_limited: break
            continue
        time.sleep(1.5)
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
                if existing_count+len(assets)>=10: return assets
            except Exception as exc:
                print("COMMONS_ASSET_SKIP",page.get("title"),str(exc)[:160])
    return assets



def internet_archive_assets_for_story(item, story_dir, max_assets=3):
    """Find and download Internet Archive videos only when item-level reuse rights are explicit."""
    terms=item.get("visual_scene_prompts",[]) or item.get("media_search_terms",[])
    if isinstance(terms,str): terms=[terms]
    # Search with short, topic-relevant phrases rather than long visual prompt sentences.
    compact=[]
    for value in terms:
        words=re.findall(r"[A-Za-z0-9-]+",str(value))
        phrase=" ".join(words[:5]).strip()
        if phrase and phrase.lower() not in {x.lower() for x in compact}:
            compact.append(phrase)
    terms=compact[:6]
    for fallback in (item.get("topic",""),item.get("title",""),
                     "NASA space telescope astronomy", "planet galaxy nebula space"):
        fallback=re.sub(r"[^A-Za-z0-9 -]"," ",str(fallback)).strip()
        if fallback and fallback.lower() not in {x.lower() for x in terms}:
            terms.append(fallback)
    if not terms:
        terms=["space science astronomy", "NASA space telescope"]
    candidates=[]; seen=set()
    for term in terms[:8]:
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
                match=re.search(r"creativecommons\.org/licenses/(by|by-sa)/(2\.0|3\.0|4\.0)",license_low)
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
    """Give every downloaded asset its own timed scene across the narration."""
    if not assets: raise RuntimeError("Cannot render a reel without visual assets.")
    probe=subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration",
      "-of","default=noprint_wrappers=1:nokey=1",str(voice)],text=True)
    duration=float(probe.strip())+0.5
    scene_duration=duration/len(assets)
    clips=[]
    for index,asset in enumerate(assets,1):
        source=folder/asset["file"]
        clip=folder/("scene_%02d.mp4" % index)
        frames=max(25,int(round(scene_duration*25)))
        if asset.get("media_type")=="image":
            vf=("scale=1200:2134:force_original_aspect_ratio=increase,"
                "crop=1080:1920,zoompan=z='min(zoom+0.00035,1.08)':d="+str(frames)+
                ":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=25,"
                "format=yuv420p")
            run(["ffmpeg","-y","-loglevel","error","-loop","1","-i",str(source),
                 "-vf",vf,"-t",str(scene_duration),"-an","-c:v","libx264",
                 "-preset","veryfast","-pix_fmt","yuv420p",str(clip)])
        else:
            vf=("scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,setsar=1,fps=25,format=yuv420p")
            run(["ffmpeg","-y","-loglevel","error","-stream_loop","-1","-i",str(source),
                 "-vf",vf,"-t",str(scene_duration),"-an","-c:v","libx264",
                 "-preset","veryfast","-pix_fmt","yuv420p",str(clip)])
        clips.append(clip)
    concat_file=folder/"concat.txt"
    concat_file.write_text("".join("file '"+p.name+"'\n" for p in clips),encoding="utf-8")
    silent=folder/"reel.mp4"
    run(["ffmpeg","-y","-loglevel","error","-f","concat","-safe","0","-i",str(concat_file),
         "-c","copy",str(silent)])
    title_file=folder/"overlay_title.txt"
    title_file.write_text(str(title).replace("\\n"," ").strip(),encoding="utf-8")
    vf=("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        "drawbox=x=35:y=1350:w=1010:h=480:color=black@0.58:t=fill,"
        "drawtext=fontfile=/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf:"
        "textfile="+str(title_file)+":fontcolor=white:fontsize=48:x=70:y=1430:"
        "line_spacing=12,format=yuv420p")
    run(["ffmpeg","-y","-loglevel","error","-i",str(silent),"-i",str(voice),
      "-vf",vf,"-t",str(duration),"-c:v","libx264","-preset","veryfast","-c:a","aac",
      "-shortest",str(output)])


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--count",type=int,choices=[1,10,12,15],default=1)
    parser.add_argument("--model",default=os.getenv("GEMINI_MODEL","gemini-3.1-flash-lite"))
    args=parser.parse_args()
    sources=exa_research(args.count)
    try: used={x.lower() for x in json.loads(HISTORY.read_text()).get("used_topics",[])}
    except Exception: used=set()
    prompt=("You are the Hindi science editor for factual YouTube Shorts. Exa records are optional references, not mandatory citations. "
      "When records are supplied, use them to verify and enrich the story. Never invent facts, dates, URLs, quotes or statistics. "
      "When no records are supplied, choose only evergreen, well-established space-science topics; avoid breaking news, current mission status, "
      "precise current dates and unsupported numerical claims. Never pretend a web source was checked. "
      "Return a JSON array of up to "+str(args.count)+" Hindi stories. Every story must cover a DIFFERENT subject, not merely a different title or wording. " 
      "Across separate runs, deliberately rotate to fresh subjects from the full range of space science: planets, moons, exoplanets, stars, galaxies, black holes, nebulae, comets, asteroids, solar physics, cosmology, space technology, human spaceflight, ISRO, NASA, telescopes and historic discoveries. "
      "Do not repeatedly choose the same popular topic (for example black holes, Mars or the Moon) when other well-established subjects are available. "
      "Each item: topic; title (Hindi, <=70 chars); narration (85-115 Hindi words); caption; description; tags array; hashtags array; "
      "source_urls: zero or more exact URLs from supplied Exa records; source_notes; "
      "visual_scene_prompts: 10-12 short ENGLISH descriptions of different visual beats in narration order. "
      "Visuals are for viewer engagement, not proof of the exact mission. Use varied general space imagery where suitable. "
      "Do not require every visual to depict the named mission and do not claim generic imagery is footage of the specific event. "
      "Do not repeat these topics: "+json.dumps(sorted(used)[-150:],ensure_ascii=False)+
      ". Return fewer only if you cannot make a reliable story. JSON only.\\nOPTIONAL EXA REFERENCE RECORDS:\\n"+
      json.dumps(sources,ensure_ascii=False))
    result_text=generate_stories_with_fallback(prompt,args.model)
    items=parse_json_array(result_text)
    allowed={s["url"] for s in sources}; cleaned=[]; batch_topics=[]
    for item in items:
        if not isinstance(item,dict): continue
        topic=str(item.get("topic","")).strip()
        if not topic or topic_is_duplicate(topic, used) or topic_is_duplicate(topic, batch_topics):
            print("REPEATED_OR_TOO_SIMILAR_TOPIC_SKIPPED",topic)
            continue
        batch_topics.append(topic)
        urls=[]
        for url in item.get("source_urls",[]):
            if url in allowed and url not in urls: urls.append(url)
        item["source_urls"]=urls[:4]
        scenes=item.get("visual_scene_prompts",[]) or item.get("media_search_terms",[])
        if isinstance(scenes,str): scenes=[scenes]
        scenes=[str(x).strip() for x in scenes if str(x).strip()]
        fallback=[
          "wide view of a spiral galaxy in deep space","planet surface landscape from orbit",
          "space telescope observing distant stars","nebula and star field in deep space",
          "spacecraft orbiting a planet","Earth seen from space",
          "astronaut working outside a spacecraft","close view of the Sun and solar activity",
          "lunar landscape with craters","distant planets and stars"
        ]
        item["visual_scene_prompts"]=(scenes+fallback)[:12]
        cleaned.append(item)
    if not cleaned: raise RuntimeError("AI returned no reliable, genuinely new topics.")
    # Record selected topics immediately, even if a later media/licensing gate prevents rendering.
    # This prevents the next scheduled/manual run from selecting the same subject again.
    used.update(str(item.get("topic","")).strip() for item in cleaned)
    HISTORY.write_text(json.dumps({"used_topics":sorted(used)[-500:]},ensure_ascii=False,indent=2),encoding="utf-8")
    OUT.mkdir(exist_ok=True)
    (OUT/"exa_sources.json").write_text(json.dumps(sources,ensure_ascii=False,indent=2),encoding="utf-8")
    (OUT/"research.json").write_text(json.dumps(cleaned,ensure_ascii=False,indent=2),encoding="utf-8")
    rendered=0
    for i,item in enumerate(cleaned[:args.count],1):
        name=re.sub(r"[^a-z0-9]+","-",item.get("topic","space").lower()).strip("-")[:40] or str(i)
        folder=OUT/name; folder.mkdir(parents=True,exist_ok=True)
        # NASA still images first; target 10-12 distinct visual scenes per story.
        assets=nasa_assets_for_story(item,folder,max_assets=10)
        if len(assets)<10:
            print("NASA_IMAGE_SHORTFALL",name,"got",len(assets),"; searching Wikimedia Commons for licensed still images.")
            extra=commons_assets_for_story(item,folder,existing_count=len(assets))
            seen_titles={str(a.get("title","")).lower() for a in assets}
            seen_files={str(a.get("file","")).lower() for a in assets}
            for asset in extra:
                key=str(asset.get("title","")).lower()
                file_key=str(asset.get("file","")).lower()
                if key not in seen_titles and file_key not in seen_files:
                    assets.append(asset); seen_titles.add(key); seen_files.add(file_key)
                if len(assets)>=10: break
        # Add up to two related, explicitly CC/PD-licensed video clips as separate scenes.
        clips=internet_archive_assets_for_story(item,folder,max_assets=2)
        for clip in clips:
            if clip.get("file") not in {a.get("file") for a in assets}:
                assets.append(clip)
            if len(assets)>=12: break
        if len(assets)<10:
            print("QUALITY_GATE_FAIL",name,"only",len(assets),"licensed unique visual scenes; minimum is 10. Video will NOT be rendered or uploaded.")
            continue
        if not any(a.get("media_type")=="image" for a in assets):
            print("QUALITY_GATE_FAIL",name,"no still images available; video will NOT be rendered.")
            continue
        assets=assets[:12]
        print("MEDIA_ACCEPTED",name,"assets",len(assets),"images",sum(1 for a in assets if a.get("media_type")=="image"),
              "related_video_clips",sum(1 for a in assets if a.get("media_type")=="video"))
        (folder/"media_assets.json").write_text(json.dumps(assets,ensure_ascii=False,indent=2),encoding="utf-8")
        wav=folder/"voice.wav"
        run(["piper","--model",str(VOICE),"--output_file",str(wav)],str(item["narration"]))
        mp4=OUT/(name+".mp4")
        render_media_reel(assets,folder,wav,mp4,str(item.get("title",""))[:55],str(item.get("caption",""))[:90])
        item["media_credits"]=[a["credit"]+" — "+a["source_page"] for a in assets]
        item["media_assets_file"]=str((folder/"media_assets.json").relative_to(ROOT))
        print("VIDEO_READY",mp4,"VISUAL_SCENES",len(assets),"NASA_IMAGES",sum(1 for a in assets if a.get("nasa_id"))); rendered+=1
        used.add(str(item.get("topic","")).strip().lower())
    (OUT/"research.json").write_text(json.dumps(cleaned,ensure_ascii=False,indent=2),encoding="utf-8")
    print("RESEARCH_READY",len(cleaned),"stories; rendered",rendered,"videos.")

if __name__=="__main__": main()
