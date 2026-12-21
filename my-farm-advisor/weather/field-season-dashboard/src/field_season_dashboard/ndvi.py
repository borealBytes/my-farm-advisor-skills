"""Field-boundary-masked Sentinel-2 NDVI extraction and observation summaries."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask

from .constants import (
    DEFAULT_MIN_VALID_FRACTION,
    NDVI_CHANGE_THRESHOLD,
    NDVI_VALID_MAX,
    NDVI_VALID_MIN,
    growing_season_bounds,
)
from .inputs import InputValidationError


def load_field_boundary(path: Path, field_slug: str) -> gpd.GeoDataFrame:
    """Load and validate the field boundary polygon."""
    if not path.exists():
        raise InputValidationError(f"Field boundary not found: {path}")
    gdf = gpd.read_file(path)
    if gdf.empty or gdf.geometry.isna().all():
        raise InputValidationError(f"Field boundary has no geometry: {path}")
    if not bool(gdf.geometry.is_valid.all()):
        raise InputValidationError(f"Field boundary contains invalid geometry: {path}")
    if bool(gdf.geometry.is_empty.any()):
        raise InputValidationError(f"Field boundary contains empty geometry: {path}")
    if "field_id" in gdf.columns:
        values = {str(v) for v in gdf["field_id"].dropna().tolist()}
        if values and field_slug not in values:
            raise InputValidationError(
                f"Boundary {path} field_id values {sorted(values)} do not include {field_slug!r}"
            )
    return gdf


def _load_sentinel_manifest(manifest_path: Path, year: int) -> dict[str, Any]:
    if not manifest_path.exists():
        raise InputValidationError(f"Sentinel manifest not found: {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputValidationError(f"Invalid Sentinel manifest JSON: {manifest_path}") from exc
    year_entries = [y for y in manifest.get("years", []) if int(y.get("year", -1)) == int(year)]
    if not year_entries:
        raise InputValidationError(
            f"Sentinel manifest {manifest_path} has no entry for {year}"
        )
    year_entry = year_entries[0]
    if not year_entry.get("scenes"):
        raise InputValidationError(
            f"Sentinel manifest {manifest_path} has no scenes for {year}"
        )
    return {"manifest": manifest, "year_entry": year_entry}


def _resolve_scene_path(raw_path: str, runtime_base: Path) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else runtime_base / path


def extract_sentinel_ndvi(
    runtime_base: Path,
    manifest_path: Path,
    boundary: gpd.GeoDataFrame,
    field_slug: str,
    year: int,
    min_valid_fraction: float = DEFAULT_MIN_VALID_FRACTION,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Extract field-masked mean NDVI for every Sentinel scene in *year*.

    Each NDVI GeoTIFF is a bbox-clipped, cloud-masked Sentinel-2 product. The
    field boundary is transformed to the raster CRS and used to build a field
    mask; only finite NDVI values in [-1, 1] inside that mask are summarized.
    """
    manifest_info = _load_sentinel_manifest(manifest_path, year)
    year_entry = manifest_info["year_entry"]
    start_date, end_date = growing_season_bounds(year)
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)

    rows: list[dict[str, Any]] = []
    seen_dates: set[str] = set()
    for scene in sorted(year_entry["scenes"], key=lambda item: str(item["scene_date"])):
        date_str = str(scene["scene_date"])
        if date_str in seen_dates:
            raise InputValidationError(
                f"Sentinel manifest {manifest_path} has duplicate scene date {date_str}"
            )
        seen_dates.add(date_str)
        if "ndvi_tif" not in scene:
            raise InputValidationError(
                f"Sentinel scene {date_str} in {manifest_path} has no ndvi_tif"
            )
        tif_path = _resolve_scene_path(str(scene["ndvi_tif"]), runtime_base)
        if not tif_path.exists():
            raise InputValidationError(f"Sentinel NDVI GeoTIFF not found: {tif_path}")
        scene_date = pd.Timestamp(date_str).normalize()
        in_season = bool(start <= scene_date <= end)
        with rasterio.open(tif_path) as src:
            boundary_crs = boundary.to_crs(src.crs)
            field_mask = geometry_mask(
                boundary_crs.geometry,
                out_shape=(src.height, src.width),
                transform=src.transform,
                invert=True,
                all_touched=False,
            )
            field_pixels = int(field_mask.sum())
            if field_pixels == 0:
                raise InputValidationError(
                    f"Field boundary does not overlap Sentinel raster {tif_path}"
                )
            values = src.read(1).astype("float64")
            valid = (
                field_mask
                & np.isfinite(values)
                & (values >= NDVI_VALID_MIN)
                & (values <= NDVI_VALID_MAX)
            )
            valid_pixels = int(valid.sum())
            if valid_pixels == 0:
                raise InputValidationError(
                    f"No valid field-masked NDVI pixels in {tif_path}"
                )
            valid_values = values[valid]
            valid_fraction = valid_pixels / field_pixels
            rows.append(
                {
                    "date": scene_date,
                    "scene_id": str(scene.get("scene_id", "")),
                    "cloud_cover_pct": (
                        float(scene["cloud_cover"])
                        if scene.get("cloud_cover") is not None
                        else np.nan
                    ),
                    "in_growing_season": in_season,
                    "mean_ndvi": float(valid_values.mean()),
                    "std_ndvi": float(valid_values.std(ddof=0)),
                    "min_ndvi": float(valid_values.min()),
                    "max_ndvi": float(valid_values.max()),
                    "p10_ndvi": float(np.percentile(valid_values, 10)),
                    "p50_ndvi": float(np.percentile(valid_values, 50)),
                    "p90_ndvi": float(np.percentile(valid_values, 90)),
                    "valid_pixels": valid_pixels,
                    "field_pixels": field_pixels,
                    "valid_fraction": float(valid_fraction),
                    "ndvi_tif": str(scene["ndvi_tif"]),
                }
            )

    df = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
    in_season = df[df["in_growing_season"]].copy()
    if in_season.empty:
        raise InputValidationError(
            f"No Sentinel scenes fall inside the {year} growing season ({start_date}–{end_date})"
        )
    low_valid = in_season[in_season["valid_fraction"] < min_valid_fraction]
    if not low_valid.empty:
        details = ", ".join(
            f"{row.date:%Y-%m-%d} ({row.valid_fraction:.1%})"
            for row in low_valid.itertuples()
        )
        raise InputValidationError(
            f"In-season Sentinel scenes below minimum valid-pixel fraction "
            f"{min_valid_fraction:.0%}: {details}"
        )

    df["ndvi_delta"] = np.nan
    df["change_type"] = "outside_season"
    df["is_peak"] = False
    in_season_idx = df.index[df["in_growing_season"]].tolist()
    previous_value: float | None = None
    peak_value = float(in_season["mean_ndvi"].max())
    peak_assigned = False
    for idx in in_season_idx:
        value = float(df.at[idx, "mean_ndvi"])
        if previous_value is None:
            df.at[idx, "change_type"] = "baseline"
        else:
            delta = value - previous_value
            df.at[idx, "ndvi_delta"] = delta
            if delta >= NDVI_CHANGE_THRESHOLD:
                df.at[idx, "change_type"] = "increase"
            elif delta <= -NDVI_CHANGE_THRESHOLD:
                df.at[idx, "change_type"] = "decline"
            else:
                df.at[idx, "change_type"] = "stable"
        if not peak_assigned and abs(value - peak_value) <= 1e-12:
            df.at[idx, "is_peak"] = True
            peak_assigned = True
        previous_value = value

    summary = summarize_ndvi(df, year, min_valid_fraction)
    summary["manifest_year_status"] = year_entry.get("status")
    summary["manifest_scene_count"] = int(year_entry.get("scene_count", len(df)))
    summary["manifest_coverage_months"] = year_entry.get("coverage_months", [])
    summary["manifest_missing_months"] = year_entry.get("missing_months", [])
    return df, summary


def summarize_ndvi(
    df: pd.DataFrame,
    year: int,
    min_valid_fraction: float = DEFAULT_MIN_VALID_FRACTION,
) -> dict[str, Any]:
    """Summarize in-season Sentinel observations without daily interpolation."""
    in_season = df[df["in_growing_season"]].sort_values("date").reset_index(drop=True)
    if in_season.empty:
        raise InputValidationError("No in-season NDVI observations to summarize")
    peak_rows = in_season[in_season["is_peak"]]
    peak = peak_rows.iloc[0] if not peak_rows.empty else in_season.loc[in_season["mean_ndvi"].idxmax()]
    first = in_season.iloc[0]
    last = in_season.iloc[-1]
    changes = in_season.dropna(subset=["ndvi_delta"]).copy()
    largest_increase = (
        changes.loc[changes["ndvi_delta"].idxmax()] if not changes.empty else None
    )
    largest_decline = (
        changes.loc[changes["ndvi_delta"].idxmin()] if not changes.empty else None
    )
    return {
        "year": int(year),
        "total_year_scenes": int(len(df)),
        "in_season_scene_count": int(len(in_season)),
        "out_of_season_scene_count": int((~df["in_growing_season"]).sum()),
        "scene_dates": [d.strftime("%Y-%m-%d") for d in in_season["date"]],
        "first_date": first["date"].strftime("%Y-%m-%d"),
        "first_mean_ndvi": round(float(first["mean_ndvi"]), 4),
        "last_date": last["date"].strftime("%Y-%m-%d"),
        "last_mean_ndvi": round(float(last["mean_ndvi"]), 4),
        "peak_date": peak["date"].strftime("%Y-%m-%d"),
        "peak_mean_ndvi": round(float(peak["mean_ndvi"]), 4),
        "min_valid_fraction": round(float(in_season["valid_fraction"].min()), 6),
        "median_valid_fraction": round(float(in_season["valid_fraction"].median()), 6),
        "max_valid_fraction": round(float(in_season["valid_fraction"].max()), 6),
        "min_valid_fraction_threshold": float(min_valid_fraction),
        "ndvi_increase_events": int((in_season["change_type"] == "increase").sum()),
        "ndvi_decline_events": int((in_season["change_type"] == "decline").sum()),
        "largest_increase": (
            {
                "from_date": in_season.iloc[int(largest_increase.name) - 1]["date"].strftime("%Y-%m-%d"),
                "to_date": largest_increase["date"].strftime("%Y-%m-%d"),
                "delta": round(float(largest_increase["ndvi_delta"]), 4),
            }
            if largest_increase is not None
            else None
        ),
        "largest_decline": (
            {
                "from_date": in_season.iloc[int(largest_decline.name) - 1]["date"].strftime("%Y-%m-%d"),
                "to_date": largest_decline["date"].strftime("%Y-%m-%d"),
                "delta": round(float(largest_decline["ndvi_delta"]), 4),
            }
            if largest_decline is not None
            else None
        ),
        "change_threshold": NDVI_CHANGE_THRESHOLD,
    }
