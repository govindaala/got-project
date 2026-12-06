#!/usr/bin/env python3
"""Inspect or allocate a Google Colab managed GPU runtime for got-project.

This manages the Colab runtime control plane only. It does not claim that a
runtime was created unless the Colab API returns a completed operation.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

API = "https://colaboratory.googleapis.com"
SCOPE = "https://www.googleapis.com/auth/colaboratory"
PREFERENCE = [x.strip().upper() for x in os.getenv("COLAB_GPU_PREFERENCE", "T4,L4,A100").split(",") if x.strip()]


def credentials() -> Credentials:
    raw = os.getenv("COLAB_OAUTH_TOKEN_JSON", "").strip()
    if not raw:
        raise RuntimeError("Missing GitHub Environment secret COLAB_OAUTH_TOKEN_JSON.")
    try:
        info = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("COLAB_OAUTH_TOKEN_JSON must contain Google OAuth authorized-user JSON.") from exc
    required = ("client_id", "client_secret", "refresh_token", "token_uri")
    missing = [key for key in required if not info.get(key)]
    if missing:
        raise RuntimeError("OAuth JSON is missing required fields: " + ", ".join(missing))
    cred = Credentials.from_authorized_user_info(info, scopes=[SCOPE])
    if not cred.valid:
        cred.refresh(Request())
    if not cred.token:
        raise RuntimeError("Google OAuth refresh completed without an access token.")
    return cred


def api_request(method: str, path: str, cred: Credentials, **kwargs):
    url = path if path.startswith("https://") else API + path
    response = requests.request(
        method, url, headers={"Authorization": f"Bearer {cred.token}"},
        timeout=90, **kwargs
    )
    if not response.ok:
        detail = response.text[:1200]
        raise RuntimeError(f"Colab API returned HTTP {response.status_code}: {detail}")
    return response.json() if response.content else {}


def list_gpu_specs(cred: Credentials) -> list[dict]:
    data = api_request("GET", "/v1beta/runtimespecs", cred)
    specs = [x for x in data.get("runtimeSpecs", [])
             if x.get("eligible") and x.get("key", {}).get("variant") == "VARIANT_GPU"]
    specs.sort(key=lambda x: (
        PREFERENCE.index(str(x.get("key", {}).get("accelerator", "")).upper())
        if str(x.get("key", {}).get("accelerator", "")).upper() in PREFERENCE else 999,
        str(x.get("key", {}).get("accelerator", ""))
    ))
    return specs


def wait_operation(operation: dict, cred: Credentials, timeout: int = 900) -> dict:
    name = operation.get("name")
    if not name:
        raise RuntimeError("Colab API did not return a long-running operation name.")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        current = api_request("GET", "/v1/" + name, cred)
        if current.get("done"):
            if current.get("error"):
                raise RuntimeError("Colab runtime creation failed: " + json.dumps(current["error"]))
            return current.get("response", {})
        time.sleep(10)
    raise TimeoutError(f"Colab operation {name} did not finish within {timeout} seconds.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("check", "create"), default="check")
    args = parser.parse_args()

    cred = credentials()
    specs = list_gpu_specs(cred)
    if not specs:
        raise RuntimeError(
            "Google OAuth succeeded, but this account currently has no eligible Colab GPU runtime spec. "
            "This can reflect plan eligibility, quota, or temporary availability."
        )

    print("COLAB_OAUTH: authenticated")
    print("ELIGIBLE_GPU_SPECS:")
    for item in specs:
        key = item["key"]
        print(f"- accelerator={key.get('accelerator')} variant={key.get('variant')} shape={key.get('shape')}")

    if args.mode == "check":
        print("RESULT: Colab API connection and eligible GPU-spec check passed; no runtime was allocated.")
        return 0

    selected = specs[0]["key"]
    runtime_id = "got-project-" + uuid.uuid4().hex[:12]
    operation = api_request(
        "POST", "/v1beta/runtimes", cred,
        params={"runtimeId": runtime_id, "requestId": str(uuid.uuid4())},
        json={"runtimeSpec": selected},
    )
    result = wait_operation(operation, cred)
    runtime_name = result.get("name") or result.get("runtime", {}).get("name") or f"runtimes/{runtime_id}"
    print(f"RUNTIME_CREATED: {runtime_name}")
    print(f"RUNTIME_GPU: {selected.get('accelerator')}")
    print("SECURITY: runtime proxy credentials were not printed or persisted.")
    print("NOTE: this step allocates a managed runtime; it does not yet submit the LTX render job.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"COLAB_BACKEND_ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
