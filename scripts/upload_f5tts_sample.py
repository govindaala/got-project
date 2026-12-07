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

def youtube_client():
    client_info = json.loads(required("YT_CLIENT_SECRETS_JSON"))
    token_info = json.loads(required("YT_TOKEN_JSON"))
    client_info = client_info.get("installed") or client_info.get("web") or client_info

    refresh_token = token_info.get("refresh_token")
    if not refresh_token:
        raise RuntimeError("YT_TOKEN_JSON does not contain refresh_token.")

    creds = Credentials(
        token=token_info.get("token") or token_info.get("access_token"),
        refresh_token=refresh_token,
        token_uri=token_info.get("token_uri") or client_info.get("token_uri") or "https://oauth2.googleapis.com/token",
        client_id=token_info.get("client_id") or client_info.get("client_id"),
        client_secret=token_info.get("client_secret") or client_info.get("client_secret"),
        scopes=token_info.get("scopes") or ["https://www.googleapis.com/auth/youtube.upload"],
    )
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
            "title": "ऑक्टोपस के तीन दिल होते हैं! 🐙 #Shorts",
            "description": (
                "क्या आप जानते हैं? ऑक्टोपस के तीन दिल होते हैं। "
                "दो दिल खून को गलफड़ों तक पहुँचाते हैं, जबकि तीसरा पूरे शरीर में खून भेजता है।\n\n"
                "#Octopus #AmazingFacts #HindiFacts #Shorts"
            ),
            "tags": ["ऑक्टोपस", "Octopus", "Amazing Facts", "Hindi Facts", "Science Facts", "Shorts"],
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
