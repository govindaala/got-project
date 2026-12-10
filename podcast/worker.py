#!/usr/bin/env python3
"""GOT AI Podcast worker: Gemini host + NVIDIA guest + Exa research + dual-platform RTMP."""
import argparse
import base64
import json
import os
import queue
import random
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

ROOT = Path(__file__).resolve().parent.parent
GRAPH = "https://graph.facebook.com/v27.0"
NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def need(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Required secret/configuration is missing: {name}")
    return value


def post_with_retry(url, *, headers=None, json=None, timeout=90, label="API", attempts=4):
    """Retry only transient failures from read-only generation/search POST endpoints."""
    for attempt in range(1, attempts + 1):
        try:
            response = requests.post(url, headers=headers, json=json, timeout=timeout)
            retryable = response.status_code in (408, 429) or response.status_code >= 500
            if not retryable:
                return response
            if attempt == attempts:
                detail = (response.text or "")[:1200].replace("\\n", " ")
                print(f"{label}_FINAL_HTTP_ERROR: HTTP {response.status_code}; {detail}", flush=True)
                return response
            retry_after = response.headers.get("Retry-After", "")
            try:
                delay = min(float(retry_after), 30.0) if retry_after else min(2 ** attempt, 20) + random.random()
            except ValueError:
                delay = min(2 ** attempt, 20) + random.random()
            print(f"{label}_RETRY: HTTP {response.status_code}; attempt {attempt}/{attempts}; waiting {delay:.1f}s", flush=True)
            time.sleep(delay)
        except requests.exceptions.RequestException as exc:
            if attempt == attempts:
                raise
            delay = min(2 ** attempt, 20) + random.random()
            print(f"{label}_RETRY: {type(exc).__name__}; attempt {attempt}/{attempts}; waiting {delay:.1f}s", flush=True)
            time.sleep(delay)
    raise RuntimeError(label + " request failed after retries.")


def exa_search(query, count=5):
    key = need("EXA_API_KEY")
    response = post_with_retry(
        "https://api.exa.ai/search",
        headers={"x-api-key": key, "Content-Type": "application/json"},
        json={"query": query, "type": "auto", "numResults": count,
              "contents": {"text": {"maxCharacters": 1800}}},
        timeout=35,
    )
    response.raise_for_status()
    items = response.json().get("results", [])
    return [{"title": x.get("title", ""), "url": x.get("url", ""),
             "text": (x.get("text") or "")[:1800]} for x in items]


def gemini_text(prompt, history):
    key = need("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    contents = []
    for item in history[-12:]:
        contents.append({"role": "user" if item["speaker"] == "NVIDIA" else "model",
                         "parts": [{"text": item["text"]}]})
    contents.append({"role": "user", "parts": [{"text": prompt}]})
    response = post_with_retry(
        GEMINI_URL.format(model=model) + "?key=" + key,
        json={"contents": contents,
              "generationConfig": {"temperature": 0.8, "responseMimeType": "application/json"}},
        timeout=90,
    )
    response.raise_for_status()
    data = response.json()
    return data["candidates"][0]["content"]["parts"][0]["text"]


def nvidia_text(prompt, history):
    key = need("NVIDIA_API_KEY")
    model = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3.5-bolt-e4b")
    messages = [{"role": "system", "content":
        "आप हिंदी पॉडकास्ट में स्वतंत्र गेस्ट हैं। तथ्य और तर्क दें, होस्ट से असहमत हो सकते हैं। "
        "हर बार 90-150 शब्द बोलें। केवल JSON लौटाएं: "
        '{"speech":"बोले जाने वाले शब्द","search_query":""}। '
        "यदि ताजा तथ्य चाहिए तो search_query में छोटा Exa खोज प्रश्न दें, अन्यथा खाली रखें।"}]
    for item in history[-12:]:
        messages.append({"role": "assistant" if item["speaker"] == "NVIDIA" else "user",
                         "content": item["text"]})
    messages.append({"role": "user", "content": prompt})
    response = post_with_retry(
        NVIDIA_URL,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        json={"model": model, "messages": messages, "temperature": 0.8, "max_tokens": 420},
        timeout=90,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]


def parse_turn(raw):
    text = (raw or "").strip()
    text = re.sub(r"^\s*```(?:json)?|\s*```\s*$", "", text, flags=re.I)
    try:
        data = json.loads(text)
        speech = str(data.get("speech", "")).strip()
        search_query = str(data.get("search_query", "")).strip()
        if speech:
            return speech, search_query
    except Exception:
        pass
    return text[:1800], ""


def make_turn(speaker, topic, history, research):
    rules_path = Path(__file__).with_name("PODCAST_PROMPT.md")
    editorial_rules = rules_path.read_text(encoding="utf-8") if rules_path.exists() else ""
    if speaker == "GEMINI":
        instruction = (
            "आप इस हिंदी AI पॉडकास्ट के होस्ट हैं। विषय: " + topic + ". "
            "अभी तक की चर्चा और रिसर्च का उपयोग करें। NVIDIA से सीधे बात करें, "
            "एक स्पष्ट सवाल/प्रतितर्क उठाएं और चर्चा आगे बढ़ाएं। 90-150 शब्द बोलें। "
            "केवल JSON: {\"speech\":\"...\",\"search_query\":\"\"}. "
            "नए/बदलते तथ्य चाहिए तो search_query दें, वरना खाली रखें।\nसंपादकीय नियम:\n" + editorial_rules + "\nरिसर्च:\n" + research
        )
        raw = gemini_text(instruction, history)
    else:
        instruction = (
            "विषय: " + topic + ". होस्ट Gemini की पिछली बात का सीधा जवाब दें। "
            "स्वतंत्र राय रखें, जरूरत पर असहमति जताएं और उदाहरण दें। 90-150 शब्द।\n"
            "संपादकीय नियम:\n" + editorial_rules + "\nउपलब्ध रिसर्च:\n" + research
        )
        raw = nvidia_text(instruction, history)
    speech, search_query = parse_turn(raw)
    if search_query:
        results = exa_search(search_query, 4)
        fresh = json.dumps(results, ensure_ascii=False)
        followup = ("इस नई रिसर्च को ध्यान में रखकर अपना अगला मौखिक उत्तर दें। "
                    "केवल बोले जाने वाले हिंदी शब्द दें; JSON नहीं।\n" + fresh)
        if speaker == "GEMINI":
            speech = parse_turn(gemini_text(followup, history + [{"speaker": speaker, "text": speech}]))[0]
        else:
            speech = parse_turn(nvidia_text(followup, history + [{"speaker": speaker, "text": speech}]))[0]
    return speech


def tts_wav(text, voice):
    key = need("GEMINI_API_KEY")
    model = os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts")
    url = GEMINI_URL.format(model=model) + "?key=" + key
    payload = {
        "contents": [{"role": "user", "parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}
        }
    }
    response = post_with_retry(url, json=payload, timeout=120, label="GEMINI_TTS")
    response.raise_for_status()
    parts = response.json()["candidates"][0]["content"]["parts"]
    audio = next((p.get("inlineData", {}).get("data") for p in parts
                  if p.get("inlineData", {}).get("data")), None)
    if not audio:
        raise RuntimeError("Gemini TTS returned no audio bytes.")
    return base64.b64decode(audio)


def wav_to_pcm(wav_bytes):
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
         "-f", "s16le", "-ar", "48000", "-ac", "2", "pipe:1"],
        input=wav_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    )
    return proc.stdout


class AudioPipe:
    def __init__(self, process):
        self.process = process
        self.items = queue.Queue(maxsize=1200)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._write, daemon=True)
        self.thread.start()

    def _write(self):
        silence = b"\x00" * 3840  # 20 ms, 48 kHz, stereo, 16-bit
        while True:
            try:
                chunk = self.items.get(timeout=0.02)
            except queue.Empty:
                if self.stop.is_set():
                    break
                chunk = silence
            if chunk is None:
                break
            try:
                self.process.stdin.write(chunk)
                self.process.stdin.flush()
            except (BrokenPipeError, OSError):
                self.stop.set()
                break

    def add(self, pcm):
        frame = 3840
        for offset in range(0, len(pcm), frame):
            self.items.put(pcm[offset:offset + frame].ljust(frame, b"\x00"))

    def close(self):
        self.stop.set()
        # Drain queued speech before closing the encoder input.
        try:
            self.items.put_nowait(None)
        except queue.Full:
            # The writer will drain the bounded queue, then exit on stop.
            pass
        self.thread.join(timeout=30)
        try:
            self.process.stdin.close()
        except Exception:
            pass


def youtube_client():
    client_raw = need("YT_CLIENT_SECRETS_JSON")
    token_raw = os.getenv("YT_TOKEN_JSON", "").strip()
    refresh = os.getenv("YT_TOKEN", "").strip()
    token = {}
    if token_raw:
        try:
            token = json.loads(token_raw)
            refresh = token.get("refresh_token") or refresh
        except json.JSONDecodeError:
            pass
    client_data = json.loads(client_raw)
    client = client_data.get("installed") or client_data.get("web") or client_data
    if not refresh:
        raise RuntimeError("YT_TOKEN or YT_TOKEN_JSON refresh_token is required.")
    creds = Credentials(
        token=token.get("token"), refresh_token=refresh,
        token_uri=token.get("token_uri") or client.get("token_uri") or "https://oauth2.googleapis.com/token",
        client_id=token.get("client_id") or client.get("client_id"),
        client_secret=token.get("client_secret") or client.get("client_secret"),
        scopes=["https://www.googleapis.com/auth/youtube"],
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def start_youtube(title, description):
    yt = youtube_client()
    start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 120))
    broadcast = yt.liveBroadcasts().insert(
        part="snippet,status,contentDetails",
        body={"snippet": {"title": title[:100], "description": description[:5000],
                          "scheduledStartTime": start, "categoryId": "28"},
              "status": {"privacyStatus": os.getenv("YOUTUBE_PRIVACY", "public")},
              "contentDetails": {"enableAutoStart": True, "enableAutoStop": True,
                                 "latencyPreference": "low"}}).execute()
    streams = yt.liveStreams().list(part="id,snippet,cdn,contentDetails", mine=True, maxResults=50).execute().get("items", [])
    stream = next((s for s in streams if s.get("snippet", {}).get("title") == "GOT AI Podcast Reusable Stream"
                   and s.get("contentDetails", {}).get("isReusable")), None)
    if not stream:
        stream = yt.liveStreams().insert(
            part="snippet,cdn,contentDetails",
            body={"snippet": {"title": "GOT AI Podcast Reusable Stream"},
                  "cdn": {"ingestionType": "rtmp", "resolution": "variable", "frameRate": "variable"},
                  "contentDetails": {"isReusable": True}}).execute()
    ingestion = stream["cdn"]["ingestionInfo"]
    target = ingestion["ingestionAddress"].rstrip("/") + "/" + ingestion["streamName"]
    yt.liveBroadcasts().bind(part="id,contentDetails", id=broadcast["id"], streamId=stream["id"]).execute()
    return yt, broadcast["id"], target


def graph_request(method, path, token, **params):
    response = requests.request(method, GRAPH + path, params={"access_token": token, **params},
                                timeout=35)
    data = response.json()
    if not response.ok or "error" in data:
        err = data.get("error", {})
        raise RuntimeError(f"Meta API {response.status_code}: {err.get('message', 'request failed')} (code {err.get('code')})")
    return data


def select_target_page(pages, target_page_id):
    """Return only the explicitly configured Page; never fall back to another Page."""
    return next((p for p in pages if str(p.get("id", "")) == str(target_page_id)), None)


def facebook_pages(title, description):
    """Create exactly one Page Live object; never fan out to every manageable Page."""
    user_token = need("FB_TOKEN")
    target_page_id = need("FACEBOOK_PAGE_ID")
    pages = []
    url = GRAPH + "/me/accounts"
    params = {"fields": "id,name,access_token,tasks", "limit": 100, "access_token": user_token}
    while url:
        response = requests.get(url, params=params, timeout=35)
        data = response.json()
        if not response.ok or "error" in data:
            raise RuntimeError("Could not discover Facebook Pages. Check FB_TOKEN and Page permissions.")
        pages.extend(data.get("data", []))
        url = data.get("paging", {}).get("next")
        params = None
    page = select_target_page(pages, target_page_id)
    if not page:
        raise RuntimeError("Configured FACEBOOK_PAGE_ID was not found in /me/accounts; no other Page will be used.")
    pid, pname, token = page.get("id"), page.get("name", "Unnamed Page"), page.get("access_token")
    if not token:
        raise RuntimeError("The selected Facebook Page has no Page access token.")
    live = graph_request("POST", f"/{pid}/live_videos", token,
                         title=title[:254], description=description[:5000],
                         status="LIVE_NOW", stream_type="REGULAR")
    ingest = live.get("secure_stream_url") or live.get("stream_url")
    if not ingest:
        raise RuntimeError("Meta did not return an RTMP ingest URL for the selected Page.")
    print(f"FACEBOOK_PAGE_READY: {pname} ({pid})")
    return [{"name": pname, "id": pid, "live_id": live["id"], "url": ingest, "page_token": token}]


def make_cover(path, topic):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (1280, 720))
    px = img.load()
    for y in range(720):
        for x in range(1280):
            px[x, y] = (5 + int(9*x/1280), 12 + int(12*y/720), 34 + int(24*x/1280))
    draw = ImageDraw.Draw(img)
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    hindi_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
    font = ImageFont.truetype(font_path, 56)
    small = ImageFont.truetype(font_path, 34)
    hindi = ImageFont.truetype(hindi_path, 34) if Path(hindi_path).exists() else small
    draw.rounded_rectangle((35, 35, 1245, 685), radius=32, outline=(0, 185, 255), width=5)
    draw.text((75, 90), "GEMINI  •  HOST", font=small, fill=(90, 190, 255))
    draw.text((790, 90), "NVIDIA  •  GUEST", font=small, fill=(120, 235, 100))
    draw.line((640, 150, 640, 560), fill=(70, 95, 140), width=3)
    draw.text((80, 260), "AI PODCAST", font=font, fill="white")
    draw.text((80, 350), "LIVE DEBATE", font=small, fill=(255, 205, 40))
    draw.text((80, 450), topic[:42], font=hindi, fill="white")
    draw.text((80, 610), "FACEBOOK PAGES  •  LIVE PODCAST", font=small, fill=(210, 225, 255))
    img.save(path)


def build_ffmpeg_command(targets, cover_path):
    """Build independent FLV outputs; avoid tee-muxer parsing and auto-map ambiguity."""
    if not targets:
        raise RuntimeError("At least one live output is required.")
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "warning",
        "-re", "-loop", "1", "-framerate", "30", "-i", str(cover_path),
        "-thread_queue_size", "512", "-f", "s16le", "-ar", "48000", "-ac", "2", "-i", "pipe:0",
        "-vf", "scale=1280:720,fps=30,format=yuv420p",
    ]
    for target in targets:
        command.extend([
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
            "-b:v", "2200k", "-maxrate", "2200k", "-bufsize", "4400k", "-g", "60",
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
            "-f", "flv", target,
        ])
    return command


def _drain_ffmpeg_stderr(pipe):
    for raw_line in iter(pipe.readline, b""):
        line = raw_line.decode("utf-8", errors="replace")
        # FFmpeg includes the full RTMP URL (including its stream key) in some errors.
        line = re.sub(r"(?i)rtmps?://[^\\s|]+", "[REDACTED_RTMP_URL]", line)
        print("FFMPEG: " + line.rstrip(), flush=True)


def start_ffmpeg(targets, cover_path):
    command = build_ffmpeg_command(targets, cover_path)
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE, bufsize=0,
    )
    reader = threading.Thread(target=_drain_ffmpeg_stderr, args=(process.stderr,), daemon=True)
    reader.start()
    process._stderr_reader = reader
    return process


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--topic", default="आर्टिफिशियल इंटेलिजेंस भविष्य के लिए क्यों खतरनाक है?")
    parser.add_argument("--duration-minutes", type=int, default=15)
    parser.add_argument("--turns", type=int, default=4, help="Dry-run turns")
    parser.add_argument("--go-live", action="store_true", help="Actually create broadcasts and stream.")
    args = parser.parse_args()
    if not 1 <= args.duration_minutes <= 180:
        raise ValueError("duration-minutes must be between 1 and 180.")
    title = "AI Podcast: " + args.topic
    print("PODCAST_TOPIC: " + args.topic)
    research = json.dumps(exa_search(args.topic, 5), ensure_ascii=False)
    history = []
    live_proc = None
    audio_pipe = None
    yt = None
    broadcast_id = None
    page_targets = []
    test_audio_dir = ROOT / "podcast_test_output"
    try:
        if args.go_live:
            # Validate both voices before creating any public broadcasts.
            tts_wav("नमस्कार, आज की चर्चा में आपका स्वागत है।", os.getenv("GEMINI_HOST_VOICE", "Kore"))
            tts_wav("धन्यवाद, मैं इस विषय पर अलग दृष्टिकोण रखता हूँ।", os.getenv("NVIDIA_GUEST_VOICE", "Puck"))

            # Facebook Pages are the required primary destination.
            page_targets = facebook_pages(title, "Gemini और NVIDIA के बीच AI के भविष्य पर हिंदी लाइव चर्चा।")
            targets = [p["url"] for p in page_targets]

            # YouTube is strictly optional: missing/expired credentials or API errors
            # must never prevent the Facebook broadcast from proceeding.
            yt_config_present = all(os.getenv(name, "").strip() for name in
                                    ("YT_CLIENT_SECRETS_JSON",)) and (
                bool(os.getenv("YT_TOKEN", "").strip()) or bool(os.getenv("YT_TOKEN_JSON", "").strip())
            )
            if yt_config_present:
                try:
                    yt, broadcast_id, youtube_target = start_youtube(
                        title, "Gemini host and NVIDIA guest. रिसर्च-आधारित हिंदी चर्चा।"
                    )
                    targets.append(youtube_target)
                    print("YOUTUBE_READY: Optional YouTube output enabled")
                except Exception as exc:
                    yt = None
                    broadcast_id = None
                    print("YOUTUBE_SKIPPED: " + type(exc).__name__ + ": " + str(exc))
            else:
                print("YOUTUBE_SKIPPED: Optional YouTube credentials are not configured")

            cover = ROOT / "podcast" / "live_cover.png"
            make_cover(cover, args.topic)
            live_proc = start_ffmpeg(targets, cover)
            time.sleep(2)
            if live_proc.poll() is not None:
                raise RuntimeError(f"FFmpeg exited during startup (exit code {live_proc.returncode}); no live stream is running.")
            audio_pipe = AudioPipe(live_proc)
            print(f"LIVE_OUTPUTS_READY: Facebook Page={page_targets[0]['name']}; YouTube={'enabled' if yt else 'skipped'}")
        else:
            print("DRY_RUN: No Facebook/YouTube broadcast will be created.")
        start_time = time.monotonic()
        turn = 0
        while True:
            if args.go_live and time.monotonic() - start_time >= args.duration_minutes * 60:
                break
            if not args.go_live and turn >= args.turns:
                break
            speaker = "GEMINI" if turn % 2 == 0 else "NVIDIA"
            speech = make_turn(speaker, args.topic, history, research)
            if not speech:
                raise RuntimeError(speaker + " returned an empty turn.")
            print(f"\n{speaker}: {speech}", flush=True)
            history.append({"speaker": speaker, "text": speech})
            if args.go_live:
                if live_proc.poll() is not None:
                    raise RuntimeError(f"FFmpeg stopped unexpectedly (exit code {live_proc.returncode}); ending podcast.")
                voice = os.getenv("GEMINI_HOST_VOICE", "Kore") if speaker == "GEMINI" else os.getenv("NVIDIA_GUEST_VOICE", "Puck")
                audio_pipe.add(wav_to_pcm(tts_wav(speech, voice)))
                if live_proc.poll() is not None:
                    raise RuntimeError(f"FFmpeg stopped unexpectedly (exit code {live_proc.returncode}); ending podcast.")
            turn += 1
        print(f"PODCAST_TURNS_COMPLETED: {turn}")
        if not args.go_live:
            # Generate short voice samples so the first dry-run validates actual TTS access too.
            test_audio_dir.mkdir(parents=True, exist_ok=True)
            for speaker, voice in (
                ("GEMINI_HOST", os.getenv("GEMINI_HOST_VOICE", "Kore")),
                ("NVIDIA_GUEST", os.getenv("NVIDIA_GUEST_VOICE", "Puck")),
            ):
                sample = next((x["text"] for x in history
                               if x["speaker"] == ("GEMINI" if speaker == "GEMINI_HOST" else "NVIDIA")), "")
                if not sample:
                    raise RuntimeError("No sample text generated for " + speaker)
                audio = tts_wav(sample[:700], voice)
                output = test_audio_dir / (speaker.lower() + ".wav")
                output.write_bytes(audio)
                print(f"TTS_SAMPLE_READY: {output.name} ({len(audio)} bytes)")
    finally:
        if audio_pipe:
            audio_pipe.close()
        if live_proc:
            try:
                live_proc.terminate()
                live_proc.wait(timeout=15)
            except Exception:
                live_proc.kill()
        if yt and broadcast_id:
            try:
                yt.liveBroadcasts().transition(broadcastStatus="complete", id=broadcast_id, part="status").execute()
            except Exception as exc:
                print("YOUTUBE_COMPLETE_WARNING: " + type(exc).__name__)
        for page in page_targets:
            try:
                graph_request("POST", "/" + page["live_id"], page["page_token"], end_live_video="true")
            except Exception as exc:
                print("FACEBOOK_END_WARNING: " + page["name"] + ": " + str(exc))
    print("PODCAST_WORKER_FINISHED")


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        print("PODCAST_WORKER_FAILED: " + type(exc).__name__ + ": " + str(exc), file=sys.stderr, flush=True)
        sys.exit(1)
