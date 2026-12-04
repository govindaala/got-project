# Daily Hindi Facts Shorts

A GitHub Actions pipeline intended to create and publish one 20-second Hindi facts Short daily at **09:00 Asia/Kolkata**.

## Current pipeline

1. Select a source-linked Hindi fact from `facts.json`.
2. Generate a vertical AI scene through Pollinations when its key is configured; otherwise create a local illustrated background.
3. Create Hindi male narration using the MIT-licensed Piper Pratham voice.
4. Render a 1080x1920 MP4 with FFmpeg.
5. Upload as Public through YouTube Data API v3.
6. Keep the rendered MP4 as a 7-day GitHub Actions artifact.

## GitHub Actions secrets

The workflow currently reads YouTube OAuth values from the selected GitHub Environment:

- `json` — Google OAuth client JSON (the workflow expects this in the same Environment as the job).
- `YT_TOKEN_JSON` — OAuth refresh token, either as the raw token string or as token JSON.

`POLLINATIONS_API_KEY` is optional. Without it, the workflow creates a locally illustrated background instead of requesting an AI image. Provider credits and availability are not guaranteed.

Never commit OAuth files or paste tokens into chat. GitHub Environment secrets are not readable back after saving; keep a secure copy of OAuth credentials and refresh tokens.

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

After both YouTube OAuth secrets are configured in the same GitHub Environment used by the workflow, open **Actions → Daily Hindi Facts Short → Run workflow**. A successful run publishes a Public video immediately; do not run it as a harmless test.

The scheduled workflow uses GitHub's IANA timezone support for 09:00 Asia/Kolkata. Scheduled runs can start late during GitHub load.

## Important limitations

- AI scene generation is currently an AI-generated still image with a slow cinematic camera move, not a fully AI-generated moving scene. A genuinely generated video model may require paid credits or separate GPU infrastructure.
- The initial facts file is a small starter pool. Expand it with reviewed, reputable sources before treating this as a high-volume facts channel.
- The pipeline will fail safely if a required secret, provider credit, model, or OAuth token is unavailable. It does not claim success unless YouTube returns a video ID.
- Check YouTube's current API policies and channel eligibility before enabling unattended public uploads.


## Daily India news mode (added)

The scheduled 09:00 Asia/Kolkata run now selects `daily_news` rather than the rotating facts pool.
The news engine reads RSS feeds from Google News India, Indian Express, The Hindu and PIB.
It selects a recent story only when it finds at least two distinct publisher domains, or a
single official PIB primary-source item. If that minimum check fails, it stops rather than
inventing a story. The selected headline, available feed summary and source URLs are carried
into the script/video description. This is an automated first-pass filter, not a substitute
for a human fact-check; inspect the artifact and source links before relying on sensitive or
high-impact claims.

For manual runs, choose `daily_news` in the workflow input. `daily_fact` remains available.

## CPU/GPU hybrid execution (added)

- `EXECUTION_DEVICE=auto` prefers CUDA when PyTorch detects it, then Apple MPS, otherwise CPU.
- Faster-Whisper uses CUDA/float16 when detected and retries CPU/int8 if model initialization fails.
- FFmpeg uses NVIDIA NVENC only when both the encoder and an NVIDIA device are detected.
- If final NVENC encoding fails, the same render is retried with CPU/libx264.
- GitHub-hosted `ubuntu-latest` is treated as CPU-only unless a GPU is actually exposed; no GPU is assumed.
- PIL scene drawing and much of the current animation pipeline remain CPU work. This is hybrid execution,
  not a claim that every task is accelerated by a GPU.

Run local checks with:
```bash
python -m unittest discover -s tests -v
```
