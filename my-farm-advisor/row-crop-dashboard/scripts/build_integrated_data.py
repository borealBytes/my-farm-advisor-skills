#!/usr/bin/env python3
"""Build the Phase 3 integrated agricultural data model.

Example:
    export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
    python my-farm-advisor/row-crop-dashboard/scripts/build_integrated_data.py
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

from row_crop_dashboard.config import load_config  # noqa: E402
from row_crop_dashboard.integrate import build_integrated_dataset  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        default=str(_SKILL_ROOT / "config" / "story_east_phase3.json"),
        help="Path to the Phase 3 configuration JSON",
    )
    parser.add_argument(
        "--data-root",
        default=None,
        help="Absolute runtime root; defaults to DATA_PIPELINE_DATA_ROOT",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional output directory; defaults to the configured runtime output subdir",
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
    config = load_config(args.config, args.data_root)
    result = build_integrated_dataset(
        config,
        output_dir=args.output_dir,
        check_preservation=not args.skip_preservation,
        hash_all_baseline=args.hash_all_baseline,
    )
    manifest = result["manifest"]
    scope = manifest["scope"]
    print(
        f"Built integrated model for {scope['grower_slug']} / {scope['farm_slug']} "
        f"({scope['field_count']} fields, {scope['field_year_count']} field-years, "
        f"{scope['years'][0]}-{scope['years'][-1]})"
    )
    for key, record in manifest["outputs"].items():
        print(
            f"  {key}: {record['rows']} rows, {record['bytes']} bytes, "
            f"sha256={record['sha256'][:12]}... -> {record['relative_path']}"
        )
    coverage = manifest["coverage"]
    print(
        f"NDVI observations: {coverage['ndvi']['sensors']['sentinel']['scenes']} Sentinel + "
        f"{coverage['ndvi']['sensors']['landsat']['scenes']} Landsat scenes; "
        f"soil property rows: {sum(item['long_property_rows'] for item in coverage['soil']['sources'].values())}"
    )
    print(f"Explicit annual gap field-years: {len(coverage['gaps'])}")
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
