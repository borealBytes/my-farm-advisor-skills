#!/usr/bin/env python3
"""Offline checks for the Assignment #3 field-season storyline dashboards.

The renderer already validates its own outputs. This wrapper adds report-level
checks (README, manifest, and the five expected PNG paths) so a reviewer can run
one command after rendering.

Usage:
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/runtime
  cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
      scripts/tests/check_season_storylines.py \
      --report-dir /absolute/path/to/repo/my-farm-advisor/data-pipeline/reports/assignment-3-season-storylines
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_SCRIPTS_DIR / "lib"))

from lib.manifest import read_json  # noqa: E402
from reporting.render_season_storylines import (  # noqa: E402
    DEFAULT_FIELD,
    DEFAULT_YEARS,
    resolve_tables_dir,
    validate_outputs,
)


def _add(checks: list[dict[str, Any]], check_id: str, status: str, detail: str) -> None:
    checks.append({"id": check_id, "status": status, "detail": detail})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--tables-dir", type=Path, default=None)
    parser.add_argument("--field", default=DEFAULT_FIELD)
    parser.add_argument("--years", type=int, nargs="+", default=list(DEFAULT_YEARS))
    args = parser.parse_args(argv)

    report_dir = Path(args.report_dir).expanduser().resolve()
    tables_dir = resolve_tables_dir(args.tables_dir)
    years = [int(year) for year in args.years]

    result = validate_outputs(
        report_dir,
        tables_dir,
        years,
        field=args.field,
    )
    checks: list[dict[str, Any]] = list(result["checks"])

    readme = report_dir / "README.md"
    _add(
        checks,
        "report_readme_present",
        "pass" if readme.exists() else "fail",
        str(readme),
    )

    manifest = read_json(report_dir / "manifest.json", default=None)
    if not manifest:
        _add(checks, "manifest_present", "fail", "missing or unreadable manifest.json")
    else:
        _add(
            checks,
            "manifest_present",
            "pass",
            f"generated_at={manifest.get('generated_at')}",
        )
        manifest_paths = {str(item.get("path")) for item in manifest.get("outputs", [])}
        expected = {
            f"figures/fig_{args.field}_{year}_season_storyline.png" for year in years
        }
        missing = sorted(expected.difference(manifest_paths))
        _add(
            checks,
            "manifest_lists_all_figures",
            "pass" if not missing else "fail",
            f"{len(expected)} expected figures"
            + (f"; missing: {missing}" if missing else ""),
        )
        status = str(manifest.get("validation", {}).get("status", ""))
        _add(
            checks,
            "manifest_validation_status",
            "pass" if status == "pass" else "fail",
            f"recorded status: {status or 'missing'}",
        )

    statuses = {check["status"] for check in checks}
    overall = "fail" if "fail" in statuses else ("warn" if "warn" in statuses else "pass")
    print(f"Dashboard check status: {overall}")
    for check in checks:
        print(f"  [{check['status'].upper():4}] {check['id']}: {check['detail']}")
    return 0 if overall != "fail" else 2


if __name__ == "__main__":
    raise SystemExit(main())
