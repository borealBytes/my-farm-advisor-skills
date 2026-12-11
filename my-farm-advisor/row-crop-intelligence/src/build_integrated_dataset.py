#!/usr/bin/env python3
"""Integrate a grower's existing runtime summaries for the dashboard.

The output is compact and reproducible; original rasters and other raw inputs
remain in their canonical runtime locations.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

try:
    import rasterio
    from rasterio.mask import mask as raster_mask
    from rasterio.warp import transform_geom
except ImportError:  # NDVI raster processing is optional when no rasterio install exists.
    rasterio = None
    raster_mask = None
    transform_geom = None

from scoring import component_scores, soil_health_score

VERSION = "1.1.0"
NDVI_SEASON_START = (4, 1)
NDVI_SEASON_END = (10, 31)
SEASONAL_NDVI_SOURCE = "dated field-masked NDVI scenes; April 1–October 31"


def get_runtime_root() -> Path:
    value = os.environ.get("DATA_PIPELINE_DATA_ROOT", "")
    if not value or not Path(value).expanduser().is_absolute():
        raise SystemExit("DATA_PIPELINE_DATA_ROOT is required and must be an absolute path")
    return Path(value).expanduser().resolve() / "data-pipeline"


def first_csv(directory: Path, pattern: str) -> Path | None:
    return next(iter(sorted(directory.glob(pattern))), None)


def records(path: Path | None) -> list[dict[str, Any]]:
    if path is None or not path.is_file():
        return []
    try:
        return pd.read_csv(path).replace({np.nan: None}).to_dict(orient="records")
    except (OSError, pd.errors.ParserError, UnicodeDecodeError):
        return []


def as_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def field_key(value: Any) -> str:
    return str(value).strip()


def _float_map(rows: list[dict[str, Any]], key_field: str = "field_id") -> dict[str, dict[str, Any]]:
    return {field_key(row.get(key_field)): row for row in rows if row.get(key_field) is not None}


def read_soil_by_field(farm: Path) -> dict[str, dict[str, Any]]:
    path = first_csv(farm / "derived" / "tables", "*_ssurgo_summary.csv")
    output = _float_map(records(path)) if path is not None else {}
    # Incremental soil refreshes may update field summaries without rebuilding
    # the farm-wide table. Merge those canonical field outputs so new records
    # are not hidden by a stale or partial farm summary; field files win on key.
    for field_dir in sorted((farm / "fields").glob("*/soil")):
        row = records(field_dir / "ssurgo_summary.csv")
        if row:
            output[field_dir.parent.name] = row[0]
    return output


SOILGRIDS_PROPERTIES = {
    "phh2o": "soilgrids_ph_0_5cm",
    "soc": "soilgrids_soc_0_5cm",
    "nitrogen": "soilgrids_nitrogen_0_5cm",
    "cec": "soilgrids_cec_0_5cm",
    "clay": "soilgrids_clay_0_5cm",
    "sand": "soilgrids_sand_0_5cm",
}


def read_soilgrids_by_field(root: Path, field_ids: set[str]) -> dict[str, dict[str, Any]]:
    """Read topsoil SoilGrids 250 m summaries without mixing sources or units."""
    path = root / "shared" / "soilgrids" / "tables" / "soilgrids_field_stats.parquet"
    if not path.is_file() or not field_ids:
        return {}
    try:
        frame = pd.read_parquet(path)
    except (ImportError, OSError, ValueError, pd.errors.ParserError):
        return {}
    required = {"field_id", "band", "depth", "mean"}
    if not required.issubset(frame.columns):
        return {}
    frame = frame.loc[
        frame.field_id.astype(str).isin(field_ids) & frame.depth.astype(str).eq("0-5cm")
    ].copy()
    frame["mean"] = pd.to_numeric(frame["mean"], errors="coerce")
    output: dict[str, dict[str, Any]] = {}
    for _, row in frame.iterrows():
        key = SOILGRIDS_PROPERTIES.get(str(row.band))
        if key and pd.notna(row["mean"]):
            output.setdefault(str(row.field_id), {})[key] = float(row["mean"])
    return output


def read_rotation_by_field(farm: Path) -> dict[str, dict[str, Any]]:
    return _float_map(records(first_csv(farm / "derived" / "tables", "*_crop_rotation.csv")))


def read_weather_seasonal(grower: Path, farm: Path) -> dict[tuple[str, int], dict[str, Any]]:
    candidates = [
        grower / "derived" / "eda-story" / "tables" / "field_weather_seasonal.csv",
        first_csv(farm / "derived" / "tables", "*_weather_2021_2025.csv"),
    ]
    output: dict[tuple[str, int], dict[str, Any]] = {}
    for path in candidates:
        for row in records(path):
            fid = row.get("field_id")
            year = row.get("year")
            if fid is None or year is None:
                continue
            try:
                year_int = int(year)
            except (TypeError, ValueError):
                continue
            output[(field_key(fid), year_int)] = row
    return output


def read_monthly_weather(farm: Path, field_id: str) -> list[dict[str, Any]]:
    path = first_csv(farm / "fields" / field_id / "weather", "daily_weather.csv")
    if path is None:
        return []
    try:
        frame = pd.read_csv(path, usecols=lambda col: col in {"date", "PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN"})
        if "date" not in frame or frame.empty:
            return []
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
        frame = frame.dropna(subset=["date"])
        frame["year"] = frame.date.dt.year
        frame["month"] = frame.date.dt.month
        numeric = [col for col in ["PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN"] if col in frame]
        frame[numeric] = frame[numeric].apply(pd.to_numeric, errors="coerce")
        agg = {col: "sum" if col == "PRECTOTCORR" else "mean" for col in numeric}
        monthly = frame.groupby(["year", "month"], as_index=False).agg(agg)
        return [{"field_id": field_id, **row} for row in monthly.to_dict(orient="records")]
    except (OSError, ValueError, pd.errors.ParserError):
        return []


def read_ndvi_records(farm: Path, field_id: str) -> dict[int, dict[str, Any]]:
    field_dir = farm / "fields" / field_id
    output: dict[int, dict[str, Any]] = {}
    join_path = field_dir / "derived" / "tables" / "ndvi_year_crop_join.csv"
    for row in records(join_path):
        try:
            year = int(row["year"])
        except (KeyError, TypeError, ValueError):
            continue
        output.setdefault(year, {}).update({"year": year, "crop_ndvi": row.get("crop_name"), "ndvi_source": "yearly composite"})
        composite = field_dir / "derived" / "features" / f"ndvi_year_{year}_composite.tif"
        if rasterio is not None and composite.is_file():
            try:
                with rasterio.open(composite) as src:
                    values = src.read(1, masked=True).compressed().astype("float64")
                values = values[np.isfinite(values) & (values >= -1.0) & (values <= 1.0)]
                if values.size:
                    output[year].update({
                        "ndvi_mean": float(np.mean(values)),
                        "ndvi_sd": float(np.std(values)),
                        "ndvi_p90": float(np.percentile(values, 90)),
                        "ndvi_pixel_count": int(values.size),
                        "ndvi_source": "annual composite raster",
                    })
            except (OSError, ValueError, rasterio.errors.RasterioError):
                pass
    # Older products may contain summary metrics even without the join table.
    summary = field_dir / "derived" / "summaries" / "ndvi_yearly_summary.json"
    if summary.is_file():
        try:
            payload = json.loads(summary.read_text())
            for row in payload.get("years", []):
                try:
                    year = int(row["year"])
                except (KeyError, TypeError, ValueError):
                    continue
                entry = output.setdefault(year, {"year": year})
                entry["crop_ndvi"] = row.get("crop_name")
                entry.setdefault("ndvi_source", "yearly summary")
        except (OSError, json.JSONDecodeError):
            pass
    return output


def seasonal_ndvi_scene_paths(farm: Path, field_id: str) -> list[Path]:
    """Find dated NDVI scenes in the canonical field satellite asset tree."""
    satellite = farm / "fields" / field_id / "satellite"
    return sorted(satellite.glob("*/*/*/*_ndvi.tif"))


def dated_scene_year(path: Path) -> int | None:
    """Return a scene year only when the scene directory has a valid YYYYMMDD token."""
    try:
        date = datetime.strptime(path.parent.name.rsplit("_", 1)[-1], "%Y%m%d")
    except ValueError:
        return None
    return date.year


def summarize_seasonal_ndvi(
    scene_paths: list[Path], geometry: dict[str, Any] | None, year: int,
) -> dict[str, Any]:
    """Aggregate valid field pixels across dated scenes in the fixed season."""
    empty = {
        "seasonal_mean_ndvi": None,
        "seasonal_min_ndvi": None,
        "seasonal_max_ndvi": None,
        "seasonal_scene_count": 0,
        "seasonal_pixel_count": 0,
        "seasonal_ndvi_source": None,
    }
    if rasterio is None or raster_mask is None or transform_geom is None or not geometry:
        return empty

    start = datetime(int(year), *NDVI_SEASON_START)
    end = datetime(int(year), *NDVI_SEASON_END)
    pixel_sum = 0.0
    pixel_count = 0
    scene_count = 0
    minimum: float | None = None
    maximum: float | None = None
    for path in scene_paths:
        if dated_scene_year(path) != int(year):
            continue
        try:
            scene_date = datetime.strptime(path.parent.name.rsplit("_", 1)[-1], "%Y%m%d")
        except ValueError:
            continue
        if not start <= scene_date <= end:
            continue
        try:
            with rasterio.open(path) as src:
                if src.crs is None:
                    continue
                projected_geometry = transform_geom("EPSG:4326", src.crs, geometry)
                masked, _ = raster_mask(src, [projected_geometry], crop=True, filled=False)
                values = np.asarray(masked[0].compressed(), dtype="float64")
            values = values[np.isfinite(values) & (values >= -1.0) & (values <= 1.0)]
            if not values.size:
                continue
            pixel_sum += float(values.sum(dtype=np.float64))
            pixel_count += int(values.size)
            scene_count += 1
            scene_min = float(np.min(values))
            scene_max = float(np.max(values))
            minimum = scene_min if minimum is None else min(minimum, scene_min)
            maximum = scene_max if maximum is None else max(maximum, scene_max)
        except (OSError, ValueError, rasterio.errors.RasterioError):
            continue

    if not pixel_count:
        return empty
    return {
        "seasonal_mean_ndvi": pixel_sum / pixel_count,
        "seasonal_min_ndvi": minimum,
        "seasonal_max_ndvi": maximum,
        "seasonal_scene_count": scene_count,
        "seasonal_pixel_count": pixel_count,
        "seasonal_ndvi_source": SEASONAL_NDVI_SOURCE,
    }


def source_fingerprint(paths: list[Path]) -> dict[str, str]:
    fingerprint = {}
    for path in sorted(set(paths)):
        if not path.is_file():
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        fingerprint[str(path)] = digest
    return fingerprint


def build(grower_slug: str, root: Path) -> Path:
    grower = root / "growers" / grower_slug
    if not grower.is_dir():
        raise SystemExit(f"Grower not found under runtime root: {grower_slug}")
    fields_out: list[dict[str, Any]] = []
    years_out: list[dict[str, Any]] = []
    monthly_out: list[dict[str, Any]] = []
    features_out: list[dict[str, Any]] = []
    input_files: list[Path] = []
    farms = sorted(path for path in (grower / "farms").iterdir() if path.is_dir())

    for farm in farms:
        boundary_path = farm / "boundary" / "field_boundaries.geojson"
        if not boundary_path.is_file():
            continue
        try:
            geojson = json.loads(boundary_path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Skip invalid boundary {boundary_path}: {exc}", file=sys.stderr)
            continue
        input_files.append(boundary_path)
        soil_map = read_soil_by_field(farm)
        farm_field_ids = {
            field_key((feature.get("properties") or {}).get("field_id", (feature.get("properties") or {}).get("field_slug", "")))
            for feature in geojson.get("features", [])
        }
        soilgrids_map = read_soilgrids_by_field(root, farm_field_ids)
        soilgrids_table = root / "shared" / "soilgrids" / "tables" / "soilgrids_field_stats.parquet"
        if soilgrids_table.is_file():
            input_files.append(soilgrids_table)
        rotation_map = read_rotation_by_field(farm)
        weather_map = read_weather_seasonal(grower, farm)
        soil_table = first_csv(farm / "derived" / "tables", "*_ssurgo_summary.csv")
        field_soil_summaries = sorted((farm / "fields").glob("*/soil/ssurgo_summary.csv"))
        rotation_table = first_csv(farm / "derived" / "tables", "*_crop_rotation.csv")
        seasonal_table = grower / "derived" / "eda-story" / "tables" / "field_weather_seasonal.csv"
        weather_table = first_csv(farm / "derived" / "tables", "*_weather_2021_2025.csv")
        input_files.extend(path for path in [soil_table, rotation_table, seasonal_table, weather_table] if path)
        input_files.extend(field_soil_summaries)
        farm_scene_paths = sorted((farm / "fields").glob("*/satellite/*/*/*/*_ndvi.tif"))
        farm_scene_years = {
            scene_year for path in farm_scene_paths
            if (scene_year := dated_scene_year(path)) is not None
        }
        input_files.extend(farm_scene_paths)

        for feature in geojson.get("features", []):
            props = feature.get("properties") or {}
            fid = field_key(props.get("field_id", props.get("field_slug", "")))
            if not fid:
                continue
            soil = soil_map.get(fid, {})
            soilgrids = soilgrids_map.get(fid, {})
            rotation = rotation_map.get(fid, {})
            ndvi_by_year = read_ndvi_records(farm, fid)
            scene_paths = seasonal_ndvi_scene_paths(farm, fid)
            scene_years = farm_scene_years | set(ndvi_by_year)
            daily_weather_path = farm / "fields" / fid / "weather" / "daily_weather.csv"
            if daily_weather_path.is_file():
                input_files.append(daily_weather_path)
            ndvi_join_path = farm / "fields" / fid / "derived" / "tables" / "ndvi_year_crop_join.csv"
            if ndvi_join_path.is_file():
                input_files.append(ndvi_join_path)
            yearly_summary_path = farm / "fields" / fid / "derived" / "summaries" / "ndvi_yearly_summary.json"
            if yearly_summary_path.is_file():
                input_files.append(yearly_summary_path)
            for composite_path in (farm / "fields" / fid / "derived" / "features").glob("ndvi_year_*_composite.tif"):
                input_files.append(composite_path)
            monthly_out.extend(read_monthly_weather(farm, fid))
            seasonal_by_year = {
                year: summarize_seasonal_ndvi(scene_paths, feature.get("geometry"), year)
                for year in sorted(scene_years)
            }
            seasonal_year_count = sum(summary["seasonal_pixel_count"] > 0 for summary in seasonal_by_year.values())
            field = {
                "grower_slug": grower_slug,
                "farm_slug": farm.name,
                "field_id": fid,
                "state": props.get("state"),
                "county": props.get("county"),
                "area_acres": as_float(props.get("area_acres")),
                "area_ha": as_float(props.get("area_ha_est")),
                "crop": props.get("crop"),
                "soil_source": soil.get("soil_source"),
                "avg_om_pct": as_float(soil.get("avg_om_pct")),
                "avg_ph": as_float(soil.get("avg_ph")),
                "total_aws_inches": as_float(soil.get("total_aws_inches")),
                "avg_cec": as_float(soil.get("avg_cec")),
                "avg_clay_pct": as_float(soil.get("avg_clay_pct")),
                "avg_sand_pct": as_float(soil.get("avg_sand_pct")),
                "dominant_soil": soil.get("dominant_soil"),
                "drainage_class": soil.get("drainage_class"),
                "erosion_risk": soil.get("erosion_risk"),
                "ph_constraint": soil.get("ph_constraint"),
                "soil_health_score": soil_health_score(soil),
                "soil_score_components": sum(value is not None for value in component_scores(soil).values()),
                **{property_name: soilgrids.get(property_name) for property_name in SOILGRIDS_PROPERTIES.values()},
                "soilgrids_source": "SoilGrids 250 m global model" if soilgrids else None,
                "soilgrids_property_count": len(soilgrids),
                "rotation_sequence": rotation.get("rotation_sequence"),
                "predicted_next_crop": rotation.get("predicted_next_crop"),
                "rotation_confidence": rotation.get("rotation_confidence"),
                "ndvi_year_count": sum("ndvi_mean" in row for row in ndvi_by_year.values()),
                "seasonal_ndvi_year_count": seasonal_year_count,
                "data_status": "Complete" if soil and seasonal_year_count else "Partial source coverage",
            }
            fields_out.append(field)

            years = set(scene_years)
            years.update(year for (weather_fid, year) in weather_map if weather_fid == fid)
            for year in sorted(years):
                ndvi = ndvi_by_year.get(year, {})
                seasonal = seasonal_by_year.get(year, {})
                weather = weather_map.get((fid, year), {})
                years_out.append({
                    "grower_slug": grower_slug,
                    "farm_slug": farm.name,
                    "field_id": fid,
                    "year": year,
                    "crop": ndvi.get("crop_ndvi") or (props.get("crop") if year == int(props.get("year", 0) or 0) else None),
                    "ndvi_mean": ndvi.get("ndvi_mean"),
                    "ndvi_sd": ndvi.get("ndvi_sd"),
                    "ndvi_p90": ndvi.get("ndvi_p90"),
                    "ndvi_pixel_count": ndvi.get("ndvi_pixel_count"),
                    "ndvi_source": ndvi.get("ndvi_source"),
                    "seasonal_mean_ndvi": seasonal.get("seasonal_mean_ndvi"),
                    "seasonal_min_ndvi": seasonal.get("seasonal_min_ndvi"),
                    "seasonal_max_ndvi": seasonal.get("seasonal_max_ndvi"),
                    "seasonal_scene_count": seasonal.get("seasonal_scene_count", 0),
                    "seasonal_pixel_count": seasonal.get("seasonal_pixel_count", 0),
                    "seasonal_ndvi_source": seasonal.get("seasonal_ndvi_source"),
                    "season_precip_mm": as_float(weather.get("season_precip_mm")),
                    "gdd10": as_float(weather.get("gdd10")),
                    "mean_temp_c": as_float(weather.get("mean_temp_c")),
                    "hot_days_30": as_float(weather.get("hot_days_30")),
                    "hot_days_35": as_float(weather.get("hot_days_35")),
                    "wet_days_25mm": as_float(weather.get("wet_days_25mm")),
                    "mean_solar_mj_m2_day": as_float(weather.get("mean_solar_mj_m2_day")),
                })

            feature_copy = json.loads(json.dumps(feature))
            feature_copy.setdefault("properties", {}).update({
                "field_id": fid,
                "farm_slug": farm.name,
                "area_acres": field["area_acres"],
                "crop": field["crop"],
                "soil_health_score": field["soil_health_score"],
            })
            features_out.append(feature_copy)

    if not fields_out:
        raise SystemExit(f"No usable farm boundary features found for {grower_slug}")
    output = grower / "derived" / "row-crop-intelligence"
    output.mkdir(parents=True, exist_ok=True)
    fields_path = output / "field_summary.csv"
    years_path = output / "field_year.csv"
    weather_path = output / "weather_monthly.csv"
    geojson_path = output / "field_boundaries.geojson"
    pd.DataFrame(fields_out).sort_values(["farm_slug", "field_id"]).to_csv(fields_path, index=False)
    pd.DataFrame(years_out, columns=[
        "grower_slug", "farm_slug", "field_id", "year", "crop",
        "ndvi_mean", "ndvi_sd", "ndvi_p90", "ndvi_pixel_count", "ndvi_source",
        "seasonal_mean_ndvi", "seasonal_min_ndvi", "seasonal_max_ndvi",
        "seasonal_scene_count", "seasonal_pixel_count", "seasonal_ndvi_source",
        "season_precip_mm", "gdd10", "mean_temp_c", "hot_days_30",
        "hot_days_35", "wet_days_25mm", "mean_solar_mj_m2_day",
    ]).sort_values(["farm_slug", "field_id", "year"]).to_csv(years_path, index=False)
    pd.DataFrame(monthly_out, columns=["field_id", "year", "month", "PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN"]).to_csv(weather_path, index=False)
    geojson_path.write_text(json.dumps({"type": "FeatureCollection", "features": features_out}, separators=(",", ":")))
    manifest = {
        "skill": "row-crop-intelligence",
        "version": VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "grower_slug": grower_slug,
        "field_count": len(fields_out),
        "field_year_count": len(years_out),
        "fields_with_soil_score": sum(row["soil_health_score"] is not None for row in fields_out),
        "fields_with_soilgrids": sum(row["soilgrids_property_count"] > 0 for row in fields_out),
        "fields_with_ndvi": sum(row["seasonal_ndvi_year_count"] > 0 for row in fields_out),
        "outputs": [p.name for p in [fields_path, years_path, weather_path, geojson_path]],
        "inputs_sha256": source_fingerprint(input_files),
        "notes": [
            "Missing observations remain empty; they are not imputed as zero.",
            "Soil health score is a screening heuristic, not a certified soil test or recommendation.",
            "SoilGrids 250 m modeled topsoil properties are kept distinct from SSURGO survey summaries and are not used in the SSURGO-based screening score.",
            "Primary dashboard NDVI is calculated from valid field-masked pixels in dated scenes acquired April 1–October 31; years with no valid in-window pixels remain null.",
            "Annual composite NDVI columns are retained as source/compatibility outputs and are not the dashboard's primary NDVI values.",
        ],
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grower-slug", required=True, help="Grower directory slug under runtime growers/")
    args = parser.parse_args()
    out = build(args.grower_slug, get_runtime_root())
    print(f"Integrated grower dataset: {out}")


if __name__ == "__main__":
    main()
