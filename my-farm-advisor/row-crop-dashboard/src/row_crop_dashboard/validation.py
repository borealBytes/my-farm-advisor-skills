"""Validation of the Phase 3 integrated agricultural data model."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd

from .config import DashboardConfig, discover_field_years, discover_fields, natural_sort_key
from .dependencies import (
    BAND_SPECS,
    DEFAULT_DEPTH_INTERVALS,
    DEFAULT_MIN_VALID_FRACTION,
    EXTREME_HEAT_C,
    FROST_C,
    GDD_BASE_C,
    GDD_CAP_C,
    HEAVY_PRECIPITATION_MM,
    HOT_DAY_C,
    NDVI_CHANGE_THRESHOLD,
    NDVI_VALID_MAX,
    NDVI_VALID_MIN,
    sha256_file,
)
from .integrate import (
    DAILY_WEATHER_COLUMNS,
    SOILGRIDS_PROPERTIES,
    SOIL_PROPERTY_COLUMNS,
    SSURGO_PROPERTIES,
)
from .loaders import (
    load_crop_composition,
    load_field_metadata,
    load_legacy_ndvi_joins,
    load_sensor_manifest,
    load_soilgrids_stats,
    load_ssurgo_map_unit_fractions,
    load_ssurgo_tables,
    resolve_field_paths,
)
from .preservation import compare_runtime_to_baseline
from .provenance import to_json_safe, utc_now_iso, write_json

EXPECTED_OUTPUT_FILES = {
    "field_master_geojson": "field_master.geojson",
    "field_master_csv": "field_master.csv",
    "field_year_master_csv": "field_year_master.csv",
    "daily_weather_csv": "daily_weather.csv",
    "ndvi_observations_csv": "ndvi_observations.csv",
    "soil_properties_csv": "soil_properties.csv",
    "soil_ssurgo_summary_csv": "soil_ssurgo_summary.csv",
    "coverage_by_field_year_csv": "data_coverage_by_field_year.csv",
}

SSURGO_UNITS = {
    "organic_matter": "%",
    "ph_1to1_water": "pH (1:1 H2O)",
    "available_water_capacity_ratio": "cm/cm",
    "clay": "%",
    "sand": "%",
    "silt": "%",
    "bulk_density_third_bar": "g/cm3",
    "cec_ph7": "cmol(+)/kg",
}


def gdd_daily_values(tmax: pd.Series | np.ndarray, tmin: pd.Series | np.ndarray) -> np.ndarray:
    """Assignment 2/3 GDD formula: max(0, min((Tmax + Tmin) / 2, 30) - 10)."""
    tmax_arr = np.asarray(tmax, dtype="float64")
    tmin_arr = np.asarray(tmin, dtype="float64")
    tmean = (tmax_arr + tmin_arr) / 2.0
    capped = np.minimum(tmean, GDD_CAP_C)
    return np.maximum(0.0, capped - GDD_BASE_C)


def classify_ndvi_quality(
    valid_pixels: int | float,
    field_pixels: int | float,
    min_valid_fraction: float = DEFAULT_MIN_VALID_FRACTION,
) -> str:
    """Return the explicit quality flag for one NDVI scene."""
    valid = float(valid_pixels)
    total = float(field_pixels)
    if total <= 0:
        raise ValueError("field_pixels must be positive")
    if valid <= 0:
        return "no_valid_pixels"
    fraction = valid / total
    if fraction < min_valid_fraction:
        return "low_valid_fraction"
    return "ok"


def expected_change_type(
    delta: float | None,
    threshold: float = NDVI_CHANGE_THRESHOLD,
) -> str:
    """Return the approved NDVI change label for a delta (baseline when missing)."""
    if delta is None or (isinstance(delta, float) and np.isnan(delta)):
        return "baseline"
    if delta >= threshold:
        return "increase"
    if delta <= -threshold:
        return "decline"
    return "stable"


def _add(
    checks: list[dict[str, Any]],
    check_id: str,
    description: str,
    passed: bool,
    details: Any = None,
) -> None:
    checks.append(
        {
            "id": check_id,
            "description": description,
            "passed": bool(passed),
            "details": to_json_safe(details),
        }
    )


def _bool_values(series: pd.Series) -> pd.Series:
    return series.map(lambda value: value is True or str(value).strip().lower() == "true")


def _load_outputs(
    output_dir: Path,
) -> tuple[dict[str, Any], dict[str, Path]]:
    paths = {key: output_dir / name for key, name in EXPECTED_OUTPUT_FILES.items()}
    paths["manifest"] = output_dir / "data_coverage_manifest.json"
    frames: dict[str, Any] = {
        "field_master_geojson": gpd.read_file(paths["field_master_geojson"], engine="pyogrio"),
        "field_master_csv": pd.read_csv(paths["field_master_csv"]),
        "field_year_master": pd.read_csv(paths["field_year_master_csv"]),
        "daily_weather": pd.read_csv(paths["daily_weather_csv"]),
        "ndvi_observations": pd.read_csv(paths["ndvi_observations_csv"]),
        "soil_properties": pd.read_csv(paths["soil_properties_csv"]),
        "soil_ssurgo_summary": pd.read_csv(paths["soil_ssurgo_summary_csv"]),
        "coverage_by_field_year": pd.read_csv(paths["coverage_by_field_year_csv"]),
    }
    frames["manifest"] = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    return frames, paths


def _validate_files_and_manifest(
    config: DashboardConfig,
    frames: dict[str, Any],
    paths: dict[str, Path],
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    missing = [key for key, path in paths.items() if not path.is_file() or path.stat().st_size == 0]
    _add(
        checks,
        "all_output_files_exist",
        "All 8 integrated tables and the coverage/provenance manifest exist and are non-empty",
        not missing,
        {"missing": missing, "files": {key: paths[key].name for key in paths}},
    )
    manifest = frames["manifest"]
    hash_mismatches = []
    for key, expected_name in EXPECTED_OUTPUT_FILES.items():
        record = manifest.get("outputs", {}).get(key)
        if not record:
            hash_mismatches.append({"output": key, "error": "missing manifest record"})
            continue
        if record.get("relative_path", "").split("/")[-1] != expected_name:
            hash_mismatches.append(
                {"output": key, "error": "unexpected relative_path", "value": record.get("relative_path")}
            )
        path = paths[key]
        if path.is_file():
            current = sha256_file(path)
            if current != record.get("sha256"):
                hash_mismatches.append(
                    {
                        "output": key,
                        "expected_sha256": record.get("sha256"),
                        "current_sha256": current,
                    }
                )
            if int(path.stat().st_size) != int(record.get("bytes", -1)):
                hash_mismatches.append(
                    {
                        "output": key,
                        "expected_bytes": record.get("bytes"),
                        "current_bytes": path.stat().st_size,
                    }
                )
    _add(
        checks,
        "manifest_output_hashes_match_files",
        "Coverage/provenance manifest records exact SHA-256 and byte size for every output table",
        not hash_mismatches,
        {"mismatches": hash_mismatches},
    )
    required_manifest_sections = [
        "schema_version",
        "phase",
        "project",
        "generated_at_utc",
        "config",
        "scope",
        "definitions",
        "units",
        "source_inputs",
        "outputs",
        "coverage",
        "limitations",
        "preservation",
        "validation",
    ]
    correction_enabled = bool(config.sentinel2_correction_enabled)
    if correction_enabled:
        required_manifest_sections = required_manifest_sections + ["sentinel2_correction"]
    missing_sections = [key for key in required_manifest_sections if key not in manifest]
    units = manifest.get("units", {})
    unit_errors = []
    if units.get("weather", {}).get("T2M") != "degC":
        unit_errors.append("weather T2M unit")
    if units.get("weather", {}).get("PRECTOTCORR") != "mm/day":
        unit_errors.append("weather PRECTOTCORR unit")
    if units.get("weather", {}).get("gdd_c_day") != "degC-day":
        unit_errors.append("weather gdd_c_day unit")
    soilgrids_units = units.get("soil", {}).get("soilgrids_units_by_band", {})
    for band, spec in BAND_SPECS.items():
        if soilgrids_units.get(band) != spec["unit"]:
            unit_errors.append(f"SoilGrids {band} unit")
    _add(
        checks,
        "manifest_required_sections_and_units",
        "Manifest contains required provenance sections and explicit weather/soil units",
        not missing_sections and not unit_errors,
        {"missing_sections": missing_sections, "unit_errors": unit_errors},
    )
    scope = manifest.get("scope", {})
    expected_fields = list(sorted(config.expected_field_ids, key=natural_sort_key))
    scope_ok = (
        scope.get("grower_slug") == config.grower_slug
        and scope.get("farm_slug") == config.farm_slug
        and scope.get("years") == list(config.years)
        and scope.get("field_count") == 10
        and scope.get("field_year_count") == 50
        and scope.get("fields") == expected_fields
    )
    _add(
        checks,
        "manifest_scope_matches_config",
        "Manifest scope records exact grower/farm/10 fields/50 field-years/2021-2025",
        scope_ok,
        {"scope": scope},
    )
    if correction_enabled:
        correction = manifest.get("sentinel2_correction")
        correction_errors: list[str] = []
        if str(manifest.get("schema_version")) != "2.0":
            correction_errors.append(
                f"schema_version {manifest.get('schema_version')!r} != '2.0'"
            )
        if not isinstance(correction, dict):
            correction_errors.append("missing sentinel2_correction provenance")
        else:
            if correction.get("status") != "applied_metadata_verified_boa_add_offset":
                correction_errors.append("unexpected correction status")
            if correction.get("metadata_snapshot") != "sentinel2_scene_metadata.json":
                correction_errors.append("unexpected metadata snapshot name")
            if config.sentinel2_metadata_sha256 and correction.get(
                "metadata_snapshot_sha256"
            ) != config.sentinel2_metadata_sha256:
                correction_errors.append("metadata snapshot SHA-256 mismatch")
            if int(correction.get("metadata_scene_count", -1)) != 62 or int(
                correction.get("manifest_scene_count", -1)
            ) != 62:
                correction_errors.append("scene counts are not 62/62")
            if int(correction.get("offset_applied_scene_count", -1)) != 52 or int(
                correction.get("no_offset_scene_count", -1)
            ) != 10:
                correction_errors.append("offset/no-offset scene counts are not 52/10")
            if correction.get("boa_quantification_value") != "10000":
                correction_errors.append("BOA quantification value is not 10000")
            stats = correction.get("statistics", {})
            expected_stats = {
                "sentinel_peak_mean_before": 0.673313,
                "sentinel_peak_mean_after": 0.875092,
                "sentinel_2021_peak_mean_before": 0.882534,
                "sentinel_2021_peak_mean_after": 0.882534,
                "sentinel_2022_plus_peak_mean_before": 0.621007,
                "sentinel_2022_plus_peak_mean_after": 0.873231,
                "landsat_peak_mean": 0.901882,
                "sentinel_eligible_field_year_count": 50,
                "sentinel_eligible_observation_count": 282,
            }
            for key, expected in expected_stats.items():
                value = stats.get(key)
                if value is None or abs(float(value) - expected) > 1e-5:
                    correction_errors.append(f"stat {key} {value!r} != {expected}")
        _add(
            checks,
            "sentinel2_correction_provenance",
            "Phase 6 manifest records metadata-verified Sentinel-2 BOA_ADD_OFFSET correction, scene counts, snapshot hash, double-correction guard, and before/after/minus-Landsat statistics",
            not correction_errors,
            {"errors": correction_errors, "correction": correction},
        )
    return {"manifest": manifest}


def _validate_field_master(
    config: DashboardConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    gdf = frames["field_master_geojson"]
    csv_frame = frames["field_master_csv"]
    fields = sorted(discover_fields(config), key=natural_sort_key)
    geometry_errors: list[str] = []
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        geometry_errors.append(f"CRS is {gdf.crs}")
    if len(gdf) != 10:
        geometry_errors.append(f"row count {len(gdf)}")
    if gdf["field_slug"].duplicated().any():
        geometry_errors.append("duplicate field_slug")
    if sorted(gdf["field_slug"].astype(str).tolist(), key=natural_sort_key) != fields:
        geometry_errors.append("field_slug set mismatch")
    if not bool(gdf.geometry.is_valid.all()):
        geometry_errors.append("invalid geometry")
    if bool(gdf.geometry.isna().any()) or bool(gdf.geometry.is_empty.any()):
        geometry_errors.append("empty or missing geometry")
    if set(gdf.geometry.geom_type) - {"Polygon", "MultiPolygon"}:
        geometry_errors.append(f"unsupported geometry types {sorted(set(gdf.geometry.geom_type))}")
    farm_boundary = gpd.read_file(
        config.farm_root / "boundary" / "field_boundaries.geojson", engine="pyogrio"
    ).set_index("field_id")
    for row in gdf.itertuples(index=False):
        if not bool(row.geometry.equals(farm_boundary.loc[str(row.field_slug)].geometry)):
            geometry_errors.append(f"{row.field_slug} geometry differs from farm boundary")
        projected = gpd.GeoSeries([row.geometry], crs="EPSG:4326").to_crs(5070)
        recomputed_ha = float(projected.area.iloc[0]) / 10_000.0
        if abs(recomputed_ha - float(row.geometry_area_ha)) > 1e-4:
            geometry_errors.append(f"{row.field_slug} geometry_area_ha mismatch")
        if abs(recomputed_ha - float(row.boundary_area_ha_est)) > 0.05:
            geometry_errors.append(
                f"{row.field_slug} area differs from boundary estimate by {abs(recomputed_ha - float(row.boundary_area_ha_est)):.4f} ha"
            )
        expected_acres = recomputed_ha * 2.471053814671653
        if abs(expected_acres - float(row.geometry_area_acres)) > 0.01:
            geometry_errors.append(f"{row.field_slug} geometry_area_acres mismatch")
        meta = load_field_metadata(config, str(row.field_slug))
        if str(row.field_registry_id) != str(meta.get("field_id")):
            geometry_errors.append(f"{row.field_slug} field_registry_id mismatch")
        if str(row.state) != "IA" or str(row.country) != "US":
            geometry_errors.append(f"{row.field_slug} state/country mismatch")
        if abs(float(row.centroid_lon) - float(row.weather_lon)) > 0.01 or abs(
            float(row.centroid_lat) - float(row.weather_lat)
        ) > 0.01:
            geometry_errors.append(f"{row.field_slug} weather lat/lon far from centroid")
    if len(csv_frame) != len(gdf):
        geometry_errors.append("field_master.csv row count mismatch")
    compare_columns = [column for column in csv_frame.columns if column in gdf.columns]
    if any(
        [str(value) for value in gdf[column].reset_index(drop=True)]
        != [str(value) for value in csv_frame[column].reset_index(drop=True)]
        for column in compare_columns
    ):
        geometry_errors.append("field_master.csv attributes differ from GeoJSON")
    _add(
        checks,
        "field_master_geometry_acreage_identifiers",
        "Field master has exact 10 valid EPSG:4326 geometries matching farm/per-field boundaries, areas, registry IDs, and weather coordinates",
        not geometry_errors,
        {"errors": geometry_errors, "max_area_diff_ha": float(gdf["area_ha_abs_diff"].max())},
    )


def _validate_field_year_master(
    config: DashboardConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    frame = frames["field_year_master"]
    fields = sorted(discover_fields(config), key=natural_sort_key)
    expected_pairs = set(discover_field_years(config, fields))
    actual_pairs = set(zip(frame["field_slug"].astype(str), frame["year"].astype(int)))
    key_errors: list[str] = []
    if len(frame) != 50:
        key_errors.append(f"row count {len(frame)}")
    if frame.duplicated(subset=["field_slug", "year"]).any():
        key_errors.append("duplicate field-year rows")
    if actual_pairs != expected_pairs:
        key_errors.append(
            f"missing={sorted(expected_pairs - actual_pairs)}, extra={sorted(actual_pairs - expected_pairs)}"
        )
    _add(
        checks,
        "field_year_master_exact_50_unique",
        "Field-year master has exact 10 fields x 5 years = 50 unique field-year rows with no duplicates",
        not key_errors,
        {"errors": key_errors, "rows": int(len(frame))},
    )

    crop_errors: list[str] = []
    crop_data = load_crop_composition(config, fields)
    dominant = crop_data["dominant"].rename(columns={"field_slug": "field_slug"})
    merged = frame.merge(
        dominant[
            [
                "field_slug",
                "year",
                "crop_code",
                "crop_name",
                "crop_dominant_pct",
                "crop_dominant_pixel_count",
                "crop_composition_pct_sum",
            ]
        ],
        on=["field_slug", "year"],
        how="left",
        suffixes=("", "_authoritative"),
        indicator=True,
    )
    if not (merged["_merge"] == "both").all():
        crop_errors.append("field-year master does not join authoritative crop table")
    else:
        for column in [
            "crop_code",
            "crop_name",
            "crop_dominant_pct",
            "crop_dominant_pixel_count",
            "crop_composition_pct_sum",
        ]:
            left = merged[column]
            right = merged[f"{column}_authoritative"]
            if column in {"crop_name"}:
                mismatch = left.astype(str) != right.astype(str)
            else:
                mismatch = (pd.to_numeric(left) - pd.to_numeric(right)).abs() > 1e-9
            if bool(mismatch.any()):
                crop_errors.append(f"{column} differs from authoritative CDL composition")
    if (frame["crop_name"].astype(str).str.strip().str.lower() == "unknown").any():
        crop_errors.append("Unknown crop label remains in integrated field-year master")
    if (frame["crop_source"].astype(str) != "cdl").any():
        crop_errors.append("non-cdl crop_source")
    if not _bool_values(frame["crop_unknown_flag"]).eq(False).all():
        crop_errors.append("crop_unknown_flag not false")
    if (pd.to_numeric(frame["crop_dominant_pct"]) < 80.0).any():
        crop_errors.append("dominant crop purity below 80%")
    if (pd.to_numeric(frame["crop_composition_pct_sum"]) > 100.0 + 1e-6).any():
        crop_errors.append("crop composition pct sum exceeds 100")
    if (pd.to_numeric(frame["crop_unclassified_pct"]) < 0).any():
        crop_errors.append("negative crop_unclassified_pct")
    legacy_unknown = frame[
        frame["legacy_ndvi_join_crop_name"].astype(str) == "Unknown"
    ]
    if len(legacy_unknown) != 10 or not _bool_values(
        legacy_unknown["legacy_crop_unknown_resolved"]
    ).all():
        crop_errors.append("legacy r1-r5 2024/2025 Unknown labels not all resolved")
    if not _bool_values(frame["crop_dominant_majority"]).all():
        crop_errors.append("not all dominant crops are >=50% majority")
    if not _bool_values(frame["crop_purity_ge_80pct"]).all():
        crop_errors.append("not all field-years meet >=80% purity")
    _add(
        checks,
        "crop_classification_cdl_purity_resolution",
        "Crop classification uses authoritative CDL composition, resolves all 10 legacy r1-r5 2024/2025 Unknown labels without rewriting NDVI outputs, and meets >=80% purity",
        not crop_errors,
        {
            "errors": crop_errors,
            "crop_counts": frame["crop_name"].value_counts().sort_index().to_dict(),
            "dominant_share_min_pct": float(pd.to_numeric(frame["crop_dominant_pct"]).min()),
            "composition_pct_sum_range": [
                float(pd.to_numeric(frame["crop_composition_pct_sum"]).min()),
                float(pd.to_numeric(frame["crop_composition_pct_sum"]).max()),
            ],
            "legacy_unknown_resolved_count": int(len(legacy_unknown)),
        },
    )

    join_errors: list[str] = []
    legacy_joins = load_legacy_ndvi_joins(config, fields)
    if not _bool_values(frame["legacy_ndvi_composite_exists"]).all():
        join_errors.append("legacy NDVI composite TIF missing")
    if not _bool_values(frame["ndvi_composite_scene_count_matches_sensors"]).all():
        join_errors.append("composite scene_count does not equal Sentinel + Landsat scene count")
    if frame["legacy_ndvi_composite_tif"].isna().any():
        join_errors.append("legacy_ndvi_composite_tif missing")
    legacy_keys = set(zip(legacy_joins["field_slug"], legacy_joins["year"]))
    if legacy_keys != expected_pairs:
        join_errors.append("legacy NDVI join field-year coverage mismatch")
    _add(
        checks,
        "ndvi_legacy_join_integrity",
        "Legacy NDVI joins remain read-only and join 1:1 to all 50 field-years with existing composite TIFs and matching sensor scene counts",
        not join_errors,
        {"errors": join_errors, "joined_rows": int(len(frame))},
    )
    return {
        "crop_counts": frame["crop_name"].value_counts().sort_index().to_dict(),
        "dominant_share_min_pct": float(pd.to_numeric(frame["crop_dominant_pct"]).min()),
    }


def _validate_weather(
    config: DashboardConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    weather = frames["daily_weather"]
    errors: list[str] = []
    if list(weather.columns) != DAILY_WEATHER_COLUMNS:
        errors.append("daily weather column schema mismatch")
    if len(weather) != 18260:
        errors.append(f"row count {len(weather)} != 18260")
    required_numeric = [
        "lat",
        "lon",
        "T2M",
        "T2M_MAX",
        "T2M_MIN",
        "PRECTOTCORR",
        "ALLSKY_SFC_SW_DWN",
        "RH2M",
        "WS10M",
    ]
    for column in required_numeric:
        if pd.to_numeric(weather[column], errors="coerce").isna().any():
            errors.append(f"missing/non-numeric {column}")
    weather = weather.copy()
    weather["date"] = pd.to_datetime(weather["date"])
    weather["year"] = pd.to_numeric(weather["year"], errors="coerce").astype(int)
    season_mask = _bool_values(weather["in_growing_season"])
    weather["_season"] = season_mask
    for (field_slug, year), group in weather.groupby(["field_slug", "year"], sort=False):
        expected_days = 366 if pd.Timestamp(year=int(year), month=1, day=1).is_leap_year else 365
        if len(group) != expected_days:
            errors.append(f"{field_slug} {year} has {len(group)} days")
        dates = group["date"].sort_values()
        if dates.iloc[0] != pd.Timestamp(year=int(year), month=1, day=1) or dates.iloc[-1] != pd.Timestamp(
            year=int(year), month=12, day=31
        ):
            errors.append(f"{field_slug} {year} calendar bounds mismatch")
        if dates.duplicated().any():
            errors.append(f"{field_slug} {year} duplicate dates")
        season = group[group["_season"]].sort_values("date")
        if len(season) != 183:
            errors.append(f"{field_slug} {year} growing-season days {len(season)} != 183")
        expected_start = pd.Timestamp(year=int(year), month=4, day=1)
        expected_end = pd.Timestamp(year=int(year), month=9, day=30)
        if len(season) and (
            season["date"].iloc[0] != expected_start or season["date"].iloc[-1] != expected_end
        ):
            errors.append(f"{field_slug} {year} growing-season bounds mismatch")
        outside = group[~group["_season"]]
        if outside["gdd_c_day"].notna().any() or outside["gdd_cumulative_c_day"].notna().any():
            errors.append(f"{field_slug} {year} outside-season GDD is not explicitly missing")
        for flag in ["heavy_precipitation", "hot_day", "extreme_heat", "frost"]:
            if outside[flag].notna().any():
                errors.append(f"{field_slug} {year} outside-season {flag} is not explicitly missing")
        if season.empty:
            continue
        if season[
            [
                "T2M",
                "T2M_MAX",
                "T2M_MIN",
                "PRECTOTCORR",
                "gdd_c_day",
                "gdd_cumulative_c_day",
                "heavy_precipitation",
                "hot_day",
                "extreme_heat",
                "frost",
            ]
        ].isna().any().any():
            errors.append(f"{field_slug} {year} in-season values contain missing")
            continue
        recomputed_gdd = gdd_daily_values(season["T2M_MAX"], season["T2M_MIN"])
        if float(np.max(np.abs(recomputed_gdd - season["gdd_c_day"].to_numpy(dtype="float64")))) > 1e-6:
            errors.append(f"{field_slug} {year} GDD formula mismatch")
        cumulative = np.cumsum(recomputed_gdd)
        if float(np.max(np.abs(cumulative - season["gdd_cumulative_c_day"].to_numpy(dtype="float64")))) > 1e-6:
            errors.append(f"{field_slug} {year} cumulative GDD mismatch")
        if (season["T2M_MAX"] < season["T2M_MIN"]).any():
            errors.append(f"{field_slug} {year} T2M_MAX < T2M_MIN")
        if (season["PRECTOTCORR"] < 0).any():
            errors.append(f"{field_slug} {year} negative precipitation")
        if not (_bool_values(season["heavy_precipitation"]) == (season["PRECTOTCORR"] >= HEAVY_PRECIPITATION_MM)).all():
            errors.append(f"{field_slug} {year} heavy_precipitation flag mismatch")
        if not (_bool_values(season["hot_day"]) == (season["T2M_MAX"] >= HOT_DAY_C)).all():
            errors.append(f"{field_slug} {year} hot_day flag mismatch")
        if not (_bool_values(season["extreme_heat"]) == (season["T2M_MAX"] >= EXTREME_HEAT_C)).all():
            errors.append(f"{field_slug} {year} extreme_heat flag mismatch")
        if not (_bool_values(season["frost"]) == (season["T2M_MIN"] <= FROST_C)).all():
            errors.append(f"{field_slug} {year} frost flag mismatch")
    if (pd.to_numeric(weather["RH2M"]) < 0).any() or (pd.to_numeric(weather["RH2M"]) > 100).any():
        errors.append("RH2M outside 0-100%")
    if (pd.to_numeric(weather["WS10M"]) < 0).any():
        errors.append("negative WS10M")
    if (pd.to_numeric(weather["ALLSKY_SFC_SW_DWN"]) < 0).any():
        errors.append("negative solar radiation")
    _add(
        checks,
        "weather_metrics_units_calendar",
        "Daily weather has 18,260 rows, 50 complete calendar years, explicit missing outside-season GDD/events, and exact approved GDD/event formulas and units",
        not errors,
        {
            "errors": errors[:50],
            "error_count": len(errors),
            "rows": int(len(weather)),
            "growing_season_rows": int(weather["_season"].sum()),
            "gdd_formula": "max(0, min((T2M_MAX + T2M_MIN) / 2, 30) - 10)",
            "units": {
                "temperature": "degC",
                "precipitation": "mm/day",
                "solar_radiation": "MJ/m2/day",
                "relative_humidity": "%",
                "wind_speed": "m/s",
                "gdd": "degC-day",
            },
        },
    )
    return {
        "rows": int(len(weather)),
        "growing_season_rows": int(weather["_season"].sum()),
        "field_years": int(weather.groupby(["field_slug", "year"]).ngroups),
    }


def _validate_ndvi(
    config: DashboardConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    ndvi = frames["ndvi_observations"].copy()
    errors: list[str] = []
    expected_sensors = {"sentinel", "landsat"}
    if set(ndvi["sensor"].astype(str)) != expected_sensors:
        errors.append(f"sensor set {sorted(ndvi['sensor'].astype(str).unique())}")
    if len(ndvi) != 863:
        errors.append(f"row count {len(ndvi)} != 863")
    sensor_counts = ndvi["sensor"].value_counts().to_dict()
    if int(sensor_counts.get("sentinel", 0)) != 450 or int(sensor_counts.get("landsat", 0)) != 413:
        errors.append(f"sensor scene counts {sensor_counts}")
    if ndvi.duplicated(subset=["field_slug", "sensor", "scene_date", "scene_id"]).any():
        errors.append("duplicate observation keys")
    ndvi["scene_date_ts"] = pd.to_datetime(ndvi["scene_date"])
    ndvi["year"] = pd.to_numeric(ndvi["year"], errors="coerce").astype(int)

    manifest_key_sets: dict[tuple[str, int, str], list[tuple[str, str]]] = {}
    for field_slug in sorted(discover_fields(config), key=natural_sort_key):
        for sensor in ["sentinel", "landsat"]:
            manifest = load_sensor_manifest(config, field_slug, sensor)
            for year in config.years:
                entry = manifest["_by_year"][year]
                manifest_key_sets[(field_slug, int(year), sensor)] = [
                    (str(scene["scene_date"]), str(scene.get("scene_id", "")))
                    for scene in entry["scenes"]
                ]

    for (field_slug, year, sensor), group in ndvi.groupby(["field_slug", "year", "sensor"], sort=False):
        group = group.sort_values("scene_date").reset_index(drop=False)
        expected_keys = sorted(manifest_key_sets.get((str(field_slug), int(year), str(sensor)), []))
        actual_keys = sorted(zip(group["scene_date"].astype(str), group["scene_id"].astype(str)))
        if actual_keys != expected_keys:
            errors.append(f"{field_slug} {year} {sensor} scenes differ from manifest")
        expected_season = (group["scene_date_ts"] >= pd.Timestamp(year=int(year), month=4, day=1)) & (
            group["scene_date_ts"] <= pd.Timestamp(year=int(year), month=9, day=30)
        )
        actual_season = _bool_values(group["in_growing_season"])
        if not (expected_season == actual_season).all():
            errors.append(f"{field_slug} {year} {sensor} in_growing_season mismatch")
        for row in group.itertuples(index=False):
            valid_pixels = int(row.valid_pixels)
            field_pixels = int(row.field_pixels)
            valid_fraction = float(row.valid_fraction)
            if valid_pixels < 0 or field_pixels <= 0 or valid_pixels > field_pixels:
                errors.append(f"{field_slug} {year} {sensor} {row.scene_date} invalid pixel counts")
                continue
            expected_quality = classify_ndvi_quality(valid_pixels, field_pixels, DEFAULT_MIN_VALID_FRACTION)
            if str(row.quality_flag) != expected_quality:
                errors.append(
                    f"{field_slug} {year} {sensor} {row.scene_date} quality_flag {row.quality_flag} != {expected_quality}"
                )
            expected_meets = expected_quality == "ok" and valid_pixels > 0
            if bool(row.meets_min_valid_fraction) != expected_meets:
                errors.append(f"{field_slug} {year} {sensor} {row.scene_date} meets_min_valid_fraction mismatch")
            if abs(valid_fraction - (valid_pixels / field_pixels)) > 1e-5:
                errors.append(f"{field_slug} {year} {sensor} {row.scene_date} valid_fraction mismatch")
            metric_columns = [
                "mean_ndvi",
                "std_ndvi",
                "min_ndvi",
                "max_ndvi",
                "p10_ndvi",
                "p50_ndvi",
                "p90_ndvi",
            ]
            metric_values = {column: row._asdict()[column] for column in metric_columns}
            if expected_quality == "no_valid_pixels":
                if any(not pd.isna(value) for value in metric_values.values()):
                    errors.append(f"{field_slug} {year} {sensor} {row.scene_date} no-valid scene has metric values")
            else:
                if any(pd.isna(value) for value in metric_values.values()):
                    errors.append(f"{field_slug} {year} {sensor} {row.scene_date} valid scene missing metrics")
                else:
                    for column, value in metric_values.items():
                        if column == "std_ndvi":
                            if float(value) < 0:
                                errors.append(f"{field_slug} {year} {sensor} {row.scene_date} negative std")
                        elif not (NDVI_VALID_MIN - 1e-6 <= float(value) <= NDVI_VALID_MAX + 1e-6):
                            errors.append(f"{field_slug} {year} {sensor} {row.scene_date} {column} outside [-1,1]")
                    if not (
                        float(metric_values["min_ndvi"]) <= float(metric_values["mean_ndvi"]) <= float(metric_values["max_ndvi"])
                    ):
                        errors.append(f"{field_slug} {year} {sensor} {row.scene_date} min/mean/max ordering")
                    if not (
                        float(metric_values["p10_ndvi"]) <= float(metric_values["p50_ndvi"]) <= float(metric_values["p90_ndvi"])
                    ):
                        errors.append(f"{field_slug} {year} {sensor} {row.scene_date} percentile ordering")
        # Change/peak logic uses only in-season ok scenes.
        eligible = group[
            _bool_values(group["in_growing_season"]) & (group["quality_flag"].astype(str) == "ok")
        ].sort_values("scene_date")
        ineligible_in_season = group[
            _bool_values(group["in_growing_season"]) & (group["quality_flag"].astype(str) != "ok")
        ]
        outside = group[~_bool_values(group["in_growing_season"])]
        if not (ineligible_in_season["change_type"].astype(str) == "insufficient_valid_pixels").all():
            errors.append(f"{field_slug} {year} {sensor} non-ok in-season change_type mismatch")
        if ineligible_in_season["ndvi_delta"].notna().any() or _bool_values(
            ineligible_in_season["is_peak"]
        ).any():
            errors.append(f"{field_slug} {year} {sensor} non-ok in-season scene used for delta/peak")
        if not (outside["change_type"].astype(str) == "outside_season").all():
            errors.append(f"{field_slug} {year} {sensor} outside-season change_type mismatch")
        if outside["ndvi_delta"].notna().any() or _bool_values(outside["is_peak"]).any():
            errors.append(f"{field_slug} {year} {sensor} outside-season scene used for delta/peak")
        previous: float | None = None
        peak_idx: int | None = None
        peak_value = -np.inf
        for idx, row in eligible.iterrows():
            value = float(row["mean_ndvi"])
            delta = None if previous is None else value - previous
            if delta is None:
                if not pd.isna(row["ndvi_delta"]):
                    errors.append(f"{field_slug} {year} {sensor} baseline scene has ndvi_delta")
            else:
                if pd.isna(row["ndvi_delta"]) or abs(float(row["ndvi_delta"]) - delta) > 1e-5:
                    errors.append(f"{field_slug} {year} {sensor} {row['scene_date']} ndvi_delta mismatch")
            expected_type = expected_change_type(delta, NDVI_CHANGE_THRESHOLD)
            if str(row["change_type"]) != expected_type:
                errors.append(
                    f"{field_slug} {year} {sensor} {row['scene_date']} change_type {row['change_type']} != {expected_type}"
                )
            if value > peak_value + 1e-12:
                peak_value = value
                peak_idx = idx
            previous = value
        peak_rows = eligible[_bool_values(eligible["is_peak"])]
        if len(peak_rows) > 1:
            errors.append(f"{field_slug} {year} {sensor} multiple peak scenes")
        if len(eligible) and len(peak_rows) == 1:
            if abs(float(peak_rows.iloc[0]["mean_ndvi"]) - peak_value) > 1e-5:
                errors.append(f"{field_slug} {year} {sensor} peak is not max eligible NDVI")
        if len(eligible) and len(peak_rows) == 0:
            errors.append(f"{field_slug} {year} {sensor} no peak flagged")
        if len(eligible) == 0 and len(peak_rows) > 0:
            errors.append(f"{field_slug} {year} {sensor} peak flagged with no eligible scenes")

    provenance_summary: dict[str, Any] = {}
    if config.sentinel2_correction_enabled:
        provenance_errors: list[str] = []
        sentinel = ndvi[ndvi["sensor"] == "sentinel"].copy()
        landsat = ndvi[ndvi["sensor"] == "landsat"].copy()
        required_columns = {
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
        }
        missing_columns = required_columns - set(sentinel.columns)
        if missing_columns:
            provenance_errors.append(
                f"Sentinel rows missing correction provenance columns: {sorted(missing_columns)}"
            )
        else:
            offset_flag = _bool_values(sentinel["sentinel2_offset_applied"])
            baseline_parts = sentinel["sentinel2_processing_baseline"].astype(str).str.split(".")
            baselines = baseline_parts.map(
                lambda pieces: (int(pieces[0]), int(pieces[1]))
                if len(pieces) >= 2 and all(p.isdigit() for p in pieces[:2])
                else None
            )
            if baselines.isna().any():
                provenance_errors.append("invalid Sentinel baseline values")
            else:
                expected_offset = baselines.map(lambda value: value >= (4, 0))
                if not (offset_flag == expected_offset).all():
                    provenance_errors.append(
                        "Sentinel offset flag inconsistent with processing baseline"
                    )
            quant = pd.to_numeric(
                sentinel["sentinel2_boa_quantification_value"], errors="coerce"
            )
            if quant.isna().any() or not (quant == 10000).all():
                provenance_errors.append("Sentinel BOA quantification value is not 10000")
            applied = sentinel[offset_flag]
            not_applied = sentinel[~offset_flag]
            if not (pd.to_numeric(applied["sentinel2_boa_add_offset_red_dn"], errors="coerce") == -1000).all() or not (
                pd.to_numeric(applied["sentinel2_boa_add_offset_nir_dn"], errors="coerce") == -1000
            ).all():
                provenance_errors.append("offset-applied Sentinel rows do not carry -1000 DN")
            if not applied["sentinel2_correction_method"].astype(str).eq(
                "metadata_verified_boa_add_offset_applied"
            ).all():
                provenance_errors.append("offset-applied method label mismatch")
            if not (
                not_applied["sentinel2_boa_add_offset_red_dn"].isna().all()
                and not_applied["sentinel2_boa_add_offset_nir_dn"].isna().all()
                and not_applied["sentinel2_correction_method"].astype(str)
                .eq("metadata_verified_no_offset_pre_baseline_04_00")
                .all()
            ):
                provenance_errors.append("pre-baseline Sentinel rows incorrectly carry offsets")
            for column, suffix in [
                ("sentinel2_source_red_tif", "_red_epsg4326.tif"),
                ("sentinel2_source_nir_tif", "_nir_epsg4326.tif"),
                ("sentinel2_source_scl_tif", "_scl_epsg4326.tif"),
            ]:
                if sentinel[column].isna().any():
                    provenance_errors.append(f"missing source provenance in {column}")
                    continue
                source_series = sentinel[column].astype(str)
                if not source_series.str.endswith(suffix).all():
                    provenance_errors.append(f"unexpected source raster pattern in {column}")
                resolved_sources = [
                    Path(value)
                    if Path(value).is_absolute()
                    else config.runtime_base / value
                    for value in source_series.unique()
                ]
                if not all(path.is_file() for path in resolved_sources):
                    provenance_errors.append(f"source raster missing for {column}")
            eligible_sentinel = sentinel[
                _bool_values(sentinel["in_growing_season"])
                & (sentinel["quality_flag"].astype(str) == "ok")
            ]
            before = eligible_sentinel[
                pd.to_numeric(eligible_sentinel["year"], errors="coerce") >= 2022
            ]
            if len(eligible_sentinel) != 282:
                provenance_errors.append(
                    f"eligible Sentinel observations {len(eligible_sentinel)} != 282"
                )
            if len(before) and (
                pd.to_numeric(before["sentinel2_uncorrected_mean_ndvi"], errors="coerce")
                >= pd.to_numeric(before["mean_ndvi"], errors="coerce")
            ).any():
                provenance_errors.append(
                    "post-2021 corrected Sentinel NDVI is not greater than uncorrected"
                )
            sentinel_2021 = sentinel[pd.to_numeric(sentinel["year"], errors="coerce") == 2021]
            if (
                (
                    pd.to_numeric(
                        sentinel_2021["sentinel2_uncorrected_mean_ndvi"], errors="coerce"
                    )
                    - pd.to_numeric(sentinel_2021["mean_ndvi"], errors="coerce")
                )
                .abs()
                .max()
                > 1e-6
            ):
                provenance_errors.append("2021 pre-baseline Sentinel values changed")
            if len(landsat) != 413:
                provenance_errors.append(f"Landsat row count {len(landsat)} != 413")
            # Landsat must not carry Sentinel correction columns as non-null values.
            for column in sorted(required_columns):
                if column in ndvi.columns and ndvi.loc[
                    ndvi["sensor"] == "landsat", column
                ].notna().any():
                    provenance_errors.append(f"Landsat rows contain {column} values")
        _add(
            checks,
            "sentinel2_corrected_ndvi_provenance",
            "Phase 6 NDVI observations use metadata-verified corrected Sentinel-2 values with baseline/offset/source provenance, leave 2021 Sentinel and Landsat unchanged, and keep sensors separate",
            not provenance_errors,
            {
                "errors": provenance_errors[:50],
                "error_count": len(provenance_errors),
                "sentinel_rows": int(len(sentinel)),
                "landsat_rows": int(len(landsat)),
            },
        )
        provenance_summary = {
            "error_count": len(provenance_errors),
            "offset_applied_observations": int(
                _bool_values(sentinel["sentinel2_offset_applied"]).sum()
            )
            if "sentinel2_offset_applied" in sentinel.columns
            else 0,
        }
    _add(
        checks,
        "ndvi_dates_sensors_quality_flags",
        "NDVI observations preserve separate Sentinel-2 and Landsat sensor identities, match manifest scene dates/IDs, apply valid-fraction quality flags, and compute delta/change/peak only from in-season ok scenes with explicit missing metrics",
        not errors,
        {
            "errors": errors[:50],
            "error_count": len(errors),
            "sensor_counts": {str(k): int(v) for k, v in sensor_counts.items()},
            "quality_flag_counts": {
                str(sensor): group["quality_flag"].value_counts().sort_index().to_dict()
                for sensor, group in ndvi.groupby("sensor")
            },
            "min_valid_fraction_threshold": DEFAULT_MIN_VALID_FRACTION,
            "change_threshold": NDVI_CHANGE_THRESHOLD,
            "no_interpolation": True,
        },
    )
    return {
        "rows": int(len(ndvi)),
        "sensor_counts": {str(k): int(v) for k, v in sensor_counts.items()},
        "quality_flag_counts": {
            str(sensor): group["quality_flag"].value_counts().sort_index().to_dict()
            for sensor, group in ndvi.groupby("sensor")
        },
        "sentinel2_correction_provenance": provenance_summary,
    }


def _validate_soil(
    config: DashboardConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    soil = frames["soil_properties"]
    summary = frames["soil_ssurgo_summary"]
    fields = sorted(discover_fields(config), key=natural_sort_key)
    errors: list[str] = []
    if list(soil.columns) != SOIL_PROPERTY_COLUMNS:
        errors.append("soil_properties column schema mismatch")
    if "year" in soil.columns:
        errors.append("soil_properties has annual year column")
    if len(soil) != 1838:
        errors.append(f"soil_properties row count {len(soil)} != 1838")
    if soil["soil_record_id"].duplicated().any():
        errors.append("duplicate soil_record_id")
    source_counts = soil["soil_source"].value_counts().to_dict()
    if source_counts.get("ssurgo") != 1568 or source_counts.get("soilgrids_250m") != 270:
        errors.append(f"soil source counts {source_counts}")
    if set(soil["field_slug"].astype(str)) != set(fields):
        errors.append("soil field coverage mismatch")

    ssurgo_tables = load_ssurgo_tables(config, fields)
    horizons = ssurgo_tables["horizons"]
    soilgrids = load_soilgrids_stats(config, fields)
    ssurgo_rows = soil[soil["soil_source"] == "ssurgo"]
    if len(ssurgo_rows) != len(horizons) * len(SSURGO_PROPERTIES):
        errors.append("SSURGO long row count mismatch")
    if set(ssurgo_rows["property"].astype(str)) != set(SSURGO_UNITS):
        errors.append("SSURGO property set mismatch")
    if set(ssurgo_rows["aggregation_level"].astype(str)) != {"horizon"}:
        errors.append("SSURGO aggregation level mismatch")
    if set(ssurgo_rows["depth_basis"].astype(str)) != {"ssurgo_horizon_top_lt_30cm"}:
        errors.append("SSURGO depth basis mismatch")
    if (pd.to_numeric(ssurgo_rows["depth_top_cm"]) >= 30).any():
        errors.append("SSURGO row has top depth >= 30 cm")
    if not (pd.to_numeric(ssurgo_rows["depth_bottom_cm"]) > pd.to_numeric(ssurgo_rows["depth_top_cm"])).all():
        errors.append("SSURGO invalid depth interval")
    for prop, unit in SSURGO_UNITS.items():
        subset = ssurgo_rows[ssurgo_rows["property"] == prop]
        if set(subset["unit"].astype(str)) != {unit}:
            errors.append(f"SSURGO unit mismatch for {prop}: {sorted(subset['unit'].astype(str).unique())}")
    horizons_by_row = horizons.set_index("source_row_index")
    for row in ssurgo_rows.itertuples(index=False):
        source_row = horizons_by_row.loc[int(row.source_row_index)]
        source_column = next(
            column for column, prop, _, _ in SSURGO_PROPERTIES if prop == str(row.property)
        )
        if abs(float(row.value) - float(source_row[source_column])) > 1e-9:
            errors.append(f"SSURGO value mismatch {row.soil_record_id}")
        if int(row.depth_top_cm) != int(source_row["hzdept_r"]) or int(row.depth_bottom_cm) != int(
            source_row["hzdepb_r"]
        ):
            errors.append(f"SSURGO depth mismatch {row.soil_record_id}")
        if str(row.field_slug) != str(source_row["field_id"]) or int(row.mukey) != int(source_row["mukey"]):
            errors.append(f"SSURGO key mismatch {row.soil_record_id}")
    # Map-unit fractions are static coverage metadata; unique mukeys per field sum to 1.
    for field_slug in fields:
        field_ssurgo = ssurgo_rows[ssurgo_rows["field_slug"] == field_slug]
        expected_mukeys = set(
            int(value)
            for value in horizons.loc[horizons["field_id"] == field_slug, "mukey"].unique()
        )
        fractions = load_ssurgo_map_unit_fractions(config, field_slug, expected_mukeys)
        per_mukey = field_ssurgo.drop_duplicates(subset=["mukey"])
        total_fraction = float(per_mukey["map_unit_area_fraction"].sum())
        if abs(total_fraction - 1.0) > 1e-5:
            errors.append(f"{field_slug} SSURGO map-unit fractions sum to {total_fraction}")
        for row in per_mukey.itertuples(index=False):
            expected = fractions.get(int(row.mukey))
            if expected is None or abs(float(row.map_unit_area_fraction) - expected["map_unit_area_fraction"]) > 1e-6:
                errors.append(f"{field_slug} mukey {row.mukey} map-unit fraction mismatch")

    soilgrids_rows = soil[soil["soil_source"] == "soilgrids_250m"]
    if len(soilgrids_rows) != len(soilgrids):
        errors.append("SoilGrids long row count mismatch")
    if set(soilgrids_rows["property"].astype(str)) != {
        prop for prop, _ in SOILGRIDS_PROPERTIES.values()
    }:
        errors.append("SoilGrids property set mismatch")
    if set(soilgrids_rows["aggregation_level"].astype(str)) != {"zonal_stat_250m"}:
        errors.append("SoilGrids aggregation level mismatch")
    if set(soilgrids_rows["depth_basis"].astype(str)) != {"soilgrids_standard_interval"}:
        errors.append("SoilGrids depth basis mismatch")
    if set(soilgrids_rows["depth_label"].astype(str)) != set(DEFAULT_DEPTH_INTERVALS):
        errors.append("SoilGrids depth label set mismatch")
    soilgrids_by_row = soilgrids.set_index("source_row_index")
    band_to_property = {band: prop for band, (prop, _) in SOILGRIDS_PROPERTIES.items()}
    for row in soilgrids_rows.itertuples(index=False):
        source_row = soilgrids_by_row.loc[int(row.source_row_index)]
        band = str(row.source_band)
        spec = BAND_SPECS[band]
        if str(row.property) != band_to_property[band]:
            errors.append(f"SoilGrids property/band mismatch {row.soil_record_id}")
        if str(row.unit) != spec["unit"]:
            errors.append(f"SoilGrids unit mismatch {row.soil_record_id}")
        if abs(float(row.scale_factor) - float(spec["scale"])) > 1e-12:
            errors.append(f"SoilGrids scale mismatch {row.soil_record_id}")
        if abs(float(row.value) - float(source_row["mean"])) > 1e-9:
            errors.append(f"SoilGrids mean mismatch {row.soil_record_id}")
        if str(row.depth_label) != str(source_row["depth"]):
            errors.append(f"SoilGrids depth mismatch {row.soil_record_id}")
        if int(row.n_pixels) <= 0:
            errors.append(f"SoilGrids non-positive n_pixels {row.soil_record_id}")
    # No cross-source merging of overlapping properties.
    for prop in ["clay", "sand", "silt", "cec"]:
        subset = soil[soil["property"] == prop]
        if subset["soil_source"].nunique() > 1:
            if subset.groupby("soil_source")["aggregation_level"].nunique().max() != 1:
                errors.append(f"mixed aggregation for {prop}")
            if subset.groupby("soil_source")["depth_basis"].nunique().max() != 1:
                errors.append(f"mixed depth basis for {prop}")
    _add(
        checks,
        "soil_properties_static_depth_units_coverage",
        "Soil properties are static, source/property/depth/unit consistent, keep SSURGO and SoilGrids separate, preserve missing values, and match source tables and map-unit coverage",
        not errors,
        {
            "errors": errors[:50],
            "error_count": len(errors),
            "source_counts": {str(k): int(v) for k, v in source_counts.items()},
            "ssurgo_properties": sorted(SSURGO_UNITS),
            "soilgrids_properties": sorted(SOILGRIDS_PROPERTIES),
        },
    )

    summary_errors: list[str] = []
    if len(summary) != 10 or set(summary["field_slug"].astype(str)) != set(fields):
        summary_errors.append("SSURGO summary must have exactly one row per field")
    if summary["field_slug"].duplicated().any():
        summary_errors.append("duplicate SSURGO summary fields")
    for legacy_column in ["ph_constraint", "erosion_risk"]:
        if legacy_column in summary.columns:
            summary_errors.append(f"legacy placeholder column {legacy_column} present")
    source_summary = ssurgo_tables["summary"].copy()
    source_summary = source_summary.rename(columns={"field_id": "field_slug"})
    merged = summary.merge(
        source_summary,
        on="field_slug",
        how="left",
        suffixes=("", "_source"),
        indicator=True,
    )
    if not (merged["_merge"] == "both").all():
        summary_errors.append("summary field join mismatch")
    else:
        for column in [
            "n_mukeys",
            "n_components",
            "n_horizons",
            "avg_om_pct",
            "avg_ph",
            "total_aws_inches",
            "avg_cec",
            "avg_clay_pct",
            "avg_sand_pct",
        ]:
            diff = (pd.to_numeric(merged[column]) - pd.to_numeric(merged[f"{column}_source"])).abs().max()
            if diff > 1e-6:
                summary_errors.append(f"summary {column} differs from source summary")
    _add(
        checks,
        "soil_ssurgo_summary_no_placeholders",
        "Integrated SSURGO summary has 10 field rows matching the existing summary and excludes legacy ph_constraint/erosion_risk placeholder columns",
        not summary_errors,
        {"errors": summary_errors, "rows": int(len(summary))},
    )

    static_errors: list[str] = []
    field_year_master = frames["field_year_master"]
    if not _bool_values(field_year_master["soil_is_static"]).all():
        static_errors.append("field-year master soil_is_static not all true")
    if _bool_values(field_year_master["annual_soil_values_included"]).any():
        static_errors.append("field-year master contains annual soil values")
    field_master_csv = frames["field_master_csv"]
    if _bool_values(field_master_csv["annual_soil_values_included"]).any():
        static_errors.append("field master contains annual soil values")
    if "year" in soil.columns:
        static_errors.append("soil table has a year column")
    _add(
        checks,
        "static_soil_separate_from_annual_observations",
        "Static soil properties are not assigned years and remain separate from annual weather/crop/NDVI observations",
        not static_errors,
        {"errors": static_errors},
    )
    return {
        "soil_property_rows": int(len(soil)),
        "ssurgo_rows": int(len(ssurgo_rows)),
        "soilgrids_rows": int(len(soilgrids_rows)),
        "ssurgo_summary_rows": int(len(summary)),
    }


def _validate_joins_and_missing(
    config: DashboardConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    fields = sorted(discover_fields(config), key=natural_sort_key)
    expected_pairs = set(discover_field_years(config, fields))
    field_master = frames["field_master_csv"]
    field_year = frames["field_year_master"]
    weather = frames["daily_weather"]
    ndvi = frames["ndvi_observations"]
    soil = frames["soil_properties"]
    summary = frames["soil_ssurgo_summary"]
    coverage = frames["coverage_by_field_year"]
    errors: list[str] = []
    for name, frame in [
        ("field_master", field_master),
        ("field_year_master", field_year),
        ("daily_weather", weather),
        ("ndvi_observations", ndvi),
        ("soil_properties", soil),
        ("soil_ssurgo_summary", summary),
        ("coverage_by_field_year", coverage),
    ]:
        if set(frame["field_slug"].astype(str)) != set(fields):
            errors.append(f"{name} field_slug set mismatch")
    if set(zip(field_year["field_slug"].astype(str), field_year["year"].astype(int))) != expected_pairs:
        errors.append("field_year_master keys mismatch")
    if set(zip(coverage["field_slug"].astype(str), coverage["year"].astype(int))) != expected_pairs:
        errors.append("coverage keys mismatch")
    weather_pairs = set(zip(weather["field_slug"].astype(str), weather["year"].astype(int)))
    if weather_pairs != expected_pairs:
        errors.append("daily_weather field-year keys mismatch")
    ndvi_pairs = set(zip(ndvi["field_slug"].astype(str), ndvi["year"].astype(int)))
    if ndvi_pairs != expected_pairs:
        errors.append("ndvi field-year keys mismatch")
    if len(coverage) != 50 or coverage.duplicated(subset=["field_slug", "year"]).any():
        errors.append("coverage table must have 50 unique field-years")
    # Key cardinality / referential integrity.
    if field_master["field_slug"].duplicated().any():
        errors.append("field_master duplicate keys")
    if summary["field_slug"].duplicated().any():
        errors.append("soil summary duplicate keys")
    # Explicit missing indicators: low/zero valid scenes retained, missing months recorded, gaps documented.
    landsat = ndvi[ndvi["sensor"] == "landsat"]
    if not (landsat["quality_flag"] == "no_valid_pixels").any():
        errors.append("no explicit no_valid_pixels Landsat rows retained")
    if not (ndvi["quality_flag"] == "low_valid_fraction").any():
        errors.append("no explicit low_valid_fraction rows retained")
    if not _bool_values(coverage["has_explicit_gap"]).any():
        errors.append("no explicit gap flags recorded")
    gap_text = coverage.loc[_bool_values(coverage["has_explicit_gap"]), "explicit_gap_notes"]
    if not gap_text.astype(str).str.contains("landsat_missing_in_season_months").any():
        errors.append("missing Landsat months not explicitly recorded")
    if not (pd.to_numeric(coverage["crop_unclassified_pct"]) > 0).any():
        errors.append("crop unclassified remainder not explicit")
    manifest = frames["manifest"]
    static_gap_types = {item.get("gap_type") for item in manifest.get("coverage", {}).get("static_gaps", [])}
    if "soilgrids_missing_property" not in static_gap_types:
        errors.append("SoilGrids missing AWC gap not explicit")
    _add(
        checks,
        "join_integrity_and_explicit_missing_indicators",
        "All tables share consistent field/field-year keys, joins are 1:1, and missing NDVI months/low-quality scenes/crop remainder/soil gaps are explicit rather than zero-filled",
        not errors,
        {
            "errors": errors,
            "field_count": int(field_master["field_slug"].nunique()),
            "field_year_count": int(len(field_year)),
            "coverage_gap_field_years": int(_bool_values(coverage["has_explicit_gap"]).sum()),
        },
    )
    return {
        "field_count": int(len(field_master)),
        "field_year_count": int(len(field_year)),
        "coverage_gap_field_years": int(_bool_values(coverage["has_explicit_gap"]).sum()),
    }


def _validate_preservation(
    config: DashboardConfig,
    output_dir: Path,
    checks: list[dict[str, Any]],
    hash_all: bool = False,
) -> dict[str, Any]:
    errors: list[str] = []
    summary_path = config.phase2_baseline_summary
    expected_manifest_sha = None
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        expected_manifest_sha = summary.get("post_extension", {}).get("manifest_sha256")
        comparison = summary.get("comparison", {})
        if int(comparison.get("baseline_files_changed", -1)) != 20:
            errors.append("Phase 2 baseline summary changed file count is not 20")
        if comparison.get("unexpected_changes"):
            errors.append("Phase 2 baseline summary has unexpected changes")
    else:
        errors.append("Phase 2 baseline summary missing")
    current_manifest_sha = sha256_file(config.baseline_manifest)
    if expected_manifest_sha and current_manifest_sha != expected_manifest_sha:
        errors.append("Phase 2 post-extension baseline manifest hash changed")
    if config.approved_new_output_prefixes:
        expected_prefixes = list(config.approved_runtime_prefixes)
    else:
        try:
            output_relative = output_dir.resolve().relative_to(config.runtime_base.resolve()).as_posix()
            expected_prefixes = [output_relative]
        except ValueError:
            expected_prefixes = []
    comparison = compare_runtime_to_baseline(
        config.runtime_base,
        config.baseline_manifest,
        expected_new_prefixes=expected_prefixes,
        hash_all=hash_all,
    )
    if comparison["baseline_files_changed"] or comparison["baseline_files_missing"]:
        errors.append(
            f"baseline changed={comparison['baseline_files_changed']} missing={comparison['baseline_files_missing']}"
        )
    if comparison["unexpected_new_files"]:
        errors.append(f"unexpected new runtime files: {comparison['unexpected_new_files'][:10]}")
    # Prior Assignment 3 artifacts remain present for ia-r3.
    prior_artifacts = []
    for year in config.years:
        for suffix in ["field_season_dashboard.png", "validation.json"]:
            path = (
                config.farm_root
                / "fields"
                / "ia-r3"
                / "derived"
                / "dashboards"
                / f"ia-r3_{year}_{suffix}"
            )
            prior_artifacts.append(path.is_file())
    if not all(prior_artifacts):
        errors.append("Assignment 3 ia-r3 dashboard artifacts missing")
    _add(
        checks,
        "prior_assignments_preserved_and_baseline_unchanged",
        "Phase 2 baseline manifest is unchanged, all 10,584 baseline runtime files are preserved, no unexpected runtime files exist, and Assignment 3 ia-r3 artifacts remain",
        not errors,
        {
            "errors": errors,
            "baseline_manifest_sha256": current_manifest_sha,
            "expected_manifest_sha256": expected_manifest_sha,
            "baseline_file_count": comparison["baseline_file_count"],
            "baseline_files_changed": comparison["baseline_files_changed"],
            "baseline_files_missing": comparison["baseline_files_missing"],
            "new_files_total": comparison["new_files_total"],
            "expected_new_files": comparison["expected_new_files"],
            "unexpected_new_files": comparison["unexpected_new_files"][:20],
            "verification_mode": comparison["verification_mode"],
            "sha256_recomputed_count": comparison["sha256_recomputed_count"],
            "assignment3_ia_r3_artifacts_present": all(prior_artifacts),
        },
    )
    return comparison


def _validate_reproducibility(
    config: DashboardConfig,
    output_dir: Path,
    paths: dict[str, Path],
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    errors: list[str] = []
    hashes: dict[str, Any] = {}
    temp_dir = Path(tempfile.mkdtemp(prefix="phase3_repro_"))
    try:
        from .integrate import build_integrated_dataset

        build_integrated_dataset(
            config,
            output_dir=temp_dir,
            check_preservation=False,
            hash_all_baseline=False,
        )
        for key, name in EXPECTED_OUTPUT_FILES.items():
            primary = paths[key]
            rebuilt = temp_dir / name
            if not rebuilt.is_file():
                errors.append(f"rebuilt output missing: {name}")
                continue
            primary_sha = sha256_file(primary)
            rebuilt_sha = sha256_file(rebuilt)
            hashes[key] = {"primary_sha256": primary_sha, "rebuilt_sha256": rebuilt_sha}
            if primary_sha != rebuilt_sha:
                errors.append(f"rebuilt output differs: {name}")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    _add(
        checks,
        "reproducible_deterministic_outputs",
        "Rebuilding the integrated model in a fresh temporary directory produces byte-identical integrated tables",
        not errors,
        {"errors": errors, "hashes": hashes},
    )
    return {"errors": errors, "hashes": hashes}


def validate_integrated_outputs(
    config: DashboardConfig,
    output_dir: str | Path | None = None,
    check_preservation: bool = True,
    check_reproducibility: bool = False,
    hash_all_baseline: bool = False,
    write_report: bool = True,
) -> dict[str, Any]:
    """Validate the written integrated outputs and write validation_report.json."""
    target_dir = Path(output_dir).expanduser().resolve() if output_dir else config.output_dir
    checks: list[dict[str, Any]] = []
    if not target_dir.is_dir():
        raise FileNotFoundError(f"Integrated output directory not found: {target_dir}")
    frames, paths = _load_outputs(target_dir)
    _validate_files_and_manifest(config, frames, paths, checks)
    _validate_field_master(config, frames, checks)
    crop_summary = _validate_field_year_master(config, frames, checks)
    weather_summary = _validate_weather(config, frames, checks)
    ndvi_summary = _validate_ndvi(config, frames, checks)
    soil_summary = _validate_soil(config, frames, checks)
    join_summary = _validate_joins_and_missing(config, frames, checks)
    preservation_summary = None
    if check_preservation:
        preservation_summary = _validate_preservation(
            config, target_dir, checks, hash_all=hash_all_baseline
        )
    reproducibility_summary = None
    if check_reproducibility:
        reproducibility_summary = _validate_reproducibility(
            config, target_dir, paths, checks
        )
    failed = [check for check in checks if not check["passed"]]
    report = {
        "validation": (
            "phase6_corrected_sentinel2_integrated_model"
            if config.sentinel2_correction_enabled
            else "phase3_integrated_agricultural_data_model"
        ),
        "generated_at_utc": utc_now_iso(),
        "passed": len(failed) == 0,
        "check_count": len(checks),
        "failed_count": len(failed),
        "failed_check_ids": [check["id"] for check in failed],
        "checks": checks,
        "summary": {
            "crop": crop_summary,
            "weather": weather_summary,
            "ndvi": ndvi_summary,
            "soil": soil_summary,
            "joins": join_summary,
            "preservation": preservation_summary,
            "reproducibility": reproducibility_summary,
        },
        "definitions": {
            "growing_season": "Apr 1-Sep 30",
            "gdd_formula": "max(0, min((T2M_MAX + T2M_MIN) / 2, 30) - 10)",
            "gdd_base_c": GDD_BASE_C,
            "gdd_cap_c": GDD_CAP_C,
            "heavy_precipitation_mm": HEAVY_PRECIPITATION_MM,
            "hot_day_c": HOT_DAY_C,
            "extreme_heat_c": EXTREME_HEAT_C,
            "frost_c": FROST_C,
            "ndvi_change_threshold": NDVI_CHANGE_THRESHOLD,
            "min_valid_fraction": DEFAULT_MIN_VALID_FRACTION,
            "soil_static_only": True,
            "no_yield_estimates": True,
            "no_causal_claims": True,
            "no_composite_soil_health_score": True,
        },
        "limitations": config.limitations,
    }
    report = to_json_safe(report)
    report_path = target_dir / "validation_report.json"
    if write_report:
        write_json(report_path, report)
        manifest_path = paths["manifest"]
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["validation"] = {
            "status": "passed" if report["passed"] else "failed",
            "report_path": "validation_report.json",
            "validated_at_utc": report["generated_at_utc"],
            "check_count": report["check_count"],
            "failed_count": report["failed_count"],
            "failed_check_ids": report["failed_check_ids"],
            "preservation_checked": bool(check_preservation),
            "reproducibility_checked": bool(check_reproducibility),
        }
        write_json(manifest_path, manifest)
    report["report_path"] = str(report_path)
    return report
