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


# --------------------------------------------------------------------------- #
# shared time axis, coverage checks, and notable events
# --------------------------------------------------------------------------- #

# The plotting axis covers the growing season generously (Mar 1 - Nov 30) so the
# NDVI, water, heat, and temperature panels share one comparable x-axis. The
# water/heat season totals use the tighter Apr 1 - Sep 30 window.
GROWING_SEASON_START_DOY = 60    # Mar 1
GROWING_SEASON_END_DOY = 334     # Nov 30
SEASON_START_DOY = 91            # Apr 1 (totals window)
SEASON_END_DOY = 273             # Sep 30 (totals window)

# Default notable-event thresholds, shared so every consumer agrees.
RAIN_HEAVY_MM = 20.0        # daily precip considered a heavy-rain event
HOT_DAY_C = 35.0            # daytime max considered a hot day
INSEASON_HOT_C = 33.0       # in-season heat flag used when hot days are few
COOL_MIN_C = 0.0            # overnight low for a cold spell
COOL_SPELL_MIN_DAYS = 3     # consecutive days to count as a cold spell
NDVI_DIP_DROP = 0.10        # local minimum drop versus both neighbours
NDVI_RISE = 0.20            # scene-to-scene green-up jump
NDVI_RISE_MAX_GAP_D = 14    # maximum days for a rapid-increase event
MAX_EVENTS = 3              # detected events kept per category

EVENT_THRESHOLDS = {
    "heavy_rain_mm": RAIN_HEAVY_MM,
    "hot_day_c": HOT_DAY_C,
    "inseason_hot_c": INSEASON_HOT_C,
    "cool_min_c": COOL_MIN_C,
    "ndvi_dip_drop": NDVI_DIP_DROP,
    "ndvi_rise": NDVI_RISE,
    "ndvi_rise_max_gap_d": NDVI_RISE_MAX_GAP_D,
}


def season_axis(year: int, start_doy: int = GROWING_SEASON_START_DOY,
                end_doy: int = GROWING_SEASON_END_DOY) -> pd.DatetimeIndex:
    """The shared daily date axis for a growing season."""
    start = dt.date(year, 1, 1) + dt.timedelta(days=start_doy - 1)
    end = dt.date(year, 1, 1) + dt.timedelta(days=end_doy - 1)
    return pd.date_range(start, end, freq="D")


def align_ndvi_weather(weather: pd.DataFrame, ndvi: pd.DataFrame | None) -> pd.DataFrame:
    """Align a daily weather frame and sparse NDVI observations on one date axis.

    Returns the weather frame with a normalized `date` column and an added
    `ndvi_scene` column holding the mean NDVI of any scenes on that date
    (same-day sensors are averaged); NaN on days without a scene.
    """
    aligned = weather.copy()
    aligned["date"] = pd.to_datetime(aligned["date"]).dt.normalize()
    if ndvi is not None and not ndvi.empty:
        per_date = (
            ndvi.assign(date=pd.to_datetime(ndvi["date"]).dt.normalize())
            .groupby("date", as_index=False)["ndvi"].mean()
        )
        lookup = dict(zip(per_date["date"], per_date["ndvi"]))
        aligned["ndvi_scene"] = aligned["date"].map(lookup)
    else:
        aligned["ndvi_scene"] = np.nan
    return aligned.sort_values("date").reset_index(drop=True)


def scene_gaps(ndvi: pd.DataFrame, min_days: int = 2) -> list[dict]:
    """Gaps of at least `min_days` between consecutive scene dates."""
    if ndvi is None or ndvi.empty:
        return []
    dates = sorted({pd.Timestamp(d).normalize() for d in ndvi["date"]})
    gaps: list[dict] = []
    for i in range(1, len(dates)):
        days = (dates[i] - dates[i - 1]).days
        if days >= min_days:
            gaps.append({
                "start": dates[i - 1].date().isoformat(),
                "end": dates[i].date().isoformat(),
                "days": int(days),
            })
    return sorted(gaps, key=lambda g: -g["days"])


def coverage_checks(weather: pd.DataFrame, ndvi: pd.DataFrame | None,
                    year: int, start_doy: int = GROWING_SEASON_START_DOY,
                    end_doy: int = GROWING_SEASON_END_DOY) -> dict:
    """Basic missing/sparse-date checks for a field-year.

    Reports weather day coverage over the requested window and NDVI scene gap
    statistics. `sparse` flags a field-year whose largest scene gap is 21+ days.
    """
    axis = season_axis(year, start_doy, end_doy)
    present = set(pd.to_datetime(weather["date"]).dt.normalize())
    missing = [d.date().isoformat() for d in axis if d not in present]
    gaps = scene_gaps(ndvi)
    max_gap = max((g["days"] for g in gaps), default=0)
    return {
        "window_doy": [start_doy, end_doy],
        "window_days": int(len(axis)),
        "weather_days_present": int(len(axis) - len(missing)),
        "weather_days_missing": int(len(missing)),
        "weather_missing_dates": missing[:20],
        "weather_complete": len(missing) == 0,
        "ndvi_scene_days": int(ndvi["date"].dt.normalize().nunique()) if ndvi is not None and not ndvi.empty else 0,
        "ndvi_gaps": gaps,
        "ndvi_max_gap_days": int(max_gap),
        "ndvi_sparse": bool(max_gap >= 21),
    }


def _consecutive_runs(mask: pd.Series) -> list[tuple[int, int]]:
    """Return (start, end) positional index runs of consecutive True values."""
    runs: list[tuple[int, int]] = []
    start = None
    for i, flag in enumerate(mask.to_numpy()):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(mask) - 1))
    return runs


def detect_events(weather: pd.DataFrame, ndvi: pd.DataFrame | None,
                  year: int, start_doy: int = GROWING_SEASON_START_DOY,
                  end_doy: int = GROWING_SEASON_END_DOY,
                  max_events: int = MAX_EVENTS) -> dict[str, list[dict]]:
    """Detect notable weather and NDVI events for a single field-year.

    Weather events (heavy rain, hot days, cold spells) are limited to the
    growing-season window so annotations line up with the shared axis. NDVI
    dips and rapid increases are pooled by date, so same-day sensors are
    averaged and a cross-sensor jump is flagged rather than read as canopy
    change.
    """
    events: dict[str, list[dict]] = {
        "rain": [], "hot": [], "cool": [], "dip": [], "rise": [],
    }
    weather = weather.copy()
    weather["date"] = pd.to_datetime(weather["date"]).dt.normalize()
    doys = day_of_year(weather["date"])
    in_season = (doys >= start_doy) & (doys <= end_doy)
    season = weather[in_season]

    def _event(date: dt.date, kind: str, value: float, caption: str) -> dict:
        return {"date": date.isoformat(), "doy": date.timetuple().tm_yday,
                "kind": kind, "value": round(float(value), 2), "caption": caption}

    # ---- heavy rain ----
    rain = season[season["PRECTOTCORR"] >= RAIN_HEAVY_MM]
    rain = rain.sort_values("PRECTOTCORR", ascending=False).head(max_events).sort_values("date")
    for _, r in rain.iterrows():
        events["rain"].append(_event(
            r["date"].date(), "heavy_rain", r["PRECTOTCORR"],
            f"heavy rain {r['PRECTOTCORR']:.0f} mm"))

    # ---- hot days (fall back to the in-season flag when few exceed the high bar) ----
    hot = season[season["T2M_MAX"] >= HOT_DAY_C]
    if len(hot) < max_events:
        hot = season[season["T2M_MAX"] >= INSEASON_HOT_C]
    hot = hot.sort_values("T2M_MAX", ascending=False).head(max_events).sort_values("date")
    for _, r in hot.iterrows():
        events["hot"].append(_event(
            r["date"].date(), "hot_day", r["T2M_MAX"],
            f"max {r['T2M_MAX']:.0f} °C"))

    # ---- cold spells: in-season runs of >=3 days with overnight low <= threshold ----
    cold_mask = season["T2M_MIN"] <= COOL_MIN_C
    runs = [(s, e) for s, e in _consecutive_runs(cold_mask) if (e - s + 1) >= COOL_SPELL_MIN_DAYS]
    runs.sort(key=lambda se: se[1] - se[0], reverse=True)
    for s, e in runs[:max_events]:
        chunk = season.iloc[s:e + 1]
        low = float(chunk["T2M_MIN"].min())
        low_date = chunk.loc[chunk["T2M_MIN"].idxmin(), "date"].date()
        events["cool"].append(_event(
            low_date, "cold_spell", low,
            f"cold spell {e - s + 1}d (min {low:.0f} °C)"))

    # ---- NDVI series pooled by date, so same-day sensors are averaged ----
    if ndvi is not None and not ndvi.empty:
        per_date = (
            ndvi.assign(date=pd.to_datetime(ndvi["date"]).dt.normalize())
            .sort_values("date")
            .groupby("date", as_index=False)
            .agg(ndvi=("ndvi", "mean"), sensor=("sensor", "first"))
        )
        vals = per_date["ndvi"].to_numpy()
        dates = list(per_date["date"])

        for i in range(1, len(vals) - 1):
            if vals[i] <= vals[i - 1] - NDVI_DIP_DROP and vals[i] <= vals[i + 1] - NDVI_DIP_DROP:
                events["dip"].append(_event(
                    dates[i].date(), "ndvi_dip", vals[i], f"NDVI dip {vals[i]:.2f}"))

        for i in range(1, len(vals)):
            gap = (dates[i].date() - dates[i - 1].date()).days
            delta = vals[i] - vals[i - 1]
            if gap <= NDVI_RISE_MAX_GAP_D and delta >= NDVI_RISE:
                note = ""
                if per_date["sensor"].iloc[i] != per_date["sensor"].iloc[i - 1]:
                    note = " (sensor change)"
                events["rise"].append(_event(
                    dates[i].date(), "ndvi_rise", delta,
                    f"green-up +{delta:.2f} / {gap}d{note}"))

    events["dip"] = sorted(events["dip"], key=lambda e: e["value"])[:max_events]
    events["rise"] = sorted(events["rise"], key=lambda e: -e["value"])[:max_events]
    for key in events:
        events[key].sort(key=lambda e: e["doy"])
    return events
