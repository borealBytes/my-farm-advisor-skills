#!/usr/bin/env python3
"""Build the Phase 4 analytical metrics and soil intelligence outputs.

Example:
    export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
    python my-farm-advisor/row-crop-dashboard/scripts/build_analytics.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_SKILL_ROOT = _SCRIPT_DIR.parent
_SRC = _SKILL_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from row_crop_dashboard.analytics_build import build_analytics_dataset  # noqa: E402
from row_crop_dashboard.analytics_config import load_analytics_config  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        default=str(_SKILL_ROOT / "config" / "story_east_phase4.json"),
        help="Path to the Phase 4 configuration JSON",
    )
    parser.add_argument(
        "--data-root",
        default=None,
        help="Absolute runtime root; defaults to DATA_PIPELINE_DATA_ROOT",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional output directory; defaults to the configured runtime analytics subdir",
    )
    parser.add_argument(
        "--skip-preservation",
        action="store_true",
        help="Skip the Phase 2 baseline preservation scan (useful for temporary builds)",
    )
    parser.add_argument(
        "--hash-all-baseline",
        action="store_true",
        help="Recompute SHA-256 for every baseline file during preservation check",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_analytics_config(args.config, args.data_root)
    result = build_analytics_dataset(
        config,
        output_dir=args.output_dir,
        check_preservation=not args.skip_preservation,
        hash_all_baseline=args.hash_all_baseline,
    )
    manifest = result["manifest"]
    scope = manifest["scope"]
    print(
        f"Built Phase 4 analytical layer for {scope['grower_slug']} / {scope['farm_slug']} "
        f"({scope['field_count']} fields, {scope['field_year_count']} field-years, "
        f"{scope['years'][0]}-{scope['years'][-1]})"
    )
    for key, record in manifest["outputs"].items():
        rows = record.get("rows")
        row_text = f"{rows} rows, " if rows is not None else ""
        print(
            f"  {key}: {row_text}{record['bytes']} bytes, "
            f"sha256={record['sha256'][:12]}... -> {record['relative_path']}"
        )
    coverage = manifest["coverage"]
    print(
        f"NDVI field-year-sensor rows: {coverage['ndvi_field_year_sensor_rows']}; "
        f"missing eligible rows: {coverage['ndvi_missing_eligible_field_year_sensor_rows']}; "
        f"observations preserved: {coverage['ndvi_observation_rows_preserved']}"
    )
    print(
        f"Soil SSURGO map-unit/component rows: {coverage['soil_ssurgo_map_unit_component_rows']}; "
        f"SoilGrids depth rows: {coverage['soilgrids_depth_rows']}; "
        f"missing-data notices: {coverage['missing_data_notice_rows']}"
    )
    print(f"Manifest: {result['manifest_path']}")
    preservation = manifest.get("preservation")
    if preservation:
        print(
            f"Preservation: {'PASS' if preservation['preserved'] else 'FAIL'} "
            f"(baseline changed={preservation['baseline_files_changed']}, "
            f"missing={preservation['baseline_files_missing']}, "
            f"unexpected new={len(preservation['unexpected_new_files'])})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
