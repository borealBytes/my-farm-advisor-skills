#!/usr/bin/env python3
"""NDVI phenology EDA across growers.

A reproducible, field-level exploration of the satellite NDVI the pipeline has
already downloaded. For every field it reads the per-scene NDVI rasters, builds
a seasonal greenness series, derives simple phenology metrics (season start,
peak, season end, season length, amplitude, integrated NDVI), and compares those
across corn and soybean years, across fields within a grower, and across
growers.

Inputs (read from the canonical runtime tree, never downloaded here):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/
  boundary/field_boundaries.geojson
  fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif
  fields/<field>/derived/tables/ndvi_year_crop_join.csv
  fields/<field>/derived/summaries/ndvi_yearly_summary.json

Outputs (one run under the EDA tree):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/
  fig_ndvi_seasonal_curves.png        mean seasonal curve by grower, colored by crop
  fig_ndvi_peak_by_grower.png         peak NDVI distribution by grower
  fig_ndvi_corn_vs_soybean.png        corn vs soybean peak and integrated NDVI
  fig_ndvi_sos_by_crop.png            season start (day of year) by crop
  fig_ndvi_eos_by_crop.png            season end (day of year) by crop
  fig_ndvi_season_length.png          season length by grower / crop
  fig_ndvi_integrated.png             integrated NDVI (greenness area) by grower / crop
  fig_ndvi_field_small_multiples.png  per-field seasonal curves
  fig_ndvi_sensor_agreement.png       Sentinel-2 vs Landsat same-date NDVI scatter
  fig_ndvi_field_year_heatmap.png     field x year peak-NDVI heatmap
  seasonal_series.csv                 field x year x date NDVI observations
  field_phenology_metrics.csv         per field-year phenology metrics
  analysis_crop_comparison.csv        corn-vs-soybean test results
  manifest.json                       params, hashed inputs, artifacts, stats

There is no HTML, dashboard, or report here by design; a report is assembled
separately from these outputs.

Usage:
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
  python generate_ndvi_phenology_eda.py --growers il-grower ia-grower \
      --run-name assignment-3
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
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
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from scipy import stats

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
)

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

ARTIFACTS: list[dict[str, str]] = [
    {"file": "fig_ndvi_seasonal_curves.png", "category": "phenology", "axis": "within a field over time; across fields; across growers"},
    {"file": "fig_ndvi_peak_by_grower.png", "category": "phenology", "axis": "across fields within a grower; across growers"},
    {"file": "fig_ndvi_corn_vs_soybean.png", "category": "phenology", "axis": "within a field over time (crop rotation); across growers"},
    {"file": "fig_ndvi_sos_by_crop.png", "category": "phenology", "axis": "across fields; across growers"},
    {"file": "fig_ndvi_eos_by_crop.png", "category": "phenology", "axis": "across fields; across growers"},
    {"file": "fig_ndvi_season_length.png", "category": "phenology", "axis": "across fields; across growers"},
    {"file": "fig_ndvi_integrated.png", "category": "phenology", "axis": "across fields; across growers"},
    {"file": "fig_ndvi_field_small_multiples.png", "category": "phenology", "axis": "within a field over time"},
    {"file": "fig_ndvi_sensor_agreement.png", "category": "quality", "axis": "sensor cross-check"},
    {"file": "fig_ndvi_field_year_heatmap.png", "category": "phenology", "axis": "within a field over time; across fields"},
]

CAVEATS = [
    "NDVI is a greenness index, not a biophysical crop variable; it saturates over dense canopies.",
    "Scenes are sparse (roughly monthly) and cloud-screened by the pipeline, so season-start/end dates carry multi-day to weekly uncertainty.",
    "Crop labels for 2024-2025 fall outside the CDL window and are reported as Unknown; crop comparisons use labeled years only.",
    "Sentinel-2 and Landsat have different native resolutions and revisit cycles; agreement is expected but not exact.",
    "Only fields with downloaded NDVI scenes are included. In the current runtime that is il-1/2/3 and ia-1/2/3; the ne-grower farm and every field added after the initial pipeline run have no scenes and are excluded.",
]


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


def _crop_color(name: str) -> str:
    return CROP_COLORS.get(name, CROP_COLORS["Other"])


def _day_of_year(values: pd.Series) -> pd.Series:
    accessor = pd.to_datetime(values).dt
    return accessor.day_of_year if hasattr(accessor, "day_of_year") else accessor.dayofyear


# --------------------------------------------------------------------------- #
# discovery
# --------------------------------------------------------------------------- #


@dataclass
class FarmSpec:
    grower_slug: str
    farm_slug: str
    boundary: Path


def _discover_farms(growers: list[str] | None) -> tuple[list[FarmSpec], list[str]]:
    warnings: list[str] = []
    if growers:
        candidates = [GROWERS_ROOT / slug for slug in growers]
    else:
        candidates = sorted(path for path in GROWERS_ROOT.iterdir() if path.is_dir())

    specs: list[FarmSpec] = []
    for grower_dir in candidates:
        if not grower_dir.is_dir():
            warnings.append(f"grower not found: {grower_dir.name}")
            continue
        farms_root = grower_dir / "farms"
        if not farms_root.is_dir():
            continue
        for farm_dir in sorted(path for path in farms_root.iterdir() if path.is_dir()):
            boundary = farm_boundary_path(grower_dir.name, farm_dir.name)
            if not boundary.exists():
                warnings.append(f"no boundary for {grower_dir.name}/{farm_dir.name}")
                continue
            specs.append(FarmSpec(grower_dir.name, farm_dir.name, boundary))
    return specs, warnings


def _field_crop_map(
    grower: str, farm: str, field_id: str, summary_dir: Path, table_dir: Path
) -> dict[int, str]:
    """Map year -> CDL crop name for a field, from the pipeline's NDVI join."""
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


def _scene_dates(satellite_dir: Path, sensor: str, year: int) -> list[tuple[dt.date, Path]]:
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


def _read_ndvi_mean(tif: Path) -> float | None:
    with rasterio.open(tif) as ds:
        array = ds.read(1, masked=True)
        if array.count() == 0:
            return None
        return float(np.ma.mean(array))


# --------------------------------------------------------------------------- #
# phenology metrics
# --------------------------------------------------------------------------- #


def _phenology(dates: list[dt.date], values: list[float]) -> dict | None:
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
    season_length = (
        (eos_date - sos_date).days if sos_date and eos_date else None
    )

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


# --------------------------------------------------------------------------- #
# figures
# --------------------------------------------------------------------------- #


def _mean_curve_by_crop(series: pd.DataFrame) -> pd.DataFrame:
    known = series[series["crop"].isin(["Corn", "Soybeans"])].copy()
    if known.empty:
        return known
    known["doy"] = _day_of_year(known["date"])
    # Bin day-of-year so sparse per-year scenes average into a readable curve,
    # then average sensors per (field, year, bin), then across fields.
    known["doy_bin"] = (known["doy"] // 10) * 10 + 5
    per_field = (
        known.groupby(["grower", "field_id", "year", "crop", "doy_bin"], as_index=False)[
            "ndvi"
        ].mean()
    )
    return per_field.rename(columns={"doy_bin": "doy"})


def fig_seasonal_curves(series: pd.DataFrame, out: Path, dpi: int) -> str:
    per_field = _mean_curve_by_crop(series)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), sharey=True)
    for ax, crop in zip(axes, ["Corn", "Soybeans"]):
        subset = per_field[per_field["crop"] == crop] if not per_field.empty else per_field
        if subset.empty:
            ax.set_title(f"{crop}: no labeled years")
            ax.axis("off")
            continue
        grouped = subset.groupby("doy")["ndvi"]
        mid = grouped.mean()
        lo = grouped.quantile(0.25)
        hi = grouped.quantile(0.75)
        ax.fill_between(mid.index, lo, hi, color=_crop_color(crop), alpha=0.25)
        ax.plot(mid.index, mid.values, color=_crop_color(crop), lw=2)
        ax.set_title(f"{crop} ({subset['field_id'].nunique()} fields, "
                     f"{subset['year'].nunique()} years)")
        ax.set_xlabel("Day of year")
        ax.set_xlim(90, 320)
    axes[0].set_ylabel("Mean NDVI (IQR band)")
    fig.suptitle("Seasonal NDVI by crop — IL + IA growers", y=1.02)
    return _save(fig, out / "fig_ndvi_seasonal_curves.png", dpi)


def _strip_box(ax, groups: list[tuple[str, np.ndarray]], colors: list[str], ylabel: str) -> None:
    data = [values for _, values in groups if len(values)]
    if not data:
        ax.axis("off")
        return
    positions = range(1, len(data) + 1)
    bp = ax.boxplot(data, positions=list(positions), widths=0.5, patch_artist=True,
                    showfliers=False, medianprops={"color": "#333"})
    for patch, color in zip(bp["boxes"], [c for (_, v), c in zip(groups, colors) if len(v)]):
        patch.set_facecolor(color)
        patch.set_alpha(0.55)
    rng = np.random.default_rng(0)
    for pos, (_, values), color in zip(positions, [g for g in groups if len(g[1])],
                                       [c for (_, v), c in zip(groups, colors) if len(v)]):
        jitter = rng.uniform(-0.12, 0.12, size=len(values))
        ax.scatter(pos + jitter, values, s=18, color=color, edgecolor="white", linewidth=0.4, zorder=3)
    ax.set_xticks(list(positions))
    ax.set_xticklabels([name for name, values in groups if len(values)])
    ax.set_ylabel(ylabel)


def fig_peak_by_grower(metrics: pd.DataFrame, growers: list[dict], out: Path, dpi: int) -> str:
    fig, ax = plt.subplots(figsize=(7, 4.6))
    groups = [
        (g["label"], metrics.loc[metrics["grower"] == g["slug"], "peak_ndvi"].to_numpy())
        for g in growers
    ]
    _strip_box(ax, groups, [g["color"] for g in growers], "Peak NDVI")
    ax.set_title("Peak NDVI by grower")
    return _save(fig, out / "fig_ndvi_peak_by_grower.png", dpi)


def fig_corn_vs_soybean(metrics: pd.DataFrame, out: Path, dpi: int) -> str:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    labeled = metrics[metrics["crop"].isin(["Corn", "Soybeans"])]
    corn = labeled[labeled["crop"] == "Corn"]
    soy = labeled[labeled["crop"] == "Soybeans"]
    _strip_box(axes[0],
               [("Corn", corn["peak_ndvi"].dropna().to_numpy()),
                ("Soybeans", soy["peak_ndvi"].dropna().to_numpy())],
               [_crop_color("Corn"), _crop_color("Soybeans")], "Peak NDVI")
    axes[0].set_title("Peak NDVI")
    _strip_box(axes[1],
               [("Corn", corn["integrated_ndvi"].dropna().to_numpy()),
                ("Soybeans", soy["integrated_ndvi"].dropna().to_numpy())],
               [_crop_color("Corn"), _crop_color("Soybeans")], "Integrated NDVI (NDVI·days)")
    axes[1].set_title("Integrated NDVI")
    fig.suptitle("Corn vs soybean years", y=1.02)
    return _save(fig, out / "fig_ndvi_corn_vs_soybean.png", dpi)


def _fig_by_crop(metrics: pd.DataFrame, column: str, ylabel: str, title: str,
                 filename: str, out: Path, dpi: int) -> str:
    fig, axes = plt.subplots(1, len(_GROWERS_FOR_FIG), figsize=(4.6 * len(_GROWERS_FOR_FIG), 4.4),
                             sharey=True)
    if len(_GROWERS_FOR_FIG) == 1:
        axes = [axes]
    for ax, grower in zip(axes, _GROWERS_FOR_FIG):
        sub = metrics[metrics["grower"] == grower["slug"]]
        groups = [
            (crop, sub.loc[sub["crop"] == crop, column].dropna().to_numpy())
            for crop in ("Corn", "Soybeans")
        ]
        _strip_box(ax, groups, [_crop_color("Corn"), _crop_color("Soybeans")], ylabel)
        ax.set_title(grower["label"])
    fig.suptitle(title, y=1.02)
    return _save(fig, out / filename, dpi)


def fig_field_small_multiples(series: pd.DataFrame, out: Path, dpi: int) -> str:
    fields = sorted(series["field_id"].unique())
    ncols = 5
    nrows = int(np.ceil(len(fields) / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(ncols * 2.6, nrows * 2.2), sharey=True)
    axes = np.atleast_2d(axes)
    for ax, field_id in zip(axes.ravel(), fields):
        sub = series[series["field_id"] == field_id].copy()
        sub["doy"] = _day_of_year(sub["date"])
        for sensor, color in SENSOR_COLORS.items():
            s = sub[sub["sensor"] == sensor]
            if s.empty:
                continue
            ax.scatter(s["doy"], s["ndvi"], s=10, color=color, label=SENSOR_LABELS[sensor])
        known = sub.loc[sub["crop"].isin(["Corn", "Soybeans"]), "crop"].value_counts()
        label = known.index[0] if not known.empty else "mixed/unknown"
        grower = sub["grower"].iloc[0]
        ax.set_title(f"{field_id}\n{grower} · {label}", fontsize=8)
        ax.set_xlim(90, 320)
        ax.set_xticks([120, 180, 240, 300])
    for ax in axes.ravel()[len(fields):]:
        ax.axis("off")
    axes[0, 0].set_ylabel("NDVI")
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="upper right", ncol=2)
    fig.suptitle("Per-field NDVI scenes", y=1.0)
    fig.tight_layout()
    return _save(fig, out / "fig_ndvi_field_small_multiples.png", dpi)


def fig_sensor_agreement(series: pd.DataFrame, out: Path, dpi: int) -> str:
    pivot = (
        series.pivot_table(index=["field_id", "date"], columns="sensor", values="ndvi", aggfunc="mean")
        .dropna()
        .reset_index()
    )
    fig, ax = plt.subplots(figsize=(5.4, 5.0))
    if {"sentinel", "landsat"} <= set(pivot.columns) and len(pivot) >= 3:
        ax.scatter(pivot["sentinel"], pivot["landsat"], s=16, color="#1F4E79", alpha=0.7,
                   edgecolor="white", linewidth=0.3)
        rho, p = stats.spearmanr(pivot["sentinel"], pivot["landsat"])
        lo = float(min(pivot["sentinel"].min(), pivot["landsat"].min()))
        hi = float(max(pivot["sentinel"].max(), pivot["landsat"].max()))
        ax.plot([lo, hi], [lo, hi], color="#B5484A", lw=1, ls="--", label="1:1")
        ax.set_title(f"Sentinel-2 vs Landsat same-date NDVI\nSpearman ρ={rho:.2f} (p={p:.1e}, n={len(pivot)})")
        ax.set_xlabel("Sentinel-2 mean NDVI")
        ax.set_ylabel("Landsat mean NDVI")
        ax.legend()
    else:
        ax.axis("off")
        ax.set_title("Not enough same-date pairs")
    return _save(fig, out / "fig_ndvi_sensor_agreement.png", dpi)


def fig_field_year_heatmap(metrics: pd.DataFrame, out: Path, dpi: int) -> str:
    pivot = metrics.pivot_table(index="field_id", columns="year", values="peak_ndvi", aggfunc="mean")
    pivot = pivot.sort_index()
    fig, ax = plt.subplots(figsize=(max(5, 0.9 * len(pivot.columns) + 3), 0.32 * len(pivot) + 1.6))
    if pivot.empty:
        ax.axis("off")
    else:
        im = ax.imshow(pivot.values, aspect="auto", cmap="YlGn", vmin=0.3, vmax=0.95)
        ax.set_xticks(range(len(pivot.columns)))
        ax.set_xticklabels([int(c) for c in pivot.columns])
        ax.set_yticks(range(len(pivot.index)))
        ax.set_yticklabels(pivot.index, fontsize=8)
        fig.colorbar(im, ax=ax, label="Peak NDVI", fraction=0.03, pad=0.02)
        ax.set_title("Peak NDVI by field and year")
        ax.grid(False)
    return _save(fig, out / "fig_ndvi_field_year_heatmap.png", dpi)


# grower context for the per-crop figures (set in main)
_GROWERS_FOR_FIG: list[dict] = []


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=None,
                        help="Runtime data root; defaults to $DATA_PIPELINE_DATA_ROOT")
    parser.add_argument("--growers", nargs="*", default=None,
                        help="Grower slugs to include; default is every grower with NDVI scenes")
    parser.add_argument("--years", nargs=2, type=int, metavar=("START", "END"), default=[2021, 2025])
    parser.add_argument("--sensors", nargs="*", default=list(SENSORS), choices=list(SENSORS))
    parser.add_argument("--run-name", default="default", help="Output subdirectory name")
    parser.add_argument("--out-dir", default=None, help="Absolute output directory override")
    parser.add_argument("--dpi", type=int, default=200, help="PNG resolution (default 200)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    global _GROWERS_FOR_FIG
    args = parse_args(argv)
    start_year, end_year = min(args.years), max(args.years)
    sensors = [s for s in args.sensors if s in SENSORS] or list(SENSORS)

    _style()
    np.random.seed(0)

    out_dir = (
        Path(args.out_dir).expanduser().resolve()
        if args.out_dir
        else (DATA_ROOT / "eda" / "ndvi-phenology-eda" / "output" / args.run_name)
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    specs, warnings = _discover_farms(args.growers)
    if not specs:
        for warning in warnings:
            print(f"WARN {warning}", file=sys.stderr)
        raise SystemExit("no farms found under the runtime growers tree")

    obs_rows: list[dict] = []
    metric_rows: list[dict] = []
    inputs: list[dict] = []
    grower_order: list[str] = []
    fields_total: dict[str, int] = {}
    fields_with_scenes: dict[str, int] = {}

    for spec in specs:
        import geopandas as gpd  # local import; rasterio work dominates runtime

        fields = gpd.read_file(spec.boundary)
        if fields.empty:
            warnings.append(f"empty boundary for {spec.grower_slug}/{spec.farm_slug}")
            continue
        if spec.grower_slug not in grower_order:
            grower_order.append(spec.grower_slug)
        fields_total[spec.grower_slug] = fields_total.get(spec.grower_slug, 0) + int(len(fields))
        inputs.append({
            "kind": "boundary",
            "grower_slug": spec.grower_slug,
            "farm_slug": spec.farm_slug,
            "path": _rel(spec.boundary),
            "sha256": _sha256(spec.boundary),
            "rows": int(len(fields)),
        })

        for _, row in fields.sort_values("field_id").iterrows():
            field_id = str(row["field_id"])
            satellite_dir = field_satellite_dir(spec.grower_slug, spec.farm_slug, field_id)
            if not satellite_dir.is_dir():
                continue
            field_has_any = False
            crop_map = _field_crop_map(
                spec.grower_slug, spec.farm_slug, field_id,
                field_summaries_dir(spec.grower_slug, spec.farm_slug, field_id),
                field_tables_dir(spec.grower_slug, spec.farm_slug, field_id),
            )
            for year in range(start_year, end_year + 1):
                crop = crop_map.get(year, "Unknown")
                per_sensor: dict[str, list[tuple[dt.date, float]]] = {}
                for sensor in sensors:
                    values: list[tuple[dt.date, float]] = []
                    for date, tif in _scene_dates(satellite_dir, sensor, year):
                        mean = _read_ndvi_mean(tif)
                        if mean is None or not np.isfinite(mean):
                            continue
                        values.append((date, mean))
                        obs_rows.append({
                            "grower": spec.grower_slug,
                            "farm": spec.farm_slug,
                            "field_id": field_id,
                            "crop": crop,
                            "year": year,
                            "date": date.isoformat(),
                            "sensor": sensor,
                            "ndvi": round(mean, 4),
                        })
                    if values:
                        per_sensor[sensor] = values
                        field_has_any = True

                pooled = sorted(
                    (date, value)
                    for series in per_sensor.values()
                    for date, value in series
                )
                if not pooled:
                    continue
                metrics = _phenology([d for d, _ in pooled], [v for _, v in pooled])
                if metrics is None:
                    continue
                metric_rows.append({
                    "grower": spec.grower_slug,
                    "farm": spec.farm_slug,
                    "field_id": field_id,
                    "crop": crop,
                    "year": year,
                    **metrics,
                })
            if field_has_any:
                fields_with_scenes[spec.grower_slug] = (
                    fields_with_scenes.get(spec.grower_slug, 0) + 1
                )

    if not obs_rows:
        raise SystemExit("no NDVI scenes found for the selected growers/years")

    series = pd.DataFrame(obs_rows)
    metrics = pd.DataFrame(metric_rows)
    if metrics.empty:
        raise SystemExit("no field-year had enough scenes to derive phenology metrics")

    states = (
        metrics.groupby("grower", sort=True)["field_id"].nunique().to_dict()
    )
    growers = [
        {
            "slug": slug,
            "label": slug,
            "color": GROWER_COLORS[index % len(GROWER_COLORS)],
            "fields_with_scenes": int(fields_with_scenes.get(slug, 0)),
            "fields_total": int(fields_total.get(slug, 0)),
            "fields_measured": int(states.get(slug, 0)),
        }
        for index, slug in enumerate(grower_order)
    ]
    _GROWERS_FOR_FIG = growers

    # ---- figures ----
    fig_seasonal_curves(series, out_dir, args.dpi)
    fig_peak_by_grower(metrics, growers, out_dir, args.dpi)
    fig_corn_vs_soybean(metrics, out_dir, args.dpi)
    _fig_by_crop(metrics, "sos_doy", "Season start (day of year)", "Season start by crop",
                 "fig_ndvi_sos_by_crop.png", out_dir, args.dpi)
    _fig_by_crop(metrics, "eos_doy", "Season end (day of year)", "Season end by crop",
                 "fig_ndvi_eos_by_crop.png", out_dir, args.dpi)
    _fig_by_crop(metrics, "season_length_days", "Season length (days)", "Season length by crop",
                 "fig_ndvi_season_length.png", out_dir, args.dpi)
    _fig_by_crop(metrics, "integrated_ndvi", "Integrated NDVI (NDVI·days)", "Integrated NDVI by crop",
                 "fig_ndvi_integrated.png", out_dir, args.dpi)
    fig_field_small_multiples(series, out_dir, args.dpi)
    fig_sensor_agreement(series, out_dir, args.dpi)
    fig_field_year_heatmap(metrics, out_dir, args.dpi)

    # ---- tables ----
    seasonal = series.sort_values(["grower", "field_id", "date"]).reset_index(drop=True)
    seasonal.to_csv(out_dir / "seasonal_series.csv", index=False)

    metrics_sorted = metrics.sort_values(["grower", "field_id", "year"]).reset_index(drop=True)
    metrics_sorted.to_csv(out_dir / "field_phenology_metrics.csv", index=False)

    comparisons: list[dict] = []
    labeled = metrics[metrics["crop"].isin(["Corn", "Soybeans"])]
    for metric in ("peak_ndvi", "integrated_ndvi", "sos_doy", "eos_doy", "season_length_days"):
        corn = labeled.loc[labeled["crop"] == "Corn", metric].dropna().to_numpy()
        soy = labeled.loc[labeled["crop"] == "Soybeans", metric].dropna().to_numpy()
        row = {
            "metric": metric,
            "n_corn": int(len(corn)),
            "n_soybean": int(len(soy)),
            "median_corn": round(float(np.median(corn)), 3) if len(corn) else None,
            "median_soybean": round(float(np.median(soy)), 3) if len(soy) else None,
            "test": None,
            "statistic": None,
            "p_value": None,
        }
        if len(corn) >= 2 and len(soy) >= 2:
            stat, p = stats.mannwhitneyu(corn, soy, alternative="two-sided")
            row.update({"test": "mannwhitneyu", "statistic": round(float(stat), 3),
                        "p_value": float(f"{p:.3g}")})
        comparisons.append(row)
    comparison_frame = pd.DataFrame(comparisons)
    comparison_frame.to_csv(out_dir / "analysis_crop_comparison.csv", index=False)

    # ---- manifest ----
    manifest = {
        "action": "ndvi_phenology_eda",
        "params": {
            "growers": grower_order,
            "years": [start_year, end_year],
            "sensors": sensors,
            "dpi": args.dpi,
            "greenup_fraction": GREENUP_FRACTION,
            "min_amplitude": MIN_AMPLITUDE,
            "min_observations": MIN_OBSERVATIONS,
        },
        "inputs": inputs,
        "growers": growers,
        "artifacts": [{**a, "path": str(out_dir / a["file"])} for a in ARTIFACTS],
        "statistics": {
            "fields": int(metrics_sorted["field_id"].nunique()),
            "field_year_metrics": int(len(metrics_sorted)),
            "observations": int(len(seasonal)),
            "crop_comparison": comparisons,
        },
        "caveats": CAVEATS,
        "warnings": warnings,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    missing = [a["file"] for a in ARTIFACTS if not (out_dir / a["file"]).exists()]
    if missing:
        raise SystemExit("artifact check failed; missing: " + ", ".join(missing))

    print(json.dumps({
        "action": "ndvi_phenology_eda",
        "output_dir": str(out_dir),
        "growers": growers,
        "fields": int(metrics_sorted["field_id"].nunique()),
        "field_year_metrics": int(len(metrics_sorted)),
        "observations": int(len(seasonal)),
        "artifacts": len(ARTIFACTS),
        "warnings": warnings,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
