# got-project — Hindi News Video Automation

यह repository एक ही production pipeline चलाती है: हिंदी समाचार चयन → scene images → LTX image-to-video → आपकी reference voice से F5-TTS → Whisper captions → FFmpeg final MP4 → YouTube preview/publish.

## Active production stack

1. **News:** RSS publishers + source corroboration + public-interest filters. Non-government stories require corroboration from at least two publisher domains. Travel/SEO/lifestyle spam is filtered.
2. **Scene images:** SDXL-Turbo FP16 runs on the Kaggle GPU. It creates 15–25 vertical scene images with a shared visual style and deterministic seeds. Its weights are released before loading LTX to control VRAM.
3. **Video:** ComfyUI runs locally on Kaggle with Lightricks LTX-Video 0.9.5 2B. The official native LTX image-to-video node animates each scene image into a roughly 4.1-second MP4 clip. ComfyUI then applies the official Real-ESRGAN x4 model to decoded frames before saving each clip.
4. **Voice:** SPRINGLab F5-Hindi-24KHz runs on the Kaggle GPU after ComfyUI is stopped and VRAM is released. The user's `aavaj.mp3` is transcribed with Faster-Whisper and used as the voice reference. No alternate voice is allowed.
5. **Captions and edit:** Faster-Whisper alignment + FFmpeg, 1080×1920, 60 FPS, Hindi subtitles and normalized narration.
6. **YouTube:** YouTube Data API v3 OAuth. Preview is the default; public upload requires explicit publish mode.

## Daily automation

The `Daily Hindi Facts Short` workflow is scheduled for 09:00 Asia/Kolkata. It can also be started manually from GitHub Actions. Scheduled runs remain in preview unless `AUTO_PUBLISH_DAILY=true` is deliberately enabled in the GitHub Environment.

## Required GitHub Environment secrets

Configure these in the `YT_TOKEN_ID` GitHub Environment:

- `JSON1`: Google OAuth client JSON
- `YT_TOKEN_JSON`: OAuth token JSON containing a refresh token
- `KAGGLE_USERNAME`: Kaggle username
- `KAGGLE_KEY1`: Kaggle API token

Do not commit credentials or model weights.

## Runtime notes

- Kaggle GPU availability and queue time are controlled by Kaggle; the workflow waits up to 150 minutes and records kernel logs on timeout.
- T4 x2 does **not** create one 32 GiB VRAM pool. Each CUDA device has its own memory.
- Flux, CogVideoX, Wan, Open-Sora, LatentSync, alternate render backends, and the local CPU renderer have been retired from the active repository.
- AI-generated visuals are illustrative and must not be represented as real news footage.
- A generated video is not ready until clip count, MP4 decoding, voice, captions, duration and final MP4 validation pass.

## Local tests

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

## YouTube authorization

Use `authorize_youtube.py` with the YouTube Data API v3 `youtube.upload` scope. Keep OAuth credentials private and store the refresh token in the GitHub Environment secret `YT_TOKEN_JSON`.
