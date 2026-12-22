"""Validation of the Phase 4 analytical metrics and soil intelligence layer."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .analytics_build import (
    JSON_OUTPUT_FILES,
    OUTPUT_SPECS,
    build_analytics_dataset,
)
from .analytics_config import AnalyticsConfig
from .analytics_inputs import EXPECTED_INTEGRATED_FILES
from .analytics_math import (
    acreage_weighted_average,
    as_bool_series,
    field_count_average,
    linear_trend,
    percent_departure,
    valid_pair_count,
)
from .analytics_soil import (
    SOILGRIDS_DEPTH_WEIGHTS,
    SOILGRIDS_SOURCE,
    SSURGO_SOURCE,
    SSURGO_UNWEIGHTED_METHOD,
    SSURGO_WEIGHTED_METHOD,
)
from .analytics_weather import WEATHER_METRIC_SPECS
from .config import natural_sort_key
from .dependencies import sha256_file
from .preservation import compare_runtime_to_baseline
from .provenance import to_json_safe, utc_now_iso, write_json

REQUIRED_MANIFEST_SECTIONS = [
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

FORBIDDEN_INSIGHT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("yield prediction/estimate", re.compile(r"\b(?:will|expected|predicted|forecast)\s+yield\b|\byield\s+(?:prediction|estimate|forecast)\b", re.I)),
    ("recommendation", re.compile(r"\b(?:we\s+)?recommend\b|\bshould\s+(?:apply|plant|fertilize|irrigate|treat|use)\b", re.I)),
    ("fertilizer recommendation", re.compile(r"\bfertiliz(?:er|ation)\s+(?:rate|recommendation|advice|plan)\b", re.I)),
    ("causal claim", re.compile(r"\bcauses?\b|\bcaused\s+by\b|\bdue\s+to\s+(?:weather|rain|temperature|ndvi|soil)\b", re.I)),
    ("agronomic risk classification", re.compile(r"\brisk\s+(?:level|class|classification|rating|score)\b|\bhigh[- ]risk\b|\blow[- ]risk\b", re.I)),
    ("soil health score", re.compile(r"\bsoil[- ]health\s+(?:score|index|rating)\b|\bhealth\s+score\b", re.I)),
]

EXPLICIT_NEGATION_MARKERS = (
    "no yield",
    "no fertilizer",
    "no causal",
    "no agronomic risk",
    "not an agronomic risk",
    "not a score",
    "no composite",
    "descriptive only",
)


def _add(
    checks: list[dict[str, Any]],
    check_id: str,
    description: str,
    passed: bool,
    details: dict[str, Any] | None = None,
) -> None:
    checks.append(
        {
            "id": check_id,
            "description": description,
            "passed": bool(passed),
            "details": to_json_safe(details or {}),
        }
    )


def _load_outputs(target_dir: Path) -> tuple[dict[str, Any], dict[str, Path]]:
    frames: dict[str, Any] = {}
    paths: dict[str, Path] = {}
    for key, (filename, _pk, _desc) in OUTPUT_SPECS.items():
        path = target_dir / filename
        paths[key] = path
        frames[key] = pd.read_csv(path) if path.is_file() else None
    for key, filename in JSON_OUTPUT_FILES.items():
        path = target_dir / filename
        paths[key] = path
        frames[key] = (
            json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
        )
    paths["manifest"] = target_dir / "analytics_manifest.json"
    frames["manifest"] = (
        json.loads(paths["manifest"].read_text(encoding="utf-8"))
        if paths["manifest"].is_file()
        else None
    )
    return frames, paths


def _validate_files_and_manifest(
    config: AnalyticsConfig,
    frames: dict[str, Any],
    paths: dict[str, Path],
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    correction_enabled = bool(config.base.sentinel2_correction_enabled)
    for key in list(OUTPUT_SPECS) + list(JSON_OUTPUT_FILES):
        path = paths[key]
        if not path.is_file():
            errors.append(f"missing output: {path.name}")
        elif path.stat().st_size == 0:
            errors.append(f"empty output: {path.name}")
    if frames.get("manifest") is None:
        errors.append("missing analytics manifest")
    manifest = frames.get("manifest") or {}
    outputs = manifest.get("outputs", {})
    for key in list(OUTPUT_SPECS) + list(JSON_OUTPUT_FILES):
        record = outputs.get(key)
        if not record:
            errors.append(f"manifest missing output record: {key}")
            continue
        path = paths[key]
        if not path.is_file():
            continue
        if sha256_file(path) != record.get("sha256"):
            errors.append(f"manifest sha256 mismatch: {key}")
        if int(path.stat().st_size) != int(record.get("bytes", -1)):
            errors.append(f"manifest byte size mismatch: {key}")
        if "rows" in record and frames.get(key) is not None:
            actual_rows = (
                len(frames[key]["items"])
                if key == "insights_json"
                else (
                    len(frames[key])
                    if isinstance(frames[key], pd.DataFrame)
                    else None
                )
            )
            if actual_rows is not None and int(actual_rows) != int(record["rows"]):
                errors.append(f"manifest row count mismatch: {key}")
    missing_sections = [key for key in REQUIRED_MANIFEST_SECTIONS if key not in manifest]
    if missing_sections:
        errors.append(f"manifest missing sections: {missing_sections}")
    scope = manifest.get("scope", {})
    expected_fields = sorted(config.expected_field_ids, key=natural_sort_key)
    if scope.get("grower_slug") != config.grower_slug:
        errors.append("manifest grower_slug mismatch")
    if scope.get("farm_slug") != config.farm_slug:
        errors.append("manifest farm_slug mismatch")
    if scope.get("years") != list(config.years):
        errors.append("manifest years mismatch")
    if scope.get("fields") != expected_fields:
        errors.append("manifest fields mismatch")
    if int(scope.get("field_count", -1)) != len(expected_fields):
        errors.append("manifest field_count mismatch")
    if int(scope.get("field_year_count", -1)) != config.expected_field_year_count:
        errors.append("manifest field_year_count mismatch")
    try:
        expected_analytics_relative = paths["manifest"].parent.resolve().relative_to(
            config.runtime_base.resolve()
        ).as_posix()
        if scope.get("output_dir") != expected_analytics_relative:
            errors.append(
                f"manifest output_dir {scope.get('output_dir')} != {expected_analytics_relative}"
            )
    except ValueError:
        pass
    if correction_enabled:
        if str(manifest.get("schema_version")) != "2.0":
            errors.append(
                f"Phase 6 analytics manifest schema_version {manifest.get('schema_version')!r} != '2.0'"
            )
        if not isinstance(manifest.get("sentinel2_correction"), dict):
            errors.append("Phase 6 analytics manifest missing sentinel2_correction provenance")
    _add(
        checks,
        "analytics_files_and_manifest",
        "All Phase 4 analytical CSV/JSON outputs and the manifest exist, are non-empty, and match recorded SHA-256, byte size, row count, and scope",
        not errors,
        {
            "errors": errors,
            "output_count": len(OUTPUT_SPECS) + len(JSON_OUTPUT_FILES),
            "schema_version": manifest.get("schema_version"),
            "sentinel2_correction_enabled": correction_enabled,
        },
    )


def _validate_phase3_inputs_unchanged(
    config: AnalyticsConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    manifest = frames.get("manifest") or {}
    source_inputs = manifest.get("source_inputs", {})
    phase3_manifest_path = config.integrated_manifest_path
    phase3_manifest = json.loads(phase3_manifest_path.read_text(encoding="utf-8"))
    if sha256_file(phase3_manifest_path) != source_inputs.get("phase3_manifest", {}).get(
        "sha256"
    ):
        errors.append("Phase 3 manifest hash differs from Phase 4 recorded source input")
    for key, filename in EXPECTED_INTEGRATED_FILES.items():
        record = phase3_manifest.get("outputs", {}).get(key, {})
        path = config.integrated_dir / filename
        if not path.is_file():
            errors.append(f"Phase 3 integrated file missing: {filename}")
            continue
        if sha256_file(path) != record.get("sha256"):
            errors.append(f"Phase 3 integrated file changed: {filename}")
        recorded = source_inputs.get(key, {})
        if recorded.get("sha256") != record.get("sha256"):
            errors.append(f"Phase 4 source_inputs hash mismatch for {key}")
    if not phase3_manifest.get("validation", {}).get("status") == "passed":
        errors.append("Phase 3 validation status is not passed")
    _add(
        checks,
        "phase3_integrated_inputs_unchanged",
        "Phase 3 integrated tables and manifest remain byte-identical to their validated hashes",
        not errors,
        {"errors": errors},
    )


def _validate_overview_and_crop(
    config: AnalyticsConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    field_overview = frames["field_overview_csv"]
    rotation_history = frames["field_crop_rotation_history_csv"]
    year_rotation = frames["field_year_crop_rotation_csv"]
    annual_dist = frames["annual_crop_distribution_csv"]
    composition = frames["crop_composition_summary_csv"]
    expected_fields = sorted(config.expected_field_ids, key=natural_sort_key)
    years = list(config.years)
    if len(field_overview) != len(expected_fields):
        errors.append(f"field_overview rows {len(field_overview)}")
    if sorted(field_overview["field_slug"].astype(str).tolist(), key=natural_sort_key) != expected_fields:
        errors.append("field_overview field set mismatch")
    if len(rotation_history) != len(expected_fields):
        errors.append(f"rotation_history rows {len(rotation_history)}")
    if len(year_rotation) != len(expected_fields) * len(years):
        errors.append(f"field_year_crop_rotation rows {len(year_rotation)}")
    if len(annual_dist) != len(years) * 2:
        errors.append(f"annual_crop_distribution rows {len(annual_dist)}")
    if len(composition) != 2:
        errors.append(f"crop_composition_summary rows {len(composition)}")
    # Field-year keys and crop labels.
    p3_fym = pd.read_csv(config.integrated_dir / "field_year_master.csv")
    merged = year_rotation.merge(
        p3_fym[["field_slug", "year", "crop_name", "crop_dominant_pct"]],
        on=["field_slug", "year"],
        suffixes=("_analysis", "_phase3"),
        how="outer",
        indicator=True,
    )
    if not (merged["_merge"] == "both").all():
        errors.append("field_year_crop_rotation keys differ from Phase 3 field_year_master")
    mismatched_crop = int(
        (merged["crop_name_analysis"].astype(str) != merged["crop_name_phase3"].astype(str)).sum()
    )
    if mismatched_crop:
        errors.append(f"crop_name mismatches: {mismatched_crop}")
    if year_rotation.duplicated(["field_slug", "year"]).any():
        errors.append("duplicate field_year_crop_rotation keys")
    transitions = year_rotation[year_rotation["transition_type"] != "first_observed_year"]
    if len(transitions) != len(expected_fields) * (len(years) - 1):
        errors.append(f"unexpected transition count {len(transitions)}")
    # Check first observed year and transition flags.
    for field_slug, group in year_rotation.groupby("field_slug"):
        group = group.sort_values("year")
        if str(group.iloc[0]["transition_type"]) != "first_observed_year":
            errors.append(f"{field_slug} first transition not first_observed_year")
        first_changed = group.iloc[0]["crop_changed_from_previous"]
        if not pd.isna(first_changed) and bool(first_changed):
            errors.append(f"{field_slug} first row crop_changed should be blank/false")
        for idx in range(1, len(group)):
            prev_crop = str(group.iloc[idx - 1]["crop_name"])
            curr_crop = str(group.iloc[idx]["crop_name"])
            expected_changed = prev_crop != curr_crop
            if bool(group.iloc[idx]["crop_changed_from_previous"]) != expected_changed:
                errors.append(f"{field_slug} {group.iloc[idx]['year']} changed flag mismatch")
            if str(group.iloc[idx]["transition_type"]) != f"{prev_crop}->{curr_crop}":
                errors.append(f"{field_slug} {group.iloc[idx]['year']} transition type mismatch")
    # Rotation history crop_<year> matches.
    for row in rotation_history.itertuples(index=False):
        field_rows = p3_fym[p3_fym["field_slug"].astype(str) == str(row.field_slug)]
        for year in years:
            actual = str(field_rows[field_rows["year"] == year]["crop_name"].iloc[0])
            if str(getattr(row, f"crop_{year}")) != actual:
                errors.append(f"{row.field_slug} crop_{year} mismatch")
    # Annual crop distribution sums.
    for year, group in annual_dist.groupby("year"):
        if int(group["field_count"].sum()) != len(expected_fields):
            errors.append(f"{year} annual crop field_count sum != {len(expected_fields)}")
        share_sum = float(group["area_share_pct"].sum())
        if abs(share_sum - 100.0) > 0.05:
            errors.append(f"{year} area share sum {share_sum}")
        count_share = float(group["field_count_share_pct"].sum())
        if abs(count_share - 100.0) > 0.05:
            errors.append(f"{year} field-count share sum {count_share}")
        total_area = float(group["geometry_area_ha"].sum())
        if abs(total_area - float(group["total_area_ha_in_year"].iloc[0])) > 1e-3:
            errors.append(f"{year} total area mismatch")
    # Composition sums.
    if int(composition["field_year_count"].sum()) != len(expected_fields) * len(years):
        errors.append("composition field_year_count sum mismatch")
    if abs(float(composition["field_year_share_pct"].sum()) - 100.0) > 0.05:
        errors.append("composition field-year share sum mismatch")
    if abs(float(composition["area_share_pct"].sum()) - 100.0) > 0.05:
        errors.append("composition area share sum mismatch")
    # Field overview totals match field_master geometry.
    p3_master = pd.read_csv(config.integrated_dir / "field_master.csv")
    expected_acres = float(p3_master["geometry_area_acres"].sum())
    actual_acres = float(field_overview["geometry_area_acres"].sum())
    if abs(expected_acres - actual_acres) > 1e-3:
        errors.append(f"field_overview total acres {actual_acres} != {expected_acres}")
    _add(
        checks,
        "overview_and_crop_rotation_metrics",
        "Field overview, crop composition, annual distribution, and rotation history match Phase 3 crop labels and area totals",
        not errors,
        {
            "errors": errors,
            "field_count": int(len(field_overview)),
            "total_area_acres": round(actual_acres, 4),
            "crop_composition": composition.to_dict("records"),
        },
    )


def _validate_weather(
    config: AnalyticsConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    metrics = frames["weather_field_year_metrics_csv"]
    comparisons = frames["weather_historical_comparisons_csv"]
    event_days = frames["weather_event_days_csv"]
    farm_year = frames["weather_farm_year_summary_csv"]
    period = frames["weather_farm_period_summary_csv"]
    p3_fym = pd.read_csv(config.integrated_dir / "field_year_master.csv")
    daily = pd.read_csv(config.integrated_dir / "daily_weather.csv")
    if len(metrics) != 50:
        errors.append(f"weather metrics rows {len(metrics)}")
    if len(comparisons) != 50 * len(WEATHER_METRIC_SPECS):
        errors.append(f"weather comparisons rows {len(comparisons)}")
    if len(farm_year) != len(config.years):
        errors.append(f"weather farm year rows {len(farm_year)}")
    if len(period) != 1:
        errors.append(f"weather period rows {len(period)}")
    shared_columns = [
        "precip_total_mm",
        "mean_temp_c",
        "gdd_total_c_day",
        "heavy_precip_days",
        "hot_days_ge_30c",
        "extreme_heat_days_ge_35c",
        "frost_days_le_0c",
        "max_daily_precip_mm",
        "hottest_day_max_c",
        "min_temp_c",
        "season_days",
    ]
    merge_columns = [
        column
        for column in shared_columns
        if column in metrics.columns and column in p3_fym.columns
    ]
    merged = metrics[["field_slug", "year"] + merge_columns].merge(
        p3_fym[["field_slug", "year"] + merge_columns],
        on=["field_slug", "year"],
        suffixes=("_analysis", "_phase3"),
        how="outer",
        indicator=True,
    )
    if not (merged["_merge"] == "both").all():
        errors.append("weather metrics keys differ from Phase 3 field_year_master")
    for column in shared_columns:
        if column not in metrics.columns or column not in p3_fym.columns:
            errors.append(f"missing weather comparison column {column}")
            continue
        diff = (
            pd.to_numeric(merged[f"{column}_analysis"], errors="coerce")
            - pd.to_numeric(merged[f"{column}_phase3"], errors="coerce")
        ).abs().max()
        if pd.notna(diff) and float(diff) > 1e-4:
            errors.append(f"weather {column} differs from Phase 3 by {float(diff)}")
    # Recompute seasonal metrics from daily weather independently.
    daily = daily.copy()
    daily["in_growing_season"] = as_bool_series(daily["in_growing_season"])
    season = daily[daily["in_growing_season"]].copy()
    season["year"] = pd.to_numeric(season["year"]).astype(int)
    for row in metrics.itertuples(index=False):
        group = season[
            (season["field_slug"].astype(str) == str(row.field_slug))
            & (season["year"] == int(row.year))
        ]
        checks_values = {
            "precip_total_mm": float(group["PRECTOTCORR"].sum()),
            "mean_temp_c": float(group["T2M"].mean()),
            "gdd_total_c_day": float(group["gdd_c_day"].sum()),
            "heavy_precip_days": int(group["heavy_precipitation"].astype(bool).sum()),
            "hot_days_ge_30c": int(group["hot_day"].astype(bool).sum()),
            "extreme_heat_days_ge_35c": int(group["extreme_heat"].astype(bool).sum()),
            "frost_days_le_0c": int(group["frost"].astype(bool).sum()),
        }
        for column, expected in checks_values.items():
            actual = float(getattr(row, column))
            if abs(actual - expected) > 1e-4:
                errors.append(
                    f"{row.field_slug} {row.year} {column} {actual} != recomputed {expected}"
                )
                break
    # Event days counts and threshold satisfaction.
    event_counts = event_days.groupby(["field_slug", "year", "event_type"]).size().unstack(
        fill_value=0
    )
    flag_map = {
        "heavy_precipitation": "heavy_precip_days",
        "hot_day": "hot_days_ge_30c",
        "extreme_heat": "extreme_heat_days_ge_35c",
        "frost": "frost_days_le_0c",
    }
    for row in metrics.itertuples(index=False):
        key = (str(row.field_slug), int(row.year))
        for event_type, metric_column in flag_map.items():
            expected_count = int(getattr(row, metric_column))
            actual_count = (
                int(event_counts.loc[key, event_type])
                if key in event_counts.index and event_type in event_counts.columns
                else 0
            )
            if actual_count != expected_count:
                errors.append(
                    f"{row.field_slug} {row.year} event {event_type} count {actual_count} != {expected_count}"
                )
    threshold_rules = {
        "heavy_precipitation": (">=", 25.0),
        "hot_day": (">=", 30.0),
        "extreme_heat": (">=", 35.0),
        "frost": ("<=", 0.0),
    }
    for row in event_days.itertuples(index=False):
        operator, threshold = threshold_rules[str(row.event_type)]
        observed = float(row.observed_value)
        if operator == ">=" and observed < threshold:
            errors.append(f"event day below threshold: {row.event_type} {observed}")
            break
        if operator == "<=" and observed > threshold:
            errors.append(f"event day above threshold: {row.event_type} {observed}")
            break
    if not bool(event_days["in_growing_season"].all()):
        errors.append("event days include non-growing-season rows")
    # Historical comparisons recomputation.
    for metric, _label, _unit in WEATHER_METRIC_SPECS:
        subset = comparisons[comparisons["metric"] == metric]
        if len(subset) != 50:
            errors.append(f"comparison metric {metric} rows {len(subset)}")
            continue
        field_means = metrics.groupby("field_slug")[metric].mean()
        for row in subset.itertuples(index=False):
            expected_field_mean = float(field_means.loc[str(row.field_slug)])
            if abs(float(row.field_5yr_mean) - expected_field_mean) > 1e-3:
                errors.append(f"comparison field mean mismatch {row.field_slug} {row.year} {metric}")
                break
            field_metric = metrics[
                metrics["field_slug"].astype(str) == str(row.field_slug)
            ].copy()
            field_metric["_rank"] = field_metric[metric].rank(
                method="min", ascending=False
            )
            expected_rank = int(
                field_metric[field_metric["year"] == int(row.year)]["_rank"].iloc[0]
            )
            if not pd.isna(row.rank_in_field_5yr_1_highest) and int(row.rank_in_field_5yr_1_highest) != expected_rank:
                errors.append(f"comparison rank mismatch {row.field_slug} {row.year} {metric}")
                break
        # Farm year means.
        for year, group in metrics.groupby("year"):
            expected_field = field_count_average(group[metric])
            expected_acreage = acreage_weighted_average(
                group[metric], group["geometry_area_acres"]
            )
            farm_row = farm_year[farm_year["year"] == int(year)].iloc[0]
            if abs(float(farm_row[f"{metric}_field_count_mean"]) - expected_field) > 1e-3:
                errors.append(f"farm field-count mean mismatch {year} {metric}")
            if abs(float(farm_row[f"{metric}_acreage_weighted_mean"]) - expected_acreage) > 1e-3:
                errors.append(f"farm acreage mean mismatch {year} {metric}")
    # Period summary pooled and mean-of-annual means.
    p = period.iloc[0]
    if int(p["field_count"]) != 10 or int(p["field_years"]) != 50:
        errors.append("period summary field/year counts mismatch")
    for metric, _label, _unit in WEATHER_METRIC_SPECS:
        pooled_field = field_count_average(metrics[metric])
        pooled_acreage = acreage_weighted_average(
            metrics[metric], metrics["geometry_area_acres"]
        )
        if abs(float(p[f"{metric}_pooled_field_year_mean"]) - pooled_field) > 1e-3:
            errors.append(f"period pooled field mean mismatch {metric}")
        if abs(float(p[f"{metric}_pooled_acreage_weighted_mean"]) - pooled_acreage) > 1e-3:
            errors.append(f"period pooled acreage mean mismatch {metric}")
        mean_annual_field = float(farm_year[f"{metric}_field_count_mean"].mean())
        mean_annual_acreage = float(farm_year[f"{metric}_acreage_weighted_mean"].mean())
        if abs(float(p[f"{metric}_mean_of_annual_field_count_means"]) - mean_annual_field) > 1e-3:
            errors.append(f"period annual field mean mismatch {metric}")
        if abs(float(p[f"{metric}_mean_of_annual_acreage_weighted_means"]) - mean_annual_acreage) > 1e-3:
            errors.append(f"period annual acreage mean mismatch {metric}")
        if not any("field_count_mean" in column for column in period.columns) or not any(
            "acreage_weighted" in column for column in period.columns
        ):
            errors.append("average definitions not both present")
    _add(
        checks,
        "weather_climate_metrics_and_comparisons",
        "Weather metrics match Phase 3 daily calculations, event-day thresholds and counts are exact, and field-count vs acreage-weighted averages are transparently computed",
        not errors,
        {
            "errors": errors,
            "field_year_rows": int(len(metrics)),
            "event_day_rows": int(len(event_days)),
            "comparison_rows": int(len(comparisons)),
        },
    )


def _validate_ndvi(
    config: AnalyticsConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    sensor_summary = frames["ndvi_field_year_sensor_summary_csv"]
    changes = frames["ndvi_consecutive_changes_csv"]
    field_sensor = frames["ndvi_field_sensor_summary_csv"]
    farm_year_sensor = frames["ndvi_farm_year_sensor_summary_csv"]
    comparisons = frames["ndvi_historical_comparisons_csv"]
    observations = pd.read_csv(config.integrated_dir / "ndvi_observations.csv")
    p3_fym = pd.read_csv(config.integrated_dir / "field_year_master.csv")
    if len(sensor_summary) != 100:
        errors.append(f"ndvi field-year-sensor rows {len(sensor_summary)}")
    if set(sensor_summary["sensor"].astype(str)) != {"sentinel", "landsat"}:
        errors.append("sensor set is not exactly sentinel and landsat")
    if len(field_sensor) != 20:
        errors.append(f"ndvi field-sensor rows {len(field_sensor)}")
    if len(farm_year_sensor) != 10:
        errors.append(f"ndvi farm-year-sensor rows {len(farm_year_sensor)}")
    if len(changes) != len(observations):
        errors.append(f"ndvi consecutive change rows {len(changes)} != observations {len(observations)}")
    if len(comparisons) != 100:
        errors.append(f"ndvi comparison rows {len(comparisons)}")
    if sensor_summary.duplicated(["field_slug", "year", "sensor"]).any():
        errors.append("duplicate ndvi field-year-sensor keys")
    # Sensor separation: no combined rows or combined columns.
    combined_tokens = {"combined", "both", "all", "composite", "merged"}
    if any(str(value).lower() in combined_tokens for value in sensor_summary["sensor"].unique()):
        errors.append("combined sensor row found")
    if any("combined" in str(column).lower() for column in sensor_summary.columns):
        errors.append("combined sensor column found")
    # Compare peak with Phase 3 field_year_master.
    merged = sensor_summary.merge(
        p3_fym, on=["field_slug", "year"], suffixes=("_analysis", "_phase3"), how="outer"
    )
    if len(merged) != 100:
        errors.append("ndvi sensor summary keys do not align with Phase 3 field-years")
    for sensor in ["sentinel", "landsat"]:
        subset = merged[merged["sensor"] == sensor]
        p3_col = f"{sensor}_peak_ndvi"
        a = pd.to_numeric(subset["peak_ndvi"], errors="coerce")
        b = pd.to_numeric(subset[p3_col], errors="coerce")
        if int((a.isna() & b.notna()).sum()) or int((a.notna() & b.isna()).sum()):
            errors.append(f"{sensor} peak missingness mismatch with Phase 3")
        both = a.notna() & b.notna()
        if both.any() and float((a[both] - b[both]).abs().max()) > 1e-5:
            errors.append(f"{sensor} peak values mismatch with Phase 3")
    # Verify ia-r8 landsat missing and not zero.
    r8_landsat = sensor_summary[
        (sensor_summary["field_slug"].astype(str) == "ia-r8")
        & (sensor_summary["sensor"] == "landsat")
    ]
    if len(r8_landsat) != len(config.years):
        errors.append("ia-r8 landsat rows count mismatch")
    if r8_landsat["peak_ndvi"].notna().any():
        errors.append("ia-r8 landsat peak_ndvi should be blank")
    if not (r8_landsat["data_status"] == "no_eligible_in_season_observations").all():
        errors.append("ia-r8 landsat data_status should be no_eligible_in_season_observations")
    # Recompute eligible counts, peaks, trends from observations.
    obs = observations.copy()
    obs["field_slug"] = obs["field_slug"].astype(str)
    obs["year"] = pd.to_numeric(obs["year"]).astype(int)
    obs["sensor"] = obs["sensor"].astype(str)
    obs["in_growing_season"] = as_bool_series(obs["in_growing_season"])
    obs["scene_date"] = pd.to_datetime(obs["scene_date"]).dt.strftime("%Y-%m-%d")
    obs["mean_ndvi"] = pd.to_numeric(obs["mean_ndvi"], errors="coerce")
    for row in sensor_summary.itertuples(index=False):
        group = obs[
            (obs["field_slug"] == str(row.field_slug))
            & (obs["year"] == int(row.year))
            & (obs["sensor"] == str(row.sensor))
        ].sort_values("scene_date")
        eligible = group[
            group["in_growing_season"] & (group["quality_flag"].astype(str) == "ok")
        ]
        if int(row.in_season_eligible_observation_count) != len(eligible):
            errors.append(f"{row.field_slug} {row.year} {row.sensor} eligible count mismatch")
        if len(eligible) == 0:
            if not pd.isna(row.peak_ndvi) or not pd.isna(row.ndvi_trend_per_30d):
                errors.append(f"{row.field_slug} {row.year} {row.sensor} missing peak/trend not blank")
        else:
            if abs(float(row.peak_ndvi) - float(eligible["mean_ndvi"].max())) > 1e-5:
                errors.append(f"{row.field_slug} {row.year} {row.sensor} peak mismatch")
            days = (
                pd.to_datetime(eligible["scene_date"])
                - pd.to_datetime(str(int(row.year)) + "-04-01")
            ).dt.days
            slope, _r2, count = linear_trend(days, eligible["mean_ndvi"])
            if not pd.isna(row.ndvi_trend_per_30d):
                if abs(float(row.ndvi_trend_per_30d) - slope) > 1e-4:
                    errors.append(f"{row.field_slug} {row.year} {row.sensor} trend mismatch")
            if int(row.ndvi_trend_n) != count:
                errors.append(f"{row.field_slug} {row.year} {row.sensor} trend n mismatch")
    # Consecutive change preservation and no interpolation.
    if changes.duplicated(["field_slug", "sensor", "scene_id"]).any():
        errors.append("duplicate ndvi consecutive change scene keys")
    non_eligible = changes[~changes["eligible_for_change_detection"].astype(bool)]
    if non_eligible["ndvi_delta"].notna().any():
        errors.append("non-eligible observations have non-blank ndvi_delta")
    if not (non_eligible["change_type"] == "not_eligible").all():
        errors.append("non-eligible change_type should be not_eligible")
    eligible_changes = changes[changes["eligible_for_change_detection"].astype(bool)]
    # Compare against Phase 3 observation flags where eligible.
    p3_obs = observations.copy()
    p3_obs["field_slug"] = p3_obs["field_slug"].astype(str)
    p3_obs["sensor"] = p3_obs["sensor"].astype(str)
    merged_changes = changes.merge(
        p3_obs[["field_slug", "sensor", "scene_id", "ndvi_delta", "change_type", "is_peak"]],
        on=["field_slug", "sensor", "scene_id"],
        suffixes=("_analysis", "_phase3"),
        how="left",
    )
    for row in merged_changes[
        merged_changes["eligible_for_change_detection"].astype(bool)
    ].itertuples(index=False):
        a = row.ndvi_delta_analysis
        b = row.ndvi_delta_phase3
        if pd.isna(a) and pd.isna(b):
            pass
        elif pd.isna(a) != pd.isna(b) or abs(float(a) - float(b)) > 1e-5:
            errors.append(f"ndvi delta mismatch {row.field_slug} {row.sensor} {row.scene_id}")
            break
        if str(row.change_type_analysis) != str(row.change_type_phase3):
            errors.append(f"ndvi change_type mismatch {row.field_slug} {row.sensor} {row.scene_id}")
            break
    # Field sensor summary coverage.
    for row in field_sensor.itertuples(index=False):
        group = sensor_summary[
            (sensor_summary["field_slug"] == row.field_slug)
            & (sensor_summary["sensor"] == row.sensor)
        ]
        if int(row.years_with_eligible_observations) != int((group["data_status"] == "observed").sum()):
            errors.append(f"field sensor valid years mismatch {row.field_slug} {row.sensor}")
    # Farm year sensor summary averages.
    for row in farm_year_sensor.itertuples(index=False):
        group = sensor_summary[
            (sensor_summary["year"] == int(row.year))
            & (sensor_summary["sensor"] == row.sensor)
        ]
        expected_field = field_count_average(group["peak_ndvi"])
        expected_acreage = acreage_weighted_average(
            group["peak_ndvi"], group["geometry_area_acres"]
        )
        if not pd.isna(expected_field):
            if abs(float(row.mean_peak_ndvi_field_count) - expected_field) > 1e-4:
                errors.append(f"farm sensor field mean mismatch {row.year} {row.sensor}")
            if abs(float(row.mean_peak_ndvi_acreage_weighted) - expected_acreage) > 1e-4:
                errors.append(f"farm sensor acreage mean mismatch {row.year} {row.sensor}")
        if int(row.valid_field_count) != valid_pair_count(group["peak_ndvi"]):
            errors.append(f"farm sensor valid count mismatch {row.year} {row.sensor}")
        if row.sensor == "landsat" and "ia-r8" not in str(row.missing_fields):
            errors.append(f"farm sensor missing fields should include ia-r8 {row.year}")
    # Historical comparison departures.
    for row in comparisons.itertuples(index=False):
        if pd.isna(row.peak_ndvi):
            if not pd.isna(row.peak_ndvi_departure_from_field_5yr_mean):
                errors.append(f"missing peak should have blank departure {row.field_slug} {row.year} {row.sensor}")
        else:
            expected_dep = float(row.peak_ndvi) - float(row.farm_year_peak_field_count_mean)
            if abs(float(row.peak_ndvi_departure_from_farm_year_field_count_mean) - expected_dep) > 1e-4:
                errors.append(f"ndvi comparison departure mismatch {row.field_slug} {row.year} {row.sensor}")
    _add(
        checks,
        "ndvi_metrics_sensor_separation_and_missingness",
        "NDVI metrics preserve Sentinel-2 and Landsat separation, match eligible in-season observations, retain all quality/coverage flags, and leave missing values blank without interpolation",
        not errors,
        {
            "errors": errors,
            "field_year_sensor_rows": int(len(sensor_summary)),
            "observation_rows_preserved": int(len(changes)),
            "missing_eligible_rows": int((sensor_summary["data_status"] != "observed").sum()),
        },
    )


def _validate_soil(
    config: AnalyticsConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    ssurgo_summary = frames["soil_ssurgo_field_property_summary_csv"]
    ssurgo_depth = frames["soil_ssurgo_depth_profile_csv"]
    map_units = frames["soil_ssurgo_map_unit_composition_csv"]
    drainage_field = frames["soil_ssurgo_drainage_summary_csv"]
    drainage_farm = frames["soil_ssurgo_drainage_farm_summary_csv"]
    soilgrids_depth = frames["soilgrids_depth_profile_csv"]
    soilgrids_0_30 = frames["soilgrids_0_30cm_summary_csv"]
    awc = frames["soil_awc_availability_csv"]
    soil_farm = frames["soil_farm_summary_csv"]
    soil_props = pd.read_csv(config.integrated_dir / "soil_properties.csv")
    p3_legacy = pd.read_csv(config.integrated_dir / "soil_ssurgo_summary.csv")
    field_master = pd.read_csv(config.integrated_dir / "field_master.csv")
    if len(ssurgo_summary) != 80:
        errors.append(f"ssurgo field-property rows {len(ssurgo_summary)}")
    if len(soilgrids_depth) != 270:
        errors.append(f"soilgrids depth rows {len(soilgrids_depth)}")
    if len(soilgrids_0_30) != 90:
        errors.append(f"soilgrids 0-30 rows {len(soilgrids_0_30)}")
    if len(awc) != 2:
        errors.append(f"awc availability rows {len(awc)}")
    # Static-only: no year columns in soil outputs.
    for name, frame in [
        ("ssurgo_field_property", ssurgo_summary),
        ("ssurgo_depth", ssurgo_depth),
        ("map_unit_composition", map_units),
        ("drainage_field", drainage_field),
        ("drainage_farm", drainage_farm),
        ("soilgrids_depth", soilgrids_depth),
        ("soilgrids_0_30", soilgrids_0_30),
        ("soil_farm", soil_farm),
    ]:
        if "year" in frame.columns:
            errors.append(f"{name} has a year column but soil must be static")
        if "annual_soil_values_included" in frame.columns and frame["annual_soil_values_included"].astype(bool).any():
            errors.append(f"{name} marks annual soil values included")
    # Source separation.
    if set(ssurgo_summary["soil_source"].astype(str)) != {SSURGO_SOURCE}:
        errors.append("ssurgo summary contains non-ssurgo source")
    if set(soilgrids_depth["soil_source"].astype(str)) != {SOILGRIDS_SOURCE}:
        errors.append("soilgrids depth contains non-soilgrids source")
    if set(soilgrids_0_30["soil_source"].astype(str)) != {SOILGRIDS_SOURCE}:
        errors.append("soilgrids 0-30 contains non-soilgrids source")
    # Recompute SSURGO weighted and unweighted means.
    props = soil_props.copy()
    props["value"] = pd.to_numeric(props["value"], errors="coerce")
    ssurgo_rows = props[props["soil_source"].astype(str) == SSURGO_SOURCE]
    for row in ssurgo_summary.itertuples(index=False):
        group = ssurgo_rows[
            (ssurgo_rows["field_slug"].astype(str) == str(row.field_slug))
            & (ssurgo_rows["property"].astype(str) == str(row.property))
        ].copy()
        if group.empty:
            errors.append(f"missing SSURGO source rows {row.field_slug} {row.property}")
            continue
        thickness = pd.to_numeric(group["depth_bottom_cm"]) - pd.to_numeric(group["depth_top_cm"])
        weights = (
            pd.to_numeric(group["map_unit_area_fraction"])
            * (pd.to_numeric(group["comppct_r"]) / 100.0)
            * thickness
        )
        values = pd.to_numeric(group["value"], errors="coerce")
        valid = values.notna() & weights.notna() & (weights > 0)
        expected_weighted = float(
            (values[valid] * weights[valid]).sum() / weights[valid].sum()
        )
        expected_unweighted = float(values.mean())
        if abs(float(row.weighted_mean) - expected_weighted) > 1e-5:
            errors.append(f"SSURGO weighted mismatch {row.field_slug} {row.property}")
        if abs(float(row.unweighted_mean) - expected_unweighted) > 1e-5:
            errors.append(f"SSURGO unweighted mismatch {row.field_slug} {row.property}")
        if str(row.weighted_method) != SSURGO_WEIGHTED_METHOD:
            errors.append("SSURGO weighted method label mismatch")
        if str(row.unweighted_method) != SSURGO_UNWEIGHTED_METHOD:
            errors.append("SSURGO unweighted method label mismatch")
    # Legacy summary consistency for mapped properties.
    legacy_map = {
        "organic_matter": "avg_om_pct",
        "ph_1to1_water": "avg_ph",
        "cec_ph7": "avg_cec",
        "clay": "avg_clay_pct",
        "sand": "avg_sand_pct",
    }
    for prop, legacy_col in legacy_map.items():
        left = ssurgo_summary[ssurgo_summary["property"] == prop][
            ["field_slug", "unweighted_mean"]
        ]
        right = p3_legacy[["field_slug", legacy_col]].rename(
            columns={legacy_col: "legacy"}
        )
        merged = left.merge(right, on="field_slug", how="outer")
        if len(merged) != 10:
            errors.append(f"legacy comparison rows {prop} {len(merged)}")
        diff = (
            pd.to_numeric(merged["unweighted_mean"], errors="coerce")
            - pd.to_numeric(merged["legacy"], errors="coerce")
        ).abs().max()
        if pd.notna(diff) and float(diff) > 1e-5:
            errors.append(f"legacy summary mismatch {prop}: {float(diff)}")
    # Map-unit fractions sum to 1 per field (unique map units) and component area formula.
    for field_slug, group in map_units.groupby("field_slug"):
        unique_units = group.drop_duplicates("mukey")
        total_fraction = float(unique_units["map_unit_area_fraction"].sum())
        if abs(total_fraction - 1.0) > 1e-4:
            errors.append(f"{field_slug} map unit fractions sum {total_fraction}")
        expected_component = group["map_unit_area_fraction"] * group["comppct_r"] / 100.0
        if float((expected_component - group["component_area_fraction_of_field"]).abs().max()) > 1e-6:
            errors.append(f"{field_slug} component area fraction formula mismatch")
    # Drainage field sums match component map unit composition.
    for field_slug, group in drainage_field.groupby("field_slug"):
        component_sum = float(group["component_area_fraction_of_field"].sum())
        expected = float(
            map_units[map_units["field_slug"].astype(str) == str(field_slug)][
                "component_area_fraction_of_field"
            ].sum()
        )
        if abs(component_sum - expected) > 1e-5:
            errors.append(f"{field_slug} drainage component fraction sum mismatch")
    total_farm_area = float(field_master["geometry_area_ha"].sum())
    if abs(float(drainage_farm["map_unit_area_ha"].sum()) - total_farm_area) > 1e-2:
        errors.append("farm drainage map-unit area does not sum to farm area")
    if abs(float(drainage_farm["farm_area_share_map_unit_pct"].sum()) - 100.0) > 0.05:
        errors.append("farm drainage map-unit share does not sum to 100%")
    # SoilGrids depth profile matches source rows.
    for row in soilgrids_depth.itertuples(index=False):
        source = props[
            (props["field_slug"].astype(str) == str(row.field_slug))
            & (props["soil_source"].astype(str) == SOILGRIDS_SOURCE)
            & (props["property"].astype(str) == str(row.property))
            & (props["depth_label"].astype(str) == str(row.depth_label))
        ]
        if len(source) != 1:
            errors.append(f"SoilGrids source row count mismatch {row.field_slug} {row.property} {row.depth_label}")
            continue
        if abs(float(row.value) - float(source["value"].iloc[0])) > 1e-6:
            errors.append(f"SoilGrids depth value mismatch {row.field_slug} {row.property} {row.depth_label}")
        if str(row.unit) != str(source["unit"].iloc[0]):
            errors.append(f"SoilGrids unit mismatch {row.field_slug} {row.property}")
    # SoilGrids 0-30 weighted and unweighted recomputation.
    for row in soilgrids_0_30.itertuples(index=False):
        group = soilgrids_depth[
            (soilgrids_depth["field_slug"].astype(str) == str(row.field_slug))
            & (soilgrids_depth["property"].astype(str) == str(row.property))
        ]
        if len(group) != 3:
            errors.append(f"SoilGrids depth group count {row.field_slug} {row.property}: {len(group)}")
            continue
        weights = group["depth_label"].map(SOILGRIDS_DEPTH_WEIGHTS)
        values = pd.to_numeric(group["value"], errors="coerce")
        expected_weighted = float((values * weights).sum() / weights.sum())
        expected_unweighted = float(values.mean())
        if abs(float(row.weighted_mean_0_30cm) - expected_weighted) > 1e-5:
            errors.append(f"SoilGrids 0-30 weighted mismatch {row.field_slug} {row.property}")
        if abs(float(row.unweighted_mean_0_30cm) - expected_unweighted) > 1e-5:
            errors.append(f"SoilGrids 0-30 unweighted mismatch {row.field_slug} {row.property}")
    # AWC availability.
    awc_by_source = awc.set_index("soil_source")
    if not bool(awc_by_source.loc[SSURGO_SOURCE, "awc_supported"]):
        errors.append("SSURGO AWC should be marked supported")
    if bool(awc_by_source.loc[SOILGRIDS_SOURCE, "awc_supported"]):
        errors.append("SoilGrids AWC should be marked unsupported")
    if (
        (props["soil_source"].astype(str) == SOILGRIDS_SOURCE)
        & (props["property"].astype(str) == "available_water_capacity_ratio")
    ).any():
        errors.append("SoilGrids AWC rows should not exist")
    # Farm soil summary averages and method distinctions.
    required_methods = {
        SSURGO_WEIGHTED_METHOD,
        SSURGO_UNWEIGHTED_METHOD,
        "ssurgo_legacy_summary_preserved",
        "soilgrids_0_30cm_fixed_interval_thickness_weighted",
        "soilgrids_0_30cm_unweighted_depth_mean",
        "soilgrids_depth_specific",
    }
    present_methods = set(soil_farm["aggregation_method"].astype(str))
    if not required_methods.issubset(present_methods):
        errors.append(f"soil farm summary missing methods {sorted(required_methods - present_methods)}")
    # Recompute farm field-count and acreage-weighted means for SSURGO weighted.
    for prop, group in soil_farm[
        soil_farm["aggregation_method"] == SSURGO_WEIGHTED_METHOD
    ].groupby("property"):
        left = ssurgo_summary[ssurgo_summary["property"] == prop][
            ["field_slug", "weighted_mean"]
        ].merge(
            field_master[["field_slug", "geometry_area_acres"]], on="field_slug"
        )
        expected_field = field_count_average(left["weighted_mean"])
        expected_acreage = acreage_weighted_average(
            left["weighted_mean"], left["geometry_area_acres"]
        )
        row = group.iloc[0]
        if abs(float(row["field_count_mean"]) - expected_field) > 1e-4:
            errors.append(f"soil farm field mean mismatch {prop}")
        if abs(float(row["acreage_weighted_mean"]) - expected_acreage) > 1e-4:
            errors.append(f"soil farm acreage mean mismatch {prop}")
    # Recompute SoilGrids 0-30 weighted farm means.
    for prop, group in soil_farm[
        soil_farm["aggregation_method"] == "soilgrids_0_30cm_fixed_interval_thickness_weighted"
    ].groupby("property"):
        left = soilgrids_0_30[soilgrids_0_30["property"] == prop][
            ["field_slug", "weighted_mean_0_30cm"]
        ].merge(
            field_master[["field_slug", "geometry_area_acres"]], on="field_slug"
        )
        row = group.iloc[0]
        if abs(float(row["field_count_mean"]) - field_count_average(left["weighted_mean_0_30cm"])) > 1e-4:
            errors.append(f"soilgrids farm field mean mismatch {prop}")
        if abs(
            float(row["acreage_weighted_mean"])
            - acreage_weighted_average(left["weighted_mean_0_30cm"], left["geometry_area_acres"])
        ) > 1e-4:
            errors.append(f"soilgrids farm acreage mean mismatch {prop}")
    _add(
        checks,
        "soil_intelligence_sources_units_depths_and_methods",
        "Soil analytics are static, keep SSURGO and SoilGrids separate by source/depth/unit/method, recompute weighted and unweighted means exactly, preserve legacy summary agreement, and explicitly mark SoilGrids AWC unavailable",
        not errors,
        {
            "errors": errors,
            "ssurgo_field_property_rows": int(len(ssurgo_summary)),
            "soilgrids_depth_rows": int(len(soilgrids_depth)),
            "soilgrids_0_30_rows": int(len(soilgrids_0_30)),
        },
    )


def _validate_benchmarking(
    config: AnalyticsConfig,
    frames: dict[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    metrics = frames["field_benchmark_metrics_csv"]
    averages = frames["farm_benchmark_averages_csv"]
    field_master = pd.read_csv(config.integrated_dir / "field_master.csv")
    if len(metrics) != 300:
        errors.append(f"benchmark metrics rows {len(metrics)}")
    if len(averages) != 30:
        errors.append(f"farm benchmark averages rows {len(averages)}")
    if metrics["metric"].nunique() != 30:
        errors.append(f"benchmark metric count {metrics['metric'].nunique()}")
    if metrics.duplicated(["metric", "field_slug"]).any():
        errors.append("duplicate benchmark metric/field rows")
    if set(metrics["field_slug"].astype(str)) != set(config.expected_field_ids):
        errors.append("benchmark field set mismatch")
    required_columns = {
        "farm_field_count_mean",
        "farm_acreage_weighted_mean",
        "departure_from_field_count_mean",
        "departure_from_acreage_weighted_mean",
        "rank_among_fields_1_highest",
        "average_definition_note",
        "definition_note",
    }
    if not required_columns.issubset(metrics.columns):
        errors.append(f"benchmark missing columns {sorted(required_columns - set(metrics.columns))}")
    for metric, group in metrics.groupby("metric"):
        if len(group) != 10:
            errors.append(f"benchmark metric {metric} fields {len(group)}")
            continue
        values = pd.to_numeric(group["value"], errors="coerce")
        expected_field_mean = field_count_average(values)
        expected_acreage_mean = acreage_weighted_average(
            values, group["geometry_area_acres"]
        )
        if not pd.isna(expected_field_mean):
            if float((group["farm_field_count_mean"] - expected_field_mean).abs().max()) > 1e-4:
                errors.append(f"benchmark field-count mean mismatch {metric}")
            if float((group["farm_acreage_weighted_mean"] - expected_acreage_mean).abs().max()) > 1e-4:
                errors.append(f"benchmark acreage mean mismatch {metric}")
            if float(
                (
                    group["departure_from_field_count_mean"]
                    - (values - expected_field_mean)
                ).abs().max()
            ) > 1e-4:
                errors.append(f"benchmark field departure mismatch {metric}")
        ranks = values.rank(method="min", ascending=False).round().astype("Int64")
        if not (group["rank_among_fields_1_highest"].astype("Int64").reset_index(drop=True) == ranks.reset_index(drop=True)).all():
            errors.append(f"benchmark rank mismatch {metric}")
    # Ensure field-count and acreage-weighted means are clearly separated.
    if "field_count_mean" not in averages.columns or "acreage_weighted_mean" not in averages.columns:
        errors.append("average columns not clearly separated")
    # Verify benchmark values match source analytical outputs.
    weather = frames["weather_field_year_metrics_csv"]
    ndvi = frames["ndvi_field_year_sensor_summary_csv"]
    ssurgo = frames["soil_ssurgo_field_property_summary_csv"]
    soilgrids = frames["soilgrids_0_30cm_summary_csv"]
    for row in metrics.itertuples(index=False):
        metric = str(row.metric)
        if metric.startswith("geometry_area_"):
            expected = float(
                field_master[field_master["field_slug"].astype(str) == str(row.field_slug)][
                    metric
                ].iloc[0]
            )
        elif metric.endswith("_5yr_mean") and metric in {
            f"{name}_5yr_mean" for name, _l, _u in WEATHER_METRIC_SPECS
        }:
            source_metric = metric.removesuffix("_5yr_mean")
            expected = float(
                weather[weather["field_slug"].astype(str) == str(row.field_slug)][
                    source_metric
                ].mean()
            )
        elif metric.startswith(("sentinel_", "landsat_")):
            sensor, rest = metric.split("_", 1)
            source_metric = "peak_ndvi" if rest.startswith("mean_peak") else "ndvi_trend_per_30d"
            subset = ndvi[
                (ndvi["field_slug"].astype(str) == str(row.field_slug))
                & (ndvi["sensor"].astype(str) == sensor)
            ][source_metric]
            expected = float(subset.mean()) if subset.notna().any() else np.nan
        elif metric.startswith("ssurgo_weighted_"):
            prop = metric.removeprefix("ssurgo_weighted_")
            expected = float(
                ssurgo[
                    (ssurgo["field_slug"].astype(str) == str(row.field_slug))
                    & (ssurgo["property"].astype(str) == prop)
                ]["weighted_mean"].iloc[0]
            )
        elif metric.startswith("soilgrids_0_30cm_"):
            prop = metric.removeprefix("soilgrids_0_30cm_")
            expected = float(
                soilgrids[
                    (soilgrids["field_slug"].astype(str) == str(row.field_slug))
                    & (soilgrids["property"].astype(str) == prop)
                ]["weighted_mean_0_30cm"].iloc[0]
            )
        else:
            errors.append(f"unknown benchmark metric {metric}")
            break
        if pd.isna(expected) and pd.isna(row.value):
            continue
        if pd.isna(expected) != pd.isna(row.value) or abs(float(row.value) - expected) > 1e-4:
            errors.append(f"benchmark value mismatch {metric} {row.field_slug}")
            break
    # Missing ia-r8 Landsat metrics.
    missing_landsat = metrics[
        (metrics["field_slug"].astype(str) == "ia-r8")
        & (metrics["metric"].isin(["landsat_mean_peak_ndvi_5yr", "landsat_mean_trend_per_30d_5yr"]))
    ]
    if len(missing_landsat) != 2:
        errors.append("ia-r8 Landsat benchmark rows missing")
    elif missing_landsat["value"].notna().any() or not (missing_landsat["valid_count"] == 0).all():
        errors.append("ia-r8 Landsat benchmark should be blank with valid_count 0")
    elif not missing_landsat["missing_note"].astype(str).str.contains("2021").all():
        errors.append("ia-r8 Landsat benchmark missing note lacks years")
    # Farm benchmark averages match benchmark metrics.
    for row in averages.itertuples(index=False):
        group = metrics[metrics["metric"] == row.metric]
        values = pd.to_numeric(group["value"], errors="coerce")
        if abs(float(row.field_count_mean) - field_count_average(values)) > 1e-4:
            errors.append(f"farm benchmark field mean mismatch {row.metric}")
        if abs(
            float(row.acreage_weighted_mean)
            - acreage_weighted_average(values, group["geometry_area_acres"])
        ) > 1e-4:
            errors.append(f"farm benchmark acreage mean mismatch {row.metric}")
        if int(row.valid_field_count) != valid_pair_count(values):
            errors.append(f"farm benchmark valid count mismatch {row.metric}")
    _add(
        checks,
        "field_benchmarking_averages_and_transparency",
        "Field benchmark metrics recompute from source analytical tables, ranks are 1=highest, missing NDVI stays blank, and field-count vs acreage-weighted averages are reported separately",
        not errors,
        {
            "errors": errors,
            "metric_count": int(metrics["metric"].nunique()),
            "benchmark_rows": int(len(metrics)),
        },
    )


def _validate_insights(
    config: AnalyticsConfig,
    frames: dict[str, Any],
    paths: dict[str, Path],
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    insights_payload = frames["insights_json"]
    insights = insights_payload.get("items", []) if isinstance(insights_payload, dict) else []
    insights_csv = frames["insights_csv"]
    notices = frames["missing_data_notices_csv"]
    farm_summary = frames["farm_summary_json"]
    expected_insight_count = 12 + len(config.expected_field_ids)
    if len(insights) != expected_insight_count:
        errors.append(
            f"insights count {len(insights)} != expected {expected_insight_count}"
        )
    if len(insights_csv) != len(insights):
        errors.append("insights CSV/JSON row count mismatch")
    if list(insights_csv["insight_id"]) != [item["insight_id"] for item in insights]:
        errors.append("insights CSV/JSON ids mismatch")
    required_insight_keys = {
        "insight_id",
        "category",
        "scope",
        "field_slug",
        "title",
        "text",
        "supporting_metrics",
        "limitations",
    }
    field_insights = 0
    for item in insights:
        if not required_insight_keys.issubset(item.keys()):
            errors.append(f"insight missing keys: {item.get('insight_id')}")
            continue
        if item["scope"] == "field":
            field_insights += 1
        combined = f"{item['title']} {item['text']}"
        for label, pattern in FORBIDDEN_INSIGHT_PATTERNS:
            match = pattern.search(combined)
            if match:
                window = combined[max(0, match.start() - 80) : match.end() + 80].lower()
                if not any(marker in window for marker in EXPLICIT_NEGATION_MARKERS):
                    errors.append(
                        f"forbidden {label} language in {item['insight_id']}: {match.group(0)!r}"
                    )
        if not item["limitations"]:
            errors.append(f"insight lacks limitations: {item['insight_id']}")
    if field_insights != 10:
        errors.append(f"field insight count {field_insights}")
    if not any(
        "soil-health score" in " ".join(item.get("limitations", [])).lower()
        or "no yield" in " ".join(item.get("limitations", [])).lower()
        for item in insights
    ):
        errors.append("insights lack explicit no-yield/no-score limitation")
    # Raw JSON must not contain NaN/Infinity tokens.
    for key in ["farm_summary_json", "insights_json"]:
        raw = paths[key].read_text(encoding="utf-8")
        if "NaN" in raw or "Infinity" in raw:
            errors.append(f"{paths[key].name} contains non-finite JSON token")
    # Missing notices checks.
    if notices["notice_id"].duplicated().any():
        errors.append("duplicate notice_id")
    required_notice_types = {
        "ndvi_missing_eligible_observations",
        "ndvi_excluded_non_ok_scenes",
        "ndvi_coverage_gap",
        "crop_unclassified_remainder",
        "soil_property_unavailable",
        "soil_static_not_year_specific",
    }
    present_types = set(notices["notice_type"].astype(str))
    if not required_notice_types.issubset(present_types):
        errors.append(f"missing notice types {sorted(required_notice_types - present_types)}")
    ia_r8_missing = notices[
        (notices["notice_type"] == "ndvi_missing_eligible_observations")
        & (notices["field_slug"].astype(str) == "ia-r8")
        & (notices["sensor"].astype(str) == "landsat")
    ]
    if len(ia_r8_missing) != 5:
        errors.append(f"ia-r8 Landsat missing notices {len(ia_r8_missing)}")
    awc_notices = notices[notices["notice_type"] == "soil_property_unavailable"]
    awc_text = " ".join(
        awc_notices["notice"].astype(str).tolist()
        + awc_notices["evidence_json"].astype(str).tolist()
    ).lower()
    if awc_notices.empty or "soilgrids" not in awc_text:
        errors.append("missing SoilGrids AWC unavailable notice")
    if not (notices["notice_type"] == "soil_static_not_year_specific").any():
        errors.append("missing static soil notice")
    # Farm summary consistency.
    if farm_summary.get("farm", {}).get("farm_slug") != config.farm_slug:
        errors.append("farm summary farm_slug mismatch")
    if farm_summary.get("farm", {}).get("field_count") != 10:
        errors.append("farm summary field_count mismatch")
    if farm_summary.get("farm", {}).get("field_year_count") != 50:
        errors.append("farm summary field_year_count mismatch")
    if not farm_summary.get("limitations"):
        errors.append("farm summary lacks limitations")
    if farm_summary.get("soil", {}).get("static_only") is not True:
        errors.append("farm summary soil static_only not true")
    if farm_summary.get("soil", {}).get("sources_merged") is not False:
        errors.append("farm summary soil sources_merged not false")
    if farm_summary.get("ndvi", {}).get("sensor_separation") is not True:
        errors.append("farm summary ndvi sensor_separation not true")
    if farm_summary.get("benchmarking", {}).get("average_definitions_distinguished") is not True:
        errors.append("farm summary average definitions not distinguished")
    # Cross-check summary key numbers.
    field_overview = frames["field_overview_csv"]
    expected_total_acres = float(field_overview["geometry_area_acres"].sum())
    if abs(float(farm_summary["farm_overview"]["total_area_acres"]) - expected_total_acres) > 1e-3:
        errors.append("farm summary total area mismatch")
    expected_ssurgo_ph = float(
        frames["soil_farm_summary_csv"][
            (frames["soil_farm_summary_csv"]["aggregation_method"] == SSURGO_WEIGHTED_METHOD)
            & (frames["soil_farm_summary_csv"]["property"] == "ph_1to1_water")
        ]["field_count_mean"].iloc[0]
    )
    summary_ph_rows = farm_summary["soil"]["ssurgo_weighted_topsoil_farm_summary"]
    summary_ph = next(item["field_count_mean"] for item in summary_ph_rows if item["property"] == "ph_1to1_water")
    if abs(float(summary_ph) - expected_ssurgo_ph) > 1e-4:
        errors.append("farm summary SSURGO pH mismatch")
    _add(
        checks,
        "automated_insights_limitations_and_missing_notices",
        "Automated insights are descriptive, tied to verified metrics, include explicit limitations, avoid forbidden recommendation/prediction/causal/risk/score language, and missing-data notices cover all documented gaps",
        not errors,
        {
            "errors": errors,
            "insight_count": int(len(insights)),
            "field_insight_count": int(field_insights),
            "missing_notice_rows": int(len(notices)),
        },
    )


def _validate_sentinel2_correction_provenance(
    config: AnalyticsConfig,
    frames: dict[str, Any],
    paths: dict[str, Path],
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    manifest = frames.get("manifest") or {}
    correction = manifest.get("sentinel2_correction")
    phase3_manifest = json.loads(
        config.integrated_manifest_path.read_text(encoding="utf-8")
    )
    phase3_correction = phase3_manifest.get("sentinel2_correction")
    if not isinstance(correction, dict):
        errors.append("analytics manifest missing sentinel2_correction")
        correction = {}
    if not isinstance(phase3_correction, dict):
        errors.append("integrated input manifest missing sentinel2_correction")
        phase3_correction = {}
    if correction != phase3_correction:
        errors.append("analytics sentinel2_correction differs from integrated input manifest")
    if correction.get("status") != "applied_metadata_verified_boa_add_offset":
        errors.append("unexpected Sentinel-2 correction status")
    stats = correction.get("statistics", {})
    expected_stats = {
        "sentinel_peak_mean_before": 0.673313,
        "sentinel_peak_mean_after": 0.875092,
        "sentinel_2022_plus_peak_mean_before": 0.621007,
        "sentinel_2022_plus_peak_mean_after": 0.873231,
        "sentinel_2021_peak_mean_before": 0.882534,
        "sentinel_2021_peak_mean_after": 0.882534,
        "landsat_peak_mean": 0.901882,
    }
    for key, expected in expected_stats.items():
        value = stats.get(key)
        if value is None or abs(float(value) - expected) > 1e-5:
            errors.append(f"correction stat {key} {value!r} != {expected}")
    integrated_obs = pd.read_csv(config.integrated_dir / "ndvi_observations.csv")
    sentinel_input = integrated_obs[integrated_obs["sensor"] == "sentinel"]
    if len(sentinel_input) != 450:
        errors.append(f"integrated Sentinel rows {len(sentinel_input)} != 450")
    if not (
        sentinel_input["sentinel2_offset_applied"].fillna(False).astype(bool).sum() > 0
    ):
        errors.append("no Sentinel observations record applied offset")
    changes = frames["ndvi_consecutive_changes_csv"]
    sentinel_changes = changes[changes["sensor"] == "sentinel"].merge(
        sentinel_input[["field_slug", "scene_id", "mean_ndvi"]],
        on=["field_slug", "scene_id"],
        how="left",
        suffixes=("", "_input"),
        validate="one_to_one",
        indicator=True,
    )
    if not (sentinel_changes["_merge"] == "both").all():
        errors.append("analytics Sentinel observations do not join integrated input")
    else:
        left_vals = pd.to_numeric(sentinel_changes["mean_ndvi"], errors="coerce")
        right_vals = pd.to_numeric(sentinel_changes["mean_ndvi_input"], errors="coerce")
        both = left_vals.notna() & right_vals.notna()
        if (left_vals.isna() != right_vals.isna()).any() or (
            (left_vals[both] - right_vals[both]).abs().max() > 1e-8
            if both.any()
            else False
        ):
            errors.append("analytics Sentinel mean_ndvi differs from corrected integrated input")
    landsat_changes = changes[changes["sensor"] == "landsat"]
    landsat_input = integrated_obs[integrated_obs["sensor"] == "landsat"]
    merged_landsat = landsat_changes.merge(
        landsat_input[["field_slug", "scene_id", "mean_ndvi"]],
        on=["field_slug", "scene_id"],
        how="left",
        suffixes=("", "_input"),
        validate="one_to_one",
        indicator=True,
    )
    if not (merged_landsat["_merge"] == "both").all():
        errors.append("analytics Landsat observations do not join integrated input")
    else:
        left_vals = pd.to_numeric(merged_landsat["mean_ndvi"], errors="coerce")
        right_vals = pd.to_numeric(merged_landsat["mean_ndvi_input"], errors="coerce")
        both = left_vals.notna() & right_vals.notna()
        if (left_vals.isna() != right_vals.isna()).any() or (
            (left_vals[both] - right_vals[both]).abs().max() > 1e-8
            if both.any()
            else False
        ):
            errors.append("analytics Landsat mean_ndvi differs from unchanged integrated input")
    _add(
        checks,
        "sentinel2_correction_provenance_consistent",
        "Phase 6 analytics manifest and NDVI outputs carry metadata-verified corrected Sentinel-2 values while Landsat remains unchanged and separate",
        not errors,
        {
            "errors": errors,
            "correction_status": correction.get("status"),
            "statistics": stats,
            "sentinel_rows": int(len(sentinel_input)),
            "landsat_rows": int(len(landsat_input)),
        },
    )


def _validate_preservation(
    config: AnalyticsConfig,
    target_dir: Path,
    checks: list[dict[str, Any]],
    hash_all: bool = False,
) -> dict[str, Any]:
    errors: list[str] = []
    summary_path = config.phase2_baseline_summary
    expected_manifest_sha = None
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        expected_manifest_sha = summary.get("post_extension", {}).get("manifest_sha256")
        comparison_summary = summary.get("comparison", {})
        if int(comparison_summary.get("baseline_files_changed", -1)) != 20:
            errors.append("Phase 2 baseline summary changed file count is not 20")
        if comparison_summary.get("unexpected_changes"):
            errors.append("Phase 2 baseline summary has unexpected changes")
    else:
        errors.append("Phase 2 baseline summary missing")
    current_manifest_sha = sha256_file(config.baseline_manifest)
    if expected_manifest_sha and current_manifest_sha != expected_manifest_sha:
        errors.append("Phase 2 post-extension baseline manifest hash changed")
    if config.base.approved_new_output_prefixes:
        expected_prefixes = list(config.base.approved_runtime_prefixes)
    else:
        expected_prefixes = []
        for path in [config.integrated_dir, target_dir]:
            try:
                expected_prefixes.append(
                    path.resolve().relative_to(config.runtime_base.resolve()).as_posix()
                )
            except ValueError:
                pass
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
        "Phase 2 baseline manifest is unchanged, all 10,584 baseline runtime files are preserved, no unexpected runtime files exist, Phase 3 integrated outputs are unchanged, and Assignment 3 ia-r3 artifacts remain",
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
    config: AnalyticsConfig,
    target_dir: Path,
    paths: dict[str, Path],
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    errors: list[str] = []
    hashes: dict[str, Any] = {}
    temp_dir = Path(tempfile.mkdtemp(prefix="phase4_repro_", dir="/tmp/opencode"))
    try:
        rebuild = build_analytics_dataset(
            config,
            output_dir=temp_dir,
            check_preservation=False,
        )
        rebuilt_paths = rebuild["output_paths"]
        for key in list(OUTPUT_SPECS) + list(JSON_OUTPUT_FILES):
            primary = paths[key]
            rebuilt = rebuilt_paths[key]
            if not rebuilt.is_file():
                errors.append(f"rebuilt output missing: {rebuilt.name}")
                continue
            primary_sha = sha256_file(primary)
            rebuilt_sha = sha256_file(rebuilt)
            hashes[key] = {
                "primary_sha256": primary_sha,
                "rebuilt_sha256": rebuilt_sha,
            }
            if primary_sha != rebuilt_sha:
                errors.append(f"rebuilt output differs: {primary.name}")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    _add(
        checks,
        "reproducible_deterministic_outputs",
        "Rebuilding the Phase 4 analytical layer in a fresh temporary directory produces byte-identical CSV and JSON outputs",
        not errors,
        {"errors": errors, "hashes": hashes},
    )
    return {"errors": errors, "hashes": hashes}


def validate_analytics_outputs(
    config: AnalyticsConfig,
    output_dir: str | Path | None = None,
    check_preservation: bool = True,
    check_reproducibility: bool = False,
    hash_all_baseline: bool = False,
    write_report: bool = True,
) -> dict[str, Any]:
    """Validate Phase 4 analytical outputs and write validation_report.json."""
    target_dir = (
        Path(output_dir).expanduser().resolve()
        if output_dir
        else config.analytics_dir
    )
    checks: list[dict[str, Any]] = []
    if not target_dir.is_dir():
        raise FileNotFoundError(f"Analytics output directory not found: {target_dir}")
    frames, paths = _load_outputs(target_dir)
    _validate_files_and_manifest(config, frames, paths, checks)
    _validate_phase3_inputs_unchanged(config, frames, checks)
    _validate_overview_and_crop(config, frames, checks)
    _validate_weather(config, frames, checks)
    _validate_ndvi(config, frames, checks)
    _validate_soil(config, frames, checks)
    _validate_benchmarking(config, frames, checks)
    _validate_insights(config, frames, paths, checks)
    if config.base.sentinel2_correction_enabled:
        _validate_sentinel2_correction_provenance(config, frames, paths, checks)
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
            "phase6_corrected_sentinel2_analytics"
            if config.base.sentinel2_correction_enabled
            else "phase4_analytical_metrics_and_soil_intelligence"
        ),
        "generated_at_utc": utc_now_iso(),
        "passed": len(failed) == 0,
        "check_count": len(checks),
        "failed_count": len(failed),
        "failed_check_ids": [check["id"] for check in failed],
        "checks": checks,
        "summary": {
            "preservation": preservation_summary,
            "reproducibility": reproducibility_summary,
        },
        "definitions": config.definitions,
        "limitations": config.limitations,
    }
    report = to_json_safe(report)
    report_path = target_dir / "validation_report.json"
    if write_report:
        write_json(report_path, report)
        manifest_path = paths["manifest"]
        if manifest_path.is_file():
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
