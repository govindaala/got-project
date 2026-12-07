#!/usr/bin/env python3
"""Create vertical clips from a local, authorized source file.

No YouTube scraping, cookies, or automatic publishing is performed here.
For the first pipeline test, TEST_PATTERN=true creates a synthetic FFmpeg video.
"""
import argparse
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT = ROOT / "output_videos"
CLIP_SECONDS = int(os.getenv("CLIP_SECONDS", "55"))
MAX_CLIPS = int(os.getenv("MAX_CLIPS_PER_RUN", "3"))


def run(command):
    print("+", " ".join(map(str, command)), flush=True)
    subprocess.run(command, check=True)


def probe(path):
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration:stream=codec_type,width,height",
        "-of", "json", str(path)
    ], text=True)
    return json.loads(raw)


def create_test_source(path):
    """Create a 3-minute synthetic test source; it contains no third-party footage."""
    run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
        "-t", "180", "-c:v", "libx264", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
        str(path)
    ])


def make_clip(source, destination, start, test_label):
    filter_graph = (
        "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,boxblur=24:8[bg];"
        "[0:v]scale=1080:-2[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,"
        f"drawtext=text='{test_label}':fontcolor=white:fontsize=34:"
        "box=1:boxcolor=black@0.65:boxborderw=12:x=36:y=90[outv]"
    )
    run([
        "ffmpeg", "-y", "-ss", str(start), "-i", str(source),
        "-t", str(CLIP_SECONDS), "-filter_complex", filter_graph,
        "-map", "[outv]", "-map", "0:a:0?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
        str(destination)
    ])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="Path to a locally available source file you are authorized to use.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--test-pattern", action="store_true",
                        default=os.getenv("TEST_PATTERN", "false").lower() == "true")
    args = parser.parse_args()

    if CLIP_SECONDS < 15 or MAX_CLIPS < 1:
        raise SystemExit("CLIP_SECONDS must be >=15 and MAX_CLIPS_PER_RUN must be >=1.")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    source = Path(args.input).resolve() if args.input else output_dir / "_synthetic_test_source.mp4"

    if args.input:
        if not source.is_file():
            raise SystemExit(f"Input file does not exist: {source}")
        source_kind = "user_supplied_authorized_file"
        source_title = source.stem
    elif args.test_pattern:
        create_test_source(source)
        source_kind = "synthetic_test_pattern"
        source_title = "GOT synthetic pipeline test"
    else:
        raise SystemExit("No source selected. Use --input for an authorized local file or --test-pattern for a synthetic test.")

    media = probe(source)
    duration = float(media.get("format", {}).get("duration", 0))
    if duration < CLIP_SECONDS:
        raise SystemExit(f"Source is only {duration:.1f}s; at least {CLIP_SECONDS}s is required.")

    # Produce only complete clips; never upload an accidental short tail.
    starts = list(range(0, int(duration) - CLIP_SECONDS + 1, CLIP_SECONDS))[:MAX_CLIPS]
    metadata = []
    for index, start in enumerate(starts, start=1):
        filename = f"got_clip_{index:02d}.mp4"
        destination = output_dir / filename
        make_clip(source, destination, start, "GOT TEST" if args.test_pattern else "GOT")
        clip_info = probe(destination)
        video_stream = next((s for s in clip_info.get("streams", []) if s.get("codec_type") == "video"), {})
        clip_duration = float(clip_info.get("format", {}).get("duration", 0))
        if (video_stream.get("width"), video_stream.get("height")) != (1080, 1920):
            raise RuntimeError(f"Unexpected output dimensions for {filename}.")
        if clip_duration < CLIP_SECONDS - 1.0:
            raise RuntimeError(f"Clip {filename} is incomplete ({clip_duration:.1f}s).")
        metadata.append({
            "file_path": str(destination.relative_to(ROOT)),
            "title": f"{source_title} | Clip {index} #Shorts",
            "description": "GOT clip pipeline test. This file is not cleared for publication.",
            "tags": ["GOT", "Shorts", "PipelineTest"],
            "source_kind": source_kind,
            "start_seconds": start,
            "duration_seconds": round(clip_duration, 2),
            "license_status": "not_cleared",
            "upload_allowed": False
        })

    metadata_path = output_dir / "metadata.json"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"CLIP_TEST_SUCCESS: {len(metadata)} clips; metadata={metadata_path}")
    print("Publishing is disabled. Review source rights and metadata before any upload.")


if __name__ == "__main__":
    main()
