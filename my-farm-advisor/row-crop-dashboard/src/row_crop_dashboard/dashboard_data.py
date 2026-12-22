"""Read-only data access, filtering, and audit metadata for the Phase 5 dashboard.

The dashboard consumes only the validated Phase 3 integrated tables and Phase 4
analytical outputs under the farm's runtime ``derived/`` directory. It never
writes to the runtime, interpolates NDVI, mixes sensors, or assigns annual
values to static soil properties.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

from .dependencies import InputValidationError, resolve_runtime_base

DEFAULT_GROWER_SLUG = "ia-story-grower"
DEFAULT_FARM_SLUG = "story-east-farm"
ALL_FIELDS_LABEL = "All fields"
ALL_YEARS_LABEL = "All years (2021-2025)"
SENSORS = ("sentinel", "landsat")
SENSOR_LABELS = {"sentinel": "Sentinel-2", "landsat": "Landsat"}
DATA_VERSION_LEGACY = "legacy"
DATA_VERSION_PHASE6 = "phase6"
DATA_VERSION_ENV_VAR = "DASHBOARD_DATA_VERSION"
DATA_VERSION_PATHS = {
    DATA_VERSION_LEGACY: ("derived/integrated", "derived/analytics"),
    DATA_VERSION_PHASE6: ("derived/integrated-v2", "derived/analytics-v2"),
}

# Verified in Phase 5 by comparing raw Sentinel-2/Landsat rasters against the
# Phase 3 extraction. The values are documentation/audit metadata only; the
# dashboard charts continue to use the approved Phase 3/4 outputs unchanged.
NDVI_SCALING_AUDIT: dict[str, Any] = {
    "status": "verified_scaling_artifact_in_sentinel_2",
    "summary": (
        "The reported Sentinel-2 peak NDVI (5-year field-year mean 0.6733) is "
        "systematically lower than Landsat (0.9019) because Sentinel-2 L2A "
        "scenes from processing baseline 04.00 (effective 2022-01-25) carry a "
        "BOA_ADD_OFFSET of -1000 DN that was not applied when the Phase 3 "
        "NDVI GeoTIFFs were generated. Applying -1000 DN to post-2022-01-25 "
        "red/NIR DN raises the Sentinel-2 5-year peak mean to 0.8751, close "
        "to Landsat's 0.9019. Landsat scaling is correct."
    ),
    "root_cause": (
        "Sentinel-2 L2A processing baseline 04.00 adds +1000 DN to BOA "
        "reflectance bands (BOA_ADD_OFFSET = -1000). Phase 3 Sentinel NDVI "
        "uses raw DN without subtracting the offset. 2021 scenes predate "
        "baseline 04.00 and are unaffected; 2022-2025 scenes are biased low."
    ),
    "sentinel_2_peak_mean_reported": 0.6733,
    "sentinel_2_peak_mean_offset_corrected": 0.8751,
    "landsat_peak_mean_reported": 0.9019,
    "sentinel_2_2021_peak_mean": 0.8825,
    "sentinel_2_2022_plus_reported_peak_mean": 0.6210,
    "sentinel_2_2022_plus_corrected_peak_mean": 0.8732,
    "same_date_landsat_minus_sentinel": {
        "2021": {"reported": 0.0247, "offset_corrected": 0.0247, "rows": 26},
        "2023": {"reported": 0.1468, "offset_corrected": 0.0250, "rows": 13},
        "2024": {"reported": 0.1141, "offset_corrected": 0.0402, "rows": 7},
    },
    "verified_checks": [
        "Phase 3 Sentinel and Landsat observation means reproduce the raw raster calculations to <1e-6 NDVI.",
        "Sentinel-2 cloud mask uses SCL classes 3, 8, 9, 10, 11; Landsat QA_PIXEL masks bits 1-5.",
        "Valid-pixel logic requires finite values in [-1, 1] and a minimum field-pixel fraction of 0.80; low-valid and zero-valid scenes remain explicit flags, never zero-filled.",
        "Seasonal filtering uses actual scene dates and keeps only Apr 1-Sep 30 in-season scenes with quality_flag = ok for peaks and trends.",
        "Landsat applies the approved Collection 2 scale factor 0.0000275 and offset -0.2; scaling and masking are correct.",
        "Sentinel-2 2021 scenes (pre-baseline 04.00) align with Landsat on the same dates (mean difference 0.0247); 2022-2025 differences collapse after applying the -1000 DN offset.",
        "No Phase 3 integrated or Phase 4 analytical runtime output was modified; the dashboard displays approved values with this explicit caveat.",
    ],
    "dashboard_guidance": (
        "Keep Sentinel-2 and Landsat in separate views with this explicit caveat. "
        "Do not interpret the raw sensor peak difference as a vegetation difference. "
        "Treat Landsat magnitudes as verified and treat post-2022 Sentinel-2 magnitudes "
        "as known-biased low in the preserved Phase 3/4 outputs."
    ),
}

PHASE6_NDVI_AUDIT: dict[str, Any] = {
    "status": "corrected_metadata_verified_boa_add_offset",
    "summary": (
        "Phase 6 Sentinel-2 NDVI was recomputed from original manifest raw red/NIR/SCL "
        "rasters with the source-metadata-verified BOA_ADD_OFFSET applied once to "
        "processing baseline 04.00+ scenes (-1000 DN); pre-04.00 scenes have no offset "
        "and are unchanged. The 5-year Sentinel-2 field-year peak NDVI mean is 0.8751 "
        "(was 0.6733 in preserved Phase 3/4 outputs), compared with unchanged Landsat "
        "0.9019. Original Phase 3/4 outputs, Phase 2 baseline, and all source rasters "
        "remain byte-for-byte preserved; corrected Phase 6 outputs live in separate "
        "derived/integrated-v2 and derived/analytics-v2 directories."
    ),
    "sentinel_2_peak_mean_reported": 0.673313,
    "sentinel_2_peak_mean_offset_corrected": 0.875092,
    "landsat_peak_mean_reported": 0.901882,
    "sentinel_2_2021_peak_mean": 0.882534,
    "sentinel_2_2022_plus_reported_peak_mean": 0.621007,
    "sentinel_2_2022_plus_corrected_peak_mean": 0.873231,
    "verified_checks": [
        "Source scene metadata (Planetary Computer STAC cross-checked with MTD_MSIL2A.xml) was verified for all 62 unique Sentinel-2 scenes: processing baselines 02.12, 03.00, 04.00, 05.09, 05.10, and 05.11; BOA quantification 10000 for every scene.",
        "52 baseline 04.00+ scenes declare BOA_ADD_OFFSET -1000 DN for B04 red (band_id 3) and B08 NIR (band_id 7); 10 pre-04.00 scenes declare no offset and are used unchanged.",
        "Raw red/NIR/SCL rasters have no scale/offset tags and use integer DN; the double-correction guard refuses inputs already carrying nonzero scale/offset tags or non-integer DN.",
        "Red/NIR share CRS, shape, and transform; SCL is the documented 2x coarser grid in the same CRS and covering the red/NIR extent, reprojected to the red/NIR grid with nearest-neighbor before SCL cloud masking (classes 3, 8, 9, 10, 11).",
        "Valid-pixel logic requires corrected red/NIR > 0, finite NDVI in [-1, 1], and minimum field-pixel fraction 0.80; low-valid and zero-valid scenes remain explicit flags, never zero-filled or interpolated.",
        "Seasonal filtering uses actual scene dates and keeps only Apr 1-Sep 30 in-season scenes with quality_flag = ok for peaks and trends; Sentinel-2 and Landsat remain strictly separate with no combined index.",
        "Landsat Collection 2 scaling (0.0000275 scale, -0.2 offset), QA_PIXEL bits 1-5 mask, valid-pixel fraction, and seasonal filter are unchanged and verified; Landsat has no eligible in-season observations for ia-r8 in 2021-2025.",
        "ia-r8 2024 remains unusually low after verified offset correction: eligible in-season observations are 0.1713 (2024-04-15), 0.1891 (2024-05-23), and 0.2299 (2024-06-09, observed peak) versus 0.8506-0.9129 for the other nine 2024 fields; low-valid scenes on 2024-07-27, 2024-08-01, and 2024-09-30 remain explicitly flagged (corrected means 0.7259, 0.8196, 0.3821). All 9 Sentinel-2 observations for ia-r8 in 2024 are retained, no values are removed or interpolated, and no explanation is forced.",
        "No original raster, dataset, prior assignment output, Phase 2 baseline file, or validated Phase 3/4 runtime output was modified; Phase 6 writes only derived/integrated-v2 and derived/analytics-v2.",
    ],
    "dashboard_guidance": (
        "Keep Sentinel-2 and Landsat in separate views with this metadata-verified "
        "correction caveat. Compare sensor magnitudes only after acknowledging the "
        "documented ia-r8 2024 residual low trajectory. Corrected values contain no yield estimates, "
        "no management recommendations, no causal claims, no agronomic risk classifications, "
        "and no composite soil-health scores."
    ),
}


def ndvi_audit_for_data(data: DashboardData) -> dict[str, Any]:
    """Return legacy preserved-output audit metadata or Phase 6 corrected metadata."""
    if data.data_version == DATA_VERSION_PHASE6:
        return PHASE6_NDVI_AUDIT
    return NDVI_SCALING_AUDIT


DISPLAY_COLUMN_LABELS: dict[str, str] = {
    "field_slug": "Field",
    "field_registry_id": "Field ID",
    "county_name": "County",
    "state": "State",
    "geometry_area_acres": "Acres",
    "geometry_area_ha": "Hectares",
    "crop_sequence": "Crop history",
    "crop_name": "Crop",
    "year": "Year",
    "data_status": "Data status",
    "peak_ndvi": "Peak NDVI",
    "peak_date": "Peak date",
    "peak_ndvi_field_5yr_mean": "Field 5-yr mean peak",
    "peak_ndvi_departure_from_field_5yr_mean": "Departure from field mean",
    "peak_ndvi_rank_in_field_5yr_1_highest": "Rank in field (1 = highest)",
    "farm_year_peak_field_count_mean": "Farm-year field-mean peak",
    "peak_ndvi_departure_from_farm_year_field_count_mean": "Departure from farm-year mean",
    "ndvi_trend_per_30d": "Trend per 30 days",
    "ndvi_trend_r2": "Trend R²",
    "ndvi_trend_n": "Trend points",
    "in_season_eligible_observation_count": "Eligible scenes",
    "in_season_scene_count": "In-season scenes",
    "in_season_low_valid_fraction_count": "Low-valid scenes",
    "in_season_no_valid_pixels_count": "Empty scenes",
    "in_season_non_ok_count": "Excluded scenes",
    "missing_peak_reason": "Why peak is missing",
    "explicit_gap_notes": "Coverage notes",
    "comparison_note": "Comparison note",
    "sensor_display_name": "Sensor",
    "years_with_eligible_observations": "Years with data",
    "years_missing_eligible_observations": "Years missing data",
    "missing_years": "Missing years",
    "mean_peak_ndvi": "Mean peak NDVI",
    "min_peak_ndvi": "Lowest peak NDVI",
    "max_peak_ndvi": "Highest peak NDVI",
    "mean_trend_per_30d": "Mean trend per 30 days",
    "valid_field_count": "Fields with data",
    "missing_field_count": "Fields missing data",
    "missing_fields": "Missing fields",
    "mean_peak_ndvi_field_count": "Mean peak (field average)",
    "mean_peak_ndvi_acreage_weighted": "Mean peak (acreage-weighted)",
    "mean_trend_per_30d_field_count": "Mean trend per 30 days",
    "total_in_season_eligible_observations": "Eligible scenes",
    "scene_date": "Scene date",
    "in_growing_season": "In growing season",
    "quality_flag": "Quality flag",
    "mean_ndvi": "Mean NDVI",
    "eligible_for_change_detection": "Eligible for change",
    "previous_eligible_scene_date": "Previous scene date",
    "previous_eligible_ndvi": "Previous NDVI",
    "ndvi_delta": "NDVI change",
    "change_type": "Change type",
    "is_peak": "Observed peak",
    "missing_change_reason": "Why change is missing",
    "notice_id": "Notice ID",
    "notice_type": "Notice type",
    "scope": "Scope",
    "sensor": "Sensor",
    "notice": "Notice",
    "source_table": "Source table",
    "crop_2021": "Crop 2021",
    "crop_2022": "Crop 2022",
    "crop_2023": "Crop 2023",
    "crop_2024": "Crop 2024",
    "crop_2025": "Crop 2025",
    "crop_changes_count": "Crop changes",
    "same_crop_transitions": "Same-crop transitions",
    "longest_same_crop_run": "Longest same-crop run",
    "coverage_gap_field_years": "Field-years with gaps",
    "map_value": "Map value",
    "missing_indicator": "Data status",
    "weather_complete_calendar_year": "Weather complete",
    "weather_missing_days": "Weather missing days",
    "sentinel_year_status": "Sentinel-2 status",
    "sentinel_in_season_scene_count": "Sentinel-2 scenes",
    "sentinel_in_season_missing_months": "Sentinel-2 missing months",
    "sentinel_in_season_coverage_gap": "Sentinel-2 coverage gap",
    "landsat_year_status": "Landsat status",
    "landsat_in_season_scene_count": "Landsat scenes",
    "landsat_in_season_eligible_scene_count": "Landsat eligible scenes",
    "landsat_in_season_low_quality_scene_count": "Landsat low-quality scenes",
    "landsat_in_season_missing_months": "Landsat missing months",
    "landsat_in_season_coverage_gap": "Landsat coverage gap",
    "has_explicit_gap": "Has explicit gap",
    "sensor_total_scenes": "All scenes",
    "sensor_in_season_scenes": "In-season scenes",
    "sensor_eligible_in_season": "Eligible in-season scenes",
    "sensor_low_valid_fraction": "Low-valid scenes",
    "sensor_no_valid_pixels": "Empty scenes",
    "sensor_missing_eligible_field_years": "Missing field-years",
    "event_type": "Event type",
    "threshold_value": "Threshold",
    "threshold_operator": "Threshold rule",
    "unit": "Unit",
    "observed_value": "Observed value",
    "definition_note": "Definition",
    "metric_label": "Metric",
    "field_value": "Field value",
    "field_5yr_mean": "Field 5-yr mean",
    "departure_from_field_5yr_mean": "Departure from field mean",
    "rank_in_field_5yr_1_highest": "Rank in field (1 = highest)",
    "farm_year_field_count_mean": "Farm-year field-mean",
    "departure_from_farm_year_field_count_mean": "Departure from farm-year mean",
    "soil_source": "Source",
    "property_label": "Soil property",
    "weighted_mean": "Weighted mean",
    "unweighted_mean": "Unweighted mean",
    "weighted_method": "Weighting method",
    "min_horizon_value": "Lowest horizon value",
    "max_horizon_value": "Highest horizon value",
    "soil_is_static": "Static soil value",
    "annual_soil_values_included": "Annual soil values",
    "weighted_mean_0_30cm": "Weighted mean 0-30 cm",
    "unweighted_mean_0_30cm": "Unweighted mean 0-30 cm",
    "weighted_method_0_30cm": "Weighting method",
    "min_depth_value": "Lowest depth value",
    "max_depth_value": "Highest depth value",
    "depth_label": "Depth",
    "depth_top_cm": "Top (cm)",
    "depth_bottom_cm": "Bottom (cm)",
    "awc_supported": "AWC available",
    "fields_with_values": "Fields with values",
    "note": "Note",
    "source": "Data source",
    "use": "Used for",
    "value": "Value",
}


def pretty_column_name(column: str) -> str:
    """Return a readable table heading for a raw output column name."""
    key = str(column)
    if key in DISPLAY_COLUMN_LABELS:
        return DISPLAY_COLUMN_LABELS[key]
    words = key.replace("_", " ").strip()
    return words[:1].upper() + words[1:] if words else key


def friendly_table(
    frame: pd.DataFrame,
    columns: list[str] | None = None,
    labels: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Select columns and give them readable headings without changing values."""
    selected = [col for col in (columns if columns is not None else frame.columns) if col in frame.columns]
    table = frame[selected].copy()
    mapping = {
        col: (labels or {}).get(col, pretty_column_name(col))
        for col in selected
    }
    return table.rename(columns=mapping)


def format_validation_timestamp(value: Any) -> str:
    """Format a validation timestamp compactly to minute resolution in UTC."""
    if value is None:
        return "Unknown"
    try:
        if pd.isna(value):
            return "Unknown"
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    if not text:
        return "Unknown"
    parsed = pd.to_datetime(text, utc=True, errors="coerce")
    if pd.isna(parsed):
        return text[:16]
    return parsed.strftime("%Y-%m-%d %H:%M UTC")


_REQUIRED_INTEGRATED = [
    "field_master.geojson",
    "field_year_master.csv",
    "daily_weather.csv",
    "ndvi_observations.csv",
    "soil_properties.csv",
    "data_coverage_by_field_year.csv",
    "data_coverage_manifest.json",
]
_REQUIRED_ANALYTICS = [
    "field_overview.csv",
    "field_crop_rotation_history.csv",
    "field_year_crop_rotation.csv",
    "annual_crop_distribution.csv",
    "crop_composition_summary.csv",
    "weather_field_year_metrics.csv",
    "weather_historical_comparisons.csv",
    "weather_event_days.csv",
    "weather_farm_year_summary.csv",
    "weather_farm_period_summary.csv",
    "ndvi_field_year_sensor_summary.csv",
    "ndvi_consecutive_changes.csv",
    "ndvi_field_sensor_summary.csv",
    "ndvi_farm_year_sensor_summary.csv",
    "ndvi_historical_comparisons.csv",
    "soil_ssurgo_field_property_summary.csv",
    "soil_ssurgo_depth_profile.csv",
    "soil_ssurgo_map_unit_composition.csv",
    "soil_ssurgo_drainage_summary.csv",
    "soil_ssurgo_drainage_farm_summary.csv",
    "soilgrids_depth_profile.csv",
    "soilgrids_0_30cm_summary.csv",
    "soil_awc_availability.csv",
    "soil_farm_summary.csv",
    "missing_data_notices.csv",
    "insights.csv",
    "insights.json",
    "farm_summary.json",
    "analytics_manifest.json",
    "validation_report.json",
]

_NATURAL_TOKEN = re.compile(r"(\d+)")


def natural_field_key(value: str) -> tuple[Any, ...]:
    parts = _NATURAL_TOKEN.split(str(value))
    return tuple(int(part) if part.isdigit() else part for part in parts)


@dataclass(frozen=True)
class DashboardPaths:
    runtime_base: Path
    grower_slug: str
    farm_slug: str
    farm_root: Path
    integrated_dir: Path
    analytics_dir: Path
    data_version: str = DATA_VERSION_LEGACY


@dataclass(frozen=True)
class DashboardData:
    paths: DashboardPaths
    field_master_geojson: dict[str, Any]
    field_master: pd.DataFrame
    field_year_master: pd.DataFrame
    daily_weather: pd.DataFrame
    ndvi_observations: pd.DataFrame
    soil_properties: pd.DataFrame
    data_coverage_by_field_year: pd.DataFrame
    integrated_manifest: dict[str, Any]
    field_overview: pd.DataFrame
    field_crop_rotation_history: pd.DataFrame
    field_year_crop_rotation: pd.DataFrame
    annual_crop_distribution: pd.DataFrame
    crop_composition_summary: pd.DataFrame
    weather_field_year_metrics: pd.DataFrame
    weather_historical_comparisons: pd.DataFrame
    weather_event_days: pd.DataFrame
    weather_farm_year_summary: pd.DataFrame
    weather_farm_period_summary: pd.DataFrame
    ndvi_field_year_sensor_summary: pd.DataFrame
    ndvi_consecutive_changes: pd.DataFrame
    ndvi_field_sensor_summary: pd.DataFrame
    ndvi_farm_year_sensor_summary: pd.DataFrame
    ndvi_historical_comparisons: pd.DataFrame
    soil_ssurgo_field_property_summary: pd.DataFrame
    soil_ssurgo_depth_profile: pd.DataFrame
    soil_ssurgo_map_unit_composition: pd.DataFrame
    soil_ssurgo_drainage_summary: pd.DataFrame
    soil_ssurgo_drainage_farm_summary: pd.DataFrame
    soilgrids_depth_profile: pd.DataFrame
    soilgrids_0_30cm_summary: pd.DataFrame
    soil_awc_availability: pd.DataFrame
    soil_farm_summary: pd.DataFrame
    missing_data_notices: pd.DataFrame
    insights: pd.DataFrame
    insights_json: dict[str, Any]
    farm_summary: dict[str, Any]
    analytics_manifest: dict[str, Any]
    validation_report: dict[str, Any]
    data_version: str = DATA_VERSION_LEGACY
    sentinel2_correction: dict[str, Any] | None = None


@dataclass(frozen=True)
class MapMetric:
    key: str
    label: str
    unit: str
    values: dict[str, float]
    display: dict[str, str]
    missing_fields: list[str]
    categorical: bool = False
    categories: dict[float, str] | None = None
    caveat: str = ""
    period_note: str = ""


def normalize_data_version(value: str | None) -> str:
    if value is None or str(value).strip() == "":
        value = os.environ.get(DATA_VERSION_ENV_VAR, DATA_VERSION_LEGACY)
    normalized = str(value).strip().lower()
    if normalized in {"legacy", "phase3", "phase4", "phase5"}:
        return DATA_VERSION_LEGACY
    if normalized in {"phase6", "phase-6", "corrected", "v2"}:
        return DATA_VERSION_PHASE6
    raise InputValidationError(
        f"Unsupported dashboard data version: {value!r}; use 'legacy' or 'phase6'"
    )


def resolve_dashboard_paths(
    data_root: str | Path | None = None,
    grower_slug: str = DEFAULT_GROWER_SLUG,
    farm_slug: str = DEFAULT_FARM_SLUG,
    data_version: str | None = None,
) -> DashboardPaths:
    version = normalize_data_version(data_version)
    integrated_subdir, analytics_subdir = DATA_VERSION_PATHS[version]
    runtime_base = resolve_runtime_base(data_root)
    farm_root = runtime_base / "growers" / grower_slug / "farms" / farm_slug
    if not farm_root.is_dir():
        raise InputValidationError(f"Farm directory not found: {farm_root}")
    paths = DashboardPaths(
        runtime_base=runtime_base,
        grower_slug=grower_slug,
        farm_slug=farm_slug,
        farm_root=farm_root,
        integrated_dir=farm_root / integrated_subdir,
        analytics_dir=farm_root / analytics_subdir,
        data_version=version,
    )
    missing: list[str] = []
    for name in _REQUIRED_INTEGRATED:
        if not (paths.integrated_dir / name).is_file():
            missing.append(f"{integrated_subdir}/{name}")
    for name in _REQUIRED_ANALYTICS:
        if not (paths.analytics_dir / name).is_file():
            missing.append(f"{analytics_subdir}/{name}")
    if missing:
        raise InputValidationError(
            "Validated runtime outputs are missing: " + ", ".join(missing)
        )
    return paths


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, low_memory=False)


@lru_cache(maxsize=8)
def _load_dashboard_data_cached(
    runtime_base: str,
    grower_slug: str,
    farm_slug: str,
    data_version: str,
) -> DashboardData:
    runtime_path = Path(runtime_base)
    farm_root = runtime_path / "growers" / grower_slug / "farms" / farm_slug
    integrated_subdir, analytics_subdir = DATA_VERSION_PATHS[data_version]
    paths = DashboardPaths(
        runtime_base=runtime_path,
        grower_slug=grower_slug,
        farm_slug=farm_slug,
        farm_root=farm_root,
        integrated_dir=farm_root / integrated_subdir,
        analytics_dir=farm_root / analytics_subdir,
        data_version=data_version,
    )
    integrated = paths.integrated_dir
    analytics = paths.analytics_dir
    integrated_manifest = _read_json(integrated / "data_coverage_manifest.json")
    correction = integrated_manifest.get("sentinel2_correction")
    if data_version == DATA_VERSION_PHASE6 and not isinstance(correction, dict):
        raise InputValidationError(
            "Phase 6 dashboard data requires sentinel2_correction provenance in the integrated manifest"
        )
    field_master_geojson = _read_json(integrated / "field_master.geojson")
    field_master = pd.DataFrame(
        [dict(feature.get("properties", {})) for feature in field_master_geojson.get("features", [])]
    )
    return DashboardData(
        paths=paths,
        field_master_geojson=field_master_geojson,
        field_master=field_master,
        field_year_master=_read_csv(integrated / "field_year_master.csv"),
        daily_weather=_read_csv(integrated / "daily_weather.csv"),
        ndvi_observations=_read_csv(integrated / "ndvi_observations.csv"),
        soil_properties=_read_csv(integrated / "soil_properties.csv"),
        data_coverage_by_field_year=_read_csv(
            integrated / "data_coverage_by_field_year.csv"
        ),
        integrated_manifest=integrated_manifest,
        field_overview=_read_csv(analytics / "field_overview.csv"),
        field_crop_rotation_history=_read_csv(analytics / "field_crop_rotation_history.csv"),
        field_year_crop_rotation=_read_csv(analytics / "field_year_crop_rotation.csv"),
        annual_crop_distribution=_read_csv(analytics / "annual_crop_distribution.csv"),
        crop_composition_summary=_read_csv(analytics / "crop_composition_summary.csv"),
        weather_field_year_metrics=_read_csv(analytics / "weather_field_year_metrics.csv"),
        weather_historical_comparisons=_read_csv(analytics / "weather_historical_comparisons.csv"),
        weather_event_days=_read_csv(analytics / "weather_event_days.csv"),
        weather_farm_year_summary=_read_csv(analytics / "weather_farm_year_summary.csv"),
        weather_farm_period_summary=_read_csv(analytics / "weather_farm_period_summary.csv"),
        ndvi_field_year_sensor_summary=_read_csv(
            analytics / "ndvi_field_year_sensor_summary.csv"
        ),
        ndvi_consecutive_changes=_read_csv(analytics / "ndvi_consecutive_changes.csv"),
        ndvi_field_sensor_summary=_read_csv(analytics / "ndvi_field_sensor_summary.csv"),
        ndvi_farm_year_sensor_summary=_read_csv(
            analytics / "ndvi_farm_year_sensor_summary.csv"
        ),
        ndvi_historical_comparisons=_read_csv(analytics / "ndvi_historical_comparisons.csv"),
        soil_ssurgo_field_property_summary=_read_csv(
            analytics / "soil_ssurgo_field_property_summary.csv"
        ),
        soil_ssurgo_depth_profile=_read_csv(analytics / "soil_ssurgo_depth_profile.csv"),
        soil_ssurgo_map_unit_composition=_read_csv(
            analytics / "soil_ssurgo_map_unit_composition.csv"
        ),
        soil_ssurgo_drainage_summary=_read_csv(analytics / "soil_ssurgo_drainage_summary.csv"),
        soil_ssurgo_drainage_farm_summary=_read_csv(
            analytics / "soil_ssurgo_drainage_farm_summary.csv"
        ),
        soilgrids_depth_profile=_read_csv(analytics / "soilgrids_depth_profile.csv"),
        soilgrids_0_30cm_summary=_read_csv(analytics / "soilgrids_0_30cm_summary.csv"),
        soil_awc_availability=_read_csv(analytics / "soil_awc_availability.csv"),
        soil_farm_summary=_read_csv(analytics / "soil_farm_summary.csv"),
        missing_data_notices=_read_csv(analytics / "missing_data_notices.csv"),
        insights=_read_csv(analytics / "insights.csv"),
        insights_json=_read_json(analytics / "insights.json"),
        farm_summary=_read_json(analytics / "farm_summary.json"),
        analytics_manifest=_read_json(analytics / "analytics_manifest.json"),
        validation_report=_read_json(analytics / "validation_report.json"),
        data_version=data_version,
        sentinel2_correction=correction if isinstance(correction, dict) else None,
    )


def load_dashboard_data(
    data_root: str | Path | None = None,
    grower_slug: str = DEFAULT_GROWER_SLUG,
    farm_slug: str = DEFAULT_FARM_SLUG,
    data_version: str | None = None,
) -> DashboardData:
    """Load validated runtime outputs read-only (legacy default or Phase 6 opt-in)."""
    paths = resolve_dashboard_paths(data_root, grower_slug, farm_slug, data_version)
    return _load_dashboard_data_cached(
        str(paths.runtime_base),
        grower_slug,
        farm_slug,
        paths.data_version,
    )


def clear_dashboard_cache() -> None:
    """Clear the in-process data cache (used by tests)."""
    _load_dashboard_data_cached.cache_clear()


def field_slugs(data: DashboardData) -> list[str]:
    return sorted(
        data.field_overview["field_slug"].astype(str).unique().tolist(),
        key=natural_field_key,
    )


def year_values(data: DashboardData) -> list[int]:
    return sorted(int(year) for year in data.farm_summary["farm"]["years"])


def normalize_field_filter(field_filter: str | None) -> str | None:
    if field_filter is None or str(field_filter) in {"", ALL_FIELDS_LABEL}:
        return None
    return str(field_filter)


def normalize_year_filter(year_filter: int | str | None) -> int | None:
    if year_filter is None or str(year_filter) in {"", ALL_YEARS_LABEL}:
        return None
    return int(year_filter)


def validate_field_filter(data: DashboardData, field_filter: str | None) -> str | None:
    normalized = normalize_field_filter(field_filter)
    if normalized is not None and normalized not in set(field_slugs(data)):
        raise InputValidationError(f"Unknown field filter: {field_filter!r}")
    return normalized


def filter_by_field(frame: pd.DataFrame, field_filter: str | None) -> pd.DataFrame:
    field = normalize_field_filter(field_filter)
    if field is None:
        return frame.copy()
    if "field_slug" not in frame.columns:
        raise InputValidationError("Field filter requested for a table without field_slug")
    return frame[frame["field_slug"].astype(str) == field].copy()


def filter_by_year(
    frame: pd.DataFrame,
    year_filter: int | str | None,
    *,
    column: str = "year",
) -> pd.DataFrame:
    year = normalize_year_filter(year_filter)
    if year is None:
        return frame.copy()
    if column not in frame.columns:
        raise InputValidationError(f"Year filter requested for a table without {column}")
    return frame[pd.to_numeric(frame[column], errors="coerce") == year].copy()


def filter_scope(
    data: DashboardData,
    field_filter: str | None,
    year_filter: int | str | None,
) -> tuple[str | None, int | None]:
    return (
        validate_field_filter(data, field_filter),
        normalize_year_filter(year_filter),
    )


def field_overview_scope(data: DashboardData, field_filter: str | None) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    frame = data.field_overview.copy()
    if field is not None:
        frame = frame[frame["field_slug"].astype(str) == field].copy()
    frame["_sort"] = frame["field_slug"].astype(str).map(natural_field_key)
    return frame.sort_values("_sort").drop(columns="_sort").reset_index(drop=True)


def overview_metrics(data: DashboardData, field_filter: str | None) -> dict[str, Any]:
    field = validate_field_filter(data, field_filter)
    scope = field_overview_scope(data, field)
    if scope.empty:
        raise InputValidationError("No fields match the selected filter")
    if field is not None:
        row = scope.iloc[0]
        return {
            "scope": field,
            "field_count": 1,
            "total_area_acres": float(row["geometry_area_acres"]),
            "total_area_ha": float(row["geometry_area_ha"]),
            "mean_field_area_acres": float(row["geometry_area_acres"]),
            "median_field_area_acres": float(row["geometry_area_acres"]),
            "min_field_area_acres": float(row["geometry_area_acres"]),
            "max_field_area_acres": float(row["geometry_area_acres"]),
            "smallest_field_slug": field,
            "largest_field_slug": field,
            "field_year_count": int(row["field_years_observed"]),
            "years": str(row["years_covered"]),
        }
    farm_overview = data.farm_summary["farm_overview"]
    return {
        "scope": ALL_FIELDS_LABEL,
        "field_count": int(len(scope)),
        "total_area_acres": float(scope["geometry_area_acres"].sum()),
        "total_area_ha": float(scope["geometry_area_ha"].sum()),
        "mean_field_area_acres": float(scope["geometry_area_acres"].mean()),
        "median_field_area_acres": float(scope["geometry_area_acres"].median()),
        "min_field_area_acres": float(scope["geometry_area_acres"].min()),
        "max_field_area_acres": float(scope["geometry_area_acres"].max()),
        "smallest_field_slug": str(scope.loc[scope["geometry_area_acres"].idxmin(), "field_slug"]),
        "largest_field_slug": str(scope.loc[scope["geometry_area_acres"].idxmax(), "field_slug"]),
        "field_year_count": int(scope["field_years_observed"].sum()),
        "years": str(farm_overview.get("years", "2021-2025")),
    }


def crop_distribution(
    data: DashboardData,
    field_filter: str | None,
    year_filter: int | str | None,
) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    frame = filter_by_field(data.field_year_crop_rotation, field)
    frame = filter_by_year(frame, year)
    if frame.empty:
        return pd.DataFrame(
            columns=[
                "crop_name",
                "field_count",
                "field_year_count",
                "geometry_area_acres",
                "field_count_share_pct",
                "area_share_pct",
            ]
        )
    grouped = (
        frame.groupby("crop_name", dropna=False)
        .agg(
            field_count=("field_slug", "nunique"),
            field_year_count=("field_slug", "size"),
            geometry_area_acres=("geometry_area_acres", "sum"),
        )
        .reset_index()
    )
    total_count = grouped["field_count"].sum()
    total_field_years = grouped["field_year_count"].sum()
    total_area = grouped["geometry_area_acres"].sum()
    grouped["field_count_share_pct"] = (
        100.0 * grouped["field_count"] / total_count if total_count else 0.0
    )
    grouped["field_year_share_pct"] = (
        100.0 * grouped["field_year_count"] / total_field_years
        if total_field_years
        else 0.0
    )
    grouped["area_share_pct"] = (
        100.0 * grouped["geometry_area_acres"] / total_area if total_area else 0.0
    )
    return grouped.sort_values("geometry_area_acres", ascending=False).reset_index(drop=True)


def annual_crop_series(data: DashboardData, field_filter: str | None) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    frame = filter_by_field(data.field_year_crop_rotation, field)
    grouped = (
        frame.groupby(["year", "crop_name"])
        .agg(
            field_count=("field_slug", "nunique"),
            geometry_area_acres=("geometry_area_acres", "sum"),
        )
        .reset_index()
    )
    totals = grouped.groupby("year")["geometry_area_acres"].transform("sum")
    grouped["area_share_pct"] = 100.0 * grouped["geometry_area_acres"] / totals
    return grouped.sort_values(["year", "crop_name"]).reset_index(drop=True)


def rotation_summary(data: DashboardData, field_filter: str | None) -> dict[str, Any]:
    field = validate_field_filter(data, field_filter)
    history = filter_by_field(data.field_crop_rotation_history, field)
    transitions = filter_by_field(data.field_year_crop_rotation, field)
    transitions = transitions[transitions["previous_crop"].notna()]
    total = int(len(transitions))
    changed = int(transitions["crop_changed_from_previous"].fillna(False).astype(bool).sum())
    return {
        "fields": int(len(history)),
        "transitions": total,
        "changed": changed,
        "same": total - changed,
        "change_pct": (100.0 * changed / total) if total else 0.0,
        "longest_same_crop_run": int(history["longest_same_crop_run"].max()) if not history.empty else 0,
        "crop_changes_total": int(history["crop_changes_count"].sum()) if not history.empty else 0,
    }


def select_insights(data: DashboardData, field_filter: str | None) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    frame = data.insights.copy()
    if field is None:
        return frame[frame["scope"].astype(str) == "farm"].reset_index(drop=True)
    farm_insights = frame[frame["scope"].astype(str) == "farm"]
    field_insights = frame[
        (frame["scope"].astype(str) == "field")
        & (frame["field_slug"].astype(str) == field)
    ]
    return pd.concat([field_insights, farm_insights], ignore_index=True)


def weather_metrics_scope(
    data: DashboardData,
    field_filter: str | None,
    year_filter: int | str | None,
) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    frame = filter_by_field(data.weather_field_year_metrics, field)
    return filter_by_year(frame, year)


def _mean_valid(series: pd.Series) -> float | None:
    values = pd.to_numeric(series, errors="coerce").dropna()
    if values.empty:
        return None
    return float(values.mean())


def weather_summary(
    data: DashboardData,
    field_filter: str | None,
    year_filter: int | str | None,
) -> dict[str, Any]:
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    frame = weather_metrics_scope(data, field, year)
    if frame.empty:
        return {}
    metrics = {
        "precip_total_mm": "precip_total_mm",
        "mean_temp_c": "mean_temp_c",
        "gdd_total_c_day": "gdd_total_c_day",
        "heavy_precip_days": "heavy_precip_days",
        "hot_days_ge_30c": "hot_days_ge_30c",
        "extreme_heat_days_ge_35c": "extreme_heat_days_ge_35c",
        "frost_days_le_0c": "frost_days_le_0c",
    }
    result: dict[str, Any] = {
        "field_count": int(frame["field_slug"].nunique()),
        "field_year_rows": int(len(frame)),
        "scope_field": field,
        "scope_year": year,
    }
    for key, column in metrics.items():
        result[key] = _mean_valid(frame[column])
        result[f"{key}_valid"] = int(pd.to_numeric(frame[column], errors="coerce").notna().sum())
    if field is None and year is not None and year in set(data.weather_farm_year_summary["year"].astype(int)):
        row = data.weather_farm_year_summary[
            data.weather_farm_year_summary["year"].astype(int) == year
        ].iloc[0]
        result["acreage_weighted"] = {
            "precip_total_mm": float(row["precip_total_mm_acreage_weighted_mean"]),
            "mean_temp_c": float(row["mean_temp_c_acreage_weighted_mean"]),
            "gdd_total_c_day": float(row["gdd_total_c_day_acreage_weighted_mean"]),
        }
    elif field is None and year is None:
        period = data.weather_farm_period_summary.iloc[0]
        result["acreage_weighted"] = {
            "precip_total_mm": float(period["precip_total_mm_pooled_acreage_weighted_mean"]),
            "mean_temp_c": float(period["mean_temp_c_pooled_acreage_weighted_mean"]),
            "gdd_total_c_day": float(period["gdd_total_c_day_pooled_acreage_weighted_mean"]),
        }
    else:
        result["acreage_weighted"] = None
    return result


def weather_yearly(
    data: DashboardData,
    field_filter: str | None,
) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    frame = filter_by_field(data.weather_field_year_metrics, field)
    grouped = (
        frame.groupby("year", as_index=False)
        .agg(
            field_count=("field_slug", "nunique"),
            precip_total_mm=("precip_total_mm", "mean"),
            mean_temp_c=("mean_temp_c", "mean"),
            gdd_total_c_day=("gdd_total_c_day", "mean"),
            heavy_precip_days=("heavy_precip_days", "mean"),
            hot_days_ge_30c=("hot_days_ge_30c", "mean"),
            extreme_heat_days_ge_35c=("extreme_heat_days_ge_35c", "mean"),
            frost_days_le_0c=("frost_days_le_0c", "mean"),
        )
        .sort_values("year")
        .reset_index(drop=True)
    )
    return grouped


def daily_weather_scope(
    data: DashboardData,
    field_filter: str | None,
    year_filter: int | str | None,
) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    frame = filter_by_field(data.daily_weather, field)
    frame = filter_by_year(frame, year)
    frame["date"] = pd.to_datetime(frame["date"])
    return frame.sort_values(["date", "field_slug"]).reset_index(drop=True)


def daily_weather_aggregate(
    data: DashboardData,
    field_filter: str | None,
    year_filter: int | str | None,
) -> pd.DataFrame:
    """Average daily weather across selected fields, preserving actual dates."""
    frame = daily_weather_scope(data, field_filter, year_filter)
    if frame.empty:
        return frame
    for column in [
        "PRECTOTCORR",
        "T2M",
        "T2M_MAX",
        "T2M_MIN",
        "tmean_c",
        "gdd_c_day",
        "gdd_cumulative_c_day",
    ]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    grouped = (
        frame.groupby(["year", "date"], as_index=False)
        .agg(
            field_count=("field_slug", "nunique"),
            precip_mm=("PRECTOTCORR", "mean"),
            tmean_c=("T2M", "mean"),
            tmin_c=("T2M_MIN", "mean"),
            tmax_c=("T2M_MAX", "mean"),
            gdd_daily_c_day=("gdd_c_day", "mean"),
            gdd_cumulative_c_day=("gdd_cumulative_c_day", "mean"),
        )
        .sort_values(["year", "date"])
        .reset_index(drop=True)
    )
    return grouped


def event_days_scope(
    data: DashboardData,
    field_filter: str | None,
    year_filter: int | str | None,
) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    frame = filter_by_field(data.weather_event_days, field)
    return filter_by_year(frame, year)


def ndvi_summary_scope(
    data: DashboardData,
    sensor: str,
    field_filter: str | None,
    year_filter: int | str | None,
) -> pd.DataFrame:
    if sensor not in SENSORS:
        raise InputValidationError(f"Unsupported sensor: {sensor}")
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    frame = data.ndvi_field_year_sensor_summary[
        data.ndvi_field_year_sensor_summary["sensor"].astype(str) == sensor
    ].copy()
    frame = filter_by_field(frame, field)
    return filter_by_year(frame, year)


def ndvi_observations_scope(
    data: DashboardData,
    sensor: str,
    field_filter: str | None,
    year_filter: int | str | None,
    *,
    eligible_only: bool = True,
) -> pd.DataFrame:
    if sensor not in SENSORS:
        raise InputValidationError(f"Unsupported sensor: {sensor}")
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    frame = data.ndvi_observations[
        data.ndvi_observations["sensor"].astype(str) == sensor
    ].copy()
    frame = filter_by_field(frame, field)
    frame = filter_by_year(frame, year)
    if eligible_only:
        in_season = frame["in_growing_season"].fillna(False).astype(bool)
        ok = frame["quality_flag"].astype(str) == "ok"
        frame = frame[in_season & ok].copy()
    frame["scene_date"] = pd.to_datetime(frame["scene_date"])
    frame["mean_ndvi"] = pd.to_numeric(frame["mean_ndvi"], errors="coerce")
    return frame.sort_values(["scene_date", "field_slug"]).reset_index(drop=True)


def ndvi_summary(
    data: DashboardData,
    sensor: str,
    field_filter: str | None,
    year_filter: int | str | None,
) -> dict[str, Any]:
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    frame = ndvi_summary_scope(data, sensor, field, year)
    if frame.empty:
        return {
            "sensor": sensor,
            "sensor_label": SENSOR_LABELS[sensor],
            "valid_field_count": 0,
            "valid_field_year_count": 0,
            "scope_field_count": 0,
            "scope_field_year_count": 0,
            "missing_field_count": 0,
            "missing_fields": [],
            "mean_peak_ndvi": None,
            "mean_peak_date": None,
            "mean_trend_per_30d": None,
            "eligible_observations": 0,
            "data_status_counts": {},
        }
    peak = pd.to_numeric(frame["peak_ndvi"], errors="coerce")
    valid_peak = peak.dropna()
    valid_rows = frame[peak.notna()].copy()
    peak_date = None
    if not valid_rows.empty:
        peak_date = str(valid_rows["peak_date"].astype(str).mode().iloc[0])
    missing = sorted(
        set(field_slugs(data)) - set(frame.loc[peak.notna(), "field_slug"].astype(str)),
        key=natural_field_key,
    ) if field is None else (
        [] if valid_peak.notna().any() else [field]
    )
    return {
        "sensor": sensor,
        "sensor_label": SENSOR_LABELS[sensor],
        "valid_field_count": int(frame.loc[peak.notna(), "field_slug"].astype(str).nunique()),
        "valid_field_year_count": int(valid_peak.notna().sum()),
        "scope_field_count": int(frame["field_slug"].astype(str).nunique()),
        "scope_field_year_count": int(len(frame)),
        "missing_field_count": int(len(missing)),
        "missing_fields": missing,
        "mean_peak_ndvi": float(valid_peak.mean()) if not valid_peak.empty else None,
        "mean_peak_date": peak_date,
        "mean_trend_per_30d": _mean_valid(frame["ndvi_trend_per_30d"]),
        "eligible_observations": int(
            pd.to_numeric(frame["in_season_eligible_observation_count"], errors="coerce")
            .fillna(0)
            .sum()
        ),
        "data_status_counts": frame["data_status"].astype(str).value_counts().to_dict(),
    }


def ndvi_field_sensor_scope(
    data: DashboardData,
    sensor: str,
    field_filter: str | None,
) -> pd.DataFrame:
    if sensor not in SENSORS:
        raise InputValidationError(f"Unsupported sensor: {sensor}")
    field = validate_field_filter(data, field_filter)
    frame = data.ndvi_field_sensor_summary[
        data.ndvi_field_sensor_summary["sensor"].astype(str) == sensor
    ].copy()
    return filter_by_field(frame, field)


def ndvi_historical_scope(
    data: DashboardData,
    sensor: str,
    field_filter: str | None,
    year_filter: int | str | None = None,
) -> pd.DataFrame:
    if sensor not in SENSORS:
        raise InputValidationError(f"Unsupported sensor: {sensor}")
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    frame = data.ndvi_historical_comparisons[
        data.ndvi_historical_comparisons["sensor"].astype(str) == sensor
    ].copy()
    frame = filter_by_field(frame, field)
    return filter_by_year(frame, year)


def soil_ssurgo_scope(
    data: DashboardData,
    field_filter: str | None,
    property_name: str | None = None,
) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    frame = filter_by_field(data.soil_ssurgo_field_property_summary, field)
    if property_name is not None:
        frame = frame[frame["property"].astype(str) == property_name].copy()
    return frame


def soilgrids_scope(
    data: DashboardData,
    field_filter: str | None,
    property_name: str | None = None,
) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    frame = filter_by_field(data.soilgrids_0_30cm_summary, field)
    if property_name is not None:
        frame = frame[frame["property"].astype(str) == property_name].copy()
    return frame


def soil_drainage_scope(
    data: DashboardData,
    field_filter: str | None,
) -> pd.DataFrame:
    """Return drainage shares by assigning each unique map unit to its dominant component.

    The preserved Phase 4 field-level drainage summary groups all components by
    drainage class before de-duplicating map units, so a map unit with components
    in more than one drainage class can be counted in multiple field rows (its
    field-level map-unit fractions can sum slightly above 100%). The Phase 4
    farm drainage summary de-duplicates map units first. To keep field and
    farm views consistent and avoid modifying approved Phase 4 outputs, this
    read-only dashboard helper derives the same dominant-component assignment
    directly from the validated Phase 4 map-unit composition table.
    """
    field = validate_field_filter(data, field_filter)
    composition = data.soil_ssurgo_map_unit_composition.copy()
    composition = filter_by_field(composition, field)
    if composition.empty:
        return pd.DataFrame(
            columns=[
                "field_slug",
                "drainage_class",
                "map_unit_area_fraction_of_field",
                "geometry_area_acres",
                "map_unit_count",
            ]
        )
    composition["_dominant"] = (
        composition["is_dominant_component_in_map_unit"]
        .fillna(False)
        .astype(str)
        .str.lower()
        .isin(["true", "1", "yes"])
    )
    composition["comppct_r"] = pd.to_numeric(
        composition["comppct_r"], errors="coerce"
    )
    composition["map_unit_area_fraction"] = pd.to_numeric(
        composition["map_unit_area_fraction"], errors="coerce"
    )
    composition["field_area_acres"] = pd.to_numeric(
        composition["field_area_acres"], errors="coerce"
    )
    composition["drainagecl"] = (
        composition["drainagecl"].fillna("Not reported").astype(str).replace("", "Not reported")
    )
    composition = composition.sort_values(
        ["field_slug", "mukey", "_dominant", "comppct_r", "compname"],
        ascending=[True, True, False, False, True],
    )
    unique_map_units = composition.drop_duplicates(
        ["field_slug", "mukey"], keep="first"
    )
    grouped = (
        unique_map_units.groupby(["field_slug", "drainagecl"], as_index=False)
        .agg(
            map_unit_area_fraction_of_field=("map_unit_area_fraction", "sum"),
            geometry_area_acres=("field_area_acres", "first"),
            map_unit_count=("mukey", "nunique"),
        )
        .rename(columns={"drainagecl": "drainage_class"})
    )
    grouped["_sort"] = grouped["field_slug"].astype(str).map(natural_field_key)
    return (
        grouped.sort_values(["_sort", "map_unit_area_fraction_of_field"], ascending=[True, False])
        .drop(columns="_sort")
        .reset_index(drop=True)
    )


def missing_notices_scope(
    data: DashboardData,
    field_filter: str | None,
    year_filter: int | str | None,
) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    frame = filter_by_field(data.missing_data_notices, field)
    if year is not None:
        years = pd.to_numeric(frame["year"], errors="coerce")
        frame = frame[years.isna() | (years == year)].copy()
    return frame


def coverage_scope(
    data: DashboardData,
    field_filter: str | None,
    year_filter: int | str | None,
) -> pd.DataFrame:
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    frame = filter_by_field(data.data_coverage_by_field_year, field)
    frame = filter_by_year(frame, year)
    frame["_sort"] = frame["field_slug"].astype(str).map(natural_field_key)
    return (
        frame.sort_values(["_sort", "year"])
        .drop(columns="_sort")
        .reset_index(drop=True)
    )


def build_map_metric(
    data: DashboardData,
    metric_key: str,
    field_filter: str | None,
    year_filter: int | str | None,
) -> MapMetric:
    """Return polygon values, display labels, and missing fields for the map."""
    field = validate_field_filter(data, field_filter)
    year = normalize_year_filter(year_filter)
    all_fields = field_slugs(data)
    overview = data.field_overview.set_index("field_slug")
    crop_lookup = data.field_year_crop_rotation.set_index(["field_slug", "year"])

    def area_text(slug: str) -> str:
        if slug in overview.index:
            return f"{float(overview.loc[slug, 'geometry_area_acres']):,.1f} acres"
        return "Area unavailable"

    def crop_text(slug: str, year_value: int | None) -> str:
        if year_value is None:
            return str(overview.loc[slug, "crop_sequence"]) if slug in overview.index else "Crop history unavailable"
        key = (slug, year_value)
        if key in crop_lookup.index:
            return str(crop_lookup.loc[key, "crop_name"])
        return "Crop unavailable"

    if metric_key == "crop":
        selected_year = year if year is not None else (max(year_values(data)) if year_values(data) else 2025)
        values: dict[str, float] = {}
        display: dict[str, str] = {}
        missing: list[str] = []
        categories = {0.0: "Corn", 1.0: "Soybeans", 2.0: "Other / unclassified"}
        for slug in all_fields:
            crop = crop_text(slug, selected_year)
            if crop == "Corn":
                code = 0.0
            elif crop == "Soybeans":
                code = 1.0
            elif crop in {"Crop unavailable", "Crop history unavailable"}:
                missing.append(slug)
                continue
            else:
                code = 2.0
            values[slug] = code
            display[slug] = f"{crop} ({selected_year})"
        return MapMetric(
            key=metric_key,
            label=f"Crop in {selected_year}",
            unit="",
            values=values,
            display=display,
            missing_fields=missing,
            categorical=True,
            categories=categories,
            period_note=(
                f"Selected year {selected_year}"
                if year is not None
                else f"All-years filter uses latest year {selected_year}"
            ),
        )

    if metric_key == "size":
        values = {}
        display = {}
        missing = []
        for slug in all_fields:
            if slug not in overview.index:
                missing.append(slug)
                continue
            value = float(overview.loc[slug, "geometry_area_acres"])
            values[slug] = value
            display[slug] = f"{value:,.1f} acres"
        return MapMetric(
            key=metric_key,
            label="Field size (acres)",
            unit="acres",
            values=values,
            display=display,
            missing_fields=missing,
        )

    if metric_key in {"ndvi_sentinel", "ndvi_landsat"}:
        sensor = "sentinel" if metric_key.endswith("sentinel") else "landsat"
        values = {}
        display = {}
        missing = []
        if year is not None:
            frame = ndvi_summary_scope(data, sensor, None, year).set_index("field_slug")
            for slug in all_fields:
                if slug not in frame.index or pd.isna(frame.loc[slug, "peak_ndvi"]):
                    missing.append(slug)
                    continue
                value = float(frame.loc[slug, "peak_ndvi"])
                values[slug] = value
                display[slug] = f"{value:.3f} (peak {frame.loc[slug, 'peak_date']})"
            period_note = f"Observed peak NDVI in {year}; missing fields have no eligible in-season observation"
        else:
            frame = ndvi_field_sensor_scope(data, sensor, None).set_index("field_slug")
            for slug in all_fields:
                if slug not in frame.index or pd.isna(frame.loc[slug, "mean_peak_ndvi"]):
                    missing.append(slug)
                    continue
                value = float(frame.loc[slug, "mean_peak_ndvi"])
                values[slug] = value
                display[slug] = f"{value:.3f} (5-year mean peak)"
            period_note = "5-year mean observed peak NDVI; missing fields have no eligible in-season observation"
        caveat = ""
        if sensor == "sentinel":
            if data.data_version == DATA_VERSION_PHASE6:
                caveat = (
                    "Phase 6 corrected Sentinel-2: metadata-verified BOA_ADD_OFFSET "
                    "(-1000 DN) was applied once to original raw red/NIR bands for "
                    "baseline 04.00+ scenes; pre-04.00 scenes are unchanged. Landsat "
                    "remains unchanged and separate. ia-r8 2024 stays unusually low "
                    "after correction; original observations are retained."
                )
            else:
                caveat = (
                    "Scaling audit: preserved Sentinel-2 values from 2022-2025 are "
                    "biased low because BOA_ADD_OFFSET (-1000 DN) was not applied; "
                    "do not compare Sentinel-2 magnitudes directly with Landsat."
                )
        else:
            caveat = (
                "Landsat scaling verified (Collection 2 scale/offset, QA mask, "
                "valid-pixel fraction, and Apr 1-Sep 30 seasonal filter)."
            )
        return MapMetric(
            key=metric_key,
            label=f"NDVI — {SENSOR_LABELS[sensor]}",
            unit="NDVI (unitless)",
            values=values,
            display=display,
            missing_fields=missing,
            caveat=caveat,
            period_note=period_note,
        )

    if metric_key.startswith("ssurgo_"):
        property_map = {
            "ssurgo_ph": ("ph_1to1_water", "SSURGO pH (1:1 water)", "pH (unitless)"),
            "ssurgo_om": ("organic_matter", "SSURGO organic matter (%)", "%"),
            "ssurgo_awc": (
                "available_water_capacity_ratio",
                "SSURGO available water capacity (cm/cm)",
                "cm/cm",
            ),
            "ssurgo_clay": ("clay", "SSURGO clay (%)", "%"),
        }
        property_name, label, unit = property_map[metric_key]
        frame = soil_ssurgo_scope(data, None, property_name).set_index("field_slug")
        values = {}
        display = {}
        missing = []
        for slug in all_fields:
            if slug not in frame.index or pd.isna(frame.loc[slug, "weighted_mean"]):
                missing.append(slug)
                continue
            value = float(frame.loc[slug, "weighted_mean"])
            values[slug] = value
            display[slug] = f"{value:,.2f} {unit}"
        return MapMetric(
            key=metric_key,
            label=label,
            unit=unit,
            values=values,
            display=display,
            missing_fields=missing,
            period_note="Static SSURGO topsoil (<30 cm top depth) area/component/thickness-weighted mean; no year dimension",
        )

    if metric_key.startswith("soilgrids_"):
        property_map = {
            "soilgrids_clay": ("clay", "SoilGrids 0-30 cm clay (%)", "%"),
            "soilgrids_ph": ("ph_h2o_1to2_5", "SoilGrids 0-30 cm pH (H2O)", "pH (unitless)"),
            "soilgrids_soc": (
                "soil_organic_carbon",
                "SoilGrids 0-30 cm SOC (hg/m3)",
                "hg/m3",
            ),
        }
        property_name, label, unit = property_map[metric_key]
        frame = soilgrids_scope(data, None, property_name).set_index("field_slug")
        values = {}
        display = {}
        missing = []
        for slug in all_fields:
            if slug not in frame.index or pd.isna(frame.loc[slug, "weighted_mean_0_30cm"]):
                missing.append(slug)
                continue
            value = float(frame.loc[slug, "weighted_mean_0_30cm"])
            values[slug] = value
            display[slug] = f"{value:,.2f} {unit}"
        return MapMetric(
            key=metric_key,
            label=label,
            unit=unit,
            values=values,
            display=display,
            missing_fields=missing,
            period_note="Static SoilGrids 250 m fixed-thickness-weighted 0-30 cm mean; no year dimension",
        )

    raise InputValidationError(f"Unknown map metric: {metric_key}")


def map_metric_options() -> list[str]:
    return [
        "crop",
        "size",
        "ndvi_sentinel",
        "ndvi_landsat",
        "ssurgo_ph",
        "ssurgo_om",
        "ssurgo_awc",
        "ssurgo_clay",
        "soilgrids_clay",
        "soilgrids_ph",
        "soilgrids_soc",
    ]


def data_quality_summary(data: DashboardData) -> dict[str, Any]:
    validation = data.analytics_manifest.get("validation", {})
    coverage = data.analytics_manifest.get("coverage", {})
    return {
        "validation_status": validation.get("status"),
        "check_count": validation.get("check_count"),
        "failed_count": validation.get("failed_count"),
        "validated_at_utc": validation.get("validated_at_utc"),
        "field_count": coverage.get("field_count"),
        "field_year_count": coverage.get("field_year_count"),
        "weather_event_day_rows": coverage.get("weather_event_day_rows"),
        "ndvi_observation_rows": coverage.get("ndvi_observation_rows_preserved"),
        "missing_data_notice_rows": coverage.get("missing_data_notice_rows"),
        "ndvi_sensors_separate": coverage.get("ndvi_sensors_separate"),
        "soil_static_only": coverage.get("soil_static_only"),
        "preservation_preserved": data.analytics_manifest.get("preservation", {}).get("preserved"),
        "data_version": data.data_version,
        "sentinel2_correction_status": (
            (data.sentinel2_correction or {}).get("status")
            if isinstance(data.sentinel2_correction, dict)
            else None
        ),
    }
