"""Read-only loader and integrity checks for validated Phase 3 integrated tables."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from .analytics_config import AnalyticsConfig
from .config import natural_sort_key
from .dependencies import InputValidationError, sha256_file
from .provenance import file_record, relative_to_runtime

EXPECTED_INTEGRATED_FILES: dict[str, str] = {
    "field_master_csv": "field_master.csv",
    "field_year_master_csv": "field_year_master.csv",
    "daily_weather_csv": "daily_weather.csv",
    "ndvi_observations_csv": "ndvi_observations.csv",
    "soil_properties_csv": "soil_properties.csv",
    "soil_ssurgo_summary_csv": "soil_ssurgo_summary.csv",
    "coverage_by_field_year_csv": "data_coverage_by_field_year.csv",
}

REQUIRED_COLUMNS: dict[str, set[str]] = {
    "field_master_csv": {
        "grower_slug",
        "farm_slug",
        "field_slug",
        "field_registry_id",
        "geometry_area_ha",
        "geometry_area_acres",
    },
    "field_year_master_csv": {
        "field_slug",
        "year",
        "crop_name",
        "crop_dominant_pct",
        "crop_unclassified_pct",
        "precip_total_mm",
        "mean_temp_c",
        "gdd_total_c_day",
        "heavy_precip_days",
        "hot_days_ge_30c",
        "extreme_heat_days_ge_35c",
        "frost_days_le_0c",
        "sentinel_peak_ndvi",
        "landsat_peak_ndvi",
        "has_explicit_gap",
        "explicit_gap_notes",
        "soil_is_static",
        "annual_soil_values_included",
    },
    "daily_weather_csv": {
        "field_slug",
        "year",
        "date",
        "in_growing_season",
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
    },
    "ndvi_observations_csv": {
        "field_slug",
        "year",
        "sensor",
        "scene_date",
        "scene_id",
        "in_growing_season",
        "quality_flag",
        "mean_ndvi",
        "valid_pixels",
        "field_pixels",
        "valid_fraction",
        "ndvi_delta",
        "change_type",
        "is_peak",
    },
    "soil_properties_csv": {
        "soil_record_id",
        "field_slug",
        "soil_source",
        "aggregation_level",
        "property",
        "property_label",
        "depth_basis",
        "depth_label",
        "depth_top_cm",
        "depth_bottom_cm",
        "unit",
        "value",
        "coverage_type",
        "coverage_value",
        "coverage_unit",
        "map_unit_area_fraction",
        "comppct_r",
        "drainagecl",
        "mukey",
        "compname",
        "n_pixels",
        "nodata_ratio",
        "scale_factor",
        "source_band",
    },
    "soil_ssurgo_summary_csv": {
        "field_slug",
        "n_mukeys",
        "n_components",
        "n_horizons",
        "avg_om_pct",
        "avg_ph",
        "total_aws_inches",
        "avg_cec",
        "avg_clay_pct",
        "avg_sand_pct",
        "dominant_soil",
        "drainage_class",
    },
    "coverage_by_field_year_csv": {
        "field_slug",
        "year",
        "has_explicit_gap",
        "explicit_gap_notes",
    },
}


@dataclass(frozen=True)
class IntegratedInputs:
    config: AnalyticsConfig
    field_master: pd.DataFrame
    field_year_master: pd.DataFrame
    daily_weather: pd.DataFrame
    ndvi_observations: pd.DataFrame
    soil_properties: pd.DataFrame
    soil_ssurgo_summary: pd.DataFrame
    coverage_by_field_year: pd.DataFrame
    phase3_manifest: dict[str, Any]
    phase3_validation_report: dict[str, Any] | None
    input_records: dict[str, Any]
    input_dir: Path


def _load_json(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise InputValidationError(f"{label} not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputValidationError(f"Invalid JSON in {label}: {path}") from exc


def load_integrated_inputs(config: AnalyticsConfig) -> IntegratedInputs:
    """Load Phase 3 integrated tables and verify they match the Phase 3 manifest.

    Raises InputValidationError if any required file is missing, its SHA-256 or
    byte size differs from the Phase 3 manifest, or scope/keys are inconsistent.
    """
    manifest = _load_json(
        config.integrated_manifest_path, "Phase 3 integrated manifest"
    )
    scope = manifest.get("scope", {})
    expected_fields = sorted(config.expected_field_ids, key=natural_sort_key)
    if scope.get("grower_slug") != config.grower_slug:
        raise InputValidationError("Phase 3 manifest grower_slug does not match config")
    if scope.get("farm_slug") != config.farm_slug:
        raise InputValidationError("Phase 3 manifest farm_slug does not match config")
    if scope.get("years") != list(config.years):
        raise InputValidationError("Phase 3 manifest years do not match config")
    if scope.get("fields") != expected_fields:
        raise InputValidationError("Phase 3 manifest fields do not match config")
    if int(scope.get("field_count", -1)) != len(expected_fields):
        raise InputValidationError("Phase 3 manifest field_count does not match config")
    if int(scope.get("field_year_count", -1)) != config.expected_field_year_count:
        raise InputValidationError(
            "Phase 3 manifest field_year_count does not match config"
        )

    outputs = manifest.get("outputs", {})
    records: dict[str, Any] = {
        "phase3_manifest": file_record(
            config.integrated_manifest_path, config.runtime_base
        )
    }
    for key, filename in EXPECTED_INTEGRATED_FILES.items():
        record = outputs.get(key)
        if not record:
            raise InputValidationError(
                f"Phase 3 manifest missing output record for {key}"
            )
        relative_path = str(record.get("relative_path", ""))
        if relative_path.split("/")[-1] != filename:
            raise InputValidationError(
                f"Phase 3 manifest output {key} has unexpected filename: {relative_path}"
            )
        path = config.integrated_dir / filename
        if not path.is_file():
            raise InputValidationError(f"Phase 3 integrated table not found: {path}")
        current_sha = sha256_file(path)
        if current_sha != record.get("sha256"):
            raise InputValidationError(
                f"Phase 3 integrated table changed since validation: {filename}"
            )
        if int(path.stat().st_size) != int(record.get("bytes", -1)):
            raise InputValidationError(
                f"Phase 3 integrated table byte size changed: {filename}"
            )
        current_record = file_record(path, config.runtime_base)
        current_record.update(
            {
                "rows": int(record.get("rows", -1)),
                "primary_key": record.get("primary_key"),
                "columns": record.get("columns"),
            }
        )
        records[key] = current_record

    validation_report_path = config.integrated_dir / "validation_report.json"
    phase3_validation_report = (
        _load_json(validation_report_path, "Phase 3 validation report")
        if validation_report_path.is_file()
        else None
    )
    if phase3_validation_report is not None:
        records["phase3_validation_report"] = file_record(
            validation_report_path, config.runtime_base
        )

    frames: dict[str, pd.DataFrame] = {}
    expected_rows = {
        "field_master_csv": len(expected_fields),
        "field_year_master_csv": config.expected_field_year_count,
        "soil_ssurgo_summary_csv": len(expected_fields),
        "coverage_by_field_year_csv": config.expected_field_year_count,
    }
    for key, filename in EXPECTED_INTEGRATED_FILES.items():
        path = config.integrated_dir / filename
        frame = pd.read_csv(path)
        missing_columns = REQUIRED_COLUMNS[key] - set(frame.columns)
        if missing_columns:
            raise InputValidationError(
                f"Phase 3 table {filename} missing required columns: {sorted(missing_columns)}"
            )
        manifest_rows = outputs[key].get("rows")
        if manifest_rows is not None and int(manifest_rows) != len(frame):
            raise InputValidationError(
                f"Phase 3 table {filename} row count {len(frame)} does not match manifest {manifest_rows}"
            )
        if key in expected_rows and len(frame) != expected_rows[key]:
            raise InputValidationError(
                f"Phase 3 table {filename} row count {len(frame)} != expected {expected_rows[key]}"
            )
        frames[key] = frame

    field_slugs = set(frames["field_master_csv"]["field_slug"].astype(str))
    if field_slugs != set(expected_fields):
        raise InputValidationError("Phase 3 field_master fields do not match config")
    field_year_keys = set(
        zip(
            frames["field_year_master_csv"]["field_slug"].astype(str),
            frames["field_year_master_csv"]["year"].astype(int),
        )
    )
    expected_keys = {(field, int(year)) for field in expected_fields for year in config.years}
    if field_year_keys != expected_keys:
        raise InputValidationError("Phase 3 field_year_master keys do not match scope")
    if frames["field_year_master_csv"].duplicated(
        subset=["field_slug", "year"]
    ).any():
        raise InputValidationError("Phase 3 field_year_master has duplicate keys")

    # Record relative path for manifest provenance.
    records["phase3_manifest"]["relative_path"] = relative_to_runtime(
        config.integrated_manifest_path, config.runtime_base
    )

    return IntegratedInputs(
        config=config,
        field_master=frames["field_master_csv"],
        field_year_master=frames["field_year_master_csv"],
        daily_weather=frames["daily_weather_csv"],
        ndvi_observations=frames["ndvi_observations_csv"],
        soil_properties=frames["soil_properties_csv"],
        soil_ssurgo_summary=frames["soil_ssurgo_summary_csv"],
        coverage_by_field_year=frames["coverage_by_field_year_csv"],
        phase3_manifest=manifest,
        phase3_validation_report=phase3_validation_report,
        input_records=records,
        input_dir=config.integrated_dir,
    )
