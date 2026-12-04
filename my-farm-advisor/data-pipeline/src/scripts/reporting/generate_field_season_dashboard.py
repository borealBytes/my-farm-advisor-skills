#!/usr/bin/env python3
"""Field-season dashboard: one field, one year, NDVI plus weather.

A focused, single-field-year prototype that pairs the satellite NDVI the
pipeline has already downloaded with the field's daily weather, on one page. For
the requested field and year it reads the per-scene NDVI rasters and the daily
weather CSV, derives the same seasonal phenology metrics the NDVI phenology EDA
uses, and renders a six-panel dashboard plus data tables.

Inputs (read from the canonical runtime tree, never downloaded here):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/
  boundary/field_boundaries.geojson
  fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif
  fields/<field>/weather/daily_weather.csv
  fields/<field>/derived/tables/ndvi_year_crop_join.csv
  fields/<field>/derived/summaries/ndvi_yearly_summary.json

Outputs (one run under the EDA tree):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-dashboard/output/<run-name>/
  field_season_dashboard.png   six-panel NDVI + weather dashboard
  field_season_ndvi.csv        per-scene NDVI observations for the field-year
  field_season_weather.csv     daily weather with GDD and cumulative series
  field_season_metrics.json    derived phenology and season totals
  manifest.json                params, hashed inputs, artifacts, metrics

There is no HTML, dashboard framework, or multi-field comparison here by
design; this is a single field-year prototype.

Usage:
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
  python generate_field_season_dashboard.py \
      --grower il-grower --field il-1 --year 2023 \
      --run-name assignment-3
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path

# --data-root must be applied before runtime-path helpers read the environment
# at import time (paths.py resolves DATA_ROOT once, at module import).
_PRE = argparse.ArgumentParser(add_help=False)
_PRE.add_argument("--data-root", default=None)
_PRE_ARGS, _ = _PRE.parse_known_args()
if _PRE_ARGS.data_root:
    os.environ["DATA_PIPELINE_DATA_ROOT"] = str(
        Path(_PRE_ARGS.data_root).expanduser().resolve(strict=False)
    )

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

_SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS))
sys.path.insert(0, str(_SCRIPTS / "lib"))

from paths import (  # noqa: E402
    DATA_ROOT,
    GROWERS_ROOT,
    farm_boundary_path,
    field_satellite_dir,
    field_summaries_dir,
    field_tables_dir,
    field_weather_path,
)
from ndvi_season import (  # noqa: E402
    GDD_BASE_C,
    GREENUP_FRACTION,
    SENSORS,
    SENSOR_COLORS,
    SENSOR_LABELS,
    derive_phenology,
    day_of_year,
    field_crop_map,
    gdd_daily,
    read_daily_weather,
    read_ndvi_mean,
    scene_dates,
)

# Seasonal window for water and heat totals (April-September).
SEASON_START_DOY = 91
SEASON_END_DOY = 273

ARTIFACTS: list[dict[str, str]] = [
    {"file": "field_season_dashboard.png", "kind": "figure",
     "story": "NDVI green-up, peak and senescence paired with the season's water, heat, and temperature, with notable events called out."},
    {"file": "field_season_aligned.csv", "kind": "table",
     "story": "Daily weather aligned to the field-year date axis, with scene NDVI where present."},
    {"file": "field_season_ndvi.csv", "kind": "table",
     "story": "Per-scene NDVI observations for the field-year, by sensor."},
    {"file": "field_season_weather.csv", "kind": "table",
     "story": "Daily weather with daily and cumulative GDD and precipitation."},
    {"file": "field_season_metrics.json", "kind": "table",
     "story": "Derived phenology metrics, season water/heat totals, and notable events."},
]

CAVEATS = [
    "One field-year only; this prototype does not compare fields or years.",
    "NDVI is a greenness index, not a biophysical crop variable; it saturates over dense canopies.",
    "Scenes are sparse (roughly monthly) and cloud-screened upstream, so season-start/end dates carry multi-day to weekly uncertainty.",
    "Sentinel-2 and Landsat differ in native resolution and revisit; agreement is good but absolute levels differ.",
    "Rapid-NDVI-change callouts that cross sensors are flagged as sensor changes, not canopy change.",
    "Crop labels outside the CDL window are reported as Unknown.",
]

# --------------------------------------------------------------------------- #
# event thresholds
# --------------------------------------------------------------------------- #

RAIN_HEAVY_MM = 20.0        # daily precip considered a heavy-rain event
HOT_DAY_C = 35.0            # daytime max considered a hot day
INSEASON_HOT_C = 33.0       # in-season heat flag used when hot days are few
COOL_MIN_C = 0.0            # overnight low for a cold spell
NDVI_DIP_DROP = 0.10        # local minimum drop versus both neighbours
NDVI_RISE = 0.20            # scene-to-scene green-up jump
NDVI_RISE_MAX_GAP_D = 14    # maximum days for a rapid-increase event
MAX_EVENTS = 3              # detected events kept per category


def _style() -> None:
    plt.rcParams.update(
        {
            "figure.dpi": 110,
            "savefig.dpi": 200,
            "font.size": 10,
            "axes.titlesize": 11,
            "axes.titleweight": "bold",
            "axes.labelsize": 10,
            "axes.grid": True,
            "grid.alpha": 0.25,
            "grid.linewidth": 0.6,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "legend.frameon": False,
        }
    )


def _save(fig, path: Path, dpi: int) -> str:
    fig.savefig(path, dpi=dpi, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path.name


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(DATA_ROOT.resolve()))
    except ValueError:
        return str(path)


def _month_ticks(ax, year: int, start_month: int = 3, end_month: int = 11) -> None:
    ticks = [dt.date(year, month, 1) for month in range(start_month, end_month + 1)]
    ax.set_xticks(ticks)
    ax.set_xticklabels([t.strftime("%b") for t in ticks])


def _callout(ax, date, y: float, text: str, up: bool = True, color: str = "#333") -> None:
    """Attach a short boxed caption to a point, offset above or below."""
    offset = 14 if up else -16
    ax.annotate(
        text, (date, y), xytext=(0, offset), textcoords="offset points",
        ha="center", va="bottom" if up else "top", fontsize=7, color=color,
        zorder=6,
        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#bbbbbb", lw=0.6, alpha=0.92),
        arrowprops=dict(arrowstyle="-", color="#999999", lw=0.6, shrinkA=0, shrinkB=2),
    )


# --------------------------------------------------------------------------- #
# discovery
# --------------------------------------------------------------------------- #


def _find_farm(grower: str, field_id: str, farm_hint: str | None) -> tuple[str, Path, "object"]:
    """Return (farm_slug, boundary_path, field_geodataframe_row) for a field."""
    import geopandas as gpd

    def _read(grower_slug: str, farm_slug: str):
        boundary = farm_boundary_path(grower_slug, farm_slug)
        if not boundary.exists():
            return None, None
        frame = gpd.read_file(boundary)
        match = frame[frame["field_id"].astype(str) == str(field_id)]
        return boundary, match

    if farm_hint:
        boundary, match = _read(grower, farm_hint)
        if boundary is None:
            raise SystemExit(f"farm boundary not found: {grower}/{farm_hint}")
        if match.empty:
            raise SystemExit(f"field {field_id} not in {grower}/{farm_hint}")
        return farm_hint, boundary, match.iloc[0]

    farms_root = GROWERS_ROOT / grower / "farms"
    if not farms_root.is_dir():
        raise SystemExit(f"grower not found or has no farms: {grower}")
    for farm_dir in sorted(path for path in farms_root.iterdir() if path.is_dir()):
        boundary, match = _read(grower, farm_dir.name)
        if boundary is None:
            continue
        if not match.empty:
            return farm_dir.name, boundary, match.iloc[0]
    raise SystemExit(f"field {field_id} not found under grower {grower}")


def _field_area_ha(row, fallback_m: float = 0.0) -> float | None:
    for key in ("area_ha_est", "area_ha"):
        value = row.get(key)
        if value is not None and np.isfinite(float(value)) and float(value) > 0:
            return round(float(value), 1)
    if fallback_m > 0:
        return round(fallback_m / 10_000.0, 1)
    return None


# --------------------------------------------------------------------------- #
# alignment and event detection
# --------------------------------------------------------------------------- #


def _doy(date: dt.date) -> int:
    return date.timetuple().tm_yday


def _build_aligned(weather: pd.DataFrame, ndvi: pd.DataFrame) -> pd.DataFrame:
    """Daily weather aligned on a shared date axis with scene NDVI means."""
    aligned = weather.copy()
    aligned["date"] = aligned["date"].dt.normalize()
    per_date = (
        ndvi.assign(date=ndvi["date"].dt.normalize())
        .groupby("date", as_index=False)["ndvi"].mean()
    )
    lookup = dict(zip(per_date["date"], per_date["ndvi"]))
    aligned["ndvi_scene"] = aligned["date"].map(lookup)
    cols = ["date", "T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR",
            "gdd", "gdd_cum", "precip_cum", "ndvi_scene"]
    return aligned[cols].sort_values("date").reset_index(drop=True)


def _runs(mask: pd.Series) -> list[tuple[int, int]]:
    """Return (start, end) index runs of consecutive True values."""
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


def _detect_events(weather: pd.DataFrame, ndvi: pd.DataFrame) -> dict[str, list[dict]]:
    """Detect notable weather and NDVI events for a single field-year."""
    events: dict[str, list[dict]] = {
        "rain": [], "hot": [], "cool": [], "dip": [], "rise": [],
    }

    def _event(date: dt.date, kind: str, value: float, caption: str) -> dict:
        return {"date": date.strftime("%Y-%m-%d"), "doy": _doy(date),
                "kind": kind, "value": round(float(value), 2), "caption": caption}

    # ---- heavy rain ----
    rain = weather[weather["PRECTOTCORR"] >= RAIN_HEAVY_MM]
    rain = rain.sort_values("PRECTOTCORR", ascending=False).head(MAX_EVENTS).sort_values("date")
    for _, r in rain.iterrows():
        events["rain"].append(_event(
            r["date"].date(), "heavy_rain", r["PRECTOTCORR"],
            f"heavy rain {r['PRECTOTCORR']:.0f} mm"))

    # ---- hot days (fall back to the in-season flag when few exceed the high bar) ----
    hot = weather[weather["T2M_MAX"] >= HOT_DAY_C]
    if len(hot) < MAX_EVENTS:
        hot = weather[weather["T2M_MAX"] >= INSEASON_HOT_C]
    hot = hot.sort_values("T2M_MAX", ascending=False).head(MAX_EVENTS).sort_values("date")
    for _, r in hot.iterrows():
        events["hot"].append(_event(
            r["date"].date(), "hot_day", r["T2M_MAX"],
            f"max {r['T2M_MAX']:.0f} °C"))

    # ---- cold spells: runs of >=3 days with overnight low <= threshold ----
    cold_mask = weather["T2M_MIN"] <= COOL_MIN_C
    runs = [(s, e) for s, e in _runs(cold_mask) if e - s + 1 >= 3]
    runs.sort(key=lambda se: se[1] - se[0], reverse=True)
    for s, e in runs[:MAX_EVENTS]:
        chunk = weather.iloc[s:e + 1]
        low = float(chunk["T2M_MIN"].min())
        low_date = chunk.loc[chunk["T2M_MIN"].idxmin(), "date"].date()
        events["cool"].append(_event(
            low_date, "cold_spell", low,
            f"cold spell {e - s + 1}d (min {low:.0f} °C)"))

    # ---- NDVI series pooled by date, so same-day sensors are averaged ----
    per_date = (
        ndvi.assign(date=ndvi["date"].dt.normalize())
        .sort_values("date")
        .groupby("date", as_index=False)
        .agg(ndvi=("ndvi", "mean"), sensor=("sensor", "first"))
    )
    vals = per_date["ndvi"].to_numpy()
    dates = list(per_date["date"])

    # NDVI dips: local minima below both neighbours
    for i in range(1, len(vals) - 1):
        if vals[i] <= vals[i - 1] - NDVI_DIP_DROP and vals[i] <= vals[i + 1] - NDVI_DIP_DROP:
            events["dip"].append(_event(
                dates[i].date(), "ndvi_dip", vals[i],
                f"NDVI dip {vals[i]:.2f}"))

    # Rapid NDVI increases: consecutive pooled dates within the gap budget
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

    events["dip"] = sorted(events["dip"], key=lambda e: e["value"])[:MAX_EVENTS]
    events["rise"] = sorted(events["rise"], key=lambda e: -e["value"])[:MAX_EVENTS]
    for key in events:
        events[key].sort(key=lambda e: e["doy"])
    return events


# --------------------------------------------------------------------------- #
# figures
# --------------------------------------------------------------------------- #


def _seasonal_ndvi_panel(ax, ndvi: pd.DataFrame, year: int, metrics: dict,
                         events: dict) -> None:
    for sensor in SENSORS:
        sub = ndvi[ndvi["sensor"] == sensor]
        if sub.empty:
            continue
        ax.scatter(sub["date"], sub["ndvi"], s=28, color=SENSOR_COLORS[sensor],
                   edgecolor="white", linewidth=0.4, label=SENSOR_LABELS[sensor], zorder=3)
    pooled = ndvi.sort_values("date")
    ax.plot(pooled["date"], pooled["ndvi"], color="#555", lw=1, alpha=0.6, zorder=2)

    if metrics.get("peak_ndvi") is not None:
        peak_date = dt.date(year, 1, 1) + dt.timedelta(days=int(metrics["peak_doy"]) - 1)
        ax.scatter([peak_date], [metrics["peak_ndvi"]], s=70, marker="*",
                   color="#B5484A", zorder=5, label="Peak")
        ax.annotate(f"peak {metrics['peak_ndvi']:.2f}",
                    (peak_date, metrics["peak_ndvi"]),
                    xytext=(0, 10), textcoords="offset points", ha="center", fontsize=8)
    for key, label in (("sos_doy", "SOS"), ("eos_doy", "EOS")):
        doy = metrics.get(key)
        if doy:
            date = dt.date(year, 1, 1) + dt.timedelta(days=int(doy) - 1)
            ax.axvline(date, color="#777", lw=1, ls="--", alpha=0.7)
            ax.annotate(label, (date, ax.get_ylim()[1]), xytext=(2, -10),
                        textcoords="offset points", fontsize=8, color="#555")

    # notable NDVI events: dips below, the strongest green-up above
    ldate = {d.date(): v for d, v in zip(pooled["date"], pooled["ndvi"])}
    for e in events.get("dip", []):
        d = dt.date.fromisoformat(e["date"])
        y = ldate.get(d)
        if y is not None:
            _callout(ax, d, y, e["caption"], up=False)
    for e in sorted(events.get("rise", []), key=lambda e: -e["value"])[:1]:
        d = dt.date.fromisoformat(e["date"])
        y = ldate.get(d)
        if y is not None:
            _callout(ax, d, y, e["caption"], up=True, color="#2E7D32")
    ax.set_ylabel("Mean NDVI")
    ax.set_ylim(0, 1)
    ax.set_title("Seasonal NDVI")
    ax.legend(loc="lower right", ncol=2)
    _month_ticks(ax, year)
    ax.xaxis.set_minor_locator(mdates.MonthLocator())
    ax.tick_params(axis="x", which="minor", length=0)


def _ndvi_vs_gdd_panel(ax, ndvi: pd.DataFrame, gdd_lookup: dict, year: int) -> None:
    frame = ndvi.copy()
    frame["gdd_cum"] = frame["date"].map(lambda d: gdd_lookup.get(d.date()))
    frame = frame.dropna(subset=["gdd_cum"])
    if frame.empty:
        ax.axis("off")
        ax.set_title("NDVI vs GDD (no weather)")
        return
    for sensor in SENSORS:
        sub = frame[frame["sensor"] == sensor].sort_values("gdd_cum")
        if sub.empty:
            continue
        ax.scatter(sub["gdd_cum"], sub["ndvi"], s=28, color=SENSOR_COLORS[sensor],
                   edgecolor="white", linewidth=0.4, label=SENSOR_LABELS[sensor], zorder=3)
    ordered = frame.sort_values("gdd_cum")
    ax.plot(ordered["gdd_cum"], ordered["ndvi"], color="#555", lw=1, alpha=0.6)
    ax.set_xlabel("Cumulative GDD (°C-day, base 10)")
    ax.set_ylabel("Mean NDVI")
    ax.set_ylim(0, 1)
    ax.set_title("Greenness vs heat")
    ax.legend(loc="lower right")


def _water_panel(ax, weather: pd.DataFrame, year: int, events: dict) -> None:
    ax.bar(weather["date"], weather["PRECTOTCORR"], width=1.0, color="#4A90D9", alpha=0.6,
           label="Daily precip")
    ax.set_ylabel("Daily precip (mm)")
    ax.set_title("Water supply")
    ax2 = ax.twinx()
    ax2.plot(weather["date"], weather["precip_cum"], color="#1F4E79", lw=1.6,
             label="Cumulative")
    ax2.set_ylabel("Cumulative (mm)")
    ax2.grid(False)
    lines = ax.get_legend_handles_labels()[0] + ax2.get_legend_handles_labels()[0]
    labels = ax.get_legend_handles_labels()[1] + ax2.get_legend_handles_labels()[1]
    ax.legend(lines, labels, loc="upper left")
    _month_ticks(ax, year)
    # caption the heaviest rain events
    for e in sorted(events.get("rain", []), key=lambda e: -e["value"])[:2]:
        d = dt.date.fromisoformat(e["date"])
        match = weather[weather["date"].dt.date == d]
        if not match.empty:
            _callout(ax, d, float(match["PRECTOTCORR"].iloc[0]), e["caption"],
                     up=False, color="#1F4E79")


def _gdd_panel(ax, weather: pd.DataFrame, ndvi: pd.DataFrame, year: int) -> None:
    ax.plot(weather["date"], weather["gdd_cum"], color="#B07A1E", lw=1.8,
            label="Cumulative GDD")
    scene_dates = sorted(ndvi["date"].unique())
    ax.scatter(scene_dates, [0] * len(scene_dates), marker="v", s=40, color="#2E7D32",
               clip_on=False, zorder=5, label="NDVI scene")
    ax.set_ylim(bottom=-60)
    ax.set_ylabel("Cumulative GDD (°C-day)")
    ax.set_title("Heat accumulation")
    ax.legend(loc="upper left")
    _month_ticks(ax, year)


def _temperature_panel(ax, weather: pd.DataFrame, year: int, events: dict) -> None:
    """Daily temperature envelope: min-max band with the mean line."""
    dates = weather["date"]
    if not {"T2M_MIN", "T2M_MAX", "T2M"} <= set(weather.columns):
        ax.axis("off")
        ax.set_title("Temperature (columns missing)")
        return
    ax.fill_between(dates, weather["T2M_MIN"], weather["T2M_MAX"],
                    color="#E8B33A", alpha=0.30, label="min–max range")
    ax.plot(dates, weather["T2M"], color="#B5484A", lw=1.4, label="mean (T2M)")
    ax.axhline(0.0, color="#777", lw=0.8, ls=":", alpha=0.7)
    ax.set_ylabel("Temperature (°C)")
    ax.set_title("Daily temperature")
    ax.legend(loc="upper left")
    _month_ticks(ax, year)
    # hottest day and longest cold spell
    for e in sorted(events.get("hot", []), key=lambda e: -e["value"])[:1]:
        d = dt.date.fromisoformat(e["date"])
        match = weather[weather["date"].dt.date == d]
        if not match.empty:
            _callout(ax, d, float(match["T2M_MAX"].iloc[0]), e["caption"],
                     up=False, color="#B5484A")
    for e in events.get("cool", [])[:1]:
        d = dt.date.fromisoformat(e["date"])
        match = weather[weather["date"].dt.date == d]
        if not match.empty:
            _callout(ax, d, float(match["T2M_MIN"].iloc[0]), e["caption"],
                     up=True, color="#1F4E79")


def _metrics_panel(ax, info: dict, metrics: dict, weather_summary: dict) -> None:
    ax.axis("off")
    def row(label: str, value: str) -> str:
        return f"{label:<22}{value}"

    lines = [
        info["title"],
        "-" * 40,
        row("Field / farm", info["field_farm"]),
        row("County, state", info["county_state"]),
        row("Area", info["area"]),
        row(f"Crop ({info['year']})", info["crop"]),
        row("CDL source", info["crop_source"]),
        "",
        row("Scenes (S/L)", info["scenes"]),
        row("NDVI source", info["ndvi_source"]),
        row("Peak NDVI", info["peak"]),
        row("Season start (SOS)", info["sos"]),
        row("Season end (EOS)", info["eos"]),
        row("Season length", info["length"]),
        row("Amplitude", info["amplitude"]),
        row("Integrated NDVI", info["integrated"]),
        "",
        row("Season precip (Apr–Sep)", info["season_precip"]),
        row("Season GDD (Apr–Sep)", info["season_gdd"]),
    ]
    ax.text(0.0, 1.0, "\n".join(lines), va="top", ha="left", family="monospace",
            fontsize=9, transform=ax.transAxes)
    ax.set_title("Season summary")


def _build_dashboard(ndvi: pd.DataFrame, weather: pd.DataFrame, gdd_lookup: dict,
                     metrics: dict, info: dict, weather_summary: dict,
                     events: dict, year: int, out: Path, dpi: int) -> str:
    fig, axes = plt.subplots(2, 3, figsize=(15.5, 8.6))
    _seasonal_ndvi_panel(axes[0, 0], ndvi, year, metrics, events)
    _ndvi_vs_gdd_panel(axes[0, 1], ndvi, gdd_lookup, year)
    _water_panel(axes[0, 2], weather, year, events)
    _gdd_panel(axes[1, 0], weather, ndvi, year)
    _temperature_panel(axes[1, 1], weather, year, events)
    _metrics_panel(axes[1, 2], info, metrics, weather_summary)
    fig.suptitle(
        f"{info['field_farm']} — {year} season dashboard "
        f"({info['county_state']})",
        y=1.0,
    )
    fig.tight_layout()
    return _save(fig, out / "field_season_dashboard.png", dpi)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=None,
                        help="Runtime data root; defaults to $DATA_PIPELINE_DATA_ROOT")
    parser.add_argument("--grower", default="il-grower", help="Grower slug (default il-grower)")
    parser.add_argument("--field", default="il-1", help="Field id (default il-1)")
    parser.add_argument("--year", type=int, default=2023, help="Season year (default 2023)")
    parser.add_argument("--farm", default=None, help="Farm slug; auto-discovered if omitted")
    parser.add_argument("--sensors", nargs="*", default=list(SENSORS), choices=list(SENSORS))
    parser.add_argument("--run-name", default="default", help="Output subdirectory name")
    parser.add_argument("--out-dir", default=None, help="Absolute output directory override")
    parser.add_argument("--dpi", type=int, default=200, help="PNG resolution (default 200)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    year = int(args.year)
    sensors = [s for s in args.sensors if s in SENSORS] or list(SENSORS)

    _style()

    out_dir = (
        Path(args.out_dir).expanduser().resolve()
        if args.out_dir
        else (DATA_ROOT / "eda" / "field-season-dashboard" / "output" / args.run_name)
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    farm_slug, boundary, field_row = _find_farm(args.grower, args.field, args.farm)
    field_id = str(args.field)

    # ---- NDVI scenes ----
    satellite_dir = field_satellite_dir(args.grower, farm_slug, field_id)
    if not satellite_dir.is_dir():
        raise SystemExit(f"no satellite directory for {args.grower}/{farm_slug}/{field_id}")

    scene_inventory: list[dict] = []
    obs_rows: list[dict] = []
    for sensor in sensors:
        for date, tif in scene_dates(satellite_dir, sensor, year):
            scene_inventory.append({
                "sensor": sensor,
                "sensor_label": SENSOR_LABELS[sensor],
                "date": date.strftime("%Y-%m-%d"),
                "doy": date.timetuple().tm_yday,
                "path": _rel(tif),
            })
            mean = read_ndvi_mean(tif)
            if mean is None or not np.isfinite(mean):
                continue
            obs_rows.append({
                "grower": args.grower,
                "farm": farm_slug,
                "field_id": field_id,
                "year": year,
                "date": pd.Timestamp(date),
                "doy": date.timetuple().tm_yday,
                "sensor": sensor,
                "ndvi": round(mean, 4),
            })
    if not obs_rows:
        raise SystemExit(f"no NDVI scenes for {args.grower}/{farm_slug}/{field_id} in {year}")

    ndvi = pd.DataFrame(obs_rows).sort_values(["date", "sensor"]).reset_index(drop=True)

    pooled = sorted(zip(ndvi["date"].dt.date, ndvi["ndvi"]))
    metrics = derive_phenology([d for d, _ in pooled], [v for _, v in pooled]) or {}

    # ---- weather ----
    weather_path = field_weather_path(args.grower, farm_slug, field_id)
    if not weather_path.exists():
        raise SystemExit(f"no weather for {args.grower}/{farm_slug}/{field_id}")
    weather_all = read_daily_weather(weather_path)
    weather = weather_all[weather_all["date"].dt.year == year].copy()
    if weather.empty:
        raise SystemExit(f"no weather rows for {field_id} in {year}")
    weather["gdd"] = gdd_daily(weather, GDD_BASE_C)
    weather["gdd_cum"] = weather["gdd"].cumsum()
    weather["precip_cum"] = weather["PRECTOTCORR"].cumsum()
    gdd_lookup = dict(zip(weather["date"].dt.date, weather["gdd_cum"]))

    weather_doy = day_of_year(weather["date"])
    season = weather[(weather_doy >= SEASON_START_DOY) & (weather_doy <= SEASON_END_DOY)]
    weather_summary = {
        "days": int(len(weather)),
        "season_precip_mm": round(float(season["PRECTOTCORR"].sum()), 1),
        "annual_precip_mm": round(float(weather["PRECTOTCORR"].sum()), 1),
        "season_gdd": round(float(season["gdd"].sum())),
        "annual_gdd": round(float(weather["gdd"].sum())),
    }

    # ---- crop label & field context ----
    summary_dir = field_summaries_dir(args.grower, farm_slug, field_id)
    table_dir = field_tables_dir(args.grower, farm_slug, field_id)
    crop_map = field_crop_map(field_id, summary_dir, table_dir)
    crop = crop_map.get(year, "Unknown")
    cdl_join = table_dir / "ndvi_year_crop_join.csv"
    cdl_summary = summary_dir / "ndvi_yearly_summary.json"
    cdl_used = cdl_join if cdl_join.exists() else (cdl_summary if cdl_summary.exists() else None)

    county = str(field_row.get("county_name") or field_row.get("county") or "?")
    state = str(field_row.get("state") or "?")
    area_ha = _field_area_ha(field_row)
    area_acres = field_row.get("area_acres")
    if area_ha is not None and area_acres is not None and np.isfinite(float(area_acres)):
        area_text = f"{area_ha:,.1f} ha ({float(area_acres):,.0f} ac)"
    elif area_ha is not None:
        area_text = f"{area_ha:,.1f} ha"
    else:
        area_text = "n/a"

    def _doy_date(doy):
        return (dt.date(year, 1, 1) + dt.timedelta(days=int(doy) - 1)).strftime("%b %d") if doy else "—"

    def _fmt(value, digits=2, suffix=""):
        return "—" if value is None else f"{value:.{digits}f}{suffix}"

    sensor_counts = {s: int((ndvi["sensor"] == s).sum()) for s in sensors}
    info = {
        "title": f"{field_id} · {year}",
        "year": year,
        "field_farm": f"{field_id} / {farm_slug}",
        "county_state": f"{county}, {state}",
        "area": area_text,
        "crop": crop if crop != "Unknown" else "Unknown (outside CDL window)",
        "crop_source": cdl_used.name if cdl_used else "n/a",
        "scenes": f"{len(ndvi)} ({sensor_counts.get('sentinel', 0)}/{sensor_counts.get('landsat', 0)})",
        "ndvi_source": f"satellite/*/{year}/*_ndvi.tif",
        "peak": f"{_fmt(metrics.get('peak_ndvi'))} ({_doy_date(metrics.get('peak_doy'))})",
        "sos": _doy_date(metrics.get("sos_doy")),
        "eos": _doy_date(metrics.get("eos_doy")),
        "length": _fmt(metrics.get("season_length_days"), 0, " days"),
        "amplitude": _fmt(metrics.get("amplitude")),
        "integrated": _fmt(metrics.get("integrated_ndvi"), 1, " NDVI·d"),
        "season_precip": f"{weather_summary['season_precip_mm']:,.0f} mm",
        "season_gdd": f"{weather_summary['season_gdd']:,.0f} °C·d",
    }

    # ---- aligned axis & notable events ----
    aligned = _build_aligned(weather, ndvi)
    events = _detect_events(weather, ndvi)

    # ---- outputs ----
    _build_dashboard(ndvi, weather, gdd_lookup, metrics, info,
                     weather_summary, events, year, out_dir, args.dpi)

    aligned_out = aligned.copy()
    aligned_out["date"] = aligned_out["date"].dt.strftime("%Y-%m-%d")
    aligned_out.to_csv(out_dir / "field_season_aligned.csv", index=False)

    ndvi_out = ndvi.copy()
    ndvi_out["date"] = ndvi_out["date"].dt.strftime("%Y-%m-%d")
    ndvi_out = ndvi_out[["grower", "farm", "field_id", "year", "date", "doy", "sensor", "ndvi"]]
    ndvi_out.to_csv(out_dir / "field_season_ndvi.csv", index=False)

    weather_out = weather.copy()
    weather_out["date"] = weather_out["date"].dt.strftime("%Y-%m-%d")
    weather_out[["field_id", "date", "T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR",
                 "gdd", "gdd_cum", "precip_cum"]].to_csv(
        out_dir / "field_season_weather.csv", index=False)

    metrics_out = {
        "grower": args.grower,
        "farm": farm_slug,
        "field_id": field_id,
        "year": year,
        "crop": crop,
        "crop_source": {
            "path": _rel(cdl_used) if cdl_used else None,
            "sha256": _sha256(cdl_used) if cdl_used else None,
            "primary_table": _rel(cdl_join),
            "fallback_summary": _rel(cdl_summary),
        },
        "county": county,
        "state": state,
        "area_ha": area_ha,
        "scene_counts": sensor_counts,
        "ndvi_scenes": scene_inventory,
        "phenology": metrics,
        "events": events,
        "event_thresholds": {
            "heavy_rain_mm": RAIN_HEAVY_MM,
            "hot_day_c": HOT_DAY_C,
            "inseason_hot_c": INSEASON_HOT_C,
            "cool_min_c": COOL_MIN_C,
            "ndvi_dip_drop": NDVI_DIP_DROP,
            "ndvi_rise": NDVI_RISE,
            "ndvi_rise_max_gap_d": NDVI_RISE_MAX_GAP_D,
        },
        "weather": weather_summary,
        "weather_source": _rel(weather_path),
        "weather_columns": list(weather.columns),
        "gdd_base_c": GDD_BASE_C,
        "season_window_doy": [SEASON_START_DOY, SEASON_END_DOY],
    }
    (out_dir / "field_season_metrics.json").write_text(
        json.dumps(metrics_out, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    manifest = {
        "action": "field_season_dashboard",
        "params": {
            "grower": args.grower,
            "farm": farm_slug,
            "field_id": field_id,
            "year": year,
            "sensors": sensors,
            "dpi": args.dpi,
            "gdd_base_c": GDD_BASE_C,
            "greenup_fraction": GREENUP_FRACTION,
            "season_window_doy": [SEASON_START_DOY, SEASON_END_DOY],
        },
        "inputs": [
            {"kind": "boundary", "path": _rel(boundary), "sha256": _sha256(boundary)},
            {"kind": "weather", "path": _rel(weather_path), "sha256": _sha256(weather_path),
             "days": int(len(weather)), "columns": list(weather.columns)},
            {"kind": "cdl_crop", "path": _rel(cdl_used) if cdl_used else None,
             "sha256": _sha256(cdl_used) if cdl_used else None,
             "crop_name": crop, "year": year,
             "primary_table": _rel(cdl_join), "fallback_summary": _rel(cdl_summary)},
            {"kind": "ndvi_scenes", "count": len(scene_inventory), "scenes": scene_inventory},
        ],
        "artifacts": [{**a, "path": str(out_dir / a["file"])} for a in ARTIFACTS],
        "info": info,
        "metrics": metrics_out,
        "events": events,
        "event_thresholds": metrics_out["event_thresholds"],
        "caveats": CAVEATS,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    missing = [a["file"] for a in ARTIFACTS if not (out_dir / a["file"]).exists()]
    if missing:
        raise SystemExit("artifact check failed; missing: " + ", ".join(missing))

    print(json.dumps({
        "action": "field_season_dashboard",
        "output_dir": str(out_dir),
        "field": field_id,
        "farm": farm_slug,
        "year": year,
        "crop": crop,
        "scenes": len(ndvi),
        "peak_ndvi": metrics.get("peak_ndvi"),
        "events": {k: len(v) for k, v in events.items()},
        "artifacts": len(ARTIFACTS),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
