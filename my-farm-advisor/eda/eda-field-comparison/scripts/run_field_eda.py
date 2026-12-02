#!/usr/bin/env python3
"""Run the field-comparison EDA (A1-A4, B1-B3, C1-C3).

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
from src.plots_climatology import plot_c1
from src.plots_composition import plot_b2
from src.plots_coverage import plot_a3
from src.plots_distributions import plot_c2
from src.plots_field_size import plot_a1
from src.plots_geometry import plot_a4
from src.plots_rotation import plot_b3
from src.plots_weather import plot_c3

IMPLEMENTED = {
    "a1": "Field-size distribution",
    "a2": "Field boundary maps and geometry table",
    "a3": "Selected vs eligible sample coverage",
    "a4": "Field-boundary geometry comparison",
    "b1": "Dominant CDL crop sequence heatmaps",
    "b2": "Farm-year crop composition",
    "b3": "Rotation transition comparison",
    "c1": "Seasonal climatology",
    "c2": "Growing-season distributions",
    "c3": "Farm-year precipitation/GDD climate space",
}
PLANNED: dict[str, str] = {}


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
            "csb_selection": farm.paths.get("csb_selection"),
            "weather_files": farm.paths["weather_files"],
            "weather_rows": int(len(farm.weather)),
        }
    return {
        "module": "eda-field-comparison",
        "module_version": __version__,
        "phase": "phase-2",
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


def _merge_manifest(existing: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """Splice a subset run into the previous manifest without losing artifacts."""
    merged = dict(existing)
    for key in (
        "module",
        "module_version",
        "phase",
        "profile",
        "profile_path",
        "generated_at",
        "data_root",
        "output_dir",
        "validation",
        "summary",
        "power_cells",
        "inputs",
        "county_layer",
        "caveats",
    ):
        if key in current:
            merged[key] = current[key]
    merged["figures"] = {**existing.get("figures", {}), **current.get("figures", {})}
    merged["tables"] = {**existing.get("tables", {}), **current.get("tables", {})}
    return merged


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Field-level EDA for the Assignment 2 profile."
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
        default="a1,a2,a3,a4,b1,b2,b3,c1,c2,c3",
        help="Comma-separated figure ids to render (default: all ten figures)",
    )
    parser.add_argument(
        "--manifest-mode",
        choices=("replace", "merge"),
        default="replace",
        help=(
            "replace writes a manifest for this run only; merge keeps existing "
            "artifact entries and adds or updates the rendered ones"
        ),
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List implemented figures, then exit",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list:
        print("Implemented figures:")
        for key, description in IMPLEMENTED.items():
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

    print("Field-comparison EDA")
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

    if "a1" in figure_ids:
        artifacts["a1"] = plot_a1(
            farms,
            figures_dir / "a1_field_size_distribution.png",
            tables_dir / "a1_field_size_distribution.csv",
        )
        print(f"  wrote {artifacts['a1']['figure']}")

    if "a2" in figure_ids:
        artifacts["a2"] = plot_a2(
            farms,
            counties,
            figures_dir / "a2_boundary_maps.png",
            tables_dir / "a2_field_boundaries.csv",
        )
        print(f"  wrote {artifacts['a2']['figure']}")

    if "a3" in figure_ids:
        artifacts["a3"] = plot_a3(
            farms,
            figures_dir / "a3_sample_coverage.png",
            tables_dir / "a3_eligible_quintiles.csv",
            tables_dir / "a3_selected_fields.csv",
        )
        print(f"  wrote {artifacts['a3']['figure']}")

    if "a4" in figure_ids:
        artifacts["a4"] = plot_a4(
            farms,
            figures_dir / "a4_boundary_geometry.png",
            tables_dir / "a4_boundary_geometry.csv",
            tables_dir / "a4_boundary_geometry_summary.csv",
        )
        print(f"  wrote {artifacts['a4']['figure']}")

    if "b1" in figure_ids:
        artifacts["b1"] = plot_b1(
            farms,
            years,
            figures_dir / "b1_crop_sequence.png",
            tables_dir / "b1_dominant_crop.csv",
            tables_dir / "b1_rotation_summary.csv",
        )
        print(f"  wrote {artifacts['b1']['figure']}")

    if "b2" in figure_ids:
        artifacts["b2"] = plot_b2(
            farms,
            years,
            figures_dir / "b2_crop_composition.png",
            tables_dir / "b2_crop_composition.csv",
            tables_dir / "b2_crop_composition_summary.csv",
        )
        print(f"  wrote {artifacts['b2']['figure']}")

    if "b3" in figure_ids:
        artifacts["b3"] = plot_b3(
            farms,
            years,
            figures_dir / "b3_rotation_transitions.png",
            tables_dir / "b3_rotation_transitions.csv",
            tables_dir / "b3_rotation_summary.csv",
        )
        print(f"  wrote {artifacts['b3']['figure']}")

    if "c1" in figure_ids:
        artifacts["c1"] = plot_c1(
            farms,
            figures_dir / "c1_seasonal_climatology.png",
            tables_dir / "c1_seasonal_climatology.csv",
        )
        print(f"  wrote {artifacts['c1']['figure']}")

    if "c2" in figure_ids:
        artifacts["c2"] = plot_c2(
            farms,
            figures_dir / "c2_growing_season_distributions.png",
            tables_dir / "c2_growing_season_cells.csv",
            tables_dir / "c2_growing_season_summary.csv",
        )
        print(f"  wrote {artifacts['c2']['figure']}")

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
    if args.manifest_mode == "merge" and manifest_path.is_file():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest = _merge_manifest(existing, manifest)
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
