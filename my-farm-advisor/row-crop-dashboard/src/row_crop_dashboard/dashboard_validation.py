"""Validation for the Phase 5 interactive Row Crop Intelligence Dashboard.

Phase 5 is a read-only Streamlit interface over the validated Phase 3
integrated datasets and Phase 4 analytical outputs. Validation verifies that
the app, data-access layer, chart builders, documentation, and audit evidence
are present; that filters, sensor separation, map layers, soil static handling,
and missing-data behavior match the approved Phase 3/4 runtime outputs; and that
no runtime output, Phase 2 baseline file, or prior assignment artifact changed.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import pandas as pd

from .analytics_config import AnalyticsConfig
from .dashboard_charts import (
    MAP_BOUNDARY_COLOR,
    MAP_MISSING_BOUNDARY_COLOR,
    YEAR_COMPARISON_COLORS,
    annual_crop_chart,
    crop_composition_chart,
    map_figure,
    ndvi_heatmap,
    ndvi_seasonal_chart,
    overview_field_size_chart,
    soil_drainage_chart,
    soil_property_bar,
    weather_event_chart,
    weather_gdd_chart,
    weather_historical_chart,
    weather_precip_chart,
    weather_temp_chart,
)
from .dashboard_data import (
    ALL_FIELDS_LABEL,
    DATA_VERSION_ENV_VAR,
    DATA_VERSION_LEGACY,
    DATA_VERSION_PATHS,
    DATA_VERSION_PHASE6,
    NDVI_SCALING_AUDIT,
    PHASE6_NDVI_AUDIT,
    SENSORS,
    DashboardData,
    annual_crop_series,
    build_map_metric,
    clear_dashboard_cache,
    coverage_scope,
    crop_distribution,
    daily_weather_aggregate,
    data_quality_summary,
    event_days_scope,
    field_overview_scope,
    field_slugs,
    format_validation_timestamp,
    friendly_table,
    load_dashboard_data,
    map_metric_options,
    missing_notices_scope,
    ndvi_audit_for_data,
    ndvi_historical_scope,
    ndvi_observations_scope,
    ndvi_summary,
    ndvi_summary_scope,
    normalize_data_version,
    overview_metrics,
    pretty_column_name,
    resolve_dashboard_paths,
    rotation_summary,
    select_insights,
    soil_drainage_scope,
    soil_ssurgo_scope,
    soilgrids_scope,
    validate_field_filter,
    weather_metrics_scope,
    weather_summary,
    weather_yearly,
    year_values,
)
from .dependencies import InputValidationError, sha256_file
from .preservation import compare_runtime_to_baseline
from .provenance import to_json_safe, utc_now_iso, write_json

SKILL_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = SKILL_ROOT.parents[1]
DEFAULT_RUNTIME_SNAPSHOT = (
    REPO_ROOT / "reports" / "final-project" / "phase-5" / "runtime_output_hashes.json"
)
DEFAULT_REPORT_PATH = (
    REPO_ROOT / "reports" / "final-project" / "phase-5" / "validation_summary.json"
)
DEFAULT_PHASE6_RUNTIME_SNAPSHOT = (
    REPO_ROOT / "reports" / "final-project" / "phase-6" / "runtime_output_hashes.json"
)
DEFAULT_PHASE6_REPORT_PATH = (
    REPO_ROOT / "reports" / "final-project" / "phase-6" / "validation_summary.json"
)
EXPECTED_BASELINE_MANIFEST_SHA256 = (
    "67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85"
)

EXPECTED_RUNTIME_OUTPUT_COUNT = 42
EXPECTED_INTEGRATED_COUNT = 10
EXPECTED_ANALYTICS_COUNT = 32
PHASE6_EXPECTED_NEW_RUNTIME_FILES = 84
PHASE6_INTEGRATED_CHECK_COUNT = 18
PHASE6_ANALYTICS_CHECK_COUNT = 11
PHASE6_METADATA_SHA256 = (
    "c3e66647e78a6d59c678b3ae158e78d59597307281f75b8a35942b800d79de52"
)

FORBIDDEN_CLAIM_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("yield prediction/estimate", re.compile(r"\b(?:will|expected|predicted|forecast)\s+yield\b|\byield\s+(?:prediction|estimate|forecast)\b", re.I)),
    ("recommendation", re.compile(r"\bwe\s+recommend\b|\bshould\s+(?:apply|plant|fertilize|irrigate|treat)\b", re.I)),
    ("fertilizer recommendation", re.compile(r"\bfertiliz(?:er|ation)\s+(?:rate|recommendation|advice)\b", re.I)),
    ("causal claim", re.compile(r"\bcauses?\b|\bcaused\s+by\b", re.I)),
    ("agronomic risk classification", re.compile(r"\bhigh[- ]risk\b|\blow[- ]risk\b|\brisk\s+(?:level|class|rating)\b", re.I)),
    ("soil health score", re.compile(r"\bsoil[- ]health\s+(?:score|index|rating)\b", re.I)),
]
NEGATION_MARKERS = (
    "no yield",
    "no fertilizer",
    "no causal",
    "no agronomic risk",
    "no composite",
    "no soil-health",
    "does not",
    "not estimate",
    "descriptive only",
    "do not interpret",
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


def _is_phase6_config(config: AnalyticsConfig) -> bool:
    """Phase 6 remains opt-in via configuration; legacy defaults are unchanged."""
    return bool(getattr(config.base, "sentinel2_correction_enabled", False))


def _dashboard_data_version(config: AnalyticsConfig) -> str:
    return DATA_VERSION_PHASE6 if _is_phase6_config(config) else DATA_VERSION_LEGACY


def _snapshot_path(config: AnalyticsConfig) -> Path:
    return DEFAULT_PHASE6_RUNTIME_SNAPSHOT if _is_phase6_config(config) else DEFAULT_RUNTIME_SNAPSHOT


def _default_report_path(config: AnalyticsConfig) -> Path:
    return DEFAULT_PHASE6_REPORT_PATH if _is_phase6_config(config) else DEFAULT_REPORT_PATH


def snapshot_runtime_outputs(config: AnalyticsConfig) -> dict[str, Any]:
    """Record bytes and SHA-256 for the configured integrated/analytics outputs."""
    runtime_base = config.runtime_base
    files: list[dict[str, Any]] = []
    for directory in [config.integrated_dir, config.analytics_dir]:
        for path in sorted(directory.iterdir()):
            if not path.is_file():
                continue
            files.append(
                {
                    "relative_path": path.relative_to(runtime_base).as_posix(),
                    "bytes": int(path.stat().st_size),
                    "sha256": sha256_file(path),
                }
            )
    phase6 = _is_phase6_config(config)
    return {
        "schema_version": "2.0" if phase6 else "1.0",
        "phase": (
            "phase-6-corrected-sentinel2-dashboard"
            if phase6
            else "phase-5-interactive-row-crop-dashboard"
        ),
        "data_version": _dashboard_data_version(config),
        "scope": {
            "grower_slug": config.grower_slug,
            "farm_slug": config.farm_slug,
            "fields": list(config.expected_field_ids),
            "years": list(config.years),
        },
        "generated_at_utc": utc_now_iso(),
        "file_count": len(files),
        "files": files,
    }


def _validate_files_and_docs(config: AnalyticsConfig, checks: list[dict[str, Any]]) -> None:
    errors: list[str] = []
    phase6 = _is_phase6_config(config)
    required = [
        SKILL_ROOT / "app.py",
        SKILL_ROOT / "src" / "row_crop_dashboard" / "dashboard_data.py",
        SKILL_ROOT / "src" / "row_crop_dashboard" / "dashboard_charts.py",
        SKILL_ROOT / "src" / "row_crop_dashboard" / "dashboard_validation.py",
        SKILL_ROOT / "tests" / "test_dashboard.py",
        SKILL_ROOT / "docs" / "DASHBOARD.md",
        SKILL_ROOT / "docs" / "NDVI_AUDIT.md",
        SKILL_ROOT / "scripts" / "validate_dashboard.py",
        REPO_ROOT / "reports" / "final-project" / "phase-5" / "README.md",
        REPO_ROOT / "reports" / "final-project" / "phase-5" / "validation_report.md",
    ]
    if phase6:
        required.extend(
            [
                REPO_ROOT / "reports" / "final-project" / "phase-6" / "README.md",
                REPO_ROOT / "reports" / "final-project" / "phase-6" / "validation_report.md",
                DEFAULT_PHASE6_RUNTIME_SNAPSHOT,
                REPO_ROOT / "reports" / "final-project" / "phase-6" / "ia_r8_2024_investigation.json",
                REPO_ROOT / "reports" / "final-project" / "phase-6" / "reproducibility.md",
            ]
        )
    else:
        required.append(DEFAULT_RUNTIME_SNAPSHOT)
    label = "Phase 6" if phase6 else "Phase 5"
    for path in required:
        if not path.is_file():
            errors.append(f"missing required {label} file: {path}")
        elif path.stat().st_size == 0:
            errors.append(f"empty required {label} file: {path}")
    for path in [
        SKILL_ROOT / "app.py",
        SKILL_ROOT / "src" / "row_crop_dashboard" / "dashboard_data.py",
        SKILL_ROOT / "src" / "row_crop_dashboard" / "dashboard_charts.py",
        SKILL_ROOT / "src" / "row_crop_dashboard" / "dashboard_validation.py",
    ]:
        if path.is_file():
            try:
                compile(path.read_text(encoding="utf-8"), str(path), "exec")
            except SyntaxError as exc:
                errors.append(f"syntax error in {path.name}: {exc}")
    _add(
        checks,
        "dashboard_files_and_docs_present",
        (
            "Phase 6 corrected-Sentinel-2 app, dashboard data/chart/validation modules, tests, validation script, docs, investigation/validation/reproducibility reports, and runtime snapshot are present, non-empty, and syntactically valid"
            if phase6
            else "Phase 5 app, dashboard data/chart/validation modules, tests, validation script, docs, reports, and runtime snapshot are present, non-empty, and syntactically valid"
        ),
        not errors,
        {"errors": errors, "required_file_count": len(required)},
    )


def _validate_runtime_outputs_unchanged(
    config: AnalyticsConfig,
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    errors: list[str] = []
    phase6 = _is_phase6_config(config)
    snapshot_path = _snapshot_path(config)
    snapshot: dict[str, Any] | None = None
    if not snapshot_path.is_file():
        errors.append(f"runtime output snapshot missing: {snapshot_path}")
    else:
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    runtime_base = config.runtime_base
    expected: dict[str, dict[str, Any]] = {}
    if snapshot is not None:
        if int(snapshot.get("file_count", -1)) != EXPECTED_RUNTIME_OUTPUT_COUNT:
            errors.append(
                f"snapshot file_count {snapshot.get('file_count')} != {EXPECTED_RUNTIME_OUTPUT_COUNT}"
            )
        if len(snapshot.get("files", [])) != EXPECTED_RUNTIME_OUTPUT_COUNT:
            errors.append(
                f"snapshot files length {len(snapshot.get('files', []))} != {EXPECTED_RUNTIME_OUTPUT_COUNT}"
            )
        expected = {
            str(item["relative_path"]): item for item in snapshot.get("files", [])
        }
    actual: dict[str, dict[str, Any]] = {}
    for directory in [config.integrated_dir, config.analytics_dir]:
        for path in sorted(directory.iterdir()):
            if not path.is_file():
                continue
            relative = path.relative_to(runtime_base).as_posix()
            actual[relative] = {
                "bytes": int(path.stat().st_size),
                "sha256": sha256_file(path),
            }
    integrated_actual = {
        relative: item
        for relative, item in actual.items()
        if relative.startswith(
            config.integrated_dir.relative_to(runtime_base).as_posix() + "/"
        )
    }
    analytics_actual = {
        relative: item
        for relative, item in actual.items()
        if relative.startswith(
            config.analytics_dir.relative_to(runtime_base).as_posix() + "/"
        )
    }
    if len(integrated_actual) != EXPECTED_INTEGRATED_COUNT:
        errors.append(
            f"integrated file count {len(integrated_actual)} != {EXPECTED_INTEGRATED_COUNT}"
        )
    if len(analytics_actual) != EXPECTED_ANALYTICS_COUNT:
        errors.append(
            f"analytics file count {len(analytics_actual)} != {EXPECTED_ANALYTICS_COUNT}"
        )
    if snapshot is not None:
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        if missing:
            errors.append(f"runtime outputs missing vs snapshot: {missing[:10]}")
        if extra:
            errors.append(f"unexpected runtime outputs vs snapshot: {extra[:10]}")
        for relative, record in expected.items():
            current = actual.get(relative)
            if current is None:
                continue
            if int(current["bytes"]) != int(record["bytes"]):
                errors.append(f"byte size changed: {relative}")
            if str(current["sha256"]) != str(record["sha256"]):
                errors.append(f"sha256 changed: {relative}")

    # Independently verify manifest-recorded hashes for integrated and analytics outputs.
    integrated_manifest = json.loads(
        (config.integrated_dir / "data_coverage_manifest.json").read_text(encoding="utf-8")
    )
    analytics_manifest = json.loads(
        (config.analytics_dir / "analytics_manifest.json").read_text(encoding="utf-8")
    )
    integrated_manifest_checked = 0
    for key, record in integrated_manifest.get("outputs", {}).items():
        path = runtime_base / str(record.get("relative_path", ""))
        if not path.is_file():
            errors.append(f"integrated manifest output missing: {key}")
            continue
        if sha256_file(path) != record.get("sha256"):
            errors.append(f"integrated manifest sha256 mismatch: {key}")
        if int(path.stat().st_size) != int(record.get("bytes", -1)):
            errors.append(f"integrated manifest byte size mismatch: {key}")
        integrated_manifest_checked += 1
    analytics_manifest_checked = 0
    for key, record in analytics_manifest.get("outputs", {}).items():
        path = runtime_base / str(record.get("relative_path", ""))
        if not path.is_file():
            errors.append(f"analytics manifest output missing: {key}")
            continue
        if sha256_file(path) != record.get("sha256"):
            errors.append(f"analytics manifest sha256 mismatch: {key}")
        if int(path.stat().st_size) != int(record.get("bytes", -1)):
            errors.append(f"analytics manifest byte size mismatch: {key}")
        analytics_manifest_checked += 1
    for key, record in analytics_manifest.get("source_inputs", {}).items():
        path = runtime_base / str(record.get("relative_path", ""))
        if not path.is_file():
            errors.append(f"analytics manifest source input missing: {key}")
            continue
        if sha256_file(path) != record.get("sha256"):
            errors.append(f"analytics manifest source input sha256 mismatch: {key}")
    if integrated_manifest.get("validation", {}).get("status") != "passed":
        errors.append("integrated manifest validation status is not passed")
    expected_integrated_checks = 18 if phase6 else 16
    expected_analytics_checks = 11 if phase6 else 10
    if int(integrated_manifest.get("validation", {}).get("check_count", -1)) != expected_integrated_checks:
        errors.append(
            f"integrated manifest validation check_count is not {expected_integrated_checks}"
        )
    if int(integrated_manifest.get("validation", {}).get("failed_count", -1)) != 0:
        errors.append("integrated manifest validation failed_count is not 0")
    if analytics_manifest.get("validation", {}).get("status") != "passed":
        errors.append("analytics manifest validation status is not passed")
    if int(analytics_manifest.get("validation", {}).get("check_count", -1)) != expected_analytics_checks:
        errors.append(
            f"analytics manifest validation check_count is not {expected_analytics_checks}"
        )
    if int(analytics_manifest.get("validation", {}).get("failed_count", -1)) != 0:
        errors.append("analytics manifest validation failed_count is not 0")
    if phase6:
        if integrated_manifest.get("schema_version") != "2.0":
            errors.append("Phase 6 integrated manifest schema_version is not 2.0")
        if analytics_manifest.get("schema_version") != "2.0":
            errors.append("Phase 6 analytics manifest schema_version is not 2.0")
        correction = integrated_manifest.get("sentinel2_correction")
        if not isinstance(correction, dict):
            errors.append("Phase 6 integrated manifest missing sentinel2_correction provenance")
        else:
            if correction.get("status") != "applied_metadata_verified_boa_add_offset":
                errors.append("Phase 6 sentinel2_correction status mismatch")
            if correction.get("metadata_scene_count") != 62 or correction.get("manifest_scene_count") != 62:
                errors.append("Phase 6 sentinel2_correction scene counts are not 62")
            if correction.get("offset_applied_scene_count") != 52 or correction.get("no_offset_scene_count") != 10:
                errors.append("Phase 6 sentinel2_correction offset counts are not 52/10")
            if correction.get("metadata_snapshot_sha256") != PHASE6_METADATA_SHA256:
                errors.append("Phase 6 sentinel2_correction metadata snapshot SHA-256 mismatch")
        analytics_correction = analytics_manifest.get("sentinel2_correction")
        if not isinstance(analytics_correction, dict):
            errors.append("Phase 6 analytics manifest missing sentinel2_correction provenance")
        elif isinstance(correction, dict) and analytics_correction.get("status") != correction.get("status"):
            errors.append("Phase 6 analytics correction provenance does not match integrated provenance")
        integrated_validation = json.loads(
            (config.integrated_dir / "validation_report.json").read_text(encoding="utf-8")
        )
        if not integrated_validation.get("passed"):
            errors.append("Phase 6 integrated validation report is not passed")
        if integrated_validation.get("validation") != "phase6_corrected_sentinel2_integrated_model":
            errors.append("Phase 6 integrated validation report label mismatch")
        if int(integrated_validation.get("check_count", -1)) != 18 or int(
            integrated_validation.get("failed_count", -1)
        ) != 0:
            errors.append("Phase 6 integrated validation report is not 18/18 checks with 0 failures")
    analytics_validation = json.loads(
        (config.analytics_dir / "validation_report.json").read_text(encoding="utf-8")
    )
    if not analytics_validation.get("passed"):
        errors.append("Phase 4 validation report is not passed")
    if phase6 and analytics_validation.get("validation") != "phase6_corrected_sentinel2_analytics":
        errors.append("Phase 6 analytics validation report label mismatch")
    if int(analytics_validation.get("check_count", -1)) != expected_analytics_checks or int(
        analytics_validation.get("failed_count", -1)
    ) != 0:
        errors.append(
            f"analytics validation report is not {expected_analytics_checks}/{expected_analytics_checks} checks with 0 failures"
        )
    if phase6:
        check_id = "phase6_corrected_runtime_outputs_unchanged"
        description = (
            "All 42 approved Phase 6 corrected-Sentinel-2 runtime outputs match the recorded Phase 6 runtime snapshot and manifest SHA-256/byte-size records; integrated and analytics validation reports remain passed 18/18 and 11/11 and carry correction provenance"
        )
    else:
        check_id = "phase3_phase4_runtime_outputs_unchanged"
        description = "All 42 approved Phase 3/4 runtime outputs match the recorded Phase 5 runtime snapshot and manifest SHA-256/byte-size records; both prior validation reports remain passed"
    _add(
        checks,
        check_id,
        description,
        not errors,
        {
            "errors": errors,
            "runtime_output_count": len(actual),
            "integrated_count": len(integrated_actual),
            "analytics_count": len(analytics_actual),
            "snapshot_file_count": len(expected),
            "snapshot_path": str(snapshot_path),
            "integrated_manifest_outputs_checked": integrated_manifest_checked,
            "analytics_manifest_outputs_checked": analytics_manifest_checked,
            "integrated_validation": integrated_manifest.get("validation"),
            "analytics_validation": analytics_manifest.get("validation"),
        },
    )
    return {
        "file_count": len(actual),
        "files": [
            {
                "relative_path": relative,
                "bytes": item["bytes"],
                "sha256": item["sha256"],
            }
            for relative, item in sorted(actual.items())
        ],
    }


def _validate_preservation(
    config: AnalyticsConfig,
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
    if current_manifest_sha != EXPECTED_BASELINE_MANIFEST_SHA256:
        errors.append("Phase 2 baseline manifest does not match the approved Phase 5 hash")
    phase6 = _is_phase6_config(config)
    if phase6 and config.base.approved_new_output_prefixes:
        expected_prefixes = list(config.base.approved_runtime_prefixes)
    elif config.base.approved_new_output_prefixes:
        expected_prefixes = list(config.base.approved_runtime_prefixes)
    else:
        expected_prefixes = []
        for path in [config.integrated_dir, config.analytics_dir]:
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
    if phase6:
        expected_new_count = PHASE6_EXPECTED_NEW_RUNTIME_FILES
        reported_new_files = int(comparison["new_files_total"])
        reported_expected_new_files = int(comparison["expected_new_files"])
        if reported_new_files != expected_new_count:
            errors.append(
                f"runtime new files {reported_new_files} != {expected_new_count}"
            )
        if reported_expected_new_files != expected_new_count:
            errors.append(
                f"expected runtime new files {reported_expected_new_files} != {expected_new_count}"
            )
        required_prefixes = {
            f"growers/{config.grower_slug}/farms/{config.farm_slug}/derived/{subdir}/"
            for subdir in ["integrated", "analytics", "integrated-v2", "analytics-v2"]
        }
        missing_prefixes = sorted(required_prefixes - set(comparison["expected_new_prefixes"]))
        if missing_prefixes:
            errors.append(f"approved runtime prefixes missing: {missing_prefixes}")
    else:
        # Legacy validation keeps counting the 42 Phase 3/4 outputs while allowing
        # separately versioned Phase 6 outputs under the other approved prefixes.
        legacy_prefixes = tuple(
            path.resolve().relative_to(config.runtime_base.resolve()).as_posix().rstrip("/") + "/"
            for path in [config.integrated_dir, config.analytics_dir]
        )
        legacy_new_files = [
            relative
            for relative in comparison.get("new_files", [])
            if any(relative.startswith(prefix) for prefix in legacy_prefixes)
        ]
        expected_new_count = EXPECTED_RUNTIME_OUTPUT_COUNT
        reported_new_files = len(legacy_new_files)
        reported_expected_new_files = len(legacy_new_files)
        if reported_new_files != expected_new_count:
            errors.append(
                f"runtime new files {reported_new_files} != {expected_new_count}"
            )
        if reported_expected_new_files != expected_new_count:
            errors.append(
                f"expected runtime new files {reported_expected_new_files} != {expected_new_count}"
            )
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
        "prior_assignments_and_baseline_preserved",
        (
            "Phase 2 baseline manifest is unchanged, all 10,584 baseline runtime files are preserved, no unexpected runtime files exist, the 42 approved Phase 3/4 outputs and 42 separately versioned Phase 6 corrected outputs (84 total) are the only new runtime files, and Assignment 3 ia-r3 artifacts remain"
            if phase6
            else "Phase 2 baseline manifest is unchanged, all 10,584 baseline runtime files are preserved, no unexpected runtime files exist, the 42 approved Phase 3/4 runtime outputs are the only new runtime files, and Assignment 3 ia-r3 artifacts remain"
        ),
        not errors,
        {
            "errors": errors,
            "baseline_manifest_sha256": current_manifest_sha,
            "expected_manifest_sha256": expected_manifest_sha,
            "baseline_file_count": comparison["baseline_file_count"],
            "baseline_files_changed": comparison["baseline_files_changed"],
            "baseline_files_missing": comparison["baseline_files_missing"],
            "new_files_total": reported_new_files,
            "expected_new_files": reported_expected_new_files,
            "all_approved_new_files_total": comparison["new_files_total"],
            "unexpected_new_files": comparison["unexpected_new_files"][:20],
            "expected_new_prefixes": comparison["expected_new_prefixes"],
            "verification_mode": comparison["verification_mode"],
            "sha256_recomputed_count": comparison["sha256_recomputed_count"],
            "assignment3_ia_r3_artifacts_present": all(prior_artifacts),
        },
    )
    return comparison


def _load_data(config: AnalyticsConfig) -> DashboardData:
    clear_dashboard_cache()
    return load_dashboard_data(
        data_root=config.runtime_base.parent,
        grower_slug=config.grower_slug,
        farm_slug=config.farm_slug,
        data_version=_dashboard_data_version(config),
    )


def _validate_scope_and_filters(
    config: AnalyticsConfig,
    data: DashboardData,
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    expected_fields = sorted(
        config.expected_field_ids,
        key=lambda value: tuple(
            int(part) if part.isdigit() else part
            for part in re.split(r"(\d+)", value)
        ),
    )
    fields = field_slugs(data)
    years = year_values(data)
    if fields != expected_fields:
        errors.append(f"field list mismatch: {fields}")
    if years != list(config.years):
        errors.append(f"year list mismatch: {years}")
    checks_expected = {
        "field_overview": (data.field_overview, 10),
        "field_year_master": (data.field_year_master, 50),
        "daily_weather": (data.daily_weather, 18260),
        "ndvi_observations": (data.ndvi_observations, 863),
        "soil_properties": (data.soil_properties, 1838),
        "data_coverage_by_field_year": (data.data_coverage_by_field_year, 50),
    }
    for name, (frame, expected) in checks_expected.items():
        if len(frame) != expected:
            errors.append(f"{name} rows {len(frame)} != {expected}")
    if len(data.field_master_geojson.get("features", [])) != 10:
        errors.append("field GeoJSON feature count is not 10")
    if data.paths.grower_slug != config.grower_slug:
        errors.append("grower slug mismatch")
    if data.paths.farm_slug != config.farm_slug:
        errors.append("farm slug mismatch")

    if ALL_FIELDS_LABEL not in {"All fields"}:
        errors.append("all-fields label missing")
    # Field and year filter behavior across every view.
    for field in ["ia-r1", "ia-r8", "ia-r10"]:
        if validate_field_filter(data, field) != field:
            errors.append(f"field filter validation failed for {field}")
        if len(field_overview_scope(data, field)) != 1:
            errors.append(f"overview scope rows for {field} != 1")
        if len(weather_metrics_scope(data, field, None)) != 5:
            errors.append(f"weather metric rows for {field} != 5")
        if len(ndvi_summary_scope(data, "sentinel", field, None)) != 5:
            errors.append(f"sentinel summary rows for {field} != 5")
        if len(ndvi_summary_scope(data, "landsat", field, None)) != 5:
            errors.append(f"landsat summary rows for {field} != 5")
        if len(coverage_scope(data, field, None)) != 5:
            errors.append(f"coverage rows for {field} != 5")
        if len(ndvi_historical_scope(data, "landsat", field, 2024)) != 1:
            errors.append(f"historical NDVI rows for {field}/2024 != 1")
        if len(select_insights(data, field)) < 13:
            errors.append(f"insights for {field} < 13")
    if len(field_overview_scope(data, None)) != 10:
        errors.append("all-fields overview rows != 10")
    if len(weather_metrics_scope(data, None, 2024)) != 10:
        errors.append("year-filtered weather metric rows != 10")
    if len(coverage_scope(data, None, 2025)) != 10:
        errors.append("year-filtered coverage rows != 10")
    if len(annual_crop_series(data, "ia-r1")) != 5:
        errors.append("annual crop series for ia-r1 != 5 rows")
    for bad_field in ["ia-r99", "story-east-farm", ""]:
        if bad_field == "":
            continue
        try:
            validate_field_filter(data, bad_field)
            errors.append(f"unknown field filter did not raise: {bad_field}")
        except InputValidationError:
            pass
    try:
        resolve_dashboard_paths(
            data_root=config.runtime_base.parent, farm_slug="missing-farm"
        )
        errors.append("missing farm path did not raise")
    except InputValidationError:
        pass
    _add(
        checks,
        "dashboard_scope_and_filters",
        "Dashboard loads exact 10 fields, 5 years, 50 field-years, 863 NDVI observations, 1,838 soil rows, and 50 coverage rows; grower/farm/field/year filters, all-fields option, and invalid-filter rejection work across every view",
        not errors,
        {
            "errors": errors,
            "fields": fields,
            "years": years,
            "field_year_count": int(len(data.field_year_master)),
        },
    )


def _validate_overview_crop_rotation(
    data: DashboardData,
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    overview = overview_metrics(data, None)
    if int(overview["field_count"]) != 10:
        errors.append("overview field count != 10")
    if int(overview["field_year_count"]) != 50:
        errors.append("overview field-year count != 50")
    if abs(float(overview["total_area_acres"]) - 3178.518426) > 1e-4:
        errors.append(f"overview total acres {overview['total_area_acres']}")
    if abs(float(overview["total_area_ha"]) - 1286.30077) > 1e-4:
        errors.append(f"overview total ha {overview['total_area_ha']}")
    if overview["smallest_field_slug"] != "ia-r6" or overview["largest_field_slug"] != "ia-r1":
        errors.append("overview smallest/largest field mismatch")
    r1 = overview_metrics(data, "ia-r1")
    if int(r1["field_count"]) != 1 or abs(float(r1["total_area_acres"]) - 536.895492) > 1e-4:
        errors.append("single-field overview mismatch")
    if int(r1["field_year_count"]) != 5:
        errors.append("single-field field-year count != 5")

    crops = crop_distribution(data, None, None).set_index("crop_name")
    if int(crops.loc["Corn", "field_year_count"]) != 29 or int(
        crops.loc["Soybeans", "field_year_count"]
    ) != 21:
        errors.append("crop field-year counts mismatch")
    if abs(float(crops.loc["Corn", "area_share_pct"]) - 57.5015) > 1e-3:
        errors.append("corn area share mismatch")
    if abs(float(crops.loc["Soybeans", "area_share_pct"]) - 42.4985) > 1e-3:
        errors.append("soybean area share mismatch")
    if abs(float(crop_distribution(data, None, None)["area_share_pct"].sum()) - 100.0) > 1e-6:
        errors.append("all-years crop area shares do not sum to 100")
    crops_2025 = crop_distribution(data, None, 2025).set_index("crop_name")
    if int(crops_2025.loc["Corn", "field_count"]) != 8 or int(
        crops_2025.loc["Soybeans", "field_count"]
    ) != 2:
        errors.append("2025 crop field counts mismatch")
    if abs(float(crops_2025.loc["Corn", "area_share_pct"]) - 82.16614) > 1e-3:
        errors.append("2025 corn area share mismatch")
    annual = annual_crop_series(data, None)
    if sorted(annual["year"].astype(int).unique().tolist()) != [2021, 2022, 2023, 2024, 2025]:
        errors.append("annual crop years mismatch")
    if not (annual.groupby("year")["area_share_pct"].sum().round(6) == 100.0).all():
        errors.append("annual crop shares do not sum to 100 per year")

    rotation = rotation_summary(data, None)
    expected_rotation = {
        "transitions": 40,
        "changed": 33,
        "same": 7,
        "longest_same_crop_run": 4,
        "crop_changes_total": 33,
    }
    for key, value in expected_rotation.items():
        if int(rotation[key]) != value:
            errors.append(f"rotation {key} {rotation[key]} != {value}")
    if abs(float(rotation["change_pct"]) - 82.5) > 1e-9:
        errors.append("rotation change_pct mismatch")
    rotation_r1 = rotation_summary(data, "ia-r1")
    if (rotation_r1["transitions"], rotation_r1["changed"], rotation_r1["longest_same_crop_run"]) != (
        4,
        3,
        2,
    ):
        errors.append("ia-r1 rotation metrics mismatch")

    farm_insights = select_insights(data, None)
    if len(farm_insights) != 12 or set(farm_insights["scope"].astype(str)) != {"farm"}:
        errors.append("farm insights selection mismatch")
    field_insights = select_insights(data, "ia-r1")
    if len(field_insights) != 13:
        errors.append("field insights selection mismatch")
    if not any("soil" in str(cat) for cat in farm_insights["category"].astype(str).unique()):
        errors.append("farm insights missing soil category")
    _add(
        checks,
        "overview_crop_rotation_and_insights",
        "Farm overview acreage, field counts, crop composition, annual distribution, rotation metrics, and descriptive insight selection match the validated Phase 4 analytical outputs",
        not errors,
        {
            "errors": errors,
            "total_area_acres": overview["total_area_acres"],
            "total_area_ha": overview["total_area_ha"],
            "crop_field_year_counts": {
                "Corn": int(crops.loc["Corn", "field_year_count"]),
                "Soybeans": int(crops.loc["Soybeans", "field_year_count"]),
            },
            "rotation": rotation,
        },
    )


def _validate_weather(
    data: DashboardData,
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    summary = weather_summary(data, None, 2025)
    expected = {
        "precip_total_mm": 712.70015,
        "mean_temp_c": 19.18455,
        "gdd_total_c_day": 1729.755,
        "heavy_precip_days": 8.0,
        "hot_days_ge_30c": 25.0,
        "extreme_heat_days_ge_35c": 0.0,
        "frost_days_le_0c": 6.5,
    }
    if int(summary.get("field_count", -1)) != 10 or int(
        summary.get("field_year_rows", -1)
    ) != 10:
        errors.append("2025 weather summary scope mismatch")
    for key, value in expected.items():
        if summary.get(key) is None or abs(float(summary[key]) - value) > 1e-4:
            errors.append(f"2025 weather {key} {summary.get(key)} != {value}")
    weighted = summary.get("acreage_weighted") or {}
    if abs(float(weighted.get("precip_total_mm", float("nan"))) - 712.6395) > 1e-4:
        errors.append("2025 acreage-weighted precipitation mismatch")
    period = weather_summary(data, None, None)
    if int(period.get("field_year_rows", -1)) != 50:
        errors.append("period weather summary rows != 50")
    if abs(float(period.get("precip_total_mm", float("nan"))) - 515.72021) > 1e-4:
        errors.append("period field-count precipitation mismatch")
    if abs(
        float((period.get("acreage_weighted") or {}).get("precip_total_mm", float("nan")))
        - 515.7758
    ) > 1e-4:
        errors.append("period acreage-weighted precipitation mismatch")
    r1 = weather_summary(data, "ia-r1", 2025)
    if int(r1.get("field_count", -1)) != 1 or abs(
        float(r1.get("precip_total_mm", float("nan"))) - 713.8801
    ) > 1e-4:
        errors.append("ia-r1 2025 precipitation mismatch")
    if abs(float(r1.get("gdd_total_c_day", float("nan"))) - 1705.6598) > 1e-3:
        errors.append("ia-r1 2025 GDD mismatch")
    if r1.get("acreage_weighted") is not None:
        errors.append("single-field weather summary should not have acreage weighting")

    daily = daily_weather_aggregate(data, None, 2025)
    if len(daily) != 365:
        errors.append(f"2025 daily aggregate rows {len(daily)} != 365")
    if daily["date"].min() != pd.Timestamp("2025-01-01") or daily["date"].max() != pd.Timestamp(
        "2025-12-31"
    ):
        errors.append("2025 daily aggregate date range mismatch")
    if not (daily["field_count"] == 10).all():
        errors.append("daily aggregate field count is not 10 for all days")
    if len(daily_weather_aggregate(data, None, None)) != 1826:
        errors.append("all-year daily aggregate rows != 1826")
    # Daily T2M mean matches Phase 3 field rows, not the capped GDD tmean_c.
    field_daily = data.daily_weather[
        (data.daily_weather["field_slug"].astype(str) == "ia-r1")
        & (data.daily_weather["year"].astype(int) == 2021)
        & (data.daily_weather["in_growing_season"].fillna(False).astype(bool))
    ]
    if abs(float(field_daily["T2M"].mean()) - 19.960054296174864) > 1e-6:
        errors.append("daily T2M growing-season mean changed")
    if abs(float(field_daily["tmean_c"].mean()) - 20.034371466967215) > 1e-6:
        errors.append("daily tmean_c growing-season mean changed")

    events = event_days_scope(data, None, None)
    if len(events) != 3425:
        errors.append(f"weather event rows {len(events)} != 3425")
    if not events["in_growing_season"].fillna(False).astype(bool).all():
        errors.append("weather event rows include outside-season days")
    yearly = weather_yearly(data, None)
    if len(yearly) != 5:
        errors.append("weather yearly summary rows != 5")
    if abs(float(yearly.loc[yearly["year"] == 2025, "precip_total_mm"].iloc[0]) - 712.70015) > 1e-4:
        errors.append("weather yearly 2025 precipitation mismatch")

    # Charts are labeled NASA POWER grid-cell, not field observations.
    precip_fig = weather_precip_chart(daily, 2025)
    temp_fig = weather_temp_chart(daily, 2025)
    if "NASA POWER grid-cell" not in precip_fig.layout.title.text:
        errors.append("precipitation chart missing NASA POWER grid-cell label")
    if "NASA POWER grid-cell" not in temp_fig.layout.title.text:
        errors.append("temperature chart missing NASA POWER grid-cell label")
    if len(weather_gdd_chart(daily, 2025).data) != 1:
        errors.append("GDD chart trace count mismatch")
    if len(weather_event_chart(yearly, 2025).data) != 4:
        errors.append("weather event chart trace count mismatch")
    if len(
        weather_historical_chart(
            yearly, "precip_total_mm", "Seasonal precipitation", "mm", 2025
        ).data
    ) != 1:
        errors.append("weather historical chart trace count mismatch")
    app_text = (SKILL_ROOT / "app.py").read_text(encoding="utf-8")
    if "NASA POWER grid-cell" not in app_text:
        errors.append("app missing NASA POWER grid-cell disclosure")
    if "full calendar year" not in app_text or "growing-season window" not in app_text:
        errors.append("app missing calendar-year vs growing-season clarification")
    _add(
        checks,
        "weather_climate_views",
        "Weather summary cards, acreage-weighted comparisons, full-calendar daily charts, cumulative GDD, extreme-event days, and historical comparisons match validated Phase 4 metrics and identify NASA POWER grid-cell data",
        not errors,
        {
            "errors": errors,
            "weather_2025_field_count_mean": {
                key: summary.get(key) for key in expected
            },
            "weather_2025_acreage_weighted": weighted,
            "daily_rows_2025": int(len(daily)),
            "event_day_rows": int(len(events)),
        },
    )


def _validate_ndvi_and_audit(
    data: DashboardData,
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    phase6 = data.data_version == DATA_VERSION_PHASE6
    audit = ndvi_audit_for_data(data)
    if phase6:
        if audit.get("status") != "corrected_metadata_verified_boa_add_offset":
            errors.append("Phase 6 NDVI audit status mismatch")
        for key, expected in {
            "sentinel_2_peak_mean_reported": 0.673313,
            "sentinel_2_peak_mean_offset_corrected": 0.875092,
            "landsat_peak_mean_reported": 0.901882,
            "sentinel_2_2021_peak_mean": 0.882534,
            "sentinel_2_2022_plus_reported_peak_mean": 0.621007,
            "sentinel_2_2022_plus_corrected_peak_mean": 0.873231,
        }.items():
            if abs(float(audit.get(key, float("nan"))) - expected) > 1e-6:
                errors.append(f"Phase 6 audit {key} mismatch")
        verified_checks = " ".join(audit["verified_checks"]).lower()
        for phrase in [
            "source scene metadata",
            "62",
            "baseline",
            "-1000 dn",
            "no offset",
            "double-correction",
            "nearest-neighbor",
            "ia-r8 2024",
            "0.1713",
            "0.1891",
            "0.2299",
            "0.8506-0.9129",
            "no original raster",
            "derived/integrated-v2",
        ]:
            if phrase not in verified_checks:
                errors.append(f"Phase 6 audit verified checks missing phrase: {phrase}")
    else:
        if audit.get("status") != "verified_scaling_artifact_in_sentinel_2":
            errors.append("NDVI audit status mismatch")
        if abs(float(audit["sentinel_2_peak_mean_reported"]) - 0.6733) > 1e-4:
            errors.append("audit Sentinel reported peak mean mismatch")
        if abs(float(audit["sentinel_2_peak_mean_offset_corrected"]) - 0.8751) > 1e-4:
            errors.append("audit Sentinel corrected peak mean mismatch")
        if abs(float(audit["landsat_peak_mean_reported"]) - 0.9019) > 1e-4:
            errors.append("audit Landsat peak mean mismatch")
        if abs(float(audit["sentinel_2_2021_peak_mean"]) - 0.8825) > 1e-4:
            errors.append("audit Sentinel 2021 peak mean mismatch")
        for year in ["2021", "2023", "2024"]:
            record = audit["same_date_landsat_minus_sentinel"].get(year, {})
            if int(record.get("rows", 0)) <= 0:
                errors.append(f"audit same-date overlap missing for {year}")
            if float(record.get("reported", 0.0)) <= 0.0:
                errors.append(f"audit same-date reported difference missing for {year}")
        if float(audit["same_date_landsat_minus_sentinel"]["2023"]["reported"]) <= float(
            audit["same_date_landsat_minus_sentinel"]["2023"]["offset_corrected"]
        ):
            errors.append("audit 2023 offset correction does not reduce sensor difference")
        verified_checks = " ".join(audit["verified_checks"]).lower()
        for phrase in [
            "scaling",
            "cloud",
            "valid-pixel",
            "seasonal",
            "0.0000275",
            "-1000 dn",
            "no phase 3",
            "apr 1-sep 30",
            "0.80",
        ]:
            if phrase not in verified_checks:
                errors.append(f"audit verified checks missing phrase: {phrase}")

    sentinel = ndvi_summary(data, "sentinel", None, None)
    landsat = ndvi_summary(data, "landsat", None, None)
    if sentinel["valid_field_count"] != 10 or sentinel["valid_field_year_count"] != 50:
        errors.append("Sentinel summary valid counts mismatch")
    if sentinel["eligible_observations"] != 282:
        errors.append("Sentinel eligible observation count != 282")
    expected_sentinel_mean = 0.87509164 if phase6 else 0.6733127
    if abs(float(sentinel["mean_peak_ndvi"]) - expected_sentinel_mean) > 1e-6:
        errors.append("Sentinel mean peak NDVI mismatch")
    if phase6:
        sentinel_summary = ndvi_summary_scope(data, "sentinel", None, None)
        mean_2021 = float(
            sentinel_summary.loc[sentinel_summary["year"].astype(int) == 2021, "peak_ndvi"].mean()
        )
        mean_2022_plus = float(
            sentinel_summary.loc[sentinel_summary["year"].astype(int) >= 2022, "peak_ndvi"].mean()
        )
        if abs(mean_2021 - 0.882534) > 1e-6:
            errors.append("Phase 6 Sentinel 2021 mean peak NDVI mismatch")
        if abs(mean_2022_plus - 0.873231) > 1e-6:
            errors.append("Phase 6 Sentinel 2022+ mean peak NDVI mismatch")
    if sentinel["missing_fields"]:
        errors.append("Sentinel missing fields should be empty")
    if landsat["valid_field_count"] != 9 or landsat["valid_field_year_count"] != 45:
        errors.append("Landsat summary valid counts mismatch")
    if landsat["eligible_observations"] != 219:
        errors.append("Landsat eligible observation count != 219")
    if abs(float(landsat["mean_peak_ndvi"]) - 0.901882422222) > 1e-6:
        errors.append("Landsat mean peak NDVI mismatch")
    if landsat["missing_fields"] != ["ia-r8"]:
        errors.append("Landsat missing fields should be exactly ia-r8")
    if landsat["data_status_counts"].get("no_eligible_in_season_observations") != 5:
        errors.append("Landsat missing field-year status count != 5")

    r8_landsat = ndvi_summary(data, "landsat", "ia-r8", 2024)
    if r8_landsat["valid_field_year_count"] != 0 or r8_landsat["mean_peak_ndvi"] is not None:
        errors.append("ia-r8 2024 Landsat should be explicitly missing")
    if r8_landsat["data_status_counts"] != {"no_eligible_in_season_observations": 1}:
        errors.append("ia-r8 2024 Landsat missing status mismatch")

    # Sensor-separated eligible observations: actual dates only, no interpolation.
    for sensor, expected_count in [("sentinel", 282), ("landsat", 219)]:
        obs = ndvi_observations_scope(data, sensor, None, None)
        if len(obs) != expected_count:
            errors.append(f"{sensor} eligible observation rows {len(obs)} != {expected_count}")
        if set(obs["sensor"].astype(str)) != {sensor}:
            errors.append(f"{sensor} observation scope mixes sensors")
        if not obs["in_growing_season"].fillna(False).astype(bool).all():
            errors.append(f"{sensor} eligible observations include outside-season rows")
        if not (obs["quality_flag"].astype(str) == "ok").all():
            errors.append(f"{sensor} eligible observations include non-ok quality flags")
        if not obs["scene_date"].dt.month.between(4, 9).all():
            errors.append(f"{sensor} eligible observation dates outside Apr 1-Sep 30")
        if obs.duplicated(["field_slug", "scene_date"]).any():
            errors.append(f"{sensor} has duplicate field/date observations")
        if not (obs["scene_date"].dt.year == obs["year"].astype(int)).all():
            errors.append(f"{sensor} scene year mismatch")
        seasonal_fig = ndvi_seasonal_chart(obs, sensor, None, None)
        if len(seasonal_fig.data) < 2:
            errors.append(f"{sensor} seasonal chart missing traces")
        single = ndvi_seasonal_chart(
            ndvi_observations_scope(data, sensor, "ia-r1", 2024),
            sensor,
            "ia-r1",
            2024,
        )
        if len(single.data) < 1:
            errors.append(f"{sensor} single field-year seasonal chart missing")
        heat = ndvi_heatmap(ndvi_summary_scope(data, sensor, None, None), sensor, 2024)
        if heat.data[0].type != "heatmap":
            errors.append(f"{sensor} heatmap type mismatch")
    if len(ndvi_observations_scope(data, "landsat", None, None, eligible_only=False)) != 413:
        errors.append("Landsat preserved observation count != 413")
    if len(ndvi_observations_scope(data, "sentinel", None, None, eligible_only=False)) != 450:
        errors.append("Sentinel preserved observation count != 450")
    try:
        ndvi_summary(data, "combined", None, None)
        errors.append("combined NDVI sensor was accepted")
    except InputValidationError:
        pass
    if "ndvi_combined" in map_metric_options() or "ndvi_combined" in map_metric_options():
        errors.append("combined NDVI map metric exists")

    # Audit/correction evidence must be documented in docs and surfaced in the UI.
    audit_doc = (SKILL_ROOT / "docs" / "NDVI_AUDIT.md").read_text(encoding="utf-8")
    doc_tokens = [
        "0.6733",
        "0.8751",
        "0.9019",
        "0.8825",
        "-1000",
        "2022-01-25",
        "04.00",
        "0.0000275",
        "-0.2",
        "0.80",
        "Apr 1",
        "Sep 30",
        "ia-r8",
        "Landsat",
        "Sentinel-2",
        "not modified",
        "no Phase 3",
    ]
    if phase6:
        doc_tokens.extend(
            [
                "Phase 6",
                "integrated-v2",
                "analytics-v2",
                "0.875092",
                "0.2299",
                "metadata",
                "sentinel2_scene_metadata.json",
            ]
        )
    for token in doc_tokens:
        if token not in audit_doc:
            errors.append(f"NDVI_AUDIT.md missing evidence token: {token}")
    app_text = (SKILL_ROOT / "app.py").read_text(encoding="utf-8")
    if "NDVI scaling audit" not in app_text:
        errors.append("app missing NDVI scaling audit callout")
    if "documented before displaying Landsat" not in app_text:
        errors.append("app missing pre-Landsat audit statement")
    if "BOA_ADD_OFFSET" not in app_text:
        errors.append("app missing BOA_ADD_OFFSET explanation")
    if app_text.index("NDVI scaling audit") > app_text.index('"Sensor view (kept separate)"'):
        errors.append("NDVI scaling audit appears after sensor view")
    if "Sentinel-2" not in app_text or "Landsat" not in app_text:
        errors.append("app missing sensor labels")
    if phase6:
        for phrase in [
            "Phase 6 corrected",
            "derived/integrated-v2",
            "derived/analytics-v2",
            "ia-r8 2024",
            "No original output was modified",
        ]:
            if phrase not in app_text:
                errors.append(f"Phase 6 app missing correction statement: {phrase}")
    _add(
        checks,
        "ndvi_sensor_separation_and_scaling_audit",
        (
            "Phase 6 NDVI views keep Sentinel-2 and Landsat strictly separate, use eligible Apr 1-Sep 30 actual observation dates, leave ia-r8 Landsat missing, display metadata-verified corrected Sentinel-2 values, retain the low ia-r8 2024 observations, and document correction provenance before displaying Landsat"
            if phase6
            else "NDVI views keep Sentinel-2 and Landsat strictly separate, use eligible Apr 1-Sep 30 actual observation dates, leave ia-r8 Landsat missing, and document the verified Sentinel-2 BOA_ADD_OFFSET scaling artifact before displaying Landsat"
        ),
        not errors,
        {
            "errors": errors,
            "sentinel_mean_peak_ndvi": sentinel["mean_peak_ndvi"],
            "landsat_mean_peak_ndvi": landsat["mean_peak_ndvi"],
            "sentinel_valid_field_years": sentinel["valid_field_year_count"],
            "landsat_valid_field_years": landsat["valid_field_year_count"],
            "landsat_missing_fields": landsat["missing_fields"],
            "eligible_observations": {
                "sentinel": sentinel["eligible_observations"],
                "landsat": landsat["eligible_observations"],
            },
            "audit_status": audit["status"],
        },
    )


def _validate_map_and_soil(
    data: DashboardData,
    checks: list[dict[str, Any]],
) -> tuple[None, None]:
    # Map layers
    map_errors: list[str] = []
    all_fields = field_slugs(data)
    options = map_metric_options()
    if len(options) != 11 or len(set(options)) != 11:
        map_errors.append(f"map metric option count {len(options)} != 11 unique")
    overview = field_overview_scope(data, None)
    geojson = data.field_master_geojson
    if len(geojson.get("features", [])) != 10:
        map_errors.append("GeoJSON feature count != 10")
    for key in options:
        for field_filter in [None, "ia-r1"]:
            for year_filter in [None, 2024]:
                metric = build_map_metric(data, key, field_filter, year_filter)
                if not set(metric.values).issubset(set(all_fields)):
                    map_errors.append(f"map {key} values outside field set")
                if set(metric.values) & set(metric.missing_fields):
                    map_errors.append(f"map {key} field both present and missing")
                if set(metric.values) | set(metric.missing_fields) != set(all_fields):
                    map_errors.append(f"map {key} does not cover all fields")
                fig = map_figure(
                    geojson,
                    metric,
                    overview,
                    selected_field=field_filter,
                )
                if not fig.data or fig.data[0].type != "choroplethmap":
                    map_errors.append(f"map figure for {key} missing choropleth")
                if metric.missing_fields and "Missing data" not in [
                    trace.name for trace in fig.data
                ]:
                    map_errors.append(f"map figure for {key} missing grey missing trace")
                if field_filter is not None and fig.layout.map.zoom != 12.4:
                    map_errors.append(f"map focus zoom not applied for {key}/{field_filter}")
    landsat_all = build_map_metric(data, "ndvi_landsat", None, None)
    if landsat_all.missing_fields != ["ia-r8"] or len(landsat_all.values) != 9:
        map_errors.append("Landsat all-years map missing handling mismatch")
    landsat_2024 = build_map_metric(data, "ndvi_landsat", None, 2024)
    if landsat_2024.missing_fields != ["ia-r8"] or len(landsat_2024.values) != 9:
        map_errors.append("Landsat 2024 map missing handling mismatch")
    sentinel_all = build_map_metric(data, "ndvi_sentinel", None, None)
    if len(sentinel_all.values) != 10:
        map_errors.append("Sentinel map values mismatch")
    if data.data_version == DATA_VERSION_PHASE6:
        sentinel_caveat = sentinel_all.caveat.lower()
        if "phase 6 corrected" not in sentinel_caveat or "ia-r8" not in sentinel_caveat:
            map_errors.append("Phase 6 Sentinel map caveat mismatch")
    elif "scaling audit" not in sentinel_all.caveat.lower():
        map_errors.append("Sentinel map caveat mismatch")
    if "verified" not in landsat_all.caveat.lower():
        map_errors.append("Landsat map caveat missing verification note")
    crop_2024 = build_map_metric(data, "crop", None, 2024)
    if not crop_2024.categorical or crop_2024.label != "Crop in 2024":
        map_errors.append("crop map categorical/selected year mismatch")
    if crop_2024.display.get("ia-r1") != "Corn (2024)" or crop_2024.display.get("ia-r2") != "Soybeans (2024)":
        map_errors.append("crop map display values mismatch")
    crop_latest = build_map_metric(data, "crop", None, None)
    if crop_latest.label != "Crop in 2025" or "latest year 2025" not in crop_latest.period_note:
        map_errors.append("crop all-years map latest-year label mismatch")
    size = build_map_metric(data, "size", None, None)
    if abs(float(size.values["ia-r1"]) - 536.895492) > 1e-4:
        map_errors.append("size map ia-r1 value mismatch")
    for key in [
        "ssurgo_ph",
        "ssurgo_om",
        "ssurgo_awc",
        "ssurgo_clay",
        "soilgrids_clay",
        "soilgrids_ph",
        "soilgrids_soc",
    ]:
        m2021 = build_map_metric(data, key, None, 2021)
        m2025 = build_map_metric(data, key, None, 2025)
        if m2021.values != m2025.values:
            map_errors.append(f"static soil map {key} changed with year filter")
        if "static" not in m2021.period_note.lower() or "no year dimension" not in m2021.period_note.lower():
            map_errors.append(f"static soil map {key} missing static note")
    app_text = (SKILL_ROOT / "app.py").read_text(encoding="utf-8")
    for label in [
        "Map color",
        "Focus field on map",
        "Map layer data table",
        "Missing data for this map layer",
        "Interactive field map",
    ]:
        if label not in app_text:
            map_errors.append(f"app missing map UI label: {label}")
    _add(
        checks,
        "interactive_map_layers_and_missing_data",
        "All 11 map layers build from the validated GeoJSON for all-fields and focused-field views; crop/size/NDVI/soil coloring, legends, units, static soil notes, and grey missing-field traces (including ia-r8 Landsat) work",
        not map_errors,
        {
            "errors": map_errors,
            "map_metric_count": len(options),
            "geojson_feature_count": len(geojson.get("features", [])),
            "landsat_missing_fields": landsat_all.missing_fields,
        },
    )

    # Soil
    soil_errors: list[str] = []
    ssurgo = soil_ssurgo_scope(data, None)
    if len(ssurgo) != 80 or ssurgo["property"].nunique() != 8:
        soil_errors.append("SSURGO field-property rows/property count mismatch")
    if set(ssurgo["soil_source"].astype(str)) != {"ssurgo"}:
        soil_errors.append("SSURGO scope contains another source")
    if not ssurgo["soil_is_static"].fillna(False).astype(bool).all():
        soil_errors.append("SSURGO rows not marked static")
    if ssurgo["annual_soil_values_included"].fillna(False).astype(bool).any():
        soil_errors.append("SSURGO rows mark annual values included")
    soilgrids = soilgrids_scope(data, None)
    if len(soilgrids) != 90 or soilgrids["property"].nunique() != 9:
        soil_errors.append("SoilGrids rows/property count mismatch")
    if set(soilgrids["soil_source"].astype(str)) != {"soilgrids_250m"}:
        soil_errors.append("SoilGrids scope contains another source")
    if not soilgrids["soil_is_static"].fillna(False).astype(bool).all():
        soil_errors.append("SoilGrids rows not marked static")
    if soilgrids["annual_soil_values_included"].fillna(False).astype(bool).any():
        soil_errors.append("SoilGrids rows mark annual values included")
    awc = data.soil_awc_availability.set_index("soil_source")
    if not bool(awc.loc["ssurgo", "awc_supported"]):
        soil_errors.append("SSURGO AWC should be supported")
    if bool(awc.loc["soilgrids_250m", "awc_supported"]):
        soil_errors.append("SoilGrids AWC should be unsupported")
    if "available_water_capacity_ratio" in set(soilgrids["property"].astype(str)):
        soil_errors.append("SoilGrids AWC rows should not exist")
    for frame_name, frame in [
        ("soil_ssurgo_field_property_summary", data.soil_ssurgo_field_property_summary),
        ("soil_ssurgo_depth_profile", data.soil_ssurgo_depth_profile),
        ("soil_ssurgo_map_unit_composition", data.soil_ssurgo_map_unit_composition),
        ("soil_ssurgo_drainage_summary", data.soil_ssurgo_drainage_summary),
        ("soil_ssurgo_drainage_farm_summary", data.soil_ssurgo_drainage_farm_summary),
        ("soilgrids_depth_profile", data.soilgrids_depth_profile),
        ("soilgrids_0_30cm_summary", data.soilgrids_0_30cm_summary),
        ("soil_farm_summary", data.soil_farm_summary),
    ]:
        if "year" in frame.columns:
            soil_errors.append(f"{frame_name} has a year column")
    ph_r1 = soil_ssurgo_scope(data, "ia-r1", "ph_1to1_water")
    if len(ph_r1) != 1 or abs(float(ph_r1["weighted_mean"].iloc[0]) - 6.671543) > 1e-5:
        soil_errors.append("ia-r1 SSURGO pH weighted mean mismatch")
    for field_filter in [None, "ia-r1", "ia-r2", "ia-r5", "ia-r6"]:
        drainage = soil_drainage_scope(data, field_filter)
        if drainage.empty:
            soil_errors.append(f"drainage scope empty for {field_filter}")
            continue
        fig = soil_drainage_chart(drainage, field_filter)
        share_sum = float(sum(fig.data[0].x))
        if abs(share_sum - 100.0) > 0.01:
            soil_errors.append(f"drainage chart shares sum {share_sum} for {field_filter}")
        if field_filter is not None:
            fraction_sum = float(drainage["map_unit_area_fraction_of_field"].sum())
            if abs(fraction_sum - 1.0) > 1e-4:
                soil_errors.append(
                    f"drainage field fractions sum {fraction_sum} for {field_filter}"
                )
    derived_farm = soil_drainage_scope(data, None)
    derived_fig = soil_drainage_chart(derived_farm, None)
    derived_shares = pd.DataFrame(
        {
            "drainage_class": list(derived_fig.data[0].y),
            "share_pct": list(derived_fig.data[0].x),
        }
    ).set_index("drainage_class")["share_pct"]
    farm_summary = data.soil_ssurgo_drainage_farm_summary.set_index("drainage_class")[
        "farm_area_share_map_unit_pct"
    ]
    for drainage_class, expected in farm_summary.items():
        if abs(float(derived_shares.get(drainage_class, float("nan"))) - float(expected)) > 0.01:
            soil_errors.append(f"drainage farm share mismatch for {drainage_class}")
    soil_ph_bar = soil_property_bar(
        soil_ssurgo_scope(data, None, "ph_1to1_water"),
        "weighted_mean",
        "SSURGO pH",
        "pH",
    )
    if len(soil_ph_bar.data) != 1:
        soil_errors.append("SSURGO soil property bar trace mismatch")
    for label in [
        "Static soil properties",
        "No composite soil-health score",
        "SoilGrids AWC",
        "soil_drainage_chart",
    ]:
        if label not in app_text:
            soil_errors.append(f"app missing soil UI label: {label}")
    _add(
        checks,
        "soil_static_source_separation_and_drainage",
        "Soil views keep SSURGO and SoilGrids separate by source/property/depth/unit/method, keep all soil values static, mark SoilGrids AWC unavailable, and show consistent field/farm drainage map-unit shares without a composite soil score",
        not soil_errors,
        {
            "errors": soil_errors,
            "ssurgo_rows": int(len(ssurgo)),
            "soilgrids_rows": int(len(soilgrids)),
            "drainage_classes": int(len(farm_summary)),
        },
    )
    return None, None


def _validate_coverage_and_read_only(
    config: AnalyticsConfig,
    data: DashboardData,
    checks: list[dict[str, Any]],
    runtime_snapshot: dict[str, Any],
) -> None:
    errors: list[str] = []
    coverage = coverage_scope(data, None, None)
    if len(coverage) != 50:
        errors.append(f"coverage rows {len(coverage)} != 50")
    if int(coverage["has_explicit_gap"].fillna(False).astype(bool).sum()) != 38:
        errors.append("explicit coverage gap count != 38")
    if int(coverage["landsat_in_season_coverage_gap"].fillna(False).astype(bool).sum()) != 19:
        errors.append("Landsat in-season coverage gap count != 19")
    if int(coverage["sentinel_in_season_coverage_gap"].fillna(False).astype(bool).sum()) != 0:
        errors.append("Sentinel in-season coverage gap count != 0")
    if len(coverage_scope(data, "ia-r8", 2024)) != 1:
        errors.append("ia-r8 2024 coverage row missing")
    notices_all = missing_notices_scope(data, None, None)
    if len(notices_all) != 119:
        errors.append(f"missing notices {len(notices_all)} != 119")
    if len(missing_notices_scope(data, None, 2024)) != 32:
        errors.append("2024 missing notices != 32")
    if len(missing_notices_scope(data, "ia-r8", None)) != 24:
        errors.append("ia-r8 missing notices != 24")
    phase6 = data.data_version == DATA_VERSION_PHASE6
    quality = data_quality_summary(data)
    expected_quality = {
        "validation_status": "passed",
        "check_count": PHASE6_ANALYTICS_CHECK_COUNT if phase6 else 10,
        "failed_count": 0,
        "field_count": 10,
        "field_year_count": 50,
        "weather_event_day_rows": 3425,
        "ndvi_observation_rows": 863,
        "missing_data_notice_rows": 119,
        "ndvi_sensors_separate": True,
        "soil_static_only": True,
        "preservation_preserved": True,
    }
    for key, value in expected_quality.items():
        if quality.get(key) != value:
            errors.append(f"quality summary {key} {quality.get(key)!r} != {value!r}")
    if phase6 and quality.get("sentinel2_correction_status") != "applied_metadata_verified_boa_add_offset":
        errors.append("Phase 6 quality summary missing sentinel2 correction status")
    app_text = (SKILL_ROOT / "app.py").read_text(encoding="utf-8")
    for phrase in [
        "Coverage, validation, and provenance",
        "Missing-data notice details",
        "Field-year coverage and explicit gaps",
        "NDVI scaling audit details",
        "Documented limitations",
        "use_container_width",
    ]:
        if phrase == "use_container_width":
            if phrase in app_text:
                errors.append("deprecated use_container_width remains in app.py")
        elif phrase not in app_text:
            errors.append(f"app missing coverage/provenance section: {phrase}")
    data_text = (SKILL_ROOT / "src" / "row_crop_dashboard" / "dashboard_data.py").read_text(
        encoding="utf-8"
    )
    charts_text = (
        SKILL_ROOT / "src" / "row_crop_dashboard" / "dashboard_charts.py"
    ).read_text(encoding="utf-8")
    write_pattern = re.compile(
        r"\b(?:write_text|write_bytes|to_csv|to_json|write_csv|write_json|json\.dump|mkdir|unlink|rmtree)\s*\("
    )
    for name, text in [
        ("app.py", app_text),
        ("dashboard_data.py", data_text),
        ("dashboard_charts.py", charts_text),
    ]:
        if write_pattern.search(text):
            errors.append(f"write call found in dashboard module {name}")
        for label, pattern in FORBIDDEN_CLAIM_PATTERNS:
            for line in text.splitlines():
                match = pattern.search(line)
                if match and not any(marker in line.lower() for marker in NEGATION_MARKERS):
                    errors.append(
                        f"unsupported {label} language in {name}: {line.strip()[:120]}"
                    )
                    break
    # Runtime snapshot must still match after loading data and building figures.
    runtime_base = config.runtime_base
    current = {
        item["relative_path"]: item for item in runtime_snapshot.get("files", [])
    }
    if len(current) != EXPECTED_RUNTIME_OUTPUT_COUNT:
        errors.append("runtime snapshot incomplete after dashboard reads")
    for relative, item in current.items():
        path = runtime_base / relative
        if not path.is_file():
            errors.append(f"runtime output disappeared after dashboard reads: {relative}")
            continue
        if sha256_file(path) != item["sha256"]:
            errors.append(f"runtime output changed after dashboard reads: {relative}")
    _add(
        checks,
        "coverage_provenance_and_read_only_guards",
        (
            "Phase 6 coverage/provenance views expose 38 explicit field-year gaps, 19 Landsat gaps, 119 missing-data notices, correction provenance/validation status, and minute-resolution timestamps; dashboard modules contain no runtime writes, deprecated width flags, or unsupported yield/recommendation/causal/risk/score claims, and versioned runtime outputs are unchanged after reads"
            if phase6
            else "Coverage/provenance views expose 38 explicit field-year gaps, 19 Landsat gaps, 119 missing-data notices, and validation status; dashboard modules contain no runtime writes, deprecated width flags, or unsupported yield/recommendation/causal/risk/score claims, and runtime outputs are unchanged after reads"
        ),
        not errors,
        {
            "errors": errors,
            "coverage_rows": int(len(coverage)),
            "explicit_gap_field_years": 38,
            "landsat_in_season_gap_field_years": 19,
            "missing_notice_rows": int(len(notices_all)),
            "data_quality_summary": quality,
        },
    )


def _validate_app_smoke(
    config: AnalyticsConfig,
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    try:
        from streamlit.testing.v1 import AppTest
    except Exception as exc:  # pragma: no cover - environment guard
        _add(
            checks,
            "streamlit_app_smoke_and_interactions",
            "Streamlit AppTest renders all six dashboard tabs, filters, sensor views, and missing-data interactions without exceptions",
            False,
            {"errors": [f"streamlit.testing unavailable: {exc}"]},
        )
        return
    phase6 = _is_phase6_config(config)
    previous_root = os.environ.get("DATA_PIPELINE_DATA_ROOT")
    previous_version = os.environ.get(DATA_VERSION_ENV_VAR)
    os.environ["DATA_PIPELINE_DATA_ROOT"] = str(config.runtime_base.parent)
    os.environ[DATA_VERSION_ENV_VAR] = _dashboard_data_version(config)
    try:
        at = AppTest.from_file(str(SKILL_ROOT / "app.py"), default_timeout=120)
        at.run()
        if [e.value for e in at.exception]:
            errors.append(f"default app exceptions: {[e.value for e in at.exception]}")
        if [e.value for e in at.error]:
            errors.append(f"default app errors: {[e.value for e in at.error]}")
        expected_tabs = [
            "Farm Overview",
            "Field Map",
            "Weather & Climate",
            "NDVI & Vegetation",
            "Soil Intelligence",
            "Coverage & Provenance",
        ]
        if [tab.label for tab in at.tabs] != expected_tabs:
            errors.append(f"tab labels mismatch: {[tab.label for tab in at.tabs]}")
        labels = {box.label: box for box in at.selectbox}
        for label in [
            "Grower",
            "Farm",
            "Field",
            "Year",
            "Map color",
            "Focus field on map",
            "SSURGO property",
            "SoilGrids 0-30 cm property",
        ]:
            if label not in labels:
                errors.append(f"missing sidebar/control selectbox: {label}")
        if len(at.radio) != 1 or at.radio[0].options != ["Sentinel-2", "Landsat"]:
            errors.append("sensor view radio options mismatch")
        default_metrics = {metric.label: metric.value for metric in at.metric}
        for label in ["Total acreage", "Sentinel-2 mean peak NDVI", "Seasonal precipitation"]:
            if label not in default_metrics:
                errors.append(f"default metric missing: {label}")
        if default_metrics.get("Total acreage") != "3,178.5 ac":
            errors.append(f"default total acreage metric {default_metrics.get('Total acreage')}")
        if phase6:
            if default_metrics.get("Sentinel-2 mean peak NDVI") != "0.875":
                errors.append(
                    f"Phase 6 default Sentinel-2 mean peak NDVI {default_metrics.get('Sentinel-2 mean peak NDVI')}"
                )
            if default_metrics.get("Phase 6 validation") != "Passed":
                errors.append("Phase 6 validation metric missing or not Passed")
            validated_at = default_metrics.get("Validated at (UTC)", "")
            if not re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC$", str(validated_at)):
                errors.append(f"validation timestamp not truncated to minutes: {validated_at!r}")
            if not any("Phase 6 corrected Sentinel-2" in msg.value for msg in at.markdown):
                errors.append("Phase 6 app missing corrected-Sentinel-2 callout")
            rendered_columns = {
                str(column)
                for table in at.dataframe
                for column in getattr(table.value, "columns", [])
            }
            if "Field" not in rendered_columns or "Peak NDVI" not in rendered_columns:
                errors.append("Phase 6 app tables missing readable headings (Field/Peak NDVI)")

        # Field/year filter: ia-r8 2024 has no eligible Landsat observation.
        for box in at.selectbox:
            if box.label == "Field":
                box.set_value("ia-r8")
            if box.label == "Year":
                box.set_value(2024)
        at.run()
        if [e.value for e in at.exception]:
            errors.append(f"filtered app exceptions: {[e.value for e in at.exception]}")
        filtered_metrics = {metric.label: metric.value for metric in at.metric}
        if filtered_metrics.get("Landsat peak NDVI (2024)") != "Missing":
            errors.append("ia-r8 2024 Landsat metric is not Missing")
        if filtered_metrics.get("Crop 2024") != "Soybeans":
            errors.append("ia-r8 2024 crop metric is not Soybeans")
        if phase6 and filtered_metrics.get("Sentinel-2 peak NDVI (2024)") != "0.230":
            errors.append(
                f"Phase 6 ia-r8 2024 Sentinel-2 peak metric {filtered_metrics.get('Sentinel-2 peak NDVI (2024)')}"
            )

        # Sensor radio keeps views separate.
        at.radio[0].set_value("Landsat")
        at.run()
        if [e.value for e in at.exception]:
            errors.append(f"Landsat view exceptions: {[e.value for e in at.exception]}")
        landsat_metrics = {metric.label: metric.value for metric in at.metric}
        if "Landsat mean peak NDVI" not in landsat_metrics:
            errors.append("Landsat sensor view missing Landsat metric")
        if "Sentinel-2 mean peak NDVI" in landsat_metrics:
            errors.append("Landsat sensor view still shows Sentinel metric")

        # All-fields Landsat map view surfaces the missing ia-r8 warning.
        for box in at.selectbox:
            if box.label == "Field":
                box.set_value(None)
            if box.label == "Year":
                box.set_value(None)
            if box.label == "Map color":
                box.set_value("ndvi_landsat")
        at.run()
        if [e.value for e in at.exception]:
            errors.append(f"Landsat map view exceptions: {[e.value for e in at.exception]}")
        if not any("ia-r8" in warning.value for warning in at.warning):
            errors.append("Landsat all-fields map missing ia-r8 warning")
    finally:
        if previous_root is None:
            os.environ.pop("DATA_PIPELINE_DATA_ROOT", None)
        else:
            os.environ["DATA_PIPELINE_DATA_ROOT"] = previous_root
        if previous_version is None:
            os.environ.pop(DATA_VERSION_ENV_VAR, None)
        else:
            os.environ[DATA_VERSION_ENV_VAR] = previous_version
    _add(
        checks,
        "streamlit_app_smoke_and_interactions",
        (
            "Phase 6 Streamlit AppTest renders all six dashboard tabs in corrected-Sentinel-2 mode, displays 0.875 corrected default peak and 0.230 ia-r8 2024 peak, truncates validation timestamps, uses readable table headings, preserves filter/sensor separation and missing ia-r8 Landsat handling, and shows the Landsat map warning without exceptions"
            if phase6
            else "Streamlit AppTest renders all six dashboard tabs, default metrics, grower/farm/field/year filters, separate Sentinel-2/Landsat views, missing ia-r8 Landsat handling, and the Landsat map warning without exceptions"
        ),
        not errors,
        {"errors": errors, "tabs": 6, "sensor_views": 2},
    )


def _validate_phase6_versioned_paths_and_cache(
    config: AnalyticsConfig,
    data: DashboardData,
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    if data.data_version != DATA_VERSION_PHASE6:
        errors.append(f"Phase 6 data_version is {data.data_version!r}")
    if data.paths.integrated_dir.resolve() != config.integrated_dir.resolve():
        errors.append("Phase 6 integrated path does not match configured versioned path")
    if data.paths.analytics_dir.resolve() != config.analytics_dir.resolve():
        errors.append("Phase 6 analytics path does not match configured versioned path")
    if data.paths.integrated_dir.name != "integrated-v2" or data.paths.analytics_dir.name != "analytics-v2":
        errors.append("Phase 6 dashboard paths are not versioned v2 directories")
    if DATA_VERSION_PATHS.get(DATA_VERSION_PHASE6) != ("derived/integrated-v2", "derived/analytics-v2"):
        errors.append("Phase 6 DATA_VERSION_PATHS mismatch")
    for alias in ["phase6", "phase-6", "corrected", "v2"]:
        if normalize_data_version(alias) != DATA_VERSION_PHASE6:
            errors.append(f"data version alias {alias!r} did not normalize to phase6")
    for alias in ["legacy", "phase3", "phase4", "phase5"]:
        if normalize_data_version(alias) != DATA_VERSION_LEGACY:
            errors.append(f"data version alias {alias!r} did not normalize to legacy")
    try:
        normalize_data_version("unsupported-version")
        errors.append("unsupported data_version did not raise")
    except InputValidationError:
        pass

    correction = data.sentinel2_correction
    if not isinstance(correction, dict):
        errors.append("Phase 6 data missing sentinel2_correction provenance")
    else:
        expected_provenance = {
            "enabled": True,
            "status": "applied_metadata_verified_boa_add_offset",
            "metadata_scene_count": 62,
            "manifest_scene_count": 62,
            "offset_applied_scene_count": 52,
            "no_offset_scene_count": 10,
            "boa_quantification_value": "10000",
            "metadata_snapshot_sha256": PHASE6_METADATA_SHA256,
        }
        for key, value in expected_provenance.items():
            if correction.get(key) != value:
                errors.append(f"sentinel2_correction {key} {correction.get(key)!r} != {value!r}")
        stats = correction.get("statistics", {})
        for key, expected in {
            "sentinel_peak_mean_before": 0.673313,
            "sentinel_peak_mean_after": 0.875092,
            "sentinel_2021_peak_mean_before": 0.882534,
            "sentinel_2021_peak_mean_after": 0.882534,
            "sentinel_2022_plus_peak_mean_before": 0.621007,
            "sentinel_2022_plus_peak_mean_after": 0.873231,
            "landsat_peak_mean": 0.901882,
            "sentinel_eligible_field_year_count": 50,
            "sentinel_eligible_observation_count": 282,
            "landsat_eligible_field_year_count": 45,
        }.items():
            if abs(float(stats.get(key, float("nan"))) - expected) > 1e-6:
                errors.append(f"sentinel2_correction statistics {key} mismatch")

    metadata_path = SKILL_ROOT / "config" / "sentinel2_scene_metadata.json"
    if not metadata_path.is_file() or sha256_file(metadata_path) != PHASE6_METADATA_SHA256:
        errors.append("sentinel2_scene_metadata.json snapshot missing or hash changed")

    obs = data.ndvi_observations
    if isinstance(correction, dict):
        for column in correction.get("provenance_columns", []):
            if column not in obs.columns:
                errors.append(f"NDVI observations missing provenance column: {column}")
    sentinel_obs = obs[obs["sensor"].astype(str) == "sentinel"]
    landsat_obs = obs[obs["sensor"].astype(str) == "landsat"]
    if len(sentinel_obs) != 450 or len(landsat_obs) != 413:
        errors.append("Phase 6 preserved NDVI observation counts mismatch")
    if sentinel_obs["scene_id"].nunique() != 62:
        errors.append("Phase 6 Sentinel observation scene count != 62")
    if sentinel_obs["sentinel2_offset_applied"].isna().any():
        errors.append("Sentinel observations have missing sentinel2_offset_applied")
    applied = sentinel_obs[sentinel_obs["sentinel2_offset_applied"].astype(bool)]
    not_applied = sentinel_obs[~sentinel_obs["sentinel2_offset_applied"].astype(bool)]
    if applied["scene_id"].nunique() != 52 or not_applied["scene_id"].nunique() != 10:
        errors.append("Sentinel offset/no-offset scene counts mismatch")
    if set(applied["sentinel2_processing_baseline"].astype(float).unique()) != {4.0, 5.09, 5.1, 5.11}:
        errors.append("Offset-applied Sentinel baselines mismatch")
    if set(not_applied["sentinel2_processing_baseline"].astype(float).unique()) != {2.12, 3.0}:
        errors.append("No-offset Sentinel baselines mismatch")
    if not (
        (applied["sentinel2_boa_add_offset_red_dn"] == -1000).all()
        and (applied["sentinel2_boa_add_offset_nir_dn"] == -1000).all()
    ):
        errors.append("Offset-applied red/NIR DN is not -1000")
    applied_valid = applied.dropna(
        subset=["mean_ndvi", "sentinel2_uncorrected_mean_ndvi"]
    )
    if not (
        applied_valid["mean_ndvi"] > applied_valid["sentinel2_uncorrected_mean_ndvi"]
    ).all():
        errors.append("Offset-applied corrected NDVI is not greater than raw NDVI")
    if not (
        applied.loc[applied["mean_ndvi"].isna(), "quality_flag"].astype(str)
        == "no_valid_pixels"
    ).all():
        errors.append("Offset-applied NaN NDVI rows are not flagged no_valid_pixels")
    if not not_applied[["sentinel2_boa_add_offset_red_dn", "sentinel2_boa_add_offset_nir_dn"]].isna().all().all():
        errors.append("Pre-04.00 scenes unexpectedly carry BOA_ADD_OFFSET tags")
    not_applied_valid = not_applied.dropna(
        subset=["mean_ndvi", "sentinel2_uncorrected_mean_ndvi"]
    )
    if not (
        (
            not_applied_valid["mean_ndvi"]
            - not_applied_valid["sentinel2_uncorrected_mean_ndvi"]
        ).abs()
        < 1e-12
    ).all():
        errors.append("Pre-04.00 Sentinel NDVI changed from preserved raw value")
    if not landsat_obs["sentinel2_offset_applied"].isna().all():
        errors.append("Landsat observations unexpectedly carry Sentinel correction flags")

    # Version-aware cache must keep legacy and Phase 6 objects separate.
    clear_dashboard_cache()
    legacy = load_dashboard_data(
        config.runtime_base.parent,
        config.grower_slug,
        config.farm_slug,
        data_version=DATA_VERSION_LEGACY,
    )
    phase6_a = load_dashboard_data(
        config.runtime_base.parent,
        config.grower_slug,
        config.farm_slug,
        data_version=DATA_VERSION_PHASE6,
    )
    phase6_b = load_dashboard_data(
        config.runtime_base.parent,
        config.grower_slug,
        config.farm_slug,
        data_version=DATA_VERSION_PHASE6,
    )
    if legacy is phase6_a or legacy.data_version != DATA_VERSION_LEGACY:
        errors.append("legacy/Phase 6 cache objects are not separated")
    if phase6_a is not phase6_b:
        errors.append("Phase 6 data cache key is not stable")
    if abs(float(ndvi_summary(legacy, "sentinel", None, None)["mean_peak_ndvi"]) - 0.6733127) > 1e-6:
        errors.append("legacy cached data mean peak mismatch")
    if abs(float(ndvi_summary(phase6_a, "sentinel", None, None)["mean_peak_ndvi"]) - 0.87509164) > 1e-6:
        errors.append("Phase 6 cached data mean peak mismatch")
    _add(
        checks,
        "phase6_versioned_data_paths_cache_and_provenance",
        "Phase 6 dashboard loads only the versioned integrated-v2/analytics-v2 outputs with a version-aware cache separate from legacy, and propagates metadata-verified Sentinel-2 correction provenance, baseline/offset flags, and scene counts into NDVI observations",
        not errors,
        {
            "errors": errors,
            "data_version": data.data_version,
            "integrated_dir": str(data.paths.integrated_dir),
            "analytics_dir": str(data.paths.analytics_dir),
            "sentinel_offset_applied_scenes": int(applied["scene_id"].nunique()),
            "sentinel_no_offset_scenes": int(not_applied["scene_id"].nunique()),
        },
    )


def _validate_phase6_corrected_ndvi_and_ia_r8(
    data: DashboardData,
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    sentinel = ndvi_summary(data, "sentinel", None, None)
    landsat = ndvi_summary(data, "landsat", None, None)
    if abs(float(sentinel["mean_peak_ndvi"]) - 0.87509164) > 1e-6:
        errors.append("Phase 6 Sentinel 5-year mean peak NDVI mismatch")
    if abs(float(landsat["mean_peak_ndvi"]) - 0.901882422222) > 1e-6:
        errors.append("Phase 6 Landsat mean peak NDVI mismatch")
    sentinel_summary = ndvi_summary_scope(data, "sentinel", None, None)
    mean_2021 = float(
        sentinel_summary.loc[sentinel_summary["year"].astype(int) == 2021, "peak_ndvi"].mean()
    )
    mean_2022_plus = float(
        sentinel_summary.loc[sentinel_summary["year"].astype(int) >= 2022, "peak_ndvi"].mean()
    )
    if abs(mean_2021 - 0.882534) > 1e-6:
        errors.append("Phase 6 Sentinel 2021 mean peak NDVI mismatch")
    if abs(mean_2022_plus - 0.873231) > 1e-6:
        errors.append("Phase 6 Sentinel 2022+ mean peak NDVI mismatch")

    r8_summary = ndvi_summary(data, "sentinel", "ia-r8", 2024)
    if r8_summary["valid_field_year_count"] != 1 or r8_summary["eligible_observations"] != 3:
        errors.append("Phase 6 ia-r8 2024 eligible count mismatch")
    if abs(float(r8_summary["mean_peak_ndvi"]) - 0.229933) > 1e-6:
        errors.append("Phase 6 ia-r8 2024 peak NDVI mismatch")
    if str(r8_summary["mean_peak_date"]) != "2024-06-09":
        errors.append(f"Phase 6 ia-r8 2024 peak date {r8_summary['mean_peak_date']}")

    r8_all = ndvi_observations_scope(
        data, "sentinel", "ia-r8", 2024, eligible_only=False
    ).sort_values("scene_date")
    if len(r8_all) != 9:
        errors.append(f"Phase 6 ia-r8 2024 retained observations {len(r8_all)} != 9")
    eligible = ndvi_observations_scope(data, "sentinel", "ia-r8", 2024).sort_values("scene_date")
    expected_eligible = [
        ("2024-04-15", 0.171340),
        ("2024-05-23", 0.189130),
        ("2024-06-09", 0.229933),
    ]
    if len(eligible) != 3:
        errors.append("Phase 6 ia-r8 2024 eligible observation rows mismatch")
    else:
        for (date, mean), row in zip(expected_eligible, eligible.itertuples(index=False)):
            if pd.Timestamp(row.scene_date).strftime("%Y-%m-%d") != date:
                errors.append(f"ia-r8 2024 eligible date {row.scene_date} != {date}")
            if abs(float(row.mean_ndvi) - mean) > 1e-6:
                errors.append(f"ia-r8 2024 eligible mean on {date} mismatch")
    low_valid = r8_all[r8_all["quality_flag"].astype(str) == "low_valid_fraction"]
    expected_low = {
        "2024-07-27": 0.725946,
        "2024-08-01": 0.819600,
        "2024-09-30": 0.382124,
    }
    if len(low_valid) != 3:
        errors.append("Phase 6 ia-r8 2024 low-valid scene count != 3")
    else:
        for row in low_valid.itertuples(index=False):
            date = pd.Timestamp(row.scene_date).strftime("%Y-%m-%d")
            if date not in expected_low or abs(float(row.mean_ndvi) - expected_low[date]) > 1e-6:
                errors.append(f"ia-r8 2024 low-valid corrected mean mismatch on {date}")
    out_of_season = r8_all[~r8_all["in_growing_season"].fillna(False).astype(bool)]
    if len(out_of_season) != 3:
        errors.append("ia-r8 2024 out-of-season observations were not retained")

    year_2024 = ndvi_summary_scope(data, "sentinel", None, 2024)
    other = year_2024[year_2024["field_slug"].astype(str) != "ia-r8"]["peak_ndvi"]
    if len(other) != 9 or abs(float(other.min()) - 0.850611) > 1e-6 or abs(float(other.max()) - 0.912910) > 1e-6:
        errors.append("Phase 6 other 2024 field peak range mismatch")
    if not float(r8_summary["mean_peak_ndvi"]) < float(other.min()) - 0.5:
        errors.append("Phase 6 ia-r8 2024 residual low trajectory not verified")
    r8_landsat = ndvi_summary(data, "landsat", "ia-r8", 2024)
    if r8_landsat["valid_field_year_count"] != 0:
        errors.append("Phase 6 Landsat ia-r8 2024 should remain missing")
    _add(
        checks,
        "phase6_corrected_sentinel2_statistics_and_ia_r8_investigation",
        "Phase 6 corrected Sentinel-2 peak mean is 0.875092 (from 0.673313), 2021 is unchanged at 0.882534, 2022+ is 0.873231 (from 0.621007), Landsat remains 0.901882, and ia-r8 2024 retains all 9 scenes with eligible peak 0.2299 well below other 2024 fields (0.8506-0.9129)",
        not errors,
        {
            "errors": errors,
            "sentinel_peak_mean_before": 0.673313,
            "sentinel_peak_mean_after": sentinel["mean_peak_ndvi"],
            "sentinel_2021_peak_mean": mean_2021,
            "sentinel_2022_plus_peak_mean": mean_2022_plus,
            "landsat_peak_mean": landsat["mean_peak_ndvi"],
            "ia_r8_2024_peak_ndvi": r8_summary["mean_peak_ndvi"],
            "ia_r8_2024_peak_date": r8_summary["mean_peak_date"],
            "ia_r8_2024_retained_observations": int(len(r8_all)),
            "other_2024_field_peak_min": float(other.min()),
            "other_2024_field_peak_max": float(other.max()),
        },
    )


def _validate_dashboard_presentation_fixes(
    data: DashboardData,
    checks: list[dict[str, Any]],
) -> None:
    errors: list[str] = []
    # Friendly headings and minute-resolution timestamp formatting.
    sample = pd.DataFrame(
        {
            "field_slug": ["ia-r1"],
            "peak_ndvi": [0.2],
            "ndvi_trend_r2": [0.9],
            "explicit_gap_notes": ["note"],
        }
    )
    friendly = friendly_table(sample)
    if list(friendly.columns) != ["Field", "Peak NDVI", "Trend R²", "Coverage notes"]:
        errors.append(f"friendly_table headings mismatch: {list(friendly.columns)}")
    if pretty_column_name("unknown_new_column") != "Unknown new column":
        errors.append("pretty_column_name fallback mismatch")
    if format_validation_timestamp("2026-12-22T01:14:13Z") != "2026-12-22 01:14 UTC":
        errors.append("validation timestamp formatting mismatch")
    if format_validation_timestamp(None) != "Unknown":
        errors.append("missing validation timestamp formatting mismatch")

    # Chart title/legend spacing and distinct year colors.
    if len(set(YEAR_COMPARISON_COLORS)) < 5:
        errors.append("weather comparison palette has fewer than 5 distinct colors")
    daily_all = daily_weather_aggregate(data, None, None)
    precip_fig = weather_precip_chart(daily_all, 2025)
    temp_fig = weather_temp_chart(daily_all, 2025)
    for name, fig in [("precipitation", precip_fig), ("temperature", temp_fig)]:
        if fig.layout.margin.t < 90:
            errors.append(f"{name} multi-year chart top margin too small for title/legend")
        if fig.layout.legend.y is None or float(fig.layout.legend.y) < 1.0:
            errors.append(f"{name} multi-year chart legend overlap risk")
        if fig.layout.title.y is None or float(fig.layout.title.y) > 1.0:
            errors.append(f"{name} multi-year chart title overlap risk")
    precip_colors = [trace.marker.color for trace in precip_fig.data]
    temp_colors = [trace.line.color for trace in temp_fig.data]
    if len(precip_colors) != len(set(precip_colors)) or len(temp_colors) != len(set(temp_colors)):
        errors.append("multi-year weather comparison traces do not have distinct colors")
    selected_trace = next(trace for trace in precip_fig.data if trace.name == "2025")
    if selected_trace.marker.line.width <= 0:
        errors.append("selected weather year is not outlined")

    # Bar chart value labels have padded range and right margin room.
    size_fig = overview_field_size_chart(field_overview_scope(data, None), None)
    max_acres = float(field_overview_scope(data, None)["geometry_area_acres"].max())
    size_range = size_fig.layout.xaxis.range
    if size_range is None or float(size_range[1]) <= max_acres * 1.05:
        errors.append("field size value labels do not have padded x-axis room")
    if size_fig.layout.margin.r < 50:
        errors.append("field size value labels do not have right margin room")

    # High-contrast map boundaries for present and missing fields.
    map_overview = field_overview_scope(data, None)
    landsat_metric = build_map_metric(data, "ndvi_landsat", None, None)
    map_fig = map_figure(
        data.field_master_geojson,
        landsat_metric,
        map_overview,
        selected_field=None,
    )
    main_trace = next(trace for trace in map_fig.data if trace.name == landsat_metric.label)
    if main_trace.marker.line.color != MAP_BOUNDARY_COLOR or main_trace.marker.line.width < 2:
        errors.append("map boundary is not high-contrast dark outline width >= 2")
    missing_trace = next(trace for trace in map_fig.data if trace.name == "Missing data")
    if (
        missing_trace.marker.line.color != MAP_MISSING_BOUNDARY_COLOR
        or missing_trace.marker.line.width < 2
    ):
        errors.append("missing-field map boundary is not high-contrast")

    # Single-field-year NDVI peak label range uses data-driven padding.
    r8_fig = ndvi_seasonal_chart(
        ndvi_observations_scope(data, "sentinel", "ia-r8", 2024),
        "sentinel",
        "ia-r8",
        2024,
    )
    y_range = r8_fig.layout.yaxis.range
    if y_range is None or not (float(y_range[0]) >= 0.0 and float(y_range[1]) < 1.0):
        errors.append("NDVI single-year peak range is not data-driven with label room")
    app_text = (SKILL_ROOT / "app.py").read_text(encoding="utf-8")
    for token in [
        "friendly_table",
        "format_validation_timestamp",
        "SSURGO — ",
        "SoilGrids 0-30 cm — ",
        "Validated at (UTC)",
    ]:
        if token not in app_text:
            errors.append(f"app presentation helper/label missing: {token}")
    _add(
        checks,
        "dashboard_presentation_and_readability_fixes",
        "Phase 6 dashboard presentation fixes are verified: chart title/legend spacing and value-label padding, distinct multi-year weather colors with selected-year outline, dark high-contrast map boundaries including missing fields, data-driven single-year NDVI peak range, minute-resolution validation timestamps, and readable table headings/labels",
        not errors,
        {
            "errors": errors,
            "weather_color_count": len(set(YEAR_COMPARISON_COLORS)),
            "map_boundary_color": MAP_BOUNDARY_COLOR,
            "map_missing_boundary_color": MAP_MISSING_BOUNDARY_COLOR,
        },
    )


def validate_dashboard(
    config: AnalyticsConfig,
    *,
    check_preservation: bool = True,
    hash_all_baseline: bool = False,
    check_app_smoke: bool = True,
    write_report: bool = True,
    report_path: str | Path | None = None,
) -> dict[str, Any]:
    """Validate dashboard artifacts, data behavior, and preservation.

    Legacy Phase 3/4/5 mode remains the default. Sources with the approved
    Phase 6 Sentinel-2 correction enabled add Phase 6-specific checks and use
    versioned reports/snapshots without weakening legacy expectations.
    """
    phase6 = _is_phase6_config(config)
    checks: list[dict[str, Any]] = []
    _validate_files_and_docs(config, checks)
    runtime_snapshot = _validate_runtime_outputs_unchanged(config, checks)
    preservation_summary = None
    if check_preservation:
        preservation_summary = _validate_preservation(
            config, checks, hash_all=hash_all_baseline
        )
    data = _load_data(config)
    _validate_scope_and_filters(config, data, checks)
    _validate_overview_crop_rotation(data, checks)
    _validate_weather(data, checks)
    _validate_ndvi_and_audit(data, checks)
    _validate_map_and_soil(data, checks)
    _validate_coverage_and_read_only(config, data, checks, runtime_snapshot)
    if check_app_smoke:
        _validate_app_smoke(config, checks)
    if phase6:
        _validate_phase6_versioned_paths_and_cache(config, data, checks)
        _validate_phase6_corrected_ndvi_and_ia_r8(data, checks)
        _validate_dashboard_presentation_fixes(data, checks)
    failed = [check for check in checks if not check["passed"]]
    audit_payload = ndvi_audit_for_data(data)
    report = {
        "validation": (
            "phase6_corrected_sentinel2_dashboard"
            if phase6
            else "phase5_interactive_row_crop_dashboard"
        ),
        "generated_at_utc": utc_now_iso(),
        "passed": len(failed) == 0,
        "check_count": len(checks),
        "failed_count": len(failed),
        "failed_check_ids": [check["id"] for check in failed],
        "checks": checks,
        "summary": {
            "preservation": preservation_summary,
            "runtime_outputs": runtime_snapshot,
            "dashboard_scope": {
                "grower_slug": config.grower_slug,
                "farm_slug": config.farm_slug,
                "farm_display_name": config.farm_display_name,
                "years": list(config.years),
                "fields": list(config.expected_field_ids),
                "field_count": len(config.expected_field_ids),
                "field_year_count": config.expected_field_year_count,
            },
            "ndvi_scaling_audit": audit_payload,
            "phase6_correction": data.sentinel2_correction if phase6 else None,
        },
        "definitions": config.definitions,
        "limitations": config.limitations,
    }
    report = to_json_safe(report)
    target = Path(report_path) if report_path else _default_report_path(config)
    target.parent.mkdir(parents=True, exist_ok=True)
    if write_report:
        write_json(target, report)
    report["report_path"] = str(target)
    return report
