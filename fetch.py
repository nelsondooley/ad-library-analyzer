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
from pathlib import Path

import requests

APIFY_ACTOR = "apify~facebook-ads-scraper"
DEFAULT_MAX_RUN_SECS = 600  # 10 min; actor bills per-event, not per-time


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
    """Translate a Facebook page URL into an Ad Library URL for that page."""
    from urllib.parse import urlencode, urlparse
    slug = urlparse(page_url).path.strip("/").split("/")[0]
    params = {
        "active_status": active_status,
        "ad_type": "all",
        "country": country,
        "view_all_page_id": slug,  # Apify handles slug lookup
    }
    return f"https://www.facebook.com/ads/library/?{urlencode(params)}"


def fetch(
    start_url: str,
    token: str,
    count: int | None = None,
    max_run_secs: int = DEFAULT_MAX_RUN_SECS,
    memory_mb: int = 256,
) -> list[dict]:
    payload: dict = {"startUrls": [{"url": start_url}]}
    if count is not None:
        payload["count"] = count

    endpoint = f"https://api.apify.com/v2/acts/{APIFY_ACTOR}/run-sync-get-dataset-items"
    r = requests.post(
        endpoint,
        params={"token": token, "timeout": max_run_secs, "memory": memory_mb},
        json=payload,
        timeout=max_run_secs + 30,
    )

    if r.status_code not in (200, 201):
        # Try to recover partial data even on timeout
        try:
            err = r.json().get("error", {})
        except Exception:
            err = {"message": r.text[:500]}
        raise RuntimeError(f"Apify call failed ({r.status_code}): {err}")

    return r.json()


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
