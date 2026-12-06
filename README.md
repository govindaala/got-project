# got-project — Hindi News Video Automation

यह repository एक ही production pipeline चलाती है: हिंदी समाचार चयन → हिंदी स्क्रिप्ट → ComfyUI/LTX वीडियो → आपकी reference voice से F5-TTS → Whisper captions → FFmpeg final MP4 → YouTube preview/publish.

## Active production stack

1. **News:** RSS publishers + source corroboration. A non-government story requires corroboration from at least two publisher domains; otherwise the build stops.
2. **Visuals:** Kaggle GPU kernel runs local ComfyUI with Lightricks LTX-Video 0.9.5 2B. It generates 15–25 short portrait clips with a shared visual style and deterministic per-scene seeds.
3. **Voice:** SPRINGLab F5-Hindi-24KHz, conditioned on repository-root `aavaj.mp3`. The reference segment is transcribed with Faster-Whisper and the exact transcript is passed to F5-TTS. If required voice generation fails, the build stops.
4. **Captions and edit:** Faster-Whisper alignment + FFmpeg, 1080×1920, 24 FPS, Hindi subtitles, normalized narration.
5. **YouTube:** YouTube Data API v3 OAuth. Preview is the default. Public upload requires an explicit publish mode.

## Daily automation

The `Daily Hindi Facts Short` workflow is scheduled for 09:00 Asia/Kolkata. It can also be started manually from GitHub Actions. Scheduled runs remain in preview unless the repository environment variable `AUTO_PUBLISH_DAILY=true` is deliberately enabled.

## Required GitHub Environment secrets

Configure these in the `YT_TOKEN_ID` GitHub Environment:

- `JSON1`: Google OAuth client JSON
- `YT_TOKEN_JSON`: OAuth token JSON containing a refresh token
- `KAGGLE_USERNAME`: Kaggle username
- `KAGGLE_KEY1`: Kaggle API token

Do not commit credentials or model weights.

## Runtime notes

- Kaggle GPU availability and queue time are controlled by Kaggle; the workflow waits up to the configured limit and records kernel logs on timeout.
- T4 x2 does **not** create one 32 GiB VRAM pool. Each CUDA device has its own memory.
- The current active LTX graph is text-to-video. Flux, Wan, CogVideoX, Open-Sora, LatentSync, and alternate render backends have been retired from the production repository to prevent conflicting paths.
- AI-generated visuals are illustrative and must not be represented as real news footage.
- A generated video is not considered ready until the MP4, narration, captions, duration, and clip count all pass validation.

## Local tests

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

## YouTube authorization

Use `authorize_youtube.py` with the YouTube Data API v3 `youtube.upload` scope. Keep OAuth credentials private and store the refresh token in the GitHub Environment secret `YT_TOKEN_JSON`.
