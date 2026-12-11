#!/usr/bin/env python3
"""Interactive Plotly dashboards for the My Farm Advisor EDA outputs.

This is the opt-in, interactive companion to the static EDA subskills. It does
not replace them: the existing PNG/PDF artifacts stay exactly as they are, and
this generator adds self-contained interactive HTML pages built with Plotly.

It renders three views from data the pipeline has already written:

  * field-eda        Assignment 2 field EDA (boundaries, CDL, weather) plus a
                     Plotly centroid map of the same fields (Assignment 1 data).
  * field-season     Assignment 3 single field-year NDVI + weather dashboard.
  * phenology        Assignment 3 NDVI phenology comparison across field-years.

Inputs (read from the canonical runtime tree, never downloaded here):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-eda/output/<run-name>/
  field_metrics.csv, analysis_boundary_correlation.csv,
  analysis_cdl_transitions.csv, analysis_weather_crop_link.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/
  field_phenology_metrics.csv, seasonal_series.csv, analysis_crop_comparison.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/
  boundary/field_boundaries.geojson
  fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif
  fields/<field>/weather/daily_weather.csv
  fields/<field>/derived/tables/ndvi_year_crop_join.csv
  fields/<field>/derived/summaries/ndvi_yearly_summary.json

Outputs (one run under the EDA tree):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/plotly-interactive-dashboard/output/<run-name>/
  interactive_field_eda.html      Assignment 2 comparison + Assignment 1 map
  interactive_field_season.html   Assignment 3 field-season dashboard
  interactive_phenology.html      Assignment 3 NDVI phenology comparison
  index.html                      landing page linking the three views
  manifest.json                   params, hashed inputs, artifacts, caveats

Each HTML page inlines the Plotly.js bundle, so the pages are self-contained and
can be served privately without a CDN. Pass --share-dir to also copy the pages
into a dashboard-share folder (for example the grower dashboard hub).

Usage:
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
  python generate_interactive_dashboard.py --run-name assignment-3 \
      --grower il-grower --field il-1 --year 2023
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

# --data-root must be applied before runtime-path helpers read the environment
# at import time (paths.py resolves DATA_ROOT once, at module import).
_PRE = argparse.ArgumentParser(add_help=False)
_PRE.add_argument("--data-root", default=None)
_PRE_ARGS, _ = _PRE.parse_known_args()
if _PRE_ARGS.data_root:
    os.environ["DATA_PIPELINE_DATA_ROOT"] = str(
        Path(_PRE_ARGS.data_root).expanduser().resolve(strict=False)
    )

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import plotly.io as pio  # noqa: E402
from plotly.subplots import make_subplots  # noqa: E402

_SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS))
sys.path.insert(0, str(_SCRIPTS / "lib"))

from paths import (  # noqa: E402
    DATA_ROOT,
    GROWERS_ROOT,
    farm_boundary_path,
    field_satellite_dir,
    field_summaries_dir,
    field_tables_dir,
    field_weather_path,
)
from ndvi_season import (  # noqa: E402
    GDD_BASE_C,
    GROWING_SEASON_END_DOY,
    GROWING_SEASON_START_DOY,
    SEASON_END_DOY,
    SEASON_START_DOY,
    SENSORS,
    SENSOR_COLORS,
    SENSOR_LABELS,
    align_ndvi_weather,
    coverage_checks,
    day_of_year,
    derive_phenology,
    detect_events,
    field_crop_map,
    gdd_daily,
    read_daily_weather,
    read_ndvi_mean,
    scene_dates,
)

GROWER_COLORS = ["#1F4E79", "#2E8B57", "#B07A1E", "#7A4E9E", "#B5484A"]
CROP_COLORS = {
    "Corn": "#E8B33A",
    "Soybeans": "#4E9F3D",
    "Winter Wheat": "#D8B26A",
    "Alfalfa": "#8E6BBE",
    "Grass/Pasture": "#A3C585",
    "Other": "#9E9E9E",
    "Unknown": "#C9C9C9",
}

ARTIFACTS: list[dict[str, str]] = [
    {"file": "interactive_field_eda.html", "kind": "page",
     "story": "Assignment 2 field EDA as interactive Plotly figures, plus a Plotly centroid map of the same fields (Assignment 1 data)."},
    {"file": "interactive_field_season.html", "kind": "page",
     "story": "Assignment 3 single field-year NDVI + weather dashboard as one shared-axis Plotly figure."},
    {"file": "interactive_phenology.html", "kind": "page",
     "story": "Assignment 3 NDVI phenology comparison across field-years as interactive Plotly figures."},
    {"file": "index.html", "kind": "page",
     "story": "Landing page linking the three interactive views."},
]

CAVEATS = [
    "These pages are an interactive companion to the static EDA outputs; they do not replace the PNG/PDF artifacts.",
    "Each page inlines the Plotly.js bundle so it works offline; that makes each file several megabytes.",
    "The field-EDA and phenology views read the CSVs the static generators already wrote; run those first.",
    "The field-season view re-derives the same metrics as the static dashboard from the shared NDVI/weather helpers.",
    "The Plotly centroid map is a schematic scatter of field centroids, not a tiled basemap; use the Leaflet grower maps for imagery.",
    "NDVI is a greenness index, not a biophysical crop variable; sparse, cloud-screened scenes make season dates uncertain.",
    "Crop labels outside the CDL window are reported as Unknown.",
]

def _plotly_bundle() -> str:
    """The raw plotly.js source, inlined once per page."""
    import plotly.offline as po

    return po.get_plotlyjs()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rel(path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        return str(path.resolve().relative_to(DATA_ROOT.resolve()))
    except ValueError:
        return str(path)


def _fig_div(fig: go.Figure, div_id: str) -> str:
    return pio.to_html(
        fig, full_html=False, include_plotlyjs=False, div_id=div_id,
        config={"displaylogo": False, "responsive": True},
    )


def _page(title: str, lede: str, blocks: list[str], footer: str) -> str:
    """Wrap rendered figure blocks in a self-contained HTML page."""
    body = "\n".join(blocks)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{ --bg:#0f1410; --panel:#161d17; --line:#26332a; --text:#e8efe9; --muted:#9db3a3; --accent:#7bc96f; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:36px 20px 64px; background:radial-gradient(1200px 600px at 20% -10%, #1c2a1e 0%, var(--bg) 55%);
    color:var(--text); font:15px/1.55 ui-sans-serif,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }}
  .wrap {{ max-width:1180px; margin:0 auto; }}
  header {{ margin-bottom:26px; }}
  .kicker {{ display:inline-block; font-size:12px; letter-spacing:.14em; text-transform:uppercase; color:var(--accent);
    border:1px solid var(--line); border-radius:999px; padding:5px 12px; margin-bottom:14px; }}
  h1 {{ font-size:28px; margin:0 0 8px; letter-spacing:-.02em; }}
  p.lede {{ color:var(--muted); margin:0; max-width:78ch; }}
  .panel {{ background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:16px 18px; margin:18px 0; }}
  .panel h2 {{ font-size:15px; margin:0 0 4px; }}
  .panel .note {{ color:var(--muted); font-size:13px; margin:0 0 10px; }}
  .plotly-graph-div {{ width:100% !important; }}
  footer {{ margin-top:36px; padding-top:16px; border-top:1px solid var(--line); color:var(--muted); font-size:13px; }}
  a {{ color:var(--accent); }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; }}
</style>
<script>{_plotly_bundle()}</script>
</head>
<body>
<div class="wrap">
  <header>
    <span class="kicker">Interactive · Plotly</span>
    <h1>{title}</h1>
    <p class="lede">{lede}</p>
  </header>
  {body}
  <footer>{footer}</footer>
</div>
</body>
</html>
"""


def _panel(title: str, note: str, fig: go.Figure, div_id: str) -> str:
    return (
        f'<section class="panel"><h2>{title}</h2>'
        f'<p class="note">{note}</p>{_fig_div(fig, div_id)}</section>'
    )


# --------------------------------------------------------------------------- #
# Assignment 3 — field-season data (mirrors the static dashboard)
# --------------------------------------------------------------------------- #


def _find_farm(grower: str, field_id: str, farm_hint: str | None):
    import geopandas as gpd

    def _read(grower_slug: str, farm_slug: str):
        boundary = farm_boundary_path(grower_slug, farm_slug)
        if not boundary.exists():
            return None, None
        frame = gpd.read_file(boundary)
        match = frame[frame["field_id"].astype(str) == str(field_id)]
        return boundary, match

    if farm_hint:
        boundary, match = _read(grower, farm_hint)
        if boundary is None:
            raise SystemExit(f"farm boundary not found: {grower}/{farm_hint}")
        if match.empty:
            raise SystemExit(f"field {field_id} not in {grower}/{farm_hint}")
        return farm_hint, boundary, match.iloc[0]

    farms_root = GROWERS_ROOT / grower / "farms"
    if not farms_root.is_dir():
        raise SystemExit(f"grower not found or has no farms: {grower}")
    for farm_dir in sorted(path for path in farms_root.iterdir() if path.is_dir()):
        boundary, match = _read(grower, farm_dir.name)
        if boundary is None:
            continue
        if not match.empty:
            return farm_dir.name, boundary, match.iloc[0]
    raise SystemExit(f"field {field_id} not found under grower {grower}")


def _load_field_season(grower: str, field_id: str, year: int, farm_hint: str | None):
    farm_slug, boundary, field_row = _find_farm(grower, field_id, farm_hint)
    field_id = str(field_id)

    satellite_dir = field_satellite_dir(grower, farm_slug, field_id)
    if not satellite_dir.is_dir():
        raise SystemExit(f"no satellite directory for {grower}/{farm_slug}/{field_id}")

    obs_rows: list[dict] = []
    for sensor in SENSORS:
        for date, tif in scene_dates(satellite_dir, sensor, year):
            mean = read_ndvi_mean(tif)
            if mean is None or not np.isfinite(mean):
                continue
            obs_rows.append({
                "date": pd.Timestamp(date),
                "doy": date.timetuple().tm_yday,
                "sensor": sensor,
                "ndvi": round(mean, 4),
            })
    if not obs_rows:
        raise SystemExit(f"no NDVI scenes for {grower}/{farm_slug}/{field_id} in {year}")
    ndvi = pd.DataFrame(obs_rows).sort_values(["date", "sensor"]).reset_index(drop=True)

    pooled = sorted(zip(ndvi["date"].dt.date, ndvi["ndvi"]))
    metrics = derive_phenology([d for d, _ in pooled], [v for _, v in pooled]) or {}

    weather_path = field_weather_path(grower, farm_slug, field_id)
    if not weather_path.exists():
        raise SystemExit(f"no weather for {grower}/{farm_slug}/{field_id}")
    weather = read_daily_weather(weather_path)
    weather = weather[weather["date"].dt.year == year].copy()
    if weather.empty:
        raise SystemExit(f"no weather rows for {field_id} in {year}")
    weather["gdd"] = gdd_daily(weather, GDD_BASE_C)
    weather["gdd_cum"] = weather["gdd"].cumsum()
    weather["precip_cum"] = weather["PRECTOTCORR"].cumsum()
    gdd_lookup = dict(zip(weather["date"].dt.date, weather["gdd_cum"]))

    weather_doy = day_of_year(weather["date"])
    season = weather[(weather_doy >= SEASON_START_DOY) & (weather_doy <= SEASON_END_DOY)]
    weather_summary = {
        "season_precip_mm": round(float(season["PRECTOTCORR"].sum()), 1),
        "annual_precip_mm": round(float(weather["PRECTOTCORR"].sum()), 1),
        "season_gdd": round(float(season["gdd"].sum())),
        "annual_gdd": round(float(weather["gdd"].sum())),
    }

    summary_dir = field_summaries_dir(grower, farm_slug, field_id)
    table_dir = field_tables_dir(grower, farm_slug, field_id)
    crop = field_crop_map(field_id, summary_dir, table_dir).get(year, "Unknown")

    county = str(field_row.get("county_name") or field_row.get("county") or "?")
    state = str(field_row.get("state") or "?")
    area_ha = field_row.get("area_ha_est") or field_row.get("area_ha")

    coverage = coverage_checks(weather, ndvi, year)
    events = detect_events(weather, ndvi, year)
    aligned = align_ndvi_weather(weather, ndvi)

    info = {
        "grower": grower,
        "farm": farm_slug,
        "field_id": field_id,
        "year": year,
        "crop": crop,
        "county_state": f"{county}, {state}",
        "area_ha": round(float(area_ha), 1) if area_ha is not None and np.isfinite(float(area_ha)) else None,
        "scenes": int(len(ndvi)),
        "sensor_counts": {s: int((ndvi["sensor"] == s).sum()) for s in SENSORS},
        "coverage": coverage,
        "weather": weather_summary,
        "events": events,
    }
    return {
        "ndvi": ndvi,
        "weather": weather,
        "gdd_lookup": gdd_lookup,
        "metrics": metrics,
        "info": info,
        "aligned": aligned,
        "boundary": boundary,
        "weather_path": weather_path,
    }


def _doy_date(year: int, doy: int | None) -> dt.date | None:
    if not doy:
        return None
    return dt.date(year, 1, 1) + dt.timedelta(days=int(doy) - 1)


def _fig_field_season(data: dict) -> go.Figure:
    ndvi = data["ndvi"]
    weather = data["weather"]
    metrics = data["metrics"]
    info = data["info"]
    events = info["events"]
    coverage = info["coverage"]
    year = info["year"]

    fig = make_subplots(
        rows=4, cols=1, shared_xaxes=True, vertical_spacing=0.05,
        specs=[[{}], [{"secondary_y": True}], [{}], [{}]],
        subplot_titles=(
            "01 · NDVI greenness",
            "02 · Precipitation",
            "03 · Temperature and extremes",
            "04 · Cumulative GDD",
        ),
    )

    # ---- 01 NDVI ----
    for sensor in SENSORS:
        sub = ndvi[ndvi["sensor"] == sensor]
        if sub.empty:
            continue
        fig.add_trace(go.Scatter(
            x=sub["date"], y=sub["ndvi"], mode="markers",
            name=SENSOR_LABELS[sensor], legendgroup="ndvi",
            marker=dict(size=9, color=SENSOR_COLORS[sensor],
                        line=dict(width=0.5, color="white")),
            hovertemplate="%{x|%b %d}<br>NDVI %{y:.3f}<extra>" + SENSOR_LABELS[sensor] + "</extra>",
        ), row=1, col=1)
    pooled = ndvi.sort_values("date")
    fig.add_trace(go.Scatter(
        x=pooled["date"], y=pooled["ndvi"], mode="lines",
        name="Pooled", legendgroup="ndvi", line=dict(color="#888", width=1),
        hoverinfo="skip",
    ), row=1, col=1)

    gaps = coverage.get("ndvi_gaps", [])
    if gaps:
        gap = gaps[0]
        fig.add_vrect(
            x0=dt.date.fromisoformat(gap["start"]), x1=dt.date.fromisoformat(gap["end"]),
            fillcolor="#c9c9c9", opacity=0.30, line_width=0, row=1, col=1,
            annotation_text=f"{gap['days']}-day NDVI gap",
            annotation_position="top left", annotation_font_size=10,
        )

    peak_date = _doy_date(year, metrics.get("peak_doy"))
    if peak_date and metrics.get("peak_ndvi") is not None:
        fig.add_trace(go.Scatter(
            x=[peak_date], y=[metrics["peak_ndvi"]], mode="markers",
            name="Peak", marker=dict(symbol="star", size=14, color="#B5484A"),
            hovertemplate="peak %{y:.3f}<br>%{x|%b %d}<extra></extra>",
        ), row=1, col=1)
    for key, label in (("sos_doy", "SOS"), ("eos_doy", "EOS")):
        d = _doy_date(year, metrics.get(key))
        if d:
            fig.add_vline(x=d, line=dict(color="#777", width=1, dash="dash"),
                          row=1, col=1)
            fig.add_annotation(x=d, y=1.0, xref="x", yref="y domain",
                               text=label, showarrow=False, yshift=6,
                               font=dict(size=10, color="#555"))

    for e in events.get("dip", []):
        d = dt.date.fromisoformat(e["date"])
        fig.add_annotation(x=d, y=e["value"], text=e["caption"], row=1, col=1,
                           showarrow=True, arrowhead=0, yshift=-18, font=dict(size=10))
    for e in sorted(events.get("rise", []), key=lambda e: -e["value"])[:1]:
        d = dt.date.fromisoformat(e["date"])
        fig.add_annotation(x=d, y=e["value"], text=e["caption"], row=1, col=1,
                           showarrow=True, arrowhead=0, yshift=18, font=dict(size=10, color="#2E7D32"))
    fig.update_yaxes(title_text="Mean NDVI", range=[0, 1], row=1, col=1)

    # ---- 02 precipitation ----
    fig.add_trace(go.Bar(
        x=weather["date"], y=weather["PRECTOTCORR"], name="Daily precip",
        marker_color="#4A90D9", opacity=0.65,
        hovertemplate="%{x|%b %d}<br>%{y:.1f} mm<extra>Daily precip</extra>",
    ), row=2, col=1)
    fig.add_trace(go.Scatter(
        x=weather["date"], y=weather["precip_cum"], name="Cumulative",
        line=dict(color="#1F4E79", width=1.6),
        hovertemplate="%{x|%b %d}<br>%{y:.0f} mm<extra>Cumulative</extra>",
    ), row=2, col=1, secondary_y=True)
    for e in sorted(events.get("rain", []), key=lambda e: -e["value"])[:2]:
        d = dt.date.fromisoformat(e["date"])
        fig.add_annotation(x=d, y=e["value"], text=e["caption"], row=2, col=1,
                           showarrow=True, arrowhead=0, yshift=-16, font=dict(size=10, color="#1F4E79"))
    fig.update_yaxes(title_text="Daily (mm)", row=2, col=1)
    fig.update_yaxes(title_text="Cumulative (mm)", showgrid=False, row=2, col=1, secondary_y=True)

    # ---- 03 temperature ----
    fig.add_trace(go.Scatter(
        x=weather["date"], y=weather["T2M_MIN"], name="min",
        line=dict(color="#E8B33A", width=0), hoverinfo="skip", showlegend=False,
    ), row=3, col=1)
    fig.add_trace(go.Scatter(
        x=weather["date"], y=weather["T2M_MAX"], name="min–max range",
        line=dict(color="#E8B33A", width=0), fill="tonexty",
        fillcolor="rgba(232,179,58,0.30)",
        hovertemplate="%{x|%b %d}<br>max %{y:.0f} °C<extra></extra>",
    ), row=3, col=1)
    fig.add_trace(go.Scatter(
        x=weather["date"], y=weather["T2M"], name="mean (T2M)",
        line=dict(color="#B5484A", width=1.4),
        hovertemplate="%{x|%b %d}<br>mean %{y:.1f} °C<extra></extra>",
    ), row=3, col=1)
    fig.add_hline(y=0.0, line=dict(color="#777", width=0.8, dash="dot"), row=3, col=1)
    for e in sorted(events.get("hot", []), key=lambda e: -e["value"])[:1]:
        d = dt.date.fromisoformat(e["date"])
        fig.add_annotation(x=d, y=e["value"], text=e["caption"], row=3, col=1,
                           showarrow=True, arrowhead=0, yshift=-16, font=dict(size=10, color="#B5484A"))
    for e in events.get("cool", [])[:1]:
        d = dt.date.fromisoformat(e["date"])
        fig.add_annotation(x=d, y=e["value"], text=e["caption"], row=3, col=1,
                           showarrow=True, arrowhead=0, yshift=16, font=dict(size=10, color="#1F4E79"))
    fig.update_yaxes(title_text="Temperature (°C)", row=3, col=1)

    # ---- 04 cumulative GDD ----
    fig.add_trace(go.Scatter(
        x=weather["date"], y=weather["gdd_cum"], name="Cumulative GDD",
        line=dict(color="#B07A1E", width=1.8),
        hovertemplate="%{x|%b %d}<br>%{y:.0f} °C·d<extra></extra>",
    ), row=4, col=1)
    scene_dates = sorted(ndvi["date"].unique())
    fig.add_trace(go.Scatter(
        x=scene_dates, y=[0] * len(scene_dates), mode="markers", name="NDVI scene",
        marker=dict(symbol="triangle-down", size=9, color="#2E7D32"),
        hovertemplate="scene %{x|%b %d}<extra></extra>",
    ), row=4, col=1)
    fig.update_yaxes(title_text="Cumulative GDD (°C·d)", row=4, col=1)

    start = dt.date(year, 1, 1) + dt.timedelta(days=GROWING_SEASON_START_DOY - 1)
    end = dt.date(year, 1, 1) + dt.timedelta(days=GROWING_SEASON_END_DOY - 1)
    fig.update_xaxes(range=[start, end], row=4, col=1,
                     title_text=f"Growing season {year} (Mar 1 – Nov 30)")

    fig.update_layout(
        height=980, template="plotly_white", hovermode="x unified",
        margin=dict(l=70, r=70, t=60, b=50),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        title=dict(
            text=(f"{info['field_id']} / {info['farm']} — {year} season "
                  f"({info['county_state']})"),
            x=0.0, xanchor="left", font=dict(size=16),
        ),
    )
    return fig


# --------------------------------------------------------------------------- #
# Assignment 2 — field EDA (reads the static generator's CSVs)
# --------------------------------------------------------------------------- #


def _read_csv(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    return pd.read_csv(path)


def _fig_eda_map(metrics: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for i, (grower, sub) in enumerate(metrics.groupby("grower_slug", sort=True)):
        fig.add_trace(go.Scattergeo(
            lon=sub["centroid_lon"], lat=sub["centroid_lat"], mode="markers",
            name=grower, marker=dict(size=11, color=GROWER_COLORS[i % len(GROWER_COLORS)],
                                     line=dict(width=0.5, color="white")),
            text=sub["field_id"],
            customdata=np.stack([sub["cdl_2023_dominant"], sub["area_ha"]], axis=-1),
            hovertemplate=("<b>%{text}</b><br>%{customdata[0]}<br>"
                           "%{customdata[1]:.0f} ha<extra>" + grower + "</extra>"),
        ))
    fig.update_geos(scope="usa", showland=True, landcolor="#eef2ee",
                    showcountries=True, countrycolor="#cccccc",
                    showsubunits=True, subunitcolor="#dddddd")
    fig.update_layout(height=520, template="plotly_white", margin=dict(l=10, r=10, t=10, b=10),
                      legend=dict(orientation="h", y=1.02, x=0))
    return fig


def _fig_eda_area_compactness(metrics: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for i, (grower, sub) in enumerate(metrics.groupby("grower_slug", sort=True)):
        fig.add_trace(go.Scatter(
            x=sub["area_ha"], y=sub["compactness"], mode="markers", name=grower,
            marker=dict(size=10, color=GROWER_COLORS[i % len(GROWER_COLORS)],
                        line=dict(width=0.5, color="white")),
            text=sub["field_id"],
            hovertemplate="<b>%{text}</b><br>%{x:.0f} ha<br>compactness %{y:.3f}<extra></extra>",
        ))
    fig.update_layout(height=440, template="plotly_white",
                      xaxis_title="Area (ha)", yaxis_title="Compactness (4πA/P²)",
                      legend=dict(orientation="h", y=1.02, x=0),
                      margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _fig_eda_weather_crop(link: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for crop, sub in link.groupby("crop", sort=True):
        fig.add_trace(go.Scatter(
            x=sub["seasonal_precip_mm"], y=sub["seasonal_gdd"], mode="markers",
            name=str(crop),
            marker=dict(size=10, color=CROP_COLORS.get(str(crop), "#9E9E9E"),
                        line=dict(width=0.5, color="white")),
            text=sub["field_id"] + " · " + sub["year"].astype(str),
            hovertemplate="<b>%{text}</b><br>%{x:.0f} mm<br>%{y:.0f} °C·d<extra></extra>",
        ))
    fig.update_layout(height=440, template="plotly_white",
                      xaxis_title="Seasonal precip (mm)", yaxis_title="Seasonal GDD (°C·d)",
                      legend=dict(orientation="h", y=1.02, x=0),
                      margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _fig_eda_transitions(transitions: pd.DataFrame) -> go.Figure:
    pooled = transitions[transitions["grower_slug"] == "all"]
    if pooled.empty:
        pooled = transitions
    pivot = pooled.pivot_table(index="from_crop", columns="to_crop",
                               values="count", aggfunc="sum").fillna(0)
    fig = go.Figure(go.Heatmap(
        z=pivot.values, x=list(pivot.columns), y=list(pivot.index),
        colorscale="YlGn", text=pivot.values.astype(int),
        texttemplate="%{text}", hovertemplate="%{y} → %{x}<br>%{z} transitions<extra></extra>",
    ))
    fig.update_layout(height=420, template="plotly_white",
                      xaxis_title="To crop", yaxis_title="From crop",
                      margin=dict(l=90, r=20, t=30, b=50))
    return fig


def _fig_eda_area_box(metrics: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for i, (grower, sub) in enumerate(metrics.groupby("grower_slug", sort=True)):
        fig.add_trace(go.Box(
            y=sub["area_ha"], name=grower, boxpoints="all", jitter=0.4, pointpos=0,
            marker=dict(size=7, color=GROWER_COLORS[i % len(GROWER_COLORS)]),
        ))
    fig.update_layout(height=420, template="plotly_white", showlegend=False,
                      yaxis_title="Area (ha)", margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _build_field_eda_page(eda_dir: Path) -> tuple[str, list[Path]]:
    metrics = _read_csv(eda_dir / "field_metrics.csv")
    if metrics is None or metrics.empty:
        raise SystemExit(f"field-eda metrics not found: {eda_dir / 'field_metrics.csv'}")
    link = _read_csv(eda_dir / "analysis_weather_crop_link.csv")
    transitions = _read_csv(eda_dir / "analysis_cdl_transitions.csv")

    blocks = [
        _panel("Field locations (Assignment 1 data)",
               "Plotly centroid scatter of the same fields the Leaflet grower maps show; "
               "colored by grower, hover for crop and area. Schematic, not a tiled basemap.",
               _fig_eda_map(metrics), "eda_map"),
        _panel("Boundary size by grower",
               "Field area distribution per grower; NE clusters tightly while IL/IA span wider.",
               _fig_eda_area_box(metrics), "eda_area_box"),
        _panel("Area vs compactness",
               "Pooled weak size–shape trend; compactness does not separate growers.",
               _fig_eda_area_compactness(metrics), "eda_scatter"),
    ]
    if link is not None and not link.empty:
        blocks.append(_panel(
            "Weather vs crop",
            "Seasonal water and heat by crop for the 2021–2023 CDL/weather overlap.",
            _fig_eda_weather_crop(link), "eda_weather"))
    if transitions is not None and not transitions.empty:
        blocks.append(_panel(
            "CDL year-over-year transitions",
            "Pooled crop-to-crop transition counts across the five-year CDL window.",
            _fig_eda_transitions(transitions), "eda_transitions"))

    html = _page(
        "Field EDA — interactive",
        "Assignment 2 field EDA (boundaries, CDL, weather) rendered with Plotly, plus a "
        "Plotly centroid map of the same fields (Assignment 1 data). The static PNG/PDF "
        "outputs remain the canonical artifacts.",
        blocks,
        "Interactive companion · reads <code>eda/field-eda/output/&lt;run&gt;/</code> · "
        "static figures stay in the field EDA subskill.",
    )
    return html, [eda_dir / "field_metrics.csv"]


# --------------------------------------------------------------------------- #
# Assignment 3 — NDVI phenology (reads the static generator's CSVs)
# --------------------------------------------------------------------------- #


def _fig_pheno_peak_vs_sos(metrics: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for crop, sub in metrics.groupby("crop", sort=True):
        fig.add_trace(go.Scatter(
            x=sub["sos_doy"], y=sub["peak_ndvi"], mode="markers", name=str(crop),
            marker=dict(size=11, color=CROP_COLORS.get(str(crop), "#9E9E9E"),
                        line=dict(width=0.5, color="white")),
            text=sub["field_id"] + " · " + sub["year"].astype(str),
            hovertemplate="<b>%{text}</b><br>SOS DOY %{x}<br>peak %{y:.3f}<extra></extra>",
        ))
    fig.update_layout(height=440, template="plotly_white",
                      xaxis_title="Season start (DOY)", yaxis_title="Peak NDVI",
                      legend=dict(orientation="h", y=1.02, x=0),
                      margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _fig_pheno_curves(series: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for (field_id, year, crop), sub in series.groupby(["field_id", "year", "crop"], sort=True):
        sub = sub.sort_values("date")
        fig.add_trace(go.Scatter(
            x=pd.to_datetime(sub["date"]), y=sub["ndvi"], mode="lines+markers",
            name=f"{field_id} {year}",
            line=dict(width=1.4, color=CROP_COLORS.get(str(crop), "#9E9E9E")),
            marker=dict(size=5),
            legendgroup=str(crop),
            hovertemplate="%{x|%b %d}<br>NDVI %{y:.3f}<extra>" + f"{field_id} {year}" + "</extra>",
        ))
    fig.update_layout(height=520, template="plotly_white",
                      xaxis_title="Date", yaxis_title="Mean NDVI", yaxis_range=[0, 1],
                      margin=dict(l=60, r=20, t=30, b=50),
                      legend=dict(font=dict(size=10)))
    return fig


def _fig_pheno_length_box(metrics: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for crop, sub in metrics.groupby("crop", sort=True):
        fig.add_trace(go.Box(
            y=sub["season_length_days"], name=str(crop), boxpoints="all",
            jitter=0.4, pointpos=0,
            marker=dict(size=7, color=CROP_COLORS.get(str(crop), "#9E9E9E")),
        ))
    fig.update_layout(height=420, template="plotly_white", showlegend=False,
                      yaxis_title="Season length (days)", margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _build_phenology_page(pheno_dir: Path) -> tuple[str, list[Path]]:
    metrics = _read_csv(pheno_dir / "field_phenology_metrics.csv")
    if metrics is None or metrics.empty:
        raise SystemExit(f"phenology metrics not found: {pheno_dir / 'field_phenology_metrics.csv'}")
    series = _read_csv(pheno_dir / "seasonal_series.csv")

    blocks = [
        _panel("Season start vs peak greenness",
               "Each point is one field-year; colored by CDL crop. Corn and soybean "
               "phenology are not significantly different in this sample.",
               _fig_pheno_peak_vs_sos(metrics), "pheno_scatter"),
        _panel("Season length by crop",
               "Distribution of season length (SOS→EOS) per crop across field-years.",
               _fig_pheno_length_box(metrics), "pheno_box"),
    ]
    if series is not None and not series.empty:
        blocks.append(_panel(
            "Seasonal NDVI curves",
            "Per field-year greenness curves; line color follows the crop palette. "
            "Sparse, cloud-screened scenes leave visible gaps.",
            _fig_pheno_curves(series), "pheno_curves"))

    html = _page(
        "NDVI phenology — interactive",
        "Assignment 3 NDVI phenology comparison across field-years, rendered with Plotly. "
        "The static PNG figures and CSV tables remain the canonical artifacts.",
        blocks,
        "Interactive companion · reads <code>eda/ndvi-phenology-eda/output/&lt;run&gt;/</code> · "
        "static figures stay in the NDVI phenology EDA subskill.",
    )
    return html, [pheno_dir / "field_phenology_metrics.csv"]


# --------------------------------------------------------------------------- #
# index
# --------------------------------------------------------------------------- #


def _index_page(links: list[tuple[str, str, str]]) -> str:
    cards = "\n".join(
        f'<a class="card" href="{href}"><span class="title">{title}</span>'
        f'<span class="meta">{meta}</span></a>'
        for href, title, meta in links
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>My Farm Advisor — Interactive dashboards</title>
<style>
  :root {{ --bg:#0f1410; --panel:#161d17; --line:#26332a; --text:#e8efe9; --muted:#9db3a3; --accent:#7bc96f; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:48px 24px 64px; background:radial-gradient(1200px 600px at 20% -10%, #1c2a1e 0%, var(--bg) 55%);
    color:var(--text); font:16px/1.55 ui-sans-serif,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }}
  .wrap {{ max-width:920px; margin:0 auto; }}
  .kicker {{ display:inline-block; font-size:12px; letter-spacing:.14em; text-transform:uppercase; color:var(--accent);
    border:1px solid var(--line); border-radius:999px; padding:5px 12px; margin-bottom:18px; }}
  h1 {{ font-size:32px; margin:0 0 10px; letter-spacing:-.02em; }}
  p.lede {{ color:var(--muted); margin:0 0 8px; max-width:70ch; }}
  .grid {{ display:grid; gap:12px; margin-top:24px; }}
  a.card {{ display:block; text-decoration:none; color:inherit; background:var(--panel); border:1px solid var(--line);
    border-radius:12px; padding:18px 20px; transition:border-color .15s ease, transform .15s ease; }}
  a.card:hover {{ border-color:var(--accent); transform:translateY(-1px); }}
  .title {{ display:block; font-weight:600; }}
  .meta {{ display:block; color:var(--muted); font-size:13px; margin-top:3px; }}
  footer {{ margin-top:44px; padding-top:18px; border-top:1px solid var(--line); color:var(--muted); font-size:13px; }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; }}
</style>
</head>
<body>
<div class="wrap">
  <span class="kicker">Interactive · Plotly</span>
  <h1>My Farm Advisor — Interactive dashboards</h1>
  <p class="lede">Opt-in, interactive companions to the static EDA outputs for
    Assignments 1–3. Each page is self-contained and inlines Plotly.js, so it
    works without a CDN. The static PNG/PDF artifacts remain canonical.</p>
  <div class="grid">
    {cards}
  </div>
  <footer>Generated by <code>generate_interactive_dashboard.py</code> · runtime artifacts, not committed.</footer>
</div>
</body>
</html>
"""


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=None,
                        help="Runtime data root; defaults to $DATA_PIPELINE_DATA_ROOT")
    parser.add_argument("--grower", default="il-grower", help="Grower slug (default il-grower)")
    parser.add_argument("--field", default="il-1", help="Field id (default il-1)")
    parser.add_argument("--year", type=int, default=2023, help="Season year (default 2023)")
    parser.add_argument("--farm", default=None, help="Farm slug; auto-discovered if omitted")
    parser.add_argument("--run-name", default="default", help="Output subdirectory name")
    parser.add_argument("--out-dir", default=None, help="Absolute output directory override")
    parser.add_argument("--field-eda-dir", default=None,
                        help="field-eda output dir; defaults to eda/field-eda/output/assignment-2")
    parser.add_argument("--phenology-dir", default=None,
                        help="ndvi-phenology-eda output dir; defaults to .../output/assignment-3")
    parser.add_argument("--share-dir", default=None,
                        help="Optional directory to copy the HTML pages into (e.g. a dashboard-share folder)")
    parser.add_argument("--views", nargs="*", default=["field-eda", "field-season", "phenology"],
                        choices=["field-eda", "field-season", "phenology"],
                        help="Which interactive views to build (default: all)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    year = int(args.year)
    views = list(dict.fromkeys(args.views))

    out_dir = (
        Path(args.out_dir).expanduser().resolve()
        if args.out_dir
        else (DATA_ROOT / "eda" / "plotly-interactive-dashboard" / "output" / args.run_name)
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    eda_dir = (
        Path(args.field_eda_dir).expanduser().resolve()
        if args.field_eda_dir
        else (DATA_ROOT / "eda" / "field-eda" / "output" / "assignment-2")
    )
    pheno_dir = (
        Path(args.phenology_dir).expanduser().resolve()
        if args.phenology_dir
        else (DATA_ROOT / "eda" / "ndvi-phenology-eda" / "output" / "assignment-3")
    )

    inputs: list[dict] = []
    links: list[tuple[str, str, str]] = []
    written: list[str] = []

    if "field-eda" in views:
        html, used = _build_field_eda_page(eda_dir)
        (out_dir / "interactive_field_eda.html").write_text(html, encoding="utf-8")
        written.append("interactive_field_eda.html")
        inputs.append({"kind": "field_eda", "dir": _rel(eda_dir),
                       "files": [_rel(p) for p in used]})
        links.append(("interactive_field_eda.html", "Field EDA — interactive",
                      "Assignment 2 boundaries, CDL and weather + Assignment 1 field map"))

    if "field-season" in views:
        data = _load_field_season(args.grower, args.field, year, args.farm)
        fig = _fig_field_season(data)
        info = data["info"]
        html = _page(
            f"{info['field_id']} {year} — season dashboard",
            f"{info['field_id']} / {info['farm']} · {info['county_state']} · "
            f"{info['scenes']} scenes · crop {info['crop']}. Interactive companion to the "
            "static field-season dashboard; the PNG remains canonical.",
            [_panel("Season dashboard",
                    "NDVI, precipitation, temperature/extremes, and cumulative GDD on one "
                    "shared Mar 1 – Nov 30 axis, with notable events called out.",
                    fig, "season")],
            "Interactive companion · re-derives the same metrics as the static dashboard "
            "from the shared NDVI/weather helpers.",
        )
        (out_dir / "interactive_field_season.html").write_text(html, encoding="utf-8")
        written.append("interactive_field_season.html")
        inputs.append({
            "kind": "field_season",
            "grower": args.grower, "farm": info["farm"], "field_id": info["field_id"],
            "year": year,
            "boundary": _rel(data["boundary"]),
            "weather": _rel(data["weather_path"]),
            "weather_sha256": _sha256(data["weather_path"]),
        })
        links.append(("interactive_field_season.html", "Field season dashboard — interactive",
                      f"Assignment 3 · {info['field_id']} {year} NDVI + weather"))

    if "phenology" in views:
        html, used = _build_phenology_page(pheno_dir)
        (out_dir / "interactive_phenology.html").write_text(html, encoding="utf-8")
        written.append("interactive_phenology.html")
        inputs.append({"kind": "phenology", "dir": _rel(pheno_dir),
                       "files": [_rel(p) for p in used]})
        links.append(("interactive_phenology.html", "NDVI phenology — interactive",
                      "Assignment 3 NDVI phenology comparison across field-years"))

    # index links the interactive views (the dashboard hub links to this index).
    (out_dir / "index.html").write_text(_index_page(links), encoding="utf-8")
    written.append("index.html")

    manifest = {
        "action": "interactive_dashboard",
        "params": {
            "views": views,
            "grower": args.grower,
            "field_id": args.field,
            "year": year,
            "run_name": args.run_name,
        },
        "inputs": inputs,
        "artifacts": [
            {**a, "path": str(out_dir / a["file"])} for a in ARTIFACTS
            if a["file"] in written
        ],
        "caveats": CAVEATS,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    share_dir = Path(args.share_dir).expanduser().resolve() if args.share_dir else None
    if share_dir:
        share_dir.mkdir(parents=True, exist_ok=True)
        for name in written:
            shutil.copy2(out_dir / name, share_dir / name)

    missing = [name for name in written if not (out_dir / name).exists()]
    if missing:
        raise SystemExit("artifact check failed; missing: " + ", ".join(missing))

    print(json.dumps({
        "action": "interactive_dashboard",
        "output_dir": str(out_dir),
        "share_dir": str(share_dir) if share_dir else None,
        "views": views,
        "files": written,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
