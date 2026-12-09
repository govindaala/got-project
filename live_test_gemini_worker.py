#!/usr/bin/env python3
"""Independent GOT Gemini SEO worker. Only the video file and a generic task prompt are sent to Gemini."""
import argparse
import json
import mimetypes
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from google import genai
from google.genai import types

PROMPT = """Watch and understand the supplied video using its visual content and audio.
Act independently as an expert YouTube audience-growth and SEO strategist. Decide the most suitable language, angle, audience intent, and packaging from the video itself. Produce the strongest compelling and discoverable YouTube metadata you can.

Return ONLY valid JSON with exactly these keys:
{
  "language": "chosen language name",
  "title": "one best YouTube title",
  "caption": "short compelling caption",
  "description": "complete YouTube description",
  "hashtags": ["..."],
  "tags": ["..."],
  "thumbnail_text": ["short option 1", "short option 2", "short option 3"],
  "content_summary": "brief description of what the video actually contains"
}
Make creative editorial choices yourself. Do not ask for channel details or external context. Base the metadata on the supplied video, not on its filename. Make the title engaging and searchable while keeping it relevant to what is actually shown or said. Do not invent people, events, claims, or details that are not supported by the video. Do not include markdown fences or commentary outside the JSON.
"""


def parse_args():
    parser = argparse.ArgumentParser(description="Analyze one video with Gemini and generate YouTube SEO metadata.")
    parser.add_argument("--video", required=True, help="Path to the downloaded video file.")
    parser.add_argument("--output", default="gemini_seo.json", help="Output JSON path.")
    parser.add_argument("--usage-output", default="gemini_usage.json", help="Output file for the API usage metadata returned by Gemini.")
    parser.add_argument("--model", default=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    parser.add_argument("--poll-seconds", type=int, default=5)
    parser.add_argument("--timeout-seconds", type=int, default=1800)
    return parser.parse_args()


def main():
    args = parse_args()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY secret is missing.")

    source = Path(args.video).resolve()
    if not source.is_file() or source.stat().st_size == 0:
        raise RuntimeError("Video file is missing or empty.")

    mime_type, _ = mimetypes.guess_type(source.name)
    if not mime_type or not mime_type.startswith("video/"):
        mime_type = "video/mp4"

    print("STAGE 1/4: Initializing Gemini client.", flush=True)
    client = genai.Client(api_key=api_key)
    uploaded = None

    try:
        # Use a neutral temporary filename so the source URL/name is not sent as metadata.
        with tempfile.TemporaryDirectory(prefix="got-gemini-") as temp_dir:
            safe_video = Path(temp_dir) / ("input-video" + (source.suffix.lower() or ".mp4"))
            shutil.copyfile(source, safe_video)

            print("STAGE 2/4: Uploading video bytes to Gemini Files API (no source URL or channel metadata).", flush=True)
            uploaded = client.files.upload(file=str(safe_video))
            if not uploaded or not uploaded.name:
                raise RuntimeError("Gemini did not return an uploaded file reference.")

            print("STAGE 3/4: Waiting for Gemini to finish video processing.", flush=True)
            deadline = time.monotonic() + args.timeout_seconds
            while not uploaded.state or uploaded.state.name != "ACTIVE":
                if uploaded.state and uploaded.state.name == "FAILED":
                    raise RuntimeError("Gemini reported that video processing failed.")
                if time.monotonic() >= deadline:
                    raise TimeoutError("Timed out while Gemini was processing the video.")
                time.sleep(max(1, args.poll_seconds))
                uploaded = client.files.get(name=uploaded.name)

            print("STAGE 4/4: Asking Gemini to analyze the video and generate SEO metadata.", flush=True)
            response = client.models.generate_content(
                model=args.model,
                contents=[uploaded, PROMPT],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.9,
                ),
            )

            raw = (response.text or "").strip()
            if not raw:
                raise RuntimeError("Gemini returned an empty response.")
            result = json.loads(raw)

            required = ["language", "title", "caption", "description", "hashtags", "tags", "thumbnail_text", "content_summary"]
            missing = [key for key in required if key not in result]
            if missing:
                raise RuntimeError("Gemini JSON is missing required fields: " + ", ".join(missing))

            output = Path(args.output)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            usage = getattr(response, "usage_metadata", None)
            usage_record = {
                "model": args.model,
                "prompt_token_count": getattr(usage, "prompt_token_count", None) if usage else None,
                "candidates_token_count": getattr(usage, "candidates_token_count", None) if usage else None,
                "total_token_count": getattr(usage, "total_token_count", None) if usage else None,
                "thoughts_token_count": getattr(usage, "thoughts_token_count", None) if usage else None,
                "cached_content_token_count": getattr(usage, "cached_content_token_count", None) if usage else None,
                "tool_use_prompt_token_count": getattr(usage, "tool_use_prompt_token_count", None) if usage else None,
                "prompt_tokens_details": (
                    [item.model_dump(mode="json") if hasattr(item, "model_dump") else str(item)
                     for item in (getattr(usage, "prompt_tokens_details", None) or [])]
                    if usage else []
                ),
                "candidates_tokens_details": (
                    [item.model_dump(mode="json") if hasattr(item, "model_dump") else str(item)
                     for item in (getattr(usage, "candidates_tokens_details", None) or [])]
                    if usage else []
                ),
                "usage_metadata_available": usage is not None,
            }
            usage_path = Path(args.usage_output)
            usage_path.parent.mkdir(parents=True, exist_ok=True)
            usage_path.write_text(json.dumps(usage_record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            print("SUCCESS: Gemini SEO JSON created at " + str(output), flush=True)
            print("GEMINI_API_USAGE: " + json.dumps(usage_record, ensure_ascii=False), flush=True)
            print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    finally:
        if uploaded and uploaded.name:
            try:
                client.files.delete(name=uploaded.name)
                print("Temporary Gemini upload deleted.", flush=True)
            except Exception as exc:
                print("WARNING: Could not delete temporary Gemini upload: " + type(exc).__name__, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("GEMINI WORKER FAILED: " + type(exc).__name__ + ": " + str(exc), file=sys.stderr, flush=True)
        sys.exit(1)
