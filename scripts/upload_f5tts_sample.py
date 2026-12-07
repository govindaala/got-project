import json
import os
from pathlib import Path

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

VIDEO = Path("output/f5tts-cpu-test/f5tts-cpu-test.mp4")

def required(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required GitHub secret: {name}")
    return value

def parse_client_json():
    raw = required("YT_CLIENT_SECRETS_JSON")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("JSON1 must contain the complete Google OAuth client JSON file, not a plain token.") from exc
    if not isinstance(data, dict):
        raise RuntimeError("JSON1 must be a JSON object.")
    return data.get("installed") or data.get("web") or data

def parse_token_secret():
    raw = os.getenv("YT_TOKEN_JSON", "").strip()
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                # Support both a normal token.json and nested credential exports.
                if isinstance(data.get("credentials"), dict):
                    nested = data["credentials"]
                    data = {**data, **nested}
                return data
        except json.JSONDecodeError:
            # Some repositories store the refresh token as a plain string
            # despite the secret name ending in _JSON.
            pass

    # Older credential setup may store the refresh token in YT_TOKEN.
    raw_token = os.getenv("YT_TOKEN", "").strip() or raw
    if raw_token:
        return {"refresh_token": raw_token}
    raise RuntimeError("Set YT_TOKEN_JSON to a Google token JSON object, or set YT_TOKEN to the OAuth refresh token.")

def youtube_client():
    client_info = parse_client_json()
    token_info = parse_token_secret()

    refresh_token = token_info.get("refresh_token")
    if not refresh_token:
        raise RuntimeError("The configured YouTube token does not contain refresh_token. Use the OAuth refresh token, not a short-lived access token.")

    creds = Credentials(
        token=token_info.get("token") or token_info.get("access_token"),
        refresh_token=refresh_token,
        token_uri=token_info.get("token_uri") or client_info.get("token_uri") or "https://oauth2.googleapis.com/token",
        client_id=token_info.get("client_id") or client_info.get("client_id"),
        client_secret=token_info.get("client_secret") or client_info.get("client_secret"),
        scopes=token_info.get("scopes") or ["https://www.googleapis.com/auth/youtube.upload"],
    )
    if not creds.client_id or not creds.client_secret:
        raise RuntimeError("Google OAuth client_id/client_secret are missing. Check JSON1 and YT_TOKEN_JSON pairing.")
    creds.refresh(Request())
    if not creds.valid:
        raise RuntimeError("YouTube OAuth refresh did not produce a valid access token.")
    return build("youtube", "v3", credentials=creds)

def main():
    if not VIDEO.is_file() or VIDEO.stat().st_size < 100_000:
        raise RuntimeError(f"Expected F5-TTS test video not found or too small: {VIDEO}")

    youtube = youtube_client()
    body = {
        "snippet": {
            "title": "शुक्र ग्रह पर एक दिन उसके साल से लंबा है! 🪐 #Shorts",
            "description": (
                "शुक्र ग्रह अपनी धुरी पर एक चक्कर लगभग 243 पृथ्वी-दिन में पूरा करता है, "
                "जबकि सूर्य की परिक्रमा लगभग 225 पृथ्वी-दिन में। इसलिए शुक्र का दिन उसके साल से लंबा है।\n\n"
                "#Venus #SpaceFacts #HindiFacts #Astronomy #Shorts"
            ),
            "tags": ["शुक्र ग्रह", "Venus", "Space Facts", "Hindi Facts", "Astronomy", "Science Facts", "Shorts"],
            "categoryId": "27",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(str(VIDEO), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"YouTube upload progress: {int(status.progress() * 100)}%", flush=True)

    video_id = response["id"]
    print("YOUTUBE_UPLOAD_SUCCESS")
    print("VIDEO_URL=https://www.youtube.com/watch?v=" + video_id)

if __name__ == "__main__":
    main()
