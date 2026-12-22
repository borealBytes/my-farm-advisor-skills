"""Configuration-driven, read-only scope discovery for the integrated model."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .dependencies import InputValidationError, resolve_runtime_base, validate_slug

_NATURAL_TOKEN = re.compile(r"(\d+)")


def natural_sort_key(value: str) -> tuple[Any, ...]:
    """Sort ``ia-r2`` before ``ia-r10`` while remaining deterministic."""
    parts = _NATURAL_TOKEN.split(str(value))
    return tuple(int(part) if part.isdigit() else part for part in parts)


def _require_keys(data: dict[str, Any], keys: list[str], label: str) -> None:
    missing = [key for key in keys if key not in data]
    if missing:
        raise InputValidationError(f"{label} is missing required keys: {missing}")


def _resolve_under(root: Path, relative: str, label: str) -> Path:
    candidate = (root / relative).resolve(strict=False)
    root_resolved = root.resolve(strict=False)
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise InputValidationError(
            f"{label} resolves outside {root_resolved}: {relative!r}"
        ) from exc
    return candidate


@dataclass(frozen=True)
class DashboardConfig:
    config_path: Path
    config_sha256: str
    raw: dict[str, Any]
    runtime_base: Path
    grower_slug: str
    farm_slug: str
    farm_display_name: str
    years: tuple[int, ...]
    expected_field_ids: tuple[str, ...]
    expected_field_year_count: int
    farm_root: Path
    farm_json_path: Path
    fields_root: Path
    farm_weather_table: Path
    authoritative_crop_table: Path
    ssurgo_horizons_table: Path
    ssurgo_summary_table: Path
    soilgrids_stats_table: Path
    baseline_manifest: Path
    phase2_baseline_summary: Path
    output_dir: Path
    approved_new_output_prefixes: tuple[str, ...] = ()
    sentinel2_correction_enabled: bool = False
    sentinel2_metadata_path: Path | None = None
    sentinel2_metadata_sha256: str | None = None

    @property
    def definitions(self) -> dict[str, Any]:
        return dict(self.raw.get("definitions", {}))

    @property
    def limitations(self) -> list[str]:
        return list(self.raw.get("limitations", []))

    @property
    def sentinel2_correction(self) -> dict[str, Any]:
        return dict(self.raw.get("sentinel2_correction", {}))

    @property
    def approved_runtime_prefixes(self) -> tuple[str, ...]:
        base = f"growers/{self.grower_slug}/farms/{self.farm_slug}"
        return tuple(f"{base}/{prefix}" for prefix in self.approved_new_output_prefixes)


def load_config(config_path: str | Path, data_root: str | Path | None = None) -> DashboardConfig:
    """Load the phase configuration and validate the approved scope."""
    path = Path(config_path).expanduser().resolve()
    if not path.is_file():
        raise InputValidationError(f"Configuration file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputValidationError(f"Invalid JSON in configuration file: {path}") from exc

    _require_keys(raw, ["config_version", "project", "phase", "scope", "definitions"], "Configuration")
    scope = raw["scope"]
    if not isinstance(scope, dict):
        raise InputValidationError("Configuration scope must be an object")
    _require_keys(
        scope,
        [
            "grower_slug",
            "farm_slug",
            "farm_display_name",
            "years",
            "expected_field_count",
            "expected_field_ids",
            "expected_field_year_count",
            "authoritative_crop_table",
            "ssurgo_horizons_table",
            "ssurgo_summary_table",
            "soilgrids_stats_table",
            "farm_weather_table",
            "output_subdir",
            "baseline_manifest",
            "phase2_baseline_summary",
        ],
        "Configuration scope",
    )

    grower_slug = validate_slug(str(scope["grower_slug"]), "grower_slug")
    farm_slug = validate_slug(str(scope["farm_slug"]), "farm_slug")
    years = tuple(sorted({int(year) for year in scope["years"]}))
    if list(years) != sorted(int(year) for year in scope["years"]):
        raise InputValidationError("Configuration years must be unique integers")
    if len(years) != len(scope["years"]):
        raise InputValidationError("Configuration years contain duplicates")
    expected_fields = tuple(str(item) for item in scope["expected_field_ids"])
    if len(set(expected_fields)) != len(expected_fields):
        raise InputValidationError("Configuration expected_field_ids contain duplicates")
    for field_slug in expected_fields:
        validate_slug(field_slug, "expected_field_id")
    if int(scope["expected_field_count"]) != len(expected_fields):
        raise InputValidationError(
            "expected_field_count does not match expected_field_ids length"
        )
    expected_field_years = len(expected_fields) * len(years)
    if int(scope["expected_field_year_count"]) != expected_field_years:
        raise InputValidationError(
            "expected_field_year_count does not match fields x years: "
            f"{expected_field_years}"
        )

    approved_prefixes = scope.get("approved_new_output_prefixes", [])
    if not isinstance(approved_prefixes, list) or not all(
        isinstance(item, str) and item.strip() for item in approved_prefixes
    ):
        raise InputValidationError(
            "Configuration scope approved_new_output_prefixes must be a list of non-empty strings"
        )
    normalized_prefixes: list[str] = []
    for item in approved_prefixes:
        relative = item.strip().replace("\\", "/").strip("/")
        if not relative or relative.startswith("/") or ".." in Path(relative).parts:
            raise InputValidationError(
                f"Invalid approved_new_output_prefixes entry: {item!r}"
            )
        if relative not in normalized_prefixes:
            normalized_prefixes.append(relative)

    correction_raw = raw.get("sentinel2_correction")
    correction_enabled = False
    metadata_path: Path | None = None
    metadata_sha: str | None = None
    if correction_raw is not None:
        if not isinstance(correction_raw, dict):
            raise InputValidationError("Configuration sentinel2_correction must be an object")
        enabled = correction_raw.get("enabled", False)
        if not isinstance(enabled, bool):
            raise InputValidationError(
                "Configuration sentinel2_correction.enabled must be true or false"
            )
        correction_enabled = enabled
        if enabled:
            snapshot = correction_raw.get("metadata_snapshot")
            if not snapshot or not isinstance(snapshot, str):
                raise InputValidationError(
                    "Configuration sentinel2_correction.metadata_snapshot is required when enabled"
                )
            metadata_path = _resolve_under(
                path.parent, snapshot, "sentinel2_correction.metadata_snapshot"
            )
            if not metadata_path.is_file():
                raise InputValidationError(
                    f"Sentinel-2 metadata snapshot not found: {metadata_path}"
                )
            from .dependencies import sha256_file as _sha256_file

            metadata_sha = _sha256_file(metadata_path)

    runtime_base = resolve_runtime_base(data_root)
    farm_root = runtime_base / "growers" / grower_slug / "farms" / farm_slug
    if not farm_root.is_dir():
        raise InputValidationError(f"Farm directory not found: {farm_root}")

    from .dependencies import sha256_file

    return DashboardConfig(
        config_path=path,
        config_sha256=sha256_file(path),
        raw=raw,
        runtime_base=runtime_base,
        grower_slug=grower_slug,
        farm_slug=farm_slug,
        farm_display_name=str(scope["farm_display_name"]),
        years=years,
        expected_field_ids=expected_fields,
        expected_field_year_count=expected_field_years,
        farm_root=farm_root,
        farm_json_path=farm_root / "farm.json",
        fields_root=farm_root / "fields",
        farm_weather_table=_resolve_under(
            farm_root, str(scope["farm_weather_table"]), "farm_weather_table"
        ),
        authoritative_crop_table=_resolve_under(
            farm_root, str(scope["authoritative_crop_table"]), "authoritative_crop_table"
        ),
        ssurgo_horizons_table=_resolve_under(
            farm_root, str(scope["ssurgo_horizons_table"]), "ssurgo_horizons_table"
        ),
        ssurgo_summary_table=_resolve_under(
            farm_root, str(scope["ssurgo_summary_table"]), "ssurgo_summary_table"
        ),
        soilgrids_stats_table=_resolve_under(
            runtime_base, str(scope["soilgrids_stats_table"]), "soilgrids_stats_table"
        ),
        baseline_manifest=_resolve_under(
            runtime_base, str(scope["baseline_manifest"]), "baseline_manifest"
        ),
        phase2_baseline_summary=_resolve_under(
            runtime_base,
            str(scope["phase2_baseline_summary"]),
            "phase2_baseline_summary",
        ),
        output_dir=_resolve_under(farm_root, str(scope["output_subdir"]), "output_subdir"),
        approved_new_output_prefixes=tuple(normalized_prefixes),
        sentinel2_correction_enabled=correction_enabled,
        sentinel2_metadata_path=metadata_path,
        sentinel2_metadata_sha256=metadata_sha,
    )


def discover_fields(config: DashboardConfig) -> list[str]:
    """Discover field directories and enforce the exact configured field set."""
    if not config.fields_root.is_dir():
        raise InputValidationError(f"Fields directory not found: {config.fields_root}")
    discovered = sorted(
        [
            path.name
            for path in config.fields_root.iterdir()
            if path.is_dir()
        ],
        key=natural_sort_key,
    )
    if len(discovered) != len(config.expected_field_ids):
        raise InputValidationError(
            f"Expected {len(config.expected_field_ids)} fields, discovered {len(discovered)}: "
            f"{discovered}"
        )
    if set(discovered) != set(config.expected_field_ids):
        raise InputValidationError(
            "Discovered fields do not match configured expected_field_ids: "
            f"discovered={discovered}, expected={list(config.expected_field_ids)}"
        )
    for field_slug in discovered:
        field_json = config.fields_root / field_slug / "field.json"
        if not field_json.is_file():
            raise InputValidationError(f"Field metadata missing: {field_json}")
        try:
            meta = json.loads(field_json.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise InputValidationError(f"Invalid field metadata JSON: {field_json}") from exc
        if meta.get("grower_slug") != config.grower_slug:
            raise InputValidationError(
                f"Field {field_slug} grower_slug does not match config: {meta.get('grower_slug')!r}"
            )
        if meta.get("farm_slug") != config.farm_slug:
            raise InputValidationError(
                f"Field {field_slug} farm_slug does not match config: {meta.get('farm_slug')!r}"
            )
        if meta.get("field_slug") != field_slug:
            raise InputValidationError(
                f"Field {field_slug} field_slug does not match directory name: {meta.get('field_slug')!r}"
            )
        if not str(meta.get("field_id", "")).strip():
            raise InputValidationError(f"Field {field_slug} has no registry field_id")
    return discovered


def discover_field_years(config: DashboardConfig, fields: list[str]) -> list[tuple[str, int]]:
    """Return the deterministic configured field-year combinations."""
    combinations = [
        (field_slug, year)
        for field_slug in sorted(fields, key=natural_sort_key)
        for year in config.years
    ]
    if len(combinations) != config.expected_field_year_count:
        raise InputValidationError(
            f"Expected {config.expected_field_year_count} field-years, "
            f"got {len(combinations)}"
        )
    return combinations
