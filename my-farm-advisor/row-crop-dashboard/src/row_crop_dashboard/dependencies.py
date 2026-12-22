"""Load validated sibling workflow modules without copying their code.

The Assignment 3 field-season dashboard modules own the approved growing
season, GDD, weather threshold, NDVI valid-pixel, and NDVI change-threshold
definitions. The SoilGrids provider module owns the verified SoilGrids band
units and scale factors. This module imports those definitions directly so
Phase 3 reuses the validated logic instead of duplicating it.
"""

from __future__ import annotations

import sys
from pathlib import Path

_SKILL_ROOT = Path(__file__).resolve().parents[2]
_MY_FARM_ADVISOR_ROOT = _SKILL_ROOT.parent
_FIELD_SEASON_SRC = (
    _MY_FARM_ADVISOR_ROOT / "weather" / "field-season-dashboard" / "src"
)
_SOILGRIDS_SRC = _MY_FARM_ADVISOR_ROOT / "soil" / "soilgrids-global" / "src"


def _ensure_on_path(path: Path) -> None:
    if path.is_dir() and str(path) not in sys.path:
        sys.path.insert(0, str(path))


_ensure_on_path(_FIELD_SEASON_SRC)
_ensure_on_path(_SOILGRIDS_SRC)

from field_season_dashboard.constants import (  # noqa: E402
    DEFAULT_MIN_VALID_FRACTION,
    EXTREME_HEAT_C,
    FROST_C,
    GDD_BASE_C,
    GDD_CAP_C,
    GDD_MILESTONES_C_DAY,
    HEAVY_PRECIPITATION_MM,
    HOT_DAY_C,
    NDVI_CHANGE_THRESHOLD,
    NDVI_VALID_MAX,
    NDVI_VALID_MIN,
    SENTINEL_MISSING_VALUE,
    WEATHER_REQUIRED_COLUMNS,
    growing_season_bounds,
    growing_season_label,
)
from field_season_dashboard.inputs import (  # noqa: E402
    InputValidationError,
    load_field_metadata,
    relative_to_runtime,
    resolve_runtime_base,
    sha256_file,
    validate_slug,
)
from field_season_dashboard.ndvi import (  # noqa: E402
    extract_sentinel_ndvi,
    load_field_boundary,
    summarize_ndvi,
)
from field_season_dashboard.weather import (  # noqa: E402
    compute_seasonal_weather,
    load_daily_weather,
    summarize_weather,
    validate_gdd_series,
)
from soilgrids_global import (  # noqa: E402
    BAND_SPECS,
    DEFAULT_BANDS,
    DEFAULT_DEPTH_INTERVALS,
)

__all__ = [
    "BAND_SPECS",
    "DEFAULT_BANDS",
    "DEFAULT_DEPTH_INTERVALS",
    "DEFAULT_MIN_VALID_FRACTION",
    "EXTREME_HEAT_C",
    "FROST_C",
    "GDD_BASE_C",
    "GDD_CAP_C",
    "GDD_MILESTONES_C_DAY",
    "HEAVY_PRECIPITATION_MM",
    "HOT_DAY_C",
    "InputValidationError",
    "NDVI_CHANGE_THRESHOLD",
    "NDVI_VALID_MAX",
    "NDVI_VALID_MIN",
    "SENTINEL_MISSING_VALUE",
    "WEATHER_REQUIRED_COLUMNS",
    "compute_seasonal_weather",
    "extract_sentinel_ndvi",
    "growing_season_bounds",
    "growing_season_label",
    "load_daily_weather",
    "load_field_boundary",
    "load_field_metadata",
    "relative_to_runtime",
    "resolve_runtime_base",
    "sha256_file",
    "summarize_ndvi",
    "summarize_weather",
    "validate_gdd_series",
    "validate_slug",
]
