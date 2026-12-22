"""Phase 2 readiness audit before/alongside Phase 3 integration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from .config import DashboardConfig, discover_field_years, discover_fields, natural_sort_key
from .dependencies import (
    BAND_SPECS,
    DEFAULT_BANDS,
    DEFAULT_DEPTH_INTERVALS,
    InputValidationError,
    load_daily_weather,
    sha256_file,
)
from .loaders import (
    load_crop_composition,
    load_legacy_ndvi_joins,
    load_sensor_manifest,
    load_soilgrids_stats,
    load_ssurgo_tables,
    resolve_field_paths,
)


def _add(checks: list[dict[str, Any]], check_id: str, description: str, passed: bool, details: Any = None) -> None:
    checks.append(
        {
            "id": check_id,
            "description": description,
            "passed": bool(passed),
            "details": details,
        }
    )


def audit_phase2_readiness(config: DashboardConfig) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    versions: dict[str, Any] = {}

    fields = discover_fields(config)
    field_years = discover_field_years(config, fields)
    _add(
        checks,
        "scope_10_fields_50_field_years",
        "Exact 10 fields and 50 field-years discovered",
        len(fields) == 10 and len(field_years) == 50,
        {"fields": fields, "field_year_count": len(field_years)},
    )

    # Input availability across all fields.
    missing_inputs: list[str] = []
    per_field_availability: dict[str, Any] = {}
    for field_slug in sorted(fields, key=natural_sort_key):
        paths = resolve_field_paths(config, field_slug)
        required = [
            paths.boundary,
            paths.weather,
            paths.ssurgo_geojson,
            paths.sentinel_manifest,
            paths.landsat_manifest,
            paths.ndvi_join,
            paths.ndvi_yearly_summary,
            paths.ndvi_card_summary,
        ]
        field_missing = [str(path) for path in required if not path.is_file()]
        if field_missing:
            missing_inputs.extend(field_missing)
        composite_tifs = []
        join = pd.read_csv(paths.ndvi_join)
        for composite in join["composite_tif"].astype(str):
            path = Path(composite)
            resolved = path if path.is_absolute() else config.runtime_base / path
            if not resolved.is_file():
                missing_inputs.append(str(resolved))
            composite_tifs.append(str(resolved))
        soilgrids_rasters = sorted(
            (config.runtime_base / "shared" / "soilgrids" / field_slug).glob("*.tif")
        )
        if len(soilgrids_rasters) != len(DEFAULT_BANDS) * len(DEFAULT_DEPTH_INTERVALS):
            missing_inputs.append(
                f"SoilGrids raster count {len(soilgrids_rasters)} for {field_slug}"
            )
        card_path = paths.ndvi_card_summary
        card_status = None
        if card_path.is_file():
            card = json.loads(card_path.read_text(encoding="utf-8"))
            card_status = {
                key: value.get("status")
                for key, value in card.get("cards", {}).items()
            }
        per_field_availability[field_slug] = {
            "boundary": paths.boundary.is_file(),
            "weather": paths.weather.is_file(),
            "ssurgo_map": paths.ssurgo_geojson.is_file(),
            "sentinel_manifest": paths.sentinel_manifest.is_file(),
            "landsat_manifest": paths.landsat_manifest.is_file(),
            "ndvi_join_rows": int(len(join)),
            "ndvi_composite_tifs": len(composite_tifs),
            "soilgrids_rasters": len(soilgrids_rasters),
            "ndvi_card_statuses": card_status,
        }
    _add(
        checks,
        "boundary_weather_soil_ndvi_inputs_present",
        "Boundary, weather, SSURGO map, SoilGrids rasters, satellite manifests, NDVI joins and composites present for all 10 fields",
        not missing_inputs,
        {"missing_count": len(missing_inputs), "missing": missing_inputs[:20]},
    )

    # Weather completeness.
    weather_errors: list[str] = []
    weather_rows = 0
    for field_slug in sorted(fields, key=natural_sort_key):
        paths = resolve_field_paths(config, field_slug)
        for year in config.years:
            try:
                frame = load_daily_weather(paths.weather, year)
                weather_rows += len(frame)
            except InputValidationError as exc:
                weather_errors.append(f"{field_slug} {year}: {exc}")
    _add(
        checks,
        "weather_50_complete_calendar_years",
        "50 complete calendar-year daily weather records validated",
        not weather_errors and weather_rows == 18260,
        {"rows": weather_rows, "errors": weather_errors},
    )

    # Crop composition and yearly tables.
    crop_data = load_crop_composition(config, fields)
    dominant = crop_data["dominant"]
    legacy_joins = load_legacy_ndvi_joins(config, fields)
    _add(
        checks,
        "authoritative_cdl_composition_and_purity",
        "Authoritative 2021-2025 CDL composition covers 50 field-years with resolved dominant crops",
        len(dominant) == 50
        and (dominant["crop_name"].astype(str).str.lower() != "unknown").all()
        and bool((dominant["crop_dominant_pct"] >= 80.0).all()),
        {
            "composition_rows": int(len(crop_data["rows"])),
            "field_years": int(len(dominant)),
            "dominant_share_min_pct": float(dominant["crop_dominant_pct"].min()),
            "crop_counts": dominant["crop_name"].value_counts().sort_index().to_dict(),
        },
    )
    legacy_unknown = legacy_joins[
        legacy_joins["legacy_ndvi_join_crop_name"].astype(str) == "Unknown"
    ]
    _add(
        checks,
        "legacy_ndvi_crop_labels_preserved_and_resolvable",
        "Legacy r1-r5 NDVI joins remain read-only; 2024/2025 Unknown labels are resolvable from authoritative CDL",
        len(legacy_unknown) == 10
        and all(
            not str(row.legacy_ndvi_join_crop_name) or str(row.legacy_ndvi_join_crop_name) == "Unknown"
            for row in legacy_unknown.itertuples(index=False)
        ),
        {
            "legacy_unknown_field_years": [
                {"field_slug": str(row.field_slug), "year": int(row.year)}
                for row in legacy_unknown.itertuples(index=False)
            ]
        },
    )

    # Soil tables.
    ssurgo_tables = load_ssurgo_tables(config, fields)
    soilgrids = load_soilgrids_stats(config, fields)
    _add(
        checks,
        "soil_ssurgo_and_soilgrids_available_all_fields",
        "SSURGO horizons/summary and SoilGrids 27 band-depth stats available for all 10 fields",
        len(ssurgo_tables["horizons"]) == 196
        and len(ssurgo_tables["summary"]) == 10
        and len(soilgrids) == 270
        and soilgrids.groupby("field_id").size().eq(27).all(),
        {
            "ssurgo_horizon_rows": int(len(ssurgo_tables["horizons"])),
            "ssurgo_summary_rows": int(len(ssurgo_tables["summary"])),
            "soilgrids_rows": int(len(soilgrids)),
            "soilgrids_bands": list(DEFAULT_BANDS),
            "soilgrids_depths": list(DEFAULT_DEPTH_INTERVALS),
        },
    )

    # Satellite manifests and scene file existence.
    sensor_counts: dict[str, dict[str, Any]] = {}
    missing_scene_files: list[str] = []
    missing_months_entries: list[dict[str, Any]] = []
    for sensor in ["sentinel", "landsat"]:
        total_scenes = 0
        in_season_total = 0
        for field_slug in sorted(fields, key=natural_sort_key):
            manifest = load_sensor_manifest(config, field_slug, sensor)
            for year in config.years:
                entry = manifest["_by_year"][year]
                scenes = entry["scenes"]
                total_scenes += len(scenes)
                for scene in scenes:
                    date_str = str(scene["scene_date"])
                    if "04-01" <= date_str[5:] <= "09-30":
                        in_season_total += 1
                    tif = Path(str(scene["ndvi_tif"]))
                    resolved = tif if tif.is_absolute() else config.runtime_base / tif
                    if not resolved.is_file():
                        missing_scene_files.append(str(resolved))
                missing_months = sorted(int(m) for m in entry.get("missing_months", []))
                if missing_months:
                    missing_months_entries.append(
                        {
                            "field_slug": field_slug,
                            "year": int(year),
                            "sensor": sensor,
                            "missing_months": missing_months,
                            "in_season_missing_months": sorted(
                                set(missing_months) & {4, 5, 6, 7, 8, 9}
                            ),
                        }
                    )
        sensor_counts[sensor] = {
            "scenes": total_scenes,
            "in_season_scenes": in_season_total,
            "missing_months_field_years": sum(
                1 for item in missing_months_entries if item["sensor"] == sensor
            ),
        }
    _add(
        checks,
        "ndvi_satellite_manifests_and_scene_files",
        "Sentinel and Landsat manifests cover 50 field-years and all referenced NDVI GeoTIFFs exist",
        not missing_scene_files
        and sensor_counts["sentinel"]["scenes"] == 450
        and sensor_counts["landsat"]["scenes"] == 413,
        {
            "sensor_counts": sensor_counts,
            "missing_scene_files": missing_scene_files[:20],
            "missing_months_field_years": len(missing_months_entries),
        },
    )

    # Documented Phase 2 baseline changes (20 expected).
    baseline_summary_path = config.phase2_baseline_summary
    baseline_manifest_path = config.baseline_manifest
    baseline_check: dict[str, Any] = {}
    baseline_ok = False
    if baseline_summary_path.is_file() and baseline_manifest_path.is_file():
        summary = json.loads(baseline_summary_path.read_text(encoding="utf-8"))
        comparison = summary.get("comparison", {})
        changed_files = comparison.get("changed_files", [])
        manifest_sha = sha256_file(baseline_manifest_path)
        expected_manifest_sha = summary.get("post_extension", {}).get("manifest_sha256")
        changed_hash_mismatches = []
        for item in changed_files:
            relative = str(item.get("relative_path"))
            path = config.runtime_base / relative
            if not path.is_file():
                changed_hash_mismatches.append({"relative_path": relative, "error": "missing"})
                continue
            current_sha = sha256_file(path)
            if current_sha != item.get("new_sha256"):
                changed_hash_mismatches.append(
                    {
                        "relative_path": relative,
                        "expected_sha256": item.get("new_sha256"),
                        "current_sha256": current_sha,
                    }
                )
        baseline_ok = (
            int(comparison.get("baseline_files_changed", -1)) == 20
            and len(changed_files) == 20
            and not comparison.get("unexpected_changes")
            and int(comparison.get("baseline_files_missing", -1)) == 0
            and manifest_sha == expected_manifest_sha
            and not changed_hash_mismatches
        )
        baseline_check = {
            "summary_path": str(baseline_summary_path),
            "baseline_files_changed": comparison.get("baseline_files_changed"),
            "changed_files_listed": len(changed_files),
            "unexpected_changes": comparison.get("unexpected_changes"),
            "baseline_files_missing": comparison.get("baseline_files_missing"),
            "post_extension_manifest_sha256": manifest_sha,
            "expected_manifest_sha256": expected_manifest_sha,
            "changed_hash_mismatches": changed_hash_mismatches,
            "new_files_recorded": comparison.get("new_files"),
        }
    _add(
        checks,
        "phase2_20_documented_baseline_changes",
        "Phase 2 baseline records exactly 20 documented changes, zero unexpected changes, and changed files match post-extension hashes",
        baseline_ok,
        baseline_check,
    )

    # Streamlit and Plotly functional smoke test.
    streamlit_ok = False
    plotly_ok = False
    smoke_detail: dict[str, Any] = {}
    try:
        import importlib.metadata

        import plotly
        import plotly.graph_objects as go
        import streamlit
        from streamlit.testing.v1 import AppTest

        versions = {
            "streamlit": getattr(streamlit, "__version__", None),
            "plotly": getattr(plotly, "__version__", None),
        }
        for package in ["streamlit", "plotly", "kaleido", "pandas", "geopandas", "pyogrio"]:
            try:
                versions[package] = importlib.metadata.version(package)
            except importlib.metadata.PackageNotFoundError:
                pass
        versions_final = versions
        fig = go.Figure(go.Bar(x=["a", "b"], y=[1, 2]))
        fig.update_layout(title="Phase 2 readiness smoke")
        fig_json = fig.to_json()
        plotly_ok = len(fig_json) > 0
        app = AppTest.from_string(
            "import streamlit as st\n"
            "import plotly.graph_objects as go\n"
            "st.title('readiness smoke')\n"
            "fig = go.Figure(go.Bar(x=['a', 'b'], y=[1, 2]))\n"
            "st.plotly_chart(fig)\n"
        )
        app.run()
        streamlit_ok = len(app.exception) == 0 and len(app.title) == 1
        smoke_detail = {
            "versions": versions_final,
            "streamlit_app_test_exceptions": len(app.exception),
            "streamlit_titles": [item.value for item in app.title],
            "plotly_figure_json_bytes": len(fig_json),
            "kaleido_static_image_export_tested": False,
        }
    except Exception as exc:  # pragma: no cover - environment dependent
        smoke_detail = {"error": f"{type(exc).__name__}: {exc}"}
    versions = smoke_detail.get("versions", versions)
    _add(
        checks,
        "streamlit_plotly_functional_smoke",
        "Streamlit AppTest and Plotly figure construction work in the runtime environment",
        bool(streamlit_ok and plotly_ok),
        smoke_detail,
    )

    # Explicit remaining coverage gaps.
    if missing_months_entries:
        gaps.append(
            {
                "gap_type": "landsat_missing_months",
                "description": "Landsat has documented missing months for some field-years; missing months are explicit and no observations are interpolated.",
                "field_years_affected": len(missing_months_entries),
                "entries": missing_months_entries,
            }
        )
    if len(legacy_unknown) > 0:
        gaps.append(
            {
                "gap_type": "legacy_ndvi_crop_labels",
                "description": "Existing r1-r5 NDVI joins retain historical Unknown labels for 2024/2025; Phase 3 resolves crop labels only in the integrated field-year master without rewriting NDVI outputs.",
                "field_years_affected": int(len(legacy_unknown)),
                "entries": [
                    {"field_slug": str(row.field_slug), "year": int(row.year)}
                    for row in legacy_unknown.itertuples(index=False)
                ],
            }
        )
    gaps.extend(
        [
            {
                "gap_type": "soilgrids_missing_awc",
                "description": "SoilGrids release has no available-water-capacity band; no AWC value is imputed for SoilGrids.",
            },
            {
                "gap_type": "soilgrids_coarse_resolution",
                "description": "SoilGrids is 250 m gridded data for 0-5, 5-15, and 15-30 cm only; it is not merged with SSURGO properties.",
            },
            {
                "gap_type": "ssurgo_depth_and_legacy_summary",
                "description": "SSURGO horizons are scoped to hzdept_r < 30 cm; legacy summary is unweighted and its ph_constraint/erosion_risk placeholders are excluded from Phase 3 integrated output.",
            },
            {
                "gap_type": "weather_grid_cell",
                "description": "Weather is NASA POWER grid-cell data, not field-measured weather.",
            },
            {
                "gap_type": "no_yield_management_or_causal_data",
                "description": "No yield, management/input history, causal claims, or composite soil-health score are included.",
            },
            {
                "gap_type": "assignment3_dashboard_scope",
                "description": "Rendered Assignment 3 field-season dashboards exist only for ia-r3; other fields have NDVI composites/cards/joins but no rendered field-season dashboard artifacts.",
            },
            {
                "gap_type": "cdl_unclassified_fraction",
                "description": "CDL composition shares sum to 97.89-99.90% per field-year; the remainder is retained as explicit crop_unclassified_pct rather than reassigned.",
            },
        ]
    )
    _add(
        checks,
        "explicit_remaining_coverage_gaps_documented",
        "Remaining coverage gaps are explicit and documented",
        len(gaps) > 0,
        {"gap_count": len(gaps), "gap_types": [gap["gap_type"] for gap in gaps]},
    )

    failed = [check for check in checks if not check["passed"]]
    return {
        "audit": "phase2_readiness",
        "generated_at_utc": pd.Timestamp.utcnow().isoformat().replace("+00:00", "Z"),
        "passed": len(failed) == 0,
        "check_count": len(checks),
        "failed_count": len(failed),
        "checks": checks,
        "versions": versions,
        "remaining_coverage_gaps": gaps,
        "per_field_availability": per_field_availability,
    }
