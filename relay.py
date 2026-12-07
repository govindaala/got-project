#!/usr/bin/env python3
"""GOT Live Relay: resolve YouTube URLs through an admin-maintained authorized feed map."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse, parse_qs

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


YOUTUBE_SCOPE = "https://www.googleapis.com/auth/youtube"
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--youtube-url", default=os.getenv("YOUTUBE_URL", ""))
    p.add_argument("--media-url", default=os.getenv("MEDIA_URL", ""))
    p.add_argument("--duration-minutes", type=int, default=int(os.getenv("DURATION_MINUTES", "90")))
    p.add_argument("--privacy", choices=("private", "unlisted", "public"), default=os.getenv("PRIVACY", "private"))
    p.add_argument("--title", default=os.getenv("STREAM_TITLE", "GOT Authorized Live Relay"))
    return p.parse_args()


def validate_direct_media_url(source):
    parsed = urlparse(source.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or not host:
        raise ValueError("Enter a direct HTTP(S) media URL, not a YouTube watch-page URL.")
    if host in YOUTUBE_HOSTS or host.endswith(".youtube.com"):
        raise ValueError("A YouTube watch/live page is not a direct media source. Use an authorized MP4 or HLS URL.")
    if parsed.username or parsed.password:
        raise ValueError("Media URLs must not contain embedded credentials.")
    return source.strip()


def extract_video_id(url):
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or not host:
        raise ValueError("Paste a valid YouTube video URL.")
    if host not in YOUTUBE_HOSTS and not host.endswith(".youtube.com"):
        raise ValueError("Only YouTube video links are accepted.")
    video_id = ""
    if host == "youtu.be":
        video_id = parsed.path.strip("/").split("/")[0]
    elif parsed.path == "/watch":
        video_id = parse_qs(parsed.query).get("v", [""])[0]
    else:
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live"):
            video_id = parts[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
        raise ValueError("Could not identify a video ID in that YouTube URL.")
    return video_id


def resolve_approved_source(youtube_url):
    video_id = extract_video_id(youtube_url)
    raw_map = os.getenv("APPROVED_YOUTUBE_FEEDS_JSON", "").strip()
    if not raw_map:
        raise RuntimeError("YouTube link accepted, but APPROVED_YOUTUBE_FEEDS_JSON is not configured.")
    try:
        feed_map = json.loads(raw_map)
    except json.JSONDecodeError:
        raise RuntimeError("APPROVED_YOUTUBE_FEEDS_JSON is not valid JSON.")
    source = feed_map.get(video_id)
    if not isinstance(source, str) or not source.strip():
        raise RuntimeError("YouTube link accepted, but no authorized media feed is registered for this video ID.")
    parsed = urlparse(source.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or not host or host in YOUTUBE_HOSTS or host.endswith(".youtube.com"):
        raise RuntimeError("Registered feed must be an authorized direct HTTP(S) media URL.")
    if parsed.username or parsed.password:
        raise RuntimeError("Registered feed URLs must not contain embedded credentials.")
    print("YouTube video URL validated; authorized feed mapping found.")
    return source.strip()


def open_youtube_in_virtual_browser(youtube_url):
    """Play an authorized YouTube page in Chromium; capture its rendered screen/audio."""
    extract_video_id(youtube_url)  # Validate the URL before opening a browser.
    print("Starting virtual Chromium browser...")
    manager = sync_playwright().start()
    browser = None
    try:
        browser = manager.chromium.launch(
            headless=False,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--autoplay-policy=no-user-gesture-required",
                "--kiosk",
                "--disable-infobars",
                "--no-first-run",
            ],
            env={**os.environ, "PULSE_SINK": "got_sink"},
        )
        page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
        page.goto(youtube_url, wait_until="domcontentloaded", timeout=90000)
        print("YouTube page opened; waiting for normal browser playback...")
        page.locator("video").first.wait_for(state="visible", timeout=90000)
        # Ask the page's normal HTML video element to play; this does not extract
        # media URLs, use cookies, or bypass DRM/access restrictions.
        try:
            page.locator("video").first.evaluate("(v) => v.play()")
        except Exception:
            pass
        page.wait_for_function(
            """() => {
                const v = document.querySelector('video');
                return !!v && !v.paused && v.readyState >= 2 && v.currentTime > 2;
            }""",
            timeout=120000,
        )
        first_time = page.locator("video").first.evaluate("(v) => v.currentTime")
        page.wait_for_function(
            "(t) => { const v = document.querySelector('video'); return !!v && v.currentTime > t + 3; }",
            arg=first_time,
            timeout=30000,
        )
        print("Browser playback confirmed. Virtual screen and audio are ready.")
        return manager, browser, page
    except Exception:
        try:
            if browser:
                browser.close()
        finally:
            manager.stop()
        raise


def close_virtual_browser(manager, browser):
    try:
        if browser:
            browser.close()
    finally:
        if manager:
            manager.stop()


def youtube_client():
    client_raw = os.getenv("YT_CLIENT_SECRETS_JSON", "").strip()
    refresh_token = os.getenv("YT_TOKEN", "").strip()
    token_json_raw = os.getenv("YT_TOKEN_JSON", "").strip()

    if token_json_raw:
        try:
            token_data = json.loads(token_json_raw)
            refresh_token = token_data.get("refresh_token") or refresh_token
        except Exception:
            pass
    if not client_raw or not refresh_token:
        raise RuntimeError("Missing GitHub Environment secrets JSON1 and YT_TOKEN.")
    client_data = json.loads(client_raw)
    client = client_data.get("installed") or client_data.get("web") or {}
    if not all(client.get(k) for k in ("client_id", "client_secret")):
        raise RuntimeError("JSON1 is not a valid Google OAuth client JSON.")
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=client.get("token_uri", "https://oauth2.googleapis.com/token"),
        client_id=client["client_id"],
        client_secret=client["client_secret"],
        scopes=[YOUTUBE_SCOPE],
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def create_broadcast(youtube, title, privacy):
    start = (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(timespec="seconds").replace("+00:00", "Z")
    body = {
        "snippet": {"title": title[:100], "scheduledStartTime": start},
        "status": {"privacyStatus": privacy},
        "contentDetails": {
            "enableAutoStart": True,
            "enableAutoStop": True,
            "enableDvr": False,
            "recordFromStart": True,
            "latencyPreference": "normal",
        },
    }
    result = youtube.liveBroadcasts().insert(part="snippet,status,contentDetails", body=body).execute()
    return result["id"]


def create_or_reuse_stream(youtube):
    """Find the dedicated reusable RTMP stream; create it once if absent."""
    stream_title = "GOT Permanent Reusable Stream"
    listed = youtube.liveStreams().list(
        part="id,snippet,cdn,contentDetails",
        mine=True,
        maxResults=50,
    ).execute().get("items", [])

    reusable = next(
        (
            item for item in listed
            if item.get("snippet", {}).get("title") == stream_title
            and item.get("contentDetails", {}).get("isReusable") is True
        ),
        None,
    )

    if reusable is None:
        body = {
            "snippet": {"title": stream_title},
            "cdn": {
                "ingestionType": "rtmp",
                "resolution": "variable",
                "frameRate": "variable",
            },
            "contentDetails": {"isReusable": True},
        }
        reusable = youtube.liveStreams().insert(
            part="snippet,cdn,contentDetails",
            body=body,
        ).execute()
        print("Created the reusable YouTube RTMP stream.")
    else:
        print("Reusing the existing YouTube RTMP stream.")

    ingestion = reusable.get("cdn", {}).get("ingestionInfo", {})
    address = ingestion.get("ingestionAddress")
    key = ingestion.get("streamName")
    if not address or not key:
        raise RuntimeError(
            "YouTube did not return the reusable RTMP ingestion endpoint/key. "
            "Check YouTube Live API permissions and stream readiness."
        )
    # Never log the RTMP key or the combined target URL.
    return reusable["id"], address.rstrip("/") + "/" + key


def bind(youtube, broadcast_id, stream_id):
    youtube.liveBroadcasts().bind(
        part="id,contentDetails",
        id=broadcast_id,
        streamId=stream_id,
    ).execute()


def wait_until_live(youtube, broadcast_id, timeout=300):
    deadline = time.time() + timeout
    while time.time() < deadline:
        item = youtube.liveBroadcasts().list(
            part="status",
            id=broadcast_id,
        ).execute().get("items", [])
        if item:
            state = item[0].get("status", {}).get("lifeCycleStatus")
            print("YouTube broadcast state:", state)
            if state == "live":
                return True
            if state in ("complete", "revoked", "error"):
                return False
        time.sleep(10)
    return False


def complete_broadcast(youtube, broadcast_id):
    try:
        youtube.liveBroadcasts().transition(
            broadcastStatus="complete",
            id=broadcast_id,
            part="id,status",
        ).execute()
        print("YouTube broadcast marked complete.")
    except HttpError as exc:
        # Auto-stop may already have completed it after FFmpeg disconnected.
        print("Broadcast completion response:", exc.resp.status)


def main():
    args = parse_args()
    if not 1 <= args.duration_minutes <= 90:
        raise SystemExit("DURATION_MINUTES must be between 1 and 90.")
    if not args.youtube_url.strip():
        raise SystemExit("Paste a YouTube watch/live URL in the workflow input.")

    # Start and verify ordinary browser playback before creating a broadcast.
    manager, browser, page = open_youtube_in_virtual_browser(args.youtube_url)
    youtube = None
    broadcast_id = None
    proc = None
    try:
        youtube = youtube_client()
        print("YouTube OAuth: refreshed successfully.")
        broadcast_id = create_broadcast(youtube, args.title, args.privacy)
        print("Created YouTube broadcast:", broadcast_id)
        stream_id, rtmp_target = create_or_reuse_stream(youtube)
        print("Created temporary RTMP stream.")
        bind(youtube, broadcast_id, stream_id)
        print("Broadcast and stream bound.")

        command = [
            "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "warning",
            "-thread_queue_size", "1024",
            "-f", "x11grab", "-framerate", "30", "-video_size", "1280x720",
            "-i", ":99.0",
            "-thread_queue_size", "1024",
            "-f", "pulse", "-i", "got_sink.monitor",
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
            "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "5000k",
            "-pix_fmt", "yuv420p", "-g", "60",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            "-f", "flv", rtmp_target,
        ]
        print(f"Capturing the browser screen and audio (maximum {args.duration_minutes} minutes).")
        proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if not wait_until_live(youtube, broadcast_id):
            raise RuntimeError("YouTube did not report the broadcast as LIVE within five minutes.")
        print("LIVE confirmed. Browser screen and audio are being relayed.")
        deadline = time.monotonic() + args.duration_minutes * 60
        while proc.poll() is None and time.monotonic() < deadline:
            time.sleep(5)
        if proc.poll() is None:
            print("Maximum duration reached; stopping capture.")
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        elif proc.returncode != 0:
            details = ""
            if proc.stderr:
                details = proc.stderr.read(1200)
            raise RuntimeError("FFmpeg capture failed. " + details[:900])
        else:
            print("Screen capture process ended.")
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if youtube and broadcast_id:
            complete_broadcast(youtube, broadcast_id)
        close_virtual_browser(manager, browser)
        print("Virtual browser and runner resources closed.")

    print("GOT browser screen relay finished.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Avoid printing source URLs or OAuth data, which may contain secrets.
        print("GOT LIVE RELAY FAILED:", type(exc).__name__, str(exc)[:300], file=sys.stderr)
        sys.exit(1)
