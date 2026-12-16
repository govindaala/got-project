#!/usr/bin/env python3
"""Cheap GitHub-run preflight: validate discussion, screenshots and notebook before Kaggle GPU work."""
import argparse
import ast
import json
import re
import wave
from pathlib import Path

def validate_notebook(path: Path) -> None:
    notebook = json.loads(path.read_text(encoding="utf-8"))
    if notebook.get("nbformat") != 4:
        raise ValueError("Production notebook must use nbformat 4.")
    code_cells = [c for c in notebook.get("cells", []) if c.get("cell_type") == "code"]
    init = next((c for c in code_cells if c.get("id") == "initialize-farmer-roundtable"), None)
    if init is None:
        raise ValueError("Notebook is missing initialize-farmer-roundtable cell.")
    source = "".join(init.get("source", []))
    tree = ast.parse(source, filename=str(path) + ":initialize-farmer-roundtable")
    embedded = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "script" for t in node.targets):
            embedded = ast.literal_eval(node.value)
            break
    if not isinstance(embedded, str):
        raise ValueError("Notebook embedded IndicF5 runner script was not found as a literal.")
    compile(embedded, str(path) + ":embedded-indicf5-runner", "exec")
    print("NOTEBOOK_SOURCE_PREFLIGHT: PASS (Python cell and embedded IndicF5 runner)")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifact-dir", default="discussion_artifact")
    ap.add_argument("--notebook", default="notebooks/hindi_farmer_roundtable_f5_production.ipynb")
    args = ap.parse_args()
    root = Path(args.artifact_dir)
    discussion_path = root / "discussion.json"
    if not discussion_path.is_file():
        raise FileNotFoundError("discussion.json missing before Kaggle upload.")
    data = json.loads(discussion_path.read_text(encoding="utf-8"))
    turns = data.get("turns") or []
    if len(turns) < 4:
        raise ValueError("Discussion has fewer than four turns.")
    screens = root / "browser_screenshots"
    missing = []
    for turn in turns:
        number = int(turn["turn"])
        speaker = str(turn["speaker"]).lower()
        hindi = str(turn.get("hindi_text", "")).strip()
        if speaker not in ("gemini", "nvidia") or not re.search(r"[\\u0900-\\u097F]", hindi):
            raise ValueError("Invalid speaker or missing Hindi text at turn {}.".format(number))
        for prefix in ("turn_", "reel_turn_"):
            stem = "{}{:02d}_{}".format(prefix, number, speaker)
            if not list(screens.glob(stem + "_page_*.png")) and not (screens / (stem + ".png")).is_file():
                missing.append(stem)
    if missing:
        raise FileNotFoundError("Missing rendered screenshot pages before Kaggle: " + ", ".join(missing[:20]))
    validate_notebook(Path(args.notebook))
    print("DISCUSSION_ASSET_PREFLIGHT: PASS; turns={}; screenshot_sets={}".format(len(turns), len(turns) * 2))

if __name__ == "__main__":
    main()
