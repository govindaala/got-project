# GOT — Live / Clip Test Pipeline

The active workflow is now a **manual, non-publishing clip-pipeline test**.
The previous AI video-generation pipeline has been retired from the active branch.
Its pre-pivot source is preserved on branch `backup/pre-live-pivot-2026-12-07`.

## Current test flow

1. GitHub Actions is started manually from **Actions → GOT Live Clip Pipeline Test**.
2. The default test creates a synthetic 3-minute FFmpeg source (no external channel footage).
3. `clip_maker.py` produces up to three complete 55-second vertical clips at 1080×1920.
4. `output_videos/metadata.json` records each file and its rights status.
5. The workflow uploads the files only as a GitHub Actions artifact for inspection. It does **not** publish to YouTube.

## Using a real source later

Only use a local source file for which GOT has documented rights to reproduce and edit.
Run:

```bash
python clip_maker.py --input /path/to/authorized_source.mp4
```

The generated metadata defaults to `license_status: not_cleared` and `upload_allowed: false`.
Do not change those fields until the source licence explicitly permits the intended YouTube use, including commercial use where applicable.

## YouTube uploader

`upload.py` is kept separate from clip generation. It is a dry-run by default.
It only considers records explicitly marked `license_status: authorized` and `upload_allowed: true`.
Actual upload requires the explicit `--publish` flag and the existing GitHub Environment secrets:

- `JSON1` → expose to the script as `YT_CLIENT_SECRETS_JSON`
- `YT_TOKEN_JSON` → OAuth refresh-token JSON

Example (after rights clearance and setting the environment variables):

```bash
python upload.py --publish --privacy private
```

No upload is performed by the test workflow. For a separate optional dry-run/upload, use **Actions → GOT Upload Approved Clips**, enter the source test run ID, and leave `publish=false` for a dry-run. Actual upload requires deliberately setting `publish=true`; test-pattern clips are always rejected by the rights gate.

## Important limits

- This is a **clip-processing test**, not a 24/7 live relay server.
- It does not scrape YouTube, use browser cookies, or download Sansad TV.
- GitHub Actions is a transient runner; it is not an always-on streaming host.
- A source licence and YouTube YPP/Reused Content eligibility are separate checks.
- Existing OAuth secrets are not modified. Live Broadcast API access will require an OAuth token with an appropriate Live API scope before a real live-streaming module is enabled.

## Retired files

The prior video-generation scripts and workflows were removed from `main` after creating the backup branch above.


## GOT Live Relay (YouTube URL input)

Open **Actions → GOT Live Relay** and paste a YouTube watch, youtu.be, Shorts, or live URL into the single video-link input.

The workflow extracts the video ID and resolves it through the admin-maintained `APPROVED_YOUTUBE_FEEDS_JSON` environment secret. Configure it at **Settings → Environments → YT_TOKEN_ID → Environment secrets**. Its JSON format maps each YouTube video ID to a media feed authorized for retransmission:

```json
{
  "VIDEO_ID_11_CHARS": "https://your-authorized-provider.example/path/video.m3u8"
}
```

The operator enters only the YouTube URL; the feed mapping is configured once by the administrator. If no authorized feed is mapped, the workflow stops before creating a broadcast and reports why. A YouTube watch page is not itself a media feed; this implementation does not scrape YouTube, use browser cookies, or use third-party download sites.

Duration is selectable up to 90 minutes. Visibility defaults to private. The workflow creates a temporary YouTube Live broadcast/RTMP stream, relays the registered feed with FFmpeg, completes the broadcast, and discards runner-local temporary files. Test first with a short authorized feed and private visibility. This is not an always-on host.
