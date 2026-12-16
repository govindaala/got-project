# GOT Space Reels — staged pipeline

This workflow is intentionally a **research/media-only** stage. It does not use Piper,
does not consume Kaggle GPU time, and does not publish anything to Facebook.

## Stage 1: research and media

Run **GOT Space Reel — Research and Media Stage** manually from the
`feature/space-reels-indicf5-facebook-page` branch.

Required existing environment secrets in `YT_TOKEN_ID`:
- `EXA_API_KEY`
- `GEMINI_API_KEY`

It asks Exa for current space/nature/science research, uses Gemini to create a
Hindi Reel script, then downloads NASA Image and Video Library assets. Gemini also supplies a set
of related scientific visual-search phrases. The collector tries the exact
topic first, then related concepts and synonyms, de-duplicates NASA asset IDs,
and validates downloaded files. It fails closed unless it has at least three
real image files and one actual MP4 clip; it never replaces a missing video
with a still image.

When a final audio WAV is supplied to the renderer, the shot sequence uses
short CapCut-style FFmpeg transitions (fade, smooth slide, circle reveal,
wipe and dissolve) between scenes. These are rendered into the MP4 itself,
not dependent on an editor extension or plugin.

The resulting artifact is named `got-space-reel-research-<run number>` and
contains `script.json`, `exa_research.json`, `media_manifest.json`, and
the downloaded media directory.

## Remaining stages

IndicF5/Kaggle audio generation is not yet wired into this workflow. A native Facebook Page Reels publisher script has been added, but it is not yet connected to the end-to-end workflow. Do not treat the research
artifact as a finished Reel. The known-good voice sample selection is the first
12 seconds of repository `aavaj.mp3`; the eventual Kaggle stage must use that
sample and must not silently fall back to Piper.
