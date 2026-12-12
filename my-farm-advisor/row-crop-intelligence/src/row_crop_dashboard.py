#!/usr/bin/env python3
"""Interactive grower-level row crop intelligence dashboard."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
from plotly.subplots import make_subplots
import streamlit as st

try:
    import rasterio
    from rasterio.mask import mask as raster_mask
    from rasterio.warp import transform as raster_transform, transform_geom
except ImportError:  # Keep the dashboard usable when raster extras are unavailable.
    rasterio = None
    raster_mask = None
    raster_transform = None
    transform_geom = None


COLORS = {
    "ink": "#182923",
    "muted": "#68776e",
    "green": "#38765b",
    "lime": "#a4bd69",
    "gold": "#d8a64d",
    "red": "#bd684f",
    "paper": "#f5f6ef",
}
ESTIMATED_GROWING_SEASON_START = (4, 1)
ESTIMATED_GROWING_SEASON_END = (10, 31)
WATER_BALANCE_REQUIRED_WEATHER = (
    "PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN", "RH2M", "WS10M",
    "ALLSKY_SFC_SW_DWN",
)
WATER_BALANCE_CROP_KC = {"corn": 1.15, "soybeans": 1.00}
WATER_BALANCE_INITIAL_STORAGE_FRACTION = 0.5
WATER_BALANCE_EFFECTIVE_PRECIP_FRACTION = 0.8
WATER_BALANCE_LOW_STORAGE_THRESHOLD = 0.2

MAP_CONFIG = {
    "scrollZoom": True,
    "displayModeBar": True,
    "displaylogo": False,
    "doubleClick": "reset",
}


def get_root() -> Path:
    raw = os.environ.get("DATA_PIPELINE_DATA_ROOT", "")
    if not raw or not Path(raw).expanduser().is_absolute():
        raise RuntimeError("Set DATA_PIPELINE_DATA_ROOT to an absolute external runtime path")
    return Path(raw).expanduser().resolve() / "data-pipeline"


def visible_growers(grower_dir: Path) -> list[str]:
    """List growers available to the dashboard, excluding the placeholder."""
    if not grower_dir.is_dir():
        return []
    return sorted(
        path.name for path in grower_dir.iterdir()
        if path.is_dir() and path.name != "default-grower"
    )


@st.cache_data(show_spinner=False)
def load_data(runtime_root: str, grower_slug: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    out = Path(runtime_root) / "growers" / grower_slug / "derived" / "row-crop-intelligence"
    required = [out / "field_summary.csv", out / "field_year.csv", out / "weather_monthly.csv", out / "field_boundaries.geojson"]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError("Integrated dataset is missing. Build it first: " + ", ".join(missing))
    fields = pd.read_csv(required[0])
    years = pd.read_csv(required[1])
    weather = pd.read_csv(required[2])
    geojson = json.loads(required[3].read_text())
    if not years.empty and "crop" in years:
        years["crop"] = years["crop"].astype("object")
        current_crop = fields.set_index("field_id").get("crop", pd.Series(dtype="object"))
        years.loc[years.crop.isna(), "crop"] = years.loc[years.crop.isna(), "field_id"].map(current_crop)
    for frame, column in [(years, "year"), (weather, "year"), (weather, "month")]:
        if column in frame:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return fields, years, weather, geojson


def metric_label(metric: str) -> str:
    return {
        "soil_health_score": "Soil intelligence score",
        "avg_ph": "Soil pH",
        "avg_om_pct": "Organic matter (%)",
        "area_acres": "Area (acres)",
        "total_aws_inches": "Available water storage (in)",
        "ndvi_mean": "Annual composite mean NDVI (source)",
        "seasonal_mean_ndvi": "Seasonal mean NDVI",
        "season_precip_mm": "Season precipitation (mm)",
        "gdd10": "Growing degree days (base 10°C)",
        "avg_cec": "CEC (cmol(+)/kg)",
        "avg_clay_pct": "SSURGO clay (%)",
        "avg_sand_pct": "SSURGO sand (%)",
        "soilgrids_ph_0_5cm": "SoilGrids pH · 0–5 cm",
        "soilgrids_soc_0_5cm": "SoilGrids organic carbon · 0–5 cm (hg/cdm³)",
        "soilgrids_nitrogen_0_5cm": "SoilGrids nitrogen · 0–5 cm (g/kg)",
        "soilgrids_cec_0_5cm": "SoilGrids CEC · 0–5 cm (cmol(+)/kg)",
        "soilgrids_clay_0_5cm": "SoilGrids clay · 0–5 cm (%)",
        "soilgrids_sand_0_5cm": "SoilGrids sand · 0–5 cm (%)",
    }.get(metric, metric.replace("_", " ").title())


def selected_metric_frame(fields: pd.DataFrame, years: pd.DataFrame, year: int, metric: str) -> pd.DataFrame:
    if metric in years.columns:
        columns = ["field_id", metric]
        if metric == "seasonal_mean_ndvi":
            columns.extend(column for column in (
                "seasonal_min_ndvi", "seasonal_max_ndvi", "seasonal_scene_count",
                "seasonal_pixel_count", "seasonal_ndvi_source",
            ) if column in years)
        current = years.loc[years.year.eq(year), columns].drop_duplicates("field_id")
        selected = fields.drop(columns=[metric], errors="ignore").merge(current, on="field_id", how="left")
        return selected
    return fields.copy()


def seasonal_monthly_weather(monthly: pd.DataFrame, field_ids: list[str], year: int) -> pd.DataFrame:
    """Keep monthly weather in the same fixed April–October season as NDVI."""
    required = {"field_id", "year", "month"}
    if monthly.empty or not required.issubset(monthly.columns) or not field_ids:
        return monthly.iloc[0:0].copy()
    frame = monthly.copy()
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
    frame["month"] = pd.to_numeric(frame["month"], errors="coerce")
    return frame.loc[
        frame["field_id"].astype(str).isin({str(field_id) for field_id in field_ids})
        & frame["year"].eq(int(year))
        & frame["month"].between(ESTIMATED_GROWING_SEASON_START[0], ESTIMATED_GROWING_SEASON_END[0])
    ].copy()


def selection_coverage(
    fields: pd.DataFrame,
    seasonal: pd.DataFrame,
    monthly: pd.DataFrame,
    year: int,
) -> dict[str, int]:
    """Summarize source coverage for the currently visible field selection."""
    field_ids = fields.field_id.astype(str).tolist() if "field_id" in fields else []
    field_count = len(set(field_ids))
    seasonal_count = 0
    scene_count = 0
    if not seasonal.empty and "field_id" in seasonal:
        covered = seasonal
        if "seasonal_mean_ndvi" in covered:
            covered = covered.loc[pd.to_numeric(covered.seasonal_mean_ndvi, errors="coerce").notna()]
        seasonal_count = covered.field_id.astype(str).nunique()
        if "seasonal_scene_count" in covered:
            scene_count = int(pd.to_numeric(covered.seasonal_scene_count, errors="coerce").fillna(0).sum())
        elif "scene_count" in covered:
            scene_count = int(pd.to_numeric(covered.scene_count, errors="coerce").fillna(0).sum())
    selected_months = seasonal_monthly_weather(monthly, field_ids, year)
    weather_count = (
        selected_months.loc[pd.to_numeric(selected_months.get("PRECTOTCORR"), errors="coerce").notna(), "field_id"].astype(str).nunique()
        if not selected_months.empty and "PRECTOTCORR" in selected_months
        else 0
    )
    soil_count = (
        int(pd.to_numeric(fields["soil_health_score"], errors="coerce").notna().sum())
        if "soil_health_score" in fields else 0
    )
    return {
        "field_count": field_count,
        "seasonal_ndvi_fields": seasonal_count,
        "weather_fields": weather_count,
        "soil_score_fields": soil_count,
        "seasonal_scene_count": scene_count,
    }


def field_option_label(field_id: Any, crop: Any, acres: Any) -> str:
    crop_name = str(crop) if pd.notna(crop) and str(crop).strip() else "Crop unavailable"
    return f"{field_id} · {crop_name} · {number_or_dash(acres, ' ac', 0)}"


def configure_plotly_theme() -> None:
    """Use readable dashboard typography and contrast in interactive charts."""
    theme = pio.templates["plotly_white"]
    theme.layout.font = {"family": "DM Sans, sans-serif", "size": 13, "color": "#263a30"}
    theme.layout.title = {"font": {"family": "DM Serif Display, Georgia, serif", "size": 17, "color": "#182923"}}
    theme.layout.xaxis = {"tickfont": {"size": 12, "color": "#40534a"}, "title": {"font": {"size": 13, "color": "#263a30"}}, "gridcolor": "#e4e9e2", "zerolinecolor": "#cbd5ca"}
    theme.layout.yaxis = {"tickfont": {"size": 12, "color": "#40534a"}, "title": {"font": {"size": 13, "color": "#263a30"}}, "gridcolor": "#e4e9e2", "zerolinecolor": "#cbd5ca"}
    theme.layout.hoverlabel = {"font": {"family": "DM Sans, sans-serif", "size": 13, "color": "#182923"}, "bgcolor": "#ffffff", "bordercolor": "#b7c5b7"}
    pio.templates["row_crop_intelligence"] = theme
    pio.templates.default = "row_crop_intelligence"


def yearly_trend_frame(years: pd.DataFrame, field_ids: list[str], metric: str) -> pd.DataFrame:
    """Return selected field/year combinations, retaining missing values as NaN."""
    if not field_ids or "year" not in years or "field_id" not in years:
        return pd.DataFrame(columns=["field_id", "year", metric])
    available_years = sorted(pd.to_numeric(years["year"], errors="coerce").dropna().unique())
    if not available_years:
        return pd.DataFrame(columns=["field_id", "year", metric])

    # Build the full field/year grid so gaps remain visible in line charts rather
    # than silently connecting observations across missing years.
    frame = pd.MultiIndex.from_product(
        [field_ids, available_years], names=["field_id", "year"]
    ).to_frame(index=False)
    if metric not in years:
        frame[metric] = np.nan
        return frame
    observed = years[["field_id", "year", metric]].copy()
    observed["year"] = pd.to_numeric(observed["year"], errors="coerce")
    observed[metric] = pd.to_numeric(observed[metric], errors="coerce")
    observed = observed.loc[observed["field_id"].astype(str).isin(field_ids)]
    observed = observed.drop_duplicates(["field_id", "year"], keep="last")
    return frame.merge(observed, on=["field_id", "year"], how="left")


def yearly_distribution_figure(
    frame: pd.DataFrame,
    metric: str,
    metric_label_text: str,
    title: str,
) -> go.Figure:
    """Build per-year box plots with individual, field-labeled observations."""
    fig = go.Figure()
    if frame.empty or metric not in frame or "year" not in frame or "field_id" not in frame:
        return fig
    observed = frame[["year", "field_id", metric]].copy()
    observed["year"] = pd.to_numeric(observed["year"], errors="coerce")
    observed[metric] = pd.to_numeric(observed[metric], errors="coerce")
    observed = observed.dropna(subset=["year", metric]).sort_values(["year", "field_id"])
    for year, group in observed.groupby("year", sort=True):
        fig.add_trace(go.Box(
            name=str(int(year)) if float(year).is_integer() else str(year),
            x=[str(int(year)) if float(year).is_integer() else str(year)] * len(group),
            y=group[metric].tolist(),
            customdata=group[["field_id"]].to_numpy(),
            boxpoints="all",
            jitter=0.32,
            pointpos=0,
            marker={"color": COLORS["green"], "size": 7, "opacity": 0.8},
            line={"color": COLORS["green"]},
            hovertemplate="Year: %{x}<br>Field: %{customdata[0]}<br>" + metric_label_text + ": %{y:.3g}<extra></extra>",
        ))
    fig.update_layout(
        title=title,
        height=340,
        margin={"l": 10, "r": 10, "t": 50, "b": 15},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
    )
    fig.update_xaxes(title="Year", type="category")
    fig.update_yaxes(title=metric_label_text, zeroline=False)
    return fig


def field_distribution_figure(
    frame: pd.DataFrame,
    metric: str,
    metric_label_text: str,
    title: str,
    y_range: tuple[float, float] | None = None,
) -> go.Figure:
    """Build a field-level box plot from daily or per-pixel observations."""
    fig = go.Figure()
    if frame.empty or metric not in frame or "field_id" not in frame:
        return fig
    observed = frame[["field_id", metric]].copy()
    observed["field_id"] = observed["field_id"].astype(str)
    observed[metric] = pd.to_numeric(observed[metric], errors="coerce")
    observed = observed.dropna(subset=[metric]).sort_values("field_id")
    for field_id, group in observed.groupby("field_id", sort=True):
        fig.add_trace(go.Box(
            name=field_id,
            y=group[metric].tolist(),
            boxpoints="outliers",
            marker={"color": COLORS["green"], "size": 5, "opacity": 0.65},
            line={"color": COLORS["green"]},
            hovertemplate="%{y:.3g}<extra>" + field_id + "</extra>",
        ))
    fig.update_layout(
        title=title,
        height=360,
        margin={"l": 10, "r": 10, "t": 50, "b": 15},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
    )
    fig.update_xaxes(title="Field", type="category")
    fig.update_yaxes(title=metric_label_text, zeroline=False)
    if y_range is not None:
        fig.update_yaxes(range=list(y_range))
    return fig


def ndvi_values_from_array(values: np.ndarray) -> np.ndarray:
    """Keep valid NDVI raster pixels and reject nodata/non-NDVI values."""
    values = np.asarray(values, dtype="float64").ravel()
    return values[np.isfinite(values) & (values >= -1.0) & (values <= 1.0)]


@st.cache_data(show_spinner=False)
def load_field_ndvi_pixels(
    runtime_root: str,
    grower_slug: str,
    field_geometries: tuple[tuple[str, str, str], ...],
    year: int,
) -> pd.DataFrame:
    """Load a representative sample of valid seasonal NDVI pixels per field."""
    columns = ["field_id", "ndvi_pixel"]
    if rasterio is None or raster_mask is None or transform_geom is None:
        return pd.DataFrame(columns=columns)
    records: list[dict[str, Any]] = []
    start = pd.Timestamp(year=int(year), month=ESTIMATED_GROWING_SEASON_START[0], day=ESTIMATED_GROWING_SEASON_START[1])
    end = pd.Timestamp(year=int(year), month=ESTIMATED_GROWING_SEASON_END[0], day=ESTIMATED_GROWING_SEASON_END[1])
    for farm_slug, field_id, geometry_json in field_geometries:
        field_root = (
            Path(runtime_root) / "growers" / grower_slug / "farms" / farm_slug
            / "fields" / field_id / "satellite"
        )
        for path in sorted(field_root.glob(f"*/{int(year)}/*/*_ndvi.tif")):
            token = path.parent.name.rsplit("_", 1)[-1]
            try:
                scene_date = pd.to_datetime(token, format="%Y%m%d")
            except (TypeError, ValueError):
                continue
            if not start <= scene_date <= end:
                continue
            try:
                with rasterio.open(path) as src:
                    geometry = json.loads(geometry_json)
                    geometry = transform_geom("EPSG:4326", src.crs, geometry)
                    masked, _ = raster_mask(src, [geometry], crop=True, filled=False)
                    pixels = ndvi_values_from_array(masked[0].compressed())
                if pixels.size > 2000:
                    # Keep the distribution plot responsive while preserving a
                    # deterministic, date-balanced sample from each scene.
                    seed = sum(path.name.encode("utf-8")) + sum(field_id.encode("utf-8"))
                    rng = np.random.default_rng(seed)
                    pixels = pixels[rng.choice(pixels.size, size=2000, replace=False)]
                records.extend({"field_id": field_id, "ndvi_pixel": float(value)} for value in pixels)
            except (OSError, ValueError, rasterio.errors.RasterioError):
                continue
    return pd.DataFrame.from_records(records, columns=columns)


@st.cache_data(show_spinner=False)
def load_field_seasonal_ndvi(
    runtime_root: str,
    grower_slug: str,
    field_geometries: tuple[tuple[str, str, str], ...],
    year: int,
) -> pd.DataFrame:
    """Calculate pixel-weighted seasonal mean NDVI from dated in-window scenes."""
    columns = [
        "field_id", "seasonal_mean_ndvi", "seasonal_min_ndvi",
        "seasonal_max_ndvi", "scene_count", "pixel_count",
    ]
    if rasterio is None or raster_mask is None or transform_geom is None:
        return pd.DataFrame(columns=columns)
    start = pd.Timestamp(year=int(year), month=ESTIMATED_GROWING_SEASON_START[0], day=ESTIMATED_GROWING_SEASON_START[1])
    end = pd.Timestamp(year=int(year), month=ESTIMATED_GROWING_SEASON_END[0], day=ESTIMATED_GROWING_SEASON_END[1])
    summaries: list[dict[str, Any]] = []
    for farm_slug, field_id, geometry_json in field_geometries:
        field_root = (
            Path(runtime_root) / "growers" / grower_slug / "farms" / farm_slug
            / "fields" / field_id / "satellite"
        )
        pixel_sum = 0.0
        pixel_count = 0
        scene_count = 0
        minimum: float | None = None
        maximum: float | None = None
        for path in sorted(field_root.glob(f"*/{int(year)}/*/*_ndvi.tif")):
            token = path.parent.name.rsplit("_", 1)[-1]
            try:
                scene_date = pd.to_datetime(token, format="%Y%m%d")
            except (TypeError, ValueError):
                continue
            if not start <= scene_date <= end:
                continue
            try:
                with rasterio.open(path) as src:
                    geometry = json.loads(geometry_json)
                    geometry = transform_geom("EPSG:4326", src.crs, geometry)
                    masked, _ = raster_mask(src, [geometry], crop=True, filled=False)
                    pixels = ndvi_values_from_array(masked[0].compressed())
                if pixels.size:
                    pixel_sum += float(pixels.sum(dtype=np.float64))
                    pixel_count += int(pixels.size)
                    scene_count += 1
                    scene_min = float(np.min(pixels))
                    scene_max = float(np.max(pixels))
                    minimum = scene_min if minimum is None else min(minimum, scene_min)
                    maximum = scene_max if maximum is None else max(maximum, scene_max)
            except (OSError, ValueError, rasterio.errors.RasterioError):
                continue
        if pixel_count:
            summaries.append({
                "field_id": field_id,
                "seasonal_mean_ndvi": pixel_sum / pixel_count,
                "seasonal_min_ndvi": minimum,
                "seasonal_max_ndvi": maximum,
                "scene_count": scene_count,
                "pixel_count": pixel_count,
            })
    return pd.DataFrame.from_records(summaries, columns=columns)


@st.cache_data(show_spinner=False)
def load_field_seasonal_ndvi_grid(
    runtime_root: str,
    grower_slug: str,
    field_geometries: tuple[tuple[str, str, str], ...],
    year: int,
    grid_size_m: int = 250,
) -> pd.DataFrame:
    """Aggregate valid seasonal pixels into a common projected grid per field."""
    columns = [
        "field_id", "longitude", "latitude", "seasonal_mean_ndvi",
        "pixel_observation_count", "scene_count", "grid_x", "grid_y",
    ]
    if rasterio is None or raster_mask is None or raster_transform is None or transform_geom is None:
        return pd.DataFrame(columns=columns)
    start = pd.Timestamp(year=int(year), month=ESTIMATED_GROWING_SEASON_START[0], day=ESTIMATED_GROWING_SEASON_START[1])
    end = pd.Timestamp(year=int(year), month=ESTIMATED_GROWING_SEASON_END[0], day=ESTIMATED_GROWING_SEASON_END[1])
    rows: list[dict[str, Any]] = []

    for farm_slug, field_id, geometry_json in field_geometries:
        field_root = (
            Path(runtime_root) / "growers" / grower_slug / "farms" / farm_slug
            / "fields" / field_id / "satellite"
        )
        bins: dict[tuple[int, int], dict[str, Any]] = {}
        for path in sorted(field_root.glob(f"*/{int(year)}/*/*_ndvi.tif")):
            token = path.parent.name.rsplit("_", 1)[-1]
            try:
                scene_date = pd.to_datetime(token, format="%Y%m%d")
            except (TypeError, ValueError):
                continue
            if not start <= scene_date <= end:
                continue
            try:
                with rasterio.open(path) as src:
                    if src.crs is None:
                        continue
                    geometry = transform_geom("EPSG:4326", src.crs, json.loads(geometry_json))
                    masked, crop_transform = raster_mask(src, [geometry], crop=True, filled=False)
                    raster = masked[0]
                    valid = ~np.ma.getmaskarray(raster)
                    values = np.asarray(raster.data, dtype="float64")
                    valid &= np.isfinite(values) & (values >= -1.0) & (values <= 1.0)
                    row_indices, col_indices = np.nonzero(valid)
                    if not len(row_indices):
                        continue
                    # Calculate each valid pixel's center in the source CRS,
                    # then project to a metric CRS so scenes share stable bins.
                    xs = crop_transform.c + (col_indices + 0.5) * crop_transform.a + (row_indices + 0.5) * crop_transform.b
                    ys = crop_transform.f + (col_indices + 0.5) * crop_transform.d + (row_indices + 0.5) * crop_transform.e
                    eastings, northings = raster_transform(src.crs, "EPSG:6933", xs.tolist(), ys.tolist())
                    values = values[row_indices, col_indices]
                ix = np.floor(np.asarray(eastings) / grid_size_m).astype("int64")
                iy = np.floor(np.asarray(northings) / grid_size_m).astype("int64")
                cells = pd.DataFrame({"ix": ix, "iy": iy, "value": values})
                for (cell_x, cell_y), group in cells.groupby(["ix", "iy"], sort=False):
                    key = (int(cell_x), int(cell_y))
                    entry = bins.setdefault(key, {"sum": 0.0, "count": 0, "scenes": set()})
                    entry["sum"] += float(np.sum(group.value.to_numpy(dtype="float64"), dtype=np.float64))
                    entry["count"] += int(len(group))
                    entry["scenes"].add(str(path))
            except (OSError, ValueError, rasterio.errors.RasterioError):
                continue

        if not bins:
            continue
        keys = list(bins)
        keys = [key for key in keys if bins[key]["count"] > 0]
        if not keys:
            continue
        center_x = [(cell_x + 0.5) * grid_size_m for cell_x, _ in keys]
        center_y = [(cell_y + 0.5) * grid_size_m for _, cell_y in keys]
        longitudes, latitudes = raster_transform("EPSG:6933", "EPSG:4326", center_x, center_y)
        for key, longitude, latitude in zip(keys, longitudes, latitudes):
            entry = bins[key]
            rows.append({
                "field_id": field_id,
                "longitude": float(longitude),
                "latitude": float(latitude),
                "seasonal_mean_ndvi": entry["sum"] / max(entry["count"], 1),
                "pixel_observation_count": int(entry["count"]),
                "scene_count": len(entry["scenes"]),
                "grid_x": int(key[0]),
                "grid_y": int(key[1]),
            })
    return pd.DataFrame.from_records(rows, columns=columns)


@st.cache_data(show_spinner=False)
def load_daily_weather(
    runtime_root: str,
    grower_slug: str,
    field_farms: tuple[tuple[str, str], ...],
    year: int,
    season_start: tuple[int, int] = ESTIMATED_GROWING_SEASON_START,
    season_end: tuple[int, int] = ESTIMATED_GROWING_SEASON_END,
) -> pd.DataFrame:
    """Load selected fields' daily weather observations in an estimated season."""
    columns = ["field_id", "date", "PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN", "RH2M", "WS10M", "ALLSKY_SFC_SW_DWN"]
    rows: list[pd.DataFrame] = []
    usecols = set(columns) | {"date"}
    for farm_slug, field_id in field_farms:
        path = (
            Path(runtime_root) / "growers" / grower_slug / "farms" / farm_slug
            / "fields" / field_id / "weather" / "daily_weather.csv"
        )
        if not path.is_file():
            continue
        try:
            frame = pd.read_csv(path, usecols=lambda col: col in usecols)
            if "date" not in frame:
                continue
            frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
            season_start_date = pd.Timestamp(year=int(year), month=season_start[0], day=season_start[1])
            season_end_date = pd.Timestamp(year=int(year), month=season_end[0], day=season_end[1])
            frame = frame.loc[frame.date.between(season_start_date, season_end_date)].copy()
            if frame.empty:
                continue
            frame["field_id"] = field_id
            for column in columns:
                if column not in frame:
                    frame[column] = np.nan
                elif column not in {"field_id", "date"}:
                    frame[column] = pd.to_numeric(frame[column], errors="coerce")
            rows.append(frame[columns])
        except (OSError, ValueError, pd.errors.ParserError):
            continue
    if not rows:
        return pd.DataFrame(columns=columns)
    result = pd.concat(rows, ignore_index=True)
    return result.dropna(subset=["date"])


@st.cache_data(show_spinner=False)
def load_field_ndvi_timeseries(
    runtime_root: str,
    grower_slug: str,
    field_geometries: tuple[tuple[str, str, str], ...],
    year: int,
    season_start: tuple[int, int] = ESTIMATED_GROWING_SEASON_START,
    season_end: tuple[int, int] = ESTIMATED_GROWING_SEASON_END,
) -> pd.DataFrame:
    """Summarize valid field-masked NDVI pixels for each dated satellite scene."""
    columns = ["field_id", "date", "ndvi_mean", "ndvi_median", "ndvi_q1", "ndvi_q3", "pixel_count"]
    if rasterio is None or raster_mask is None or transform_geom is None:
        return pd.DataFrame(columns=columns)
    start = pd.Timestamp(year=int(year), month=season_start[0], day=season_start[1])
    end = pd.Timestamp(year=int(year), month=season_end[0], day=season_end[1])
    records: list[dict[str, Any]] = []
    for farm_slug, field_id, geometry_json in field_geometries:
        field_root = (
            Path(runtime_root) / "growers" / grower_slug / "farms" / farm_slug
            / "fields" / field_id / "satellite"
        )
        scene_paths = sorted(field_root.glob(f"*/{int(year)}/*/*_ndvi.tif"))
        for path in scene_paths:
            # Pipeline scene directories are named <sensor>_YYYYMMDD.
            scene_name = path.parent.name
            date_token = scene_name.rsplit("_", 1)[-1]
            try:
                scene_date = pd.to_datetime(date_token, format="%Y%m%d")
            except (TypeError, ValueError):
                continue
            if not start <= scene_date <= end:
                continue
            try:
                with rasterio.open(path) as src:
                    geometry = json.loads(geometry_json)
                    geometry = transform_geom("EPSG:4326", src.crs, geometry)
                    masked, _ = raster_mask(src, [geometry], crop=True, filled=False)
                    pixels = ndvi_values_from_array(masked[0].compressed())
                if pixels.size:
                    records.append({
                        "field_id": field_id,
                        "date": scene_date,
                        "ndvi_mean": float(np.mean(pixels)),
                        "ndvi_median": float(np.median(pixels)),
                        "ndvi_q1": float(np.percentile(pixels, 25)),
                        "ndvi_q3": float(np.percentile(pixels, 75)),
                        "pixel_count": int(pixels.size),
                    })
            except (OSError, ValueError, rasterio.errors.RasterioError):
                continue
    if not records:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame.from_records(records, columns=columns).sort_values(["field_id", "date"])


def add_gdd_columns(weather: pd.DataFrame, base_temperature_c: float = 10.0) -> pd.DataFrame:
    """Calculate simple daily and cumulative GDD from daily mean temperature."""
    result = weather.copy()
    if "T2M" not in result:
        result["daily_gdd10"] = np.nan
        result["cumulative_gdd10"] = np.nan
        return result
    result["T2M"] = pd.to_numeric(result["T2M"], errors="coerce")
    result["daily_gdd10"] = (result["T2M"] - float(base_temperature_c)).clip(lower=0)
    result.loc[result["T2M"].isna(), "daily_gdd10"] = np.nan
    if "date" in result:
        result = result.sort_values(["field_id", "date"] if "field_id" in result else ["date"])
    if "field_id" in result:
        result["cumulative_gdd10"] = result.groupby("field_id", sort=False)["daily_gdd10"].cumsum()
    else:
        result["cumulative_gdd10"] = result["daily_gdd10"].cumsum()
    # Keep missing daily weather visibly missing on both traces; later known
    # cumulative totals continue from the available observations.
    result.loc[result["daily_gdd10"].isna(), "cumulative_gdd10"] = np.nan
    return result


def reference_et0_fao56_penman_monteith(weather: pd.DataFrame) -> pd.Series:
    """Estimate daily grass-reference ET0 (mm/day) using FAO-56 PM.

    NASA POWER daily mean/min/max temperature, mean relative humidity, 10 m
    wind, and all-sky shortwave radiation are used. Wind is converted from 10 m
    to the FAO reference height of 2 m. Extraterrestrial and clear-sky radiation
    are calculated for the field latitude; elevation is unavailable, so the
    standard sea-level pressure/psychrometric constant and zero-elevation
    clear-sky radiation approximation are used. Missing required inputs remain
    unavailable; there is no temperature-only fallback.
    """
    required = {
        "date", "T2M", "T2M_MAX", "T2M_MIN", "RH2M", "WS10M",
        "ALLSKY_SFC_SW_DWN",
    }
    if not required.issubset(weather.columns):
        return pd.Series(np.nan, index=weather.index, dtype="float64", name="et0_mm")
    dates = pd.to_datetime(weather["date"], errors="coerce")
    tmean = pd.to_numeric(weather["T2M"], errors="coerce")
    tmax = pd.to_numeric(weather["T2M_MAX"], errors="coerce")
    tmin = pd.to_numeric(weather["T2M_MIN"], errors="coerce")
    rh_mean = pd.to_numeric(weather["RH2M"], errors="coerce")
    wind_10m = pd.to_numeric(weather["WS10M"], errors="coerce")
    solar_radiation = pd.to_numeric(weather["ALLSKY_SFC_SW_DWN"], errors="coerce")
    latitude = pd.to_numeric(weather.get("latitude", pd.Series(np.nan, index=weather.index)), errors="coerce")
    if latitude.isna().all():
        latitude = pd.Series(40.0, index=weather.index)
    day_of_year = dates.dt.day_of_year.astype("float64")
    inverse_distance = 1 + 0.033 * np.cos(2 * np.pi * day_of_year / 365.0)
    solar_declination = 0.409 * np.sin(2 * np.pi * day_of_year / 365.0 - 1.39)
    sunset_angle = np.arccos(
        (-np.tan(np.deg2rad(latitude)) * np.tan(solar_declination)).clip(-1, 1)
    )
    extraterrestrial_radiation = (
        (24 * 60 / np.pi) * 0.0820 * inverse_distance
        * (sunset_angle * np.sin(np.deg2rad(latitude)) * np.sin(solar_declination)
           + np.cos(np.deg2rad(latitude)) * np.cos(solar_declination) * np.sin(sunset_angle))
    )
    # FAO-56 clear-sky radiation uses elevation; use z=0 m because field
    # elevations are not in the integrated weather inputs.
    clear_sky_radiation = 0.75 * extraterrestrial_radiation
    ratio = (solar_radiation / clear_sky_radiation.replace(0, np.nan)).clip(0.3, 1.0)
    tmax_kelvin = tmax + 273.16
    tmin_kelvin = tmin + 273.16

    def saturation_vapour_pressure(temp_c: pd.Series) -> pd.Series:
        return 0.6108 * np.exp(17.27 * temp_c / (temp_c + 237.3))

    saturation_pressure = (
        saturation_vapour_pressure(tmax) + saturation_vapour_pressure(tmin)
    ) / 2.0
    # With mean RH only, FAO-56 permits actual vapour pressure from RHmean
    # multiplied by saturation vapour pressure at Tmean.
    actual_pressure = saturation_vapour_pressure(tmean) * rh_mean / 100.0
    net_shortwave = (1.0 - 0.23) * solar_radiation
    net_longwave = (
        4.903e-9
        * ((tmax_kelvin**4 + tmin_kelvin**4) / 2.0)
        * (0.34 - 0.14 * np.sqrt(actual_pressure.clip(lower=0)))
        * (1.35 * ratio - 0.35)
    )
    net_radiation = net_shortwave - net_longwave

    # FAO-56 wind adjustment from measurement height z=10 m to 2 m.
    wind_2m = wind_10m * (4.87 / np.log(67.8 * 10.0 - 5.42))
    slope_vapour_pressure = (
        4098.0 * saturation_vapour_pressure(tmean) / (tmean + 237.3) ** 2
    )
    psychrometric_constant = 0.0665  # kPa/°C; standard sea-level approximation
    soil_heat_flux = 0.0  # daily timestep
    numerator = (
        0.408 * slope_vapour_pressure * (net_radiation - soil_heat_flux)
        + psychrometric_constant * (900.0 / (tmean + 273.0))
        * wind_2m * (saturation_pressure - actual_pressure)
    )
    denominator = slope_vapour_pressure + psychrometric_constant * (1.0 + 0.34 * wind_2m)
    et0 = numerator / denominator
    valid = dates.notna() & tmean.between(-90, 65) & tmax.between(-90, 65)
    valid &= tmin.between(-90, 65) & latitude.between(-90, 90)
    valid &= tmax.ge(tmin) & rh_mean.between(0, 100)
    valid &= wind_10m.ge(0) & solar_radiation.ge(0)
    valid &= clear_sky_radiation.gt(0) & denominator.gt(0)
    et0 = et0.where(valid).clip(lower=0)
    et0.name = "et0_mm"
    return et0


def crop_coefficient_for_date(date: pd.Timestamp, crop: Any) -> float | None:
    """Return a transparent, screening-only crop coefficient for the season."""
    crop_name = str(crop).strip().lower() if pd.notna(crop) else ""
    base = WATER_BALANCE_CROP_KC.get(crop_name)
    if base is None:
        return None
    start = pd.Timestamp(year=date.year, month=4, day=1)
    end = pd.Timestamp(year=date.year, month=10, day=31)
    fraction = float(np.clip((date - start).days / max((end - start).days, 1), 0, 1))
    # Broad seasonal rise/peak/decline: a generic screening shape, not observed
    # planting or crop-stage timing.
    seasonal_shape = float(np.interp(fraction, [0.0, 0.25, 0.55, 0.8, 1.0], [0.35, 0.8, 1.0, 0.9, 0.4]))
    return float(base * seasonal_shape)


def simulate_field_water_balance(
    weather: pd.DataFrame,
    available_water_inches: Any,
    crop: Any,
    latitude: float = 40.0,
    initial_storage_fraction: float = WATER_BALANCE_INITIAL_STORAGE_FRACTION,
    year: int | None = None,
) -> pd.DataFrame:
    """Run a transparent daily root-zone bucket screening estimate.

    Available water storage is interpreted as total available root-zone water
    capacity from the supplied SSURGO summary. Each known day applies effective
    precipitation = 80% of precipitation, subtracts crop ET, and caps storage
    to [0, capacity]. Missing required input on a day leaves storage unknown on
    that day; it is not treated as zero or silently carried through.
    """
    columns = [
        "field_id", "date", "precip_mm", "et0_mm", "kc", "etc_mm",
        "effective_precip_mm", "storage_mm", "storage_pct", "daily_deficit_mm",
        "cumulative_deficit_mm", "drainage_mm", "stress_day",
    ]
    try:
        capacity_inches = float(available_water_inches)
    except (TypeError, ValueError):
        return pd.DataFrame(columns=columns)
    if not np.isfinite(capacity_inches) or capacity_inches <= 0 or weather.empty:
        return pd.DataFrame(columns=columns)
    crop_name = str(crop).strip().lower() if pd.notna(crop) else ""
    if crop_name not in WATER_BALANCE_CROP_KC:
        return pd.DataFrame(columns=columns)
    missing_columns = (set(WATER_BALANCE_REQUIRED_WEATHER) | {"date"}) - set(weather.columns)
    if missing_columns:
        return pd.DataFrame(columns=columns)

    frame = weather.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.dropna(subset=["date"]).sort_values("date").drop_duplicates("date", keep="last")
    if frame.empty:
        return pd.DataFrame(columns=columns)
    if year is None:
        years = frame["date"].dt.year.unique()
        if len(years) != 1:
            return pd.DataFrame(columns=columns)
        year = int(years[0])
    start_date = pd.Timestamp(year=int(year), month=4, day=1)
    end_date = pd.Timestamp(year=int(year), month=10, day=31)
    expected_dates = pd.date_range(start_date, end_date, freq="D")
    frame = frame.loc[frame["date"].between(start_date, end_date)]
    field_id = frame["field_id"].dropna().iloc[0] if "field_id" in frame and frame["field_id"].notna().any() else None
    frame = frame.set_index("date").reindex(expected_dates).rename_axis("date").reset_index()
    frame["field_id"] = field_id
    frame["latitude"] = float(latitude)
    frame["et0_mm"] = reference_et0_fao56_penman_monteith(frame)
    frame["kc"] = [crop_coefficient_for_date(date, crop) for date in frame["date"]]
    frame["etc_mm"] = frame["et0_mm"] * pd.to_numeric(frame["kc"], errors="coerce")
    frame["precip_mm"] = pd.to_numeric(frame["PRECTOTCORR"], errors="coerce")
    frame.loc[frame["precip_mm"].lt(0), "precip_mm"] = np.nan
    frame["effective_precip_mm"] = frame["precip_mm"] * WATER_BALANCE_EFFECTIVE_PRECIP_FRACTION

    capacity_mm = capacity_inches * 25.4
    storage: float | None = capacity_mm * float(np.clip(initial_storage_fraction, 0.0, 1.0))
    storage_values: list[float] = []
    deficits: list[float] = []
    drainage: list[float] = []
    stress_days: list[bool | None] = []
    cumulative = 0.0
    cumulative_values: list[float] = []
    for row in frame.itertuples(index=False):
        inputs_valid = np.isfinite(row.precip_mm) and np.isfinite(row.etc_mm)
        if not inputs_valid or storage is None:
            storage_values.append(np.nan)
            deficits.append(np.nan)
            drainage.append(np.nan)
            stress_days.append(None)
            cumulative_values.append(np.nan)
            storage = None
            continue
        available = storage + row.effective_precip_mm
        drainage_today = max(available - capacity_mm, 0.0)
        after_drainage = min(available, capacity_mm)
        unmet = max(row.etc_mm - after_drainage, 0.0)
        storage = max(after_drainage - row.etc_mm, 0.0)
        deficit_today = unmet
        cumulative += deficit_today
        storage_values.append(storage)
        deficits.append(deficit_today)
        drainage.append(drainage_today)
        stress_days.append(bool(storage < capacity_mm * WATER_BALANCE_LOW_STORAGE_THRESHOLD))
        cumulative_values.append(cumulative)

    frame["storage_mm"] = storage_values
    frame["storage_pct"] = frame["storage_mm"] / capacity_mm * 100.0
    frame["daily_deficit_mm"] = deficits
    frame["cumulative_deficit_mm"] = cumulative_values
    frame["drainage_mm"] = drainage
    frame["stress_day"] = pd.array(stress_days, dtype="boolean")
    if "field_id" not in frame:
        frame["field_id"] = None
    return frame[columns].reset_index(drop=True)


def water_balance_summary(series: pd.DataFrame) -> dict[str, Any]:
    """Summarize modeled field water balance without replacing missing inputs."""
    if series.empty:
        return {
            "seasonal_precip_mm": np.nan, "seasonal_etc_mm": np.nan,
            "seasonal_deficit_mm": np.nan, "max_deficit_mm": np.nan,
            "stress_days": np.nan, "drainage_days": np.nan,
            "end_storage_pct": np.nan, "valid_days": 0,
            "missing_days": 214, "complete_season": False,
        }
    valid = series.dropna(subset=["etc_mm", "effective_precip_mm", "storage_mm"])
    expected_days = 214
    complete = len(series) == expected_days and len(valid) == expected_days
    if not complete:
        return {
            "seasonal_precip_mm": np.nan, "seasonal_etc_mm": np.nan,
            "seasonal_deficit_mm": np.nan, "max_deficit_mm": np.nan,
            "stress_days": np.nan, "drainage_days": np.nan,
            "end_storage_pct": np.nan, "valid_days": int(len(valid)),
            "missing_days": max(expected_days - int(len(valid)), 0),
            "complete_season": False,
        }
    return {
        "seasonal_precip_mm": float(valid["precip_mm"].sum(min_count=1)),
        "seasonal_etc_mm": float(valid["etc_mm"].sum(min_count=1)),
        "seasonal_deficit_mm": float(valid["daily_deficit_mm"].sum(min_count=1)),
        "max_deficit_mm": float(valid["daily_deficit_mm"].max()),
        "stress_days": int(valid["stress_day"].fillna(False).sum()),
        "drainage_days": int(valid["drainage_mm"].gt(0).sum()),
        "end_storage_pct": float(valid["storage_pct"].iloc[-1]),
        "valid_days": int(len(valid)),
        "missing_days": 0,
        "complete_season": True,
    }


def simulate_selection_water_balance(
    weather: pd.DataFrame,
    fields: pd.DataFrame,
    field_ids: list[str],
    year: int | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Simulate each selected field separately and return daily rows + summary."""
    if not field_ids or weather.empty:
        return pd.DataFrame(), pd.DataFrame()
    field_rows = fields.loc[fields.field_id.astype(str).isin({str(fid) for fid in field_ids})]
    series: list[pd.DataFrame] = []
    summary_rows: list[dict[str, Any]] = []
    for field in field_rows.itertuples(index=False):
        field_weather = weather.loc[weather.field_id.astype(str).eq(str(field.field_id))].copy()
        latitude = getattr(field, "latitude", 40.0)
        try:
            latitude = float(latitude) if pd.notna(latitude) else 40.0
        except (TypeError, ValueError):
            latitude = 40.0
        daily = simulate_field_water_balance(
            field_weather,
            getattr(field, "total_aws_inches", np.nan),
            getattr(field, "crop", None),
            latitude=latitude,
            year=year,
        )
        if daily.empty:
            summary_rows.append({"field_id": str(field.field_id), **water_balance_summary(daily)})
            continue
        daily["field_id"] = str(field.field_id)
        series.append(daily)
        summary_rows.append({"field_id": str(field.field_id), **water_balance_summary(daily)})
    return (
        pd.concat(series, ignore_index=True) if series else pd.DataFrame(),
        pd.DataFrame.from_records(summary_rows),
    )


def field_latitudes_from_geojson(geojson: dict[str, Any]) -> dict[str, float]:
    """Estimate representative field latitudes from boundary coordinate means."""
    result: dict[str, float] = {}
    for feature in geojson.get("features", []):
        field_id = str((feature.get("properties") or {}).get("field_id", ""))
        coords: list[list[float]] = []
        _collect_geojson_coords((feature.get("geometry") or {}).get("coordinates", []), coords)
        latitudes = [point[1] for point in coords if len(point) > 1 and np.isfinite(point[1])]
        if field_id and latitudes:
            result[field_id] = float(np.mean(latitudes))
    return result


def water_storage_timeseries_figure(series: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    if series.empty:
        return fig
    observed = series.copy()
    observed["date"] = pd.to_datetime(observed["date"], errors="coerce")
    observed["storage_pct"] = pd.to_numeric(observed["storage_pct"], errors="coerce")
    observed = observed.dropna(subset=["date", "storage_pct"])
    for field_id, group in observed.groupby("field_id", sort=True):
        fig.add_trace(go.Scatter(
            name=str(field_id), x=group.date, y=group.storage_pct,
            mode="lines", connectgaps=False,
            hovertemplate=f"Field: {field_id}<br>Date: %{{x|%b %d}}<br>Available water: %{{y:.1f}}%<extra></extra>",
        ))
    fig.add_hrect(y0=0, y1=100 * WATER_BALANCE_LOW_STORAGE_THRESHOLD, fillcolor="#bd684f", opacity=0.1, line_width=0)
    fig.update_layout(
        title="Estimated root-zone available water",
        yaxis={"title": "Available water remaining (%)", "range": [0, 105]},
        xaxis_title="Date", height=390,
        margin={"l": 10, "r": 10, "t": 50, "b": 15},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend={"title": {"text": "Field"}},
    )
    return fig


def water_inputs_figure(series: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    if series.empty:
        return fig
    observed = series.copy()
    observed["date"] = pd.to_datetime(observed["date"], errors="coerce")
    for column in ("precip_mm", "etc_mm"):
        observed[column] = pd.to_numeric(observed[column], errors="coerce")
    daily = observed.groupby("date", as_index=False)[["precip_mm", "et0_mm", "etc_mm"]].mean()
    if not daily.empty:
        fig.add_trace(go.Bar(name="Precipitation", x=daily.date, y=daily.precip_mm, marker_color="#438265"))
        fig.add_trace(go.Scatter(name="Reference ET₀", x=daily.date, y=daily.et0_mm, mode="lines", line={"color": "#d8a64d", "width": 1.5, "dash": "dot"}))
        fig.add_trace(go.Scatter(name="Estimated crop ETc", x=daily.date, y=daily.etc_mm, mode="lines", line={"color": "#bd684f", "width": 2}))
    fig.update_layout(
        title="Mean daily precipitation, reference ET₀, and crop ETc",
        xaxis_title="Date", yaxis_title="mm/day", barmode="overlay", height=340,
        margin={"l": 10, "r": 10, "t": 50, "b": 15},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    )
    return fig


def water_deficit_ranking_figure(summary: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    if summary.empty or "seasonal_deficit_mm" not in summary:
        return fig
    observed = summary.copy()
    observed["seasonal_deficit_mm"] = pd.to_numeric(observed["seasonal_deficit_mm"], errors="coerce")
    observed = observed.dropna(subset=["seasonal_deficit_mm"]).sort_values("seasonal_deficit_mm")
    if observed.empty:
        return fig
    fig.add_trace(go.Bar(
        x=observed.seasonal_deficit_mm, y=observed.field_id, orientation="h",
        marker_color="#bd684f",
        customdata=observed[["stress_days", "max_deficit_mm", "end_storage_pct"]],
        hovertemplate=(
            "Field: %{y}<br>Seasonal unmet ET: %{x:.1f} mm<br>"
            "Stress-threshold days: %{customdata[0]:.0f}<br>"
            "Maximum daily unmet ET: %{customdata[1]:.1f} mm<br>"
            "End storage: %{customdata[2]:.1f}%<extra></extra>"
        ),
    ))
    fig.update_layout(
        title="Modeled seasonal water deficit by field", xaxis_title="Cumulative unmet crop ET (mm)",
        yaxis_title="Field", height=390,
        margin={"l": 10, "r": 10, "t": 50, "b": 15},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    )
    return fig


def weather_timeseries_figure(
    frame: pd.DataFrame,
    metric: str,
    metric_label_text: str,
    title: str,
) -> go.Figure:
    """Plot daily weather as a separate, gap-preserving line per field."""
    fig = go.Figure()
    if frame.empty or metric not in frame or not {"field_id", "date"}.issubset(frame.columns):
        return fig
    observed = frame[["field_id", "date", metric]].copy()
    observed["date"] = pd.to_datetime(observed["date"], errors="coerce")
    observed[metric] = pd.to_numeric(observed[metric], errors="coerce")
    observed = observed.dropna(subset=["date"]).sort_values(["field_id", "date"])
    for field_id, group in observed.groupby("field_id", sort=True):
        fig.add_trace(go.Scatter(
            name=str(field_id), x=group.date, y=group[metric], mode="lines",
            connectgaps=False, line={"width": 1.5},
            hovertemplate="Field: " + str(field_id) + "<br>Date: %{x|%b %d}<br>" + metric_label_text + ": %{y:.3g}<extra></extra>",
        ))
    fig.update_layout(
        title=title, height=350, margin={"l": 10, "r": 10, "t": 50, "b": 15},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend={"title": {"text": "Field"}},
    )
    fig.update_xaxes(title="Date")
    fig.update_yaxes(title=metric_label_text, zeroline=False)
    return fig


def gdd_timeseries_figure(frame: pd.DataFrame) -> go.Figure:
    """Plot daily and cumulative base-10°C GDD with cumulative on a right axis."""
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    if frame.empty or not {"date", "field_id", "daily_gdd10", "cumulative_gdd10"}.issubset(frame.columns):
        return fig
    observed = frame.copy()
    observed["date"] = pd.to_datetime(observed["date"], errors="coerce")
    observed = observed.dropna(subset=["date"]).sort_values(["field_id", "date"])
    for field_id, group in observed.groupby("field_id", sort=True):
        fig.add_trace(go.Scatter(
            name=f"{field_id} · daily", x=group.date, y=group.daily_gdd10,
            mode="lines", connectgaps=False, line={"width": 1, "dash": "dot"},
            hovertemplate="Field: " + str(field_id) + "<br>Date: %{x|%b %d}<br>Daily GDD: %{y:.1f}<extra></extra>",
        ), secondary_y=False)
        fig.add_trace(go.Scatter(
            name=f"{field_id} · cumulative", x=group.date, y=group.cumulative_gdd10,
            mode="lines", connectgaps=False, line={"width": 2},
            hovertemplate="Field: " + str(field_id) + "<br>Date: %{x|%b %d}<br>Cumulative GDD: %{y:.1f}<extra></extra>",
        ), secondary_y=True)
    fig.update_layout(
        title="Estimated daily and cumulative GDD · base 10°C", height=380,
        margin={"l": 10, "r": 10, "t": 50, "b": 15},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend={"title": {"text": "Field · series"}},
    )
    fig.update_xaxes(title="Date")
    fig.update_yaxes(title_text="Daily GDD (°C·day)", secondary_y=False, rangemode="tozero")
    fig.update_yaxes(title_text="Cumulative GDD (°C·day)", secondary_y=True, rangemode="tozero")
    return fig


def ndvi_timeseries_figure(frame: pd.DataFrame) -> go.Figure:
    """Plot acquisition-date median NDVI for each field; no daily interpolation."""
    fig = go.Figure()
    required = {"field_id", "date", "ndvi_median"}
    if frame.empty or not required.issubset(frame.columns):
        return fig
    observed = frame.copy()
    observed["date"] = pd.to_datetime(observed["date"], errors="coerce")
    observed["ndvi_median"] = pd.to_numeric(observed["ndvi_median"], errors="coerce")
    observed = observed.dropna(subset=["date", "ndvi_median"]).sort_values(["field_id", "date"])
    for field_id, group in observed.groupby("field_id", sort=True):
        fig.add_trace(go.Scatter(
            name=str(field_id), x=group.date, y=group.ndvi_median,
            mode="lines+markers", connectgaps=False, line={"width": 2},
            customdata=group[["ndvi_q1", "ndvi_q3", "pixel_count"]].to_numpy() if {"ndvi_q1", "ndvi_q3", "pixel_count"}.issubset(group.columns) else None,
            hovertemplate="Field: " + str(field_id) + "<br>Acquisition: %{x|%b %d}<br>Median NDVI: %{y:.3f}<extra></extra>",
        ))
    fig.update_layout(
        title="Field NDVI by satellite acquisition date", height=350,
        margin={"l": 10, "r": 10, "t": 50, "b": 15},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend={"title": {"text": "Field"}},
    )
    fig.update_xaxes(title="Satellite acquisition date")
    fig.update_yaxes(title="Median NDVI", range=[0, 1], zeroline=False)
    return fig


def selected_field_geometries(
    geojson: dict[str, Any],
    fields: pd.DataFrame,
    field_ids: list[str],
) -> tuple[tuple[str, str, str], ...]:
    """Match selected integrated fields to their farm and boundary geometry."""
    farm_by_id = dict(zip(fields.field_id.astype(str), fields.farm_slug.astype(str)))
    features = {
        str((feature.get("properties") or {}).get("field_id", "")): feature
        for feature in geojson.get("features", [])
    }
    selected = []
    for field_id in field_ids:
        feature = features.get(str(field_id))
        geometry = feature.get("geometry") if feature else None
        farm_slug = farm_by_id.get(str(field_id))
        if geometry and farm_slug:
            selected.append((farm_slug, str(field_id), json.dumps(geometry, sort_keys=True)))
    return tuple(selected)


def map_interaction_config() -> dict[str, Any]:
    """Return Plotly settings for wheel, touch/pinch, and reset interactions."""
    # Plotly's map interaction handler supports touch gestures, including pinch
    # zoom, when scrollZoom is enabled. Keep the modebar for its native controls.
    return dict(MAP_CONFIG)


def render_map(frame: pd.DataFrame, geojson: dict[str, Any], metric: str) -> go.Figure:
    fig = go.Figure()
    lookup = frame.set_index("field_id").to_dict(orient="index")
    selected_ids = set(frame.field_id.astype(str))
    selected_features = [
        feature for feature in geojson.get("features", [])
        if str((feature.get("properties") or {}).get("field_id", "")) in selected_ids
    ]
    # Copy selected features before annotating them so this renderer never
    # mutates cached source GeoJSON shared by other dashboard reruns.
    selected_features = json.loads(json.dumps(selected_features))
    for feature in selected_features:
        props = feature.get("properties") or {}
        fid = str(props.get("field_id", ""))
        row = lookup.get(fid, {})
        value = row.get(metric)
        # Plotly's map choropleth uses feature properties to match field_id.
        if feature.get("properties") is None:
            feature["properties"] = {}
        feature["properties"]["dashboard_value"] = value
        feature["properties"]["dashboard_field_id"] = fid
    map_geojson = {"type": "FeatureCollection", "features": selected_features}
    values = [lookup.get(str((feature.get("properties") or {}).get("field_id", "")), {}).get(metric) for feature in selected_features]
    fields = [str((feature.get("properties") or {}).get("field_id", "")) for feature in selected_features]
    custom = []
    for fid in fields:
        row = lookup.get(fid, {})
        custom.append([
            fid,
            row.get("crop", "Unknown"),
            row.get("area_acres"),
            row.get("soil_health_score"),
            row.get("avg_ph"),
            row.get("avg_om_pct"),
            row.get("data_status", "Partial"),
            row.get("seasonal_min_ndvi"),
            row.get("seasonal_max_ndvi"),
        ])
    valid_indices = [i for i, value in enumerate(values) if pd.notna(value)]
    missing_indices = [i for i, value in enumerate(values) if pd.isna(value)]
    if valid_indices:
        fig.add_trace(go.Choroplethmap(
            geojson={"type": "FeatureCollection", "features": [selected_features[i] for i in valid_indices]},
            locations=[fields[i] for i in valid_indices],
            z=[values[i] for i in valid_indices],
            featureidkey="properties.dashboard_field_id",
            customdata=[custom[i] for i in valid_indices],
            colorscale=[[0, "#c96e50"], [0.5, "#e4cb83"], [1, "#438265"]],
            marker={"opacity": 0.84, "line": {"width": 1.3, "color": "#fbfaf4"}},
            colorbar={"title": metric_label(metric), "thickness": 12},
            hovertemplate=(
                "<b>%{customdata[0]}</b> · %{customdata[1]}<br>"
                "Acres: %{customdata[2]:,.1f}<br>"
                + (
                    "Seasonal mean NDVI: %{z:.3f}<br>"
                    "Seasonal min NDVI: %{customdata[7]:.3f}<br>"
                    "Seasonal max NDVI: %{customdata[8]:.3f}<br>"
                    if metric == "seasonal_mean_ndvi"
                    else metric_label(metric) + ": %{z:.2f}<br>"
                )
                + "Soil index: %{customdata[3]:.0f}<br>pH: %{customdata[4]:.2f}<br>"
                "Organic matter: %{customdata[5]:.2f}%<br>Coverage: %{customdata[6]}<extra></extra>"
            ),
        ))
    if missing_indices:
        fig.add_trace(go.Choroplethmap(
            geojson={"type": "FeatureCollection", "features": [selected_features[i] for i in missing_indices]},
            locations=[fields[i] for i in missing_indices],
            z=[0] * len(missing_indices),
            featureidkey="properties.dashboard_field_id",
            customdata=[custom[i] for i in missing_indices],
            colorscale=[[0, "#b8beb9"], [1, "#b8beb9"]],
            showscale=False,
            marker={"opacity": 0.8, "line": {"width": 1.3, "color": "#fbfaf4"}},
            hovertemplate=(
                "<b>%{customdata[0]}</b> · %{customdata[1]}<br>"
                "Acres: %{customdata[2]:,.1f}<br>"
                + metric_label(metric) + ": unavailable<br>"
                "No observation for this field and selection.<extra></extra>"
            ),
        ))
    coords = []
    def collect_coords(coords_in: Any) -> None:
        if isinstance(coords_in, list) and coords_in:
            if isinstance(coords_in[0], (float, int)):
                coords.append(coords_in[:2])
            else:
                for item in coords_in:
                    collect_coords(item)
    for feature in selected_features:
        collect_coords((feature.get("geometry") or {}).get("coordinates", []))
    if coords:
        lons = [point[0] for point in coords]
        lats = [point[1] for point in coords]
        lon_min, lon_max = min(lons), max(lons)
        lat_min, lat_max = min(lats), max(lats)
        center = {"lon": float((lon_min + lon_max) / 2), "lat": float((lat_min + lat_max) / 2)}
        extent = max(lon_max - lon_min, lat_max - lat_min)
        zoom = float(np.clip(np.log2(360 / max(extent * 1.35, 0.02)), 3, 16))
    else:
        center = {"lon": -93.5, "lat": 41.5}
        zoom = 8
    fig.update_layout(
        map={"style": "open-street-map", "center": center, "zoom": zoom},
        margin={"l": 0, "r": 0, "t": 5, "b": 0},
        height=475,
        paper_bgcolor="rgba(0,0,0,0)",
        font={"color": COLORS["ink"]},
    )
    return fig


def render_seasonal_ndvi_grid_map(
    grid: pd.DataFrame,
    geojson: dict[str, Any],
    grid_size_m: int = 250,
    field_ids: list[str] | None = None,
) -> go.Figure:
    """Render seasonal mean grid-cell values with the selected field outlines."""
    fig = go.Figure()
    observed = grid.copy()
    if field_ids is not None and not observed.empty:
        observed = observed.loc[observed.field_id.astype(str).isin({str(fid) for fid in field_ids})]
    if not observed.empty and {"longitude", "latitude", "seasonal_mean_ndvi"}.issubset(observed.columns):
        for column in ("longitude", "latitude", "seasonal_mean_ndvi", "pixel_observation_count", "scene_count"):
            if column in observed:
                observed[column] = pd.to_numeric(observed[column], errors="coerce")
        observed = observed.dropna(subset=["longitude", "latitude", "seasonal_mean_ndvi"])
        if not observed.empty and {"grid_x", "grid_y"}.issubset(observed.columns):
            cell_features = []
            cell_ids = []
            for idx, row in enumerate(observed.itertuples(index=False)):
                west, south = int(row.grid_x) * grid_size_m, int(row.grid_y) * grid_size_m
                east, north = west + grid_size_m, south + grid_size_m
                xs = [west, east, east, west, west]
                ys = [south, south, north, north, south]
                longitudes, latitudes = raster_transform("EPSG:6933", "EPSG:4326", xs, ys)
                cell_id = f"{row.field_id}:{idx}"
                cell_ids.append(cell_id)
                cell_features.append({
                    "type": "Feature",
                    "properties": {"cell_id": cell_id},
                    "geometry": {"type": "Polygon", "coordinates":[[
                        [float(lon), float(lat)] for lon, lat in zip(longitudes, latitudes)
                    ]]},
                })
            fig.add_trace(go.Choroplethmap(
                name="Seasonal NDVI grid",
                geojson={"type": "FeatureCollection", "features": cell_features},
                locations=cell_ids,
                z=observed.seasonal_mean_ndvi,
                featureidkey="properties.cell_id",
                customdata=observed[["field_id", "pixel_observation_count", "scene_count"]].to_numpy(),
                zmin=-1,
                zmax=1,
                colorscale=[[0, "#c96e50"], [0.5, "#e4cb83"], [1, "#438265"]],
                marker={"opacity": 0.88, "line": {"width": 0.2, "color": "rgba(255,255,255,0.5)"}},
                colorbar={"title": "Seasonal mean NDVI", "thickness": 12},
                hovertemplate=(
                    "Field: %{customdata[0]}<br>"
                    "Seasonal grid mean NDVI: %{z:.3f}<br>"
                    "Valid pixel observations: %{customdata[1]:.0f}<br>"
                    "Contributing scenes: %{customdata[2]:.0f}<extra></extra>"
                ),
            ))

    selected_ids = {str(fid) for fid in field_ids} if field_ids is not None else set()
    features = json.loads(json.dumps([
        feature for feature in geojson.get("features", [])
        if not selected_ids or str((feature.get("properties") or {}).get("field_id", "")) in selected_ids
    ]))
    if features:
        boundary_lons: list[float | None] = []
        boundary_lats: list[float | None] = []
        for feature in features:
            rings: list[list[list[float]]] = []
            _collect_geojson_rings((feature.get("geometry") or {}).get("coordinates", []), rings)
            for ring in rings:
                boundary_lons.extend([float(point[0]) for point in ring] + [None])
                boundary_lats.extend([float(point[1]) for point in ring] + [None])
        fig.add_trace(go.Scattermap(
            name="Field boundaries",
            lon=boundary_lons,
            lat=boundary_lats,
            mode="lines",
            line={"width": 1.5, "color": "#182923"},
            hoverinfo="skip",
        ))

    coords: list[list[float]] = []
    for feature in features:
        _collect_geojson_coords((feature.get("geometry") or {}).get("coordinates", []), coords)
    if not coords and not observed.empty and {"longitude", "latitude"}.issubset(observed.columns):
        coords = observed[["longitude", "latitude"]].dropna().values.tolist()
    if coords:
        lons = [point[0] for point in coords]
        lats = [point[1] for point in coords]
        lon_min, lon_max, lat_min, lat_max = min(lons), max(lons), min(lats), max(lats)
        center = {"lon": float((lon_min + lon_max) / 2), "lat": float((lat_min + lat_max) / 2)}
        extent = max(lon_max - lon_min, lat_max - lat_min)
        zoom = float(np.clip(np.log2(360 / max(extent * 1.35, 0.02)), 3, 16))
    else:
        center = {"lon": -93.5, "lat": 41.5}
        zoom = 8
    fig.update_layout(
        map={"style": "open-street-map", "center": center, "zoom": zoom},
        margin={"l": 0, "r": 0, "t": 5, "b": 0},
        height=475,
        paper_bgcolor="rgba(0,0,0,0)",
    )
    return fig


def _collect_geojson_coords(value: Any, coordinates: list[list[float]]) -> None:
    if isinstance(value, list) and value:
        if isinstance(value[0], (float, int)):
            coordinates.append(value[:2])
        else:
            for item in value:
                _collect_geojson_coords(item, coordinates)


def _collect_geojson_rings(value: Any, rings: list[list[list[float]]]) -> None:
    if not isinstance(value, list) or not value:
        return
    if isinstance(value[0], list) and value[0] and isinstance(value[0][0], (float, int)):
        rings.append(value)
        return
    for item in value:
        _collect_geojson_rings(item, rings)


def number_or_dash(value: Any, suffix: str = "", digits: int = 1) -> str:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "—"
    if not np.isfinite(value):
        return "—"
    return f"{value:,.{digits}f}{suffix}"


def follow_up_cues(frame: pd.DataFrame) -> pd.Series:
    score = pd.to_numeric(frame.get("soil_health_score", pd.Series(np.nan, index=frame.index)), errors="coerce")
    ndvi_column = "seasonal_mean_ndvi" if "seasonal_mean_ndvi" in frame else "ndvi_mean"
    ndvi = pd.to_numeric(frame.get(ndvi_column, pd.Series(np.nan, index=frame.index)), errors="coerce")
    return pd.Series(np.select(
        [score.lt(55) & ndvi.notna() & ndvi.lt(0.35), score.lt(55), ndvi.notna() & ndvi.lt(0.35)],
        ["Review soil + crop-health layers", "Review soil components", "Review crop-health coverage"],
        default="No single-metric flag",
    ), index=frame.index)


def main() -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--grower-slug", default="illinois-grower")
    args, _ = parser.parse_known_args()
    st.set_page_config(page_title="Row Crop Intelligence", page_icon="🌱", layout="wide")
    configure_plotly_theme()
    st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=DM+Serif+Display&display=swap');
    :root { --ink:#182923; --muted:#40534a; --green:#24513d; --paper:#f5f6ef; --line:#d5ddd3; }
    html, body, [class*="css"], button, input, textarea { font-family:'DM Sans',sans-serif; }
    .stApp { background:var(--paper); color:var(--ink); }
    .block-container { max-width:1480px; padding:1.55rem clamp(1rem,3vw,2.4rem) 2.5rem; }
    h1, h2, h3 { font-family:'DM Serif Display',serif; color:var(--ink); letter-spacing:-.015em; }
    h2 { font-size:1.7rem !important; margin-top:1.5rem !important; }
    h3 { font-size:1.38rem !important; }
    [data-testid="stMarkdownContainer"] p, [data-testid="stCaptionContainer"] { color:var(--muted); line-height:1.55; }
    [data-testid="stCaptionContainer"] { font-size:.88rem; }
    label, [data-testid="stWidgetLabel"] p { color:#263a30 !important; font-weight:600 !important; font-size:.94rem !important; }
    .hero { border-radius:20px; padding:clamp(22px,3vw,34px); color:#f8f7ef;
      background:linear-gradient(110deg,#183d30,#35654c 72%,#617b51); margin-bottom:16px; }
    .hero h1 { color:#fff; font-size:clamp(2rem,4vw,2.65rem); line-height:1.12; margin:0 0 8px; }
    .hero p { color:#f0f5ed; margin:0; font-size:1.03rem; line-height:1.55; }
    .context-line { color:#32473b; font-size:.94rem; font-weight:600; margin:.25rem 0 1rem; }
    .kpi { background:#fff; border:1px solid var(--line); border-radius:14px; padding:15px 16px; min-height:104px; box-shadow:0 2px 8px rgba(24,41,35,.035); }
    .kpi-label { color:#40534a; font-size:.82rem; font-weight:700; line-height:1.35; text-transform:uppercase; letter-spacing:.045em; }
    .kpi-value { color:#183d30; font-size:clamp(1.45rem,2vw,1.8rem); line-height:1.2; font-weight:700; margin-top:9px; }
    .coverage-card { background:#fff; border:1px solid var(--line); border-radius:11px; padding:11px 14px; min-height:68px; }
    .coverage-card span { display:block; color:#40534a; font-size:.8rem; font-weight:700; letter-spacing:.03em; text-transform:uppercase; }
    .coverage-card strong { display:block; color:#183d30; font-size:1.18rem; margin-top:4px; }
    .note { background:#e8efe3; border:1px solid #cbd9c7; border-left:4px solid #35654c; color:#263a30; padding:13px 16px; border-radius:8px; line-height:1.55; }
    [data-testid="stExpander"] { background:#fff; border:1px solid var(--line); border-radius:12px; }
    [data-testid="stSidebar"] { background:#edf1e8; }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h3 { color:#183d30; }
    button:focus-visible, a:focus-visible, input:focus-visible { outline:3px solid #b27819 !important; outline-offset:2px !important; }
    [data-testid="stDownloadButton"] button, [data-testid="stButton"] button { min-height:2.6rem; font-weight:600; }
    @media (max-width:760px) {
      .block-container { padding:1rem .85rem 2rem; }
      .hero { border-radius:15px; }
      h2 { font-size:1.45rem !important; }
      h3 { font-size:1.2rem !important; }
      .kpi { min-height:92px; padding:12px; }
      .kpi-label { font-size:.75rem; }
    }
    </style>
    """, unsafe_allow_html=True)

    try:
        runtime_root = get_root()
    except RuntimeError as exc:
        st.error(str(exc))
        st.stop()
    grower_dir = runtime_root / "growers"
    growers = visible_growers(grower_dir)
    if not growers:
        st.error(f"No growers found under {grower_dir}")
        st.stop()
    with st.sidebar:
        st.markdown("### 🌾 Field intelligence")
        st.caption("Choose a scope, then compare available evidence across fields.")
        if st.button("Reset filters", use_container_width=True, help="Return to the starting grower, all farms and fields, the default year, and soil map layer."):
            st.session_state["grower_filter"] = args.grower_slug if args.grower_slug in growers else growers[0]
            st.session_state["farm_filter"] = "All farms"
            st.session_state["field_filter"] = "All fields"
            st.session_state["analysis_year"] = None
            st.session_state["map_layer"] = "Soil intelligence score"
            st.rerun()
        st.markdown("#### 1 · Choose grower and scope")
        selected_grower = st.selectbox("Grower", growers, index=growers.index(args.grower_slug) if args.grower_slug in growers else 0, key="grower_filter")
    output_dir = runtime_root / "growers" / selected_grower / "derived" / "row-crop-intelligence"
    if not (output_dir / "field_summary.csv").exists():
        st.info("This grower's integrated data has not been built yet. Run `build_integrated_dataset.py --grower-slug " + selected_grower + "` and refresh this page.")
        st.stop()
    fields, years, monthly, geojson = load_data(str(runtime_root), selected_grower)
    if fields.empty:
        st.warning("No field records available for this grower.")
        st.stop()
    with st.sidebar:
        st.markdown("#### 2 · Set analysis")
        farm_options = ["All farms"] + sorted(fields.farm_slug.dropna().unique().tolist())
        if st.session_state.get("farm_filter") not in farm_options:
            st.session_state["farm_filter"] = "All farms"
        farm_filter = st.selectbox("Farm", farm_options, key="farm_filter")
        subset = fields if farm_filter == "All farms" else fields.loc[fields.farm_slug.eq(farm_filter)]
        field_options = ["All fields"] + sorted(subset.field_id.dropna().unique().tolist())
        if st.session_state.get("field_filter") not in field_options:
            st.session_state["field_filter"] = "All fields"
        field_labels = {
            str(row.field_id): field_option_label(row.field_id, row.crop, row.area_acres)
            for row in subset[["field_id", "crop", "area_acres"]].drop_duplicates("field_id").itertuples(index=False)
        }
        field_filter = st.selectbox("Field", field_options, key="field_filter", format_func=lambda value: value if value == "All fields" else field_labels.get(str(value), str(value)), help="Search by field ID, crop, or acreage. Choosing one field filters the map and field-specific summaries.")
        year_values = sorted(years.year.dropna().astype(int).unique().tolist()) if not years.empty else []
        default_year = 2023 if 2023 in year_values else (year_values[-1] if year_values else 2023)
        if st.session_state.get("analysis_year") not in year_values:
            st.session_state["analysis_year"] = default_year
        chosen_year = st.selectbox("Analysis year", year_values or [2023], key="analysis_year", help="Seasonal NDVI and weather use a fixed April 1–October 31 window.")
        st.markdown("#### 3 · Choose map layer")
        map_layers = ["Soil intelligence score", "Seasonal mean NDVI", "Seasonal NDVI grid", "Soil pH", "Organic matter (%)", "Available water storage (in)", "CEC (cmol(+)/kg)", "SSURGO clay (%)", "SSURGO sand (%)", "SoilGrids pH · 0–5 cm", "SoilGrids organic carbon · 0–5 cm", "SoilGrids nitrogen · 0–5 cm", "SoilGrids CEC · 0–5 cm", "SoilGrids clay · 0–5 cm", "SoilGrids sand · 0–5 cm", "Area (acres)"]
        map_layer = st.selectbox("Map layer", map_layers, key="map_layer", help="Choose the field-level measure used to color the map.")
        map_metric = {
            "Soil intelligence score": "soil_health_score",
            "Seasonal mean NDVI": "seasonal_mean_ndvi",
            "Soil pH": "avg_ph",
            "Organic matter (%)": "avg_om_pct",
            "Available water storage (in)": "total_aws_inches",
            "CEC (cmol(+)/kg)": "avg_cec",
            "SSURGO clay (%)": "avg_clay_pct",
            "SSURGO sand (%)": "avg_sand_pct",
            "SoilGrids pH · 0–5 cm": "soilgrids_ph_0_5cm",
            "SoilGrids organic carbon · 0–5 cm": "soilgrids_soc_0_5cm",
            "SoilGrids nitrogen · 0–5 cm": "soilgrids_nitrogen_0_5cm",
            "SoilGrids CEC · 0–5 cm": "soilgrids_cec_0_5cm",
            "SoilGrids clay · 0–5 cm": "soilgrids_clay_0_5cm",
            "SoilGrids sand · 0–5 cm": "soilgrids_sand_0_5cm",
            "Area (acres)": "area_acres",
        }.get(map_layer, "seasonal_mean_ndvi")

    farm_subset = subset.copy()
    if field_filter != "All fields":
        subset = farm_subset.loc[farm_subset.field_id.eq(field_filter)]
    year_rows = years.loc[years.year.eq(chosen_year)] if not years.empty and "year" in years else pd.DataFrame()
    display_frame = selected_metric_frame(farm_subset, years, chosen_year, "seasonal_mean_ndvi")
    # Older integrated outputs predate seasonal fields; retain a direct-raster
    # fallback until the builder is rerun, while new builds use field_year.csv.
    if "seasonal_mean_ndvi" not in years.columns:
        seasonal_geometries = selected_field_geometries(
            geojson, farm_subset, farm_subset.field_id.dropna().astype(str).tolist(),
        )
        fallback_summary = load_field_seasonal_ndvi(
            str(runtime_root), selected_grower, seasonal_geometries, chosen_year,
        )
        if not fallback_summary.empty:
            display_frame = display_frame.drop(
                columns=[column for column in fallback_summary if column != "field_id"], errors="ignore",
            ).merge(fallback_summary, on="field_id", how="left")
    if field_filter != "All fields":
        display_frame = display_frame.loc[display_frame.field_id.eq(field_filter)]

    st.markdown(f"""
    <div class="hero"><h1>Row Crop Intelligence</h1>
    <p>One grower · {selected_grower.replace('-', ' ').title()} · A field-first view of crop health, soil, and weather</p></div>
    """, unsafe_allow_html=True)
    scope_label = "All farms" if farm_filter == "All farms" else farm_filter
    field_label = "All fields" if field_filter == "All fields" else field_filter
    st.markdown(
        f'<div class="context-line">Current view: {selected_grower.replace("-", " ").title()} · {scope_label} · {field_label} · {chosen_year} · Seasonal window: April 1–October 31</div>',
        unsafe_allow_html=True,
    )
    with st.expander("How to use this dashboard", expanded=False):
        st.markdown(
            "1. Choose a grower, farm, field, and year in the sidebar. "
            "2. Use the map layer selector to explore spatial patterns; select a tab for soil, weather, crop trends, or the field register. "
            "3. Use chart hover details and coverage counts to check the evidence before comparing fields. "
            "Gray map areas and unavailable table values mean source coverage is missing—not zero or poor field performance."
        )
    st.caption("Decision support from available pipeline outputs. Seasonal NDVI and weather use a fixed April 1–October 31 window because field-level planting and harvest dates are unavailable.")

    total_acres = pd.to_numeric(subset.area_acres, errors="coerce").sum(min_count=1)
    avg_ndvi = pd.to_numeric(display_frame.get("seasonal_mean_ndvi"), errors="coerce").mean() if "seasonal_mean_ndvi" in display_frame else np.nan
    kpi_year_rows = year_rows.loc[year_rows.field_id.isin(subset.field_id)] if not year_rows.empty else year_rows
    kpi_weather = seasonal_monthly_weather(monthly, subset.field_id.astype(str).tolist(), chosen_year)
    if "PRECTOTCORR" in kpi_weather and not kpi_weather.empty:
        kpi_weather["PRECTOTCORR"] = pd.to_numeric(kpi_weather["PRECTOTCORR"], errors="coerce")
        field_precip = kpi_weather.groupby("field_id")["PRECTOTCORR"].sum(min_count=1)
        precip = field_precip.mean()
    else:
        precip = np.nan
    ph = pd.to_numeric(subset.avg_ph, errors="coerce").mean()
    score = pd.to_numeric(subset.soil_health_score, errors="coerce").mean()
    risk_count = int((pd.to_numeric(subset.soil_health_score, errors="coerce") < 55).sum())
    coverage = selection_coverage(subset, display_frame, monthly, chosen_year)
    coverage_cols = st.columns(4)
    coverage_items = [
        ("Fields in view", f"{coverage['field_count']}"),
        ("Seasonal NDVI", f"{coverage['seasonal_ndvi_fields']} / {coverage['field_count']} fields"),
        ("Weather", f"{coverage['weather_fields']} / {coverage['field_count']} fields"),
        ("Soil score", f"{coverage['soil_score_fields']} / {coverage['field_count']} fields"),
    ]
    for column, (label, value) in zip(coverage_cols, coverage_items):
        column.markdown(f'<div class="coverage-card"><span>{label}</span><strong>{value}</strong></div>', unsafe_allow_html=True)
    st.caption(f"Seasonal imagery scenes in this view: {coverage['seasonal_scene_count']:,}. Counts indicate source availability, not data quality or field condition.")
    kpis = [
        ("Fields", f"{subset.field_id.nunique():,}", "Number of fields in the current selection."),
        ("Total area", number_or_dash(total_acres, " ac", 0), "Sum of mapped field acreage in the current selection."),
        (f"Seasonal mean NDVI · {chosen_year}", number_or_dash(avg_ndvi, "", 2), "Field-masked valid NDVI pixels from dated scenes, April 1–October 31."),
        (f"Season rain · {chosen_year}", number_or_dash(precip, " mm", 0), "Mean field-level precipitation total during April–October from monthly NASA POWER records."),
        ("Mean soil pH", number_or_dash(ph, "", 2), "Mean SSURGO soil pH among selected fields with a value."),
        ("Mean soil index", number_or_dash(score, " / 100", 0), "Coverage-aware screening heuristic; not a certified soil-health score."),
    ]
    cols = st.columns(6)
    for col, (label, value, help_text) in zip(cols, kpis):
        col.markdown(f'<div class="kpi" title="{help_text}"><div class="kpi-label">{label}</div><div class="kpi-value">{value}</div></div>', unsafe_allow_html=True)

    available_ndvi = display_frame.dropna(subset=["seasonal_mean_ndvi"]) if "seasonal_mean_ndvi" in display_frame else pd.DataFrame()
    if not available_ndvi.empty:
        low_ndvi = available_ndvi.loc[pd.to_numeric(available_ndvi.seasonal_mean_ndvi, errors="coerce").idxmin()]
        high_ndvi = available_ndvi.loc[pd.to_numeric(available_ndvi.seasonal_mean_ndvi, errors="coerce").idxmax()]
        ndvi_message = (
            f"For {chosen_year}, seasonal mean NDVI spans {low_ndvi.field_id} "
            f"({float(low_ndvi.seasonal_mean_ndvi):.2f}) to {high_ndvi.field_id} "
            f"({float(high_ndvi.seasonal_mean_ndvi):.2f}) across {len(available_ndvi)} fields with in-window imagery."
        )
    else:
        ndvi_message = f"No seasonal NDVI observations are available for {chosen_year} in this selection; absence is not a low crop-health result."
    soil_available = subset.dropna(subset=["soil_health_score"])
    if not soil_available.empty:
        low_soil = soil_available.loc[pd.to_numeric(soil_available.soil_health_score, errors="coerce").idxmin()]
        soil_message = (
            f"Soil index coverage is {len(soil_available)} of {len(subset)} fields; "
            f"{low_soil.field_id} is lowest among scored fields ({low_soil.soil_health_score:.0f}/100)."
        )
    else:
        soil_message = f"No soil-index components are available for {selected_grower}; use crop and weather views without interpreting soil as zero."
    st.markdown(
        f"<div class='note'><b>What stands out:</b> {ndvi_message} {soil_message} "
        "These are coverage-limited comparisons, not diagnoses. Review source layers and field records before acting.</div>",
        unsafe_allow_html=True,
    )

    st.markdown("## Field conditions in context")
    left, right = st.columns([1.13, 0.87], gap="large")
    with left:
        map_title = f"{map_layer} · {chosen_year}" if map_metric == "seasonal_mean_ndvi" else map_layer
        st.markdown(f"#### Field map · {map_title}")
        if st.button("↺ Reset map to farm extent", key="reset_field_map"):
            st.session_state["field_map_view_version"] = st.session_state.get("field_map_view_version", 0) + 1
            st.rerun()
        if map_layer == "Seasonal NDVI grid":
            st.caption("Each 250 m grid cell shows the mean of valid, field-masked pixels across April 1–October 31 scenes. Hover a cell for its pixel-observation and contributing-scene counts; missing cells are not assigned zero.")
        else:
            st.caption("Scroll or pinch to zoom; drag to pan. Reset returns to the current field selection.")
        with st.expander("Map legend and interaction help"):
            st.markdown(
                f"**Color layer:** {map_layer}{' for ' + str(chosen_year) if map_metric == 'seasonal_mean_ndvi' else ''}. "
                "Colors show relative measured values for this selection. Gray means unavailable, not zero. "
                "Hover a field for details; scroll/pinch to zoom and drag to pan. Use the reset button to restore the selected fields' extent."
            )
        map_frame = selected_metric_frame(subset, years, chosen_year, "seasonal_mean_ndvi")
        if "seasonal_mean_ndvi" not in years.columns and "seasonal_mean_ndvi" in display_frame:
            map_frame = map_frame.drop(
                columns=[column for column in display_frame if column.startswith("seasonal_")],
                errors="ignore",
            ).merge(
                display_frame[[column for column in display_frame if column == "field_id" or column.startswith("seasonal_")]],
                on="field_id", how="left",
            )
        try:
            map_key = f"field_map_{st.session_state.get('field_map_view_version', 0)}"
            if map_layer == "Seasonal NDVI grid":
                grid_fields = map_frame.field_id.astype(str).tolist()
                grid_geometries = selected_field_geometries(geojson, farm_subset, grid_fields)
                with st.spinner(f"Building seasonal NDVI grid for {chosen_year}…"):
                    ndvi_grid = load_field_seasonal_ndvi_grid(
                        str(runtime_root), selected_grower, grid_geometries, chosen_year,
                    )
                if ndvi_grid.empty:
                    st.info(f"No valid in-window NDVI pixels are available to build a grid for {chosen_year} in this field selection.")
                else:
                    st.plotly_chart(
                        render_seasonal_ndvi_grid_map(ndvi_grid, geojson, field_ids=grid_fields),
                        width="stretch", config=map_interaction_config(), key=map_key,
                    )
                    st.caption(f"Grid contains {len(ndvi_grid):,} observed 250 m cells from {int(ndvi_grid.scene_count.sum()):,} field-scene contributions. Cells without valid observations are omitted rather than colored as zero.")
            else:
                st.plotly_chart(render_map(map_frame, geojson, map_metric), width="stretch", config=map_interaction_config(), key=map_key)
                st.caption("Field colors show relative values for the selected layer. Gray fields have no observation for that layer/year; they are not zero or low values.")
        except Exception as exc:
            st.warning(f"Could not render map layer: {exc}")
    with right:
        st.markdown("#### Field performance ranking")
        ranking_metric = "seasonal_mean_ndvi" if display_frame.get("seasonal_mean_ndvi", pd.Series(dtype=float)).notna().any() else "soil_health_score"
        rank_values = pd.to_numeric(display_frame.get(ranking_metric), errors="coerce")
        rank_frame = display_frame.assign(_rank=rank_values).dropna(subset=["_rank"]).sort_values("_rank")
        if rank_frame.empty:
            st.info("No NDVI or soil score coverage is available for this selection.")
        else:
            rank_label = "Seasonal mean NDVI" if ranking_metric == "seasonal_mean_ndvi" else "Soil intelligence score"
            fig = px.bar(rank_frame, x="_rank", y="field_id", orientation="h", color="_rank", color_continuous_scale=["#c96e50", "#e4cb83", "#438265"], labels={"_rank": rank_label, "field_id": "Field"})
            fig.update_layout(height=390, margin={"l": 5, "r": 10, "t": 15, "b": 20}, coloraxis_showscale=False, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            st.caption(f"Ranked by {rank_label.lower()}; only fields with a measured value are shown.")

    tab_soil, tab_weather, tab_water, tab_crop, tab_table = st.tabs(["Soil & sustainability", "Weather & climate", "Water balance", "Crop health & rotation", "Field register"])
    with tab_soil:
        st.markdown("### Soil variability and field intelligence")
        st.caption(f"Scored components are available for {subset.soil_health_score.notna().sum()} of {len(subset)} selected fields. Compare source coverage before interpreting the index.")
        soil_left, soil_right = st.columns(2, gap="large")
        with soil_left:
            soil_options = ["avg_ph", "avg_om_pct", "avg_cec", "total_aws_inches", "soilgrids_ph_0_5cm", "soilgrids_soc_0_5cm", "soilgrids_nitrogen_0_5cm", "soilgrids_cec_0_5cm", "soilgrids_clay_0_5cm", "soilgrids_sand_0_5cm"]
            soil_col = st.selectbox("Compare soil indicator", soil_options, format_func=metric_label, key="soil_metric")
            soil_frame = subset.dropna(subset=[soil_col]).sort_values(soil_col)
            if soil_frame.empty:
                st.info("No soil summary is available for this grower/farm selection.")
            else:
                fig = px.bar(soil_frame, x=soil_col, y="field_id", orientation="h", color=soil_col, color_continuous_scale=["#e3c985", "#73925e", "#315c4a"], labels={soil_col: metric_label(soil_col), "field_id": "Field"}, hover_data=["drainage_class", "dominant_soil"])
                fig.update_layout(height=360, margin={"l": 5, "r": 5, "t": 10, "b": 20}, coloraxis_showscale=False, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        with soil_right:
            st.markdown("#### Soil intelligence score")
            score_frame = subset.dropna(subset=["soil_health_score"]).sort_values("soil_health_score")
            if score_frame.empty:
                st.info("Soil components are not available for scoring in this selection.")
            else:
                fig = px.bar(score_frame, x="soil_health_score", y="field_id", orientation="h", color="soil_health_score", color_continuous_scale=["#c96e50", "#e4cb83", "#438265"], range_color=[0, 100], labels={"soil_health_score": "Screening score (0–100)", "field_id": "Field"})
                fig.update_layout(height=360, margin={"l": 5, "r": 5, "t": 10, "b": 20}, coloraxis_showscale=False, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            st.markdown("<div class='note'><b>How to read this:</b> the 0–100 screening index combines available organic matter, pH proximity to 6.5, available water capacity, CEC, and drainage. It averages only components present. It is not a certified soil-health test, and it does not directly measure nutrient sufficiency or yield potential.</div>", unsafe_allow_html=True)
        risk = subset.loc[pd.to_numeric(subset.soil_health_score, errors="coerce").lt(55)] if "soil_health_score" in subset else pd.DataFrame()
        if not risk.empty:
            st.warning(f"{len(risk)} selected field(s) have a lower screening score (<55). Consider reviewing the underlying soil components and field records before prioritizing follow-up.")
        else:
            st.caption("No selected fields fall below the illustrative 55-point screening threshold; this is not an agronomic pass/fail boundary.")

    with tab_weather:
        st.markdown("### Seasonal weather conditions")
        if monthly.empty:
            st.info("Monthly weather data are not available for this selection.")
        else:
            weather_fields = farm_subset.field_id.tolist()
            weather_subset = seasonal_monthly_weather(monthly, weather_fields, chosen_year)
            if field_filter != "All fields":
                weather_subset = weather_subset.loc[weather_subset.field_id.eq(field_filter)]
            if weather_subset.empty:
                st.info(f"No monthly weather records for {chosen_year} in this selection.")
            else:
                weather_subset["month_name"] = weather_subset.month.map(lambda m: pd.Timestamp(2000, int(m), 1).strftime("%b"))
                wx_left, wx_right = st.columns(2, gap="large")
                with wx_left:
                    weather_metric = "PRECTOTCORR"
                    if weather_subset[weather_metric].notna().any():
                        if field_filter == "All fields":
                            agg = weather_subset.groupby(["month", "month_name"], as_index=False)[weather_metric].mean()
                            title = "Mean monthly precipitation across selected fields"
                            fig = px.bar(agg, x="month_name", y=weather_metric, labels={"month_name": "Month", weather_metric: "Precipitation (mm)"}, title=title, color_discrete_sequence=[COLORS["green"]])
                        else:
                            agg = weather_subset.groupby(["month", "month_name"], as_index=False)[weather_metric].sum()
                            fig = px.bar(agg, x="month_name", y=weather_metric, labels={"month_name": "Month", weather_metric: "Precipitation (mm)"}, title=f"Monthly precipitation · {field_filter}", color_discrete_sequence=[COLORS["green"]])
                        fig.update_layout(height=350, margin={"l": 10, "r": 10, "t": 50, "b": 15}, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
                with wx_right:
                    temp_column = "T2M"
                    if weather_subset[temp_column].notna().any():
                        agg = weather_subset.groupby(["month", "month_name"], as_index=False)[temp_column].mean()
                        fig = px.line(agg, x="month_name", y=temp_column, markers=True, labels={"month_name": "Month", temp_column: "Mean temperature (°C)"}, title="Mean monthly temperature", color_discrete_sequence=[COLORS["red"]])
                        fig.update_layout(height=350, margin={"l": 10, "r": 10, "t": 50, "b": 15}, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
                st.caption("Weather uses the same fixed April 1–October 31 seasonal window as NDVI. NASA POWER is grid/centroid data, not a field sensor; fields sharing a grid should not be treated as independent microclimates.")

    with tab_water:
        st.markdown("### Screening water balance by field")
        st.caption(
            "Daily bucket simulation for April 1–October 31. It combines NASA POWER precipitation, "
            "FAO-56 Penman–Monteith reference ET estimates, generic corn/soybean crop-coefficient curves, "
            "and SSURGO available water storage. This is not a calibrated irrigation recommendation."
        )
        with st.container(border=True):
            st.markdown("#### Assumptions used for these estimates")
            assumption_cols = st.columns(3)
            assumption_cols[0].markdown(
                "**Starting soil water**  \n"
                f"{WATER_BALANCE_INITIAL_STORAGE_FRACTION:.0%} of SSURGO available-water capacity on April 1."
            )
            assumption_cols[1].markdown(
                "**Effective rainfall**  \n"
                f"{WATER_BALANCE_EFFECTIVE_PRECIP_FRACTION:.0%} of daily precipitation enters the bucket."
            )
            assumption_cols[2].markdown(
                "**Low-storage flag**  \n"
                f"Storage below {WATER_BALANCE_LOW_STORAGE_THRESHOLD:.0%} of capacity; an illustrative model flag, not confirmed crop stress."
            )
            st.caption(
                "The fixed April 1–October 31 season uses generic, date-based corn/soybean Kc curves—not actual planting, "
                "emergence, rooting, or maturity dates. SSURGO total AWS is treated as the whole root-zone capacity. "
                "No irrigation, runoff, or snowmelt is modeled; precipitation above bucket capacity drains. "
                "Weather gaps make storage unknown from that day onward. NASA POWER is gridded weather, and FAO-56 Penman–Monteith ET₀ "
                "is an estimate rather than a locally calibrated reference-ET measurement. Use outputs for screening only, "
                "not as measured soil moisture, crop diagnosis, or irrigation advice."
            )
        water_ids = subset.field_id.astype(str).tolist()
        weather_pairs = tuple(
            (str(row.farm_slug), str(row.field_id))
            for row in subset[["farm_slug", "field_id"]].drop_duplicates().itertuples(index=False)
        )
        with st.spinner("Simulating the selected fields…"):
            water_weather = load_daily_weather(str(runtime_root), selected_grower, weather_pairs, chosen_year)
        latitude_by_field = field_latitudes_from_geojson(geojson)
        water_fields = subset.copy()
        water_fields["latitude"] = water_fields.field_id.astype(str).map(latitude_by_field)
        water_series, water_summary = simulate_selection_water_balance(
            water_weather, water_fields, water_ids, year=chosen_year,
        )

        modeled = water_summary.loc[water_summary["complete_season"].fillna(False).astype(bool)] if not water_summary.empty and "complete_season" in water_summary else pd.DataFrame()
        if modeled.empty:
            st.info(
                "Water balance is unavailable for this selection. Each field needs a supported crop label, "
                "positive SSURGO available-water storage, and daily precipitation, temperature, humidity, "
                "wind, and solar-radiation coverage. "
                "Missing inputs are not treated as zero."
            )
        else:
            seasonal_deficit = pd.to_numeric(modeled.seasonal_deficit_mm, errors="coerce").mean()
            stress_fields = int(pd.to_numeric(modeled.stress_days, errors="coerce").fillna(0).gt(0).sum())
            peak_deficit = pd.to_numeric(modeled.max_deficit_mm, errors="coerce").max()
            water_kpis = [
                ("Modeled fields", f"{len(modeled)} / {len(subset)}"),
                ("Mean seasonal unmet ET", number_or_dash(seasonal_deficit, " mm", 0)),
                ("Fields below 20% storage", f"{stress_fields}"),
                ("Largest daily unmet ET", number_or_dash(peak_deficit, " mm", 1)),
            ]
            water_cols = st.columns(4)
            for column, (label, value) in zip(water_cols, water_kpis):
                column.markdown(f'<div class="coverage-card"><span>{label}</span><strong>{value}</strong></div>', unsafe_allow_html=True)

            chart_left, chart_right = st.columns(2, gap="large")
            with chart_left:
                storage_series = water_series.loc[water_series.field_id.astype(str).isin(water_ids)] if not water_series.empty else water_series
                if storage_series.empty:
                    st.info("No daily storage trajectories can be shown because required weather inputs are unavailable.")
                else:
                    st.plotly_chart(water_storage_timeseries_figure(storage_series), width="stretch", config={"displayModeBar": False})
                    st.caption("Shading marks the model's lowest 20% storage band only; it is not a validated crop-stress threshold. Gaps indicate missing required inputs.")
            with chart_right:
                if water_series.empty:
                    st.info("No daily precipitation/ET comparison is available.")
                else:
                    st.plotly_chart(water_inputs_figure(water_series), width="stretch", config={"displayModeBar": False})
                    st.caption("ET₀ is FAO-56 Penman–Monteith (grass reference); ETc = ET₀ × generic date-based crop coefficient. Lines and precipitation show the selected-field mean.")

            st.plotly_chart(water_deficit_ranking_figure(modeled), width="stretch", config={"displayModeBar": False})
            summary_columns = [
                "field_id", "seasonal_precip_mm", "seasonal_etc_mm",
                "seasonal_deficit_mm", "max_deficit_mm", "stress_days",
                "drainage_days", "end_storage_pct", "valid_days",
            ]
            st.dataframe(
                modeled[summary_columns].rename(columns={
                    "field_id": "Field",
                    "seasonal_precip_mm": "Precipitation (mm)",
                    "seasonal_etc_mm": "Estimated crop ET (mm)",
                    "seasonal_deficit_mm": "Unmet ET (mm)",
                    "max_deficit_mm": "Max daily unmet ET (mm)",
                    "stress_days": "Low-storage days",
                    "drainage_days": "Drainage days",
                    "end_storage_pct": "End storage (%)",
                    "valid_days": "Valid days",
                }),
                hide_index=True,
                width="stretch",
            )
            with st.expander("Model assumptions and interpretation"):
                st.markdown(
                    "- **Season:** fixed April 1–October 31 because field-specific planting and harvest dates are unavailable.\n"
                    "- **ET0:** FAO-56 Penman–Monteith grass-reference estimate from NASA POWER temperature, mean relative humidity, 10 m wind adjusted to 2 m, and all-sky shortwave radiation. Clear-sky radiation uses a zero-elevation approximation and the psychrometric constant uses standard sea-level pressure because field elevation is unavailable. Missing required inputs make ET₀ unavailable; there is no temperature-only fallback.\n"
                    "- **Crop demand:** generic corn and soybean coefficients rise, peak, and decline through the fixed season. The curve is not tied to observed crop stage. Other crop labels are not simulated.\n"
                    "- **Soil bucket:** SSURGO `total_aws_inches` is treated as the total available root-zone water capacity; initial storage is 50% of capacity.\n"
                    f"- **Water inputs:** {WATER_BALANCE_EFFECTIVE_PRECIP_FRACTION:.0%} of precipitation is treated as effective; excess above capacity is shown as drainage. Unmet ET is counted as deficit, storage is limited to 0–100%, and storage below {WATER_BALANCE_LOW_STORAGE_THRESHOLD:.0%} is an illustrative low-storage flag—not a calibrated stress threshold.\n"
                    "- **Limits:** no irrigation, runoff, snowmelt, observed rooting depth, or field-calibrated coefficients are represented. The 50% initial-storage assumption may be too low after a wet spring and can increase modeled deficits. Treat outputs as comparative screening estimates, not measured soil moisture, diagnosed crop stress, or irrigation advice. Missing daily inputs make that day and subsequent bucket state unavailable rather than assuming zero."
                )
            if len(modeled) < len(subset):
                unavailable = sorted(set(subset.field_id.astype(str)) - set(modeled.field_id.astype(str)))
                st.warning(f"Simulation unavailable for {len(unavailable)} selected field(s) because required soil, crop, or daily weather inputs were missing or unsupported: {', '.join(unavailable)}")

    with tab_crop:
        st.markdown("### Seasonal field trends and crop rotation")
        trend_options = sorted(farm_subset.field_id.dropna().astype(str).unique().tolist())
        if field_filter != "All fields":
            trend_options = [field_filter] if field_filter in trend_options else []
        trend_fields = st.multiselect(
            "Fields to compare",
            options=trend_options,
            default=trend_options,
            key=f"seasonal_trend_fields_{selected_grower}_{farm_filter}_{field_filter}",
            help="Choose one or more fields from the current grower and farm selection.",
        )
        st.markdown("#### Seasonal distributions across selected fields")
        dist_left, dist_right = st.columns(2, gap="large")
        ndvi_geometries = selected_field_geometries(geojson, farm_subset, trend_fields)
        ndvi_rows = load_field_ndvi_pixels(str(runtime_root), selected_grower, ndvi_geometries, chosen_year)
        with dist_left:
            st.markdown(f"##### Seasonal NDVI pixels · {chosen_year}")
            ndvi_count = int(ndvi_rows["ndvi_pixel"].notna().sum()) if "ndvi_pixel" in ndvi_rows else 0
            ndvi_total = len(trend_fields)
            if ndvi_count == 0:
                st.info(f"No valid NDVI pixels from April 1–October 31 are available for the selected fields in {chosen_year}.")
            else:
                fig = field_distribution_figure(
                    ndvi_rows,
                    "ndvi_pixel",
                    "Seasonal NDVI pixel value",
                    f"Seasonal NDVI pixel distribution · {chosen_year}",
                    y_range=(0, 1),
                )
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
                fields_with_pixels = ndvi_rows.field_id.nunique()
                st.caption(f"Seasonal values use valid satellite pixels acquired April 1–October 31 and masked to each field boundary. {fields_with_pixels}/{ndvi_total} selected fields have in-window coverage; {ndvi_count:,} pixels shown (up to 2,000 sampled per scene for responsiveness). Whiskers use 1.5×IQR; nodata/invalid pixels are excluded. Actual planting and harvest dates are unavailable. NDVI is a greenness proxy, not a direct yield or crop-stress measurement.")

        daily_weather_metrics = {
            "Daily precipitation (mm)": "PRECTOTCORR",
            "Daily mean temperature (°C)": "T2M",
            "Daily maximum temperature (°C)": "T2M_MAX",
            "Daily minimum temperature (°C)": "T2M_MIN",
            "Daily relative humidity (%)": "RH2M",
            "Daily wind speed (m/s)": "WS10M",
            "Daily solar radiation (MJ/m²/day)": "ALLSKY_SFC_SW_DWN",
        }
        weather_label = st.selectbox(
            "Daily weather measure",
            list(daily_weather_metrics),
            key="daily_weather_metric",
            help="NDVI and weather use the same fixed seasonal window: April 1–October 31 for the selected year. Actual planting and harvest dates are unavailable.",
        )
        weather_metric = daily_weather_metrics[weather_label]
        selected_pairs = tuple(
            (str(row.farm_slug), str(row.field_id))
            for row in farm_subset.loc[farm_subset.field_id.astype(str).isin(trend_fields), ["farm_slug", "field_id"]].drop_duplicates().itertuples(index=False)
        )
        weather_rows = load_daily_weather(str(runtime_root), selected_grower, selected_pairs, chosen_year)
        with dist_right:
            st.markdown(f"##### {weather_label}")
            weather_count = int(weather_rows[weather_metric].notna().sum()) if weather_metric in weather_rows else 0
            weather_total = len(trend_fields)
            if weather_count == 0:
                st.info(f"No daily {weather_label.lower()} observations are available for the estimated growing season in {chosen_year}.")
            else:
                fig = field_distribution_figure(
                    weather_rows,
                    weather_metric,
                    weather_label,
                    f"Seasonal daily {weather_label.lower()} distribution by field · {chosen_year}",
                )
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
                fields_with_values = weather_rows.loc[weather_rows[weather_metric].notna(), "field_id"].nunique()
                st.caption(f"Seasonal values use the same fixed April 1–October 31 window as NDVI; actual planting and harvest dates are unavailable. Each box summarizes daily observations for one field; {fields_with_values}/{weather_total} selected fields have values ({weather_count:,} daily observations). Boxes show Q1, median (Q2), and Q3; whiskers extend to 1.5×IQR, with outliers beyond. Missing days are excluded. NASA POWER values are grid/centroid estimates, not field sensors.")

        st.markdown("#### Field-level growing-season time series")
        if not trend_fields:
            st.info("Select at least one field above to display its NDVI, weather, and GDD time series.")
        else:
            ndvi_series = load_field_ndvi_timeseries(
                str(runtime_root), selected_grower, ndvi_geometries, chosen_year,
            )
            series_left, series_right = st.columns(2, gap="large")
            with series_left:
                if ndvi_series.empty:
                    st.info(f"No dated field-masked NDVI scenes are available in the estimated April 1–October 31 window for {chosen_year}.")
                else:
                    st.plotly_chart(
                        ndvi_timeseries_figure(ndvi_series), width="stretch",
                        config={"displayModeBar": False},
                    )
                    st.caption("Seasonal window: April 1–October 31. Points are available satellite acquisition dates, not daily NDVI. Each point is the median of valid pixels inside the field boundary; gaps are not interpolated. Actual planting and harvest dates are unavailable.")
            with series_right:
                if weather_rows.empty or weather_metric not in weather_rows or weather_rows[weather_metric].notna().sum() == 0:
                    st.info(f"No daily {weather_label.lower()} time series are available for the selected fields in {chosen_year}.")
                else:
                    st.plotly_chart(
                        weather_timeseries_figure(
                            weather_rows, weather_metric, weather_label,
                            f"Seasonal {weather_label.lower()} by date · {chosen_year}",
                        ),
                        width="stretch", config={"displayModeBar": False},
                    )
                    st.caption("Daily NASA POWER grid/centroid estimates; missing observations appear as gaps.")

            gdd_rows = add_gdd_columns(weather_rows)
            if gdd_rows.empty or gdd_rows["daily_gdd10"].notna().sum() == 0:
                st.info(f"Daily GDD cannot be calculated because daily mean temperature is unavailable for the selected fields in {chosen_year}.")
            else:
                st.plotly_chart(
                    gdd_timeseries_figure(gdd_rows), width="stretch",
                    config={"displayModeBar": False},
                )
                st.caption("Estimated simple GDD uses max(T2M − 10°C, 0) per day and a running sum from April 1. This is a weather-derived estimate, not a crop-specific phenology model; missing daily temperatures remain gaps and are not treated as zero.")

        st.markdown("#### Crop rotation context")
        rotation = subset.dropna(subset=["rotation_sequence"]) if "rotation_sequence" in subset else pd.DataFrame()
        if rotation.empty:
            st.info("Crop rotation summaries are unavailable for this selection.")
        else:
            st.dataframe(rotation[["field_id", "rotation_sequence", "predicted_next_crop", "rotation_confidence"]].rename(columns={"field_id": "Field", "rotation_sequence": "Observed sequence", "predicted_next_crop": "Heuristic outlook", "rotation_confidence": "Confidence"}), hide_index=True, width="stretch")
            st.caption("Rotation and next-crop outlook are derived from historical crop classification; they are not planting records or grower plans.")

    with tab_table:
        st.markdown("### Field register and follow-up cues")
        st.caption("Use this table to review field metrics alongside source coverage. Follow-up cues are screening prompts, not prescriptions.")
        table = subset.copy()
        if "seasonal_mean_ndvi" in display_frame:
            ndvi_map = display_frame.set_index("field_id").seasonal_mean_ndvi
            table["seasonal_mean_ndvi"] = table.field_id.map(ndvi_map)
        score_values = pd.to_numeric(table.soil_health_score, errors="coerce")
        ndvi_values = pd.to_numeric(table.get("seasonal_mean_ndvi"), errors="coerce")
        table["Follow-up cue"] = follow_up_cues(table)
        show_cols = ["field_id", "crop", "county", "area_acres", "seasonal_mean_ndvi", "avg_ph", "avg_om_pct", "soilgrids_ph_0_5cm", "soilgrids_soc_0_5cm", "soilgrids_nitrogen_0_5cm", "soil_health_score", "drainage_class", "Follow-up cue"]
        show_cols = [col for col in show_cols if col in table]
        display_table = table[show_cols].rename(columns={"field_id": "Field", "crop": "CDL crop", "county": "County", "area_acres": "Acres", "seasonal_mean_ndvi": f"Seasonal mean NDVI · {chosen_year}", "avg_ph": "SSURGO pH", "avg_om_pct": "SSURGO OM (%)", "soilgrids_ph_0_5cm": "SoilGrids pH (0–5 cm)", "soilgrids_soc_0_5cm": "SoilGrids organic carbon (hg/cdm³)", "soilgrids_nitrogen_0_5cm": "SoilGrids nitrogen (g/kg)", "soil_health_score": "SSURGO index", "drainage_class": "SSURGO drainage"})
        st.dataframe(
            display_table, hide_index=True, width="stretch",
            column_config={
                "Acres": st.column_config.NumberColumn(format="%.1f"),
                f"Seasonal mean NDVI · {chosen_year}": st.column_config.NumberColumn(format="%.3f", help="Mean of valid field-masked pixels across dated scenes in the fixed seasonal window."),
                "SSURGO pH": st.column_config.NumberColumn(format="%.2f"),
                "SSURGO OM (%)": st.column_config.NumberColumn(format="%.2f"),
                "SSURGO index": st.column_config.NumberColumn(format="%.0f"),
            },
        )
        csv_bytes = display_table.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Download current field register (CSV)", csv_bytes,
            file_name=f"{selected_grower}-{chosen_year}-field-register.csv",
            mime="text/csv", help="Downloads the currently filtered fields and displayed columns.",
        )
        st.caption(f"Fields with soil score below 55: {risk_count}. Cues are screening flags for review, not prescriptions. A missing value means the relevant source was unavailable.")

    st.markdown("---")
    st.caption(f"Runtime-derived dataset: `{output_dir}` · soil index values available: {subset.soil_health_score.notna().sum()} / {len(subset)} fields · seasonal NDVI available for {display_frame.seasonal_mean_ndvi.notna().sum() if 'seasonal_mean_ndvi' in display_frame else 0} / {len(display_frame)} selected fields (fixed April 1–October 31 window).")


if __name__ == "__main__":
    main()
