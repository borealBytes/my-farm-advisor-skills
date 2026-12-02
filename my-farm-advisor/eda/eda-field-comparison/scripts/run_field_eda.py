#!/usr/bin/env python3
"""Run the Phase 1 field-comparison EDA (A2, B1, C3).

Outputs are written only under the runtime EDA directory:

    ${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-comparison/<profile>/

The script never writes to the grower/farm source tree.  It validates the
dataset contract first, then renders the requested figures and their CSVs.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MODULE_ROOT = Path(__file__).resolve().parent.parent
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

import matplotlib

matplotlib.use("Agg")

from src import __version__
from src.contract import ensure_valid, validate_dataset
from src.load import (
    DataError,
    load_counties,
    load_dataset,
    load_profile,
    resolve_data_root,
)
from src.plots_boundary import plot_a2
from src.plots_cdl import plot_b1
from src.plots_weather import plot_c3

IMPLEMENTED = {
    "a2": "Field boundary maps and geometry table",
    "b1": "Dominant CDL crop sequence heatmaps",
    "c3": "Farm-year precipitation/GDD climate space",
}
PLANNED = {
    "a1": "Field-size distribution",
    "a3": "Selected vs eligible sample coverage",
    "b2": "Farm-year crop composition",
    "b3": "Rotation transition comparison",
    "c1": "Seasonal climatology",
    "c2": "Growing-season distributions",
}


def _parse_figures(raw: str) -> list[str]:
    requested = [item.strip().lower() for item in raw.split(",") if item.strip()]
    unknown = [item for item in requested if item not in IMPLEMENTED]
    if unknown:
        raise SystemExit(
            f"Unknown figure id(s): {', '.join(unknown)}. "
            f"Implemented: {', '.join(IMPLEMENTED)}"
        )
    if not requested:
        raise SystemExit("No figures requested")
    return requested


def _resolve_profile(name_or_path: str) -> Path:
    candidate = Path(name_or_path).expanduser()
    if candidate.is_file():
        return candidate.resolve()
    return (MODULE_ROOT / "profiles" / f"{name_or_path}.json").resolve()


def _manifest(
    *,
    profile: dict[str, Any],
    profile_path: Path,
    data_root: Path,
    output_dir: Path,
    farms,
    counties,
    validation,
    artifacts: dict[str, dict[str, Path]],
) -> dict[str, Any]:
    inputs = {}
    for key, farm in farms.items():
        inputs[key] = {
            "grower": farm.grower,
            "farm": farm.farm,
            "boundary": farm.paths["boundary"],
            "boundary_rows": int(len(farm.boundary)),
            "cdl": farm.paths["cdl"],
            "cdl_rows": int(len(farm.cdl)),
            "weather_files": farm.paths["weather_files"],
            "weather_rows": int(len(farm.weather)),
        }
    return {
        "module": "eda-field-comparison",
        "module_version": __version__,
        "phase": "phase-1",
        "profile": profile["profile"],
        "profile_path": str(profile_path),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_root": str(data_root),
        "output_dir": str(output_dir),
        "figures": {
            figure_id: str(paths["figure"])
            for figure_id, paths in artifacts.items()
            if "figure" in paths
        },
        "tables": {
            f"{figure_id}_{table_name}": str(path)
            for figure_id, paths in artifacts.items()
            for table_name, path in paths.items()
            if table_name != "figure"
        },
        "validation": {
            "passed": validation.passed,
            "check_count": len(validation.checks),
            "checks": [asdict(check) for check in validation.checks],
        },
        "summary": validation.summary,
        "power_cells": validation.power_cells,
        "inputs": inputs,
        "county_layer": (
            None
            if counties is None
            else {
                "path": counties.path,
                "source_name": counties.source_name,
                "vintage": counties.vintage,
                "feature_count": int(len(counties.frame)),
            }
        ),
        "caveats": profile.get("limitations", []),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Phase 1 field-level EDA for the Assignment 2 profile."
    )
    parser.add_argument(
        "--profile",
        default="assignment2",
        help="Profile name under profiles/ or a path to a profile JSON (default: assignment2)",
    )
    parser.add_argument(
        "--data-root",
        default=None,
        help="Runtime root containing data-pipeline/ (default: DATA_PIPELINE_DATA_ROOT)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Output directory (default: <data-root>/data-pipeline/eda/field-comparison/<profile>)",
    )
    parser.add_argument(
        "--figures",
        default="a2,b1,c3",
        help="Comma-separated figure ids to render (default: a2,b1,c3)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List implemented and planned figures, then exit",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list:
        print("Implemented in Phase 1:")
        for key, description in IMPLEMENTED.items():
            print(f"  {key:3s}  {description}")
        print("\nPlanned for Phase 2:")
        for key, description in PLANNED.items():
            print(f"  {key:3s}  {description}")
        return 0

    figure_ids = _parse_figures(args.figures)
    profile_path = _resolve_profile(args.profile)
    profile = load_profile(profile_path)
    data_root = resolve_data_root(args.data_root)
    output_dir = (
        Path(args.out).expanduser().resolve()
        if args.out
        else data_root / "data-pipeline" / "eda" / "field-comparison" / profile["profile"]
    )

    print("Phase 1 field-comparison EDA")
    print(f"  profile : {profile['profile']} ({profile_path})")
    print(f"  data    : {data_root}")
    print(f"  output  : {output_dir}")

    farms = load_dataset(profile, data_root)
    counties = load_counties(profile, data_root)
    validation = validate_dataset(farms, profile, counties)

    for check in validation.checks:
        status = "PASS" if check.passed else "FAIL"
        print(f"  [{status}] {check.check_id}: {check.detail}")

    if not validation.passed:
        ensure_valid(validation)
        return 1

    print(
        f"Contract: {len(validation.checks)}/{len(validation.checks)} checks passed"
    )
    print(
        "POWER cells: "
        + ", ".join(
            f"{farms[key].state}={len(rows)}"
            for key, rows in validation.power_cells.items()
        )
    )

    figures_dir = output_dir / "figures"
    tables_dir = output_dir / "tables"
    figures_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    years = [int(year) for year in profile["expected"]["cdl_years"]]
    artifacts: dict[str, dict[str, Path]] = {}

    if "a2" in figure_ids:
        artifacts["a2"] = plot_a2(
            farms,
            counties,
            figures_dir / "a2_boundary_maps.png",
            tables_dir / "a2_field_boundaries.csv",
        )
        print(f"  wrote {artifacts['a2']['figure']}")

    if "b1" in figure_ids:
        artifacts["b1"] = plot_b1(
            farms,
            years,
            figures_dir / "b1_crop_sequence.png",
            tables_dir / "b1_dominant_crop.csv",
            tables_dir / "b1_rotation_summary.csv",
        )
        print(f"  wrote {artifacts['b1']['figure']}")

    if "c3" in figure_ids:
        artifacts["c3"] = plot_c3(
            farms,
            figures_dir / "c3_climate_space.png",
            tables_dir / "c3_climate_space.csv",
        )
        print(f"  wrote {artifacts['c3']['figure']}")

    manifest = _manifest(
        profile=profile,
        profile_path=profile_path,
        data_root=data_root,
        output_dir=output_dir,
        farms=farms,
        counties=counties,
        validation=validation,
        artifacts=artifacts,
    )
    manifest_path = output_dir / "run_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )

    print("\nArtifacts:")
    for figure_id, paths in artifacts.items():
        for name, path in paths.items():
            print(f"  {figure_id}/{name}: {path}")
    print(f"  manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except DataError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
