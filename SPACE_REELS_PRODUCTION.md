# GOT Space Reel — End-to-end production

Run **GOT Space Reel — Full Production (Exa + Gemini + IndicF5 + Facebook Page)** manually from this branch.

## Pipeline

1. Exa researches current Space/Nature/Science news; Gemini 3.5 Flash-Lite drafts a fact-grounded Hindi 45–60 second Reel and supplies related English visual search phrases. If the configured model is unavailable, the script immediately falls back to Gemini 3.5 Flash; only transient 429/5xx errors receive one fixed 5-second retry.
2. NASA Image and Video Library, Wikimedia Commons and Internet Archive are queried in parallel using the exact topic plus related concepts/synonyms. Candidates are de-duplicated and ranked across all three libraries using topical relevance, available resolution/quality and license metadata; the best relevant downloadable images are selected. Source, creator/credit and license details are retained in the media manifest. Preflight requires at least three real images and one real MP4 clip; it does not silently replace missing video with a still.
3. The first 12 seconds of repository `aavaj.mp3` are converted to mono 24 kHz WAV and passed to the private Kaggle GPU notebook. IndicF5 runs in an isolated Python 3.10/CUDA environment. The notebook transcribes that short reference clip with Faster-Whisper and uses the transcript as IndicF5 `ref_text`. It splits narration into short complete sentences, generates each sentence with IndicF5, and joins them with brief natural pauses. It does not use NVIDIA or Piper voices.
4. FFmpeg creates a 1080×1920 MP4. Fade, smooth slide, dissolve, wipe and circle reveal transitions are rotated between shots. The visual timeline is extended to cover the complete narration, reusing the validated related assets if needed. The final MP4 is probed for dimensions and audio/video streams.
5. The finished video and research/media/audio manifests are uploaded as a GitHub artifact. Facebook publishing is a separate optional workflow input, default OFF. When enabled, the Reel is uploaded to the configured Facebook Page using the existing `FB_TOKEN` secret and Page ID used by the repository's existing Page Reels workflow.

## Required existing secrets in GitHub Environment `YT_TOKEN_ID`

- `EXA_AI`
- `GEMINI_API_KEY`
- `KAGGLE_USERNAME`
- `KAGGLE_KEY1`
- `HUGGING_TOKEN`
- `FB_TOKEN` (only needed when the manual `publish` input is enabled)

The workflow publishes its audio input and Hugging Face token as private Kaggle datasets. Secrets are not written to the repository or printed in logs. The notebook uses the first 12 seconds of `aavaj.mp3` as the voice reference, as established in the project's audio tests.

## Important quality and runtime notes

- The workflow does not run on every push; it is manually dispatched to avoid consuming Actions minutes or Kaggle GPU hours unintentionally.
- The workflow has a single active concurrency group to avoid overlapping Kaggle kernels and queue pile-ups.
- If video creation succeeds but Facebook upload fails, run **GOT Publish Saved Space Reel to Facebook Page** with the original Actions run ID. It downloads the saved Reel artifact and does not rerun Exa, Gemini, IndicF5 or FFmpeg. Keep `publish=false` for validation; set it to true only to publish.
- Kaggle output and the completed Reel are retained as GitHub artifacts.
- The initial production run must still be listened to and watched. A successful file/metadata check does not prove pronunciation, voice similarity, visual relevance or Facebook publication.
- Facebook publication is disabled by default; selecting `publish=true` is the explicit instruction to publish.
