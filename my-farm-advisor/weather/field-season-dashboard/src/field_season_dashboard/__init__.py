"""Reusable field-season weather and Sentinel-2 NDVI dashboard workflow."""

from .captions import build_caption
from .constants import (
    DEFAULT_MIN_VALID_FRACTION,
    EXTREME_HEAT_C,
    FROST_C,
    GDD_BASE_C,
    GDD_CAP_C,
    GDD_MILESTONES_C_DAY,
    HEAVY_PRECIPITATION_MM,
    HOT_DAY_C,
    NDVI_CHANGE_THRESHOLD,
    growing_season_bounds,
    growing_season_label,
)
from .events import detect_events, events_to_dataframe
from .pipeline import run_field_season_dashboard
from .weather import compute_seasonal_weather, load_daily_weather, summarize_weather

__all__ = [
    "DEFAULT_MIN_VALID_FRACTION",
    "EXTREME_HEAT_C",
    "FROST_C",
    "GDD_BASE_C",
    "GDD_CAP_C",
    "GDD_MILESTONES_C_DAY",
    "HEAVY_PRECIPITATION_MM",
    "HOT_DAY_C",
    "NDVI_CHANGE_THRESHOLD",
    "build_caption",
    "compute_seasonal_weather",
    "detect_events",
    "events_to_dataframe",
    "growing_season_bounds",
    "growing_season_label",
    "load_daily_weather",
    "run_field_season_dashboard",
    "summarize_weather",
]
