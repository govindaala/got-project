#!/usr/bin/env python3
"""GOT Live Test Relay — Gemini SEO metadata + looped local-video stream."""
import argparse
import ipaddress
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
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
    p = argparse.ArgumentParser(description="GOT Live Test Relay with Gemini SEO")
    p.add_argument("--source-url", "--youtube-url", dest="source_url", default=os.getenv("SOURCE_URL", os.getenv("YOUTUBE_URL", "")))
    p.add_argument("--local-video", default=os.getenv("LOCAL_VIDEO", ""), help="Use a video already downloaded and analyzed by the Live Test workflow.")
    p.add_argument("--playback-mode", choices=("auto", "browser", "download"), default=os.getenv("PLAYBACK_MODE", "auto"))
    p.add_argument("--duration-mode", choices=("limited", "until_cancelled"), default=os.getenv("DURATION_MODE", "limited"))
    p.add_argument("--duration-minutes", type=int, default=int(os.getenv("DURATION_MINUTES", "50")))
    p.add_argument(
        "--privacy",
        choices=("private", "unlisted", "public"),
        default=os.getenv("PRIVACY", "private"),
    )
    p.add_argument("--title", default=os.getenv("STREAM_TITLE", "GOT Browser Live Relay"))
    p.add_argument("--description", default=os.getenv("VIDEO_DESCRIPTION", ""))
    p.add_argument("--tags", default=os.getenv("VIDEO_TAGS", ""))
    p.add_argument("--category-id", default=os.getenv("CATEGORY_ID", "25"))
    return p.parse_args()


def validate_source_url(url: str) -> str:
    """Accept public HTTP(S) pages while rejecting local/private network targets."""
    raw = (url or "").strip()
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme not in ("http", "https") or not host:
        raise ValueError("Paste a valid public http:// or https:// link.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded usernames/passwords are not accepted.")
    if host in {"localhost", "metadata.google.internal"} or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local or internal network URLs are not accepted.")
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            raise ValueError("Private, loopback, and reserved IP addresses are not accepted.")
    except ValueError as exc:
        if "not accepted" in str(exc):
            raise
    return raw


def is_youtube_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    return host in YOUTUBE_HOSTS or host.endswith(".youtube.com")


def download_source_video(source_url: str, work_dir: str) -> str:
    """Download an authorized, non-DRM video; use supplied Netscape cookies when configured."""
    source_url = validate_source_url(source_url)
    output_template = str(Path(work_dir) / "source.%(ext)s")
    cookie_text = os.getenv("YOUTUBE_COOKIES", "")
    cookie_file = None

    command = [
        sys.executable, "-m", "yt_dlp",
        "--js-runtimes", "deno",
        "--no-playlist", "--no-cache-dir",
        "--max-filesize", "2G",
        "--format", "best[height<=1080]/best",
        "--merge-output-format", "mp4",
        "--output", output_template,
    ]

    if cookie_text.strip():
        normalized_cookie_text = cookie_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        first_line = normalized_cookie_text.splitlines()[0].strip() if normalized_cookie_text.splitlines() else ""
        if not first_line.startswith("#") or "cookie" not in first_line.lower():
            raise RuntimeError(
                "YOUTUBE_COOKIES is present, but it does not look like a Netscape cookies.txt export. "
                "Export cookies in Netscape cookies.txt format and replace the GitHub Environment secret."
            )
        cookie_file = Path(work_dir) / "youtube-cookies.txt"
        cookie_file.write_text(normalized_cookie_text, encoding="utf-8")
        try:
            cookie_file.chmod(0o600)
        except OSError:
            pass
        command.extend(["--cookies", str(cookie_file)])
        print("Using the configured YouTube cookies secret for this download.", flush=True)
    else:
        command.append("--no-cookies")
        print("No YOUTUBE_COOKIES secret was supplied; attempting public unauthenticated download.", flush=True)

    command.extend(["--", source_url])
    print("Downloading source video to temporary server storage...", flush=True)
    try:
        result = subprocess.run(command, capture_output=True, text=True)
    finally:
        if cookie_file:
            try:
                cookie_file.unlink(missing_ok=True)
                print("Temporary YouTube cookies file removed.", flush=True)
            except OSError:
                print("Warning: could not remove the temporary cookies file immediately.", flush=True)

    if result.returncode != 0:
        details = (result.stderr or result.stdout or "No downloader details")[-1600:]
        raise RuntimeError("Video download failed. Check that the source is accessible to this account and that the cookies export is valid and current. " + details)
    candidates = [
        p for p in Path(work_dir).glob("source.*")
        if p.is_file() and not p.name.endswith((".part", ".ytdl", ".json"))
    ]
    if not candidates:
        raise RuntimeError("Downloader finished but no video file was created.")
    video_path = max(candidates, key=lambda p: p.stat().st_size)
    if video_path.stat().st_size <= 0:
        raise RuntimeError("Downloaded video file is empty.")
    print(f"Download complete: {video_path.name} ({video_path.stat().st_size} bytes).", flush=True)
    return str(video_path)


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


def open_source_in_virtual_browser(source_url: str, local_file: str = ""):
    """Open a public webpage or downloaded local video and confirm playback."""
    if local_file:
        local_path = Path(local_file).resolve()
        if not local_path.is_file():
            raise FileNotFoundError("Downloaded local video file was not found.")
        open_url = local_path.as_uri()
        youtube_source = False
    else:
        source_url = validate_source_url(source_url)
        open_url = source_url
        youtube_source = is_youtube_url(source_url)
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
        print("Opening local downloaded video:" if local_file else "Opening source link:", open_url, flush=True)
        page.goto(open_url, wait_until="domcontentloaded", timeout=60000)
        if not local_file:
            validate_source_url(page.url)
        print("Source page opened; detecting embedded video players...", flush=True)
        page.wait_for_timeout(2500)

        if youtube_source:
            dismiss_youtube_overlays(page)
            wall = detect_blocking_wall(page)
            if wall:
                raise RuntimeError(
                    f"Playback blocked: {wall}. "
                    "Use a public source without login, age, or bot-verification walls."
                )

        deadline = time.time() + 90
        last_reason = "No HTML video element detected"
        while time.time() < deadline:
            if youtube_source:
                wall = detect_blocking_wall(page)
                if wall:
                    raise RuntimeError(f"Playback blocked: {wall}")

            frames = list(page.frames)
            for frame in frames:
                try:
                    videos = frame.locator("video")
                    count = min(videos.count(), 8)
                except Exception:
                    continue

                for index in range(count):
                    video = videos.nth(index)
                    try:
                        if not video.is_visible(timeout=500):
                            continue
                        state = video.evaluate(
                            """(v) => ({
                                paused: v.paused,
                                ready: v.readyState,
                                time: v.currentTime,
                                width: v.videoWidth,
                                height: v.videoHeight
                            })"""
                        )
                        if state["width"] == 0 or state["height"] == 0:
                            continue

                        if local_file:
                            try:
                                video.evaluate("(v) => { v.loop = true; }")
                            except Exception:
                                pass

                        if state["paused"] or state["ready"] < 2:
                            try:
                                box = video.bounding_box()
                                if box:
                                    frame.locator("video").nth(index).click(timeout=1000)
                            except Exception:
                                pass
                            try:
                                video.evaluate(
                                    """(v) => {
                                        v.muted = false;
                                        const p = v.play();
                                        if (p && typeof p.catch === 'function') p.catch(() => {});
                                    }"""
                                )
                            except Exception:
                                pass

                        first_time = video.evaluate("(v) => v.currentTime")
                        page.wait_for_timeout(2200)
                        advanced = video.evaluate(
                            "(v, t) => !v.paused && v.readyState >= 2 && v.currentTime > t + 0.5",
                            first_time,
                        )
                        if advanced:
                            print(
                                f"Video playback confirmed in frame: {frame.url}",
                                flush=True,
                            )
                            if youtube_source:
                                dismiss_youtube_overlays(page)
                            return manager, browser, page
                        last_reason = "Video player found, but playback did not advance"
                    except Exception:
                        continue

            page.wait_for_timeout(1200)

        raise RuntimeError(
            f"Could not confirm a playing video after 90 seconds ({last_reason}). "
            "The link may need login, use DRM/copy protection, block automation, "
            "or use a player Chromium cannot detect. Only publicly accessible "
            "and authorized video sources are supported."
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


def create_broadcast(youtube, title: str, privacy: str, description: str = "", category_id: str = "25") -> str:
    start = (
        (datetime.now(timezone.utc) + timedelta(minutes=2))
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )
    body = {
        "snippet": {"title": title[:100], "description": description[:5000], "categoryId": str(category_id), "scheduledStartTime": start},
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


def update_broadcast_tags(youtube, broadcast_id: str, title: str, description: str, raw_tags: str, category_id: str):
    tags = []
    for item in re.split(r"[,\n]", raw_tags or ""):
        tag = item.strip()
        if tag and tag not in tags:
            tags.append(tag)
    measured = sum(len(tag) + (2 if " " in tag else 0) for tag in tags) + max(0, len(tags) - 1)
    if measured > 500:
        raise ValueError("YouTube tags exceed the 500-character total limit.")
    youtube.videos().update(
        part="snippet",
        body={
            "id": broadcast_id,
            "snippet": {
                "title": title[:100],
                "description": description[:5000],
                "categoryId": str(category_id),
                "tags": tags,
            },
        },
    ).execute()
    print(f"YouTube metadata saved: description={bool(description)}, tags={len(tags)}.", flush=True)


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


def wait_until_live(youtube, broadcast_id: str, stream_id: str, timeout: int = 300) -> bool:
    """Confirm YouTube broadcast state or active RTMP ingest."""
    deadline = time.time() + timeout
    last_broadcast_state = "unknown"
    last_stream_state = "unknown"

    while time.time() < deadline:
        broadcast_items = (
            youtube.liveBroadcasts()
            .list(part="status", id=broadcast_id)
            .execute()
            .get("items", [])
        )
        stream_items = (
            youtube.liveStreams()
            .list(part="status", id=stream_id)
            .execute()
            .get("items", [])
        )

        if broadcast_items:
            last_broadcast_state = broadcast_items[0].get("status", {}).get("lifeCycleStatus", "unknown")
        if stream_items:
            last_stream_state = stream_items[0].get("status", {}).get("streamStatus", "unknown")

        print(
            "YouTube status: broadcast="
            f"{last_broadcast_state}, ingest={last_stream_state}",
            flush=True,
        )

        if last_broadcast_state == "live":
            return True
        if last_stream_state == "active":
            print("YouTube RTMP ingest is ACTIVE; continuing.", flush=True)
            return True
        if last_broadcast_state in ("complete", "revoked", "error"):
            return False
        time.sleep(10)

    print(
        "Timed out waiting for YouTube ingest. Last states: "
        f"broadcast={last_broadcast_state}, ingest={last_stream_state}",
        flush=True,
    )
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

    if args.duration_mode == "limited" and not 1 <= args.duration_minutes <= 90:
        raise SystemExit("DURATION_MINUTES must be between 1 and 90 in limited mode.")
    if not args.source_url.strip():
        raise SystemExit("Paste a public webpage or video URL in the workflow input.")

    playback_mode = args.playback_mode
    if playback_mode == "auto":
        playback_mode = "download" if is_youtube_url(args.source_url) else "browser"
        print(
            "YouTube URL detected: selecting yt-dlp download mode."
            if playback_mode == "download"
            else "Non-YouTube URL detected: selecting browser playback mode.",
            flush=True,
        )

    download_temp = None
    local_video = ""
    if args.local_video.strip():
        local_video = str(Path(args.local_video).expanduser().resolve())
        if not Path(local_video).is_file() or Path(local_video).stat().st_size <= 0:
            raise SystemExit("The supplied pre-downloaded video file is missing or empty.")
        playback_mode = "download"
        print("Using the same local video file that was downloaded and analyzed by Gemini.", flush=True)
    elif playback_mode == "download":
        download_temp = tempfile.TemporaryDirectory(prefix="got-live-test-")
        try:
            local_video = download_source_video(args.source_url, download_temp.name)
        except Exception:
            download_temp.cleanup()
            raise

    manager = browser = page = None
    if playback_mode != "download":
        try:
            manager, browser, page = open_source_in_virtual_browser(args.source_url)
        except Exception:
            if download_temp:
                download_temp.cleanup()
            raise

    youtube = None
    broadcast_id = None
    proc = None

    try:
        youtube = youtube_client()
        print("YouTube OAuth: refreshed successfully.", flush=True)

        broadcast_id = create_broadcast(youtube, args.title, args.privacy, args.description, args.category_id)
        update_broadcast_tags(youtube, broadcast_id, args.title, args.description, args.tags, args.category_id)
        print("Created YouTube broadcast:", broadcast_id, flush=True)

        stream_id, rtmp_target = create_or_reuse_stream(youtube)
        bind(youtube, broadcast_id, stream_id)
        print("Broadcast and stream bound.", flush=True)

        if playback_mode == "download":
            print("Streaming downloaded video file directly; browser chrome is not captured.", flush=True)
            command = [
                "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "warning",
                "-stream_loop", "-1", "-re", "-i", local_video,
                "-map", "0:v:0", "-map", "0:a?",
                "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1",
                "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
                "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "5000k",
                "-pix_fmt", "yuv420p", "-g", "60",
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
                "-f", "flv", rtmp_target,
            ]
        else:
            print("Capturing browser screen and audio.", flush=True)
            command = [
                "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "warning",
                "-thread_queue_size", "1024", "-f", "x11grab", "-framerate", "30",
                "-video_size", "1280x720", "-i", ":99.0",
                "-thread_queue_size", "1024", "-f", "pulse", "-i", "got_sink.monitor",
                "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
                "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "5000k",
                "-pix_fmt", "yuv420p", "-g", "60",
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
                "-f", "flv", rtmp_target,
            ]
        if args.duration_mode == "limited":
            print(f"Maximum relay duration: {args.duration_minutes} minutes.", flush=True)
        else:
            print("Duration limit disabled; relay will run until stopped or the GitHub job timeout is reached.", flush=True)
        proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=None)

        if not wait_until_live(youtube, broadcast_id, stream_id):
            raise RuntimeError("YouTube did not report the broadcast as LIVE within five minutes.")

        print("LIVE confirmed. Browser screen and audio are being relayed.", flush=True)
        deadline = time.monotonic() + args.duration_minutes * 60 if args.duration_mode == "limited" else None

        while proc.poll() is None and (deadline is None or time.monotonic() < deadline):
            time.sleep(5)

        if proc.poll() is None and deadline is not None:
            print("Maximum duration reached; stopping capture.", flush=True)
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        elif proc.returncode != 0:
            raise RuntimeError(f"FFmpeg capture failed with exit code {proc.returncode}. See FFmpeg output above.")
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

        if browser or manager:
            close_virtual_browser(manager, browser)
        if download_temp:
            download_temp.cleanup()
            print("Temporary downloaded video removed.", flush=True)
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
