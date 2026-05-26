#!/usr/bin/env python3
"""Generate Plotly dashboards from a normalized ad dataset.

Produces 4 charts (HTML + PNG):
  1. Ad launch volume over time (line/area, split active vs inactive)
  2. Platform reach — how many ads run on each Meta platform
  3. Display format mix (donut)
  4. CTA type distribution (horizontal bar)

Usage:
    python viz.py normalized.csv --out docs/images/
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


def _export(fig: go.Figure, out_dir: Path, stem: str, formats: list[str],
            width: int = 1200, height: int = 600) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    if "html" in formats:
        fig.write_html(str(out_dir / f"{stem}.html"))
    if "png" in formats:
        fig.write_image(str(out_dir / f"{stem}.png"), width=width, height=height, scale=2)


def chart_timeline(df: pd.DataFrame) -> go.Figure:
    df = df.copy()
    df["start_date"] = pd.to_datetime(df["start_date"], errors="coerce", utc=True)
    df = df.dropna(subset=["start_date"])
    df["year_month"] = df["start_date"].dt.tz_localize(None).dt.to_period("M").dt.to_timestamp()

    grouped = df.groupby(["year_month", "is_active"]).size().unstack(fill_value=0)
    grouped.columns = ["Inactive", "Active"] if list(grouped.columns) == [False, True] else grouped.columns
    if "Active" not in grouped.columns:
        grouped["Active"] = 0
    if "Inactive" not in grouped.columns:
        grouped["Inactive"] = 0

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=grouped.index, y=grouped["Active"], name="Active now",
        marker_color="#2ca02c",
        hovertemplate="<b>%{x|%b %Y}</b><br>Active: %{y}<extra></extra>",
    ))
    fig.add_trace(go.Bar(
        x=grouped.index, y=grouped["Inactive"], name="No longer active",
        marker_color="#a0a0a0",
        hovertemplate="<b>%{x|%b %Y}</b><br>Inactive: %{y}<extra></extra>",
    ))
    fig.update_layout(
        barmode="stack",
        title="Ad launches by month — active vs. no longer active",
        xaxis_title="Month ad started running",
        yaxis_title="Ad count",
        template="plotly_white",
        height=520,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def chart_platforms(df: pd.DataFrame) -> go.Figure:
    counts: dict[str, int] = {}
    for row in df["platforms"].fillna(""):
        for p in str(row).split("|"):
            if p:
                counts[p] = counts.get(p, 0) + 1
    s = pd.Series(counts).sort_values()
    fig = go.Figure(go.Bar(
        x=s.values, y=s.index, orientation="h",
        marker=dict(color=s.values, colorscale="Blues", showscale=False),
        hovertemplate="<b>%{y}</b><br>Ads: %{x}<extra></extra>",
    ))
    fig.update_layout(
        title="Ads running on each Meta platform",
        xaxis_title="Number of ads",
        yaxis_title="",
        template="plotly_white",
        height=max(360, 50 * len(s) + 120),
    )
    return fig


def chart_format_mix(df: pd.DataFrame) -> go.Figure:
    s = df["display_format"].fillna("UNKNOWN").value_counts()
    fig = go.Figure(go.Pie(
        labels=s.index, values=s.values, hole=0.55,
        marker=dict(colors=["#636EFA", "#EF553B", "#00CC96", "#AB63FA",
                            "#FFA15A", "#19D3F3", "#FF6692", "#B6E880"]),
        hovertemplate="<b>%{label}</b><br>%{value} ads (%{percent})<extra></extra>",
    ))
    total = int(s.sum())
    fig.update_layout(
        title="Creative format mix",
        template="plotly_white",
        height=520,
        annotations=[dict(text=f"{total}<br>ads", showarrow=False, font=dict(size=22))],
    )
    return fig


def chart_cta_types(df: pd.DataFrame) -> go.Figure:
    s = df["cta_type"].fillna("NONE").value_counts().head(12).sort_values()
    fig = go.Figure(go.Bar(
        x=s.values, y=s.index, orientation="h",
        marker=dict(color=s.values, colorscale="Viridis", showscale=False),
        hovertemplate="<b>%{y}</b><br>Ads: %{x}<extra></extra>",
    ))
    fig.update_layout(
        title="Top call-to-action button types",
        xaxis_title="Number of ads",
        yaxis_title="",
        template="plotly_white",
        height=max(380, 28 * len(s) + 120),
    )
    return fig


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv", help="Normalized CSV from normalize.py")
    parser.add_argument("--out", default="charts", help="Output directory")
    parser.add_argument(
        "--formats", default="html,png",
        help="Comma-separated list of formats to export (html, png).",
    )
    args = parser.parse_args()

    df = pd.read_csv(args.csv)
    if df.empty:
        print("Empty dataset.", file=sys.stderr)
        return 1

    out_dir = Path(args.out)
    formats = [f.strip() for f in args.formats.split(",") if f.strip()]

    _export(chart_timeline(df), out_dir, "timeline", formats, width=1400, height=600)
    _export(chart_platforms(df), out_dir, "platforms", formats, width=1200, height=500)
    _export(chart_format_mix(df), out_dir, "format_mix", formats, width=900, height=620)
    _export(chart_cta_types(df), out_dir, "cta_types", formats, width=1100, height=560)

    print(f"Charts written to {out_dir}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
