#!/usr/bin/env python3
"""Flatten the Apify Facebook Ads Library output to a tabular CSV.

One row per ad. Rich nested fields are hoisted to flat columns; creative
collections (images, videos, cards) are preserved as counts.

Usage:
    python normalize.py raw.json --out normalized.csv
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


def _ts(unix: int | None) -> str | None:
    if not unix:
        return None
    try:
        return datetime.fromtimestamp(int(unix), tz=timezone.utc).isoformat()
    except (ValueError, OSError):
        return None


def _body_text(snapshot: dict) -> str:
    body = snapshot.get("body")
    if isinstance(body, dict):
        return body.get("text") or ""
    if isinstance(body, str):
        return body
    return ""


def _resolve_display_format(item: dict, snap: dict) -> str | None:
    """Infer a usable display_format when Meta's own field is missing.

    Meta leaves `displayFormat` null on two distinct kinds of records:
      * Dynamic catalog templates — body contains feed placeholders like
        `{{product.brand}}` and no static creative is attached. Render-time DCO.
      * Gated records — `gatedType` is LOGGED_OUT (or TAKEN_DOWN / ACCOUNT_DISABLED
        on pages that have since been removed). Meta hides the creative for
        unauthenticated viewers, so the scrape sees metadata only.
    """
    fmt = snap.get("displayFormat")
    if fmt:
        return fmt
    body = _body_text(snap)
    if "{{" in body and "}}" in body:
        return "DCO"
    gated = item.get("gatedType")
    if gated and gated != "ELIGIBLE":
        return "GATED"
    return None


def normalize_one(item: dict) -> dict:
    snap = item.get("snapshot") or {}
    start = item.get("startDate")
    end = item.get("endDate")
    days_active: int | None = None
    if start and end:
        try:
            days_active = max(0, (int(end) - int(start)) // 86400)
        except (ValueError, TypeError):
            days_active = None

    return {
        "ad_id": item.get("adArchiveID") or item.get("adArchiveId"),
        "page_id": item.get("pageId"),
        "page_name": item.get("pageName"),
        "is_active": bool(item.get("isActive")),
        "start_date": _ts(start),
        "end_date": _ts(end),
        "days_active": days_active,
        "variant_count": item.get("collationCount") or 1,
        "platforms": "|".join(item.get("publisherPlatform") or []),
        "platform_count": len(item.get("publisherPlatform") or []),
        "display_format": _resolve_display_format(item, snap),
        "cta_type": snap.get("ctaType"),
        "cta_text": snap.get("ctaText"),
        "body_text": _body_text(snap),
        "caption": snap.get("caption"),
        "link_url": snap.get("linkUrl"),
        "link_description": snap.get("linkDescription"),
        "ai_generated_media": bool(item.get("containsDigitalCreatedMedia")),
        "sensitive_content": bool(item.get("containsSensitiveContent")),
        "page_categories": "|".join(snap.get("pageCategories") or []),
        "image_count": len(snap.get("images") or []),
        "video_count": len(snap.get("videos") or []),
        "card_count": len(snap.get("cards") or []),
        "countries_targeted": "|".join(item.get("targetedOrReachedCountries") or []),
        "gated_type": item.get("gatedType"),
        "hide_data_status": item.get("hideDataStatus"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("raw_json", help="Raw JSON from fetch.py")
    parser.add_argument("--out", default="normalized.csv", help="Output CSV path")
    args = parser.parse_args()

    items = json.loads(Path(args.raw_json).read_text())
    if not isinstance(items, list):
        print(f"Expected a JSON array; got {type(items).__name__}", file=sys.stderr)
        return 1

    rows = [normalize_one(it) for it in items]
    df = pd.DataFrame(rows)
    df.to_csv(args.out, index=False)
    print(f"Normalized {len(df)} ads → {args.out}")
    print(f"Columns: {list(df.columns)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
