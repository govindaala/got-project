# GOT Space Reels — staged pipeline

This workflow is intentionally a **research/media-only** stage. It does not use Piper,
does not consume Kaggle GPU time, and does not publish anything to Facebook.

## Stage 1: research and media

Run **GOT Space Reel — Research and Media Stage** manually from the
`feature/space-reels-stage2-kaggle-facebook` branch.

Required existing environment secrets in `YT_TOKEN_ID`:
- `EXA_API_KEY`
- `GEMINI_API_KEY`

It asks Exa for current space/nature/science research, uses Gemini to create a
Hindi Reel script, then downloads NASA Image and Video Library assets. The
pipeline fails closed unless it has at least three real image files and one
actual MP4 clip. It never replaces a missing video with a still image.

The resulting artifact is named `got-space-reel-research-<run number>` and
contains `script.json`, `exa_research.json`, `media_manifest.json`, and
the downloaded media directory.

## Remaining stages

IndicF5/Kaggle audio generation and Facebook Page Reels publishing are separate
stages and are not yet enabled in this workflow. Do not treat the research
artifact as a finished Reel. The known-good voice sample selection is the first
12 seconds of repository `aavaj.mp3`; the eventual Kaggle stage must use that
sample and must not silently fall back to Piper.
