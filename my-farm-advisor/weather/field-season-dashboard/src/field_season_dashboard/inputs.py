"""Resolve approved data-pipeline inputs and CDL crop selections."""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd


class InputValidationError(ValueError):
    """Raised when an approved input is missing or fails validation."""


_SAFE_SLUG = re.compile(r"^[A-Za-z0-9._-]+$")


def validate_slug(value: str, label: str) -> str:
    slug = str(value)
    if not slug or slug in {".", ".."} or "/" in slug or "\\" in slug:
        raise InputValidationError(f"Invalid {label}: {value!r}")
    if not _SAFE_SLUG.fullmatch(slug):
        raise InputValidationError(f"Invalid {label}: {value!r}")
    return slug


def resolve_runtime_base(data_root: str | Path | None = None) -> Path:
    """Return the data-pipeline runtime base directory.

    ``data_root`` or ``DATA_PIPELINE_DATA_ROOT`` must point to the absolute
    runtime root; the data-pipeline base is ``<root>/data-pipeline``.
    """
    raw = data_root if data_root is not None else os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not raw:
        raise InputValidationError(
            "DATA_PIPELINE_DATA_ROOT is required (or pass --data-root). "
            "Use an absolute path outside the skill checkout."
        )
    root = Path(raw).expanduser()
    if not root.is_absolute():
        raise InputValidationError(
            f"DATA_PIPELINE_DATA_ROOT must be an absolute path, got: {raw}"
        )
    runtime_base = (root.resolve(strict=False) / "data-pipeline").resolve(strict=False)
    if not runtime_base.is_dir():
        raise InputValidationError(
            f"Runtime data-pipeline directory not found: {runtime_base}"
        )
    return runtime_base


def _normalized_farm_artifact_prefix(farm_slug: str) -> str:
    normalized = validate_slug(farm_slug, "farm_slug").replace("-", "_")
    if normalized.endswith("_farm"):
        normalized = normalized[: -len("_farm")]
    return normalized


def discover_field_location(
    runtime_base: Path,
    field_slug: str,
    grower_slug: str | None = None,
    farm_slug: str | None = None,
) -> tuple[str, str]:
    """Resolve or auto-discover the grower and farm for *field_slug*."""
    field_slug = validate_slug(field_slug, "field_slug")
    if grower_slug and farm_slug:
        return (
            validate_slug(grower_slug, "grower_slug"),
            validate_slug(farm_slug, "farm_slug"),
        )
    matches: list[tuple[str, str]] = []
    growers_root = runtime_base / "growers"
    if growers_root.is_dir():
        for grower_dir in sorted(growers_root.iterdir()):
            farms_root = grower_dir / "farms"
            if not farms_root.is_dir():
                continue
            for farm_dir in sorted(farms_root.iterdir()):
                candidate = farm_dir / "fields" / field_slug
                if candidate.is_dir():
                    matches.append((grower_dir.name, farm_dir.name))
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise InputValidationError(
            f"Field {field_slug!r} was not found under {growers_root}"
        )
    raise InputValidationError(
        f"Field {field_slug!r} is ambiguous; pass --grower and --farm. "
        f"Matches: {matches}"
    )


@dataclass(frozen=True)
class FieldPaths:
    runtime_base: Path
    grower_slug: str
    farm_slug: str
    field_slug: str
    field_dir: Path
    boundary_path: Path
    weather_path: Path
    sentinel_manifest_path: Path
    cdl_table_path: Path
    field_json_path: Path
    runtime_dashboard_dir: Path


def resolve_field_paths(
    runtime_base: Path,
    field_slug: str,
    year: int,
    grower_slug: str | None = None,
    farm_slug: str | None = None,
) -> FieldPaths:
    grower_slug, farm_slug = discover_field_location(
        runtime_base, field_slug, grower_slug, farm_slug
    )
    field_slug = validate_slug(field_slug, "field_slug")
    field_dir = runtime_base / "growers" / grower_slug / "farms" / farm_slug / "fields" / field_slug
    farm_tables = (
        runtime_base / "growers" / grower_slug / "farms" / farm_slug / "derived" / "tables"
    )
    prefix = _normalized_farm_artifact_prefix(farm_slug)
    cdl_table = farm_tables / f"{prefix}_{int(year)}_cdl.csv"
    return FieldPaths(
        runtime_base=runtime_base,
        grower_slug=grower_slug,
        farm_slug=farm_slug,
        field_slug=field_slug,
        field_dir=field_dir,
        boundary_path=field_dir / "boundary" / "field_boundary.geojson",
        weather_path=field_dir / "weather" / "daily_weather.csv",
        sentinel_manifest_path=field_dir / "satellite" / "sentinel" / "manifest.json",
        cdl_table_path=cdl_table,
        field_json_path=field_dir / "field.json",
        runtime_dashboard_dir=field_dir / "derived" / "dashboards",
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def relative_to_runtime(path: Path, runtime_base: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(runtime_base.resolve()))
    except ValueError:
        return str(Path(path))


def load_field_metadata(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def load_crop_selection(cdl_path: Path, field_slug: str, year: int) -> dict[str, Any]:
    """Load and validate the existing farm CDL table for one field-year.

    The dominant crop is the row with the largest ``pct`` value for the field.
    No CDL table is modified or regenerated by this function.
    """
    if not cdl_path.exists():
        raise InputValidationError(f"Existing CDL crop-year table not found: {cdl_path}")
    df = pd.read_csv(cdl_path)
    required = {"field_id", "crop_code", "crop_name", "pixel_count", "pct"}
    missing = required - set(df.columns)
    if missing:
        raise InputValidationError(
            f"CDL table {cdl_path} is missing columns: {sorted(missing)}"
        )
    rows = df[df["field_id"].astype(str) == str(field_slug)].copy()
    if "year" in rows.columns:
        rows = rows[pd.to_numeric(rows["year"], errors="coerce") == int(year)]
    if rows.empty:
        raise InputValidationError(
            f"CDL table {cdl_path} has no row for field {field_slug!r} in {year}"
        )
    rows["pct"] = pd.to_numeric(rows["pct"], errors="coerce")
    rows["pixel_count"] = pd.to_numeric(rows["pixel_count"], errors="coerce")
    if rows[["pct", "pixel_count"]].isna().any().any():
        raise InputValidationError(f"CDL table {cdl_path} has non-numeric pct/pixel_count")
    rows = rows.sort_values(["pct", "pixel_count"], ascending=False).reset_index(drop=True)
    dominant = rows.iloc[0]
    if float(dominant["pct"]) <= 0:
        raise InputValidationError(f"CDL table {cdl_path} has a zero dominant crop share")
    return {
        "crop_code": int(dominant["crop_code"]),
        "crop_name": str(dominant["crop_name"]),
        "pct": float(dominant["pct"]),
        "pixel_count": int(dominant["pixel_count"]),
        "crop_source": str(dominant.get("crop_source", "cdl")),
        "field_rows": [
            {
                "crop_code": int(row["crop_code"]),
                "crop_name": str(row["crop_name"]),
                "pct": float(row["pct"]),
                "pixel_count": int(row["pixel_count"]),
                "crop_source": str(row.get("crop_source", "cdl")),
            }
            for _, row in rows.iterrows()
        ],
    }
