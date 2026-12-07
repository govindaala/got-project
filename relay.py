#!/usr/bin/env python3
"""GOT Live Relay — Browser screen + audio capture to YouTube Live."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse, parse_qs

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from playwright.sync_api import sync_playwright

YOUTUBE_SCOPE = "https://www.googleapis.com/auth/youtube"
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


def parse_args():
    p = argparse.ArgumentParser(description="GOT Browser Screen Live Relay")
    p.add_argument("--youtube-url", default=os.getenv("YOUTUBE_URL", ""))
    p.add_argument(
        "--duration-minutes",
        type=int,
        default=int(os.getenv("DURATION_MINUTES", "90")),
    )
    p.add_argument(
        "--privacy",
        choices=("private", "unlisted", "public"),
        default=os.getenv("PRIVACY", "private"),
    )
    p.add_argument(
        "--title",
        default=os.getenv("STREAM_TITLE", "GOT Browser Live Relay"),
    )
    return p.parse_args()


def extract_video_id(url: str) -> str:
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
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live"):
            video_id = parts[1]

    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
        raise ValueError("Could not identify a video ID in that YouTube URL.")
    return video_id


def dismiss_youtube_overlays(page, max_rounds: int = 8):
    """Clear consent banners and skippable ads. Not a bot-check bypass."""
    consent_selectors = [
        "button:has-text('Accept all')",
        "button:has-text('Accept All')",
        "button:has-text('I agree')",
        "button:has-text('Agree')",
        "button:has-text('Got it')",
        "button:has-text('No thanks')",
        "button[aria-label='Accept the use of cookies and other data for the purposes described']",
        "tp-yt-paper-button:has-text('Accept all')",
        "#intro-popup button",
    ]
    skip_ad_selectors = [
        "button.ytp-ad-skip-button",
        "button.ytp-ad-skip-button-modern",
        ".ytp-ad-skip-button-container button",
        "button:has-text('Skip')",
        "button:has-text('Skip Ad')",
        "button:has-text('Skip ads')",
    ]

    for _ in range(max_rounds):
        clicked = False
        for sel in consent_selectors + skip_ad_selectors:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible(timeout=500):
                    loc.click(timeout=1500)
                    print(f"Clicked overlay control: {sel}", flush=True)
                    page.wait_for_timeout(800)
                    clicked = True
                    break
            except Exception:
                continue
        if not clicked:
            break


def detect_blocking_wall(page):
    """Return a short reason if YouTube is blocking automated playback."""
    body_text = ""
    try:
        body_text = (page.locator("body").inner_text(timeout=3000) or "")[:4000].lower()
    except Exception:
        pass

    checks = [
        ("sign in to confirm", "YouTube bot/sign-in confirmation wall"),
        ("confirm you're not a bot", "YouTube bot confirmation wall"),
        ("confirm you are not a bot", "YouTube bot confirmation wall"),
        ("before you continue to youtube", "YouTube consent/continue wall"),
        ("this video is unavailable", "Video unavailable"),
        ("video unavailable", "Video unavailable"),
        ("private video", "Private video"),
        ("age-restricted", "Age-restricted video"),
        ("sign in to protect your account", "Login wall"),
    ]
    for needle, reason in checks:
        if needle in body_text:
            return reason

    wall_selectors = [
        "form[action*='consent']",
        "#error-screen",
        "ytd-player-error-message-renderer",
    ]
    for sel in wall_selectors:
        try:
            if page.locator(sel).first.is_visible(timeout=500):
                return f"Blocking UI detected ({sel})"
        except Exception:
            continue
    return None


def try_start_playback(page):
    """Best-effort autoplay: click player + call video.play()."""
    for sel in ["#movie_player", "ytd-player", "video"]:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0 and loc.is_visible(timeout=1000):
                box = loc.bounding_box()
                if box:
                    page.mouse.click(
                        box["x"] + box["width"] / 2,
                        box["y"] + box["height"] / 2,
                    )
                    page.wait_for_timeout(400)
                break
        except Exception:
            continue

    try:
        page.locator("video").first.evaluate(
            """(v) => {
                v.muted = false;
                const p = v.play();
                if (p && typeof p.catch === 'function') p.catch(() => {});
            }"""
        )
    except Exception:
        pass


def open_youtube_in_virtual_browser(youtube_url: str):
    """Open YouTube page in Chromium and wait until playback is confirmed."""
    extract_video_id(youtube_url)
    print("Starting virtual Chromium browser...", flush=True)

    manager = sync_playwright().start()
    browser = None
    try:
        browser = manager.chromium.launch(
            headless=False,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--autoplay-policy=no-user-gesture-required",
                "--disable-infobars",
                "--no-first-run",
                "--window-size=1280,720",
            ],
            env={**os.environ, "PULSE_SINK": "got_sink"},
        )
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            locale="en-US",
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()
        page.goto(youtube_url, wait_until="domcontentloaded", timeout=60000)
        print("YouTube page opened; clearing overlays...", flush=True)

        page.wait_for_timeout(2000)
        dismiss_youtube_overlays(page)

        wall = detect_blocking_wall(page)
        if wall:
            raise RuntimeError(
                f"Playback blocked: {wall}. "
                "Choose a public video without bot/login/age walls."
            )

        page.locator("video").first.wait_for(state="visible", timeout=45000)
        print("Video element visible; starting playback...", flush=True)

        try_start_playback(page)
        page.wait_for_timeout(1500)
        dismiss_youtube_overlays(page)

        deadline = time.time() + 75
        while time.time() < deadline:
            wall = detect_blocking_wall(page)
            if wall:
                raise RuntimeError(f"Playback blocked: {wall}")

            dismiss_youtube_overlays(page)
            try_start_playback(page)

            try:
                playing = page.locator("video").first.evaluate(
                    """(v) => !!v && !v.paused && v.readyState >= 2 && v.currentTime > 0.5"""
                )
                if playing:
                    first_time = page.locator("video").first.evaluate(
                        "(v) => v.currentTime"
                    )
                    page.wait_for_timeout(2500)
                    advanced = page.locator("video").first.evaluate(
                        """(t) => {
                            const v = document.querySelector('video');
                            return !!v && v.currentTime > t + 1;
                        }""",
                        first_time,
                    )
                    if advanced:
                        print("Browser playback confirmed.", flush=True)
                        return manager, browser, page
            except Exception:
                pass

            page.wait_for_timeout(1500)

        raise RuntimeError(
            "Video did not start playing within \~75s "
            "(ads, consent, autoplay block, or bot wall)."
        )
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
        raise RuntimeError(
            "Missing GitHub Environment secrets JSON1 and YT_TOKEN / YT_TOKEN_JSON."
        )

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


def create_broadcast(youtube, title: str, privacy: str) -> str:
    start = (
        (datetime.now(timezone.utc) + timedelta(minutes=2))
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )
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
    result = (
        youtube.liveBroadcasts()
        .insert(part="snippet,status,contentDetails", body=body)
        .execute()
    )
    return result["id"]


def create_or_reuse_stream(youtube):
    """Find the dedicated reusable RTMP stream; create it once if absent."""
    stream_title = "GOT Permanent Reusable Stream"
    listed = (
        youtube.liveStreams()
        .list(part="id,snippet,cdn,contentDetails", mine=True, maxResults=50)
        .execute()
        .get("items", [])
    )

    reusable = next(
        (
            item
            for item in listed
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
        reusable = (
            youtube.liveStreams()
            .insert(part="snippet,cdn,contentDetails", body=body)
            .execute()
        )
        print("Created the reusable YouTube RTMP stream.", flush=True)
    else:
        print("Reusing the existing YouTube RTMP stream.", flush=True)

    ingestion = reusable.get("cdn", {}).get("ingestionInfo", {})
    address = ingestion.get("ingestionAddress")
    key = ingestion.get("streamName")
    if not address or not key:
        raise RuntimeError(
            "YouTube did not return the reusable RTMP ingestion endpoint/key. "
            "Check YouTube Live API permissions and stream readiness."
        )
    return reusable["id"], address.rstrip("/") + "/" + key


def bind(youtube, broadcast_id: str, stream_id: str):
    youtube.liveBroadcasts().bind(
        part="id,contentDetails",
        id=broadcast_id,
        streamId=stream_id,
    ).execute()


def wait_until_live(youtube, broadcast_id: str, timeout: int = 300) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        item = (
            youtube.liveBroadcasts()
            .list(part="status", id=broadcast_id)
            .execute()
            .get("items", [])
        )
        if item:
            state = item[0].get("status", {}).get("lifeCycleStatus")
            print("YouTube broadcast state:", state, flush=True)
            if state == "live":
                return True
            if state in ("complete", "revoked", "error"):
                return False
        time.sleep(10)
    return False


def complete_broadcast(youtube, broadcast_id: str):
    try:
        youtube.liveBroadcasts().transition(
            broadcastStatus="complete",
            id=broadcast_id,
            part="id,status",
        ).execute()
        print("YouTube broadcast marked complete.", flush=True)
    except HttpError as exc:
        print("Broadcast completion response:", exc.resp.status, flush=True)


def main():
    args = parse_args()

    if not 1 <= args.duration_minutes <= 90:
        raise SystemExit("DURATION_MINUTES must be between 1 and 90.")
    if not args.youtube_url.strip():
        raise SystemExit("Paste a YouTube watch/live URL in the workflow input.")

    manager, browser, page = open_youtube_in_virtual_browser(args.youtube_url)
    youtube = None
    broadcast_id = None
    proc = None

    try:
        youtube = youtube_client()
        print("YouTube OAuth: refreshed successfully.", flush=True)

        broadcast_id = create_broadcast(youtube, args.title, args.privacy)
        print("Created YouTube broadcast:", broadcast_id, flush=True)

        stream_id, rtmp_target = create_or_reuse_stream(youtube)
        bind(youtube, broadcast_id, stream_id)
        print("Broadcast and stream bound.", flush=True)

        command = [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-loglevel",
            "warning",
            "-thread_queue_size",
            "1024",
            "-f",
            "x11grab",
            "-framerate",
            "30",
            "-video_size",
            "1280x720",
            "-i",
            ":99.0",
            "-thread_queue_size",
            "1024",
            "-f",
            "pulse",
            "-i",
            "got_sink.monitor",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-tune",
            "zerolatency",
            "-b:v",
            "2500k",
            "-maxrate",
            "2500k",
            "-bufsize",
            "5000k",
            "-pix_fmt",
            "yuv420p",
            "-g",
            "60",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "44100",
            "-f",
            "flv",
            rtmp_target,
        ]

        print(
            f"Capturing browser screen and audio (max {args.duration_minutes} minutes)...",
            flush=True,
        )
        proc = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )

        if not wait_until_live(youtube, broadcast_id):
            raise RuntimeError(
                "YouTube did not report the broadcast as LIVE within five minutes."
            )

        print("LIVE confirmed. Browser screen and audio are being relayed.", flush=True)
        deadline = time.monotonic() + args.duration_minutes * 60

        while proc.poll() is None and time.monotonic() < deadline:
            time.sleep(5)

        if proc.poll() is None:
            print("Maximum duration reached; stopping capture.", flush=True)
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
            print("Screen capture process ended.", flush=True)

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
        print("Virtual browser and runner resources closed.", flush=True)

    print("GOT browser screen relay finished.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(
            "GOT LIVE RELAY FAILED:",
            type(exc).__name__,
            str(exc)[:300],
            file=sys.stderr,
            flush=True,
        )
        sys.exit(1)