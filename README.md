# Daily Hindi Facts Shorts

A GitHub Actions pipeline intended to create and publish one 20-second Hindi facts Short daily at **09:00 Asia/Kolkata**.

## Current pipeline

1. Select a source-linked Hindi fact from `facts.json`.
2. Generate a vertical AI scene through Pollinations.
3. Create Hindi male narration using the MIT-licensed Piper Pratham voice.
4. Render a 1080x1920 MP4 with FFmpeg.
5. Upload as Public through YouTube Data API v3.
6. Keep the rendered MP4 as a 7-day GitHub Actions artifact.

## Required GitHub Actions secrets

In **Settings → Secrets and variables → Actions → New repository secret**, add:

- `POLLINATIONS_API_KEY` — create an API key at https://enter.pollinations.ai. Free access/credits and model availability are controlled by the provider and may change; this is not an unlimited free-video guarantee.
- `YT_CLIENT_SECRETS_JSON` — complete contents of the Google OAuth Desktop client JSON file.
- `YT_TOKEN_JSON` — complete contents of the OAuth token JSON created by the local authorization step.

Never commit OAuth files or paste tokens into chat.

## YouTube API setup

1. Open https://console.cloud.google.com/ and create/select a project.
2. Enable **YouTube Data API v3**.
3. Configure the OAuth consent screen for your Google account.
4. Create an OAuth Client ID of type **Desktop app** and download its JSON.
5. Use Google's OAuth flow locally to authorize the YouTube channel with the `youtube.upload` scope. Save the resulting token JSON securely and add it as the `YT_TOKEN_JSON` secret.
6. Add the downloaded client JSON as `YT_CLIENT_SECRETS_JSON`.
7. Confirm the correct channel is selected in the Google account's YouTube authorization screen.

The YouTube API requires OAuth 2.0 for uploads. The default videos.insert quota is 100 uploads/day, which is ample for one Short per day.

## Run

After all three secrets are configured, open **Actions → Daily Hindi Facts Short → Run workflow** for a manual first run. Verify the video on the intended channel and inspect the artifact before relying on the daily schedule.

The scheduled workflow uses GitHub's IANA timezone support for 09:00 Asia/Kolkata. Scheduled runs can start late during GitHub load.

## Important limitations

- AI scene generation is currently an AI-generated still image with a slow cinematic camera move, not a fully AI-generated moving scene. A genuinely generated video model may require paid credits or separate GPU infrastructure.
- The initial facts file is a small starter pool. Expand it with reviewed, reputable sources before treating this as a high-volume facts channel.
- The pipeline will fail safely if a required secret, provider credit, model, or OAuth token is unavailable. It does not claim success unless YouTube returns a video ID.
- Check YouTube's current API policies and channel eligibility before enabling unattended public uploads.
