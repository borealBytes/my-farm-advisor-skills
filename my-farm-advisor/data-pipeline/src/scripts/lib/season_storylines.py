#!/usr/bin/env python3
"""Reusable field-season data foundation for weather and NDVI storylines.

This module turns canonical runtime assets into tidy, reproducible tables:

* field-masked Sentinel NDVI statistics per acquisition date
* quality-control decisions for every scene, with explicit exclusion reasons
* USDA CDL dominant-crop history, derived directly from state rasters
* daily NASA POWER weather metrics for a season window
* capped base-10 degC growing degree days, converted for U.S. presentation
* an observation-only alignment between daily weather and NDVI dates

Design rules:

* Source rasters and CSVs are read-only inputs.
* NDVI observations are never interpolated or resampled to daily values.
* Weather calculations stay in source metric units; conversions are added as
  presentation columns so metric and U.S. values are auditable side by side.
* All functions are importable and free of CLI concerns so later reporting
  phases can reuse them.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask
from rasterio.mask import mask as raster_mask

# ---------------------------------------------------------------------------
# Documented unit conversions and GDD definition
# ---------------------------------------------------------------------------

MM_TO_INCHES = 1.0 / 25.4
C_TO_F_SCALE = 9.0 / 5.0
C_TO_F_OFFSET = 32.0
# One Celsius degree-day equals 9/5 Fahrenheit degree-days.
C_DAY_TO_F_DAY = 9.0 / 5.0

GDD_BASE_C = 10.0
GDD_CAP_C = 30.0
GDD_BASE_F = 50.0
GDD_CAP_F = 86.0

DEFAULT_SEASON_START = (4, 1)
DEFAULT_SEASON_END = (10, 31)
DEFAULT_MIN_VALID_FRACTION = 0.50

REQUIRED_WEATHER_COLUMNS = ("date", "T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR")
REQUIRED_NDVI_MANIFEST_KEYS = ("scene_date", "ndvi_tif")

# Common USDA CDL class codes. Unknown codes fall back to "Crop code <n>".
CDL_CROP_NAMES: dict[int, str] = {
    1: "Corn",
    2: "Cotton",
    3: "Rice",
    4: "Sorghum",
    5: "Soybeans",
    6: "Sunflower",
    21: "Barley",
    22: "Durum Wheat",
    23: "Spring Wheat",
    24: "Winter Wheat",
    25: "Other Small Grains",
    26: "Dbl Crop WinWht/Soybeans",
    27: "Rye",
    28: "Oats",
    29: "Millet",
    36: "Alfalfa",
    37: "Other Hay/Non Alfalfa",
    41: "Sugarbeets",
    42: "Dry Beans",
    43: "Potatoes",
    44: "Other Crops",
    45: "Sugarcane",
    46: "Sweet Corn",
    47: "Misc Vegs & Fruits",
    48: "Watermelons",
    49: "Onions",
    50: "Cucumbers",
    51: "Chick Peas",
    52: "Lentils",
    53: "Peas",
    54: "Tomatoes",
    55: "Caneberries",
    56: "Hops",
    57: "Herbs",
    58: "Clover/Wildflowers",
    59: "Sod/Grass Seed",
    60: "Switchgrass",
    61: "Fallow/Idle Cropland",
    63: "Forest",
    64: "Shrubland",
    65: "Barren",
    66: "Cherries",
    67: "Peaches",
    68: "Apples",
    69: "Grapes",
    70: "Christmas Trees",
    71: "Other Tree Crops",
    72: "Citrus",
    74: "Pecans",
    75: "Almonds",
    76: "Walnuts",
    77: "Pears",
    92: "Aquaculture",
    111: "Open Water",
    112: "Perennial Ice/Snow",
    121: "Developed/Open Space",
    122: "Developed/Low Intensity",
    123: "Developed/Medium Intensity",
    124: "Developed/High Intensity",
    131: "Barren",
    141: "Forest",
    142: "Shrubland",
    143: "Grassland/Pasture",
    152: "Shrubland",
    176: "Grass/Pasture",
    190: "Woodland",
    195: "Herbaceous Wetlands",
}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def month_day(month: int, day: int) -> int:
    """Return a YYYY-free MM/DD integer such as 401 or 1031."""

    return int(month) * 100 + int(day)


def parse_month_day(value: str) -> tuple[int, int]:
    """Parse ``MM-DD`` into a ``(month, day)`` tuple."""

    text = str(value).strip()
    parts = text.replace("/", "-").split("-")
    if len(parts) != 2:
        raise ValueError(f"Expected MM-DD, got {value!r}")
    month, day = int(parts[0]), int(parts[1])
    if not 1 <= month <= 12 or not 1 <= day <= 31:
        raise ValueError(f"Invalid month/day in {value!r}")
    return month, day


def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def display_path(path: Path, runtime_base: Path) -> str:
    """Return a runtime-relative path when possible, else the absolute path."""

    candidate = Path(path).resolve(strict=False)
    try:
        return str(candidate.relative_to(Path(runtime_base).resolve(strict=False)))
    except ValueError:
        return str(candidate)


def file_record(
    path: Path,
    runtime_base: Path,
    *,
    hash_file: bool = True,
    note: str | None = None,
) -> dict[str, Any]:
    """Describe an input or output file for a reproducibility manifest."""

    path = Path(path)
    if not path.exists():
        record: dict[str, Any] = {
            "path": display_path(path, runtime_base),
            "exists": False,
        }
        if note:
            record["note"] = note
        return record
    stat = path.stat()
    record = {
        "path": display_path(path, runtime_base),
        "exists": True,
        "bytes": int(stat.st_size),
        "mtime_utc": datetime.fromtimestamp(stat.st_mtime, timezone.utc)
        .replace(microsecond=0)
        .isoformat(),
    }
    if hash_file:
        record["sha256"] = sha256_file(path)
    elif note:
        record["note"] = note
    return record


def _crop_name(code: int) -> str:
    return CDL_CROP_NAMES.get(int(code), f"Crop code {int(code)}")


def _projected_geometries(boundary: gpd.GeoDataFrame, crs: Any) -> list[Any]:
    projected = boundary.to_crs(crs)
    geometries = [
        geometry
        for geometry in projected.geometry
        if geometry is not None and not geometry.is_empty
    ]
    if not geometries:
        raise ValueError("Field boundary has no usable geometry after reprojection")
    return geometries


# ---------------------------------------------------------------------------
# Season window and weather
# ---------------------------------------------------------------------------


def season_day_of_year(
    dates: pd.Series | pd.DatetimeIndex,
    season_start: tuple[int, int] = DEFAULT_SEASON_START,
) -> pd.Series | np.ndarray:
    """Return the 1-based day index inside the season window.

    Anchoring on the season start month/day keeps leap years aligned on a shared
    axis without ever synthesising weather or NDVI observations.
    """

    index = pd.DatetimeIndex(dates)
    start_md = month_day(*season_start)
    starts = pd.to_datetime(
        index.year.astype(str) + f"-{start_md // 100:02d}-{start_md % 100:02d}"
    )
    return (index - starts).days + 1


def daily_gdd_celsius(
    tmax_c: Sequence[float] | np.ndarray,
    tmin_c: Sequence[float] | np.ndarray,
    base_c: float = GDD_BASE_C,
    cap_c: float = GDD_CAP_C,
) -> np.ndarray:
    """Capped base-10 degC daily GDD.

    Definition (matches Assignment #2):
        max(0, (min(T2M_MAX, 30) + T2M_MIN) / 2 - 10)

    The daily maximum is capped before the mean is taken. This is the canonical
    field-season definition used for the storyline panels. It is not the same as
    an uncapped ``T2M - 10`` approximation.
    """

    tmax = np.minimum(np.asarray(tmax_c, dtype="float64"), cap_c)
    tmin = np.asarray(tmin_c, dtype="float64")
    return np.maximum(0.0, (tmax + tmin) / 2.0 - base_c)


def load_field_weather(
    weather_path: Path,
    start_year: int,
    end_year: int,
    season_start: tuple[int, int] = DEFAULT_SEASON_START,
    season_end: tuple[int, int] = DEFAULT_SEASON_END,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load, validate, and enrich a canonical per-field daily weather CSV.

    Returns the season-window frame with metric source columns plus documented
    U.S. presentation columns, and a QC dictionary describing the full input.
    """

    weather_path = Path(weather_path)
    frame = pd.read_csv(weather_path)
    missing = [column for column in REQUIRED_WEATHER_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"{weather_path} is missing required columns: {missing}")

    raw_rows = int(len(frame))
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    invalid_dates = int(frame["date"].isna().sum())
    frame = frame.dropna(subset=["date"]).copy()
    frame["date"] = frame["date"].dt.normalize()
    frame = frame.sort_values("date").reset_index(drop=True)

    duplicate_mask = frame.duplicated(subset=["date"], keep="first")
    duplicate_dates = frame.loc[duplicate_mask, "date"].dt.strftime("%Y-%m-%d").tolist()
    frame = frame.loc[~duplicate_mask].copy()

    numeric_columns = ["T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"]
    nonfinite: dict[str, int] = {}
    for column in numeric_columns:
        values = pd.to_numeric(frame[column], errors="coerce")
        frame[column] = values
        count = int((~np.isfinite(values)).sum())
        if count:
            nonfinite[column] = count

    inverted_temp_mask = frame["T2M_MAX"] < frame["T2M_MIN"]
    inverted_temp_dates = (
        frame.loc[inverted_temp_mask, "date"].dt.strftime("%Y-%m-%d").tolist()
    )
    negative_precip_mask = frame["PRECTOTCORR"] < 0
    negative_precip_dates = (
        frame.loc[negative_precip_mask, "date"].dt.strftime("%Y-%m-%d").tolist()
    )

    start_md = month_day(*season_start)
    end_md = month_day(*season_end)
    md = frame["date"].dt.month * 100 + frame["date"].dt.day
    in_window = (md >= start_md) & (md <= end_md)
    in_years = frame["date"].dt.year.between(start_year, end_year)
    season = frame.loc[in_window & in_years].copy()
    season = season.sort_values("date").reset_index(drop=True)

    season["year"] = season["date"].dt.year
    season["month"] = season["date"].dt.month
    season["day"] = season["date"].dt.day
    season["doy"] = season["date"].dt.dayofyear
    season["season_day"] = season_day_of_year(season["date"], season_start)

    season["temp_mean_c"] = season["T2M"]
    season["temp_max_c"] = season["T2M_MAX"]
    season["temp_min_c"] = season["T2M_MIN"]
    season["precip_mm"] = season["PRECTOTCORR"]

    season["temp_mean_f"] = season["temp_mean_c"] * C_TO_F_SCALE + C_TO_F_OFFSET
    season["temp_max_f"] = season["temp_max_c"] * C_TO_F_SCALE + C_TO_F_OFFSET
    season["temp_min_f"] = season["temp_min_c"] * C_TO_F_SCALE + C_TO_F_OFFSET
    season["precip_in"] = season["precip_mm"] * MM_TO_INCHES

    season["gdd_c_daily"] = daily_gdd_celsius(season["T2M_MAX"], season["T2M_MIN"])
    season["gdd_f_daily"] = season["gdd_c_daily"] * C_DAY_TO_F_DAY
    season["gdd_f_cumulative"] = season.groupby("year")["gdd_f_daily"].cumsum()
    season["precip_in_cumulative"] = season.groupby("year")["precip_in"].cumsum()

    season["frost_day"] = season["temp_min_c"] <= 0.0
    season["heat_day"] = season["temp_max_c"] >= GDD_CAP_C
    season["hot_day"] = season["temp_max_c"] >= 35.0

    expected_dates: list[pd.Timestamp] = []
    for year in range(start_year, end_year + 1):
        expected_dates.extend(
            pd.date_range(
                f"{year}-{start_md // 100:02d}-{start_md % 100:02d}",
                f"{year}-{end_md // 100:02d}-{end_md % 100:02d}",
                freq="D",
            ).tolist()
        )
    expected_index = pd.DatetimeIndex(expected_dates)
    missing_dates = expected_index.difference(pd.DatetimeIndex(season["date"]))

    qc = {
        "source_path": str(weather_path),
        "rows_total_in_file": raw_rows,
        "rows_after_date_parse": int(len(frame)),
        "invalid_date_rows": invalid_dates,
        "duplicate_dates": duplicate_dates,
        "missing_season_dates": [date.strftime("%Y-%m-%d") for date in missing_dates],
        "nonfinite_values": nonfinite,
        "inverted_temperature_dates": inverted_temp_dates,
        "negative_precipitation_dates": negative_precip_dates,
        "season_days_expected": int(len(expected_index)),
        "season_days_observed": int(len(season)),
        "season_start": f"{season_start[0]:02d}-{season_start[1]:02d}",
        "season_end": f"{season_end[0]:02d}-{season_end[1]:02d}",
        "years": [int(year) for year in sorted(season["year"].unique())],
    }
    return season, qc


# ---------------------------------------------------------------------------
# Sentinel NDVI
# ---------------------------------------------------------------------------


def load_boundary(boundary_path: Path) -> gpd.GeoDataFrame:
    boundary = gpd.read_file(boundary_path)
    if boundary.empty:
        raise ValueError(f"Field boundary is empty: {boundary_path}")
    if boundary.crs is None:
        raise ValueError(f"Field boundary has no CRS: {boundary_path}")
    boundary = boundary[
        boundary.geometry.notna() & ~boundary.geometry.is_empty
    ].copy()
    if boundary.empty:
        raise ValueError(f"Field boundary has no usable geometry: {boundary_path}")
    return boundary


def load_sentinel_manifest(manifest_path: Path) -> dict[str, Any]:
    import json

    return json.loads(Path(manifest_path).read_text(encoding="utf-8"))


def masked_ndvi_stats(ndvi_path: Path, boundary: gpd.GeoDataFrame) -> dict[str, Any]:
    """Compute field-masked NDVI statistics for one acquisition.

    Only pixels inside the field boundary and with finite NDVI in [-1, 1] count
    as valid. The valid-pixel fraction is relative to all pixels inside the
    boundary, which is the QC signal used to reject broken acquisitions.
    """

    with rasterio.open(ndvi_path) as source:
        geometries = _projected_geometries(boundary, source.crs)
        inside_mask = geometry_mask(
            geometries,
            out_shape=(source.height, source.width),
            transform=source.transform,
            invert=True,
            all_touched=False,
        )
        array = source.read(1).astype("float64")

    field_pixels = int(inside_mask.sum())
    valid_mask = inside_mask & np.isfinite(array) & (array >= -1.0) & (array <= 1.0)
    valid_pixels = int(valid_mask.sum())
    fraction = float(valid_pixels / field_pixels) if field_pixels else 0.0

    if valid_pixels == 0:
        return {
            "ndvi_mean": np.nan,
            "ndvi_p05": np.nan,
            "ndvi_p95": np.nan,
            "ndvi_range": np.nan,
            "ndvi_valid_pixels": 0,
            "ndvi_field_pixels": field_pixels,
            "valid_pixel_fraction": fraction,
        }

    values = array[valid_mask]
    mean = float(np.nanmean(values))
    p05 = float(np.nanpercentile(values, 5))
    p95 = float(np.nanpercentile(values, 95))
    return {
        "ndvi_mean": mean,
        "ndvi_p05": p05,
        "ndvi_p95": p95,
        "ndvi_range": p95 - p05,
        "ndvi_valid_pixels": valid_pixels,
        "ndvi_field_pixels": field_pixels,
        "valid_pixel_fraction": fraction,
    }


def extract_ndvi_observations(
    field_dir: Path,
    runtime_base: Path,
    boundary: gpd.GeoDataFrame,
    start_year: int,
    end_year: int,
    season_start: tuple[int, int] = DEFAULT_SEASON_START,
    season_end: tuple[int, int] = DEFAULT_SEASON_END,
    min_valid_fraction: float = DEFAULT_MIN_VALID_FRACTION,
) -> pd.DataFrame:
    """Read all Sentinel scenes and emit one observation row per acquisition.

    Every manifest scene produces a row, including missing rasters and scenes
    rejected by QC, so exclusions are auditable rather than silent.
    """

    field_dir = Path(field_dir)
    manifest_path = field_dir / "satellite" / "sentinel" / "manifest.json"
    manifest = load_sentinel_manifest(manifest_path)
    start_md = month_day(*season_start)
    end_md = month_day(*season_end)
    rows: list[dict[str, Any]] = []

    for year_entry in manifest.get("years", []):
        year = year_entry.get("year")
        if year is None or not start_year <= int(year) <= end_year:
            continue
        for scene in year_entry.get("scenes", []):
            if not all(key in scene for key in REQUIRED_NDVI_MANIFEST_KEYS):
                continue
            scene_date = pd.Timestamp(scene["scene_date"]).normalize()
            relative = str(scene["ndvi_tif"])
            ndvi_path = Path(relative)
            if not ndvi_path.is_absolute():
                ndvi_path = Path(runtime_base) / ndvi_path

            md = scene_date.month * 100 + scene_date.day
            in_season = start_md <= md <= end_md
            row: dict[str, Any] = {
                "sensor": "Sentinel-2",
                "scene_id": scene.get("scene_id"),
                "scene_date": scene_date,
                "year": int(scene_date.year),
                "month": int(scene_date.month),
                "day": int(scene_date.day),
                "doy": int(scene_date.dayofyear),
                "season_day": int(
                    season_day_of_year(pd.DatetimeIndex([scene_date]), season_start)[0]
                ),
                "in_season": bool(in_season),
                "cloud_cover_pct": (
                    float(scene["cloud_cover"])
                    if scene.get("cloud_cover") is not None
                    else np.nan
                ),
                "ndvi_path": display_path(ndvi_path, runtime_base),
                "qc_status": "pass",
                "qc_reason": "",
                "qc_detail": "",
                "qc_warning": "",
            }

            if not ndvi_path.exists():
                row.update(
                    {
                        "ndvi_mean": np.nan,
                        "ndvi_p05": np.nan,
                        "ndvi_p95": np.nan,
                        "ndvi_range": np.nan,
                        "ndvi_valid_pixels": 0,
                        "ndvi_field_pixels": 0,
                        "valid_pixel_fraction": 0.0,
                        "qc_status": "excluded",
                        "qc_reason": "missing_ndvi_raster",
                        "qc_detail": f"missing file: {row['ndvi_path']}",
                    }
                )
                rows.append(row)
                continue

            stats = masked_ndvi_stats(ndvi_path, boundary)
            row.update(stats)
            fraction = stats["valid_pixel_fraction"]
            mean = stats["ndvi_mean"]

            if stats["ndvi_valid_pixels"] == 0:
                row["qc_status"] = "excluded"
                row["qc_reason"] = "no_valid_field_pixels"
                row["qc_detail"] = "0 finite NDVI pixels inside the field boundary"
            elif fraction < min_valid_fraction:
                row["qc_status"] = "excluded"
                row["qc_reason"] = "insufficient_valid_field_pixels"
                row["qc_detail"] = (
                    f"valid fraction {fraction:.3f} < threshold {min_valid_fraction:.3f}"
                )
            elif not np.isfinite(mean) or not 0.0 <= mean <= 1.0:
                row["qc_status"] = "excluded"
                row["qc_reason"] = "ndvi_mean_out_of_range"
                row["qc_detail"] = f"mean NDVI {mean!r} outside [0, 1]"
            elif fraction < 0.70:
                row["qc_warning"] = (
                    f"valid fraction {fraction:.3f} is below 0.70 but above threshold"
                )
            if np.isfinite(row["cloud_cover_pct"]) and row["cloud_cover_pct"] > 10.0:
                warning = f"manifest cloud cover {row['cloud_cover_pct']:.1f}%"
                row["qc_warning"] = (
                    f"{row['qc_warning']}; {warning}"
                    if row["qc_warning"]
                    else warning
                )

            row["used_in_panel"] = bool(
                row["qc_status"] == "pass" and row["in_season"]
            )
            rows.append(row)

    frame = pd.DataFrame(rows)
    if frame.empty:
        raise ValueError(f"No Sentinel scenes found for {field_dir} ({start_year}-{end_year})")
    frame = frame.sort_values(["scene_date", "sensor"]).reset_index(drop=True)
    if "used_in_panel" not in frame.columns:
        frame["used_in_panel"] = False
    frame["used_in_panel"] = frame["used_in_panel"].fillna(False).astype(bool)
    return frame


# ---------------------------------------------------------------------------
# CDL crop history
# ---------------------------------------------------------------------------


def cdl_class_counts(
    cdl_path: Path,
    boundary: gpd.GeoDataFrame,
    top_n: int = 5,
) -> dict[str, Any]:
    """Count USDA CDL classes inside a field boundary.

    CDL value 0 is background and is excluded from the denominator. Purity is
    the dominant-class share of all non-background pixels inside the field.
    """

    with rasterio.open(cdl_path) as source:
        geometries = _projected_geometries(boundary, source.crs)
        array, _ = raster_mask(
            source,
            geometries,
            crop=True,
            all_touched=False,
            filled=True,
        )

    codes = array[0].astype("int64").ravel()
    codes = codes[codes != 0]
    total = int(codes.size)
    if total == 0:
        return {
            "crop_code": None,
            "crop_name": "Unknown",
            "purity_pct": 0.0,
            "pixel_count": 0,
            "classes": [],
        }

    counts = np.bincount(codes, minlength=256)
    order = np.argsort(counts)[::-1]
    classes: list[dict[str, Any]] = []
    for code in order[:top_n]:
        pixels = int(counts[code])
        if pixels == 0:
            continue
        classes.append(
            {
                "code": int(code),
                "name": _crop_name(int(code)),
                "pixels": pixels,
                "pct": round(pixels / total * 100.0, 3),
            }
        )
    dominant = classes[0]
    return {
        "crop_code": dominant["code"],
        "crop_name": dominant["name"],
        "purity_pct": dominant["pct"],
        "pixel_count": total,
        "classes": classes,
    }


def build_crop_history(
    field_slug: str,
    boundary: gpd.GeoDataFrame,
    start_year: int,
    end_year: int,
    cdl_raster_for_year: Callable[[int], Path],
    composition_path: Path | None = None,
) -> pd.DataFrame:
    """Build a per-year dominant CDL crop table, including recent raster years."""

    composition = None
    if composition_path is not None and Path(composition_path).exists():
        composition = pd.read_csv(composition_path)

    rows: list[dict[str, Any]] = []
    for year in range(start_year, end_year + 1):
        cdl_path = Path(cdl_raster_for_year(year))
        row: dict[str, Any] = {
            "field_slug": field_slug,
            "year": int(year),
            "cdl_raster": str(cdl_path),
            "crop_code": None,
            "crop_name": "Unknown",
            "purity_pct": 0.0,
            "pixel_count": 0,
            "composition_crop_name": "",
            "composition_pct": np.nan,
            "composition_check": "not_available",
        }
        if not cdl_path.exists():
            row["composition_check"] = "missing_raster"
            rows.append(row)
            continue

        stats = cdl_class_counts(cdl_path, boundary)
        row.update(
            {
                "crop_code": stats["crop_code"],
                "crop_name": stats["crop_name"],
                "purity_pct": stats["purity_pct"],
                "pixel_count": stats["pixel_count"],
            }
        )

        if composition is not None and not composition.empty:
            id_column = "field_id" if "field_id" in composition.columns else None
            if id_column is not None and {"year", "crop_name"}.issubset(composition.columns):
                matches = composition[
                    composition[id_column].astype(str).str.lower()
                    == str(field_slug).lower()
                ]
                matches = matches[matches["year"].astype(int) == int(year)]
                if not matches.empty:
                    best = matches.sort_values(
                        by="pct" if "pct" in matches.columns else "year",
                        ascending=False,
                    ).iloc[0]
                    row["composition_crop_name"] = str(best["crop_name"])
                    if "pct" in matches.columns:
                        row["composition_pct"] = float(best["pct"])
                    same = str(best["crop_name"]).strip().lower() == str(
                        stats["crop_name"]
                    ).strip().lower()
                    row["composition_check"] = "match" if same else "mismatch"

        if row["composition_check"] == "not_available":
            row["composition_check"] = "not_covered"
        rows.append(row)

    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Alignment and summaries
# ---------------------------------------------------------------------------


def _crop_lookup(crop_history: pd.DataFrame | None) -> dict[int, str]:
    if crop_history is None or crop_history.empty:
        return {}
    return {
        int(row["year"]): str(row["crop_name"])
        for _, row in crop_history.iterrows()
    }


def build_ndvi_panel(
    ndvi_observations: pd.DataFrame,
    weather_season: pd.DataFrame,
    crop_history: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Join used NDVI observations to same-day weather without interpolation."""

    obs = ndvi_observations[ndvi_observations["used_in_panel"]].copy()
    if obs.empty:
        raise ValueError("No NDVI observations passed QC inside the season window")
    obs = obs.rename(columns={"scene_date": "date"})
    weather_context = weather_season[
        [
            "date",
            "year",
            "season_day",
            "precip_in",
            "precip_in_cumulative",
            "temp_mean_f",
            "temp_max_f",
            "temp_min_f",
            "gdd_f_cumulative",
        ]
    ].copy()
    panel = obs.merge(weather_context, on=["date", "year"], how="left", validate="one_to_one")
    panel["season_day"] = panel["season_day_y"].fillna(panel["season_day_x"])
    panel = panel.drop(columns=["season_day_x", "season_day_y"])
    crops = _crop_lookup(crop_history)
    panel["crop_name"] = [crops.get(int(year), "Unknown") for year in panel["year"]]
    return panel.sort_values("date").reset_index(drop=True)


def build_daily_panel(
    weather_season: pd.DataFrame,
    ndvi_observations: pd.DataFrame,
    crop_history: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Daily weather table with NDVI columns populated only on scene dates."""

    obs = ndvi_observations[ndvi_observations["used_in_panel"]].copy()
    obs = obs.rename(columns={"scene_date": "date"})
    ndvi_columns = [
        "date",
        "ndvi_mean",
        "ndvi_p05",
        "ndvi_p95",
        "ndvi_range",
        "valid_pixel_fraction",
    ]
    daily = weather_season.merge(
        obs[ndvi_columns],
        on="date",
        how="left",
        validate="one_to_one",
    )
    crops = _crop_lookup(crop_history)
    daily["crop_name"] = [crops.get(int(year), "Unknown") for year in daily["year"]]
    daily["ndvi_observed"] = daily["ndvi_mean"].notna()
    return daily.sort_values("date").reset_index(drop=True)


def summarize_years(
    weather_season: pd.DataFrame,
    ndvi_observations: pd.DataFrame,
    crop_history: pd.DataFrame,
) -> pd.DataFrame:
    """Per-year coverage, weather, NDVI, and crop summary for validation."""

    crops = {
        int(row["year"]): row
        for _, row in crop_history.iterrows()
    }
    used = ndvi_observations[ndvi_observations["used_in_panel"]].copy()
    rows: list[dict[str, Any]] = []

    for year in sorted(weather_season["year"].unique()):
        weather = weather_season[weather_season["year"] == year]
        scenes = used[used["year"] == year].sort_values("scene_date")
        crop = crops.get(int(year))
        gap_days = 0
        gap_start = ""
        gap_end = ""
        if len(scenes) > 1:
            ordered = scenes["scene_date"].reset_index(drop=True)
            gaps = ordered.diff().dt.days
            position = int(gaps.idxmax())
            gap_days = int(gaps.iloc[position])
            gap_start = ordered.iloc[position - 1].strftime("%Y-%m-%d")
            gap_end = ordered.iloc[position].strftime("%Y-%m-%d")
        row: dict[str, Any] = {
            "year": int(year),
            "crop_name": str(crop["crop_name"]) if crop is not None else "Unknown",
            "crop_purity_pct": float(crop["purity_pct"]) if crop is not None else np.nan,
            "weather_days": int(len(weather)),            "precip_in_total": float(weather["precip_in"].sum()),
            "gdd_f_season_total": (
                float(weather["gdd_f_cumulative"].iloc[-1]) if len(weather) else np.nan
            ),
            "temp_mean_f_season": (
                float(weather["temp_mean_f"].mean()) if len(weather) else np.nan
            ),
            "temp_max_f": float(weather["temp_max_f"].max()) if len(weather) else np.nan,
            "temp_min_f": float(weather["temp_min_f"].min()) if len(weather) else np.nan,
            "frost_days": int(weather["frost_day"].sum()),
            "heat_days": int(weather["heat_day"].sum()),
            "hot_days": int(weather["hot_day"].sum()),
            "ndvi_observations": int(len(scenes)),
            "ndvi_first_date": (
                scenes["scene_date"].min().strftime("%Y-%m-%d") if len(scenes) else ""
            ),
            "ndvi_last_date": (
                scenes["scene_date"].max().strftime("%Y-%m-%d") if len(scenes) else ""
            ),
            "ndvi_peak_mean": (
                float(scenes["ndvi_mean"].max()) if len(scenes) else np.nan
            ),
            "ndvi_peak_date": (
                scenes.loc[scenes["ndvi_mean"].idxmax(), "scene_date"].strftime("%Y-%m-%d")
                if len(scenes)
                else ""
            ),
            "ndvi_season_mean": (
                float(scenes["ndvi_mean"].mean()) if len(scenes) else np.nan
            ),
            "ndvi_max_gap_days": gap_days,
            "ndvi_gap_start": gap_start,
            "ndvi_gap_end": gap_end,
        }

        frost = weather[weather["frost_day"]]
        spring = frost[frost["date"].dt.month <= 6]
        autumn = frost[frost["date"].dt.month >= 7]
        row["last_spring_frost"] = (
            spring["date"].max().strftime("%Y-%m-%d") if len(spring) else ""
        )
        row["first_fall_frost"] = (
            autumn["date"].min().strftime("%Y-%m-%d") if len(autumn) else ""
        )
        rows.append(row)

    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Threshold-based event detection for storylines
# ---------------------------------------------------------------------------

# Thresholds are intentionally simple and defensible. They describe the data;
# they do not assert a cause for any NDVI change.
HEAVY_RAIN_IN = 1.0
DRY_DAY_IN = 0.01
DRY_SPELL_MIN_DAYS = 14
HOT_DAY_F = 95.0
FROST_F = 32.0
NDVI_CHANGE_THRESHOLD = 0.20
NDVI_GAP_WARN_DAYS = 45
GDD_MILESTONE_F = 2000.0

EVENT_COLUMNS = (
    "event_id",
    "year",
    "crop_name",
    "category",
    "label",
    "date_start",
    "date_end",
    "value",
    "unit",
    "caption",
    "short_caption",
    "evidence",
    "priority",
)


def _fmt_event_date(value: Any) -> str:
    return pd.Timestamp(value).strftime("%b %d")


def _longest_dry_spell(
    dates: Sequence[Any],
    precip: Sequence[float],
    dry_day_in: float = DRY_DAY_IN,
) -> tuple[pd.Timestamp, pd.Timestamp, int] | None:
    """Return the longest run of days with precipitation below ``dry_day_in``."""

    dry = np.asarray(precip, dtype="float64") < dry_day_in
    best: tuple[pd.Timestamp, pd.Timestamp, int] | None = None
    start: int | None = None
    for index, is_dry in enumerate(dry):
        if is_dry and start is None:
            start = index
        is_last = index == len(dry) - 1
        if start is not None and (not is_dry or is_last):
            end = index if is_dry and is_last else index - 1
            days = end - start + 1
            candidate = (
                pd.Timestamp(dates[start]),
                pd.Timestamp(dates[end]),
                int(days),
            )
            if best is None or candidate[2] > best[2]:
                best = candidate
            start = None
    return best


def detect_season_events(
    weather_season: pd.DataFrame,
    ndvi_observations: pd.DataFrame,
    crop_history: pd.DataFrame | None = None,
    *,
    heavy_rain_in: float = HEAVY_RAIN_IN,
    dry_day_in: float = DRY_DAY_IN,
    dry_spell_min_days: int = DRY_SPELL_MIN_DAYS,
    hot_day_f: float = HOT_DAY_F,
    frost_f: float = FROST_F,
    ndvi_change_threshold: float = NDVI_CHANGE_THRESHOLD,
    ndvi_gap_warn_days: int = NDVI_GAP_WARN_DAYS,
    gdd_milestone_f: float = GDD_MILESTONE_F,
) -> pd.DataFrame:
    """Detect notable weather and NDVI events with fixed, documented rules.

    Rules
    -----
    * NDVI gap: consecutive used observations separated by >= 45 days.
    * NDVI peak: the maximum field-masked mean observation.
    * NDVI change: absolute change between consecutive observations >= 0.20.
    * Heavy rain: daily precipitation >= 1.00 in.
    * Hot day: daily maximum temperature >= 95 degF.
    * Dry spell: >= 14 consecutive days below 0.01 in/day.
    * Frost transition: last spring and first autumn day with Tmin <= 32 degF.
    * GDD milestone: first day cumulative GDD reaches 2,000 degF-days.

    Each row names the source table and columns behind its caption so a report
    can be audited without re-deriving the value.
    """

    required_weather = {"date", "precip_in", "temp_max_f", "temp_min_f", "gdd_f_cumulative"}
    missing_weather = required_weather.difference(weather_season.columns)
    if missing_weather:
        raise ValueError(f"weather_season is missing columns: {sorted(missing_weather)}")
    if "used_in_panel" not in ndvi_observations.columns:
        raise ValueError("ndvi_observations must include used_in_panel")

    crops: dict[int, str] = {}
    if crop_history is not None and not crop_history.empty:
        crops = {
            int(row["year"]): str(row["crop_name"])
            for _, row in crop_history.iterrows()
        }

    used = ndvi_observations[ndvi_observations["used_in_panel"]].copy()
    used = used.rename(columns={"scene_date": "date"})
    used["date"] = pd.to_datetime(used["date"]).dt.normalize()

    rows: list[dict[str, Any]] = []
    for year in sorted(weather_season["year"].unique()):
        weather = weather_season[weather_season["year"] == year].sort_values("date")
        weather = weather.reset_index(drop=True)
        if weather.empty:
            continue
        crop_name = crops.get(int(year), "Unknown")
        observations = used[used["year"] == year].sort_values("date")
        dates = observations["date"].reset_index(drop=True)

        def add(
            category: str,
            label: str,
            date_start: Any,
            date_end: Any,
            value: float,
            unit: str,
            caption: str,
            short_caption: str,
            evidence: str,
            priority: int,
        ) -> None:
            rows.append(
                {
                    "year": int(year),
                    "crop_name": crop_name,
                    "category": category,
                    "label": label,
                    "date_start": pd.Timestamp(date_start).strftime("%Y-%m-%d"),
                    "date_end": pd.Timestamp(date_end).strftime("%Y-%m-%d"),
                    "value": float(value),
                    "unit": unit,
                    "caption": caption,
                    "short_caption": short_caption,
                    "evidence": evidence,
                    "priority": int(priority),
                }
            )

        # Satellite coverage gaps.
        if len(dates) > 1:
            gaps = dates.diff().dt.days.fillna(0).astype(int)
            for position in range(1, len(dates)):
                days = int(gaps.iloc[position])
                if days < ndvi_gap_warn_days:
                    continue
                previous = dates.iloc[position - 1]
                current = dates.iloc[position]
                early = previous.month <= 5
                if early:
                    label = "Early-season NDVI gap"
                    caption = (
                        f"NDVI coverage gap: no clear Sentinel-2 observation for "
                        f"{days} days ({_fmt_event_date(previous)}-{_fmt_event_date(current)})."
                    )
                    priority = 5
                else:
                    label = "NDVI observation gap"
                    caption = (
                        f"NDVI observation gap of {days} days "
                        f"({_fmt_event_date(previous)}-{_fmt_event_date(current)})."
                    )
                    priority = 10
                add(
                    "ndvi_gap",
                    label,
                    previous,
                    current,
                    days,
                    "days",
                    caption,
                    (
                        f"{'Early-season: ' if early else ''}{days}-day NDVI gap: "
                        f"{_fmt_event_date(previous)}-{_fmt_event_date(current)}"
                    ),
                    "season_ndvi_observations.csv [used_in_panel, scene_date]",
                    priority,
                )

        if observations.empty:
            continue

        # NDVI peak.
        peak = observations.loc[observations["ndvi_mean"].idxmax()]
        add(
            "ndvi_peak",
            "NDVI peak",
            peak["date"],
            peak["date"],
            float(peak["ndvi_mean"]),
            "NDVI",
            (
                f"NDVI peak {peak['ndvi_mean']:.3f} on {_fmt_event_date(peak['date'])} "
                f"(p05-p95 {peak['ndvi_p05']:.3f}-{peak['ndvi_p95']:.3f})."
            ),
            f"NDVI peak {peak['ndvi_mean']:.3f} on {_fmt_event_date(peak['date'])}",
            "season_ndvi_panel.csv [ndvi_mean, ndvi_p05, ndvi_p95, date]",
            20,
        )

        # Large observation-to-observation changes, largest first.
        changes: list[tuple[int, float, pd.Series, pd.Series]] = []
        for position in range(1, len(observations)):
            previous = observations.iloc[position - 1]
            current = observations.iloc[position]
            delta = float(current["ndvi_mean"] - previous["ndvi_mean"])
            if abs(delta) >= ndvi_change_threshold:
                changes.append((position, delta, previous, current))
        changes.sort(key=lambda item: abs(item[1]), reverse=True)
        for rank, (_position, delta, previous, current) in enumerate(changes):
            direction = "rise" if delta > 0 else "decline"
            add(
                "ndvi_change",
                f"NDVI {direction} {abs(delta):.2f}",
                previous["date"],
                current["date"],
                delta,
                "NDVI",
                (
                    f"NDVI {delta:+.2f} between {_fmt_event_date(previous['date'])} "
                    f"({previous['ndvi_mean']:.3f}) and {_fmt_event_date(current['date'])} "
                    f"({current['ndvi_mean']:.3f})."
                ),
                (
                    f"NDVI {delta:+.2f}: {_fmt_event_date(previous['date'])} "
                    f"to {_fmt_event_date(current['date'])}"
                ),
                "season_ndvi_panel.csv [ndvi_mean, date]",
                30 + rank,
            )

        # Heaviest rain day.
        rain_index = weather["precip_in"].idxmax()
        rain_max = float(weather.loc[rain_index, "precip_in"])
        rain_total = float(weather["precip_in"].sum())
        if rain_max >= heavy_rain_in:
            add(
                "heavy_rain",
                "Heaviest rain day",
                weather.loc[rain_index, "date"],
                weather.loc[rain_index, "date"],
                rain_max,
                "inches",
                (
                    f"Heaviest rain {rain_max:.2f} in on "
                    f"{_fmt_event_date(weather.loc[rain_index, 'date'])}; "
                    f"season total {rain_total:.2f} in."
                ),
                (
                    f"{rain_max:.2f} in rain on "
                    f"{_fmt_event_date(weather.loc[rain_index, 'date'])}; "
                    f"season {rain_total:.2f} in"
                ),
                "season_daily_weather.csv [PRECTOTCORR, date]",
                40,
            )

        # Hottest day.
        heat_index = weather["temp_max_f"].idxmax()
        heat_max = float(weather.loc[heat_index, "temp_max_f"])
        hot_days = int((weather["temp_max_f"] >= hot_day_f).sum())
        if heat_max >= hot_day_f:
            add(
                "heat_extreme",
                "Hottest day",
                weather.loc[heat_index, "date"],
                weather.loc[heat_index, "date"],
                heat_max,
                "degF",
                (
                    f"Hottest day {heat_max:.1f} degF on "
                    f"{_fmt_event_date(weather.loc[heat_index, 'date'])}; "
                    f"{hot_days} day(s) at or above {hot_day_f:.0f} degF."
                ),
                (
                    f"{heat_max:.1f} °F on "
                    f"{_fmt_event_date(weather.loc[heat_index, 'date'])}; "
                    f"{hot_days} day(s) ≥ {hot_day_f:.0f} °F"
                ),
                "season_daily_weather.csv [T2M_MAX, date]",
                45,
            )

        # Longest dry spell.
        dry = _longest_dry_spell(weather["date"], weather["precip_in"], dry_day_in)
        if dry is not None and dry[2] >= dry_spell_min_days:
            add(
                "dry_spell",
                "Longest dry spell",
                dry[0],
                dry[1],
                dry[2],
                "days",
                (
                    f"Longest dry spell {dry[2]} days "
                    f"({_fmt_event_date(dry[0])}-{_fmt_event_date(dry[1])}) "
                    f"with less than {dry_day_in:.2f} in/day."
                ),
                (
                    f"{dry[2]}-day dry spell: "
                    f"{_fmt_event_date(dry[0])}-{_fmt_event_date(dry[1])}"
                ),
                "season_daily_weather.csv [PRECTOTCORR, date]",
                50,
            )

        # Frost transitions.
        frost = weather[weather["temp_min_f"] <= frost_f]
        spring = frost[frost["date"].dt.month <= 6]
        autumn = frost[frost["date"].dt.month >= 7]
        last_spring = spring["date"].max() if len(spring) else None
        first_fall = autumn["date"].min() if len(autumn) else None
        parts: list[str] = []
        if last_spring is not None:
            parts.append(f"last spring frost {_fmt_event_date(last_spring)}")
        if first_fall is not None:
            parts.append(f"first fall frost {_fmt_event_date(first_fall)}")
        else:
            parts.append("no fall frost at or below 32 degF through Oct 31")
        if last_spring is not None or first_fall is not None:
            if last_spring is not None and first_fall is not None:
                frost_short = (
                    f"Frosts: {_fmt_event_date(last_spring)} to "
                    f"{_fmt_event_date(first_fall)}"
                )
            elif last_spring is not None:
                frost_short = (
                    f"Last spring frost {_fmt_event_date(last_spring)}; "
                    "no fall frost by Oct 31"
                )
            else:
                frost_short = f"First fall frost {_fmt_event_date(first_fall)}"
            add(
                "frost_transition",
                "Frost window",
                last_spring if last_spring is not None else first_fall,
                first_fall if first_fall is not None else last_spring,
                0.0,
                "degF",
                "Frost window: " + "; ".join(parts) + " (daily Tmin).",
                frost_short,
                "season_daily_weather.csv [T2M_MIN, date]",
                55,
            )

        # GDD milestone.
        total_gdd = float(weather["gdd_f_cumulative"].iloc[-1])
        milestone = weather[weather["gdd_f_cumulative"] >= gdd_milestone_f]
        if not milestone.empty:
            reached = milestone.iloc[0]
            add(
                "gdd_milestone",
                f"GDD {gdd_milestone_f:,.0f}",
                reached["date"],
                reached["date"],
                gdd_milestone_f,
                "degF-days",
                (
                    f"Cumulative GDD reached {gdd_milestone_f:,.0f} degF-days on "
                    f"{_fmt_event_date(reached['date'])}; season total {total_gdd:,.0f} degF-days."
                ),
                f"{gdd_milestone_f:,.0f} °F-days by {_fmt_event_date(reached['date'])}",
                "season_daily_weather.csv [gdd_f_cumulative, date]",
                60,
            )

    events = pd.DataFrame(rows, columns=list(EVENT_COLUMNS))
    if events.empty:
        return events
    events = events.sort_values(
        ["year", "priority", "date_start", "category"], kind="stable"
    ).reset_index(drop=True)
    events["event_id"] = (
        events["year"].astype(str)
        + "-"
        + events["category"]
        + "-"
        + (events.groupby(["year", "category"]).cumcount() + 1).astype(str)
    )
    return events
