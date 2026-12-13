from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

import requests

LOG = logging.getLogger("got.facebook")
DEFAULT_PAGE_NAME = "पूजा माटी की"
DEFAULT_GRAPH_VERSION = "v27.0"
GRAPH_ROOT = "https://graph.facebook.com"


def _normalise_name(value: str) -> str:
    return " ".join((value or "").split()).casefold()


def _graph_error(response: requests.Response) -> str:
    """Return a safe, concise Graph API error without ever echoing credentials."""
    try:
        payload: Any = response.json()
        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        message = str(error.get("message", "Graph API request failed"))
        code = error.get("code")
        subcode = error.get("error_subcode")
        suffix = f" (code {code}" if code is not None else ""
        if subcode is not None:
            suffix += f", subcode {subcode}"
        if suffix:
            suffix += ")"
        return message[:500] + suffix
    except Exception:
        return f"HTTP {response.status_code}; response body omitted"


def _get_json(session: requests.Session, url: str, *, params: dict[str, str], timeout: int = 30) -> dict[str, Any]:
    response = session.get(url, params=params, timeout=timeout)
    if not response.ok:
        raise RuntimeError(f"Facebook Graph API GET failed: {_graph_error(response)}")
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("Facebook Graph API returned an unexpected response")
    return payload


def _resolve_page_token(session: requests.Session, user_or_page_token: str, page_name: str, version: str) -> tuple[str, str]:
    base = f"{GRAPH_ROOT}/{version}"

    # A Page access token can identify the Page directly; otherwise treat it as a User token.
    me = _get_json(
        session, f"{base}/me",
        params={"fields": "id,name", "access_token": user_or_page_token},
    )
    if _normalise_name(str(me.get("name", ""))) == _normalise_name(page_name) and me.get("id"):
        return str(me["id"]), user_or_page_token

    pages = _get_json(
        session, f"{base}/me/accounts",
        params={
            "fields": "id,name,access_token,tasks",
            "limit": "100",
            "access_token": user_or_page_token,
        },
    )
    matches = [
        item for item in pages.get("data", [])
        if isinstance(item, dict)
        and _normalise_name(str(item.get("name", ""))) == _normalise_name(page_name)
    ]
    if len(matches) != 1:
        visible = [str(item.get("name", "")) for item in pages.get("data", []) if isinstance(item, dict)]
        if not matches:
            raise RuntimeError(
                f"Facebook Page '{page_name}' was not found in this token's accessible Pages. "
                f"Accessible Page names: {visible[:20]}. Check FB_TOKEN and Page access."
            )
        raise RuntimeError(f"More than one accessible Page matched '{page_name}'; refusing ambiguous publishing.")
    page = matches[0]
    page_token = str(page.get("access_token", "")).strip()
    page_id = str(page.get("id", "")).strip()
    if not page_id or not page_token:
        raise RuntimeError(
            f"Page '{page_name}' was found, but Meta did not return its Page access token. "
            "Check pages_show_list and Page task access."
        )
    tasks = page.get("tasks")
    if isinstance(tasks, list) and tasks and not any(str(task).upper() in {"CREATE_CONTENT", "MANAGE"} for task in tasks):
        raise RuntimeError(
            f"Token can see '{page_name}' but its returned Page tasks do not include CREATE_CONTENT or MANAGE."
        )
    return page_id, page_token


def publish_video(video_path: Path, topic: str) -> str | None:
    """Publish the completed MP4 as a native video post on the configured Facebook Page.

    FB_TOKEN may be a User token (Page access token is resolved via /me/accounts)
    or a Page token for the exact target Page. No token is logged.
    """
    token = os.getenv("FB_TOKEN", "").strip()
    if not token:
        LOG.warning("FB_TOKEN is not configured; Facebook publishing skipped.")
        return None
    if not video_path.is_file() or video_path.stat().st_size == 0:
        raise FileNotFoundError(f"Completed video not found or empty: {video_path}")

    page_name = os.getenv("FB_PAGE_NAME", DEFAULT_PAGE_NAME).strip() or DEFAULT_PAGE_NAME
    version = os.getenv("FB_GRAPH_API_VERSION", DEFAULT_GRAPH_VERSION).strip() or DEFAULT_GRAPH_VERSION
    if not re.fullmatch(r"v\\d+\\.\\d+", version):
        raise ValueError("FB_GRAPH_API_VERSION must look like v27.0")

    title_topic = re.sub(r"^\\s*\\d+\\s*(?:minutes?|mins?)\\s*[:：-]\\s*", "", topic, flags=re.I).strip()
    title = f"{page_name} | {title_topic or 'नई कहानी'}"[:90]
    description = f"{title_topic or 'नई 3D कहानी'}\\n\\nवीडियो: GOT 3D Animation"

    session = requests.Session()
    session.headers.update({"User-Agent": "GOT-Video-Publisher/1.0"})
    page_id, page_token = _resolve_page_token(session, token, page_name, version)
    endpoint = f"{GRAPH_ROOT}/{version}/{page_id}/videos"
    LOG.info("Uploading completed video to Facebook Page '%s' (Page ID ending %s).", page_name, page_id[-4:])

    with video_path.open("rb") as video_file:
        response = session.post(
            endpoint,
            data={
                "access_token": page_token,
                "title": title,
                "description": description,
                "published": "true",
            },
            files={"source": (video_path.name, video_file, "video/mp4")},
            timeout=(30, 1800),
        )
    if not response.ok:
        raise RuntimeError(f"Facebook video publishing failed: {_graph_error(response)}")
    result = response.json()
    video_id = str(result.get("id", "")).strip() if isinstance(result, dict) else ""
    if not video_id:
        raise RuntimeError("Facebook returned success without a video ID; verify the Page's published videos.")
    LOG.info("Facebook Page video published successfully. Video ID: %s", video_id)
    return video_id
