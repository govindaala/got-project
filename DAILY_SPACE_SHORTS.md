# GOT Daily Space Shorts

A separate Hindi Shorts workflow for space, ISRO, NASA, astronomy and related scientific research.

## Pipeline

1. Exa Search API retrieves recent space-science source pages and extracts page text.
2. Gemini 3.1 Flash-Lite uses only those Exa results to create Hindi narration, title, caption, description, tags, hashtags and source references.
3. Piper Hindi neural TTS creates narration locally on the GitHub Actions runner.
4. The renderer prefers Wikimedia Commons assets with per-file reuse licences, then NASA media. If neither provides related media, it attempts screenshots of up to two source pages already cited in the research. Playwright Chromium captures the visible page; FFmpeg renders vertical MP4 Shorts.
5. The manifest includes the caption, full description, research source links, per-asset media credits, tags and hashtags.
6. The workflow automatically uploads every video that passes the per-asset rights gate to YouTube.

## Upload behavior

- Upload is automatic for scheduled and manual runs; there is no separate publish toggle.
- Visibility defaults to **public**. A manual run may choose public, unlisted or private. Scheduled uploads are also public.
- Assets with explicit Public Domain, CC0, CC BY or CC BY-SA licence metadata and a licence URL can pass the automatic upload gate. The renderer searches this licensed Commons media first.
- NASA-library assets without clear item-level licence metadata and other unclear media remain review_required. Source-page screenshots are now allowed through the automatic upload gate with the publisher/page URL credited in the description, as requested. This attribution does not itself grant reuse rights or guarantee that a copyright exception applies. NASA may host third-party copyrighted content, and NASA's permission to display it does not automatically grant reuse rights to others.
- If no video passes the rights gate, the workflow reports that nothing was uploaded and retains the generated videos and metadata in its artifact.

## Schedule and manual test

- Daily schedule: 06:00 IST, 10 Shorts generated.
- Manual run: choose 1, 10, 12 or 15 videos and the YouTube visibility. The default is 10 videos for the next test.
- For the next test, keep the default count at **10** and choose **public** visibility.
- Videos that pass the media rights gate will be published publicly on YouTube as soon as the upload succeeds.

## Secrets

- Environment secret in `YT_TOKEN_ID`: `EXA_AI` (mapped to runtime variable `EXA_API_KEY`).
- Repository secret: `GEMINI_API_KEY`.
- Existing `YT_TOKEN_ID` environment secrets for upload: `JSON1`, `YT_TOKEN` and/or `YT_TOKEN_JSON`.

No new voice API key is required. Piper's Hindi Pratham medium voice model is downloaded during the run and is not committed to the repository.

## Isolation guarantee

This workflow has its own concurrency group and does not modify `relay.py`, `live-relay.yml`, `clip_maker.py`, or the existing clip-upload workflow.

## NASA media guidance

NASA says its content is generally not subject to copyright in the United States and may be used factually for educational or informational purposes, but third-party copyrighted material can appear on NASA websites and must be separately cleared. The automation therefore does not infer a reusable licence solely from a NASA URL or credit line. See the [NASA media usage guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/).
