#!/usr/bin/env python3
"""Validate the Phase 4 analytical metrics and soil intelligence outputs.

Example:
    export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
    python my-farm-advisor/row-crop-dashboard/scripts/validate_analytics.py \
      --reproducibility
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
from row_crop_dashboard.analytics_validation import validate_analytics_outputs  # noqa: E402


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
        help="Optional analytics output directory; defaults to configured output subdir",
    )
    parser.add_argument(
        "--skip-preservation",
        action="store_true",
        help="Skip the Phase 2 baseline preservation check",
    )
    parser.add_argument(
        "--reproducibility",
        action="store_true",
        help="Rebuild into a temporary directory and compare analytical output hashes",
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
    report = validate_analytics_outputs(
        config,
        output_dir=args.output_dir,
        check_preservation=not args.skip_preservation,
        check_reproducibility=args.reproducibility,
        hash_all_baseline=args.hash_all_baseline,
    )
    print(
        f"Phase 4 validation: {'PASS' if report['passed'] else 'FAIL'} "
        f"({report['check_count']} checks, {report['failed_count']} failed)"
    )
    for check in report["checks"]:
        print(f"  [{'PASS' if check['passed'] else 'FAIL'}] {check['id']}: {check['description']}")
        if not check["passed"]:
            details = check.get("details") or {}
            if isinstance(details, dict) and details.get("errors"):
                for error in details["errors"][:20]:
                    print(f"      - {error}")
    print(f"Validation report: {report['report_path']}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
