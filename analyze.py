#!/usr/bin/env python3
"""Print summary statistics for a normalized ad dataset.

Usage:
    python analyze.py normalized.csv
    python analyze.py normalized.csv --out summary.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd


def summarize(df: pd.DataFrame) -> dict:
    df = df.copy()
    df["start_date"] = pd.to_datetime(df["start_date"], errors="coerce", utc=True)
    df["end_date"] = pd.to_datetime(df["end_date"], errors="coerce", utc=True)

    # Flatten pipe-joined platform strings to a long series
    platform_counts: dict[str, int] = {}
    for row in df["platforms"].fillna(""):
        for p in str(row).split("|"):
            if p:
                platform_counts[p] = platform_counts.get(p, 0) + 1

    format_counts = df["display_format"].fillna("UNKNOWN").value_counts().to_dict()
    cta_counts = df["cta_type"].fillna("NONE").value_counts().head(10).to_dict()

    days_active_series = df["days_active"].dropna()

    return {
        "ad_count": int(len(df)),
        "unique_pages": int(df["page_id"].nunique()),
        "active_count": int(df["is_active"].sum()),
        "inactive_count": int((~df["is_active"]).sum()),
        "date_range": {
            "earliest": df["start_date"].min().isoformat() if df["start_date"].notna().any() else None,
            "latest": df["start_date"].max().isoformat() if df["start_date"].notna().any() else None,
        },
        "platform_counts": dict(
            sorted(platform_counts.items(), key=lambda kv: -kv[1])
        ),
        "display_format_counts": format_counts,
        "cta_top_10": cta_counts,
        "ai_generated_media": {
            "count": int(df["ai_generated_media"].sum()),
            "ratio": float(df["ai_generated_media"].mean()),
        },
        "variant_density": {
            "mean": float(df["variant_count"].mean()),
            "max": int(df["variant_count"].max()),
            "ads_with_variants": int((df["variant_count"] > 1).sum()),
        },
        "days_active": {
            "mean": float(days_active_series.mean()) if not days_active_series.empty else None,
            "median": float(days_active_series.median()) if not days_active_series.empty else None,
            "max": int(days_active_series.max()) if not days_active_series.empty else None,
        },
    }


def _print_human(s: dict) -> None:
    print(f"\n=== Ad Library Summary ===")
    print(f"Total ads:            {s['ad_count']:,}")
    print(f"Unique advertisers:   {s['unique_pages']}")
    print(f"Active / inactive:    {s['active_count']} / {s['inactive_count']}")
    dr = s["date_range"]
    if dr["earliest"]:
        print(f"Date range:           {dr['earliest'][:10]} → {dr['latest'][:10]}")
    aim = s["ai_generated_media"]
    print(f"AI-generated media:   {aim['count']} ({aim['ratio']*100:.1f}%)")
    vd = s["variant_density"]
    print(f"Variant density:      mean {vd['mean']:.2f}, max {vd['max']}, "
          f"{vd['ads_with_variants']} multi-variant ads")
    da = s["days_active"]
    if da["mean"] is not None:
        print(f"Days active:          mean {da['mean']:.1f}, median {da['median']:.1f}, "
              f"max {da['max']}")

    print("\nPlatforms:")
    for k, v in s["platform_counts"].items():
        print(f"  {k:<20} {v}")
    print("\nDisplay formats:")
    for k, v in s["display_format_counts"].items():
        print(f"  {k:<20} {v}")
    print("\nTop CTAs:")
    for k, v in s["cta_top_10"].items():
        print(f"  {k:<20} {v}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv", help="Normalized CSV from normalize.py")
    parser.add_argument("--out", help="Optional JSON output path for the summary")
    args = parser.parse_args()

    df = pd.read_csv(args.csv)
    if df.empty:
        print("Empty dataset.", file=sys.stderr)
        return 1

    s = summarize(df)
    _print_human(s)

    if args.out:
        Path(args.out).write_text(json.dumps(s, indent=2, default=str))
        print(f"\nSummary JSON → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
