# YouTube OAuth setup (one time)

1. In Google Cloud Console, create/select a project and enable **YouTube Data API v3**.
2. Configure the OAuth consent screen. If the app is in Testing mode, add the Google account that owns/manages the target YouTube channel as a test user.
3. Create an OAuth Client ID with application type **Desktop app** and download the JSON file.
4. On your own computer, place that file beside `authorize_youtube.py` and rename it to `client_secret.json`.
5. Install dependencies and authorize:
   ```bash
   python -m pip install -r requirements.txt
   python authorize_youtube.py
   ```
6. A browser opens. Sign in with the Google account that has the intended YouTube channel, review the requested YouTube upload permission, and approve.
7. The script writes `token.json`. Open it locally and copy its entire JSON content into GitHub Actions secret `YT_TOKEN_JSON`.
8. Copy the entire downloaded OAuth client JSON into GitHub Actions secret `YT_CLIENT_SECRETS_JSON`.
9. Add your Pollinations key as `POLLINATIONS_API_KEY`.

Do not send either JSON file or its contents in ChatGPT, email, or a public issue. Do not commit them. The repository's `.gitignore` excludes local credential files.

After adding all secrets, use **Actions → Daily Hindi Facts Short → Run workflow**. Check the run log and the video on the correct channel before relying on the daily schedule. The workflow publishes Public automatically when the upload succeeds.
