#!/usr/bin/env python3
"""Durable FIFO dispatcher for GOT Science Reels (Supabase-backed)."""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

IST = ZoneInfo("Asia/Kolkata")
API_TIMEOUT = (10, 30)


class QueueError(RuntimeError):
    pass


def _config():
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not url or not key:
        raise QueueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
    return url, key


def _rpc(name: str, payload: dict):
    url, key = _config()
    response = requests.post(
        f"{url}/rest/v1/rpc/{name}",
        headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=API_TIMEOUT,
    )
    if not response.ok:
        raise QueueError(f"Supabase RPC {name} failed HTTP {response.status_code}: {response.text[:1000]}")
    if not response.content:
        return None
    return response.json()


def enqueue_today(now: datetime | None = None) -> int:
    now = now or datetime.now(IST)
    result = _rpc("got_enqueue_daily_slots", {"p_day": now.astimezone(IST).date().isoformat()})
    return int(result or 0)


def dispatch_next(now: datetime | None = None) -> str | None:
    """Reconcile today's slots, atomically claim one, then dispatch exactly one production run."""
    enqueue_today(now)
    claimed = _rpc("got_claim_next", {"p_now": (now or datetime.now(IST)).astimezone(IST).isoformat()})
    if not claimed:
        _rpc("got_worker_heartbeat", {"p_error": None})
        print("FIFO_IDLE: no due job or one-hour cooldown/active run is in effect")
        return None
    if isinstance(claimed, list):
        job = claimed[0] if claimed else None
    else:
        job = claimed
    if not job:
        return None
    queue_id = str(job["queue_id"])
    repo = os.environ["GITHUB_REPOSITORY"]
    token = os.environ["GITHUB_TOKEN"]
    ref = os.environ.get("PRODUCTION_REF", "main")
    api = f"https://api.github.com/repos/{repo}/actions/workflows/space-reels-parallel-production.yml/dispatches"
    response = requests.post(
        api,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        json={"ref": ref, "inputs": {"publish": "true", "queue_id": queue_id}},
        timeout=API_TIMEOUT,
    )
    if response.status_code == 204:
        print(f"FIFO_DISPATCHED: queue_id={queue_id} scheduled_for={job['scheduled_for']}")
        _rpc("got_worker_heartbeat", {"p_error": None})
        return queue_id
    # A definite client-side rejection means GitHub did not accept the dispatch.
    # For 5xx/network ambiguity, keep the lease; the stale-lease watchdog recovers it safely.
    if 400 <= response.status_code < 500:
        _rpc("got_release_claim", {"p_queue_id": queue_id, "p_error": response.text[:1500]})
    raise QueueError(
        f"GitHub workflow_dispatch failed HTTP {response.status_code}; "
        f"queue_id={queue_id}; response={response.text[:1000]}"
    )


def finish(queue_id: str, run_id: int, conclusion: str, error: str | None = None):
    result = _rpc(
        "got_finish_job",
        {
            "p_queue_id": queue_id,
            "p_run_id": int(run_id),
            "p_conclusion": conclusion,
            "p_error": error,
            "p_now": datetime.now(IST).isoformat(),
        },
    )
    if result is not True:
        raise QueueError(f"Queue finalization did not update a running job: {queue_id}")
    print(f"FIFO_FINISHED: queue_id={queue_id} conclusion={conclusion} cooldown=1h")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("dispatch")
    done = sub.add_parser("finish")
    done.add_argument("--queue-id", required=True)
    done.add_argument("--run-id", required=True, type=int)
    done.add_argument("--conclusion", required=True)
    done.add_argument("--error", default=None)
    args = parser.parse_args()
    if args.command == "dispatch":
        dispatch_next()
    else:
        finish(args.queue_id, args.run_id, args.conclusion, args.error)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FIFO_WORKER_ERROR: {exc}")
        raise
