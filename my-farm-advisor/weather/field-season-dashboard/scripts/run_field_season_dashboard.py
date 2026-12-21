#!/usr/bin/env python3
"""Generate one validated field-season weather + Sentinel NDVI dashboard.

Example:
    export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
    python my-farm-advisor/weather/field-season-dashboard/scripts/run_field_season_dashboard.py \
      --field ia-r3 --year 2023 \
      --repo-output reports/assignment-3/dashboards/ia-r3_2023_field_season_dashboard.png
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SKILL_ROOT = Path(__file__).resolve().parents[1]
_SRC = _SKILL_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from field_season_dashboard import (  # noqa: E402
    DEFAULT_MIN_VALID_FRACTION,
    run_field_season_dashboard,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--field", required=True, help="Field slug, e.g. ia-r3")
    parser.add_argument("--year", required=True, type=int, help="Calendar year")
    parser.add_argument("--grower", default=None, help="Grower slug (auto-discovered if omitted)")
    parser.add_argument("--farm", default=None, help="Farm slug (auto-discovered if omitted)")
    parser.add_argument(
        "--data-root",
        default=None,
        help="Absolute runtime root; defaults to DATA_PIPELINE_DATA_ROOT",
    )
    parser.add_argument(
        "--repo-output",
        default=None,
        help="Optional repository-accessible PNG path (relative to current directory or absolute)",
    )
    parser.add_argument(
        "--runtime-output-dir",
        default=None,
        help="Optional runtime output directory; defaults to field derived/dashboards",
    )
    parser.add_argument(
        "--min-valid-fraction",
        type=float,
        default=DEFAULT_MIN_VALID_FRACTION,
        help="Minimum field-masked valid pixel fraction per in-season scene",
    )
    parser.add_argument("--dpi", type=int, default=200)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = run_field_season_dashboard(
        field_slug=args.field,
        year=args.year,
        grower_slug=args.grower,
        farm_slug=args.farm,
        data_root=args.data_root,
        repo_output=args.repo_output,
        runtime_output_dir=args.runtime_output_dir,
        min_valid_fraction=args.min_valid_fraction,
        dpi=args.dpi,
    )
    validation = result["validation"]
    print(
        f"Field: {result['field']} ({result['grower_slug']} / {result['farm_slug']}) "
        f"· Year: {result['year']}"
    )
    if result["location_label"]:
        print(f"Location: {result['location_label']}")
    crop = result["crop"]
    print(
        f"Crop: {crop['crop_name']} ({crop['pct']:.2f}% of field pixels; "
        f"code {crop['crop_code']})"
    )
    weather = result["weather_summary"]
    print(
        f"Weather: {weather['season_days']} growing-season days · "
        f"precip {weather['precip_total_mm']:.1f} mm · "
        f"hot days {weather['hot_days_ge_30c']} · extreme {weather['extreme_heat_days_ge_35c']} · "
        f"frost {weather['frost_days_le_0c']} · GDD {weather['gdd_total_c_day']:.1f} °C-day"
    )
    ndvi = result["ndvi_summary"]
    print(
        f"Sentinel NDVI: {ndvi['in_season_scene_count']} in-season scenes "
        f"(of {ndvi['total_year_scenes']} year scenes) · "
        f"min valid {ndvi['min_valid_fraction']:.2%} · "
        f"observed peak {ndvi['peak_mean_ndvi']:.2f} on {ndvi['peak_date']}"
    )
    print(
        "Events: "
        + ", ".join(f"{name}={count}" for name, count in result["event_counts"].items())
    )
    print(
        f"Validation: {'PASS' if validation['passed'] else 'FAIL'} "
        f"({validation['check_count']} checks, {validation['failed_count']} failed, "
        f"{validation['warning_count']} warnings)"
    )
    print(f"Runtime PNG: {result['outputs']['runtime_png']}")
    if result["outputs"].get("repository_png"):
        print(f"Repository PNG: {result['outputs']['repository_png']}")
    print(f"Manifest: {result['outputs']['runtime_sidecars']['manifest']}")
    print(f"Validation report: {result['outputs']['runtime_sidecars']['validation']}")
    return 0 if validation["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
