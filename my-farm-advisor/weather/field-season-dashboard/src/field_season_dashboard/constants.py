"""Shared constants and analytical definitions for field-season dashboards."""

from __future__ import annotations

from datetime import date

GROWING_SEASON_START_MONTH = 4
GROWING_SEASON_START_DAY = 1
GROWING_SEASON_END_MONTH = 9
GROWING_SEASON_END_DAY = 30

GDD_BASE_C = 10.0
GDD_CAP_C = 30.0
GDD_MILESTONES_C_DAY = (500.0, 1000.0)

HEAVY_PRECIPITATION_MM = 25.0
HOT_DAY_C = 30.0
EXTREME_HEAT_C = 35.0
FROST_C = 0.0

NDVI_CHANGE_THRESHOLD = 0.05
NDVI_VALID_MIN = -1.0
NDVI_VALID_MAX = 1.0
DEFAULT_MIN_VALID_FRACTION = 0.80

WEATHER_REQUIRED_COLUMNS = (
    "date",
    "T2M",
    "T2M_MAX",
    "T2M_MIN",
    "PRECTOTCORR",
)

SENTINEL_MISSING_VALUE = -900.0

# Shared display scales for the Assignment 3 multi-year comparison. The renderer
# uses these common bounds across years and expands only if a year's data would
# otherwise clip, so observations remain directly comparable.
SHARED_NDVI_Y_MIN = 0.0
SHARED_NDVI_Y_MAX = 1.0
SHARED_PRECIP_Y_TOP = 100.0
SHARED_TEMP_Y_MIN = -12.0
SHARED_TEMP_Y_MAX = 55.0
SHARED_GDD_Y_TOP = 2400.0


def growing_season_bounds(year: int) -> tuple[date, date]:
    """Return the inclusive analytical growing-season bounds for *year*."""
    return (
        date(year, GROWING_SEASON_START_MONTH, GROWING_SEASON_START_DAY),
        date(year, GROWING_SEASON_END_MONTH, GROWING_SEASON_END_DAY),
    )


def growing_season_label() -> str:
    """Return the human-readable growing-season label used in reports."""
    return "Apr 1–Sep 30"
