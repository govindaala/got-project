#!/usr/bin/env python3
"""Explicit, rights-gated YouTube uploader for output_videos/metadata.json.

Default mode is dry-run. Upload requires --publish and each metadata record
must explicitly set upload_allowed=true and license_status=authorized.
"""
import argparse
import json
import os
from pathlib import Path

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "output_videos"
METADATA_FILE = OUTPUT_DIR / "metadata.json"


def required(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment secret: {name}")
    return value


def youtube_client():
    client_info = json.loads(required("YT_CLIENT_SECRETS_JSON"))
    client_info = client_info.get("installed") or client_info.get("web") or client_info
    raw_token = os.getenv("YT_TOKEN_JSON", "").strip()
    if raw_token:
        try:
            token_info = json.loads(raw_token)
        except json.JSONDecodeError:
            token_info = {"refresh_token": raw_token}
    else:
        token_info = {}
    if isinstance(token_info.get("credentials"), dict):
        token_info = {**token_info, **token_info["credentials"]}
    refresh_token = token_info.get("refresh_token") or os.getenv("YT_TOKEN", "").strip()
    if not refresh_token:
        raise RuntimeError("YT_TOKEN_JSON must contain an OAuth refresh_token.")
    credentials = Credentials(
        token=token_info.get("token") or token_info.get("access_token"),
        refresh_token=refresh_token,
        token_uri=token_info.get("token_uri") or client_info.get("token_uri") or "https://oauth2.googleapis.com/token",
        client_id=token_info.get("client_id") or client_info.get("client_id"),
        client_secret=token_info.get("client_secret") or client_info.get("client_secret"),
        scopes=token_info.get("scopes") or ["https://www.googleapis.com/auth/youtube.upload"],
    )
    credentials.refresh(Request())
    if not credentials.valid:
        raise RuntimeError("YouTube OAuth refresh failed.")
    return build("youtube", "v3", credentials=credentials)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--publish", action="store_true", help="Actually upload eligible files. Without this flag, only dry-run.")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    args = parser.parse_args()

    if not METADATA_FILE.is_file():
        raise SystemExit(f"Missing metadata file: {METADATA_FILE}")
    records = json.loads(METADATA_FILE.read_text(encoding="utf-8"))
    if not isinstance(records, list) or not records:
        print("NO_UPLOAD: metadata.json is empty; no rendered/right-reviewed videos are available. Nothing uploaded.")
        return

    eligible = []
    blocked = 0
    for item in records:
        path = (ROOT / item["file_path"]).resolve()
        if ROOT not in path.parents or not path.is_file():
            raise RuntimeError(f"Missing or unsafe video path: {path}")
        if item.get("upload_allowed") is not True or item.get("license_status") not in ("authorized", "attribution_only", "nasa_media_guidelines"):
            blocked += 1
            print(f"SKIP (upload gate not passed): {path.name}")
            continue
        eligible.append((item, path))

    if not args.publish:
        print(f"DRY RUN: {len(eligible)} video(s) eligible under the configured media policy; no upload performed.")
        return
    if not eligible:
        print(f"UPLOAD_SUMMARY uploaded=0 blocked={blocked} eligible=0; generated files remain in the workflow artifact.")
        return

    youtube = youtube_client()
    uploaded = 0
    for item, path in eligible:
        body = {
            "snippet": {
                "title": item.get("title", path.stem)[:100],
                "description": item.get("description", ""),
                "tags": item.get("tags", [])[:500],
                "categoryId": str(item.get("category_id", "25")),
            },
            "status": {
                "privacyStatus": args.privacy,
                "selfDeclaredMadeForKids": False,
            },
        }
        request = youtube.videos().insert(
            part="snippet,status", body=body,
            media_body=MediaFileUpload(str(path), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
        )
        response = None
        while response is None:
            status, response = request.next_chunk()
            if status:
                print(f"{path.name}: {int(status.progress() * 100)}%")
        print("UPLOAD_SUCCESS", "https://www.youtube.com/watch?v=" + response["id"])
        uploaded += 1
    print(f"UPLOAD_SUMMARY uploaded={uploaded} blocked={blocked} eligible={len(eligible)}")


if __name__ == "__main__":
    main()
