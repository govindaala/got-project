# GOT — Live Relay

## One-link workflow

Open **Actions → GOT Live Relay → Run workflow**, paste the YouTube video URL, and start the job. The workflow uses these fixed defaults:

- Visibility: **Private**
- Maximum duration: **90 minutes**
- YouTube reusable RTMP stream: created once and reused when available
- Broadcast: created and bound automatically through the YouTube Live Streaming API
- Relay: FFmpeg sends the approved media feed to YouTube and the broadcast is completed when the relay ends

The operator-facing workflow has only one input: the YouTube URL.

## Required one-time setup

In **Settings → Environments → YT_TOKEN_ID → Environment secrets**, configure:

- `JSON1`: Google OAuth client JSON
- `YT_TOKEN`: OAuth refresh token (or use `YT_TOKEN_JSON` if configured)
- `APPROVED_YOUTUBE_FEEDS_JSON`: administrator-maintained map from YouTube video ID to an authorized direct media feed URL

Example:

```json
{
  "gmtuuyp3KTw": "https://your-authorized-provider.example/path/video.m3u8"
}
```

The mapped feed must be an authorized direct HTTP(S) media URL, such as an MP4 or HLS playlist. Do not put a YouTube watch/live page URL in this map.

## Important source limitation

A YouTube watch/live URL identifies a video page; it is **not** a direct media feed that the YouTube Live Streaming API or this relay can ingest. This workflow extracts the video ID and looks up its approved feed in `APPROVED_YOUTUBE_FEEDS_JSON`. If no mapping exists, it stops before creating a broadcast.

This implementation intentionally does not scrape YouTube, extract protected playback URLs, use browser cookies, or use third-party downloader services. A video can be relayed only when its owner/operator has an authorized direct media feed and the rights to retransmit it.

## Runtime and limitations

- Maximum relay duration is fixed at 90 minutes.
- The broadcast is created as **Private** for safer testing.
- GitHub Actions is a temporary runner, not an always-on streaming server.
- Actual end-to-end Live operation still needs a short test using a valid authorized media feed and a channel with YouTube Live API access.
- YouTube API manages broadcasts and stream resources; FFmpeg performs the actual media encoding and RTMP transmission.

## Other workflows

The repository may contain separate clip-generation and upload workflows. They are independent of this Live Relay workflow.

## OBS-style server-side workflow

A second workflow is available at **Actions → GOT OBS-style Server Live → Run workflow**. It accepts:
- `media_url`: an authorized direct HTTP(S) MP4 URL or HLS playlist URL ending in/serving a media playlist (often `.m3u8`)
- `stream_title`: the title for the YouTube Live broadcast

The GitHub Actions runner downloads/reads the media source with FFmpeg and sends it to the channel's reusable RTMP stream. It does not require OBS or a computer to remain on. Visibility remains **Private** and runtime is capped at **90 minutes**. It uses the existing `JSON1`, `YT_TOKEN`, and optional `YT_TOKEN_JSON` secrets; it does **not** require `APPROVED_YOUTUBE_FEEDS_JSON`.

Important: paste a direct media URL, not a YouTube watch/live page URL. If the video exists only as a YouTube page, this workflow cannot turn that page into a media feed. Use an original video file hosted at an authorized location or an authorized direct HLS/MP4 feed. The source host must allow the GitHub runner to access it. Do not use a source unless you have permission to retransmit it.
