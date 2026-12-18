#!/usr/bin/env python3
"""Build the Assignment #3 Phase 1 field-season data foundation.

Reads the canonical runtime assets for one field and writes tidy CSVs plus a
validation summary and reproducibility manifest under the runtime data area.
No figures, dashboards, or report HTML are produced in this phase.

Usage:
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/runtime
  cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
      scripts/eda/season_storylines_data.py \
      --grower ia-grower --farm iowa-demo-farm --field ia-r3 \
      --start-year 2021 --end-year 2025

Defaults target ia-r3 in the Iowa demo farm and write to
``${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/assignment-3-phase1``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_SCRIPTS_DIR / "lib"))

from lib.manifest import read_json, write_json  # noqa: E402
from lib.paths import (  # noqa: E402
    DATA_ROOT,
    ensure_data_root_path,
    farm_cdl_preferred_full_composition_path,
    farm_dir,
    field_boundary_path,
    field_dir,
    field_satellite_dir,
    field_weather_path,
    shared_cdl_state_raster_path,
)
from lib.season_storylines import (  # noqa: E402
    C_DAY_TO_F_DAY,
    C_TO_F_OFFSET,
    C_TO_F_SCALE,
    DEFAULT_MIN_VALID_FRACTION,
    DEFAULT_SEASON_END,
    DEFAULT_SEASON_START,
    GDD_BASE_C,
    GDD_BASE_F,
    GDD_CAP_C,
    GDD_CAP_F,
    MM_TO_INCHES,
    build_crop_history,
    build_daily_panel,
    build_ndvi_panel,
    display_path,
    extract_ndvi_observations,
    file_record,
    load_boundary,
    load_field_weather,
    parse_month_day,
    summarize_years,
    utc_timestamp,
)
from lib.us_states import normalize_state_fips  # noqa: E402

DEFAULT_GROWER = "ia-grower"
DEFAULT_FARM = "iowa-demo-farm"
DEFAULT_FIELD = "ia-r3"
DEFAULT_START_YEAR = 2021
DEFAULT_END_YEAR = 2025
CROP_HISTORY_START_YEAR = 2019


def _resolve_state_fips(grower: str, farm: str) -> str:
    farm_metadata = read_json(farm_dir(grower, farm) / "farm.json", default={}) or {}
    state = farm_metadata.get("state") or farm_metadata.get("state_abbr")
    fips = normalize_state_fips(state) if state else None
    if fips:
        return fips

    provenance = (
        read_json(
            farm_dir(grower, farm) / "manifests" / "csb_fields_provenance.json",
            default={},
        )
        or {}
    )
    fips = normalize_state_fips(provenance.get("state_fips") or provenance.get("state"))
    if fips:
        return fips
    raise SystemExit(
        f"Could not resolve state FIPS for {grower}/{farm}; pass --state-fips explicitly"
    )


def _write_csv(frame: pd.DataFrame, path: Path) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, date_format="%Y-%m-%d")
    return {"path": str(path), "rows": int(len(frame)), "columns": int(len(frame.columns))}


def _check(
    checks: list[dict[str, Any]],
    check_id: str,
    status: str,
    detail: str,
    values: dict[str, Any] | None = None,
) -> None:
    payload: dict[str, Any] = {"id": check_id, "status": status, "detail": detail}
    if values:
        payload["values"] = values
    checks.append(payload)


def _overall_status(checks: list[dict[str, Any]]) -> str:
    statuses = {check["status"] for check in checks}
    if "fail" in statuses:
        return "fail"
    if "warn" in statuses:
        return "warn"
    return "pass"


def _print_check_inputs(
    boundary_path: Path,
    weather_path: Path,
    manifest_path: Path,
    cdl_paths: dict[int, Path],
) -> bool:
    required = [
        ("field boundary", boundary_path),
        ("daily weather", weather_path),
        ("sentinel manifest", manifest_path),
    ]
    ok = True
    for label, path in required:
        exists = path.exists()
        print(f"{'OK  ' if exists else 'MISS'} {label}: {path}")
        ok = ok and exists

    for year, path in sorted(cdl_paths.items()):
        exists = path.exists()
        level = "OK  " if exists else ("WARN" if year < 2021 else "MISS")
        print(f"{level} CDL {year}: {path}")
        if year >= 2021:
            ok = ok and exists
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grower", default=DEFAULT_GROWER)
    parser.add_argument("--farm", default=DEFAULT_FARM)
    parser.add_argument("--field", default=DEFAULT_FIELD)
    parser.add_argument("--start-year", type=int, default=DEFAULT_START_YEAR)
    parser.add_argument("--end-year", type=int, default=DEFAULT_END_YEAR)
    parser.add_argument("--season-start", default="04-01", help="MM-DD, default 04-01")
    parser.add_argument("--season-end", default="10-31", help="MM-DD, default 10-31")
    parser.add_argument(
        "--min-valid-fraction",
        type=float,
        default=DEFAULT_MIN_VALID_FRACTION,
        help="Reject NDVI scenes below this in-field valid-pixel fraction (default 0.50)",
    )
    parser.add_argument(
        "--state-fips",
        default=None,
        help="Two-digit state FIPS for CDL rasters; resolved from farm metadata by default",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output directory; defaults to <runtime>/eda/assignment-3-phase1",
    )
    parser.add_argument(
        "--check-inputs",
        action="store_true",
        help="Validate input paths and exit without writing outputs",
    )
    args = parser.parse_args(argv)

    if args.start_year > args.end_year:
        raise SystemExit("--start-year must be <= --end-year")
    season_start = parse_month_day(args.season_start)
    season_end = parse_month_day(args.season_end)
    state_fips = args.state_fips or _resolve_state_fips(args.grower, args.farm)

    field_path = field_dir(args.grower, args.farm, args.field)
    boundary_path = field_boundary_path(args.grower, args.farm, args.field)
    weather_path = field_weather_path(args.grower, args.farm, args.field)
    manifest_path = field_satellite_dir(args.grower, args.farm, args.field) / "sentinel" / "manifest.json"
    composition_path = farm_cdl_preferred_full_composition_path(args.grower, args.farm)
    cdl_paths = {
        year: shared_cdl_state_raster_path(year, state_fips)
        for year in range(CROP_HISTORY_START_YEAR, args.end_year + 1)
    }

    if args.check_inputs:
        ok = _print_check_inputs(boundary_path, weather_path, manifest_path, cdl_paths)
        print(f"composition cross-check: {composition_path} (exists={composition_path.exists()})")
        return 0 if ok else 1

    for label, path in (
        ("field boundary", boundary_path),
        ("daily weather", weather_path),
        ("sentinel manifest", manifest_path),
    ):
        if not path.exists():
            raise SystemExit(f"Missing {label}: {path}")
    missing_cdl = [
        year for year in range(args.start_year, args.end_year + 1)
        if not cdl_paths[year].exists()
    ]
    if missing_cdl:
        raise SystemExit(f"Missing required CDL rasters for years: {missing_cdl}")

    out_dir = (
        ensure_data_root_path(args.out)
        if args.out is not None
        else ensure_data_root_path(DATA_ROOT / "eda" / "assignment-3-phase1")
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    tables_dir = out_dir / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)

    print("Assignment #3 Phase 1: field-season data foundation")
    print(f"field: {args.grower}/{args.farm}/{args.field} ({field_path})")
    print(f"years: {args.start_year}-{args.end_year}; window: {args.season_start}-{args.season_end}")
    print(f"units: U.S. customary presentation; metric source retained")
    print(f"GDD: capped base-10 degC, converted to degF-days (x{C_DAY_TO_F_DAY})")
    print(f"CDL state FIPS: {state_fips}")

    boundary = load_boundary(boundary_path)

    print("\n[1/5] Reading daily weather ...")
    weather, weather_qc = load_field_weather(
        weather_path,
        start_year=args.start_year,
        end_year=args.end_year,
        season_start=season_start,
        season_end=season_end,
    )

    print("[2/5] Extracting field-masked Sentinel NDVI observations ...")
    ndvi = extract_ndvi_observations(
        field_dir=field_path,
        runtime_base=DATA_ROOT,
        boundary=boundary,
        start_year=args.start_year,
        end_year=args.end_year,
        season_start=season_start,
        season_end=season_end,
        min_valid_fraction=args.min_valid_fraction,
    )

    print("[3/5] Building CDL crop history ...")
    crops = build_crop_history(
        field_slug=args.field,
        boundary=boundary,
        start_year=CROP_HISTORY_START_YEAR,
        end_year=args.end_year,
        cdl_raster_for_year=lambda year: cdl_paths[year],
        composition_path=composition_path if composition_path.exists() else None,
    )

    print("[4/5] Aligning NDVI observations with daily weather ...")
    ndvi_panel = build_ndvi_panel(ndvi, weather, crops)
    daily_panel = build_daily_panel(weather, ndvi, crops)
    summary = summarize_years(weather, ndvi, crops)

    print("[5/5] Writing tables and validation summary ...")
    excluded = ndvi[(ndvi["qc_status"] != "pass") | (ndvi["qc_warning"].astype(str) != "")]
    excluded = excluded.sort_values("scene_date").reset_index(drop=True)

    written: dict[str, Any] = {}
    written["daily_weather"] = _write_csv(
        weather, tables_dir / "season_daily_weather.csv"
    )
    written["ndvi_observations"] = _write_csv(
        ndvi, tables_dir / "season_ndvi_observations.csv"
    )
    written["ndvi_qc"] = _write_csv(excluded, tables_dir / "season_ndvi_qc.csv")
    written["ndvi_panel"] = _write_csv(
        ndvi_panel, tables_dir / "season_ndvi_panel.csv"
    )
    written["daily_panel"] = _write_csv(
        daily_panel, tables_dir / "season_panel_daily.csv"
    )
    written["crop_history"] = _write_csv(
        crops, tables_dir / "season_crop_history.csv"
    )
    written["year_summary"] = _write_csv(
        summary, tables_dir / "season_year_summary.csv"
    )

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    checks: list[dict[str, Any]] = []
    expected_days = weather_qc["season_days_expected"]
    observed_days = weather_qc["season_days_observed"]
    if observed_days == expected_days and not weather_qc["missing_season_dates"]:
        _check(
            checks,
            "weather_dates_complete",
            "pass",
            f"{observed_days}/{expected_days} season days present",
        )
    else:
        _check(
            checks,
            "weather_dates_complete",
            "fail",
            f"{observed_days}/{expected_days} season days present; "
            f"{len(weather_qc['missing_season_dates'])} missing dates",
            {"missing_dates": weather_qc["missing_season_dates"][:20]},
        )

    _check(
        checks,
        "weather_no_duplicate_dates",
        "pass" if not weather_qc["duplicate_dates"] else "fail",
        f"{len(weather_qc['duplicate_dates'])} duplicate dates",
        {"duplicate_dates": weather_qc["duplicate_dates"][:20]},
    )
    _check(
        checks,
        "weather_values_finite",
        "pass" if not weather_qc["nonfinite_values"] else "fail",
        f"non-finite counts: {weather_qc['nonfinite_values']}",
    )
    _check(
        checks,
        "weather_temperature_consistency",
        "pass" if not weather_qc["inverted_temperature_dates"] else "fail",
        f"{len(weather_qc['inverted_temperature_dates'])} days with T2M_MAX < T2M_MIN",
    )
    _check(
        checks,
        "weather_precipitation_nonnegative",
        "pass" if not weather_qc["negative_precipitation_dates"] else "fail",
        f"{len(weather_qc['negative_precipitation_dates'])} negative precipitation days",
    )

    total_scenes = int(len(ndvi))
    failed_scenes = ndvi[ndvi["qc_status"] != "pass"]
    _check(
        checks,
        "ndvi_scene_accounting",
        "pass",
        f"{total_scenes} manifest scenes processed; {len(failed_scenes)} excluded",
        {
            "total": total_scenes,
            "used": int(ndvi["used_in_panel"].sum()),
            "excluded": int(len(failed_scenes)),
        },
    )
    unrecorded = failed_scenes[failed_scenes["qc_reason"].astype(str).str.strip() == ""]
    _check(
        checks,
        "ndvi_exclusions_documented",
        "pass" if unrecorded.empty else "fail",
        f"{len(failed_scenes)} excluded scenes; all have reasons",
    )

    per_year_used = ndvi[ndvi["used_in_panel"]].groupby("year").size().to_dict()
    sparse_years = [
        year for year in range(args.start_year, args.end_year + 1)
        if int(per_year_used.get(year, 0)) < 5
    ]
    _check(
        checks,
        "ndvi_seasonal_coverage",
        "pass" if not sparse_years else "warn",
        f"in-season observations per year: {per_year_used}",
        {"sparse_years": sparse_years},
    )
    gap_by_year = {}
    for year in sorted(ndvi["year"].unique()):
        scenes = ndvi[(ndvi["year"] == year) & ndvi["used_in_panel"]].sort_values("scene_date")
        gap = (
            int(scenes["scene_date"].diff().dt.days.max()) if len(scenes) > 1 else 0
        )
        gap_by_year[int(year)] = gap
    large_gaps = [year for year, gap in gap_by_year.items() if gap > 45]
    _check(
        checks,
        "ndvi_gap_check",
        "pass" if not large_gaps else "warn",
        f"maximum in-season scene gap by year: {gap_by_year}",
        {"years_over_45_days": large_gaps},
    )

    panel_years = range(args.start_year, args.end_year + 1)
    missing_crops = [
        int(row["year"])
        for _, row in crops.iterrows()
        if int(row["year"]) in panel_years and str(row["crop_name"]) == "Unknown"
    ]
    _check(
        checks,
        "cdl_crop_complete",
        "pass" if not missing_crops else "fail",
        f"dominant crop resolved for all {args.start_year}-{args.end_year} years",
        {"missing_years": missing_crops},
    )
    low_purity = [
        {"year": int(row["year"]), "purity_pct": float(row["purity_pct"])}
        for _, row in crops.iterrows()
        if int(row["year"]) in panel_years and float(row["purity_pct"]) < 80.0
    ]
    _check(
        checks,
        "cdl_crop_purity",
        "pass" if not low_purity else "warn",
        "dominant-class purity >= 80% for all panel years",
        {"low_purity_years": low_purity},
    )
    mismatches = crops[crops["composition_check"] == "mismatch"]
    _check(
        checks,
        "cdl_composition_crosscheck",
        "pass" if mismatches.empty else "warn",
        f"{len(mismatches)} mismatches against the existing 2019-2023 composition table",
        {
            "mismatch_years": [int(year) for year in mismatches["year"].tolist()],
        },
    )

    weather_dates = set(weather["date"])
    missing_weather_join = [
        date.strftime("%Y-%m-%d")
        for date in ndvi_panel["date"]
        if date not in weather_dates
    ]
    _check(
        checks,
        "ndvi_weather_alignment",
        "pass" if not missing_weather_join else "fail",
        f"{len(ndvi_panel)} in-season NDVI observations joined to daily weather",
        {"dates_without_weather": missing_weather_join[:20]},
    )

    observed_ndvi_days = int(daily_panel["ndvi_observed"].sum())
    interpolation_ok = observed_ndvi_days == int(len(ndvi_panel))
    _check(
        checks,
        "no_synthetic_daily_ndvi",
        "pass" if interpolation_ok else "fail",
        f"daily panel has NDVI on exactly {observed_ndvi_days} observation dates "
        f"(expected {len(ndvi_panel)}); all other days are blank",
    )
    _check(
        checks,
        "daily_panel_row_count",
        "pass" if len(daily_panel) == expected_days else "fail",
        f"{len(daily_panel)} daily rows for {expected_days} expected season days",
    )

    direct_gdd_f = np.maximum(
        0.0,
        (np.minimum(weather["temp_max_f"], GDD_CAP_F) + weather["temp_min_f"]) / 2.0
        - GDD_BASE_F,
    )
    gdd_max_delta = float(np.max(np.abs(direct_gdd_f - weather["gdd_f_daily"])))
    _check(
        checks,
        "gdd_unit_consistency",
        "pass" if gdd_max_delta <= 1e-6 else "fail",
        "Fahrenheit GDD equals the Celsius capped calculation scaled by 9/5",
        {"max_abs_delta_degf_days": gdd_max_delta},
    )
    precip_max_delta = float(
        np.max(np.abs(weather["precip_in"] * 25.4 - weather["precip_mm"]))
    )
    _check(
        checks,
        "precipitation_unit_consistency",
        "pass" if precip_max_delta <= 1e-9 else "fail",
        "inches round-trip to the millimetre source value",
        {"max_abs_delta_mm": precip_max_delta},
    )

    used = ndvi[ndvi["used_in_panel"]].copy()
    range_bad = used[
        (used["ndvi_p05"] > used["ndvi_mean"])
        | (used["ndvi_mean"] > used["ndvi_p95"])
        | (used["ndvi_p05"] < -1.0)
        | (used["ndvi_p95"] > 1.0)
    ]
    _check(
        checks,
        "ndvi_statistic_ranges",
        "pass" if range_bad.empty else "fail",
        f"{len(used)} used scenes have p05 <= mean <= p95 within [-1, 1]",
        {
            "bad_dates": [
                date.strftime("%Y-%m-%d") for date in range_bad["scene_date"].tolist()
            ]
        },
    )

    peak_by_year = {
        int(year): float(group["ndvi_mean"].max())
        for year, group in used.groupby("year")
    }
    unusual_peaks = [
        year for year, peak in peak_by_year.items() if not 0.30 <= peak <= 1.0
    ]
    _check(
        checks,
        "ndvi_peak_sanity",
        "pass" if not unusual_peaks else "warn",
        f"season peak NDVI by year: {peak_by_year}",
        {"years_outside_0.30_to_1.00": unusual_peaks},
    )

    temp_outliers = weather[
        (weather["temp_max_f"] > 130.0)
        | (weather["temp_max_f"] < -40.0)
        | (weather["temp_min_f"] > 110.0)
        | (weather["temp_min_f"] < -60.0)
    ]
    precip_outliers = weather[weather["precip_in"] > 10.0]
    _check(
        checks,
        "weather_value_ranges",
        "pass" if temp_outliers.empty and precip_outliers.empty else "warn",
        f"{len(temp_outliers)} temperature outliers; "
        f"{len(precip_outliers)} daily precipitation outliers over 10 in",
        {
            "temperature_dates": [
                date.strftime("%Y-%m-%d") for date in temp_outliers["date"].tolist()
            ],
            "precipitation_dates": [
                date.strftime("%Y-%m-%d") for date in precip_outliers["date"].tolist()
            ],
        },
    )

    anomalies = {
        "ndvi_peak_mean_by_year": peak_by_year,
        "ndvi_statistic_range_failures": [
            date.strftime("%Y-%m-%d") for date in range_bad["scene_date"].tolist()
        ],
        "temperature_outlier_dates": [
            date.strftime("%Y-%m-%d") for date in temp_outliers["date"].tolist()
        ],
        "daily_precipitation_over_10_in_dates": [
            date.strftime("%Y-%m-%d") for date in precip_outliers["date"].tolist()
        ],
    }

    overall = _overall_status(checks)
    validation = {
        "status": overall,
        "generated_at": utc_timestamp(),
        "field": {
            "grower": args.grower,
            "farm": args.farm,
            "field": args.field,
            "field_dir": str(field_path),
            "state_fips": state_fips,
        },
        "parameters": {
            "start_year": args.start_year,
            "end_year": args.end_year,
            "season_start": f"{season_start[0]:02d}-{season_start[1]:02d}",
            "season_end": f"{season_end[0]:02d}-{season_end[1]:02d}",
            "min_valid_fraction": args.min_valid_fraction,
            "crop_history_start_year": CROP_HISTORY_START_YEAR,
            "gdd_method": "capped base-10 degC mean of capped T2M_MAX and T2M_MIN",
        },
        "units": {
            "presentation": "U.S. customary",
            "temperature": {
                "source": "degC",
                "presentation": "degF",
                "formula": f"F = C * {C_TO_F_SCALE} + {C_TO_F_OFFSET}",
            },
            "precipitation": {
                "source": "mm",
                "presentation": "inches",
                "formula": f"in = mm / 25.4 (factor {MM_TO_INCHES:.12f})",
            },
            "gdd": {
                "source": "degC-days",
                "presentation": "degF-days",
                "formula": "degF-day = degC-day * 9/5",
                "base": f"{GDD_BASE_C} degC = {GDD_BASE_F} degF",
                "cap": f"{GDD_CAP_C} degC = {GDD_CAP_F} degF",
                "daily_definition": (
                    "max(0, (min(T2M_MAX, 30 degC) + T2M_MIN) / 2 - 10 degC)"
                ),
            },
        },
        "coverage": {
            "weather": weather_qc,
            "ndvi": {
                "scenes_total": total_scenes,
                "scenes_in_season": int(ndvi["in_season"].sum()),
                "scenes_used": int(ndvi["used_in_panel"].sum()),
                "scenes_excluded": int(len(failed_scenes)),
                "excluded_scenes": [
                    {
                        "scene_date": row["scene_date"].strftime("%Y-%m-%d"),
                        "scene_id": row["scene_id"],
                        "reason": row["qc_reason"],
                        "detail": row["qc_detail"],
                        "valid_pixel_fraction": float(row["valid_pixel_fraction"]),
                    }
                    for _, row in failed_scenes.iterrows()
                ],
                "observations_per_year": {
                    int(year): int(count) for year, count in per_year_used.items()
                },
                "maximum_gap_days_per_year": gap_by_year,
                "largest_gap_window_per_year": {
                    int(row["year"]): {
                        "days": int(row["ndvi_max_gap_days"]),
                        "start": str(row["ndvi_gap_start"]),
                        "end": str(row["ndvi_gap_end"]),
                    }
                    for _, row in summary.iterrows()
                },
            },
            "daily_panel": {
                "rows": int(len(daily_panel)),
                "weather_columns": [
                    column
                    for column in daily_panel.columns
                    if column
                    not in {
                        "ndvi_mean",
                        "ndvi_p05",
                        "ndvi_p95",
                        "ndvi_range",
                        "valid_pixel_fraction",
                        "ndvi_observed",
                        "crop_name",
                    }
                ],
                "ndvi_observation_dates": observed_ndvi_days,
            },
        },
        "crop_history": crops.to_dict(orient="records"),
        "anomalies": anomalies,
        "checks": checks,
    }
    validation_path = out_dir / "validation_summary.json"
    write_json(validation_path, validation)

    # ------------------------------------------------------------------
    # Reproducibility manifest
    # ------------------------------------------------------------------
    inputs: list[dict[str, Any]] = [
        file_record(boundary_path, DATA_ROOT),
        file_record(weather_path, DATA_ROOT),
        file_record(manifest_path, DATA_ROOT),
    ]
    if composition_path.exists():
        inputs.append(file_record(composition_path, DATA_ROOT))
    for _, row in ndvi.iterrows():
        ndvi_path = Path(row["ndvi_path"])
        if not ndvi_path.is_absolute():
            ndvi_path = DATA_ROOT / ndvi_path
        inputs.append(file_record(ndvi_path, DATA_ROOT))
    for year, path in sorted(cdl_paths.items()):
        inputs.append(
            file_record(
                path,
                DATA_ROOT,
                hash_file=False,
                note="large CDL state raster; size and mtime recorded instead of hash",
            )
        )

    outputs: list[dict[str, Any]] = []
    for key, record in written.items():
        outputs.append(
            {
                "table": key,
                **file_record(Path(record["path"]), DATA_ROOT),
                "rows": record["rows"],
                "columns": record["columns"],
            }
        )
    outputs.append(
        {
            "table": "validation_summary",
            **file_record(validation_path, DATA_ROOT),
        }
    )

    manifest = {
        "label": "assignment-3-phase1",
        "generated_at": utc_timestamp(),
        "script": display_path(Path(__file__), DATA_ROOT),
        "parameters": validation["parameters"],
        "units": validation["units"],
        "inputs": inputs,
        "outputs": outputs,
        "result": {
            "status": overall,
            "years": [args.start_year, args.end_year],
            "ndvi_scenes_used": int(ndvi["used_in_panel"].sum()),
            "ndvi_scenes_excluded": int(len(failed_scenes)),
            "weather_days": int(len(weather)),
        },
    }
    manifest_path_out = out_dir / "manifest.json"
    write_json(manifest_path_out, manifest)

    print("\nOutputs:")
    print(f"  {out_dir}")
    for record in written.values():
        print(f"  - {Path(record['path']).name}: {record['rows']} rows")
    print(f"  - validation_summary.json: status={overall}")
    print(f"  - manifest.json")

    print("\nCoverage:")
    print(summary.to_string(index=False))

    print("\nQC:")
    for _, row in failed_scenes.iterrows():
        print(
            f"  EXCLUDED {row['scene_date']:%Y-%m-%d} {row['scene_id']}: "
            f"{row['qc_reason']} ({row['qc_detail']})"
        )
    if failed_scenes.empty:
        print("  no scenes excluded")

    print("\nChecks:")
    for check in checks:
        print(f"  [{check['status'].upper()}] {check['id']}: {check['detail']}")

    return 0 if overall != "fail" else 2


if __name__ == "__main__":
    raise SystemExit(main())
