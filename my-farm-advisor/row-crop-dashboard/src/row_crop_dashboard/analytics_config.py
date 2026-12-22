"""Configuration wrapper for the Phase 4 analytical layer.

Phase 4 reads the validated Phase 3 integrated tables read-only and writes
derived analytical outputs to a separate runtime directory. The approved scope
and baseline configuration are loaded through the existing Phase 3 loader so
scope validation is not duplicated.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import DashboardConfig, load_config
from .dependencies import InputValidationError


def _resolve_under_farm(farm_root: Path, relative: str, label: str) -> Path:
    candidate = (farm_root / relative).resolve(strict=False)
    try:
        candidate.relative_to(farm_root.resolve(strict=False))
    except ValueError as exc:
        raise InputValidationError(
            f"{label} resolves outside farm root {farm_root}: {relative!r}"
        ) from exc
    return candidate


@dataclass(frozen=True)
class AnalyticsConfig:
    """Phase 4 configuration layered over the validated Phase 3 scope."""

    base: DashboardConfig
    integrated_dir: Path
    analytics_dir: Path
    integrated_manifest_path: Path

    @property
    def config_path(self) -> Path:
        return self.base.config_path

    @property
    def config_sha256(self) -> str:
        return self.base.config_sha256

    @property
    def raw(self) -> dict[str, Any]:
        return self.base.raw

    @property
    def runtime_base(self) -> Path:
        return self.base.runtime_base

    @property
    def farm_root(self) -> Path:
        return self.base.farm_root

    @property
    def grower_slug(self) -> str:
        return self.base.grower_slug

    @property
    def farm_slug(self) -> str:
        return self.base.farm_slug

    @property
    def farm_display_name(self) -> str:
        return self.base.farm_display_name

    @property
    def years(self) -> tuple[int, ...]:
        return self.base.years

    @property
    def expected_field_ids(self) -> tuple[str, ...]:
        return self.base.expected_field_ids

    @property
    def expected_field_year_count(self) -> int:
        return self.base.expected_field_year_count

    @property
    def baseline_manifest(self) -> Path:
        return self.base.baseline_manifest

    @property
    def phase2_baseline_summary(self) -> Path:
        return self.base.phase2_baseline_summary

    @property
    def definitions(self) -> dict[str, Any]:
        return dict(self.base.raw.get("definitions", {}))

    @property
    def limitations(self) -> list[str]:
        return list(self.base.raw.get("limitations", []))


def load_analytics_config(
    config_path: str | Path,
    data_root: str | Path | None = None,
) -> AnalyticsConfig:
    """Load Phase 4 config, validate scope, and resolve integrated/analytics dirs."""
    base = load_config(config_path, data_root)
    scope = base.raw.get("scope", {})
    integrated_subdir = scope.get("integrated_input_subdir")
    if not integrated_subdir:
        raise InputValidationError(
            "Phase 4 configuration scope must define integrated_input_subdir"
        )
    integrated_dir = _resolve_under_farm(
        base.farm_root, str(integrated_subdir), "integrated_input_subdir"
    )
    if not integrated_dir.is_dir():
        raise InputValidationError(
            f"Phase 3 integrated input directory not found: {integrated_dir}"
        )
    integrated_manifest_path = integrated_dir / "data_coverage_manifest.json"
    if not integrated_manifest_path.is_file():
        raise InputValidationError(
            f"Phase 3 integrated manifest not found: {integrated_manifest_path}"
        )
    analytics_subdir = scope.get("analytics_output_subdir")
    if analytics_subdir:
        analytics_dir = _resolve_under_farm(
            base.farm_root, str(analytics_subdir), "analytics_output_subdir"
        )
    else:
        analytics_dir = base.output_dir
    if analytics_dir.resolve(strict=False) == integrated_dir.resolve(strict=False):
        raise InputValidationError(
            "Phase 4 analytics output directory must be separate from Phase 3 integrated directory"
        )
    return AnalyticsConfig(
        base=base,
        integrated_dir=integrated_dir,
        analytics_dir=analytics_dir,
        integrated_manifest_path=integrated_manifest_path,
    )
