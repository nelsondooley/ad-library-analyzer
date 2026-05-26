#!/usr/bin/env python3
"""Fetch ads from the Meta Ad Library via Apify's first-party scraper.

Thin CLI around `apify/facebook-ads-scraper`. Output is the raw per-ad JSON
array returned by the actor — feed into `normalize.py` for a tabular schema.

Usage:
    # By keyword
    python fetch.py --query "Shopify" --out raw.json --country US --max-run-secs 600

    # By advertiser page URL
    python fetch.py --page-url "https://www.facebook.com/shopify/" --out raw.json

    # By direct Ad Library URL
    python fetch.py --start-url "https://www.facebook.com/ads/library/?..." --out raw.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

APIFY_ACTOR = "apify~facebook-ads-scraper"
DEFAULT_MAX_RUN_SECS = 600  # 10 min; actor bills per-event, not per-time
DEFAULT_POLL_INTERVAL = 5

# Apify run status enum: READY, RUNNING, SUCCEEDED, FAILED, TIMING-OUT,
# TIMED-OUT, ABORTING, ABORTED.
TERMINAL_STATUSES = {"SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"}


def _ads_library_url(query: str, country: str, active_status: str) -> str:
    base = "https://www.facebook.com/ads/library/"
    params = {
        "active_status": active_status,
        "ad_type": "all",
        "country": country,
        "q": query,
        "search_type": "keyword_unordered",
    }
    from urllib.parse import urlencode
    return f"{base}?{urlencode(params)}"


def _page_ads_url(page_url: str, country: str, active_status: str) -> str:
    """Return the Facebook page URL untouched.

    The actor accepts a page URL directly and handles the slug→numeric pageId
    lookup internally. We don't try to construct an Ad Library URL ourselves
    because `view_all_page_id` requires a numeric ID, and resolving that from
    a slug without authenticated FB access is fragile.

    `country` and `active_status` are passed via the payload instead.
    """
    return page_url


def _dataset_item_count(token: str, dataset_id: str) -> int | None:
    r = requests.get(
        f"https://api.apify.com/v2/datasets/{dataset_id}",
        params={"token": token},
        timeout=30,
    )
    if r.status_code != 200:
        return None
    return r.json().get("data", {}).get("cleanItemCount")


def _fetch_dataset_items(token: str, dataset_id: str) -> list[dict]:
    r = requests.get(
        f"https://api.apify.com/v2/datasets/{dataset_id}/items",
        params={"token": token, "format": "json", "clean": "true"},
        timeout=120,
    )
    r.raise_for_status()
    return r.json()


def _abort_run(token: str, run_id: str) -> None:
    """Best-effort abort. Apify keeps billing the run until the actor stops,
    so the polling-deadline and KeyboardInterrupt paths MUST call this.
    """
    try:
        requests.post(
            f"https://api.apify.com/v2/actor-runs/{run_id}/abort",
            params={"token": token},
            timeout=30,
        )
        print(f"  Aborted run {run_id}", file=sys.stderr)
    except Exception as e:
        print(f"  Abort failed for run {run_id}: {e}", file=sys.stderr)


def fetch(
    start_url: str,
    token: str,
    count: int | None = None,
    active_status: str = "all",
    max_run_secs: int = DEFAULT_MAX_RUN_SECS,
    memory_mb: int = 256,
    poll_interval: int = DEFAULT_POLL_INTERVAL,
) -> list[dict]:
    """Run the actor asynchronously, poll for status, then pull the dataset.

    Recovers partial data on any non-SUCCEEDED terminal status — heavy
    advertisers can hit the actor-run timeout but still produce useful data.
    """
    payload: dict = {"startUrls": [{"url": start_url}]}
    if count is not None:
        payload["resultsLimit"] = count
    if active_status and active_status != "all":
        payload["activeStatus"] = active_status

    start_endpoint = f"https://api.apify.com/v2/acts/{APIFY_ACTOR}/runs"
    r = requests.post(
        start_endpoint,
        params={"token": token, "timeout": max_run_secs, "memory": memory_mb},
        json=payload,
        timeout=60,
    )
    if r.status_code not in (200, 201):
        try:
            err = r.json().get("error", {})
        except Exception:
            err = {"message": r.text[:500]}
        raise RuntimeError(f"Apify start failed ({r.status_code}): {err}")

    run = r.json()["data"]
    run_id = run["id"]
    dataset_id = run["defaultDatasetId"]
    print(f"Started run {run_id} (dataset {dataset_id})")

    status_endpoint = f"https://api.apify.com/v2/actor-runs/{run_id}"
    deadline = time.time() + max_run_secs + 60
    status = "READY"
    last_count = -1
    try:
        while time.time() < deadline:
            time.sleep(poll_interval)
            s = requests.get(status_endpoint, params={"token": token}, timeout=30)
            if s.status_code != 200:
                print(f"  status check returned {s.status_code}, retrying", file=sys.stderr)
                continue
            status = s.json()["data"]["status"]
            item_count = _dataset_item_count(token, dataset_id)
            if item_count is not None and item_count != last_count:
                print(f"  [{status}] items collected: {item_count}")
                last_count = item_count
            elif status != "RUNNING":
                print(f"  [{status}]")
            if status in TERMINAL_STATUSES:
                break
        else:
            print(
                f"  Polling deadline ({max_run_secs + 60}s) hit; last status={status}. "
                "Aborting run to stop billing.",
                file=sys.stderr,
            )
            _abort_run(token, run_id)
    except KeyboardInterrupt:
        print("\n  Interrupted — aborting run to stop billing.", file=sys.stderr)
        _abort_run(token, run_id)
        raise

    items = _fetch_dataset_items(token, dataset_id)
    if status != "SUCCEEDED":
        print(
            f"WARNING: run ended in status={status}; recovered {len(items)} items.",
            file=sys.stderr,
        )
    return items


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--query", help="Free-text keyword to search the Ad Library.")
    group.add_argument("--page-url", help="A Facebook page URL (e.g. facebook.com/shopify).")
    group.add_argument("--start-url", help="A full Ad Library URL to pass through unchanged.")

    parser.add_argument("--out", default="raw.json", help="Output JSON path.")
    parser.add_argument("--country", default="US", help="Two-letter country code (default: US).")
    parser.add_argument(
        "--active-status",
        default="all",
        choices=["all", "active", "inactive"],
        help="Filter by ad status.",
    )
    parser.add_argument("--count", type=int, default=None, help="Cap total ads fetched.")
    parser.add_argument(
        "--max-run-secs", type=int, default=DEFAULT_MAX_RUN_SECS,
        help="Max Apify run duration in seconds.",
    )
    parser.add_argument(
        "--token",
        default=os.getenv("APIFY_API_TOKEN"),
        help="Apify API token (defaults to APIFY_API_TOKEN env var).",
    )
    args = parser.parse_args()

    if not args.token:
        parser.error("No Apify token. Set APIFY_API_TOKEN env var or pass --token.")

    if args.query:
        start_url = _ads_library_url(args.query, args.country, args.active_status)
    elif args.page_url:
        start_url = _page_ads_url(args.page_url, args.country, args.active_status)
    else:
        start_url = args.start_url

    print(f"Fetching: {start_url}")
    if args.count:
        print(f"Count cap: {args.count}")
    print(f"Timeout: {args.max_run_secs}s\n")

    try:
        items = fetch(
            start_url=start_url,
            token=args.token,
            count=args.count,
            active_status=args.active_status,
            max_run_secs=args.max_run_secs,
        )
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    Path(args.out).write_text(json.dumps(items, indent=2, default=str))
    print(f"Saved {len(items)} ads to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
