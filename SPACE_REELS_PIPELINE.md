# GOT Space Reels — complete production pipeline

The research-only workflow remains available for inexpensive topic/media checks. The complete production workflow is now **GOT Space Reel — Full Production (Exa + Gemini + IndicF5 + Facebook Page)**.

## Full workflow

Run `.github/workflows/space-reels-production.yml` manually from branch `feature/space-reels-full-production`.

1. Exa researches a current Space/Nature/Science topic.
2. Gemini 3.5 Flash-Lite creates a fact-grounded Hindi Reel script and related English visual-search queries; Gemini 3.5 Flash is the current-model fallback. A stale configured model is skipped after its 404, without wasting time on a retry.
3. NASA, Wikimedia Commons and Internet Archive are searched in parallel using the topic and related concepts. Images from all three libraries are de-duplicated and ranked by relevance, resolution/quality and license metadata; the best relevant assets are selected. At least three usable images and one actual MP4 clip are required.
4. Kaggle GPU runs IndicF5 using the first 12 seconds of repository `aavaj.mp3` as the voice reference. No NVIDIA voice or Piper fallback is used.
5. FFmpeg renders a vertical 1080×1920 video with transitions including fade, smooth slide, dissolve, wipe and circle reveal. The visual timeline is extended to cover the full narration.
6. The final Reel and source assets are retained as a GitHub Actions artifact.
7. Facebook Page publishing is optional and defaults to OFF. Enable `publish=true` only when the video is ready to be published.

## Publish-only retry

If rendering succeeds but Facebook upload fails, run `.github/workflows/publish-space-reel-page.yml` with the original Actions run ID. It downloads the saved final Reel and does not repeat research, TTS or rendering.

## Required existing secrets in GitHub Environment `YT_TOKEN_ID`

- `EXA_AI`
- `GEMINI_API_KEY`
- `KAGGLE_USERNAME`
- `KAGGLE_KEY1`
- `HUGGING_TOKEN`
- `FB_TOKEN` only when publishing is enabled.

The Kaggle input dataset and Hugging Face token dataset are private. No secret value is printed or committed. See `SPACE_REELS_PRODUCTION.md` for architecture, validation and operational details.

## Acceptance checks

A successful GitHub workflow run proves that the automated stages completed and produced a technically valid MP4. It does not replace listening to the generated Hindi narration, checking that selected NASA visuals are contextually relevant, or verifying the public Facebook Page post.
