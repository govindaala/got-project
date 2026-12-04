# Daily India News & Hindi Shorts

This repository builds vertical Hindi YouTube Shorts. The scheduled workflow is configured for 09:00 Asia/Kolkata.

## Daily India news mode

The scheduled run selects `daily_news`. The first-pass news engine reads:
- BBC Hindi RSS
- Dainik Bhaskar national RSS
- Amar Ujala breaking-news RSS
- Aaj Tak home RSS
- Live Hindustan RSS
- Google News India, The Indian Express and The Hindu RSS
- Press Information Bureau (PIB) RSS

A non-official story must have a similar headline reported by at least two distinct publisher domains. A single PIB primary-source item is allowed as an official-source exception. If the source threshold is not met, the news engine stops instead of inventing a story. Source links are included in the video description.

This is a conservative RSS-based first pass, not a complete editorial fact-check. Feed summaries may be incomplete, and the generated narration is template-based. Human review is still recommended for allegations, legal matters, communal issues, elections, casualties, and other high-impact claims.

## CPU/GPU hybrid execution

- `EXECUTION_DEVICE=auto` prefers CUDA when PyTorch detects it, then Apple MPS, then an NVIDIA `nvidia-smi` probe for CTranslate2/Faster-Whisper, otherwise CPU.
- Faster-Whisper uses CUDA/float16 when available and retries CPU/int8 if GPU initialization fails.
- FFmpeg uses NVIDIA NVENC only when both the encoder and NVIDIA hardware are detected.
- If final NVENC encoding fails, the same final render is retried with CPU/libx264.
- GitHub-hosted `ubuntu-latest` is treated as CPU-only unless a GPU is actually exposed. Do not assume a hosted runner has a GPU.
- PIL scene drawing and the current cartoon animation renderer remain CPU work. This change does not yet make every rendering stage GPU accelerated.

## Current video renderer limitation

The current renderer still creates illustrated/cartoon scenes with Pillow. The `visual_scenes` prompts from the news payload are not yet connected to a photorealistic image/video generation provider. A cinematic photo/video scene engine is a separate next milestone; do not mistake this first news automation pass for completed photorealistic video generation.

## Run manually

Open **Actions → Daily Hindi Facts Short → Run workflow**:
- `connection_check`: checks YouTube OAuth only.
- `preview`: creates an artifact without uploading.
- `publish`: uploads publicly.
- Content preset `daily_news` creates a daily India news Short; `daily_fact` retains the facts mode.

The scheduled job currently uploads Public automatically when successful. Review the first news outputs and source quality before relying on unattended publication.

## Required GitHub Actions secrets

The workflow maps:
- `JSON1` → `YT_CLIENT_SECRETS_JSON` (Google OAuth client JSON)
- `YT_TOKEN_JSON` → `YT_TOKEN_JSON` (OAuth refresh token JSON or raw refresh token)

The job uses the GitHub Environment named `YT_TOKEN_ID`. Add both secrets to that same environment. Never commit OAuth credentials or paste them into chat.

## Local checks

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

## YouTube API setup

1. Create/select a Google Cloud project and enable YouTube Data API v3.
2. Configure OAuth consent and create a Desktop app OAuth client.
3. Authorize the target channel with the `youtube.upload` scope using the repository's `authorize_youtube.py` script.
4. Store the OAuth client JSON in GitHub Environment secret `JSON1` and the token JSON in `YT_TOKEN_JSON`.
5. Run `connection_check` before any public upload.

Keep OAuth files private. GitHub Environment secret values cannot be read back after saving; retain a secure local copy.
