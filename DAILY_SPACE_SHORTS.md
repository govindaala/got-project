# GOT Daily Space Shorts

A separate Hindi Shorts workflow for space, ISRO, NASA, astronomy and related scientific research.

## Pipeline

1. Exa Search API retrieves recent space-science source pages and extracts page text.
2. Gemini 3.1 Flash-Lite uses only those Exa results to create Hindi narration, titles, captions, descriptions, tags and source references. Gemini does not use paid Google Search grounding.
3. Piper Hindi neural TTS creates narration locally on the GitHub Actions runner.
4. Pillow creates original 9:16 space-themed visuals; FFmpeg renders MP4 Shorts.
5. A manifest is prepared for the repository's existing rights-gated YouTube uploader.
6. YouTube upload is available only when explicitly selected on a manual workflow run.

## Schedule and first-run safety

- Daily schedule: 06:00 IST, 10 Shorts generated into a downloadable GitHub Actions artifact.
- Manual run: choose 10, 12 or 15 videos.
- Publishing is OFF by default. First inspect the generated artifact and voice quality.
- Manual publishing can be enabled with `publish=true` and should initially use `private`.
- Do not enable public daily publishing until the first batch has been reviewed.

## Secrets

- Environment secret in `YT_TOKEN_ID`: `EXA_AI` (mapped to runtime variable `EXA_API_KEY`).
- Repository secret: `GEMINI_API_KEY`.
- Existing `YT_TOKEN_ID` environment secrets for upload: `JSON1`, `YT_TOKEN` and/or `YT_TOKEN_JSON`.

No new voice API key is required. Piper's Hindi Pratham medium voice model is downloaded during the run and is not committed to the repository.

## Isolation guarantee

This workflow has its own concurrency group and does not import or modify `relay.py`, `live-relay.yml`, `clip_maker.py`, or `upload.py`. The existing uploader is only called for the new pipeline's generated manifest after explicit manual approval.

## Current limitations

The first version uses original generated space illustrations with title/caption overlays and a Hindi voice track. It does not download NASA/ISRO footage or third-party video clips. Exa search results and source links improve traceability but do not guarantee that every generated claim is correct; review the first batch before publishing.
