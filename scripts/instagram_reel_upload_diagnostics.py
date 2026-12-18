#!/usr/bin/env python3
"""Secret-safe diagnostics for the Instagram Reel resumable upload flow."""
import base64, datetime as dt, hashlib, json, os, pathlib, re, struct, subprocess, time
from urllib.parse import urlsplit
import requests

OUT = pathlib.Path("diagnostics/instagram-upload-diagnostics.json")
OUT.parent.mkdir(parents=True, exist_ok=True)
SUMMARY = pathlib.Path("diagnostics/summary.md")
STAGE = "initialization"
REPORT = {
    "workflow": "instagram-reel-recovery",
    "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    "target": {"username": os.getenv("IG_USERNAME", ""), "instagram_user_id": os.getenv("IG_USER_ID", ""), "page_id": os.getenv("IG_PAGE_ID", "")},
    "test_upload_only": os.getenv("TEST_UPLOAD_ONLY", "true").lower() == "true",
    "stages": [],
}
SECRET_KEYS = {"access_token", "token", "authorization", "appsecret_proof", "client_secret", "password"}

def redact(value):
    if isinstance(value, dict):
        return {str(k): ("[REDACTED]" if str(k).lower() in SECRET_KEYS else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        value = re.sub(r"(?i)(access_token|authorization|client_secret|appsecret_proof)=([^&\s]+)", r"\1=[REDACTED]", value)
        value = re.sub(r"(https?://[^\s\"']+)\?[^\s\"']*", r"\1?[QUERY_REDACTED]", value)
        return value[:6000]
    return value

def safe_headers(headers):
    allowed = ("content-type", "date", "retry-after", "x-fb-trace-id", "x-fb-request-id",
               "x-fb-rev", "x-fb-debug", "x-fb-connection-quality", "x-fb-server-load")
    return {k: headers.get(k) for k in allowed if headers.get(k)}

def save():
    OUT.write_text(json.dumps(redact(REPORT), ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Instagram Reel upload diagnostic report", "",
             f"- Target: @{REPORT['target']['username']} (IG ID: {REPORT['target']['instagram_user_id']})",
             f"- Test-upload-only mode: **{REPORT['test_upload_only']}**",
             f"- Last stage: **{STAGE}**", "",
             "| Stage | Result | HTTP | Detail |", "|---|---|---:|---|"]
    for item in REPORT["stages"]:
        detail = json.dumps(item.get("detail", {}), ensure_ascii=False)
        lines.append(f"| {item.get('name')} | {item.get('result')} | {item.get('http_status', '')} | {detail[:900]} |")
    if REPORT.get("failure"):
        lines += ["", "## Failure", "", json.dumps(REPORT["failure"], ensure_ascii=False, indent=2)]
    summary_text = "\n".join(lines) + "\n"
    SUMMARY.write_text(summary_text, encoding="utf-8")
    github_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if github_summary:
        with open(github_summary, "a", encoding="utf-8") as summary_file:
            summary_file.write(summary_text)

def record(name, result, detail=None, http_status=None, headers=None):
    item = {"name": name, "result": result, "at_utc": dt.datetime.now(dt.timezone.utc).isoformat()}
    if detail is not None: item["detail"] = redact(detail)
    if http_status is not None: item["http_status"] = http_status
    if headers: item["response_headers"] = safe_headers(headers)
    REPORT["stages"].append(item)
    print("IG_DIAGNOSTIC_STAGE:", json.dumps(item, ensure_ascii=False))
    save()

def body_of(resp):
    # Keep the raw response for runtime use (e.g. Page access_token); record() redacts before logging.
    try: return resp.json()
    except Exception: return {"raw_response": resp.text}

def request_checked(session, method, url, *, stage, **kwargs):
    global STAGE
    STAGE = stage
    started = time.monotonic()
    try:
        resp = session.request(method, url, **kwargs)
    except Exception as exc:
        record(stage, "REQUEST_EXCEPTION", {"exception_type": type(exc).__name__, "message": str(exc)[:1200]})
        raise
    body = body_of(resp)
    record(stage, "HTTP_RESPONSE", {"elapsed_seconds": round(time.monotonic()-started, 3), "response": body},
           http_status=resp.status_code, headers=resp.headers)
    if not resp.ok or (isinstance(body, dict) and (body.get("error") or body.get("success") is False)):
        err = body.get("error", body) if isinstance(body, dict) else body
        raise RuntimeError(f"{stage} failed: HTTP {resp.status_code}; Meta response={json.dumps(redact(err), ensure_ascii=False)[:2500]}; trace={resp.headers.get('x-fb-trace-id', 'not-returned')}")
    return body

def graph_get(session, base, path, token, **params):
    params["access_token"] = token
    return request_checked(session, "GET", base+path, stage="GRAPH_GET "+path,
                           params=params, timeout=(20, 90))


def mp4_atom_report(path):
    data = pathlib.Path(path).read_bytes()
    atoms = []
    pos = 0
    while pos + 8 <= len(data):
        size = struct.unpack(">I", data[pos:pos+4])[0]
        kind = data[pos+4:pos+8].decode("latin1")
        header = 8
        if size == 1:
            if pos + 16 > len(data): break
            size = struct.unpack(">Q", data[pos+8:pos+16])[0]
            header = 16
        elif size == 0:
            size = len(data) - pos
        if size < header or pos + size > len(data): break
        atoms.append({"type": kind, "offset": pos, "size": size})
        pos += size
        if kind == "mdat": break
    kinds = [x["type"] for x in atoms]
    return {
        "top_level_atoms": atoms[:8],
        "moov_before_mdat": "moov" in kinds and "mdat" in kinds and kinds.index("moov") < kinds.index("mdat"),
        "edit_list_atom_present": b"elst" in data,
    }


def normalize_for_instagram(source):
    global STAGE
    STAGE = "INSTAGRAM_MEDIA_NORMALIZATION"
    source = pathlib.Path(source)
    target = source.parent / "instagram_upload_ready.mp4"
    source_atoms = mp4_atom_report(source)
    command = [
        "ffmpeg", "-hide_banner", "-y", "-i", str(source),
        "-map", "0:v:0", "-map", "0:a:0?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-vf", "scale=in_range=full:out_range=tv,format=yuv420p",
        "-pix_fmt", "yuv420p", "-color_range", "tv", "-profile:v", "high", "-level:v", "4.1",
        "-r", "30", "-fps_mode", "cfr",
        "-x264-params", "open-gop=0:keyint=60:min-keyint=60:scenecut=0",
        "-movflags", "+faststart", "-use_editlist", "0",
    ]
    has_audio = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=index", "-of", "csv=p=0", str(source)],
        capture_output=True, text=True, check=True
    ).stdout.strip()
    if has_audio:
        command += ["-c:a", "aac", "-profile:a", "aac_low", "-ar", "48000", "-ac", "2",
                    "-b:a", "128k", "-af", "apad", "-shortest"]
    else:
        command += ["-an"]
    command.append(str(target))
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError("FFmpeg Instagram normalization failed: " + result.stderr[-3500:])
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration,format_name,bit_rate:stream=codec_type,codec_name,profile,pix_fmt,width,height,r_frame_rate,avg_frame_rate,bit_rate,sample_rate,channels,duration",
         "-of", "json", str(target)], capture_output=True, text=True, check=True
    )
    normalized = json.loads(probe.stdout)
    video_streams = [x for x in normalized.get("streams", []) if x.get("codec_type") == "video"]
    audio_streams = [x for x in normalized.get("streams", []) if x.get("codec_type") == "audio"]
    if len(video_streams) != 1:
        raise RuntimeError("Normalized MP4 must contain exactly one video stream.")
    v = video_streams[0]
    if v.get("codec_name") != "h264" or v.get("pix_fmt") != "yuv420p":
        raise RuntimeError("Normalized video is not H.264 yuv420p: codec=%s pix_fmt=%s" % (v.get("codec_name"), v.get("pix_fmt")))
    if str(v.get("color_range", "")).lower() not in {"tv", "mpeg", "unknown", ""}:
        raise RuntimeError("Normalized video must use limited/TV range; got color_range=%s" % v.get("color_range"))
    if len(audio_streams) > 1:
        raise RuntimeError("Normalized MP4 contains more than one audio stream.")
    if audio_streams:
        a = audio_streams[0]
        if a.get("codec_name") != "aac" or int(a.get("sample_rate", 0)) != 48000 or int(a.get("channels", 0)) != 2:
            raise RuntimeError("Normalized audio is not AAC 48 kHz stereo.")
    atoms = mp4_atom_report(target)
    if not atoms["moov_before_mdat"]:
        raise RuntimeError("Normalized MP4 does not have moov before mdat.")
    if atoms["edit_list_atom_present"]:
        raise RuntimeError("Normalized MP4 still contains an edit-list atom (elst).")
    duration = float(normalized.get("format", {}).get("duration", 0) or 0)
    if not 5 <= duration <= 180:
        raise RuntimeError("Normalized MP4 duration is outside 5-180 seconds: %.3f" % duration)
    return target, normalized, {"source_atoms": source_atoms, "normalized_atoms": atoms}


def main():
    global STAGE
    STAGE = "TOKEN_AND_PAGE_RESOLUTION"
    token = os.environ.get("FB_TOKEN", "").strip()
    if not token: raise RuntimeError("FB_TOKEN is missing in GitHub Environment YT_TOKEN_ID.")
    repo, artifact_id = os.environ["REPOSITORY"], os.environ["ARTIFACT_ID"]
    page_id, ig_id = os.environ["IG_PAGE_ID"], os.environ["IG_USER_ID"]
    username = os.environ["IG_USERNAME"].lower()
    video = pathlib.Path(os.environ["VIDEO_PATH"])
    test_only = os.getenv("TEST_UPLOAD_ONLY", "true").lower() == "true"
    if not video.is_file(): raise RuntimeError(f"Video file not found: {video}")
    size = video.stat().st_size
    hasher = hashlib.sha256()
    with video.open("rb") as media_file:
        for chunk in iter(lambda: media_file.read(1024 * 1024), b""):
            hasher.update(chunk)
    digest = hasher.hexdigest()
    REPORT["media_file"] = {"name": video.name, "size_bytes": size, "sha256": digest}
    if size < 100000: raise RuntimeError(f"Video is too small: {size} bytes")
    STAGE = "LOCAL_MEDIA_PREFLIGHT"
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
        "format=duration,format_name,bit_rate:stream=index,codec_type,codec_name,profile,pix_fmt,width,height,r_frame_rate,avg_frame_rate,bit_rate,sample_rate,channels",
        "-of", "json", str(video)], capture_output=True, text=True, check=True)
    media = json.loads(probe.stdout)
    REPORT["media_probe"] = media
    streams = media.get("streams", [])
    videos = [x for x in streams if x.get("codec_type") == "video"]
    audios = [x for x in streams if x.get("codec_type") == "audio"]
    if len(videos) != 1: raise RuntimeError(f"Expected exactly one video stream; found {len(videos)}")
    v = videos[0]
    duration = float(media.get("format", {}).get("duration", 0) or 0)
    record("LOCAL_MEDIA_PREFLIGHT", "PASS", {"size_bytes": size, "sha256": digest,
        "duration_seconds": duration, "format": media.get("format"), "video": v,
        "audio_stream_count": len(audios), "audio": audios,
        "checks": {"portrait": int(v.get("height",0)) > int(v.get("width",0)),
                   "duration_5_to_180_seconds": 5 <= duration <= 180,
                   "h264": v.get("codec_name") == "h264", "audio_present": bool(audios)}})
    if int(v.get("height",0)) <= int(v.get("width",0)): raise RuntimeError("Media is not portrait.")
    if not 5 <= duration <= 180: raise RuntimeError(f"Media duration {duration:.2f}s is outside 5–180s.")
    normalized_video, normalized_media, atom_report = normalize_for_instagram(video)
    video = normalized_video
    size = video.stat().st_size
    hasher = hashlib.sha256()
    with video.open("rb") as media_file:
        for chunk in iter(lambda: media_file.read(1024 * 1024), b""):
            hasher.update(chunk)
    digest = hasher.hexdigest()
    REPORT["upload_file"] = {"name": video.name, "size_bytes": size, "sha256": digest,
                             "media_probe": normalized_media, "mp4_atoms": atom_report}
    record("INSTAGRAM_MEDIA_NORMALIZATION", "PASS", {
        "source_file": REPORT["media_file"], "upload_file": REPORT["upload_file"],
        "encoding": "H.264 yuv420p, AAC 48kHz stereo when audio exists, 30fps CFR, closed GOP, faststart, no edit lists"
    })
    script_files = list(pathlib.Path("recovered_reel").rglob("script.json"))
    if len(script_files) != 1: raise RuntimeError(f"Expected exactly one script.json; found {len(script_files)}")
    script = json.loads(script_files[0].read_text(encoding="utf-8"))
    caption = (str(script.get("caption","")).strip()+"\n\n"+" ".join(script.get("hashtags",[]))).strip()
    if not caption or len(caption) > 2200: raise RuntimeError(f"Instagram caption invalid; length={len(caption)}")
    REPORT["caption"] = {"length": len(caption), "sha256": hashlib.sha256(caption.encode()).hexdigest()}
    base = "https://graph.facebook.com/v27.0"
    session = requests.Session()
    session.headers.update({"User-Agent":"GOT-Instagram-Reel-Recovery-Diagnostics/1.0"})
    accounts = graph_get(session, base, "/me/accounts", token, fields="id,name,access_token,tasks", limit=100)
    pages = [p for p in accounts.get("data",[]) if str(p.get("id","")) == page_id]
    if len(pages) != 1: raise RuntimeError(f"Expected exactly one Facebook Page {page_id}; found {len(pages)}")
    page = pages[0]
    page_token = str(page.get("access_token","")).strip()
    if not page_token: raise RuntimeError("Meta returned no Page Access Token.")
    tasks = page.get("tasks") or []
    record("PAGE_TOKEN_AND_TASKS", "PASS", {"page_id":page_id, "page_name":page.get("name"),
        "tasks":tasks, "page_token_returned":bool(page_token)})
    if tasks and not any(str(x).upper() in {"CREATE_CONTENT","MANAGE"} for x in tasks):
        raise RuntimeError("Page token lacks CREATE_CONTENT/MANAGE task: "+str(tasks))
    STAGE = "PAGE_INSTAGRAM_LINK"
    linked, edge_errors = None, []
    for edge in ("instagram_business_account","connected_instagram_account"):
        try:
            result = graph_get(session, base, "/"+page_id, page_token, fields=f"{edge}{{id,username}}")
            account = result.get(edge) or {}
            if str(account.get("id","")) == ig_id and str(account.get("username","")).lower() == username:
                linked = account
                record("PAGE_INSTAGRAM_LINK", "PASS", {"edge":edge,"instagram_id":ig_id,"username":username})
                break
            edge_errors.append({"edge":edge,"returned_account":account})
        except Exception as exc: edge_errors.append({"edge":edge,"error":str(exc)[:1200]})
    if linked is None:
        record("PAGE_INSTAGRAM_LINK", "FAIL", {"edge_checks":edge_errors})
        raise RuntimeError(f"Facebook Page does not expose expected linked account @{username}")
    details = graph_get(session, base, "/"+ig_id, page_token, fields="id,username")
    record("INSTAGRAM_IDENTITY", "PASS", {"id":details.get("id"),"username":details.get("username")})
    STAGE = "CREATE_RESUMABLE_CONTAINER"
    start = request_checked(session, "POST", base+"/"+ig_id+"/media", stage="CREATE_RESUMABLE_CONTAINER",
        data={"media_type":"REELS","caption":caption,"share_to_feed":"true",
              "upload_type":"resumable","access_token":page_token}, timeout=(30,120))
    creation_id, upload_uri = str(start.get("id","")).strip(), str(start.get("uri","")).strip()
    parsed = urlsplit(upload_uri)
    REPORT["container"] = {"creation_id":creation_id, "upload_uri":{"scheme":parsed.scheme,
        "host":parsed.hostname,"path":parsed.path,"query_present":bool(parsed.query)}}
    save()
    if not creation_id or parsed.scheme != "https" or parsed.hostname != "rupload.facebook.com" or not parsed.path.startswith("/ig-api-upload/"):
        raise RuntimeError("Meta did not return a valid rupload.facebook.com upload URI.")
    # Match Meta's local-Reel binary-upload example: Page Access Token,
    # OAuth authorization, offset, file_size and application/octet-stream.
    # Let requests derive Content-Length from this real seekable file handle;
    # do not send a manually-computed Content-Length alongside a streamed body.
    headers = {"Authorization":"OAuth "+page_token, "offset":"0",
               "file_size":str(size), "Content-Type":"application/octet-stream"}
    STAGE = "BINARY_UPLOAD_RUPLOAD"
    with video.open("rb") as stream:
        stream.seek(0)
        start_position = stream.tell()
        actual_size = os.fstat(stream.fileno()).st_size
        if start_position != 0:
            raise RuntimeError("Binary upload stream did not start at byte offset 0.")
        if actual_size != size:
            raise RuntimeError(f"Binary upload file size changed: expected={size}, actual={actual_size}.")
        record("BINARY_UPLOAD_REQUEST_PREFLIGHT", "PASS", {
            "offset":0, "file_size_header":size, "actual_file_size":actual_size,
            "stream_position_before_send":start_position,
            "content_length_mode":"requests_auto_from_seekable_file",
            "manual_content_length_header":False,
            "content_type":headers["Content-Type"],
            "authorization_scheme":"OAuth",
            "token_source":"same Page Access Token used for container creation"
        })
        uploaded = request_checked(session, "POST", upload_uri, stage="BINARY_UPLOAD_RUPLOAD",
            data=stream, headers=headers, timeout=(30,1800))
        bytes_consumed = stream.tell()
    if bytes_consumed != size:
        raise RuntimeError(f"Binary upload stream position mismatch: expected={size}, consumed={bytes_consumed}.")
    if uploaded.get("success") is not True: raise RuntimeError("Binary upload did not return success=true.")
    record("BINARY_UPLOAD_RESULT","PASS",{"bytes_sent":size,"sha256":digest,"success":True})
    STAGE = "CONTAINER_PROCESSING"
    status = "UNKNOWN"
    for attempt in range(1,31):
        state = graph_get(session, base, "/"+creation_id, page_token, fields="status_code,status")
        status = str(state.get("status_code","UNKNOWN")).upper()
        record("CONTAINER_PROCESSING_POLL","PASS" if status=="FINISHED" else "WAIT",
               {"attempt":attempt,"max_attempts":30,"status_code":status,"status":state.get("status","")})
        if status == "FINISHED": break
        if status in {"ERROR","EXPIRED"}: raise RuntimeError("Container "+status+": "+str(state.get("status","")))
        if attempt < 30: time.sleep(10)
    if status != "FINISHED": raise RuntimeError("Container did not reach FINISHED within five minutes.")
    if test_only:
        record("TEST_UPLOAD_ONLY_STOP","PASS",{"container_reached":"FINISHED",
               "media_publish_called":False,"reel_published":False})
        print("TEST_UPLOAD_ONLY_COMPLETE_NOT_PUBLISHED")
        return
    STAGE = "MEDIA_PUBLISH"
    published = request_checked(session,"POST",base+"/"+ig_id+"/media_publish",stage="MEDIA_PUBLISH",
        data={"creation_id":creation_id,"access_token":page_token},timeout=(30,120))
    media_id = str(published.get("id","")).strip()
    if not media_id: raise RuntimeError("media_publish response had no media ID.")
    record("INSTAGRAM_MEDIA_PUBLISH","PASS",{"media_id":media_id})
    STAGE = "DUPLICATE_LEDGER"
    ledger_url = f"https://api.github.com/repos/{repo}/contents/data/instagram_recovery_published.json"
    gh_headers = {"Authorization":"Bearer "+os.environ["GH_TOKEN"],
        "Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}
    for attempt in range(3):
        current = requests.get(ledger_url,headers=gh_headers,params={"ref":"main"},timeout=30)
        if current.status_code == 404: ledger, sha = {"published":[]}, None
        else:
            current.raise_for_status()
            obj=current.json()
            ledger=json.loads(base64.b64decode(obj["content"]).decode("utf-8")); sha=obj["sha"]
        entries=ledger.setdefault("published",[])
        if any(str(x.get("artifact_id"))==artifact_id for x in entries):
            record("DUPLICATE_LEDGER","ALREADY_PRESENT",{"artifact_id":artifact_id}); break
        entries.append({"artifact_id":artifact_id,"source_run_id":os.environ["SOURCE_RUN_ID"],
            "instagram_media_id":media_id,"username":username,"topic":script.get("topic",""),
            "published_at":dt.datetime.now(dt.timezone.utc).isoformat()})
        payload={"message":"Record recovered Instagram Reel publication",
            "content":base64.b64encode(json.dumps(ledger,ensure_ascii=False,indent=2).encode()).decode(),
            "branch":"main"}
        if sha: payload["sha"]=sha
        update=requests.put(ledger_url,headers=gh_headers,json=payload,timeout=30)
        if update.status_code in (409,422) and attempt < 2:
            time.sleep(5); continue
        update.raise_for_status()
        record("DUPLICATE_LEDGER_SAVE","PASS",{"artifact_id":artifact_id}); break
    else: raise RuntimeError("Reel published but duplicate ledger save failed; do not retry this artifact.")
    print("INSTAGRAM_REEL_PUBLISHED:",media_id)

try:
    main()
except Exception as exc:
    REPORT["failure"]={"stage":STAGE,"exception_type":type(exc).__name__,"message":str(exc)[:3000]}
    record("FINAL_RESULT","FAIL",REPORT["failure"])
    print("INSTAGRAM_DIAGNOSTIC_FAILURE_STAGE:",STAGE)
    raise
else:
    record("FINAL_RESULT","PASS",{"test_upload_only":REPORT["test_upload_only"]})
finally:
    save()
