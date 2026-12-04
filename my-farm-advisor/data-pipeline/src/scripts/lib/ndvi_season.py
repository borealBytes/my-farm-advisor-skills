"""Shared NDVI-season and daily-weather helpers for My Farm Advisor reporting.

These helpers are the single home for the NDVI scene discovery, NDVI means,
seasonal phenology metrics, crop-label lookup, and daily weather/GDD used by
more than one reporting script. They were extracted from the NDVI phenology EDA
so the field-season dashboard can reuse exactly the same definitions.

Pure and side-effect free: they read persisted pipeline outputs and return data
structures. Nothing here writes files or downloads anything.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

SENSORS = ("sentinel", "landsat")
SENSOR_LABELS = {"sentinel": "Sentinel-2", "landsat": "Landsat"}
SENSOR_COLORS = {"sentinel": "#2E7D32", "landsat": "#B07A1E"}

CROP_COLORS = {
    "Corn": "#E8B33A",
    "Soybeans": "#4E9F3D",
    "Winter Wheat": "#D8B26A",
    "Alfalfa": "#8E6BBE",
    "Grass/Pasture": "#A3C585",
    "Other": "#9E9E9E",
    "Unknown": "#C9C9C9",
}
GROWER_COLORS = ["#1F4E79", "#2E8B57", "#B07A1E", "#7A4E9E", "#B5484A"]

# Phenology thresholds (relative to a field-year's own amplitude).
GREENUP_FRACTION = 0.20   # crossing used for season start and end
MIN_AMPLITUDE = 0.10      # a season must span at least this much NDVI
MIN_OBSERVATIONS = 4      # minimum scenes to derive metrics for a field-year
DATE_RE = re.compile(r"(\d{8})")

# Defaults for the daily weather / GDD helpers.
GDD_BASE_C = 10.0


def crop_color(name: str) -> str:
    return CROP_COLORS.get(name, CROP_COLORS["Other"])


def day_of_year(values: pd.Series) -> pd.Series:
    """Day-of-year for a date-like Series, across pandas versions."""
    accessor = pd.to_datetime(values).dt
    return accessor.day_of_year if hasattr(accessor, "day_of_year") else accessor.dayofyear


def scene_dates(satellite_dir: Path, sensor: str, year: int) -> list[tuple[dt.date, Path]]:
    """Return (date, ndvi_tif) pairs for a sensor/year, sorted by date."""
    year_dir = satellite_dir / sensor / str(year)
    if not year_dir.is_dir():
        return []
    found: list[tuple[dt.date, Path]] = []
    for scene_dir in sorted(path for path in year_dir.iterdir() if path.is_dir()):
        tif = scene_dir / f"{scene_dir.name}_ndvi.tif"
        if not tif.exists():
            matches = sorted(scene_dir.glob("*_ndvi.tif"))
            if not matches:
                continue
            tif = matches[0]
        match = DATE_RE.search(scene_dir.name)
        if not match:
            continue
        try:
            date = dt.datetime.strptime(match.group(1), "%Y%m%d").date()
        except ValueError:
            continue
        found.append((date, tif))
    found.sort(key=lambda item: item[0])
    return found


def read_ndvi_mean(tif: Path) -> float | None:
    """Mean NDVI over the valid (non-nodata) pixels of a single scene raster."""
    with rasterio.open(tif) as ds:
        array = ds.read(1, masked=True)
        if array.count() == 0:
            return None
        return float(np.ma.mean(array))


def derive_phenology(dates: list[dt.date], values: list[float]) -> dict | None:
    """Seasonal phenology metrics from a pooled NDVI series for one field-year.

    Returns None when there are too few observations or the season is too flat.
    """
    if len(dates) < MIN_OBSERVATIONS:
        return None
    order = np.argsort([d.toordinal() for d in dates])
    x = np.array([dates[i].toordinal() for i in order], dtype=float)
    y = np.array([values[i] for i in order], dtype=float)
    if not np.isfinite(y).all():
        return None

    base = float(np.percentile(y, 10))
    peak_idx = int(np.argmax(y))
    peak = float(y[peak_idx])
    amplitude = peak - base
    if amplitude < MIN_AMPLITUDE:
        return None
    threshold = base + GREENUP_FRACTION * amplitude

    sos_idx = None
    for i in range(peak_idx + 1):
        if y[i] >= threshold:
            sos_idx = i
            break
    eos_idx = None
    for j in range(len(y) - 1, peak_idx - 1, -1):
        if y[j] >= threshold:
            eos_idx = j
            break

    sos_date = dt.date.fromordinal(int(x[sos_idx])) if sos_idx is not None else None
    eos_date = dt.date.fromordinal(int(x[eos_idx])) if eos_idx is not None else None
    season_length = (eos_date - sos_date).days if sos_date and eos_date else None

    if sos_idx is not None and eos_idx is not None and eos_idx > sos_idx:
        span = slice(sos_idx, eos_idx + 1)
        integrator = getattr(np, "trapezoid", getattr(np, "trapz", None))
        integrated = float(integrator(y[span], x[span]))
    else:
        integrated = None

    return {
        "n_obs": int(len(y)),
        "base_ndvi": round(base, 4),
        "peak_ndvi": round(peak, 4),
        "peak_doy": int(dt.date.fromordinal(int(x[peak_idx])).timetuple().tm_yday),
        "sos_doy": int(sos_date.timetuple().tm_yday) if sos_date else None,
        "eos_doy": int(eos_date.timetuple().tm_yday) if eos_date else None,
        "season_length_days": season_length,
        "amplitude": round(amplitude, 4),
        "integrated_ndvi": round(integrated, 2) if integrated is not None else None,
    }


def field_crop_map(field_id: str, summary_dir: Path, table_dir: Path) -> dict[int, str]:
    """Map year -> CDL crop name for a field, from the pipeline's NDVI join.

    Prefers the per-field NDVI/crop join table and falls back to the yearly
    summary JSON. Unlabeled years are reported as "Unknown".
    """
    result: dict[int, str] = {}
    join = table_dir / "ndvi_year_crop_join.csv"
    if join.exists():
        frame = pd.read_csv(join)
        for _, row in frame.iterrows():
            if str(row.get("field_id")) != str(field_id):
                continue
            year = int(row["year"])
            crop = str(row.get("crop_name") or "Unknown")
            crop = "Unknown" if crop.lower() in ("", "nan", "none") else crop
            result[year] = crop
    if result:
        return result
    summary = summary_dir / "ndvi_yearly_summary.json"
    if summary.exists():
        payload = json.loads(summary.read_text(encoding="utf-8"))
        for entry in payload.get("years", []):
            crop = str(entry.get("crop_name") or "Unknown")
            crop = "Unknown" if crop.lower() in ("", "nan", "none") else crop
            result[int(entry["year"])] = crop
    return result


def read_daily_weather(path: Path) -> pd.DataFrame:
    """Read a field daily-weather CSV, parse `date`, and sort by date."""
    frame = pd.read_csv(path)
    frame["date"] = pd.to_datetime(frame["date"])
    return frame.sort_values("date").reset_index(drop=True)


def gdd_daily(frame: pd.DataFrame, base_c: float = GDD_BASE_C) -> pd.Series:
    """Daily growing degree days: max((T2M_MAX + T2M_MIN) / 2 - base, 0)."""
    mean_temp = (frame["T2M_MAX"] + frame["T2M_MIN"]) / 2.0
    return (mean_temp - base_c).clip(lower=0.0)
