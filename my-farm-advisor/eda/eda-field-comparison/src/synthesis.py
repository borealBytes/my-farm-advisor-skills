"""Read-only synthesis of the approved Assignment 2 field-comparison outputs.

This module does not read raw grower data for new analysis and never modifies
figures, tables, or source inputs.  It reads the approved Phase 2 CSVs, the A4
geometry addendum CSVs, and ``run_manifest.json``, checks their SHA-256 hashes
against the approved snapshot, and writes five synthesis artifacts under
``<profile>/synthesis/``.

The synthesis is deliberately descriptive.  Every number used in
``key_findings.md`` is represented in ``key_metrics.csv`` with a source table
and source columns, so the findings can be audited without rerunning the EDA.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import __version__

SYNTHESIS_VERSION = "1.1.0"

PHASE2_COMMIT = "5f4b3bc5cd76e074c066882278b5f4a54587b5fa"

APPROVED_FIGURE_HASHES = {
    "a1_field_size_distribution.png": "d166e8e446f6722d253c3620a976b2b569c7e80821fe3292efba882710c79a44",
    "a2_boundary_maps.png": "088ec8acc188b3bdbc09216428273eda7b3ee19b96e9304a4e25a78f1a20849e",
    "a3_sample_coverage.png": "6c06636139980290c68c56883e5f2b2764744cec03216f4e55e62a21a2229b5d",
    "a4_boundary_geometry.png": "d3efbb23ad1dc43a76766ff25830c32b2f26c962242a85a6dfb0d6c832aa7e33",
    "b1_crop_sequence.png": "a439250d15327803631b93462fa430c73741303471a7b5df9e2ef8a3bbae933d",
    "b2_crop_composition.png": "3cffc4017dd1fec444acedf1bb97d60b046b2bf66379c6ac1a00b4437223bdfd",
    "b3_rotation_transitions.png": "a36dadc98b14e4608e91d1f9c9379716b07b64498229933af0bcf68dab48b97b",
    "c1_seasonal_climatology.png": "3cb37c1cf3a8109767c7c65327c4a03606d82ec358641d5b60709badb4d16622",
    "c2_growing_season_distributions.png": "ee8a454f2dd7bb8207d4039cdb421acd1320bdee11f7e7205a942849e5ae3a7d",
    "c3_climate_space.png": "11e7a64c8ddbed1f632c137c890a5cdca0f71e8cc67a126550614b71e01ed714",
}

APPROVED_PHASE1_HASHES = {
    "a2_boundary_maps.png": APPROVED_FIGURE_HASHES["a2_boundary_maps.png"],
    "b1_crop_sequence.png": APPROVED_FIGURE_HASHES["b1_crop_sequence.png"],
    "c3_climate_space.png": APPROVED_FIGURE_HASHES["c3_climate_space.png"],
}

APPROVED_TABLE_HASHES = {
    "a1_field_size_distribution.csv": "a93aeccb5f7eb40b3a9ca4fc5af1c83e9b1ee14fb3041492ffb1cc66f7b46e86",
    "a2_field_boundaries.csv": "83227f948337e9df28e498dbb2236bfb930390705883365f601175e286b6bfde",
    "a3_eligible_quintiles.csv": "2d8f0bf37e79ca4d333b14df436f51bdf61b315179305f93602f353d2a4f952c",
    "a3_selected_fields.csv": "c2200705dae17714c01e23cc33bb297aa514ec5760d96228517a3e8b94f2dd38",
    "a4_boundary_geometry.csv": "c374f5cc0eeb7214eaf9a1aebabf401405beb80896a03d879d92412206979a4f",
    "a4_boundary_geometry_summary.csv": "af10dfd66aeb073edf286045b293560d1e022ad1f6d8d3ebb35e56513eabed5a",
    "b1_dominant_crop.csv": "5f424f3173cbadcb0170dc3a02a141c4ef357c013463cfb3a63d3a91a677f4e2",
    "b1_rotation_summary.csv": "c7bf6f34b5db78d088d5f6eab0ba1631e4b56997114accf4624cf3ed70242c90",
    "b2_crop_composition.csv": "5d7dc06e0f40a2c38dded3800efce642c46650e4273fddbb5d294bca1dbc4dc5",
    "b2_crop_composition_summary.csv": "24210335003d989e13b534e6dde172f275b10e6e3b9b48c8929548ba60929750",
    "b3_rotation_summary.csv": "d79f66dc4dd734027c64876325fd02b33abbf5ed4d1cf3eec615457d9bedad3f",
    "b3_rotation_transitions.csv": "22ce4d1217aff51760e6813719beb33d725e917d75405d69aa7eac8947620294",
    "c1_seasonal_climatology.csv": "7b348ddff5ede1b392d10c3ba5206f36ed9619fdbd14782dc4cb428a2b8d588b",
    "c2_growing_season_cells.csv": "77532f0ea4694255af145f240ee4e68316ff24138228d4cc49e69b0ae4c43135",
    "c2_growing_season_summary.csv": "f8cdac1a0f97be84d26e717babf9ec8369825d9a723974f52d068b915567136f",
    "c3_climate_space.csv": "fabd64aad672e55fbc6bb457947e3faafb6f20bf99cd52904a00955b85035ba1",
}

EXPECTED_FIGURE_IDS = ("a1", "a2", "a3", "a4", "b1", "b2", "b3", "c1", "c2", "c3")

TABLE_FILES = {
    "a1": "a1_field_size_distribution.csv",
    "a2": "a2_field_boundaries.csv",
    "a3_eligible": "a3_eligible_quintiles.csv",
    "a3_selected": "a3_selected_fields.csv",
    "a4_geometry": "a4_boundary_geometry.csv",
    "a4_summary": "a4_boundary_geometry_summary.csv",
    "b1_dominant": "b1_dominant_crop.csv",
    "b1_summary": "b1_rotation_summary.csv",
    "b2_composition": "b2_crop_composition.csv",
    "b2_summary": "b2_crop_composition_summary.csv",
    "b3_transitions": "b3_rotation_transitions.csv",
    "b3_summary": "b3_rotation_summary.csv",
    "c1": "c1_seasonal_climatology.csv",
    "c2_cells": "c2_growing_season_cells.csv",
    "c2_summary": "c2_growing_season_summary.csv",
    "c3": "c3_climate_space.csv",
}

ALLOWED_LEVELS = {
    "field",
    "selection",
    "farm group",
    "weather grid",
    "all levels",
}


class SynthesisError(RuntimeError):
    """Raised when approved outputs are missing or have changed."""


def sha256_file(path: Path) -> str:
    """Return the SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def repo_root() -> Path:
    """Return the repository root from this module's location."""
    return Path(__file__).resolve().parents[4]


def _git(*args: str) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root()), *args],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip()


def resolve_output_dir(
    profile_name: str,
    *,
    explicit: str | None = None,
    data_root: str | None = None,
) -> Path:
    """Resolve the approved Phase 2 output directory for a profile."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    raw = data_root or os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not raw:
        raise SynthesisError(
            "DATA_PIPELINE_DATA_ROOT is not set. Pass --data-root or --out."
        )
    root = Path(raw).expanduser().resolve()
    return root / "data-pipeline" / "eda" / "field-comparison" / profile_name


def approved_output_problems(output_dir: Path) -> list[str]:
    """Return mismatches between the approved snapshot and the files on disk."""
    problems: list[str] = []
    for filename, expected in APPROVED_FIGURE_HASHES.items():
        path = output_dir / "figures" / filename
        if not path.is_file():
            problems.append(f"missing figure: {path}")
            continue
        actual = sha256_file(path)
        if actual != expected:
            problems.append(f"figure changed: {filename} ({actual[:12]} != {expected[:12]})")
    for filename, expected in APPROVED_TABLE_HASHES.items():
        path = output_dir / "tables" / filename
        if not path.is_file():
            problems.append(f"missing table: {path}")
            continue
        actual = sha256_file(path)
        if actual != expected:
            problems.append(f"table changed: {filename} ({actual[:12]} != {expected[:12]})")
    return problems


def require_approved_outputs(output_dir: Path) -> None:
    """Abort before synthesis if any approved figure or table has changed."""
    problems = approved_output_problems(output_dir)
    if problems:
        raise SynthesisError(
            "Approved Phase 2 outputs do not match the frozen snapshot:\n  "
            + "\n  ".join(problems)
        )


def load_tables(output_dir: Path) -> dict[str, pd.DataFrame]:
    """Read the approved Phase 2 CSV tables."""
    tables = {}
    for key, filename in TABLE_FILES.items():
        path = output_dir / "tables" / filename
        if not path.is_file():
            raise SynthesisError(f"Missing approved table: {path}")
        tables[key] = pd.read_csv(path)
    return tables


def load_manifest(output_dir: Path) -> dict[str, Any]:
    """Read the approved Phase 2 run manifest."""
    path = output_dir / "run_manifest.json"
    if not path.is_file():
        raise SynthesisError(f"Missing run manifest: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def discover_source_inputs(
    profile: dict[str, Any], data_root: Path
) -> list[Path]:
    """Return the 43 read-only source inputs used by the approved profile."""
    farm_root = data_root / "data-pipeline" / "growers"
    paths: list[Path] = []
    for spec in profile["farms"]:
        farm_dir = farm_root / spec["grower"] / "farms" / spec["farm"]
        paths.extend(
            [
                farm_dir / "boundary" / "field_boundaries.geojson",
                farm_dir / "manifests" / "field-inventory.csv",
                farm_dir
                / "derived"
                / "tables"
                / f"{spec['table_prefix']}_cdl_2019_2023_full_composition.csv",
                farm_dir / "manifests" / "csb_farm_expansion.json",
            ]
        )
        paths.extend(sorted(farm_dir.glob("fields/*/weather/daily_weather.csv")))
    paths.append(
        data_root
        / "data-pipeline"
        / "shared"
        / "geoadmin"
        / "l2_counties"
        / "counties_usa.parquet"
    )
    unique = sorted({path.resolve() for path in paths})
    missing = [path for path in unique if not path.is_file()]
    if missing:
        raise SynthesisError(
            "Missing source input(s):\n  " + "\n  ".join(str(path) for path in missing)
        )
    return unique


def _metric(
    rows: list[dict[str, Any]],
    metric_id: str,
    figure_id: str,
    level: str,
    label: str,
    value: Any,
    unit: str,
    denominator: str,
    source_table: str,
    source_columns: str,
    *,
    farm: str = "",
    state: str = "",
    crop: str = "",
    year: Any = "",
) -> None:
    if level not in ALLOWED_LEVELS:
        raise SynthesisError(f"Unknown observation level: {level}")
    rows.append(
        {
            "metric_id": metric_id,
            "figure_id": figure_id,
            "observation_level": level,
            "metric_label": label,
            "farm": farm,
            "state": state,
            "crop": crop,
            "year": year,
            "value": value,
            "unit": unit,
            "denominator": denominator,
            "source_table": source_table,
            "source_columns": source_columns,
        }
    )


def build_key_metrics(
    tables: dict[str, pd.DataFrame], manifest: dict[str, Any]
) -> pd.DataFrame:
    """Build the auditable metric ledger behind the findings."""
    rows: list[dict[str, Any]] = []

    a1 = tables["a1"]
    for state, sub in a1.groupby("state", sort=True):
        state = str(state).upper()
        farm = str(sub["farm"].iloc[0])
        total = float(sub["farm_total_ha"].iloc[0])
        median = float(sub["farm_median_ha"].iloc[0])
        minimum = float(sub["farm_min_ha"].iloc[0])
        maximum = float(sub["farm_max_ha"].iloc[0])
        top5 = float(sub.nlargest(5, "area_ha")["area_ha"].sum())
        source = TABLE_FILES["a1"]
        for suffix, label, value, unit, columns in (
            ("FIELDS", "Selected fields", int(len(sub)), "fields", "field_id"),
            ("TOTAL_HA", "Total selected area", total, "ha", "farm_total_ha"),
            ("MEDIAN_HA", "Median field area", median, "ha", "farm_median_ha"),
            ("MIN_HA", "Smallest field area", minimum, "ha", "farm_min_ha"),
            ("MAX_HA", "Largest field area", maximum, "ha", "farm_max_ha"),
            (
                "TOP5_SHARE_PCT",
                "Share of selected area in the five largest fields",
                top5 / total * 100.0,
                "percent",
                "area_ha",
            ),
        ):
            _metric(
                rows,
                f"A1_{state}_{suffix}",
                "a1",
                "field",
                label,
                value,
                unit,
                "selected field area" if "SHARE" in suffix else "",
                source,
                columns,
                farm=farm,
                state=state,
            )

    a4_summary = tables["a4_summary"]
    for _, row in a4_summary[a4_summary["farm_key"] != "ALL"].iterrows():
        state = str(row["state"]).upper()
        farm = str(row["farm_key"])
        source = TABLE_FILES["a4_summary"]
        for suffix, label, column, unit, denominator in (
            (
                "FIELDS",
                "Selected fields with projected geometry",
                "fields",
                "fields",
                "",
            ),
            (
                "AREA_MEDIAN_HA",
                "Median field area from projected geometry",
                "area_ha_median",
                "ha",
                "selected fields",
            ),
            (
                "AREA_MIN_HA",
                "Smallest field area from projected geometry",
                "area_ha_min",
                "ha",
                "selected fields",
            ),
            (
                "AREA_MAX_HA",
                "Largest field area from projected geometry",
                "area_ha_max",
                "ha",
                "selected fields",
            ),
            (
                "COMPACTNESS_MEDIAN",
                "Median Polsby-Popper compactness",
                "compactness_median",
                "index (0-1]",
                "selected fields",
            ),
            (
                "COMPACTNESS_MIN",
                "Lowest Polsby-Popper compactness",
                "compactness_min",
                "index (0-1]",
                "selected fields",
            ),
            (
                "COMPACTNESS_MAX",
                "Highest Polsby-Popper compactness",
                "compactness_max",
                "index (0-1]",
                "selected fields",
            ),
            (
                "CORN_COMPACTNESS_MEDIAN",
                "Median compactness of corn fields",
                "corn_compactness_median",
                "index (0-1]",
                "selected corn fields",
            ),
            (
                "SOYBEAN_COMPACTNESS_MEDIAN",
                "Median compactness of soybean fields",
                "soybean_compactness_median",
                "index (0-1]",
                "selected soybean fields",
            ),
            (
                "SPEARMAN_AREA_COMPACTNESS",
                "Descriptive Spearman correlation between field area and compactness",
                "spearman_area_compactness",
                "rho",
                "selected fields",
            ),
            (
                "SPEARMAN_N",
                "Fields behind the area-compactness correlation",
                "spearman_n",
                "fields",
                "",
            ),
        ):
            _metric(
                rows,
                f"A4_{state}_{suffix}",
                "a4",
                "field",
                label,
                row[column],
                unit,
                denominator,
                source,
                column,
                farm=farm,
                state=state,
            )

    all_a4 = a4_summary[a4_summary["farm_key"] == "ALL"].iloc[0]
    for suffix, label, column, unit, denominator in (
        ("FIELDS", "Selected fields with projected geometry", "fields", "fields", ""),
        (
            "AREA_MEDIAN_HA",
            "Median field area from projected geometry",
            "area_ha_median",
            "ha",
            "selected fields",
        ),
        (
            "COMPACTNESS_MEDIAN",
            "Median Polsby-Popper compactness",
            "compactness_median",
            "index (0-1]",
            "selected fields",
        ),
        (
            "COMPACTNESS_MIN",
            "Lowest Polsby-Popper compactness",
            "compactness_min",
            "index (0-1]",
            "selected fields",
        ),
        (
            "COMPACTNESS_MAX",
            "Highest Polsby-Popper compactness",
            "compactness_max",
            "index (0-1]",
            "selected fields",
        ),
        (
            "SPEARMAN_AREA_COMPACTNESS",
            "Pooled descriptive Spearman correlation between field area and compactness",
            "spearman_area_compactness",
            "rho",
            "selected fields",
        ),
        (
            "SPEARMAN_N",
            "Fields behind the pooled area-compactness correlation",
            "spearman_n",
            "fields",
            "",
        ),
    ):
        _metric(
            rows,
            f"A4_ALL_{suffix}",
            "a4",
            "all levels",
            label,
            all_a4[column],
            unit,
            denominator,
            TABLE_FILES["a4_summary"],
            column,
            farm="ALL",
            state="ALL",
        )

    a3_eligible = tables["a3_eligible"]
    a3_selected = tables["a3_selected"]
    for state in sorted(a3_selected["state"].astype(str).unique()):
        state = state.upper()
        for crop in ("Corn", "Soybeans"):
            elig = a3_eligible[
                (a3_eligible["state"].astype(str).str.upper() == state)
                & (a3_eligible["crop"] == crop)
            ]
            chosen = a3_selected[
                (a3_selected["state"].astype(str).str.upper() == state)
                & (a3_selected["crop"] == crop)
            ]
            new = chosen[chosen["selection_origin"] == "new"]
            existing = chosen[chosen["selection_origin"] == "existing"]
            quintiles = sorted(
                int(value)
                for value in new["assigned_quintile"].dropna().unique()
            )
            eligible_total = int(elig["eligible_total"].iloc[0])
            crop_key = crop.upper()
            _metric(
                rows,
                f"A3_{state}_{crop_key}_ELIGIBLE_TOTAL",
                "a3",
                "selection",
                "Fields in the eligible CSB pool",
                eligible_total,
                "fields",
                "",
                TABLE_FILES["a3_eligible"],
                "eligible_total",
                state=state,
                crop=crop,
            )
            _metric(
                rows,
                f"A3_{state}_{crop_key}_NEW_FIELDS",
                "a3",
                "selection",
                "New fields drawn from the eligible pool",
                int(len(new)),
                "fields",
                "",
                TABLE_FILES["a3_selected"],
                "selection_origin",
                state=state,
                crop=crop,
            )
            _metric(
                rows,
                f"A3_{state}_{crop_key}_EXISTING_FIELDS",
                "a3",
                "selection",
                "Pre-existing fields retained outside the eligible pool",
                int(len(existing)),
                "fields",
                "",
                TABLE_FILES["a3_selected"],
                "selection_origin",
                state=state,
                crop=crop,
            )
            _metric(
                rows,
                f"A3_{state}_{crop_key}_QUINTILES_COVERED",
                "a3",
                "selection",
                "Eligible size quintiles represented by new fields",
                len(quintiles),
                "quintiles",
                "five eligible quintiles",
                TABLE_FILES["a3_selected"],
                "assigned_quintile,selection_origin",
                state=state,
                crop=crop,
            )
            _metric(
                rows,
                f"A3_{state}_{crop_key}_QUINTILES",
                "a3",
                "selection",
                "Eligible size quintiles represented by new fields",
                ",".join(str(value) for value in quintiles) or "none",
                "quintile IDs",
                "five eligible quintiles",
                TABLE_FILES["a3_selected"],
                "assigned_quintile,selection_origin",
                state=state,
                crop=crop,
            )

    b2 = tables["b2_summary"]
    for state, sub in b2.groupby("state", sort=True):
        state = str(state).upper()
        farm = str(sub["farm"].iloc[0])
        for suffix, label, column in (
            ("CORN_MIN_PCT", "Lowest corn share", "corn_share_pct"),
            ("CORN_MAX_PCT", "Highest corn share", "corn_share_pct"),
            ("SOY_MIN_PCT", "Lowest soybean share", "soybean_share_pct"),
            ("SOY_MAX_PCT", "Highest soybean share", "soybean_share_pct"),
            ("MINOR_MAX_PCT", "Highest minor-class share", "minor_crop_share_pct"),
            ("UNMAPPED_MAX_PCT", "Highest unmapped share", "unmapped_share_pct"),
        ):
            value = (
                float(sub[column].min())
                if suffix.endswith("MIN_PCT")
                else float(sub[column].max())
            )
            _metric(
                rows,
                f"B2_{state}_{suffix}",
                "b2",
                "farm group",
                label,
                value,
                "percent",
                "selected field area",
                TABLE_FILES["b2_summary"],
                column,
                farm=farm,
                state=state,
            )

    il_2019 = b2[(b2["state"] == "IL") & (b2["year"] == 2019)]
    if not il_2019.empty:
        _metric(
            rows,
            "B2_IL_2019_MINOR_PCT",
            "b2",
            "farm group",
            "Minor-class share in Illinois in 2019",
            float(il_2019["minor_crop_share_pct"].iloc[0]),
            "percent",
            "selected field area",
            TABLE_FILES["b2_summary"],
            "minor_crop_share_pct,year",
            farm="il",
            state="IL",
            year=2019,
        )
    other_minor = b2[
        ~((b2["state"] == "IL") & (b2["year"] == 2019))
    ]["minor_crop_share_pct"].max()
    _metric(
        rows,
        "B2_MINOR_MAX_EXCL_IL2019_PCT",
        "b2",
        "farm group",
        "Highest minor-class share outside Illinois 2019",
        float(other_minor),
        "percent",
        "selected field area",
        TABLE_FILES["b2_summary"],
        "minor_crop_share_pct,state,year",
    )

    b3 = tables["b3_transitions"]
    b3_summary = tables["b3_summary"]
    _metric(
        rows,
        "B3_TOTAL_TRANSITIONS",
        "b3",
        "field",
        "Consecutive-year field transitions",
        int(len(b3)),
        "transitions",
        "",
        TABLE_FILES["b3_transitions"],
        "from_year,to_year",
    )
    _metric(
        rows,
        "B3_MATRIX_ELIGIBLE_TRANSITIONS",
        "b3",
        "field",
        "Transitions with corn or soybeans in both years",
        int(b3["matrix_eligible"].sum()),
        "transitions",
        "all field transitions",
        TABLE_FILES["b3_transitions"],
        "matrix_eligible",
    )
    for state, sub in b3_summary.groupby("state", sort=True):
        state = str(state).upper()
        farm = str(sub["farm"].iloc[0])
        for crop in ("Corn", "Soybeans"):
            row = sub[sub["from_crop"] == crop]
            if row.empty:
                continue
            crop_key = crop.upper()
            _metric(
                rows,
                f"B3_{state}_{crop_key}_TRANSITIONS",
                "b3",
                "field",
                f"{crop} transitions used in the matrix",
                int(row["transitions"].iloc[0]),
                "transitions",
                "",
                TABLE_FILES["b3_summary"],
                "from_crop,transitions",
                farm=farm,
                state=state,
                crop=crop,
            )
            _metric(
                rows,
                f"B3_{state}_{crop_key}_SAME_CROP",
                "b3",
                "field",
                f"{crop}-to-{crop} transitions",
                int(row["same_crop_transitions"].iloc[0]),
                "transitions",
                f"{crop} transitions",
                TABLE_FILES["b3_summary"],
                "from_crop,same_crop_transitions",
                farm=farm,
                state=state,
                crop=crop,
            )
            _metric(
                rows,
                f"B3_{state}_{crop_key}_PERSISTENCE_PCT",
                "b3",
                "farm group",
                f"{crop} same-crop persistence",
                float(row["persistence_pct"].iloc[0]),
                "percent",
                f"{crop} transitions",
                TABLE_FILES["b3_summary"],
                "from_crop,persistence_pct",
                farm=farm,
                state=state,
                crop=crop,
            )

    c1 = tables["c1"]
    for state, sub in c1.groupby("state", sort=True):
        state = str(state).upper()
        farm = str(sub["farm"].iloc[0])
        growing = sub[sub["month"].between(4, 9)]
        july = sub[sub["month"] == 7].iloc[0]
        _metric(
            rows,
            f"C1_{state}_APR_SEP_MEAN_T2M_C",
            "c1",
            "weather grid",
            "April-September mean of monthly mean temperature",
            float(growing["mean_t2m_c"].mean()),
            "degC",
            "six growing-season months",
            TABLE_FILES["c1"],
            "month,mean_t2m_c",
            farm=farm,
            state=state,
        )
        _metric(
            rows,
            f"C1_{state}_JUL_MEAN_PRECIP_MM",
            "c1",
            "weather grid",
            "July mean monthly precipitation",
            float(july["mean_precip_mm"]),
            "mm",
            "POWER cell-years",
            TABLE_FILES["c1"],
            "month,mean_precip_mm",
            farm=farm,
            state=state,
            year="2021-2025",
        )
        _metric(
            rows,
            f"C1_{state}_JUL_MEAN_T2M_C",
            "c1",
            "weather grid",
            "July mean temperature",
            float(july["mean_t2m_c"]),
            "degC",
            "POWER cell-years",
            TABLE_FILES["c1"],
            "month,mean_t2m_c",
            farm=farm,
            state=state,
            year="2021-2025",
        )
        _metric(
            rows,
            f"C1_{state}_N_CELLS",
            "c1",
            "weather grid",
            "Distinct POWER cells",
            int(sub["n_cells"].max()),
            "cells",
            "",
            TABLE_FILES["c1"],
            "n_cells",
            farm=farm,
            state=state,
        )
        _metric(
            rows,
            f"C1_{state}_N_YEARS",
            "c1",
            "weather grid",
            "Distinct weather years",
            int(sub["n_years"].max()),
            "years",
            "",
            TABLE_FILES["c1"],
            "n_years",
            farm=farm,
            state=state,
        )
        _metric(
            rows,
            f"C1_{state}_N_CELL_YEARS",
            "c1",
            "weather grid",
            "Cell-year observations behind each month",
            int(sub["n_cell_years"].max()),
            "cell-years",
            "",
            TABLE_FILES["c1"],
            "n_cell_years",
            farm=farm,
            state=state,
        )

    c2 = tables["c2_cells"]
    for state, sub in c2.groupby("state", sort=True):
        state = str(state).upper()
        farm = str(sub["farm"].iloc[0])
        for suffix, label, column, agg in (
            ("PRECIP_MEAN_MM", "Mean April-September precipitation", "apr_sep_precip_mm", "mean"),
            ("PRECIP_MIN_MM", "Lowest April-September precipitation", "apr_sep_precip_mm", "min"),
            ("PRECIP_MAX_MM", "Highest April-September precipitation", "apr_sep_precip_mm", "max"),
            ("GDD_MEAN", "Mean growing-season GDD", "gdd_base10_cap30", "mean"),
            ("GDD_MIN", "Lowest growing-season GDD", "gdd_base10_cap30", "min"),
            ("GDD_MAX", "Highest growing-season GDD", "gdd_base10_cap30", "max"),
        ):
            value = float(getattr(sub[column], agg)())
            _metric(
                rows,
                f"C2_{state}_{suffix}",
                "c2",
                "weather grid",
                label,
                value,
                "mm" if "PRECIP" in suffix else "GDD base 10C cap 30C",
                "POWER cell-years",
                TABLE_FILES["c2_cells"],
                column,
                farm=farm,
                state=state,
                year="2021-2025",
            )
        _metric(
            rows,
            f"C2_{state}_CELLS",
            "c2",
            "weather grid",
            "Distinct POWER cells",
            int(sub["cell_id"].nunique()),
            "cells",
            "",
            TABLE_FILES["c2_cells"],
            "cell_id",
            farm=farm,
            state=state,
        )
        _metric(
            rows,
            f"C2_{state}_CELL_YEARS",
            "c2",
            "weather grid",
            "Cell-year observations",
            int(len(sub)),
            "cell-years",
            "",
            TABLE_FILES["c2_cells"],
            "cell_id,year",
            farm=farm,
            state=state,
        )
        _metric(
            rows,
            f"C2_{state}_YEARS_PER_CELL",
            "c2",
            "weather grid",
            "Years per cell",
            int(sub["year"].nunique()),
            "years",
            "",
            TABLE_FILES["c2_cells"],
            "cell_id,year",
            farm=farm,
            state=state,
        )

    summary = manifest.get("summary", {})
    c3 = tables["c3"]
    farm_year = c3[c3["level"] == "farm_year_mean"]
    cdl_years = [int(year) for year in summary.get("cdl_years", [])]
    weather_start = pd.Timestamp(summary["weather_start"])
    weather_end = pd.Timestamp(summary["weather_end"])
    weather_years = list(range(weather_start.year, weather_end.year + 1))
    overlap_years = sorted(set(cdl_years) & set(weather_years))
    power_cells = manifest.get("power_cells", {})
    total_cells = sum(len(value) for value in power_cells.values())
    for metric_id, label, value, unit, columns in (
        ("ALL_FARMS", "Farms", int(summary["farm_count"]), "farms", "summary.farm_count"),
        ("ALL_FIELDS", "Selected fields", int(summary["field_count"]), "fields", "summary.field_count"),
        ("ALL_CDL_YEARS", "CDL years", len(cdl_years), "years", "summary.cdl_years"),
        ("ALL_WEATHER_YEARS", "Weather years", len(weather_years), "years", "summary.weather_start,summary.weather_end"),
        ("ALL_OVERLAP_YEARS", "Overlapping crop-weather years", len(overlap_years), "years", "summary.cdl_years,summary.weather_start,summary.weather_end"),
        ("ALL_POWER_CELLS", "POWER weather cells", total_cells, "cells", "power_cells"),
    ):
        _metric(
            rows,
            metric_id,
            "ALL",
            "all levels",
            label,
            value,
            unit,
            "",
            "run_manifest.json",
            columns,
        )
    _metric(
        rows,
        "ALL_CELL_YEARS",
        "ALL",
        "all levels",
        "Cell-year observations",
        int(len(c2)),
        "cell-years",
        "",
        TABLE_FILES["c2_cells"],
        "cell_id,year",
    )
    _metric(
        rows,
        "ALL_FARM_YEARS",
        "ALL",
        "all levels",
        "Farm-year observations",
        int(len(farm_year)),
        "farm-years",
        "",
        TABLE_FILES["c3"],
        "level",
    )
    _metric(
        rows,
        "ALL_MONTHLY_CELL_YEARS",
        "ALL",
        "all levels",
        "Monthly cell-year observations",
        int(len(c2)) * 12,
        "cell-year-months",
        "twelve months per cell-year",
        TABLE_FILES["c2_cells"],
        "cell_id,year",
    )

    frame = pd.DataFrame(rows)
    if frame["metric_id"].duplicated().any():
        duplicates = frame.loc[frame["metric_id"].duplicated(), "metric_id"].tolist()
        raise SynthesisError(f"Duplicate metric IDs: {duplicates}")
    return frame


def build_figure_index() -> pd.DataFrame:
    """Return one row per approved figure with purpose, takeaway and limits."""
    rows = [
        {
            "figure_id": "a1",
            "title": "Field-size distribution",
            "question": "How balanced is the sample by size, crop, and farm?",
            "observation_level": "field",
            "key_takeaway": "Field sizes differ sharply within and across farms; the five largest fields hold most selected area.",
            "limitation": "Describes the 30 purposively selected fields, not the county field population.",
            "figure_path": "figures/a1_field_size_distribution.png",
            "table_paths": "tables/a1_field_size_distribution.csv",
        },
        {
            "figure_id": "a2",
            "title": "Field boundary maps",
            "question": "Where are the fields, how are they clustered or spread, and does layout differ by farm?",
            "observation_level": "field",
            "key_takeaway": "Fields are spread across each county, with county outlines providing geographic context.",
            "limitation": "No basemap or imagery; county outlines are contextual only.",
            "figure_path": "figures/a2_boundary_maps.png",
            "table_paths": "tables/a2_field_boundaries.csv",
        },
        {
            "figure_id": "a3",
            "title": "Selected vs eligible sample coverage",
            "question": "How completely does the 10-field selection cover the eligible CSB size strata?",
            "observation_level": "selection",
            "key_takeaway": "New-field coverage of eligible size quintiles is complete in Nebraska and partial in Illinois and Iowa because existing fields were retained.",
            "limitation": "Coverage of a purposive, size-stratified design is not a random-sampling or representativeness claim.",
            "figure_path": "figures/a3_sample_coverage.png",
            "table_paths": "tables/a3_eligible_quintiles.csv;tables/a3_selected_fields.csv",
        },
        {
            "figure_id": "a4",
            "title": "Field-boundary geometry comparison",
            "question": "How do field size and shape vary within and across farms?",
            "observation_level": "field",
            "key_takeaway": "Field sizes and shapes differ within and across farms; compactness is highest in Nebraska, and the descriptive area-compactness association is negative in Illinois and Iowa and positive in Nebraska.",
            "limitation": "Polsby-Popper compactness and Spearman values describe the 30 purposively selected fields; they are not a statewide shape distribution and do not support management, productivity, or edge-effect claims.",
            "figure_path": "figures/a4_boundary_geometry.png",
            "table_paths": "tables/a4_boundary_geometry.csv;tables/a4_boundary_geometry_summary.csv",
        },
        {
            "figure_id": "b1",
            "title": "Dominant crop sequence",
            "question": "What crop did each field grow each year, and which fields are continuous corn vs rotated?",
            "observation_level": "field",
            "key_takeaway": "Dominant crop sequences show continuous corn fields and corn-soybean rotations across the 30 fields.",
            "limitation": "CDL is a classification product, not ground truth; 2024/2025 crop history is not used.",
            "figure_path": "figures/b1_crop_sequence.png",
            "table_paths": "tables/b1_dominant_crop.csv;tables/b1_rotation_summary.csv",
        },
        {
            "figure_id": "b2",
            "title": "Farm-year crop composition",
            "question": "What is the crop mix and minor-class share each year?",
            "observation_level": "farm group",
            "key_takeaway": "Corn dominates most farm-years; minor and unmapped shares are small except Illinois fallow in 2019.",
            "limitation": "Area-weighted CDL composition of the selected fields is not a county crop-acreage estimate.",
            "figure_path": "figures/b2_crop_composition.png",
            "table_paths": "tables/b2_crop_composition.csv;tables/b2_crop_composition_summary.csv",
        },
        {
            "figure_id": "b3",
            "title": "Rotation transitions",
            "question": "How persistent are corn and soybeans across farms?",
            "observation_level": "field",
            "key_takeaway": "Corn persistence varies by farm, and no soybean-to-soybean transitions appear in the eligible sequences.",
            "limitation": "Four transitions per field are descriptive counts, not a rotation probability or hypothesis test.",
            "figure_path": "figures/b3_rotation_transitions.png",
            "table_paths": "tables/b3_rotation_transitions.csv;tables/b3_rotation_summary.csv",
        },
        {
            "figure_id": "c1",
            "title": "Seasonal climatology",
            "question": "What are the seasonal temperature and precipitation envelopes?",
            "observation_level": "weather grid",
            "key_takeaway": "Seasonal temperature and precipitation follow a clear annual cycle, with Nebraska warmest in the growing season.",
            "limitation": "POWER cell summaries for 2021-2025 are not on-farm measurements or long-term climate normals.",
            "figure_path": "figures/c1_seasonal_climatology.png",
            "table_paths": "tables/c1_seasonal_climatology.csv",
        },
        {
            "figure_id": "c2",
            "title": "Growing-season distributions",
            "question": "How variable are seasons, and do grid cells separate?",
            "observation_level": "weather grid",
            "key_takeaway": "Growing-season precipitation and GDD vary widely across cell-years, and the two-cell farms overlap substantially.",
            "limitation": "Twenty-five cell-years across five shared POWER cells are too few for distributional or trend inference.",
            "figure_path": "figures/c2_growing_season_distributions.png",
            "table_paths": "tables/c2_growing_season_cells.csv;tables/c2_growing_season_summary.csv",
        },
        {
            "figure_id": "c3",
            "title": "Farm-year climate space",
            "question": "Do the farms occupy distinct precipitation/GDD envelopes, and which years were hot or dry?",
            "observation_level": "weather grid",
            "key_takeaway": "Farm-years occupy overlapping climate space, with some years hotter or drier than others.",
            "limitation": "Fifteen farm-years and five POWER cells are descriptive; the Spearman value is not a hypothesis test.",
            "figure_path": "figures/c3_climate_space.png",
            "table_paths": "tables/c3_climate_space.csv",
        },
    ]
    return pd.DataFrame(rows)


def _lookup(metrics: pd.DataFrame) -> dict[str, Any]:
    return dict(zip(metrics["metric_id"], metrics["value"]))


def _num(value: Any, digits: int = 0) -> str:
    return f"{float(value):,.{digits}f}"


def _pct(value: Any, digits: int = 0) -> str:
    return f"{float(value):.{digits}f}%"


def _signed(value: Any, digits: int = 2) -> str:
    """Format a signed descriptive statistic with a typographic minus."""
    return f"{float(value):+.{digits}f}".replace("-", "−")


def _list(value: Any) -> str:
    items = [item.strip() for item in str(value).split(",") if item.strip()]
    if not items:
        return "none"
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + ", and " + items[-1]


def build_key_findings(metrics: pd.DataFrame) -> str:
    """Build the natural-language findings document from the metric ledger."""
    values = _lookup(metrics)

    def value(metric_id: str) -> Any:
        if metric_id not in values:
            raise SynthesisError(f"Missing metric for findings: {metric_id}")
        return values[metric_id]

    return f"""# Assignment 2 — What the field-comparison figures show

## How to read these findings

These findings summarize the ten approved figures for Assignment 2. They are
descriptive: they report what the selected fields, farm groups, and weather cells
show. They do not predict outcomes, test causes, or recommend management
actions. Every number below appears in `key_metrics.csv` with a source table and
source columns, so each statement can be checked without rerunning the analysis.

### Observation levels

- **Field level:** one field, or a comparison among the 10 selected fields in a
  farm.
- **Farm-group level:** all 10 selected fields in a farm combined for a year or
  a crop summary.
- **Weather-grid level:** NASA POWER grid cells. These are not fields. Fields in
  the same cell receive identical daily weather values.

### Time windows

- **Crop history (CDL):** 2019–2023.
- **Weather:** 2021–2025.
- **Overlap:** 2021–2023.

### Selection and sample limits

- Three farms, 30 fields, 10 fields per farm (5 corn and 5 soybeans).
- The fields were chosen purposively: at least 40 ha, inside the farm's county,
  non-overlapping, and at least 1 km apart. This is not a random sample.
- Weather comes from five NASA POWER cells: one in Illinois, two in Iowa, and
  two in Nebraska. Weather is not replicated per field.
- No yield, management, input, or soil data are included.

## Field-level observations

### Finding 1 — Field sizes are very uneven within each farm

**Observation level:** Field level (the 10 selected fields in each farm).

**What we found:** The selected fields range from {_num(value("A1_IL_MIN_HA"))} to {_num(value("A1_IL_MAX_HA"))} hectares (ha) in Illinois, {_num(value("A1_IA_MIN_HA"))} to {_num(value("A1_IA_MAX_HA"))} ha in Iowa, and {_num(value("A1_NE_MIN_HA"))} to {_num(value("A1_NE_MAX_HA"))} ha in Nebraska. The median field is {_num(value("A1_IL_MEDIAN_HA"))} ha in Illinois, {_num(value("A1_IA_MEDIAN_HA"))} ha in Iowa, and {_num(value("A1_NE_MEDIAN_HA"))} ha in Nebraska. Within each farm, the five largest fields hold about {_pct(value("A1_IL_TOP5_SHARE_PCT"))} of selected area in Illinois, {_pct(value("A1_IA_TOP5_SHARE_PCT"))} in Iowa, and {_pct(value("A1_NE_TOP5_SHARE_PCT"))} in Nebraska.

**What this means in an agricultural context:** Field size affects how work is organized — for example, how much area one field covers and how often equipment moves between fields. These figures describe the fields selected for this comparison; they are not a county average or a statement about all farms in these states.

**Figure:** A1

**Traceability:** `A1_IL_MIN_HA`, `A1_IL_MAX_HA`, `A1_IA_MIN_HA`, `A1_IA_MAX_HA`, `A1_NE_MIN_HA`, `A1_NE_MAX_HA`, `A1_IL_MEDIAN_HA`, `A1_IA_MEDIAN_HA`, `A1_NE_MEDIAN_HA`, `A1_IL_TOP5_SHARE_PCT`, `A1_IA_TOP5_SHARE_PCT`, `A1_NE_TOP5_SHARE_PCT` — from `a1_field_size_distribution.csv`.

### Finding 2 — Field shape varies within and across farms

**Observation level:** Field level (the 10 selected fields in each farm).

**What we found:** Polsby-Popper compactness, where 1.0 is a circle and a square is about 0.785, had a median of {_num(value("A4_IL_COMPACTNESS_MEDIAN"), 2)} in Illinois, {_num(value("A4_IA_COMPACTNESS_MEDIAN"), 2)} in Iowa, and {_num(value("A4_NE_COMPACTNESS_MEDIAN"), 2)} in Nebraska. Within-farm ranges were {_num(value("A4_IL_COMPACTNESS_MIN"), 2)}–{_num(value("A4_IL_COMPACTNESS_MAX"), 2)}, {_num(value("A4_IA_COMPACTNESS_MIN"), 2)}–{_num(value("A4_IA_COMPACTNESS_MAX"), 2)}, and {_num(value("A4_NE_COMPACTNESS_MIN"), 2)}–{_num(value("A4_NE_COMPACTNESS_MAX"), 2)}. Median field area was {_num(value("A4_IL_AREA_MEDIAN_HA"))} ha in Illinois, {_num(value("A4_IA_AREA_MEDIAN_HA"))} ha in Iowa, and {_num(value("A4_NE_AREA_MEDIAN_HA"))} ha in Nebraska. The descriptive area–compactness Spearman correlation was {_signed(value("A4_IL_SPEARMAN_AREA_COMPACTNESS"))} in Illinois, {_signed(value("A4_IA_SPEARMAN_AREA_COMPACTNESS"))} in Iowa, and {_signed(value("A4_NE_SPEARMAN_AREA_COMPACTNESS"))} in Nebraska (n = {_num(value("A4_IL_SPEARMAN_N"))} fields each); pooled across all {_num(value("A4_ALL_SPEARMAN_N"))} fields it was {_signed(value("A4_ALL_SPEARMAN_AREA_COMPACTNESS"))}.

**What this means in an agricultural context:** Compactness describes how close a field is to a circle; long or irregular parcels have lower values. Field shape can affect the amount of edge and the ease of field operations, but these data contain no management, yield, or edge-effect measurements, so the figure does not show that shape causes any outcome. The values describe the 30 selected fields, not a county or statewide field population.

**Figure:** A4

**Traceability:** `A4_IL_COMPACTNESS_MEDIAN`, `A4_IA_COMPACTNESS_MEDIAN`, `A4_NE_COMPACTNESS_MEDIAN`, `A4_IL_COMPACTNESS_MIN`, `A4_IL_COMPACTNESS_MAX`, `A4_IA_COMPACTNESS_MIN`, `A4_IA_COMPACTNESS_MAX`, `A4_NE_COMPACTNESS_MIN`, `A4_NE_COMPACTNESS_MAX`, `A4_IL_AREA_MEDIAN_HA`, `A4_IA_AREA_MEDIAN_HA`, `A4_NE_AREA_MEDIAN_HA`, `A4_IL_SPEARMAN_AREA_COMPACTNESS`, `A4_IA_SPEARMAN_AREA_COMPACTNESS`, `A4_NE_SPEARMAN_AREA_COMPACTNESS`, `A4_IL_SPEARMAN_N`, `A4_ALL_SPEARMAN_N`, `A4_ALL_SPEARMAN_AREA_COMPACTNESS` — from `a4_boundary_geometry_summary.csv`.

### Finding 3 — New-field coverage of eligible size groups is uneven by design

**Observation level:** Field level, compared with the existing eligible field pool.

**What we found:** Nebraska added {_num(value("A3_NE_CORN_NEW_FIELDS"))} new corn fields and {_num(value("A3_NE_SOYBEANS_NEW_FIELDS"))} new soybean fields, covering {_num(value("A3_NE_CORN_QUINTILES_COVERED"))} of 5 eligible size groups (quintiles) for both crops. Illinois added {_num(value("A3_IL_CORN_NEW_FIELDS"))} new corn field (quintile {_list(value("A3_IL_CORN_QUINTILES"))}) and {_num(value("A3_IL_SOYBEANS_NEW_FIELDS"))} new soybean fields (quintiles {_list(value("A3_IL_SOYBEANS_QUINTILES"))}), while keeping {_num(value("A3_IL_CORN_EXISTING_FIELDS"))} existing corn fields and {_num(value("A3_IL_SOYBEANS_EXISTING_FIELDS"))} existing soybean field. Iowa added {_num(value("A3_IA_CORN_NEW_FIELDS"))} new corn fields (quintiles {_list(value("A3_IA_CORN_QUINTILES"))}) and {_num(value("A3_IA_SOYBEANS_NEW_FIELDS"))} new soybean fields (quintiles {_list(value("A3_IA_SOYBEANS_QUINTILES"))}), while keeping {_num(value("A3_IA_CORN_EXISTING_FIELDS"))} existing corn fields and {_num(value("A3_IA_SOYBEANS_EXISTING_FIELDS"))} existing soybean fields. The eligible pools contained {_num(value("A3_IL_CORN_ELIGIBLE_TOTAL"))} corn and {_num(value("A3_IL_SOYBEANS_ELIGIBLE_TOTAL"))} soybean fields in Illinois, {_num(value("A3_IA_CORN_ELIGIBLE_TOTAL"))} and {_num(value("A3_IA_SOYBEANS_ELIGIBLE_TOTAL"))} in Iowa, and {_num(value("A3_NE_CORN_ELIGIBLE_TOTAL"))} and {_num(value("A3_NE_SOYBEANS_ELIGIBLE_TOTAL"))} in Nebraska.

**What this means in an agricultural context:** A quintile is one of five equal-count size groups in the eligible pool. The figure checks how well the selected fields cover those groups; it does not test whether the selection represents the pool statistically. Retaining existing fields preserves continuity with earlier work, while new fields extend size coverage. Because the selection was purposive, differences in coverage reflect the design rather than random chance.

**Figure:** A3

**Traceability:** `A3_NE_CORN_NEW_FIELDS`, `A3_NE_SOYBEANS_NEW_FIELDS`, `A3_NE_CORN_QUINTILES_COVERED`, `A3_IL_CORN_NEW_FIELDS`, `A3_IL_CORN_QUINTILES`, `A3_IL_SOYBEANS_NEW_FIELDS`, `A3_IL_SOYBEANS_QUINTILES`, `A3_IL_CORN_EXISTING_FIELDS`, `A3_IL_SOYBEANS_EXISTING_FIELDS`, `A3_IA_CORN_NEW_FIELDS`, `A3_IA_CORN_QUINTILES`, `A3_IA_SOYBEANS_NEW_FIELDS`, `A3_IA_SOYBEANS_QUINTILES`, `A3_IA_CORN_EXISTING_FIELDS`, `A3_IA_SOYBEANS_EXISTING_FIELDS`, `A3_IL_CORN_ELIGIBLE_TOTAL`, `A3_IL_SOYBEANS_ELIGIBLE_TOTAL`, `A3_IA_CORN_ELIGIBLE_TOTAL`, `A3_IA_SOYBEANS_ELIGIBLE_TOTAL`, `A3_NE_CORN_ELIGIBLE_TOTAL`, `A3_NE_SOYBEANS_ELIGIBLE_TOTAL` — from `a3_selected_fields.csv` and `a3_eligible_quintiles.csv`.

## Farm-group observations

### Finding 4 — Corn is the largest area share in most farm-years, with Illinois the most variable

**Observation level:** Farm-group level (all 10 selected fields combined in each farm-year).

**What we found:** Across 2019–2023, corn's share of selected field area ranged from {_pct(value("B2_IL_CORN_MIN_PCT"))} to {_pct(value("B2_IL_CORN_MAX_PCT"))} in Illinois, {_pct(value("B2_IA_CORN_MIN_PCT"))} to {_pct(value("B2_IA_CORN_MAX_PCT"))} in Iowa, and {_pct(value("B2_NE_CORN_MIN_PCT"))} to {_pct(value("B2_NE_CORN_MAX_PCT"))} in Nebraska. Soybean's share ranged from {_pct(value("B2_IL_SOY_MIN_PCT"))} to {_pct(value("B2_IL_SOY_MAX_PCT"))}, {_pct(value("B2_IA_SOY_MIN_PCT"))} to {_pct(value("B2_IA_SOY_MAX_PCT"))}, and {_pct(value("B2_NE_SOY_MIN_PCT"))} to {_pct(value("B2_NE_SOY_MAX_PCT"))}, respectively. Minor crop classes were at or below {_pct(value("B2_MINOR_MAX_EXCL_IL2019_PCT"), 1)} of area in every farm-year except Illinois in 2019, when fallow reached {_pct(value("B2_IL_2019_MINOR_PCT"), 1)}. Unmapped or No Data area was at or below {_pct(max(value("B2_IL_UNMAPPED_MAX_PCT"), value("B2_IA_UNMAPPED_MAX_PCT"), value("B2_NE_UNMAPPED_MAX_PCT")), 1)}.

**What this means in an agricultural context:** The Cropland Data Layer (CDL) is a satellite-based classification of what was growing, not a farmer report or ground truth. These shares describe the 10 selected fields; they are not a county crop-acreage estimate and do not show why a field was in a particular crop.

**Figure:** B2

**Traceability:** `B2_IL_CORN_MIN_PCT`, `B2_IL_CORN_MAX_PCT`, `B2_IA_CORN_MIN_PCT`, `B2_IA_CORN_MAX_PCT`, `B2_NE_CORN_MIN_PCT`, `B2_NE_CORN_MAX_PCT`, `B2_IL_SOY_MIN_PCT`, `B2_IL_SOY_MAX_PCT`, `B2_IA_SOY_MIN_PCT`, `B2_IA_SOY_MAX_PCT`, `B2_NE_SOY_MIN_PCT`, `B2_NE_SOY_MAX_PCT`, `B2_MINOR_MAX_EXCL_IL2019_PCT`, `B2_IL_2019_MINOR_PCT`, `B2_IL_UNMAPPED_MAX_PCT`, `B2_IA_UNMAPPED_MAX_PCT`, `B2_NE_UNMAPPED_MAX_PCT` — from `b2_crop_composition_summary.csv`.

### Finding 5 — Corn repeats more often than soybeans in these short sequences

**Observation level:** Field level (year-to-year transitions within each field), summarized by farm group.

**What we found:** The 30 fields produced {_num(value("B3_TOTAL_TRANSITIONS"))} year-to-year transitions, {_num(value("B3_MATRIX_ELIGIBLE_TRANSITIONS"))} of which had corn or soybeans in both years. Corn followed corn in {_pct(value("B3_IL_CORN_PERSISTENCE_PCT"))} of those transitions in Illinois ({_num(value("B3_IL_CORN_SAME_CROP"))} of {_num(value("B3_IL_CORN_TRANSITIONS"))}), {_pct(value("B3_IA_CORN_PERSISTENCE_PCT"))} in Iowa ({_num(value("B3_IA_CORN_SAME_CROP"))} of {_num(value("B3_IA_CORN_TRANSITIONS"))}), and {_pct(value("B3_NE_CORN_PERSISTENCE_PCT"))} in Nebraska ({_num(value("B3_NE_CORN_SAME_CROP"))} of {_num(value("B3_NE_CORN_TRANSITIONS"))}). Soybean followed soybean in {_pct(value("B3_IL_SOYBEANS_PERSISTENCE_PCT"))} of the eligible transitions in Illinois ({_num(value("B3_IL_SOYBEANS_SAME_CROP"))} of {_num(value("B3_IL_SOYBEANS_TRANSITIONS"))}), {_pct(value("B3_IA_SOYBEANS_PERSISTENCE_PCT"))} in Iowa ({_num(value("B3_IA_SOYBEANS_SAME_CROP"))} of {_num(value("B3_IA_SOYBEANS_TRANSITIONS"))}), and {_pct(value("B3_NE_SOYBEANS_PERSISTENCE_PCT"))} in Nebraska ({_num(value("B3_NE_SOYBEANS_SAME_CROP"))} of {_num(value("B3_NE_SOYBEANS_TRANSITIONS"))}).

**What this means in an agricultural context:** This describes the sequences observed in these fields over four year-to-year steps. It does not estimate the probability that another field will repeat a crop, and it does not explain why a field stayed in corn or switched crops.

**Figure:** B3

**Traceability:** `B3_TOTAL_TRANSITIONS`, `B3_MATRIX_ELIGIBLE_TRANSITIONS`, `B3_IL_CORN_PERSISTENCE_PCT`, `B3_IL_CORN_SAME_CROP`, `B3_IL_CORN_TRANSITIONS`, `B3_IA_CORN_PERSISTENCE_PCT`, `B3_IA_CORN_SAME_CROP`, `B3_IA_CORN_TRANSITIONS`, `B3_NE_CORN_PERSISTENCE_PCT`, `B3_NE_CORN_SAME_CROP`, `B3_NE_CORN_TRANSITIONS`, `B3_IL_SOYBEANS_PERSISTENCE_PCT`, `B3_IL_SOYBEANS_SAME_CROP`, `B3_IL_SOYBEANS_TRANSITIONS`, `B3_IA_SOYBEANS_PERSISTENCE_PCT`, `B3_IA_SOYBEANS_SAME_CROP`, `B3_IA_SOYBEANS_TRANSITIONS`, `B3_NE_SOYBEANS_PERSISTENCE_PCT`, `B3_NE_SOYBEANS_SAME_CROP`, `B3_NE_SOYBEANS_TRANSITIONS` — from `b3_rotation_summary.csv` and `b3_rotation_transitions.csv`.

## Weather-grid observations

### Finding 6 — The three farms have different seasonal temperature profiles

**Observation level:** Weather-grid level (NASA POWER cells, 2021–2025).

**What we found:** Averaged over April–September, monthly mean temperature was {_num(value("C1_IL_APR_SEP_MEAN_T2M_C"), 1)} °C in Illinois, {_num(value("C1_IA_APR_SEP_MEAN_T2M_C"), 1)} °C in Iowa, and {_num(value("C1_NE_APR_SEP_MEAN_T2M_C"), 1)} °C in Nebraska. July mean monthly precipitation was about {_num(value("C1_IL_JUL_MEAN_PRECIP_MM"))} mm in Illinois, {_num(value("C1_IA_JUL_MEAN_PRECIP_MM"))} mm in Iowa, and {_num(value("C1_NE_JUL_MEAN_PRECIP_MM"))} mm in Nebraska. These summaries rest on {_num(value("C1_IL_N_CELLS"))} weather cell in Illinois, {_num(value("C1_IA_N_CELLS"))} in Iowa, and {_num(value("C1_NE_N_CELLS"))} in Nebraska.

**What this means in an agricultural context:** Temperature and rainfall timing influence crop development and field operations, but these are grid-cell summaries, not on-farm measurements. They describe the 2021–2025 period and should not be read as long-term climate normals.

**Figure:** C1

**Traceability:** `C1_IL_APR_SEP_MEAN_T2M_C`, `C1_IA_APR_SEP_MEAN_T2M_C`, `C1_NE_APR_SEP_MEAN_T2M_C`, `C1_IL_JUL_MEAN_PRECIP_MM`, `C1_IA_JUL_MEAN_PRECIP_MM`, `C1_NE_JUL_MEAN_PRECIP_MM`, `C1_IL_N_CELLS`, `C1_IA_N_CELLS`, `C1_NE_N_CELLS` — from `c1_seasonal_climatology.csv`.

### Finding 7 — Growing seasons vary widely from year to year

**Observation level:** Weather-grid level (25 cell-years across five cells, 2021–2025).

**What we found:** April–September precipitation averaged {_num(value("C2_IL_PRECIP_MEAN_MM"))} mm in Illinois, {_num(value("C2_IA_PRECIP_MEAN_MM"))} mm in Iowa, and {_num(value("C2_NE_PRECIP_MEAN_MM"))} mm in Nebraska. The observed ranges were {_num(value("C2_IL_PRECIP_MIN_MM"))}–{_num(value("C2_IL_PRECIP_MAX_MM"))} mm, {_num(value("C2_IA_PRECIP_MIN_MM"))}–{_num(value("C2_IA_PRECIP_MAX_MM"))} mm, and {_num(value("C2_NE_PRECIP_MIN_MM"))}–{_num(value("C2_NE_PRECIP_MAX_MM"))} mm. Growing degree days (GDD, a measure of heat accumulation) averaged {_num(value("C2_IL_GDD_MEAN"))} in Illinois, {_num(value("C2_IA_GDD_MEAN"))} in Iowa, and {_num(value("C2_NE_GDD_MEAN"))} in Nebraska; observed ranges were {_num(value("C2_IL_GDD_MIN"))}–{_num(value("C2_IL_GDD_MAX"))}, {_num(value("C2_IA_GDD_MIN"))}–{_num(value("C2_IA_GDD_MAX"))}, and {_num(value("C2_NE_GDD_MIN"))}–{_num(value("C2_NE_GDD_MAX"))}. Illinois has {_num(value("C2_IL_CELLS"))} weather cell, Iowa has {_num(value("C2_IA_CELLS"))}, and Nebraska has {_num(value("C2_NE_CELLS"))}.

**What this means in an agricultural context:** GDD describes heat available for crop development, and seasonal precipitation describes water supply. The wide ranges show that one season can differ substantially from the five-year average. Fields that share a weather cell receive identical weather values, so the weather sample is five cells, not 30 independent fields.

**Figure:** C2

**Traceability:** `C2_IL_PRECIP_MEAN_MM`, `C2_IA_PRECIP_MEAN_MM`, `C2_NE_PRECIP_MEAN_MM`, `C2_IL_PRECIP_MIN_MM`, `C2_IL_PRECIP_MAX_MM`, `C2_IA_PRECIP_MIN_MM`, `C2_IA_PRECIP_MAX_MM`, `C2_NE_PRECIP_MIN_MM`, `C2_NE_PRECIP_MAX_MM`, `C2_IL_GDD_MEAN`, `C2_IA_GDD_MEAN`, `C2_NE_GDD_MEAN`, `C2_IL_GDD_MIN`, `C2_IL_GDD_MAX`, `C2_IA_GDD_MIN`, `C2_IA_GDD_MAX`, `C2_NE_GDD_MIN`, `C2_NE_GDD_MAX`, `C2_IL_CELLS`, `C2_IA_CELLS`, `C2_NE_CELLS` — from `c2_growing_season_cells.csv`.

## All-level observations

### Finding 8 — Crop and weather results cover different time windows

**Observation level:** All levels.

**What we found:** Crop-history data cover {_num(value("ALL_CDL_YEARS"))} years (2019–2023), with {_num(value("ALL_FIELDS"))} fields and {_num(value("B3_TOTAL_TRANSITIONS"))} transitions. Weather data cover {_num(value("ALL_WEATHER_YEARS"))} years (2021–2025), with {_num(value("ALL_CELL_YEARS"))} cell-years and {_num(value("ALL_FARM_YEARS"))} farm-years. The two windows overlap for {_num(value("ALL_OVERLAP_YEARS"))} years (2021–2023).

**What this means in an agricultural context:** The crop and weather figures can be read side by side, but they do not support a joint crop-weather model or a claim that weather caused a particular crop sequence. The overlap is three years.

**Figure:** B1, C3

**Traceability:** `ALL_CDL_YEARS`, `ALL_FIELDS`, `B3_TOTAL_TRANSITIONS`, `ALL_WEATHER_YEARS`, `ALL_CELL_YEARS`, `ALL_FARM_YEARS`, `ALL_OVERLAP_YEARS` — from `run_manifest.json`, `b3_rotation_transitions.csv`, `c2_growing_season_cells.csv`, and `c3_climate_space.csv`.

### Finding 9 — The sample is small and deliberately chosen

**Observation level:** All levels.

**What we found:** The dataset contains {_num(value("ALL_FARMS"))} farms, {_num(value("ALL_FIELDS"))} fields (10 per farm), and {_num(value("ALL_POWER_CELLS"))} NASA POWER weather cells. Fields were selected purposively: five corn and five soybean fields per farm, at least 40 ha, inside the farm's county, non-overlapping, and at least 1 km apart. No yield, management, input, or soil data are included.

**What this means in an agricultural context:** These results are a structured description of a small, deliberately chosen sample. They can support discussion and further questions, but they are not a basis for farm-specific recommendations or county-level conclusions.

**Figure:** A1, A3, A4

**Traceability:** `ALL_FARMS`, `ALL_FIELDS`, `ALL_POWER_CELLS` — from `run_manifest.json`; selection constraints are recorded in the profile and manifest caveats.

## What these findings do not support

- They do not estimate county or state crop acreage.
- They do not estimate rotation probabilities for other fields.
- They do not show that weather caused a crop choice or a rotation pattern.
- They do not show that field shape causes management, yield, or edge-effect outcomes.
- They do not support farm-specific management recommendations.
"""


def build_readme() -> str:
    """Return the synthesis README."""
    return """# Assignment 2 synthesis

This folder contains the Phase 3 synthesis of the ten approved field-comparison
figures. It is generated from the approved Phase 2 CSVs, the A4 geometry
addendum CSVs, and `run_manifest.json`. It does not read raw grower data for new
analysis, does not refit models, and does not modify figures or tables.

## Files

| File | Purpose |
|---|---|
| `key_findings.md` | Plain-language findings with observation levels, agricultural context, and traceability |
| `key_metrics.csv` | Every number used in the findings, with source table and source columns |
| `figure_index.csv` | One row per figure with question, takeaway, limitation, and paths |
| `validation_summary.json` | Frozen commit, contract result, input/output hashes, counts, and environment |
| `README.md` | This guide |

## Reading the findings

The findings distinguish three observation levels:

- **Field level:** one field or a comparison among the 10 selected fields.
- **Farm-group level:** all 10 selected fields in a farm combined.
- **Weather-grid level:** NASA POWER grid cells, not fields.

Crop history covers 2019–2023. Weather covers 2021–2025. The overlap is
2021–2023. The fields are a purposive, size-stratified sample of 30 fields across
three farms, and weather comes from five shared POWER cells. These limits are
carried into every finding.

## Verification

Run from the repository root:

```bash
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \\
  my-farm-advisor/eda/eda-field-comparison/scripts/verify_outputs.py \\
  --profile assignment2
```

The verifier is read-only. It checks the approved figure and table hashes, the
43 source-input hashes, CSV row counts and invariants, metric-to-table
traceability, finding traceability, and the Phase 2 commit ancestry. It does not
regenerate figures.

## Regeneration

The synthesis can be rebuilt without touching the approved figures:

```bash
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \\
  my-farm-advisor/eda/eda-field-comparison/scripts/build_synthesis.py \\
  --profile assignment2
```

The builder refuses to run if any approved figure or table hash differs from the
frozen approved-output snapshot (Phase 2 plus A4).
"""


def _package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "not installed"


def build_validation_summary(
    *,
    profile: dict[str, Any],
    profile_path: Path,
    data_root: Path,
    output_dir: Path,
    manifest: dict[str, Any],
    tables: dict[str, pd.DataFrame],
) -> dict[str, Any]:
    """Build the reproducibility snapshot for the synthesis."""
    contract = manifest.get("validation", {})
    summary = manifest.get("summary", {})
    c2 = tables["c2_cells"]
    c3 = tables["c3"]
    b1 = tables["b1_dominant"]
    b3 = tables["b3_transitions"]
    farm_year = c3[c3["level"] == "farm_year_mean"]
    power_cells = manifest.get("power_cells", {})
    source_inputs = discover_source_inputs(profile, data_root)
    source_hashes = [
        {
            "path": str(path.relative_to(data_root)),
            "sha256": sha256_file(path),
        }
        for path in source_inputs
    ]
    figure_hashes = {
        filename: sha256_file(output_dir / "figures" / filename)
        for filename in sorted(APPROVED_FIGURE_HASHES)
    }
    table_hashes = {
        filename: sha256_file(output_dir / "tables" / filename)
        for filename in sorted(APPROVED_TABLE_HASHES)
    }
    return {
        "phase": "phase-3",
        "synthesis_version": SYNTHESIS_VERSION,
        "module_version": __version__,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "profile": profile["profile"],
        "profile_path": str(profile_path),
        "data_root": str(data_root),
        "output_dir": str(output_dir),
        "synthesis_dir": str(output_dir / "synthesis"),
        "phase2_commit": PHASE2_COMMIT,
        "repository": {
            "head_commit": _git("rev-parse", "HEAD"),
            "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
            "worktree_dirty_at_generation": bool(_git("status", "--porcelain")),
        },
        "contract": {
            "passed": bool(contract.get("passed")),
            "check_count": int(contract.get("check_count", 0)),
        },
        "counts": {
            "farms": int(summary.get("farm_count", 0)),
            "fields": int(summary.get("field_count", 0)),
            "field_years": int(len(b1)),
            "transitions": int(len(b3)),
            "power_cells": int(sum(len(value) for value in power_cells.values())),
            "cell_years": int(len(c2)),
            "farm_years": int(len(farm_year)),
            "monthly_cell_years": int(len(c2) * 12),
            "boundary_geometry_fields": int(len(tables["a4_geometry"])),
            "boundary_geometry_farms": int(
                (tables["a4_summary"]["farm_key"] != "ALL").sum()
            ),
            "boundary_geometry_summary_rows": int(len(tables["a4_summary"])),
        },
        "approved_figure_hashes": APPROVED_FIGURE_HASHES,
        "approved_phase1_hashes": APPROVED_PHASE1_HASHES,
        "figure_hashes": figure_hashes,
        "approved_table_hashes": APPROVED_TABLE_HASHES,
        "table_hashes": table_hashes,
        "source_inputs": source_hashes,
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "pandas": _package_version("pandas"),
            "numpy": _package_version("numpy"),
            "matplotlib": _package_version("matplotlib"),
            "geopandas": _package_version("geopandas"),
            "shapely": _package_version("shapely"),
            "pyproj": _package_version("pyproj"),
        },
        "synthesis_outputs": [
            "key_findings.md",
            "key_metrics.csv",
            "figure_index.csv",
            "validation_summary.json",
            "README.md",
        ],
        "caveats": manifest.get("caveats", []),
    }


def build_synthesis(
    *,
    profile: dict[str, Any],
    profile_path: Path,
    data_root: Path,
    output_dir: Path,
) -> dict[str, Path]:
    """Generate the five synthesis outputs without modifying approved data."""
    require_approved_outputs(output_dir)
    manifest = load_manifest(output_dir)
    tables = load_tables(output_dir)
    synthesis_dir = output_dir / "synthesis"
    synthesis_dir.mkdir(parents=True, exist_ok=True)

    metrics = build_key_metrics(tables, manifest)
    figure_index = build_figure_index()
    findings = build_key_findings(metrics)
    validation = build_validation_summary(
        profile=profile,
        profile_path=profile_path,
        data_root=data_root,
        output_dir=output_dir,
        manifest=manifest,
        tables=tables,
    )
    readme = build_readme()

    paths = {
        "key_findings": synthesis_dir / "key_findings.md",
        "key_metrics": synthesis_dir / "key_metrics.csv",
        "figure_index": synthesis_dir / "figure_index.csv",
        "validation_summary": synthesis_dir / "validation_summary.json",
        "readme": synthesis_dir / "README.md",
    }
    paths["key_findings"].write_text(findings, encoding="utf-8")
    metrics.to_csv(paths["key_metrics"], index=False)
    figure_index.to_csv(paths["figure_index"], index=False)
    paths["validation_summary"].write_text(
        json.dumps(validation, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    paths["readme"].write_text(readme, encoding="utf-8")
    return paths
