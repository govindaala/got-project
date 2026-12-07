# YouTube OAuth setup for GOT uploader

This setup is only for the separate, optional `upload.py` tool. The clip-test workflow does not use YouTube OAuth and never publishes videos.

1. In Google Cloud Console, create/select a project and enable **YouTube Data API v3**.
2. Configure the OAuth consent screen. If the app is in Testing mode, add the Google account that owns/manages the target YouTube channel as a test user.
3. Create an OAuth Client ID with application type **Desktop app** and download the JSON file.
4. On your own computer, place that file beside `authorize_youtube.py` and rename it to `client_secret.json`.
5. Install dependencies and authorize:
   ```bash
   python -m pip install -r requirements.txt
   python authorize_youtube.py
   ```
6. Sign in with the Google account that manages the intended YouTube channel and approve the upload permission.
7. Copy the complete local `token.json` content into GitHub Environment `YT_TOKEN_ID` secret `YT_TOKEN_JSON`.
8. Copy the complete OAuth client JSON into GitHub Environment `YT_TOKEN_ID` secret `JSON1`.
9. The workflow maps `JSON1` to `YT_CLIENT_SECRETS_JSON` and `YT_TOKEN_JSON` to the uploader automatically. The legacy `YT_TOKEN` fallback is also supported.

## Upload safety

- The uploader is dry-run by default.
- A record is eligible only if its metadata explicitly says `license_status: authorized` and `upload_allowed: true`.
- The optional workflow defaults to `publish=false` and `privacy=private`.
- Do not mark a source as authorized unless the written licence covers the actual YouTube use, including commercial monetization if intended.

## Live Streaming OAuth

The existing token was authorized for `youtube.upload`. Creating YouTube Live broadcasts/streams requires a broader Live API OAuth scope, so the current token must not be assumed to support Live API calls. A separate re-consent step will be needed when the source licence and live-stream design are approved. Do not paste credentials into ChatGPT or commit them to the repository.
