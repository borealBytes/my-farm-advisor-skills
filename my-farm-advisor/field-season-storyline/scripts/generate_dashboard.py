#!/usr/bin/env python3
"""Generate one aligned field-season weather/NDVI storyline dashboard."""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import rasterio
import rasterio.mask

from my_farm_advisor_metrics import cumulative_gdd_after_frost, last_spring_frost, max_rolling_window


def args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--data-root", default=None, help="DATA_PIPELINE_DATA_ROOT parent")
    p.add_argument("--grower", required=True)
    p.add_argument("--farm", required=True)
    p.add_argument("--field", required=True)
    p.add_argument("--year", type=int, help="One crop-year; omit to process all CDL-backed years for this field")
    p.add_argument("--output", type=Path, required=True, help="PNG path; for all years, use a directory")
    p.add_argument("--gdd-base-c", type=float, default=10.0)
    p.add_argument("--minimum-ndvi-observations", type=int, default=6)
    p.add_argument("--maximum-ndvi-gap-days", type=int, default=60)
    p.add_argument("--cold-threshold-c", type=float, default=0.0)
    return p.parse_args()


def parse_float(value: str) -> float:
    try:
        x = float(value)
        return x if math.isfinite(x) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def crop_record(cdl_dir: Path, field: str, year: int) -> dict[str, str]:
    candidates = sorted(cdl_dir.glob(f"*_{year}_cdl.csv"))
    if not candidates:
        raise FileNotFoundError(f"No CDL table matching *_{year}_cdl.csv under {cdl_dir}")
    rows = []
    for path in candidates:
        with path.open(newline="") as handle:
            rows.extend(row for row in csv.DictReader(handle) if row.get("field_id") == field)
    rows = [r for r in rows if r.get("year") == str(year) and r.get("crop_source", "").lower() == "cdl"]
    if not rows:
        raise ValueError(f"CDL has no crop_source=cdl record for field={field}, year={year}")
    rows.sort(key=lambda r: parse_float(r.get("pct", "nan")), reverse=True)
    return rows[0]


def weather_rows(path: Path, year: int) -> dict[date, dict[str, float]]:
    with path.open(newline="") as handle:
        rows = {}
        for row in csv.DictReader(handle):
            d = date.fromisoformat(row["date"])
            if d.year == year:
                rows[d] = {key: parse_float(row.get(key, "")) for key in row}
        return rows


def ndvi_observations(directory: Path, year: int, boundary_path: Path) -> tuple[list[tuple[date, float]], dict[str, int]]:
    boundary = json.loads(boundary_path.read_text())
    geometries = [feature["geometry"] for feature in boundary.get("features", []) if feature.get("geometry")]
    if not geometries:
        raise ValueError(f"No field geometry found in {boundary_path}")
    observations = []
    skipped_empty = 0
    for tif in sorted(directory.glob(f"sentinel_{year}*/sentinel_*_ndvi.tif")):
        match = re.search(r"sentinel_(\d{8})", tif.name)
        if not match:
            continue
        d = date.fromisoformat(match.group(1))
        with rasterio.open(tif) as src:
            values, _ = rasterio.mask.mask(src, geometries, crop=False, filled=False)
            band = values[0].astype("float64")
            value = float(band.mean()) if band.count() else float("nan")
        if math.isfinite(value):
            observations.append((d, value))
        else:
            skipped_empty += 1
    observations.sort(key=lambda item: item[0])
    gaps = [(b[0] - a[0]).days for a, b in zip(observations, observations[1:])]
    if not observations:
        raise ValueError(f"No valid field-masked Sentinel NDVI observations under {directory}")
    return observations, {"count": len(observations), "empty_rasters": skipped_empty, "max_gap_days": max(gaps, default=0), "gap_count_over_30_days": sum(g > 30 for g in gaps)}


def longest_dry_spell(rows: dict[date, dict[str, float]]) -> tuple[date | None, date | None, int]:
    ordered = sorted(rows)
    best_start = best_end = None
    best_length = 0
    run_start = previous = None
    run_length = 0
    for d in ordered + [None]:
        amount = rows[d].get("PRECTOTCORR", float("nan")) if d is not None else float("nan")
        dry = d is not None and math.isfinite(amount) and amount < 1.0
        contiguous = d is not None and previous is not None and (d - previous).days == 1
        if dry and (run_start is None or contiguous):
            if run_start is None:
                run_start = d
            run_length += 1
        else:
            if run_length > best_length:
                best_start, best_end, best_length = run_start, previous, run_length
            run_start = d if dry else None
            run_length = 1 if dry else 0
        previous = d
    return best_start, best_end, best_length


def main() -> None:
    cfg = args()
    root = Path(cfg.data_root or __import__("os").environ.get("DATA_PIPELINE_DATA_ROOT", ""))
    if not root.is_absolute():
        raise ValueError("Set DATA_PIPELINE_DATA_ROOT to an absolute runtime parent")
    base = root / "data-pipeline" / "growers" / cfg.grower / "farms" / cfg.farm
    field_base = base / "fields" / cfg.field
    if cfg.year is None:
        cdl_dir = base / "derived" / "tables"
        cdl_years = {int(m.group(1)) for path in cdl_dir.glob("*_cdl.csv") if (m := re.search(r"_(\d{4})_cdl\.csv$", path.name))}
        sentinel_root = field_base / "satellite" / "sentinel"
        sentinel_years = {int(p.name) for p in sentinel_root.iterdir() if p.is_dir() and p.name.isdigit()} if sentinel_root.exists() else set()
        weather_years = {date.fromisoformat(row["date"]).year for row in csv.DictReader((field_base / "weather" / "daily_weather.csv").open(newline=""))}
        available = sorted(cdl_years & sentinel_years & weather_years)
        available = [year for year in available if any(r.get("field_id") == cfg.field for path in cdl_dir.glob(f"*_{year}_cdl.csv") for r in csv.DictReader(path.open(newline="")))]
        if not available:
            raise FileNotFoundError("No field-years have CDL, Sentinel, and weather inputs in common")
        output_dir = cfg.output.expanduser().resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        for year in available:
            run_dashboard(cfg, root, year, output_dir / f"field-season-storyline-{cfg.field}-{year}.png")
        return
    run_dashboard(cfg, root, cfg.year, cfg.output.expanduser().resolve())


def run_dashboard(cfg: argparse.Namespace, root: Path, year: int, output_path: Path) -> None:
    cfg.year = year
    cfg.output = output_path
    base = root / "data-pipeline" / "growers" / cfg.grower / "farms" / cfg.farm
    field_base = base / "fields" / cfg.field
    cdl = crop_record(base / "derived" / "tables", cfg.field, cfg.year)
    weather = weather_rows(field_base / "weather" / "daily_weather.csv", cfg.year)
    observations, ndvi_quality = ndvi_observations(field_base / "satellite" / "sentinel" / str(cfg.year), cfg.year, field_base / "boundary" / "field_boundary.geojson")
    start, end = observations[0][0], observations[-1][0]
    calendar = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    missing_weather_dates = [d for d in calendar if d not in weather]
    if len(observations) < cfg.minimum_ndvi_observations:
        raise ValueError(f"Sparse Sentinel series: {len(observations)} observations; minimum is {cfg.minimum_ndvi_observations}")
    if ndvi_quality["max_gap_days"] > cfg.maximum_ndvi_gap_days:
        raise ValueError(f"Sparse Sentinel series: max gap {ndvi_quality['max_gap_days']} days exceeds {cfg.maximum_ndvi_gap_days}")
    if not weather:
        raise ValueError(f"No weather rows for field={cfg.field}, year={cfg.year}")
    season = {d: weather.get(d, {}) for d in calendar}
    ordered = calendar
    missing_metric_days = {key: sum(not math.isfinite(season[d].get(key, float("nan"))) for d in ordered) for key in ("PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN")}
    missing_weather_count = len(missing_weather_dates)
    observed_weather_days = len(calendar) - missing_weather_count
    if observed_weather_days / len(calendar) < 0.9:
        raise ValueError(f"Insufficient weather coverage: {observed_weather_days}/{len(calendar)} days")
    if any(count / len(calendar) > 0.1 for count in missing_metric_days.values()):
        raise ValueError(f"Too many missing required weather values in the season: {missing_metric_days}")

    precip = np.array([season[d].get("PRECTOTCORR", np.nan) for d in ordered])
    tmean = np.array([season[d].get("T2M", np.nan) for d in ordered])
    tmax = np.array([season[d].get("T2M_MAX", np.nan) for d in ordered])
    tmin = np.array([season[d].get("T2M_MIN", np.nan) for d in ordered])
    daily_gdd = np.maximum(((tmax + tmin) / 2.0) - cfg.gdd_base_c, 0.0)
    daily_gdd[~np.isfinite(daily_gdd)] = np.nan
    frost_date = last_spring_frost(ordered, tmin, threshold_c=cfg.cold_threshold_c)
    cumulative_gdd = cumulative_gdd_after_frost(ordered, tmax, tmin, frost_date, base_c=cfg.gdd_base_c)
    season_precip_cumulative = np.nancumsum(np.where(np.isfinite(precip), precip, 0.0))
    max_7d_gdd, max_7d_start, max_7d_end = max_rolling_window(ordered, daily_gdd, window_days=7)
    dry_start, dry_end, dry_days = longest_dry_spell(season)
    valid_precip = np.flatnonzero(np.isfinite(precip)); valid_tmax = np.flatnonzero(np.isfinite(tmax)); valid_tmin = np.flatnonzero(np.isfinite(tmin))
    if not len(valid_precip) or not len(valid_tmax) or not len(valid_tmin):
        raise ValueError("Missing precipitation or temperature values prevent event detection")
    pidx = int(valid_precip[np.argmax(precip[valid_precip])]); hotidx = int(valid_tmax[np.argmax(tmax[valid_tmax])]); coldidx = int(valid_tmin[np.argmin(tmin[valid_tmin])])
    heat_days = int(np.sum(np.isfinite(tmax) & (tmax >= 30.0)))
    cold_days = int(np.sum(np.isfinite(tmin) & (tmin <= cfg.cold_threshold_c)))
    ndvi_dates = [d for d, _ in observations]; ndvi_values = np.asarray([v for _, v in observations], dtype=float)
    peak_idx = int(np.argmax(ndvi_values))
    ndvi_changes = np.diff(ndvi_values)
    rise_idx = int(np.argmax(ndvi_changes)) if len(ndvi_changes) else 0
    dip_idx = int(np.argmin(ndvi_changes)) if len(ndvi_changes) else 0

    out = cfg.output.expanduser().resolve(); out.parent.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(4, 1, figsize=(15, 13), sharex=True, gridspec_kw={"height_ratios": [1.2, 1.25, 1.1, 1.05]})
    dates = [datetime.combine(d, time()) for d in ordered]
    ndates = [datetime.combine(d, time()) for d in ndvi_dates]
    axes[0].plot(ndates, ndvi_values, "o-", color="#168aad", label="Sentinel field-mean NDVI")
    axes[0].axvline(ndates[peak_idx], color="#168aad", ls="--", alpha=.5)
    axes[0].text(.99, .98, f"Peak NDVI {ndvi_values[peak_idx]:.2f} · {ndvi_dates[peak_idx]:%b %d}", transform=axes[0].transAxes, ha="right", va="top", fontsize=8, color="#145a72")
    if len(ndvi_changes):
        axes[0].annotate(f"Fastest rise +{ndvi_changes[rise_idx]:.2f}", (ndates[rise_idx + 1], ndvi_values[rise_idx + 1]), xytext=(8, -24), textcoords="offset points", fontsize=8, color="#168aad")
        axes[0].annotate(f"Largest dip {ndvi_changes[dip_idx]:.2f}", (ndates[dip_idx + 1], ndvi_values[dip_idx + 1]), xytext=(8, 12), textcoords="offset points", fontsize=8, color="#b23a48")
    axes[0].text(.01, .04, f"{len(observations)} valid scenes; max gap {ndvi_quality['max_gap_days']} days", transform=axes[0].transAxes, ha="left", fontsize=8, color="#4b5563")
    axes[0].set_ylabel("NDVI"); axes[0].set_title(f"{cfg.field} | {cfg.year} {cdl['crop_name']} — Field-season storyline", loc="left", weight="bold")
    axes[1].bar(dates, np.nan_to_num(precip, nan=0.0), width=1.0, color="#4c9f70", label="Daily precipitation")
    ax_cum_precip = axes[1].twinx()
    ax_cum_precip.plot(dates, season_precip_cumulative, color="#495057", lw=1.2, label="Cumulative season total")
    axes[1].set_ylabel("Precipitation (mm)"); ax_cum_precip.set_ylabel("Cumulative (mm)")
    if dry_days and dry_start and dry_end:
        axes[1].axvspan(datetime.combine(dry_start, time()), datetime.combine(dry_end, time()), color="#f4a261", alpha=.18, label=f"Dry spell (<1 mm/day), {dry_days} days")
    axes[1].text(.99, .98, f"Wettest day: {precip[pidx]:.1f} mm · {ordered[pidx]:%b %d}", transform=axes[1].transAxes, ha="right", va="top", fontsize=8, color="#145a72")
    h1, l1 = axes[1].get_legend_handles_labels(); h2, l2 = ax_cum_precip.get_legend_handles_labels()
    axes[1].legend(h1 + h2, l1 + l2, loc="upper left", ncol=2, fontsize=8)
    axes[2].plot(dates, tmean, color="#e76f51", label="Mean")
    axes[2].fill_between(dates, tmin, tmax, color="#f4a261", alpha=.35, label="Min–max")
    axes[2].axhline(30, color="#c1121f", ls=":", alpha=.7, label="30°C heat marker")
    axes[2].text(.99, .98, f"Max {tmax[hotidx]:.1f}°C · Min {tmin[coldidx]:.1f}°C", transform=axes[2].transAxes, ha="right", va="top", fontsize=8, color="#315a9b")
    axes[2].text(.99, .04, f"Heat days ≥30°C: {heat_days} | Min ≤{cfg.cold_threshold_c:g}°C: {cold_days}", transform=axes[2].transAxes, ha="right", fontsize=8, color="#8d2738")
    if frost_date:
        axes[2].axvline(datetime.combine(frost_date, time()), color="#24b8c5", ls="--", alpha=.7, label="Last spring Tmin ≤ threshold")
    axes[2].set_ylabel("Temperature (°C)"); axes[2].legend(loc="upper left", ncol=2, fontsize=8)
    axes[3].plot(dates, cumulative_gdd, color="#6a4c93", lw=2)
    axes[3].text(.99, .98, f"Final GDD: {cumulative_gdd[-1]:.0f}", transform=axes[3].transAxes, ha="right", va="top", fontsize=8, color="#6a4c93")
    if frost_date:
        frost_x = datetime.combine(frost_date, time())
        axes[3].axvline(frost_x, color="#24b8c5", ls="--", alpha=.8, label="Last spring frost (Tmin threshold)")
        axes[2].axvline(frost_x, color="#24b8c5", ls="--", alpha=.7)
    axes[3].set_ylabel("Cum. GDD"); axes[3].set_xlabel("Shared growing-season timeline")
    if np.isfinite(max_7d_gdd) and max_7d_start and max_7d_end:
        axes[3].text(.01, .04, f"Fastest 7-day GDD: {max_7d_gdd:.0f} · {max_7d_start:%b %d}–{max_7d_end:%b %d}", transform=axes[3].transAxes, ha="left", fontsize=8, color="#6a4c93")
    axes[3].legend(loc="upper left", fontsize=8)
    for ax in axes:
        ax.grid(axis="y", alpha=.25); ax.set_xlim(dates[0], dates[-1])
    if missing_weather_dates:
        missing_x = [datetime.combine(d, time()) for d in missing_weather_dates]
        axes[1].scatter(missing_x, [0.0] * len(missing_x), marker="x", color="#c1121f", s=12, label="Missing weather day", zorder=4)
        axes[1].legend(loc="upper left", fontsize=8)
    if np.isfinite(precip[pidx]):
        axes[1].text(.99, .98, f"Wettest day: {precip[pidx]:.1f} mm · {ordered[pidx]:%b %d}", transform=axes[1].transAxes, ha="right", va="top", fontsize=8, color="#145a72")
    if missing_weather_dates:
        missing_x = [datetime.combine(d, time()) for d in missing_weather_dates]
        axes[1].scatter(missing_x, [0.0] * len(missing_x), marker="x", color="#c1121f", s=12, label="Missing weather day", zorder=4)
        axes[1].legend(loc="upper left", fontsize=8)
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator()); axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    summary_lines = [f"CDL: {cdl['crop_name']} ({cdl['pct']}%); NDVI peak {ndvi_values[peak_idx]:.2f} on {ndvi_dates[peak_idx]:%b %d}; {len(observations)} valid scenes (max gap {ndvi_quality['max_gap_days']} days)."]
    if frost_date:
        summary_lines.append(f"Last spring minimum-temperature crossing of {cfg.cold_threshold_c:g}°C: {frost_date:%b %d}; cumulative GDD starts the following day (base {cfg.gdd_base_c:g}°C).")
    if dry_days and dry_start:
        summary_lines.append(f"Longest dry interval (<1 mm/day): {dry_days} days, {dry_start:%b %d}–{dry_end:%b %d}.")
    if np.isfinite(max_7d_gdd) and max_7d_start:
        summary_lines.append(f"Fastest 7-day GDD accumulation: {max_7d_gdd:.0f} from {max_7d_start:%b %d} to {max_7d_end:%b %d}.")
    summary_lines.append(f"Weather coverage: {100 * (1 - len(missing_weather_dates) / len(calendar)):.0f}%; daily values with gaps are reported, not imputed.")
    fig.suptitle(f"Field-season weather and NDVI storyline — {cfg.grower} / {cfg.field} / {cfg.year} {cdl['crop_name']}", x=.02, ha="left", y=.995, fontsize=15, weight="bold")
    fig.text(.02, .958, "\n".join(summary_lines), ha="left", va="top", fontsize=9, color="#234b32", bbox={"boxstyle": "round,pad=.5", "facecolor": "#f1f8f2", "edgecolor": "#6a9c74"})
    footer = f"CDL: {cdl['crop_name']} ({cdl['pct']}%); Sentinel {start}–{end}; daily temperature and precipitation; GDD after frost threshold."
    if missing_weather_dates or any(missing_metric_days.values()):
        footer += f" Missing weather dates: {len(missing_weather_dates)}; missing metric values: {sum(missing_metric_days.values())}."
    fig.tight_layout(rect=(0, .025, 1, .91)); fig.savefig(out, dpi=160, bbox_inches="tight"); plt.close(fig)
    metrics = {"field": cfg.field, "year": cfg.year, "crop": cdl, "sentinel_window": [start.isoformat(), end.isoformat()], "sentinel_observations": len(observations), "sentinel_quality": ndvi_quality, "weather_days": sum(d in weather for d in calendar), "calendar_days": len(calendar), "missing_weather_dates": [d.isoformat() for d in missing_weather_dates], "missing_required_weather_values": missing_metric_days, "weather_coverage_fraction": round(1 - len(missing_weather_dates) / len(calendar), 4), "precip_total_mm": round(float(np.nansum(precip)), 2), "temperature_max_c": round(float(np.nanmax(tmax)), 2), "temperature_max_date": ordered[hotidx].isoformat(), "temperature_min_c": round(float(np.nanmin(tmin)), 2), "temperature_min_date": ordered[coldidx].isoformat(), "heat_days_ge_30c": heat_days, "cold_days_le_threshold": cold_days, "cold_threshold_c": cfg.cold_threshold_c, "frost_date": frost_date.isoformat() if frost_date else None, "gdd_start_rule": "day after last spring Tmin <= cold threshold within season", "cumulative_gdd": round(float(cumulative_gdd[-1]), 2), "gdd_base_c": cfg.gdd_base_c, "fastest_7d_gdd": {"sum": round(float(max_7d_gdd), 2), "start": max_7d_start.isoformat(), "end": max_7d_end.isoformat()} if np.isfinite(max_7d_gdd) else None, "ndvi_peak": round(float(ndvi_values[peak_idx]), 4), "ndvi_peak_date": ndvi_dates[peak_idx].isoformat(), "ndvi_fastest_rise": {"from": ndvi_dates[rise_idx].isoformat(), "to": ndvi_dates[rise_idx + 1].isoformat(), "change": round(float(ndvi_changes[rise_idx]), 4)} if len(ndvi_changes) else None, "ndvi_largest_dip": {"from": ndvi_dates[dip_idx].isoformat(), "to": ndvi_dates[dip_idx + 1].isoformat(), "change": round(float(ndvi_changes[dip_idx]), 4)} if len(ndvi_changes) else None, "wettest_day": {"date": ordered[pidx].isoformat(), "mm": round(float(precip[pidx]), 2)}, "longest_dry_spell": {"start": dry_start.isoformat() if dry_start else None, "end": dry_end.isoformat() if dry_end else None, "days": dry_days}}
    out.with_suffix(".json").write_text(json.dumps(metrics, indent=2) + "\n")
    print(json.dumps({"dashboard": str(out), "metrics": str(out.with_suffix('.json')), "crop": cdl["crop_name"], "window": [start.isoformat(), end.isoformat()]}, indent=2))


if __name__ == "__main__":
    main()
