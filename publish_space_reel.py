#!/usr/bin/env python3
"""Publish one finished vertical MP4 as a native Facebook Page Reel."""
from __future__ import annotations
import json
import os
import re
import sys
from pathlib import Path
import requests

GRAPH_VERSION = os.getenv("FB_GRAPH_API_VERSION", "v27.0")
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
PAGE_NAME = os.getenv("FB_PAGE_NAME", "पूजा माटी की").strip()
TOKEN = os.getenv("FB_TOKEN", "").strip()


def graph_get(path: str, params: dict) -> dict:
    response = requests.get(f"{GRAPH}{path}", params=params, timeout=45)
    if not response.ok:
        raise RuntimeError(f"Meta GET failed HTTP {response.status_code}: {response.text[:700]}")
    return response.json()


def graph_post(path: str, data: dict) -> dict:
    response = requests.post(f"{GRAPH}{path}", data=data, timeout=90)
    if not response.ok:
        raise RuntimeError(f"Meta POST failed HTTP {response.status_code}: {response.text[:700]}")
    return response.json()


def resolve_page() -> tuple[str, str]:
    if not TOKEN:
        raise RuntimeError("FB_TOKEN is missing.")
    me = graph_get("/me", {"fields": "id,name", "access_token": TOKEN})
    if " ".join(str(me.get("name", "")).split()).casefold() == " ".join(PAGE_NAME.split()).casefold():
        return str(me["id"]), TOKEN
    pages = graph_get("/me/accounts", {
        "fields": "id,name,access_token,tasks", "limit": "100", "access_token": TOKEN
    }).get("data", [])
    matches = [p for p in pages if " ".join(str(p.get("name", "")).split()).casefold()
               == " ".join(PAGE_NAME.split()).casefold()]
    if len(matches) != 1:
        raise RuntimeError(f"Expected exactly one accessible Page named '{PAGE_NAME}', found {len(matches)}.")
    page = matches[0]
    tasks = page.get("tasks") or []
    if tasks and not any(str(x).upper() in {"CREATE_CONTENT", "MANAGE"} for x in tasks):
        raise RuntimeError("Resolved Page token lacks CREATE_CONTENT/MANAGE task.")
    if not page.get("id") or not page.get("access_token"):
        raise RuntimeError("Meta did not return Page ID and Page access token.")
    return str(page["id"]), str(page["access_token"])


def publish(path: Path, caption: str) -> str:
    if not path.is_file() or path.stat().st_size < 50_000:
        raise RuntimeError(f"Reel MP4 missing or suspiciously small: {path}")
    page_id, page_token = resolve_page()
    started = graph_post(f"/{page_id}/video_reels", {
        "upload_phase": "start", "access_token": page_token
    })
    video_id = str(started.get("video_id", ""))
    upload_url = started.get("upload_url") or (
        f"https://rupload.facebook.com/video-upload/{GRAPH_VERSION}/{video_id}"
    )
    if not video_id:
        raise RuntimeError("Meta start phase returned no video_id.")
    size = path.stat().st_size
    with path.open("rb") as handle:
        response = requests.post(upload_url, data=handle, headers={
            "Authorization": f"OAuth {page_token}",
            "offset": "0", "file_size": str(size),
            "Content-Type": "application/octet-stream",
        }, timeout=(30, 900))
    if not response.ok:
        raise RuntimeError(f"Meta Reel upload failed HTTP {response.status_code}: {response.text[:700]}")
    uploaded = response.json() if response.content else {}
    if uploaded.get("success") is False:
        raise RuntimeError(f"Meta did not accept uploaded Reel bytes: {uploaded}")
    finished = graph_post(f"/{page_id}/video_reels", {
        "upload_phase": "finish", "video_id": video_id,
        "video_state": "PUBLISHED", "description": caption,
        "access_token": page_token,
    })
    if finished.get("success") is False:
        raise RuntimeError(f"Meta Reel publish phase failed: {finished}")
    print(json.dumps({"status": "PUBLISHED", "page_name": PAGE_NAME,
                      "video_id": video_id, "finish": finished}, ensure_ascii=False))
    return video_id


def main() -> None:
    if not re.fullmatch(r"v\\d+\\.\\d+", GRAPH_VERSION):
        raise ValueError("FB_GRAPH_API_VERSION must look like v27.0")
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", default="space_reels_output/final_space_reel.mp4")
    parser.add_argument("--caption-file", default="space_reels_output/caption.txt")
    args = parser.parse_args()
    caption = Path(args.caption_file).read_text(encoding="utf-8").strip()
    if not caption:
        raise RuntimeError("Caption file is empty; refusing to publish.")
    publish(Path(args.video), caption)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("SPACE_REEL_FACEBOOK_PUBLISH_FAILED:", str(exc), file=sys.stderr)
        raise
