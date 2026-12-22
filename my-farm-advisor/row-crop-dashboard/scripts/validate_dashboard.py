#!/usr/bin/env python3
"""Validate the Phase 5 read-only Row Crop Intelligence Dashboard.

Checks dashboard files and docs, versioned runtime output hashes against the
configured snapshot and manifests, Phase 2 baseline preservation, scope/filter
behavior, overview/crop/rotation metrics, weather/climate views, sensor-
separated NDVI views and correction/scaling audit, interactive map layers,
static soil views, coverage/provenance, read-only guards, and Streamlit
AppTest smoke interactions. Legacy configs remain the default; a Phase 6
config with sentinel2_correction enabled validates the separately versioned
corrected-Sentinel-2 outputs and Phase 6 investigation/presentation checks.

Example:
    export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
    python my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
      --hash-all-baseline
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

from row_crop_dashboard.analytics_config import load_analytics_config  # noqa: E402
from row_crop_dashboard.dashboard_validation import (  # noqa: E402
    DEFAULT_PHASE6_RUNTIME_SNAPSHOT,
    DEFAULT_RUNTIME_SNAPSHOT,
    snapshot_runtime_outputs,
    validate_dashboard,
)
from row_crop_dashboard.provenance import write_json  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        default=str(_SKILL_ROOT / "config" / "story_east_phase4.json"),
        help="Path to the Phase 4/5 scope configuration JSON",
    )
    parser.add_argument(
        "--data-root",
        default=None,
        help="Absolute runtime root; defaults to DATA_PIPELINE_DATA_ROOT",
    )
    parser.add_argument(
        "--skip-preservation",
        action="store_true",
        help="Skip the Phase 2 baseline preservation check",
    )
    parser.add_argument(
        "--skip-app-smoke",
        action="store_true",
        help="Skip the Streamlit AppTest smoke/interaction check",
    )
    parser.add_argument(
        "--hash-all-baseline",
        action="store_true",
        help="Recompute SHA-256 for every baseline file during preservation check",
    )
    parser.add_argument(
        "--report-path",
        default=None,
        help="Optional validation summary JSON output path",
    )
    parser.add_argument(
        "--write-snapshot",
        action="store_true",
        help=(
            "Write the current configured integrated/analytics runtime output "
            "hashes to the selected snapshot file before validating"
        ),
    )
    parser.add_argument(
        "--snapshot-path",
        default=None,
        help=(
            "Path to the runtime output hash snapshot JSON; defaults to the "
            "Phase 5 snapshot for legacy configs or the Phase 6 snapshot for "
            "corrected-Sentinel-2 configs"
        ),
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_analytics_config(args.config, args.data_root)
    phase6 = bool(config.base.sentinel2_correction_enabled)
    snapshot_path = Path(
        args.snapshot_path
        or (DEFAULT_PHASE6_RUNTIME_SNAPSHOT if phase6 else DEFAULT_RUNTIME_SNAPSHOT)
    )
    if args.write_snapshot:
        snapshot = snapshot_runtime_outputs(config)
        snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(snapshot_path, snapshot)
        print(f"Wrote runtime output snapshot ({snapshot['file_count']} files): {snapshot_path}")
    report = validate_dashboard(
        config,
        check_preservation=not args.skip_preservation,
        hash_all_baseline=args.hash_all_baseline,
        check_app_smoke=not args.skip_app_smoke,
        report_path=args.report_path,
    )
    print(
        f"{'Phase 6' if phase6 else 'Phase 5'} validation: "
        f"{'PASS' if report['passed'] else 'FAIL'} "
        f"({report['check_count']} checks, {report['failed_count']} failed)"
    )
    for check in report["checks"]:
        print(
            f"  [{'PASS' if check['passed'] else 'FAIL'}] {check['id']}: "
            f"{check['description']}"
        )
        if not check["passed"]:
            details = check.get("details") or {}
            if isinstance(details, dict) and details.get("errors"):
                for error in details["errors"][:20]:
                    print(f"      - {error}")
    print(f"Validation report: {report['report_path']}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
