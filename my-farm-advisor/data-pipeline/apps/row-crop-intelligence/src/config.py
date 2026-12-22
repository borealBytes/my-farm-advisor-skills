"""Application configuration and runtime-path resolution.

The runtime convention used by the data pipeline is:

    DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime

The actual pipeline data lives under ``${DATA_PIPELINE_DATA_ROOT}/data-pipeline``.
This module keeps that distinction explicit so the app never guesses a path
from the repository checkout.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DATA_ROOT = Path("/home/coder/my-farm-advisor-runtime")
GROWER_SLUG = "ia-grower"
FARM_SLUG = "iowa-demo-farm"
FARM_DISPLAY_NAME = "Iowa Demo Farm"

EXPECTED_FIELDS = tuple(f"ia-r{i}" for i in range(1, 11))
RICH_FIELDS = ("ia-r1", "ia-r2", "ia-r3")
NDVI_OBSERVATION_FIELDS = ("ia-r3",)

DEFAULT_FIELD_ID = "ia-r3"
DEFAULT_GROWING_YEAR = 2023
GROWING_YEARS = tuple(range(2021, 2026))
WEATHER_YEARS = tuple(range(2021, 2026))
CDL_YEARS = tuple(range(2019, 2024))

# Shared semantic crop colors used by charts and the field map.
CROP_COLOR_HEX = {
    "Corn": "#D97706",
    "Soybeans": "#15803D",
}
DEFAULT_CROP_COLOR_HEX = "#64748B"
CROP_COLOR_RGB = {
    "Corn": (245, 158, 11),
    "Soybeans": (34, 197, 94),
}
DEFAULT_CROP_COLOR_RGB = (100, 116, 139)


class ConfigurationError(RuntimeError):
    """Raised when the runtime data root is missing or misconfigured."""


@dataclass(frozen=True)
class AppConfig:
    """Resolved paths for the Iowa Demo Farm application."""

    data_root: Path

    @property
    def runtime_root(self) -> Path:
        return self.data_root / "data-pipeline"

    @property
    def farm_root(self) -> Path:
        return self.runtime_root / "growers" / GROWER_SLUG / "farms" / FARM_SLUG

    @property
    def farm_tables(self) -> Path:
        return self.farm_root / "derived" / "tables"

    @property
    def farm_boundary(self) -> Path:
        return self.farm_root / "boundary" / "field_boundaries.geojson"

    @property
    def farm_metadata(self) -> Path:
        return self.farm_root / "farm.json"

    @property
    def a2_tables(self) -> Path:
        return self.runtime_root / "eda" / "assignment-2" / "tables"

    @property
    def a3_tables(self) -> Path:
        return self.runtime_root / "eda" / "assignment-3-phase1" / "tables"

    def validate(self) -> None:
        """Fail fast when the expected runtime tree is unavailable."""

        if not self.data_root.is_absolute():
            raise ConfigurationError(
                "DATA_PIPELINE_DATA_ROOT must be an absolute path; "
                f"got: {self.data_root}"
            )

        if not self.data_root.exists():
            raise ConfigurationError(
                "DATA_PIPELINE_DATA_ROOT does not exist: "
                f"{self.data_root}"
            )

        if not self.runtime_root.exists():
            hint = ""
            if (self.data_root / "growers").exists():
                hint = (
                    " DATA_PIPELINE_DATA_ROOT must point to the runtime base "
                    "(the parent of data-pipeline/), not the data-pipeline "
                    "directory itself."
                )
            raise ConfigurationError(
                f"Runtime data-pipeline directory not found: {self.runtime_root}.{hint}"
            )

        required = {
            "farm metadata": self.farm_metadata,
            "field boundaries": self.farm_boundary,
            "farm tables": self.farm_tables,
            "Assignment #2 tables": self.a2_tables,
            "Assignment #3 phase-1 tables": self.a3_tables,
        }
        missing = [f"{label} ({path})" for label, path in required.items() if not path.exists()]
        if missing:
            raise ConfigurationError(
                "Required runtime data is missing: " + "; ".join(missing)
            )


def resolve_data_root(value: str | Path | None = None) -> Path:
    """Resolve the runtime base from an explicit value or the environment."""

    raw = value if value is not None else os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if raw is None or str(raw).strip() == "":
        raw = DEFAULT_DATA_ROOT

    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise ConfigurationError(
            "DATA_PIPELINE_DATA_ROOT must be an absolute path; "
            f"got: {raw}"
        )
    return path.resolve(strict=False)


def load_config(data_root: str | Path | None = None) -> AppConfig:
    """Build and validate an :class:`AppConfig`."""

    config = AppConfig(data_root=resolve_data_root(data_root))
    config.validate()
    return config
