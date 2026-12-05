import json
import os
from pathlib import Path

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

ROOT = Path(__file__).parent
SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl"


def required_env(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing GitHub Secret: {name}")
    return value


def youtube_client():
    client = json.loads(required_env("YT_CLIENT_SECRETS_JSON"))
    if "web" in client:
        client = client["web"]
    elif "installed" in client:
        client = client["installed"]

    raw = required_env("YT_TOKEN_JSON").strip()
    try:
        token = json.loads(raw)
    except json.JSONDecodeError:
        token = {}

    refresh_token = token.get("refresh_token") if isinstance(token, dict) else None
    if not refresh_token and raw and not raw.startswith("{"):
        refresh_token = raw
    if not refresh_token:
        raise RuntimeError("YT_TOKEN_JSON must contain a refresh_token or be the raw refresh token.")

    credentials = Credentials(
        token=(token.get("token") or token.get("access_token")) if isinstance(token, dict) else None,
        refresh_token=refresh_token,
        token_uri=(token.get("token_uri") if isinstance(token, dict) else None) or client.get("token_uri") or "https://oauth2.googleapis.com/token",
        client_id=(token.get("client_id") if isinstance(token, dict) else None) or client.get("client_id"),
        client_secret=(token.get("client_secret") if isinstance(token, dict) else None) or client.get("client_secret"),
        scopes=[SCOPE],
    )
    try:
        credentials.refresh(Request())
    except Exception as exc:
        message = str(exc)
        if "invalid_scope" in message:
            raise RuntimeError(
                "OAuth token is not authorized for youtube.force-ssl. "
                "Re-authorize the same OAuth client with youtube.upload and youtube.force-ssl scopes, "
                "then replace GitHub Environment secret YT_TOKEN_JSON."
            ) from exc
        raise
    return build("youtube", "v3", credentials=credentials)


def main():
    request = json.loads((ROOT / "metadata_request.json").read_text(encoding="utf-8"))
    video_id = request["video_id"]
    metadata = request["snippet"]
    title = metadata["title"]
    description = metadata["description"]
    tags = metadata.get("tags", [])
    if len(title) > 100:
        raise RuntimeError(f"YouTube title too long: {len(title)} characters.")
    if len(description) > 5000:
        raise RuntimeError("YouTube description exceeds 5000 characters.")
    if sum(len(tag) for tag in tags) + max(0, len(tags) - 1) > 500:
        raise RuntimeError("Combined tags exceed YouTube's 500-character limit.")

    youtube = youtube_client()
    current = youtube.videos().list(part="snippet", id=video_id).execute()
    if not current.get("items"):
        raise RuntimeError(f"Video not found or not accessible: {video_id}")
    old = current["items"][0]["snippet"]
    body = {
        "id": video_id,
        "snippet": {
            "title": title,
            "description": description,
            "categoryId": old.get("categoryId", "25"),
            "tags": tags,
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi",
        },
    }
    updated = youtube.videos().update(part="snippet", body=body).execute()
    print("VIDEO_METADATA_UPDATED")
    print("https://www.youtube.com/watch?v=" + video_id)
    print("Title:", updated["snippet"]["title"])
    print("Description characters:", len(updated["snippet"].get("description", "")))
    print("Tags:", ", ".join(updated["snippet"].get("tags", [])))

    comment = request.get("comment", "").strip()
    if comment:
        existing = youtube.commentThreads().list(
            part="snippet", videoId=video_id, maxResults=100
        ).execute()
        already_posted = any(
            item.get("snippet", {}).get("topLevelComment", {}).get("snippet", {}).get("textOriginal") == comment
            for item in existing.get("items", [])
        )
        if not already_posted:
            youtube.commentThreads().insert(
                part="snippet",
                body={"snippet": {"videoId": video_id, "topLevelComment": {"snippet": {"textOriginal": comment}}}},
            ).execute()
            print("ENGAGEMENT_COMMENT_POSTED")
        else:
            print("ENGAGEMENT_COMMENT_ALREADY_EXISTS")


if __name__ == "__main__":
    main()
