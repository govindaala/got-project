#!/usr/bin/env python3
"""GOT Live Relay: stream an authorized direct media URL to the configured YouTube channel.

This deliberately does not extract/download media from YouTube watch pages.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


YOUTUBE_SCOPE = "https://www.googleapis.com/auth/youtube"
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.ssyoutube.com", "ssyoutube.com"}


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--source-url", default=os.getenv("SOURCE_URL", ""))
    p.add_argument("--duration-minutes", type=int, default=int(os.getenv("DURATION_MINUTES", "90")))
    p.add_argument("--privacy", choices=("private", "unlisted", "public"), default=os.getenv("PRIVACY", "private"))
    p.add_argument("--title", default=os.getenv("STREAM_TITLE", "GOT Authorized Live Relay"))
    return p.parse_args()


def validate_source(url):
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or not host:
        raise ValueError("SOURCE_URL must be a direct http(s) media URL.")
    if host in YOUTUBE_HOSTS or host.endswith(".youtube.com") or host.endswith(".youtu.be"):
        raise ValueError("YouTube watch/short links are not accepted as media sources. Supply an authorized direct MP4/HLS media URL.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are not accepted.")
    return url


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


def create_stream(youtube):
    body = {
        "snippet": {"title": "GOT temporary relay stream"},
        "cdn": {
            "ingestionType": "rtmp",
            "resolution": "variable",
            "frameRate": "variable",
        },
        "contentDetails": {"isReusable": False},
    }
    result = youtube.liveStreams().insert(part="snippet,cdn,contentDetails", body=body).execute()
    ingestion = result.get("cdn", {}).get("ingestionInfo", {})
    address = ingestion.get("ingestionAddress")
    key = ingestion.get("streamName")
    if not address or not key:
        raise RuntimeError("YouTube did not return an RTMP ingestion endpoint.")
    return result["id"], address.rstrip("/") + "/" + key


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
    source = validate_source(args.source_url)

    youtube = youtube_client()
    print("YouTube OAuth: refreshed successfully.")
    broadcast_id = create_broadcast(youtube, args.title, args.privacy)
    print("Created YouTube broadcast:", broadcast_id)
    stream_id, rtmp_target = create_stream(youtube)
    print("Created temporary RTMP stream.")
    bind(youtube, broadcast_id, stream_id)
    print("Broadcast and stream bound.")

    command = [
        "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-re",
        "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "10",
        "-i", source,
        "-map", "0:v:0", "-map", "0:a:0?",
        "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "5000k",
        "-pix_fmt", "yuv420p", "-g", "120",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
        "-f", "flv", rtmp_target,
    ]
    print(f"Starting FFmpeg relay (maximum {args.duration_minutes} minutes).")
    proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_until_live(youtube, broadcast_id):
            raise RuntimeError("YouTube did not report the broadcast as LIVE within five minutes.")
        print("LIVE confirmed. Relay is running.")
        deadline = time.monotonic() + args.duration_minutes * 60
        while proc.poll() is None and time.monotonic() < deadline:
            time.sleep(5)
        if proc.poll() is None:
            print("Maximum duration reached; stopping FFmpeg.")
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        elif proc.returncode != 0:
            raise RuntimeError(f"FFmpeg exited with code {proc.returncode}. Check the source URL and media format.")
        else:
            print("Source media ended; stopping relay.")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        complete_broadcast(youtube, broadcast_id)
        print("Temporary runner files will be discarded when the GitHub Actions job ends.")

    print("GOT relay finished.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Avoid printing source URLs or OAuth data, which may contain secrets.
        print("GOT LIVE RELAY FAILED:", type(exc).__name__, str(exc)[:300], file=sys.stderr)
        sys.exit(1)
