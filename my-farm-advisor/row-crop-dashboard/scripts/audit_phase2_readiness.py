#!/usr/bin/env python3
"""Audit Phase 2 readiness before/alongside Phase 3 integration.

Example:
    export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
    python my-farm-advisor/row-crop-dashboard/scripts/audit_phase2_readiness.py \
      --output reports/final-project/phase-3/phase2_readiness_audit.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_SKILL_ROOT = _SCRIPT_DIR.parent
_SRC = _SKILL_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from row_crop_dashboard.config import load_config  # noqa: E402
from row_crop_dashboard.provenance import to_json_safe, write_json  # noqa: E402
from row_crop_dashboard.readiness import audit_phase2_readiness  # noqa: E402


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
        "--output",
        default=None,
        help="Optional JSON output path for the readiness audit report",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config(args.config, args.data_root)
    report = to_json_safe(audit_phase2_readiness(config))
    if args.output:
        write_json(Path(args.output), report)
    print(
        f"Phase 2 readiness audit: {'PASS' if report['passed'] else 'FAIL'} "
        f"({report['check_count']} checks, {report['failed_count']} failed)"
    )
    for check in report["checks"]:
        print(f"  [{'PASS' if check['passed'] else 'FAIL'}] {check['id']}: {check['description']}")
    print(f"Documented remaining coverage gaps: {len(report['remaining_coverage_gaps'])}")
    if args.output:
        print(f"Audit report: {args.output}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
