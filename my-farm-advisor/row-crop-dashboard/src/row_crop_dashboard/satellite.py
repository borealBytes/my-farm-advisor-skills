"""Sensor-specific NDVI observation extraction reusing approved definitions."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import Resampling, reproject

from .config import DashboardConfig
from .dependencies import (
    DEFAULT_MIN_VALID_FRACTION,
    NDVI_CHANGE_THRESHOLD,
    NDVI_VALID_MAX,
    NDVI_VALID_MIN,
    InputValidationError,
    growing_season_bounds,
    load_field_boundary,
    sha256_file,
)
from .loaders import load_sensor_manifest, resolve_field_paths

OBSERVATION_COLUMNS = [
    "grower_slug",
    "farm_slug",
    "field_slug",
    "year",
    "sensor",
    "scene_date",
    "scene_id",
    "cloud_cover_pct",
    "in_growing_season",
    "quality_flag",
    "meets_min_valid_fraction",
    "mean_ndvi",
    "std_ndvi",
    "min_ndvi",
    "max_ndvi",
    "p10_ndvi",
    "p50_ndvi",
    "p90_ndvi",
    "valid_pixels",
    "field_pixels",
    "valid_fraction",
    "ndvi_delta",
    "change_type",
    "is_peak",
    "ndvi_tif",
    "manifest_path",
]

CORRECTED_SENTINEL_COLUMNS = [
    "sentinel2_processing_baseline",
    "sentinel2_boa_quantification_value",
    "sentinel2_boa_add_offset_red_dn",
    "sentinel2_boa_add_offset_nir_dn",
    "sentinel2_offset_applied",
    "sentinel2_correction_method",
    "sentinel2_uncorrected_mean_ndvi",
    "sentinel2_source_red_tif",
    "sentinel2_source_nir_tif",
    "sentinel2_source_scl_tif",
]

SENTINEL_SCL_INVALID_CLASSES = (3, 8, 9, 10, 11)
_METADATA_REQUIRED_KEYS = {
    "scene_id",
    "scene_date",
    "stac_processing_baseline",
    "xml_processing_baseline",
    "boa_quantification_value",
    "boa_offset_count",
    "boa_add_offset_B04",
    "boa_add_offset_B08",
    "spectral_band_map",
}


def _round_metrics(frame: pd.DataFrame) -> pd.DataFrame:
    for column in [
        "mean_ndvi",
        "std_ndvi",
        "min_ndvi",
        "max_ndvi",
        "p10_ndvi",
        "p50_ndvi",
        "p90_ndvi",
        "valid_fraction",
        "ndvi_delta",
        "sentinel2_uncorrected_mean_ndvi",
    ]:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce").round(6)
    return frame


def _scene_path(raw_path: str, runtime_base: Path) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else runtime_base / path


def _baseline_tuple(value: Any) -> tuple[int, int]:
    pieces = str(value).strip().split(".")
    if len(pieces) < 2 or not all(piece.isdigit() for piece in pieces[:2]):
        raise InputValidationError(f"Invalid Sentinel-2 processing baseline: {value!r}")
    return int(pieces[0]), int(pieces[1])


def _transforms_equal(first: Any, second: Any, tolerance: float = 1e-12) -> bool:
    return all(
        abs(float(left) - float(right)) <= tolerance
        for left, right in zip(tuple(first)[:6], tuple(second)[:6])
    )


@lru_cache(maxsize=4)
def _load_metadata_snapshot_cached(
    path_str: str, expected_sha256: str | None
) -> dict[str, Any]:
    path = Path(path_str)
    if not path.is_file():
        raise InputValidationError(f"Sentinel-2 metadata snapshot not found: {path}")
    actual_sha = sha256_file(path)
    if expected_sha256 and actual_sha != expected_sha256:
        raise InputValidationError(
            "Sentinel-2 metadata snapshot hash changed since configuration load"
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputValidationError(
            f"Invalid JSON in Sentinel-2 metadata snapshot: {path}"
        ) from exc
    if not isinstance(data, dict) or not data:
        raise InputValidationError("Sentinel-2 metadata snapshot must be a non-empty object")
    for scene_id, entry in data.items():
        if not isinstance(entry, dict):
            raise InputValidationError(
                f"Sentinel-2 metadata scene entry must be an object: {scene_id}"
            )
        missing = _METADATA_REQUIRED_KEYS - set(entry)
        if missing:
            raise InputValidationError(
                f"Sentinel-2 metadata scene {scene_id} missing keys: {sorted(missing)}"
            )
        if str(entry["scene_id"]) != str(scene_id):
            raise InputValidationError(
                f"Sentinel-2 metadata key/scene_id mismatch: {scene_id}"
            )
        stac_baseline = str(entry["stac_processing_baseline"])
        xml_baseline = str(entry["xml_processing_baseline"])
        if not stac_baseline or stac_baseline != xml_baseline:
            raise InputValidationError(
                f"Sentinel-2 STAC/XML processing baseline mismatch for {scene_id}"
            )
        baseline = _baseline_tuple(stac_baseline)
        if str(entry["boa_quantification_value"]) != "10000":
            raise InputValidationError(
                f"Unexpected Sentinel-2 BOA quantification for {scene_id}: "
                f"{entry['boa_quantification_value']!r}"
            )
        band_map = entry.get("spectral_band_map") or {}
        if str(band_map.get("B4")) != "3" or str(band_map.get("B8")) != "7":
            raise InputValidationError(
                f"Unexpected Sentinel-2 spectral band map for {scene_id}: {band_map}"
            )
        offset_red = entry.get("boa_add_offset_B04")
        offset_nir = entry.get("boa_add_offset_B08")
        offset_count = int(entry.get("boa_offset_count", 0))
        if baseline >= (4, 0):
            if offset_red is None or offset_nir is None or offset_count <= 0:
                raise InputValidationError(
                    f"Sentinel-2 baseline {stac_baseline} scene {scene_id} is missing "
                    "BOA_ADD_OFFSET metadata"
                )
            if not float(offset_red).is_integer() or not float(offset_nir).is_integer():
                raise InputValidationError(
                    f"Sentinel-2 BOA_ADD_OFFSET values are not integer DNs for {scene_id}"
                )
        else:
            if offset_red is not None or offset_nir is not None or offset_count != 0:
                raise InputValidationError(
                    f"Sentinel-2 pre-04.00 scene {scene_id} unexpectedly declares offsets"
                )
    return {"entries": data, "sha256": actual_sha, "path": str(path)}


def load_sentinel2_metadata_snapshot(config: DashboardConfig) -> dict[str, Any]:
    if not config.sentinel2_correction_enabled:
        raise InputValidationError("Sentinel-2 correction mode is not enabled")
    if config.sentinel2_metadata_path is None:
        raise InputValidationError("Sentinel-2 metadata snapshot path is not configured")
    return _load_metadata_snapshot_cached(
        str(config.sentinel2_metadata_path), config.sentinel2_metadata_sha256
    )


def _verify_raw_sentinel_band(src: rasterio.io.DatasetReader, band_name: str, path: Path) -> None:
    if tuple(float(value) for value in src.scales) != (1.0,) or tuple(
        float(value) for value in src.offsets
    ) != (0.0,):
        raise InputValidationError(
            f"Sentinel-2 raw {band_name} raster {path} already carries scale/offset tags; "
            "refusing to double-correct"
        )
    for dtype in src.dtypes:
        if not np.issubdtype(np.dtype(dtype), np.integer):
            raise InputValidationError(
                f"Sentinel-2 raw {band_name} raster {path} is not integer DN; "
                "refusing to double-correct"
            )


def _corrected_sentinel_scene(
    config: DashboardConfig,
    field_slug: str,
    year: int,
    scene: dict[str, Any],
    boundary: gpd.GeoDataFrame,
    metadata_entry: dict[str, Any],
) -> dict[str, Any]:
    scene_id = str(scene.get("scene_id", ""))
    if str(metadata_entry.get("scene_id")) != scene_id:
        raise InputValidationError(
            f"Sentinel-2 metadata scene_id mismatch for {field_slug} {year}: {scene_id}"
        )
    date_str = str(scene["scene_date"])
    if str(metadata_entry.get("scene_date")) != date_str:
        raise InputValidationError(
            f"Sentinel-2 metadata scene_date mismatch for {field_slug} {year} {scene_id}"
        )
    raw_tiffs = scene.get("raw_tiffs") or {}
    red_path = _scene_path(str(raw_tiffs["red"]), config.runtime_base)
    nir_path = _scene_path(str(raw_tiffs["nir"]), config.runtime_base)
    scl_path = _scene_path(str(raw_tiffs["scl"]), config.runtime_base)
    with rasterio.open(red_path) as red_src, rasterio.open(
        nir_path
    ) as nir_src, rasterio.open(scl_path) as scl_src:
        _verify_raw_sentinel_band(red_src, "red", red_path)
        _verify_raw_sentinel_band(nir_src, "nir", nir_path)
        _verify_raw_sentinel_band(scl_src, "scl", scl_path)
        if red_src.crs is None or nir_src.crs is None or scl_src.crs is None:
            raise InputValidationError(
                f"Sentinel-2 raw raster missing CRS for {field_slug} {year} {scene_id}"
            )
        if red_src.crs != nir_src.crs or red_src.crs != scl_src.crs:
            raise InputValidationError(
                f"Sentinel-2 raw raster CRS mismatch for {field_slug} {year} {scene_id}"
            )
        if (red_src.height, red_src.width) != (nir_src.height, nir_src.width):
            raise InputValidationError(
                f"Sentinel-2 red/nir raster shape mismatch for {field_slug} {year} {scene_id}"
            )
        if not _transforms_equal(red_src.transform, nir_src.transform):
            raise InputValidationError(
                f"Sentinel-2 red/nir transform mismatch for {field_slug} {year} {scene_id}"
            )
        red_res_x = abs(float(red_src.transform.a))
        red_res_y = abs(float(red_src.transform.e))
        scl_res_x = abs(float(scl_src.transform.a))
        scl_res_y = abs(float(scl_src.transform.e))
        if red_res_x <= 0 or red_res_y <= 0 or scl_res_x <= 0 or scl_res_y <= 0:
            raise InputValidationError(
                f"Sentinel-2 raw raster has invalid resolution for {field_slug} {year} {scene_id}"
            )
        if scl_res_x < red_res_x - 1e-12 or scl_res_y < red_res_y - 1e-12:
            raise InputValidationError(
                f"Sentinel-2 SCL raster is finer than red/nir for {field_slug} {year} {scene_id}"
            )
        tolerance = max(scl_res_x, scl_res_y)
        red_bounds = red_src.bounds
        scl_bounds = scl_src.bounds
        if (
            scl_bounds.left > red_bounds.left + tolerance
            or scl_bounds.right < red_bounds.right - tolerance
            or scl_bounds.bottom > red_bounds.bottom + tolerance
            or scl_bounds.top < red_bounds.top - tolerance
        ):
            raise InputValidationError(
                f"Sentinel-2 SCL extent does not cover red/nir for {field_slug} {year} {scene_id}"
            )
        boundary_crs = boundary.to_crs(red_src.crs)
        field_mask = geometry_mask(
            boundary_crs.geometry,
            out_shape=(red_src.height, red_src.width),
            transform=red_src.transform,
            invert=True,
            all_touched=False,
        )
        field_pixels = int(field_mask.sum())
        if field_pixels == 0:
            raise InputValidationError(
                f"Field boundary does not overlap Sentinel-2 raster {red_path}"
            )
        red = red_src.read(1).astype("float64")
        nir = nir_src.read(1).astype("float64")
        scl = scl_src.read(1)
        scl_on_red_grid = np.zeros(
            (red_src.height, red_src.width), dtype=scl_src.dtypes[0]
        )
        reproject(
            source=rasterio.band(scl_src, 1),
            destination=scl_on_red_grid,
            src_transform=scl_src.transform,
            src_crs=scl_src.crs,
            dst_transform=red_src.transform,
            dst_crs=red_src.crs,
            resampling=Resampling.nearest,
        )
    cloud_mask = np.isin(scl_on_red_grid, SENTINEL_SCL_INVALID_CLASSES)
    offset_red = metadata_entry.get("boa_add_offset_B04")
    offset_nir = metadata_entry.get("boa_add_offset_B08")
    offset_applied = offset_red is not None or offset_nir is not None
    offset_red_value = float(offset_red) if offset_red is not None else 0.0
    offset_nir_value = float(offset_nir) if offset_nir is not None else 0.0
    red_corrected = red + offset_red_value
    nir_corrected = nir + offset_nir_value
    denominator = red_corrected + nir_corrected
    raw_base = (
        field_mask
        & np.isfinite(red)
        & np.isfinite(nir)
        & (red > 0)
        & (nir > 0)
        & ~cloud_mask
        & np.isfinite(red / np.where(nir + red != 0, nir + red, np.nan))
    )
    valid = (
        raw_base
        & np.isfinite(red_corrected)
        & np.isfinite(nir_corrected)
        & (red_corrected > 0)
        & (nir_corrected > 0)
        & (denominator > 0)
    )
    corrected_values = np.full(red.shape, np.nan, dtype="float64")
    if valid.any():
        corrected_values[valid] = (
            nir_corrected[valid] - red_corrected[valid]
        ) / denominator[valid]
    valid = (
        valid
        & np.isfinite(corrected_values)
        & (corrected_values >= NDVI_VALID_MIN)
        & (corrected_values <= NDVI_VALID_MAX)
    )
    raw_values = np.full(red.shape, np.nan, dtype="float64")
    raw_base_valid = (
        raw_base
        & (nir + red != 0)
        & np.isfinite((nir - red) / np.where(nir + red != 0, nir + red, np.nan))
    )
    raw_values[raw_base_valid] = (nir[raw_base_valid] - red[raw_base_valid]) / (
        nir[raw_base_valid] + red[raw_base_valid]
    )
    valid_pixels = int(valid.sum())
    if valid_pixels == 0:
        metrics: dict[str, Any] = {
            "mean_ndvi": np.nan,
            "std_ndvi": np.nan,
            "min_ndvi": np.nan,
            "max_ndvi": np.nan,
            "p10_ndvi": np.nan,
            "p50_ndvi": np.nan,
            "p90_ndvi": np.nan,
        }
        valid_fraction = 0.0
        quality_flag = "no_valid_pixels"
        uncorrected_mean = np.nan
    else:
        valid_values = corrected_values[valid]
        metrics = {
            "mean_ndvi": float(valid_values.mean()),
            "std_ndvi": float(valid_values.std(ddof=0)),
            "min_ndvi": float(valid_values.min()),
            "max_ndvi": float(valid_values.max()),
            "p10_ndvi": float(np.percentile(valid_values, 10)),
            "p50_ndvi": float(np.percentile(valid_values, 50)),
            "p90_ndvi": float(np.percentile(valid_values, 90)),
        }
        valid_fraction = float(valid_pixels / field_pixels)
        quality_flag = (
            "ok" if valid_fraction >= DEFAULT_MIN_VALID_FRACTION else "low_valid_fraction"
        )
        uncorrected_mean = (
            float(raw_values[valid].mean()) if np.isfinite(raw_values[valid]).any() else np.nan
        )
    return {
        "field_pixels": field_pixels,
        "valid_pixels": valid_pixels,
        "valid_fraction": valid_fraction,
        "quality_flag": quality_flag,
        **metrics,
        "sentinel2_processing_baseline": str(metadata_entry["stac_processing_baseline"]),
        "sentinel2_boa_quantification_value": str(metadata_entry["boa_quantification_value"]),
        "sentinel2_boa_add_offset_red_dn": (
            offset_red_value if offset_red is not None else np.nan
        ),
        "sentinel2_boa_add_offset_nir_dn": (
            offset_nir_value if offset_nir is not None else np.nan
        ),
        "sentinel2_offset_applied": bool(offset_applied),
        "sentinel2_correction_method": (
            "metadata_verified_boa_add_offset_applied"
            if offset_applied
            else "metadata_verified_no_offset_pre_baseline_04_00"
        ),
        "sentinel2_uncorrected_mean_ndvi": uncorrected_mean,
        "sentinel2_source_red_tif": str(raw_tiffs["red"]),
        "sentinel2_source_nir_tif": str(raw_tiffs["nir"]),
        "sentinel2_source_scl_tif": str(raw_tiffs["scl"]),
    }


def _extract_sensor_year_rows(
    config: DashboardConfig,
    field_slug: str,
    year: int,
    sensor: str,
    boundary: gpd.GeoDataFrame,
    manifest: dict[str, Any],
    min_valid_fraction: float,
) -> pd.DataFrame:
    year_entry = manifest["_by_year"][year]
    start_date, end_date = growing_season_bounds(year)
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    use_corrected_sentinel = sensor == "sentinel" and config.sentinel2_correction_enabled
    metadata_entries: dict[str, Any] | None = None
    if use_corrected_sentinel:
        metadata_entries = load_sentinel2_metadata_snapshot(config)["entries"]
    rows: list[dict[str, Any]] = []
    for scene in sorted(year_entry["scenes"], key=lambda item: str(item["scene_date"])):
        date_str = str(scene["scene_date"])
        scene_date = pd.Timestamp(date_str).normalize()
        if scene_date.year != int(year):
            raise InputValidationError(
                f"{sensor} scene date {date_str} does not belong to manifest year {year}"
            )
        in_season = bool(start <= scene_date <= end)
        if use_corrected_sentinel:
            scene_id = str(scene.get("scene_id", ""))
            metadata_entry = (metadata_entries or {}).get(scene_id)
            if metadata_entry is None:
                raise InputValidationError(
                    f"Sentinel-2 scene {scene_id} not found in metadata snapshot"
                )
            payload = _corrected_sentinel_scene(
                config, field_slug, year, scene, boundary, metadata_entry
            )
            quality_flag = payload.pop("quality_flag")
            valid_pixels = payload.pop("valid_pixels")
            field_pixels = payload.pop("field_pixels")
            valid_fraction = payload.pop("valid_fraction")
            row = {
                "scene_date": scene_date,
                "scene_id": scene_id,
                "cloud_cover_pct": (
                    float(scene["cloud_cover"])
                    if scene.get("cloud_cover") is not None
                    else np.nan
                ),
                "in_growing_season": in_season,
                "quality_flag": quality_flag,
                "meets_min_valid_fraction": bool(
                    quality_flag == "ok" and valid_pixels > 0
                ),
                "valid_pixels": valid_pixels,
                "field_pixels": field_pixels,
                "valid_fraction": valid_fraction,
                "ndvi_tif": str(scene["ndvi_tif"]),
                **payload,
            }
            rows.append(row)
            continue
        tif_path = _scene_path(str(scene["ndvi_tif"]), config.runtime_base)
        if not tif_path.is_file():
            raise InputValidationError(f"Landsat NDVI GeoTIFF not found: {tif_path}")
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
                    f"Field boundary does not overlap {sensor} raster {tif_path}"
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
                metrics: dict[str, Any] = {
                    "mean_ndvi": np.nan,
                    "std_ndvi": np.nan,
                    "min_ndvi": np.nan,
                    "max_ndvi": np.nan,
                    "p10_ndvi": np.nan,
                    "p50_ndvi": np.nan,
                    "p90_ndvi": np.nan,
                }
                valid_fraction = 0.0
                quality_flag = "no_valid_pixels"
            else:
                valid_values = values[valid]
                metrics = {
                    "mean_ndvi": float(valid_values.mean()),
                    "std_ndvi": float(valid_values.std(ddof=0)),
                    "min_ndvi": float(valid_values.min()),
                    "max_ndvi": float(valid_values.max()),
                    "p10_ndvi": float(np.percentile(valid_values, 10)),
                    "p50_ndvi": float(np.percentile(valid_values, 50)),
                    "p90_ndvi": float(np.percentile(valid_values, 90)),
                }
                valid_fraction = float(valid_pixels / field_pixels)
                quality_flag = (
                    "ok"
                    if valid_fraction >= min_valid_fraction
                    else "low_valid_fraction"
                )
        rows.append(
            {
                "scene_date": scene_date,
                "scene_id": str(scene.get("scene_id", "")),
                "cloud_cover_pct": (
                    float(scene["cloud_cover"])
                    if scene.get("cloud_cover") is not None
                    else np.nan
                ),
                "in_growing_season": in_season,
                "quality_flag": quality_flag,
                "meets_min_valid_fraction": bool(
                    quality_flag == "ok" and valid_pixels > 0
                ),
                "valid_pixels": valid_pixels,
                "field_pixels": field_pixels,
                "valid_fraction": valid_fraction,
                "ndvi_tif": str(scene["ndvi_tif"]),
                **metrics,
            }
        )
    df = pd.DataFrame(rows).sort_values("scene_date").reset_index(drop=True)
    df["ndvi_delta"] = np.nan
    df["change_type"] = "outside_season"
    df["is_peak"] = False
    in_season_mask = df["in_growing_season"] & (df["quality_flag"] == "ok")
    eligible_idx = df.index[in_season_mask].tolist()
    ineligible_in_season = df.index[df["in_growing_season"] & ~in_season_mask].tolist()
    for idx in ineligible_in_season:
        df.at[idx, "change_type"] = "insufficient_valid_pixels"
    if eligible_idx:
        peak_value = float(df.loc[eligible_idx, "mean_ndvi"].max())
        previous_value: float | None = None
        peak_assigned = False
        for idx in eligible_idx:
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
    return df


def extract_sensor_year(
    config: DashboardConfig,
    field_slug: str,
    year: int,
    sensor: str,
    boundary: gpd.GeoDataFrame | None = None,
    manifest: dict[str, Any] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Extract field-masked NDVI observations for one sensor and field-year.

    Sentinel uses the validated Assignment 3 extraction function. Landsat uses
    the same mask/valid-value/change-threshold definitions, but preserves
    low-valid-fraction and zero-valid-pixel scenes with explicit quality flags
    instead of dropping them or substituting zero.
    """
    paths = resolve_field_paths(config, field_slug)
    manifest = manifest or load_sensor_manifest(config, field_slug, sensor)
    if boundary is None:
        boundary = load_field_boundary(paths.boundary, field_slug)
    min_valid_fraction = DEFAULT_MIN_VALID_FRACTION
    if sensor not in {"sentinel", "landsat"}:
        raise InputValidationError(f"Unsupported sensor: {sensor}")
    df = _extract_sensor_year_rows(
        config,
        field_slug,
        year,
        sensor,
        boundary,
        manifest,
        min_valid_fraction,
    )
    df["sensor"] = sensor
    manifest_path = (
        paths.sentinel_manifest if sensor == "sentinel" else paths.landsat_manifest
    )
    df["manifest_path"] = manifest_path.relative_to(config.runtime_base).as_posix()

    df["grower_slug"] = config.grower_slug
    df["farm_slug"] = config.farm_slug
    df["field_slug"] = field_slug
    df["year"] = int(year)
    df["scene_date"] = pd.to_datetime(df["scene_date"]).dt.strftime("%Y-%m-%d")
    df = _round_metrics(df)
    if config.sentinel2_correction_enabled:
        for column in CORRECTED_SENTINEL_COLUMNS:
            if column not in df.columns:
                df[column] = pd.Series([None] * len(df), dtype="object")
        output_columns = OBSERVATION_COLUMNS + CORRECTED_SENTINEL_COLUMNS
    else:
        output_columns = OBSERVATION_COLUMNS
    df = df[output_columns].sort_values(
        ["scene_date", "scene_id"]
    ).reset_index(drop=True)
    summary = summarize_sensor_observations(
        df, sensor, year, manifest["_by_year"][year], min_valid_fraction
    )
    return df, summary


def summarize_sensor_observations(
    df: pd.DataFrame,
    sensor: str,
    year: int,
    year_entry: dict[str, Any],
    min_valid_fraction: float = DEFAULT_MIN_VALID_FRACTION,
) -> dict[str, Any]:
    """Summarize one sensor-year without combining sensors or interpolating."""
    in_season = df[df["in_growing_season"]].copy()
    eligible = in_season[in_season["quality_flag"] == "ok"].copy()
    low_quality = in_season[in_season["quality_flag"] != "ok"].copy()
    out_of_season = df[~df["in_growing_season"]]
    missing_months = sorted(int(month) for month in year_entry.get("missing_months", []))
    season_months = {4, 5, 6, 7, 8, 9}
    in_season_missing = sorted(set(missing_months) & season_months)
    peak = None
    if not eligible.empty:
        peak_rows = eligible[eligible["is_peak"]]
        peak_row = peak_rows.iloc[0] if not peak_rows.empty else eligible.loc[eligible["mean_ndvi"].idxmax()]
        peak = {
            "date": str(peak_row["scene_date"]),
            "mean_ndvi": float(peak_row["mean_ndvi"]),
        }
    changes = eligible.dropna(subset=["ndvi_delta"])
    return {
        "sensor": sensor,
        "year": int(year),
        "year_status": year_entry.get("status"),
        "coverage_status": year_entry.get("coverage_status"),
        "scene_count": int(len(df)),
        "manifest_scene_count": int(year_entry.get("scene_count", len(df))),
        "in_season_scene_count": int(len(in_season)),
        "in_season_eligible_scene_count": int(len(eligible)),
        "in_season_low_quality_scene_count": int(len(low_quality)),
        "in_season_no_valid_scene_count": int(
            (in_season["quality_flag"] == "no_valid_pixels").sum()
        ),
        "out_of_season_scene_count": int(len(out_of_season)),
        "coverage_months": sorted(int(m) for m in year_entry.get("coverage_months", [])),
        "missing_months": missing_months,
        "in_season_missing_months": in_season_missing,
        "in_season_coverage_gap": bool(in_season_missing),
        "min_valid_fraction_threshold": float(min_valid_fraction),
        "min_valid_fraction_eligible": (
            float(eligible["valid_fraction"].min()) if not eligible.empty else None
        ),
        "min_valid_fraction_all_in_season": (
            float(in_season["valid_fraction"].min()) if not in_season.empty else None
        ),
        "peak_ndvi": peak["mean_ndvi"] if peak else None,
        "peak_date": peak["date"] if peak else None,
        "increase_events": int((eligible["change_type"] == "increase").sum()),
        "decline_events": int((eligible["change_type"] == "decline").sum()),
        "stable_events": int((eligible["change_type"] == "stable").sum()),
        "baseline_observations": int((eligible["change_type"] == "baseline").sum()),
        "largest_increase": (
            float(changes["ndvi_delta"].max()) if not changes.empty else None
        ),
        "largest_decline": (
            float(changes["ndvi_delta"].min()) if not changes.empty else None
        ),
        "scene_dates": [str(value) for value in eligible["scene_date"].tolist()],
    }


def _field_year_mean_peak(frame: pd.DataFrame, value_column: str) -> float | None:
    if frame.empty or value_column not in frame.columns:
        return None
    values = pd.to_numeric(frame[value_column], errors="coerce")
    working = frame.assign(_value=values).dropna(subset=["_value"])
    if working.empty:
        return None
    peaks = working.groupby(["field_slug", "year"])["_value"].max()
    if peaks.empty:
        return None
    return round(float(peaks.mean()), 6)


def _sentinel2_correction_summary(
    config: DashboardConfig, observations: pd.DataFrame
) -> dict[str, Any]:
    snapshot = load_sentinel2_metadata_snapshot(config)
    entries = snapshot["entries"]
    sentinel = observations[observations["sensor"] == "sentinel"].copy()
    landsat = observations[observations["sensor"] == "landsat"].copy()
    eligible_sentinel = sentinel[
        sentinel["in_growing_season"].fillna(False).astype(bool)
        & (sentinel["quality_flag"].astype(str) == "ok")
    ].copy()
    eligible_landsat = landsat[
        landsat["in_growing_season"].fillna(False).astype(bool)
        & (landsat["quality_flag"].astype(str) == "ok")
    ].copy()
    baseline_counts: dict[str, int] = {}
    for entry in entries.values():
        baseline = str(entry["stac_processing_baseline"])
        baseline_counts[baseline] = baseline_counts.get(baseline, 0) + 1
    unique_scenes = sentinel.drop_duplicates(subset=["scene_id"])
    offset_applied_scenes = int(
        unique_scenes["sentinel2_offset_applied"]
        .fillna(False)
        .astype(bool)
        .sum()
    )
    no_offset_scenes = int(len(unique_scenes) - offset_applied_scenes)
    eligible_2021 = eligible_sentinel[eligible_sentinel["year"].astype(int) == 2021]
    eligible_2022_plus = eligible_sentinel[eligible_sentinel["year"].astype(int) >= 2022]
    metadata_path = config.sentinel2_metadata_path
    metadata_label = (
        metadata_path.name if metadata_path is not None else None
    )
    return {
        "enabled": True,
        "status": "applied_metadata_verified_boa_add_offset",
        "metadata_snapshot": metadata_label,
        "metadata_snapshot_sha256": snapshot["sha256"],
        "metadata_scene_count": int(len(entries)),
        "manifest_scene_count": int(len(unique_scenes)),
        "baseline_scene_counts": dict(sorted(baseline_counts.items())),
        "offset_applied_scene_count": offset_applied_scenes,
        "no_offset_scene_count": no_offset_scenes,
        "boa_quantification_value": "10000",
        "offset_rule": (
            "Apply metadata-verified BOA_ADD_OFFSET to raw red/nir DN only when present "
            "in source scene metadata; baseline 04.00+ carries -1000 DN, pre-04.00 scenes "
            "have no offset and are used unchanged."
        ),
        "double_correction_guard": (
            "Refuse inputs whose raw red/nir rasters carry nonzero scale/offset tags or "
            "non-integer DN; source metadata offsets are applied once."
        ),
        "alignment_verification": (
            "Red/nir must share CRS, shape, and transform; SCL must share CRS, be coarser "
            "or equal resolution, cover the red/nir extent, and is reprojected to the "
            "red/nir grid with nearest-neighbor before cloud masking."
        ),
        "scl_invalid_classes": list(SENTINEL_SCL_INVALID_CLASSES),
        "provenance_columns": list(CORRECTED_SENTINEL_COLUMNS),
        "statistics": {
            "sentinel_peak_mean_before": _field_year_mean_peak(
                eligible_sentinel, "sentinel2_uncorrected_mean_ndvi"
            ),
            "sentinel_peak_mean_after": _field_year_mean_peak(
                eligible_sentinel, "mean_ndvi"
            ),
            "sentinel_2021_peak_mean_before": _field_year_mean_peak(
                eligible_2021, "sentinel2_uncorrected_mean_ndvi"
            ),
            "sentinel_2021_peak_mean_after": _field_year_mean_peak(
                eligible_2021, "mean_ndvi"
            ),
            "sentinel_2022_plus_peak_mean_before": _field_year_mean_peak(
                eligible_2022_plus, "sentinel2_uncorrected_mean_ndvi"
            ),
            "sentinel_2022_plus_peak_mean_after": _field_year_mean_peak(
                eligible_2022_plus, "mean_ndvi"
            ),
            "landsat_peak_mean": _field_year_mean_peak(eligible_landsat, "mean_ndvi"),
            "sentinel_eligible_field_year_count": int(
                eligible_sentinel.groupby(["field_slug", "year"]).ngroups
            ),
            "sentinel_eligible_observation_count": int(len(eligible_sentinel)),
            "landsat_eligible_field_year_count": int(
                eligible_landsat.groupby(["field_slug", "year"]).ngroups
            ),
        },
    }


def extract_all_ndvi_observations(
    config: DashboardConfig,
    fields: list[str],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Extract all Sentinel and Landsat observations and coverage metadata."""
    frames: list[pd.DataFrame] = []
    summaries: dict[str, dict[str, Any]] = {}
    manifest_info: dict[str, Any] = {}
    for field_slug in fields:
        paths = resolve_field_paths(config, field_slug)
        boundary = load_field_boundary(paths.boundary, field_slug)
        manifest_info[field_slug] = {}
        for sensor in ["sentinel", "landsat"]:
            manifest = load_sensor_manifest(config, field_slug, sensor)
            manifest_info[field_slug][sensor] = {
                "path": manifest["_path"],
                "dataset_name": manifest.get("dataset_name"),
                "generated_at": manifest.get("generated_at"),
                "years": {
                    int(year): {
                        "status": entry.get("status"),
                        "coverage_status": entry.get("coverage_status"),
                        "scene_count": entry.get("scene_count"),
                        "coverage_months": entry.get("coverage_months", []),
                        "missing_months": entry.get("missing_months", []),
                        "reused": entry.get("reused"),
                        "scene_dates": [
                            str(scene["scene_date"]) for scene in entry.get("scenes", [])
                        ],
                        "ndvi_tifs": [
                            str(scene["ndvi_tif"]) for scene in entry.get("scenes", [])
                        ],
                        **(
                            {
                                "raw_tifs": [
                                    str(path)
                                    for scene in entry.get("scenes", [])
                                    for path in [
                                        (scene.get("raw_tiffs") or {}).get("red"),
                                        (scene.get("raw_tiffs") or {}).get("nir"),
                                        (scene.get("raw_tiffs") or {}).get("scl"),
                                    ]
                                    if path
                                ]
                            }
                            if sensor == "sentinel"
                            and config.sentinel2_correction_enabled
                            else {}
                        ),
                    }
                    for year, entry in manifest["_by_year"].items()
                },
            }
            for year in config.years:
                frame, summary = extract_sensor_year(
                    config,
                    field_slug,
                    year,
                    sensor,
                    boundary=boundary,
                    manifest=manifest,
                )
                frames.append(frame)
                summaries[f"{field_slug}:{year}:{sensor}"] = summary
    observations = pd.concat(frames, ignore_index=True)
    observations["_field_order"] = observations["field_slug"].map(
        {field: idx for idx, field in enumerate(fields)}
    )
    observations["_sensor_order"] = observations["sensor"].map(
        {"sentinel": 0, "landsat": 1}
    )
    observations = (
        observations.sort_values(
            ["_field_order", "year", "_sensor_order", "scene_date", "scene_id"]
        )
        .drop(columns=["_field_order", "_sensor_order"])
        .reset_index(drop=True)
    )
    correction = (
        _sentinel2_correction_summary(config, observations)
        if config.sentinel2_correction_enabled
        else None
    )
    return observations, {
        "summaries": summaries,
        "manifests": manifest_info,
        "correction": correction,
    }
