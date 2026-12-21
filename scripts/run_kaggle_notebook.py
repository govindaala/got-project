#!/usr/bin/env python3
"""Submit or wait for an isolated Kaggle notebook run and download its outputs."""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import time


def run(cmd):
    print("+", " ".join(map(str, cmd)), flush=True)
    subprocess.run(list(map(str, cmd)), check=True)


def main():
    ap = argparse.ArgumentParser()
    for key in ("notebook", "input-dir", "output-dir", "dataset-slug", "kernel-slug", "title"):
        ap.add_argument("--" + key, required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--submit-only", action="store_true",
                      help="Create/update the dataset and submit the kernel, then exit.")
    mode.add_argument("--wait-only", action="store_true",
                      help="Wait for an already-submitted kernel and download its outputs.")
    a = ap.parse_args()

    user = os.environ["KAGGLE_USERNAME"]
    dataset = f"{user}/{a.dataset_slug}"
    kernel = f"{user}/{a.kernel_slug}"

    if not a.wait_only:
        root = pathlib.Path(a.input_dir)
        if not root.is_dir() or not any(root.iterdir()):
            raise SystemExit("Kaggle input directory is empty")

        metadata = {
            "title": a.title + " input",
            "id": dataset,
            "licenses": [{"name": "other"}],
            "isPrivate": True,
        }
        (root / "dataset-metadata.json").write_text(
            json.dumps(metadata), encoding="utf-8"
        )

        status = subprocess.run(
            ["kaggle", "datasets", "status", dataset],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        if status.returncode == 0:
            run(["kaggle", "datasets", "version", "-p", root,
                 "-m", a.title + " input refresh", "--dir-mode", "zip"])
        else:
            run(["kaggle", "datasets", "create", "-p", root, "-r", "zip"])

        expected = {
            p.name for p in root.iterdir()
            if p.is_file() and p.name != "dataset-metadata.json"
        }
        for attempt in range(1, 31):
            listing = subprocess.run(
                ["kaggle", "datasets", "files", dataset],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            visible = listing.stdout.casefold()
            if listing.returncode == 0 and all(name.casefold() in visible for name in expected):
                print("KAGGLE_DATASET_READY", dataset, sorted(expected), flush=True)
                break
            print(f"KAGGLE_DATASET_WAIT {attempt}/30: {listing.stdout.strip()}", flush=True)
            time.sleep(10)
        else:
            raise SystemExit("Kaggle dataset did not become visible with all uploaded input files")

        kernel_dir = pathlib.Path("kaggle-kernel")
        kernel_dir.mkdir(exist_ok=True)
        shutil.copy2(a.notebook, kernel_dir / "notebook.ipynb")
        kernel_metadata = {
            "id": kernel,
            "title": a.title,
            "code_file": "notebook.ipynb",
            "language": "python",
            "kernel_type": "notebook",
            "is_private": True,
            "enable_gpu": True,
            "enable_internet": True,
            "dataset_sources": [dataset],
            "competition_sources": [],
            "kernel_sources": [],
        }
        (kernel_dir / "kernel-metadata.json").write_text(
            json.dumps(kernel_metadata), encoding="utf-8"
        )

        pushed = subprocess.run(
            ["kaggle", "kernels", "push", "-p", kernel_dir],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        print(pushed.stdout, flush=True)
        if re.search(r"not valid dataset sources|could not be added to the kernel",
                     pushed.stdout, re.IGNORECASE):
            raise SystemExit("Kaggle rejected the input dataset source during kernel push")
        if pushed.returncode:
            remote = subprocess.run(
                ["kaggle", "kernels", "status", kernel],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            print("KAGGLE_STATUS_AFTER_PUSH_ERROR:", remote.stdout, flush=True)
            if remote.returncode or not any(
                marker in remote.stdout.upper() for marker in ("QUEUED", "RUNNING", "COMPLETE")
            ):
                raise SystemExit(pushed.returncode)

        print("KAGGLE_KERNEL_SUBMITTED", kernel, flush=True)
        if a.submit_only:
            return

    for attempt in range(1, 361):
        status = subprocess.run(
            ["kaggle", "kernels", "status", kernel],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        value = status.stdout.strip()
        upper = value.upper()
        print(f"KAGGLE_STATUS {attempt}/360: {value}", flush=True)
        if status.returncode and "COMPLETE" not in upper:
            raise SystemExit("Kaggle kernel status lookup failed: " + value)
        if "COMPLETE" in upper:
            break
        if any(marker in upper for marker in ("ERROR", "CANCEL")):
            subprocess.run(["kaggle", "kernels", "logs", kernel], check=False)
            raise SystemExit("Kaggle kernel failed: " + value)
        if attempt % 5 == 0:
            subprocess.run(["kaggle", "kernels", "logs", kernel], check=False)
        time.sleep(60)
    else:
        subprocess.run(["kaggle", "kernels", "logs", kernel], check=False)
        raise SystemExit("Kaggle kernel exceeded six-hour window")

    output = pathlib.Path(a.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    run(["kaggle", "kernels", "output", kernel, "-p", output])
    if not any(path.is_file() for path in output.rglob("*")):
        raise SystemExit("Kaggle output is empty")


if __name__ == "__main__":
    main()
