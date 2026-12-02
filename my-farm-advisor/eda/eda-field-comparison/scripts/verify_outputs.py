#!/usr/bin/env python3
"""Read-only verifier for the approved Assignment 2 outputs and synthesis.

The verifier never regenerates figures, never writes files, and never reads raw
farm data for analysis.  It checks:

* approved figure and table hashes (Phase 1, Phase 2, and the A4 addendum)
* the 43 source-input hashes recorded in ``synthesis/validation_summary.json``
* CSV row counts and analytical invariants
* metric-ledger traceability (source table and source columns exist)
* finding traceability (every cited metric and figure exists)
* the frozen Phase 2 commit is an ancestor of ``HEAD``

Usage::

    python scripts/verify_outputs.py --profile assignment2
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

MODULE_ROOT = Path(__file__).resolve().parent.parent
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from src.load import DataError, load_profile, resolve_data_root
from src.synthesis import (
    APPROVED_FIGURE_HASHES,
    APPROVED_TABLE_HASHES,
    PHASE2_COMMIT,
    TABLE_FILES,
    SynthesisError,
    discover_source_inputs,
    load_manifest,
    load_tables,
    repo_root,
    resolve_output_dir,
    sha256_file,
)

EXPECTED_ROWS = {
    "a1_field_size_distribution.csv": 30,
    "a2_field_boundaries.csv": 30,
    "a3_eligible_quintiles.csv": 30,
    "a3_selected_fields.csv": 30,
    "a4_boundary_geometry.csv": 30,
    "a4_boundary_geometry_summary.csv": 4,
    "b1_dominant_crop.csv": 150,
    "b1_rotation_summary.csv": 30,
    "b2_crop_composition.csv": 120,
    "b2_crop_composition_summary.csv": 15,
    "b3_rotation_transitions.csv": 120,
    "b3_rotation_summary.csv": 6,
    "c1_seasonal_climatology.csv": 36,
    "c2_growing_season_cells.csv": 25,
    "c2_growing_season_summary.csv": 5,
    "c3_climate_space.csv": 40,
}

EXPECTED_COUNTS = {
    "farms": 3,
    "fields": 30,
    "field_years": 150,
    "transitions": 120,
    "power_cells": 5,
    "cell_years": 25,
    "farm_years": 15,
    "monthly_cell_years": 300,
    "boundary_geometry_fields": 30,
    "boundary_geometry_farms": 3,
    "boundary_geometry_summary_rows": 4,
}

EXPECTED_SOURCE_INPUTS = 43


class Checker:
    def __init__(self) -> None:
        self.results: list[tuple[bool, str, str]] = []

    def check(self, check_id: str, fn: Callable[[], str]) -> None:
        try:
            detail = fn()
        except Exception as exc:  # noqa: BLE001 - report every failure in one pass
            message = str(exc) or type(exc).__name__
            self.results.append((False, check_id, message))
        else:
            self.results.append((True, check_id, detail))

    def finish(self) -> int:
        width = max(len(check_id) for _, check_id, _ in self.results)
        for passed, check_id, detail in self.results:
            status = "PASS" if passed else "FAIL"
            print(f"[{status}] {check_id.ljust(width)}  {detail}")
        failed = [check_id for passed, check_id, _ in self.results if not passed]
        print()
        print(f"Verification: {len(self.results) - len(failed)}/{len(self.results)} checks passed")
        if failed:
            print("Failed checks: " + ", ".join(failed))
            return 1
        return 0


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _resolve_profile(name_or_path: str) -> Path:
    candidate = Path(name_or_path).expanduser()
    if candidate.is_file():
        return candidate.resolve()
    return (MODULE_ROOT / "profiles" / f"{name_or_path}.json").resolve()


def _manifest_lookup(manifest: dict[str, Any], dotted: str) -> Any:
    current: Any = manifest
    for part in dotted.split("."):
        _assert(isinstance(current, dict), f"manifest path is not an object: {dotted}")
        _assert(part in current, f"manifest path missing: {dotted}")
        current = current[part]
    return current


def _read_findings(path: Path) -> str:
    _assert(path.is_file(), f"missing findings: {path}")
    text = path.read_text(encoding="utf-8")
    _assert(len(text) > 1000, "findings document is unexpectedly short")
    return text


def _finding_blocks(text: str) -> list[tuple[str, str]]:
    parts = re.split(r"\n### Finding ", text)
    _assert(len(parts) > 1, "no findings found")
    blocks = []
    for part in parts[1:]:
        title, _, body = part.partition("\n")
        blocks.append((f"Finding {title.strip()}", body))
    return blocks


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify approved Assignment 2 outputs and the Phase 3 synthesis."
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
        help="Phase 2 output directory (default: <data-root>/data-pipeline/eda/field-comparison/<profile>)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        profile_path = _resolve_profile(args.profile)
        profile = load_profile(profile_path)
        data_root = resolve_data_root(args.data_root)
        output_dir = resolve_output_dir(
            profile["profile"], explicit=args.out, data_root=str(data_root)
        )
    except (DataError, SynthesisError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    synthesis_dir = output_dir / "synthesis"
    checker = Checker()

    print("Phase 3 field-comparison verification")
    print(f"  profile : {profile['profile']} ({profile_path})")
    print(f"  data    : {data_root}")
    print(f"  output  : {output_dir}")
    print()

    # --- Approved output hashes -------------------------------------------
    def check_figure_hashes() -> str:
        for filename, expected in APPROVED_FIGURE_HASHES.items():
            path = output_dir / "figures" / filename
            _assert(path.is_file(), f"missing figure: {filename}")
            actual = sha256_file(path)
            _assert(actual == expected, f"figure changed: {filename}")
        return f"{len(APPROVED_FIGURE_HASHES)} figures match the approved hashes"

    def check_table_hashes() -> str:
        for filename, expected in APPROVED_TABLE_HASHES.items():
            path = output_dir / "tables" / filename
            _assert(path.is_file(), f"missing table: {filename}")
            actual = sha256_file(path)
            _assert(actual == expected, f"table changed: {filename}")
        return f"{len(APPROVED_TABLE_HASHES)} tables match the approved hashes"

    checker.check("approved-figure-hashes", check_figure_hashes)
    checker.check("approved-table-hashes", check_table_hashes)

    manifest = load_manifest(output_dir)
    tables = load_tables(output_dir)
    by_filename = {TABLE_FILES[key]: frame for key, frame in tables.items()}

    # --- Row counts --------------------------------------------------------
    def check_row_counts() -> str:
        for filename, expected in EXPECTED_ROWS.items():
            frame = by_filename[filename]
            _assert(
                len(frame) == expected,
                f"{filename}: {len(frame)} rows, expected {expected}",
            )
        return f"{len(EXPECTED_ROWS)} tables have the expected row counts"

    checker.check("csv-row-counts", check_row_counts)

    # --- A1 invariants -----------------------------------------------------
    def check_a1() -> str:
        frame = by_filename["a1_field_size_distribution.csv"]
        _assert(frame["field_id"].nunique() == 30, "A1 must contain 30 unique fields")
        per_farm = frame.groupby("farm")
        _assert(len(per_farm) == 3, "A1 must contain 3 farms")
        for farm, sub in per_farm:
            _assert(len(sub) == 10, f"A1 {farm}: expected 10 fields")
            mix = sub["crop"].value_counts().to_dict()
            _assert(mix.get("Corn", 0) == 5, f"A1 {farm}: expected 5 corn fields")
            _assert(mix.get("Soybeans", 0) == 5, f"A1 {farm}: expected 5 soybean fields")
            _assert(
                sorted(sub["within_farm_rank"].astype(int)) == list(range(1, 11)),
                f"A1 {farm}: ranks must run 1..10",
            )
            _assert((sub["area_ha"] > 0).all(), f"A1 {farm}: non-positive area")
            total = float(sub["farm_total_ha"].iloc[0])
            _assert(
                abs(float(sub["area_ha"].sum()) - total) < 0.11,
                f"A1 {farm}: area sum does not match farm_total_ha",
            )
        return "30 fields, 3 farms, 5+5 crop mix, ranks, and area totals agree"

    checker.check("a1-field-invariants", check_a1)

    # --- A2 provenance -----------------------------------------------------
    def check_a2() -> str:
        frame = by_filename["a2_field_boundaries.csv"]
        _assert(frame["field_id"].nunique() == 30, "A2 must contain 30 unique fields")
        for column in ("county_outline_source", "county_outline_vintage"):
            _assert(column in frame.columns, f"A2 missing column: {column}")
            _assert(
                frame[column].notna().all() and (frame[column].astype(str) != "").all(),
                f"A2 {column} must be populated",
            )
        sources = set(frame["county_outline_source"].astype(str))
        vintages = set(frame["county_outline_vintage"].astype(str))
        _assert(sources == {"census-tiger-line"}, f"A2 county source: {sources}")
        _assert(vintages == {"2025"}, f"A2 county vintage: {vintages}")
        return "30 fields; county outlines are Census TIGER 2025"

    checker.check("a2-provenance", check_a2)

    # --- A3 invariants -----------------------------------------------------
    def check_a3() -> str:
        eligible = by_filename["a3_eligible_quintiles.csv"]
        selected = by_filename["a3_selected_fields.csv"]
        _assert(
            len(eligible) == 3 * 2 * 5,
            "A3 eligible table must be 3 farms x 2 crops x 5 quintiles",
        )
        for (farm, crop), sub in eligible.groupby(["farm", "crop"]):
            _assert(
                sorted(sub["quintile"].astype(int)) == [1, 2, 3, 4, 5],
                f"A3 {farm}/{crop}: quintiles must be 1..5",
            )
            total = int(sub["eligible_total"].iloc[0])
            _assert(
                int(sub["eligible_count"].sum()) == total,
                f"A3 {farm}/{crop}: quintile counts do not sum to eligible_total",
            )
            _assert(
                abs(float(sub["eligible_share_pct"].sum()) - 100.0) < 1e-6,
                f"A3 {farm}/{crop}: shares do not close to 100%",
            )
        _assert(len(selected) == 30, "A3 selected table must contain 30 fields")
        _assert(
            set(selected["selection_origin"]) <= {"new", "existing"},
            "A3 selection_origin must be new or existing",
        )
        new = selected[selected["selection_origin"] == "new"]
        existing = selected[selected["selection_origin"] == "existing"]
        _assert(new["assigned_quintile"].notna().all(), "A3 new fields need a quintile")
        _assert(
            set(new["assigned_quintile"].dropna().astype(int)) <= {1, 2, 3, 4, 5},
            "A3 new-field quintiles must be in 1..5",
        )
        _assert(existing["assigned_quintile"].isna().all(), "A3 existing fields have no quintile")
        for farm, sub in selected.groupby("farm"):
            _assert(len(sub) == 10, f"A3 {farm}: expected 10 selected fields")
        return "eligible counts close per farm/crop; new vs existing origins valid"

    checker.check("a3-selection-invariants", check_a3)

    # --- A4 projected geometry ---------------------------------------------
    def check_a4_geometry() -> str:
        frame = by_filename["a4_boundary_geometry.csv"]
        boundaries = by_filename["a2_field_boundaries.csv"]
        _assert(frame["field_id"].nunique() == 30, "A4 must contain 30 unique fields")
        _assert(frame["farm_key"].nunique() == 3, "A4 must contain 3 farms")
        for farm, sub in frame.groupby("farm_key"):
            _assert(len(sub) == 10, f"A4 {farm}: expected 10 fields")
            mix = sub["crop"].value_counts().to_dict()
            _assert(mix.get("Corn", 0) == 5, f"A4 {farm}: expected 5 corn fields")
            _assert(mix.get("Soybeans", 0) == 5, f"A4 {farm}: expected 5 soybean fields")
            _assert((sub["area_ha_geom"] > 0).all(), f"A4 {farm}: non-positive area")
            _assert(
                (sub["perimeter_m"] > 0).all(), f"A4 {farm}: non-positive perimeter"
            )
            compactness = sub["compactness_polsby_popper"]
            _assert(
                ((compactness > 0) & (compactness <= 1.0 + 1e-9)).all(),
                f"A4 {farm}: compactness outside (0, 1]",
            )
            _assert(
                (sub["bbox_width_m"] > 0).all()
                and (sub["bbox_height_m"] > 0).all(),
                f"A4 {farm}: non-positive bounding-box dimension",
            )
            _assert(
                (sub["bbox_aspect_ratio"] >= 1.0 - 1e-9).all(),
                f"A4 {farm}: bounding-box aspect ratio below 1",
            )
            _assert(
                float(sub["area_agreement_pct"].abs().max()) < 0.2,
                f"A4 {farm}: geometry area differs from the CSB attribute by 0.2% or more",
            )
        merged = frame[
            ["field_id", "area_ha_geom", "perimeter_m", "compactness_polsby_popper"]
        ].merge(
            boundaries[
                ["field_id", "area_ha_geom", "perimeter_m", "compactness_polsby_popper"]
            ],
            on="field_id",
            suffixes=("_a4", "_a2"),
            validate="one_to_one",
        )
        _assert(len(merged) == 30, "A4 and A2 field IDs do not match one-to-one")
        for column in ("area_ha_geom", "perimeter_m", "compactness_polsby_popper"):
            _assert(
                np.allclose(
                    merged[f"{column}_a4"],
                    merged[f"{column}_a2"],
                    rtol=1e-6,
                    atol=1e-9,
                ),
                f"A4 {column} disagrees with the approved A2 geometry table",
            )
        return "30 fields; projected geometry, compactness, and A2 agreement valid"

    checker.check("a4-geometry-invariants", check_a4_geometry)

    def check_a4_summary() -> str:
        summary = by_filename["a4_boundary_geometry_summary.csv"]
        _assert(len(summary) == 4, "A4 summary must contain 3 farms plus an ALL row")
        _assert(
            set(summary["farm_key"].astype(str)) == {"il", "ia", "ne", "ALL"},
            "A4 summary farm keys must be il, ia, ne, and ALL",
        )
        farms = summary[summary["farm_key"] != "ALL"]
        _assert(len(farms) == 3, "A4 summary must contain three farm rows")
        _assert(
            int(farms["fields"].sum()) == 30,
            "A4 farm rows must account for all 30 fields",
        )
        all_row = summary[summary["farm_key"] == "ALL"].iloc[0]
        _assert(int(all_row["fields"]) == 30, "A4 ALL row must contain 30 fields")
        for _, row in summary.iterrows():
            low = float(row["compactness_min"])
            median = float(row["compactness_median"])
            high = float(row["compactness_max"])
            _assert(
                low > 0 and low <= median <= high <= 1.0 + 1e-9,
                f"A4 summary {row['farm_key']}: compactness summary is not ordered",
            )
            rho = float(row["spearman_area_compactness"])
            _assert(
                np.isfinite(rho) and -1.0 <= rho <= 1.0,
                f"A4 summary {row['farm_key']}: Spearman value is invalid",
            )
            _assert(
                int(row["spearman_n"]) == int(row["fields"]),
                f"A4 summary {row['farm_key']}: Spearman n does not match field count",
            )
        return "4 summary rows; compactness ranges and Spearman values agree"

    checker.check("a4-summary-consistency", check_a4_summary)

    # --- B1 invariants -----------------------------------------------------
    def check_b1() -> str:
        frame = by_filename["b1_dominant_crop.csv"]
        _assert(frame["field_id"].nunique() == 30, "B1 must contain 30 fields")
        _assert(
            sorted(frame["year"].astype(int).unique()) == [2019, 2020, 2021, 2022, 2023],
            "B1 years must be 2019-2023",
        )
        per_field = frame.groupby("field_id")
        _assert((per_field.size() == 5).all(), "B1 must have five years per field")
        return "150 field-years, 30 fields, 2019-2023"

    checker.check("b1-crop-history-invariants", check_b1)

    # --- B2 composition closure -------------------------------------------
    def check_b2() -> str:
        composition = by_filename["b2_crop_composition.csv"]
        summary = by_filename["b2_crop_composition_summary.csv"]
        _assert(len(summary) == 15, "B2 summary must contain 15 farm-years")
        for (farm, year), sub in composition.groupby(["farm", "year"]):
            total = float(sub["share_of_field_area_pct"].sum())
            _assert(
                abs(total - 100.0) < 1e-6,
                f"B2 {farm} {year}: composition sums to {total:.8f}%",
            )
        for _, row in summary.iterrows():
            total = (
                float(row["corn_share_pct"])
                + float(row["soybean_share_pct"])
                + float(row["minor_crop_share_pct"])
                + float(row["unmapped_share_pct"])
            )
            _assert(
                abs(total - 100.0) < 1e-6,
                f"B2 summary {row['farm']} {row['year']} sums to {total:.8f}%",
            )
        return "15 farm-years; composition closes to 100% in both tables"

    checker.check("b2-composition-closure", check_b2)

    # --- B3 transition accounting -----------------------------------------
    def check_b3() -> str:
        transitions = by_filename["b3_rotation_transitions.csv"]
        summary = by_filename["b3_rotation_summary.csv"]
        _assert(len(transitions) == 120, "B3 must contain 120 transitions")
        _assert(
            len(transitions) == 30 * 4,
            "B3 must contain four transitions per field",
        )
        eligible = int(transitions["matrix_eligible"].sum())
        _assert(eligible == 118, f"B3 matrix-eligible transitions: {eligible}, expected 118")
        _assert(
            int(summary["transitions"].sum()) == eligible,
            "B3 summary transitions do not match the eligible transition count",
        )
        for _, row in summary.iterrows():
            transitions_n = int(row["transitions"])
            same = int(row["same_crop_transitions"])
            expected = same / transitions_n * 100.0
            _assert(
                abs(float(row["persistence_pct"]) - expected) < 1e-6,
                f"B3 {row['farm']}/{row['from_crop']}: persistence mismatch",
            )
        return "120 transitions, 118 matrix-eligible, summary accounting agrees"

    checker.check("b3-transition-accounting", check_b3)

    # --- C1 seasonal structure --------------------------------------------
    def check_c1() -> str:
        frame = by_filename["c1_seasonal_climatology.csv"]
        _assert(len(frame) == 36, "C1 must contain 36 farm-month rows")
        _assert(frame["farm"].nunique() == 3, "C1 must contain 3 farms")
        for farm, sub in frame.groupby("farm"):
            _assert(
                sorted(sub["month"].astype(int)) == list(range(1, 13)),
                f"C1 {farm}: months must be 1..12",
            )
            _assert(
                int(sub["n_cells"].iloc[0]) in (1, 2),
                f"C1 {farm}: unexpected POWER cell count",
            )
            _assert(
                int(sub["n_years"].iloc[0]) == 5,
                f"C1 {farm}: expected five weather years",
            )
            _assert(
                int(sub["n_cell_years"].iloc[0])
                == int(sub["n_cells"].iloc[0]) * int(sub["n_years"].iloc[0]),
                f"C1 {farm}: cell-year count does not match cells x years",
            )
        return "36 farm-months; months, cells, and cell-years agree"

    checker.check("c1-climatology-invariants", check_c1)

    # --- C2 cell-year structure -------------------------------------------
    def check_c2() -> str:
        cells = by_filename["c2_growing_season_cells.csv"]
        summary = by_filename["c2_growing_season_summary.csv"]
        _assert(len(cells) == 25, "C2 must contain 25 cell-years")
        _assert(cells["cell_id"].nunique() == 5, "C2 must contain 5 POWER cells")
        _assert(
            sorted(cells["year"].astype(int).unique()) == [2021, 2022, 2023, 2024, 2025],
            "C2 years must be 2021-2025",
        )
        per_cell = cells.groupby("cell_id")
        _assert((per_cell.size() == 5).all(), "C2 must have five years per cell")
        _assert(len(summary) == 5, "C2 summary must contain 5 cells")
        return "25 cell-years = 5 cells x 5 years; summary has 5 cells"

    checker.check("c2-cell-structure", check_c2)

    # --- C3 level structure ------------------------------------------------
    def check_c3() -> str:
        frame = by_filename["c3_climate_space.csv"]
        counts = frame["level"].value_counts().to_dict()
        _assert(counts.get("farm_year_mean") == 15, "C3 must contain 15 farm-year rows")
        _assert(counts.get("power_cell_year") == 25, "C3 must contain 25 cell-year rows")
        return "C3 has 15 farm-year and 25 cell-year rows"

    checker.check("c3-level-structure", check_c3)

    # --- Synthesis outputs -------------------------------------------------
    expected_outputs = (
        "key_findings.md",
        "key_metrics.csv",
        "figure_index.csv",
        "validation_summary.json",
        "README.md",
    )

    def check_synthesis_outputs() -> str:
        for name in expected_outputs:
            path = synthesis_dir / name
            _assert(path.is_file(), f"missing synthesis output: {name}")
            _assert(path.stat().st_size > 0, f"empty synthesis output: {name}")
        return f"{len(expected_outputs)} synthesis outputs are present"

    checker.check("synthesis-outputs", check_synthesis_outputs)

    metrics_path = synthesis_dir / "key_metrics.csv"
    findings_path = synthesis_dir / "key_findings.md"
    figure_index_path = synthesis_dir / "figure_index.csv"
    validation_path = synthesis_dir / "validation_summary.json"

    if metrics_path.is_file() and findings_path.is_file() and figure_index_path.is_file() and validation_path.is_file():
        metrics = pd.read_csv(metrics_path)
        figure_index = pd.read_csv(figure_index_path)
        validation = json.loads(validation_path.read_text(encoding="utf-8"))

        # --- Metric ledger traceability -----------------------------------
        def check_metric_traceability() -> str:
            _assert(metrics["metric_id"].is_unique, "metric_id must be unique")
            _assert(len(metrics) > 0, "metric ledger is empty")
            for _, row in metrics.iterrows():
                source = str(row["source_table"]).strip()
                columns = [
                    token.strip()
                    for token in str(row["source_columns"]).split(",")
                    if token.strip()
                ]
                _assert(columns, f"{row['metric_id']}: no source columns")
                if source == "run_manifest.json":
                    for column in columns:
                        _manifest_lookup(manifest, column)
                else:
                    _assert(
                        source in by_filename,
                        f"{row['metric_id']}: unknown source table {source}",
                    )
                    frame = by_filename[source]
                    for column in columns:
                        _assert(
                            column in frame.columns,
                            f"{row['metric_id']}: {source} has no column {column}",
                        )
                figure_id = str(row["figure_id"])
                _assert(
                    figure_id in set(figure_index["figure_id"]) or figure_id == "ALL",
                    f"{row['metric_id']}: unknown figure id {figure_id}",
                )
            return f"{len(metrics)} metrics resolve to existing tables and columns"

        checker.check("metric-traceability", check_metric_traceability)

        # --- Figure index --------------------------------------------------
        def check_figure_index() -> str:
            expected_ids = list(
                ("a1", "a2", "a3", "a4", "b1", "b2", "b3", "c1", "c2", "c3")
            )
            _assert(
                sorted(figure_index["figure_id"].astype(str)) == sorted(expected_ids),
                "figure_index must contain exactly the ten figure ids",
            )
            for _, row in figure_index.iterrows():
                figure_path = output_dir / str(row["figure_path"])
                _assert(
                    figure_path.is_file(),
                    f"figure_index points to a missing figure: {row['figure_path']}",
                )
                for table_path in str(row["table_paths"]).split(";"):
                    table_path = table_path.strip()
                    _assert(
                        (output_dir / table_path).is_file(),
                        f"figure_index points to a missing table: {table_path}",
                    )
            return "ten figures and their tables resolve"

        checker.check("figure-index", check_figure_index)

        # --- Findings traceability ----------------------------------------
        def check_findings() -> str:
            text = _read_findings(findings_path)
            metric_ids = set(metrics["metric_id"].astype(str))
            figure_ids = set(figure_index["figure_id"].astype(str))
            referenced_metrics: set[str] = set()
            referenced_figures: set[str] = set()
            blocks = _finding_blocks(text)
            _assert(len(blocks) >= 6, "expected at least six findings")
            for title, body in blocks:
                for required in (
                    "**Observation level:**",
                    "**What we found:**",
                    "**What this means in an agricultural context:**",
                    "**Figure:**",
                    "**Traceability:**",
                ):
                    _assert(required in body, f"{title} is missing {required}")
                figure_match = re.search(r"\*\*Figure:\*\*\s*([^\n]+)", body)
                _assert(figure_match is not None, f"{title} has no figure reference")
                for figure in figure_match.group(1).split(","):
                    figure = figure.strip().lower().rstrip(".")
                    _assert(figure in figure_ids, f"{title} cites unknown figure {figure}")
                    referenced_figures.add(figure)
                trace_match = re.search(r"\*\*Traceability:\*\*\s*([^\n]+)", body)
                _assert(trace_match is not None, f"{title} has no traceability line")
                tokens = re.findall(r"`([A-Z][A-Z0-9_]+)`", trace_match.group(1))
                _assert(tokens, f"{title} has no metric references")
                for token in tokens:
                    _assert(
                        token in metric_ids,
                        f"{title} cites unknown metric {token}",
                    )
                    referenced_metrics.add(token)
            return (
                f"{len(blocks)} findings; {len(referenced_metrics)} metrics and "
                f"{len(referenced_figures)} figures are traced"
            )

        checker.check("findings-traceability", check_findings)

        # --- Validation summary --------------------------------------------
        def check_validation_summary() -> str:
            _assert(validation.get("phase") == "phase-3", "validation phase must be phase-3")
            _assert(
                validation.get("phase2_commit") == PHASE2_COMMIT,
                "validation phase2_commit does not match the frozen commit",
            )
            contract = validation.get("contract", {})
            _assert(contract.get("passed") is True, "contract did not pass")
            _assert(int(contract.get("check_count", 0)) == 96, "contract check count is not 96")
            counts = validation.get("counts", {})
            for name, expected in EXPECTED_COUNTS.items():
                _assert(
                    int(counts.get(name, -1)) == expected,
                    f"validation count {name}={counts.get(name)} expected {expected}",
                )
            _assert(
                validation.get("approved_figure_hashes") == APPROVED_FIGURE_HASHES,
                "approved figure snapshot in validation summary drifted",
            )
            _assert(
                validation.get("approved_table_hashes") == APPROVED_TABLE_HASHES,
                "approved table snapshot in validation summary drifted",
            )
            for filename, expected in APPROVED_FIGURE_HASHES.items():
                _assert(
                    validation["figure_hashes"].get(filename) == expected,
                    f"validation figure hash mismatch: {filename}",
                )
            for filename, expected in APPROVED_TABLE_HASHES.items():
                _assert(
                    validation["table_hashes"].get(filename) == expected,
                    f"validation table hash mismatch: {filename}",
                )
            recorded = validation.get("source_inputs", [])
            _assert(
                len(recorded) == EXPECTED_SOURCE_INPUTS,
                f"validation summary records {len(recorded)} source inputs, expected {EXPECTED_SOURCE_INPUTS}",
            )
            return "phase, commit, contract, counts, and output hashes agree"

        checker.check("validation-summary", check_validation_summary)

        # --- Source input integrity ---------------------------------------
        def check_source_inputs() -> str:
            current = discover_source_inputs(profile, data_root)
            _assert(
                len(current) == EXPECTED_SOURCE_INPUTS,
                f"discovered {len(current)} source inputs, expected {EXPECTED_SOURCE_INPUTS}",
            )
            recorded = {
                entry["path"]: entry["sha256"]
                for entry in validation.get("source_inputs", [])
            }
            _assert(
                set(recorded) == {str(path.relative_to(data_root)) for path in current},
                "source-input set differs from the validation summary",
            )
            for path in current:
                relative = str(path.relative_to(data_root))
                actual = sha256_file(path)
                _assert(
                    recorded[relative] == actual,
                    f"source input changed: {relative}",
                )
            return f"{len(current)} source inputs are byte-identical"

        checker.check("source-input-integrity", check_source_inputs)

    # --- Frozen Phase 2 commit ancestry -----------------------------------
    def check_commit_ancestry() -> str:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(repo_root()),
                "merge-base",
                "--is-ancestor",
                PHASE2_COMMIT,
                "HEAD",
            ],
            capture_output=True,
            text=True,
        )
        _assert(
            result.returncode == 0,
            f"Phase 2 commit {PHASE2_COMMIT[:12]} is not an ancestor of HEAD",
        )
        return f"Phase 2 commit {PHASE2_COMMIT[:12]} is an ancestor of HEAD"

    checker.check("phase2-commit-ancestry", check_commit_ancestry)

    return checker.finish()


if __name__ == "__main__":
    raise SystemExit(main())
