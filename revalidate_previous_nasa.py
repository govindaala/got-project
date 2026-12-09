#!/usr/bin/env python3
"""Re-check NASA item metadata for the archived Shorts before publication."""
import json, re, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NASA_API = "https://images-api.nasa.gov"
GUIDELINES = "https://www.nasa.gov/nasa-brand-center/images-and-media/"

def fetch_record(nasa_id):
    url = NASA_API + "/search?" + urllib.parse.urlencode({
        "q": nasa_id, "media_type": "image", "page": 1
    })
    req = urllib.request.Request(url, headers={
        "User-Agent": "GOT-SpaceShorts/1.3 (NASA rights recheck)",
        "Accept": "application/json"
    })
    with urllib.request.urlopen(req, timeout=45) as response:
        data = json.loads(response.read().decode("utf-8"))
    for entry in data.get("collection", {}).get("items", []):
        meta = (entry.get("data") or [{}])[0]
        if str(meta.get("nasa_id", "")).casefold() == nasa_id.casefold():
            return meta
    return None

research_path = ROOT / "space_shorts_output" / "research.json"
if not research_path.is_file():
    raise SystemExit("Archived research.json missing; refusing upload.")
stories = json.loads(research_path.read_text(encoding="utf-8"))
checked = 0
blocked = 0

for story in stories:
    rel = story.get("media_assets_file", "")
    media_path = ROOT / rel
    if not media_path.is_file():
        print("ARCHIVE_MEDIA_MISSING", story.get("topic"), rel)
        blocked += 1
        continue
    assets = json.loads(media_path.read_text(encoding="utf-8"))
    for asset in assets:
        nasa_id = str(asset.get("nasa_id", "")).strip()
        if asset.get("media_type") != "image" or not nasa_id:
            asset["rights_basis"] = None
            continue
        try:
            meta = fetch_record(nasa_id)
            time.sleep(0.2)
        except Exception as exc:
            print("NASA_RECHECK_ERROR", nasa_id, str(exc)[:180])
            meta = None
        if not meta:
            asset["rights_basis"] = None
            asset["rights_check"] = "NASA API item-level record could not be revalidated; automatic upload blocked."
            blocked += 1
            continue

        title = str(meta.get("title", ""))
        description = str(meta.get("description", ""))
        creator = str(meta.get("secondary_creator") or meta.get("photographer") or asset.get("creator", "NASA"))
        rights_text = " ".join([title, description, creator]).lower()
        explicit_restriction = bool(re.search(
            r"copyright|all rights?|used with permission|permission granted|©",
            rights_text
        ))
        asset["title"] = title or asset.get("title", "")
        asset["creator"] = creator or "NASA"
        asset["credit"] = "NASA / " + creator if creator and creator != "NASA" else "NASA"
        asset["source_page"] = "https://images.nasa.gov/details/" + nasa_id
        if explicit_restriction:
            asset["rights_basis"] = None
            asset["license"] = None
            asset["license_url"] = None
            asset["rights_check"] = "NASA item metadata contains a copyright/permission restriction; rights-holder permission required."
            print("NASA_RIGHTS_BLOCK", nasa_id, creator)
            blocked += 1
        else:
            asset["license"] = "NASA Media Usage Guidelines"
            asset["license_url"] = GUIDELINES
            asset["rights_basis"] = "nasa_media_guidelines"
            asset["rights_check"] = (
                "NASA API item record revalidated; no explicit copyright/permission marker found in title, "
                "description or creator metadata. Use factually, credit NASA, do not imply endorsement, "
                "and separately respect identifiable-person/privacy restrictions."
            )
            checked += 1
    media_path.write_text(json.dumps(assets, ensure_ascii=False, indent=2), encoding="utf-8")

print(f"NASA_ARCHIVE_RECHECK checked={checked} blocked={blocked}")
