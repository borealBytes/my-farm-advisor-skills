#!/usr/bin/env python3
"""Render field-season weather and NDVI storylines for one field.

Phase 2 of Assignment #3 turns the validated Phase 1 tables into five
publication-quality PNG dashboards, one per season. Each dashboard has four
vertically aligned panels on the same April 1 - October 31 calendar:

  A. Sentinel-2 NDVI observations at their actual acquisition dates
  B. Daily precipitation (inches)
  C. Daily high and low temperature (degF)
  D. Cumulative capped base-10 degC GDD, presented in degF-days

The renderer never interpolates NDVI. A dashed line may connect the discrete
observations, but the panels label that line as a connector, not daily data.
Weather is NASA POWER modeled data and is labelled as such.

Default inputs are the Phase 1 tables written by
``scripts/eda/season_storylines_data.py`` under the runtime tree. Outputs go
to ``<out>/figures`` and ``<out>/tables``. The Assignment #3 report passes an
explicit ``--out`` inside the repository so the five PNGs are committed.

Usage:
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/runtime
  cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
      scripts/reporting/render_season_storylines.py \
      --field ia-r3 \
      --out /path/to/repo/my-farm-advisor/data-pipeline/reports/assignment-3-season-storylines

  # Validate the rendered outputs without redrawing
  ... render_season_storylines.py --check-only --out <same out dir>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_SCRIPTS_DIR / "lib"))

from lib.manifest import write_json  # noqa: E402
from lib.paths import DATA_ROOT, ensure_data_root_path  # noqa: E402
from lib.season_storylines import (  # noqa: E402
    DEFAULT_SEASON_END,
    DEFAULT_SEASON_START,
    DRY_DAY_IN,
    DRY_SPELL_MIN_DAYS,
    FROST_F,
    GDD_MILESTONE_F,
    HEAVY_RAIN_IN,
    HOT_DAY_F,
    NDVI_CHANGE_THRESHOLD,
    NDVI_GAP_WARN_DAYS,
    detect_season_events,
    display_path,
    file_record,
    parse_month_day,
    utc_timestamp,
)

DEFAULT_FIELD = "ia-r3"
DEFAULT_YEARS = (2021, 2022, 2023, 2024, 2025)
DEFAULT_DPI = 200
DEFAULT_TABLES_SUBDIR = Path("eda") / "assignment-3-phase1" / "tables"

# Palette (colorblind-friendly, print-safe).
NDVI_COLOR = "#1b5e20"
NDVI_BAND = "#66bb6a"
RAIN_COLOR = "#2c7fb8"
TMAX_COLOR = "#c0392b"
TMIN_COLOR = "#2471a3"
GDD_COLOR = "#a65e1f"
GAP_COLOR = "#e0a800"
WARN_FACE = "#fff8e1"
WARN_EDGE = "#d39e00"

CATEGORY_COLORS = {
    "ndvi_gap": "#8a5a00",
    "ndvi_peak": NDVI_COLOR,
    "ndvi_change": NDVI_COLOR,
    "heavy_rain": "#1f5f99",
    "heat_extreme": TMAX_COLOR,
    "dry_spell": "#8a5a00",
    "frost_transition": TMIN_COLOR,
    "gdd_milestone": GDD_COLOR,
}


# ---------------------------------------------------------------------------
# Table loading
# ---------------------------------------------------------------------------


def resolve_tables_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return Path(explicit)
    return Path(DATA_ROOT) / DEFAULT_TABLES_SUBDIR


def load_phase1_tables(tables_dir: Path) -> dict[str, pd.DataFrame]:
    tables_dir = Path(tables_dir)
    paths = {
        "weather": tables_dir / "season_daily_weather.csv",
        "observations": tables_dir / "season_ndvi_observations.csv",
        "panel": tables_dir / "season_ndvi_panel.csv",
        "crops": tables_dir / "season_crop_history.csv",
        "summary": tables_dir / "season_year_summary.csv",
    }
    missing = [str(path) for path in paths.values() if not path.exists()]
    if missing:
        raise SystemExit(
            "Missing Phase 1 tables. Run scripts/eda/season_storylines_data.py first:\n  "
            + "\n  ".join(missing)
        )

    weather = pd.read_csv(paths["weather"], parse_dates=["date"])
    observations = pd.read_csv(paths["observations"], parse_dates=["scene_date"])
    panel = pd.read_csv(paths["panel"], parse_dates=["date"])
    crops = pd.read_csv(paths["crops"])
    summary = pd.read_csv(paths["summary"])

    required_weather = {
        "date",
        "year",
        "precip_in",
        "temp_max_f",
        "temp_min_f",
        "gdd_f_cumulative",
    }
    missing_weather = required_weather.difference(weather.columns)
    if missing_weather:
        raise SystemExit(f"season_daily_weather.csv is missing: {sorted(missing_weather)}")

    required_obs = {
        "scene_date",
        "year",
        "ndvi_mean",
        "ndvi_p05",
        "ndvi_p95",
        "valid_pixel_fraction",
        "used_in_panel",
    }
    missing_obs = required_obs.difference(observations.columns)
    if missing_obs:
        raise SystemExit(f"season_ndvi_observations.csv is missing: {sorted(missing_obs)}")

    return {
        "paths": paths,  # type: ignore[dict-item]
        "weather": weather,
        "observations": observations,
        "panel": panel,
        "crops": crops,
        "summary": summary,
    }


# ---------------------------------------------------------------------------
# Event selection for the headline strip
# ---------------------------------------------------------------------------


def select_headline_events(
    events: pd.DataFrame,
    year: int,
    max_items: int = 6,
) -> list[pd.Series]:
    """Pick a balanced set of headline events for one dashboard.

    One coverage gap, the NDVI peak, the largest NDVI change, the heaviest rain
    day, up to two additional weather events, and the GDD milestone are shown
    when present. The full list stays in ``tables/event_summary.csv``.
    """

    year_events = events[events["year"] == year].sort_values(
        ["priority", "date_start"], kind="stable"
    )
    picks: list[pd.Series] = []

    def first(category: str) -> pd.Series | None:
        matches = year_events[year_events["category"] == category]
        return matches.iloc[0] if not matches.empty else None

    for category in ("ndvi_gap", "ndvi_peak", "ndvi_change", "heavy_rain"):
        item = first(category)
        if item is not None:
            picks.append(item)

    extra_weather = 0
    for category in ("heat_extreme", "dry_spell", "frost_transition"):
        item = first(category)
        if item is not None and extra_weather < 2:
            picks.append(item)
            extra_weather += 1

    if len(picks) < max_items:
        item = first("gdd_milestone")
        if item is not None:
            picks.append(item)

    return picks[:max_items]


# ---------------------------------------------------------------------------
# Drawing helpers
# ---------------------------------------------------------------------------


def _dress_axis(ax: plt.Axes, season_start: pd.Timestamp, season_end: pd.Timestamp) -> None:
    ax.set_xlim(season_start, season_end)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=range(4, 11), bymonthday=1))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.grid(True, axis="x", color="#cfcfcf", linestyle=":", linewidth=0.6, alpha=0.8)
    ax.grid(True, axis="y", color="#e4e4e4", linestyle="-", linewidth=0.5, alpha=0.7)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.tick_params(axis="both", labelsize=10.5, colors="#333333")


def _panel_title(ax: plt.Axes, text: str, stat: str) -> None:
    ax.set_title(text, loc="left", fontsize=14.0, fontweight="bold", pad=10)
    ax.text(
        0.998,
        1.012,
        stat,
        transform=ax.transAxes,
        ha="right",
        va="bottom",
        fontsize=10.2,
        color="#555555",
    )


def _event_bullets(fig: plt.Figure, picks: Iterable[pd.Series]) -> None:
    positions = [
        (0.072, 0.912),
        (0.515, 0.912),
        (0.072, 0.893),
        (0.515, 0.893),
        (0.072, 0.874),
        (0.515, 0.874),
    ]
    for position, event in zip(positions, picks):
        x, y = position
        color = CATEGORY_COLORS.get(str(event["category"]), "#333333")
        fig.text(
            x,
            y,
            "\u2022 " + str(event["short_caption"]),
            fontsize=10.2,
            color=color,
            ha="left",
            va="center",
        )


def _annotate_ndvi_changes(
    ax: plt.Axes,
    observations: pd.DataFrame,
    limit: int = 2,
) -> None:
    changes: list[tuple[float, pd.Series, pd.Series]] = []
    ordered = observations.sort_values("scene_date").reset_index(drop=True)
    for position in range(1, len(ordered)):
        previous = ordered.iloc[position - 1]
        current = ordered.iloc[position]
        delta = float(current["ndvi_mean"] - previous["ndvi_mean"])
        if abs(delta) >= NDVI_CHANGE_THRESHOLD:
            changes.append((delta, previous, current))
    changes.sort(key=lambda item: abs(item[0]), reverse=True)
    for delta, previous, current in changes[:limit]:
        midpoint = previous["scene_date"] + (
            current["scene_date"] - previous["scene_date"]
        ) / 2
        midpoint_y = (previous["ndvi_mean"] + current["ndvi_mean"]) / 2.0
        color = "#1b5e20" if delta > 0 else "#8b1a1a"
        ax.annotate(
            f"\u0394 {delta:+.2f}",
            xy=(midpoint, midpoint_y),
            xytext=(0, 16),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=9.4,
            color=color,
            bbox=dict(boxstyle="round,pad=0.22", facecolor="white", edgecolor="none", alpha=0.75),
        )


def _shade_gaps(ax: plt.Axes, gap_events: pd.DataFrame) -> None:
    for _, event in gap_events.iterrows():
        start = pd.Timestamp(event["date_start"])
        end = pd.Timestamp(event["date_end"])
        ax.axvspan(start, end, color=GAP_COLOR, alpha=0.08, linewidth=0, zorder=0)
        midpoint = start + (end - start) / 2
        ax.text(
            midpoint,
            0.035,
            f"{int(event['value'])}-day gap",
            transform=ax.get_xaxis_transform(),
            ha="center",
            va="bottom",
            fontsize=9.0,
            color="#7a4f01",
        )


def _draw_ndvi_panel(
    ax: plt.Axes,
    year: int,
    observations: pd.DataFrame,
    events: pd.DataFrame,
) -> None:
    observed = observations[
        (observations["year"] == year) & observations["used_in_panel"]
    ].sort_values("scene_date")
    if observed.empty:
        raise SystemExit(f"No used NDVI observations for {year}")

    dates = observed["scene_date"]
    ax.fill_between(
        dates,
        observed["ndvi_p05"],
        observed["ndvi_p95"],
        color=NDVI_BAND,
        alpha=0.22,
        linewidth=0,
        zorder=1,
    )
    ax.plot(
        dates,
        observed["ndvi_mean"],
        color=NDVI_COLOR,
        linestyle="--",
        linewidth=1.2,
        alpha=0.75,
        zorder=2,
    )
    ax.scatter(
        dates,
        observed["ndvi_mean"],
        s=58,
        color=NDVI_COLOR,
        edgecolor="white",
        linewidth=0.9,
        zorder=4,
    )

    gap_events = events[(events["year"] == year) & (events["category"] == "ndvi_gap")]
    _shade_gaps(ax, gap_events)

    peak = observed.loc[observed["ndvi_mean"].idxmax()]
    ax.scatter(
        [peak["scene_date"]],
        [peak["ndvi_mean"]],
        s=150,
        marker="*",
        color="#f9a825",
        edgecolor=NDVI_COLOR,
        linewidth=0.8,
        zorder=6,
    )
    ax.annotate(
        f"Peak {peak['ndvi_mean']:.3f}\n{peak['scene_date']:%b %d}",
        xy=(peak["scene_date"], peak["ndvi_mean"]),
        xytext=(-78, 18),
        textcoords="offset points",
        ha="right",
        va="bottom",
        fontsize=9.6,
        color=NDVI_COLOR,
        bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="#c8e6c9", linewidth=0.7),
        arrowprops=dict(arrowstyle="-", color=NDVI_COLOR, linewidth=0.7),
    )

    last_position = len(observed) - 1
    for position, (_, row) in enumerate(observed.iterrows()):
        if row["scene_date"] == peak["scene_date"]:
            continue
        offset = 13 if position % 2 == 0 else -16
        horizontal = 0
        align = "center"
        if position == 0:
            horizontal = 5
            align = "left"
        elif position == last_position:
            horizontal = -5
            align = "right"
        ax.annotate(
            f"{row['scene_date']:%b %d}",
            xy=(row["scene_date"], row["ndvi_mean"]),
            xytext=(horizontal, offset),
            textcoords="offset points",
            ha=align,
            va="bottom" if offset > 0 else "top",
            fontsize=9.0,
            color="#2f2f2f",
        )

    _annotate_ndvi_changes(ax, observed)

    if year == 2021 and not gap_events.empty:
        early = gap_events.sort_values("date_start").iloc[0]
        ax.text(
            0.012,
            0.972,
            "Coverage warning: "
            f"{int(early['value'])}-day early-season NDVI gap "
            f"({pd.Timestamp(early['date_start']):%b %d}\u2013"
            f"{pd.Timestamp(early['date_end']):%b %d}).\n"
            "Dashed line connects actual acquisition dates only; no daily NDVI is implied.",
            transform=ax.transAxes,
            ha="left",
            va="top",
            fontsize=9.2,
            color="#7a4f01",
            bbox=dict(boxstyle="round,pad=0.42", facecolor=WARN_FACE, edgecolor=WARN_EDGE, linewidth=0.8),
        )

    ax.set_ylim(-0.02, 1.0)
    ax.set_ylabel("NDVI\n(unitless)", fontsize=11.2)
    valid = observed["valid_pixel_fraction"]
    _panel_title(
        ax,
        "A \u00b7 Sentinel-2 NDVI \u2014 discrete field-masked observations",
        f"{len(observed)} obs \u00b7 {valid.min():.0%}-{valid.max():.0%} valid pixels",
    )


def _draw_precip_panel(
    ax: plt.Axes,
    year: int,
    weather: pd.DataFrame,
    events: pd.DataFrame,
) -> None:
    season = weather[weather["year"] == year].sort_values("date")
    ax.bar(
        season["date"],
        season["precip_in"],
        width=0.82,
        color=RAIN_COLOR,
        alpha=0.88,
        linewidth=0,
        zorder=2,
    )
    ax.axhline(HEAVY_RAIN_IN, color="#a93226", linestyle=":", linewidth=1.0, zorder=3)
    ax.text(
        season["date"].iloc[-1],
        HEAVY_RAIN_IN + 0.04,
        f"{HEAVY_RAIN_IN:.0f} in/day threshold",
        ha="right",
        va="bottom",
        fontsize=8.6,
        color="#a93226",
    )

    rain_event = events[
        (events["year"] == year) & (events["category"] == "heavy_rain")
    ]
    rain_max = float(season["precip_in"].max())
    y_top = max(rain_max * 1.38, HEAVY_RAIN_IN * 1.55)
    ax.set_ylim(0.0, y_top)

    if not rain_event.empty:
        event = rain_event.iloc[0]
        rain_date = pd.Timestamp(event["date_start"])
        ax.annotate(
            f"{float(event['value']):.2f} in\n{rain_date:%b %d}",
            xy=(rain_date, float(event["value"])),
            xytext=(8, 16),
            textcoords="offset points",
            ha="left",
            va="bottom",
            fontsize=9.4,
            color="#1f5f99",
            bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="#a9cce3", linewidth=0.6),
            arrowprops=dict(arrowstyle="-", color="#1f5f99", linewidth=0.7),
        )

    dry_event = events[(events["year"] == year) & (events["category"] == "dry_spell")]
    if not dry_event.empty:
        event = dry_event.iloc[0]
        start = pd.Timestamp(event["date_start"])
        end = pd.Timestamp(event["date_end"])
        bracket_y = y_top * 0.86
        ax.hlines(bracket_y, start, end, color="#8a5a00", linewidth=1.35, zorder=5)
        for edge in (start, end):
            ax.vlines(
                edge,
                bracket_y - y_top * 0.035,
                bracket_y + y_top * 0.035,
                color="#8a5a00",
                linewidth=1.35,
                zorder=5,
            )
        ax.text(
            start + (end - start) / 2,
            bracket_y + y_top * 0.035,
            f"{int(event['value'])}-day dry spell",
            ha="center",
            va="bottom",
            fontsize=9.0,
            color="#8a5a00",
        )

    ax.set_ylabel("Precipitation\n(in/day)", fontsize=11.2)
    _panel_title(
        ax,
        "B \u00b7 Daily precipitation \u2014 NASA POWER modeled",
        f"season total {season['precip_in'].sum():.2f} in",
    )


def _draw_temperature_panel(
    ax: plt.Axes,
    year: int,
    weather: pd.DataFrame,
    events: pd.DataFrame,
) -> None:
    season = weather[weather["year"] == year].sort_values("date")
    dates = season["date"]
    ax.fill_between(
        dates,
        season["temp_min_f"],
        season["temp_max_f"],
        color="#f5b7b1",
        alpha=0.30,
        linewidth=0,
        zorder=1,
    )
    ax.plot(dates, season["temp_max_f"], color=TMAX_COLOR, linewidth=0.95, label="Daily high", zorder=3)
    ax.plot(dates, season["temp_min_f"], color=TMIN_COLOR, linewidth=0.95, label="Daily low", zorder=3)
    ax.axhline(HOT_DAY_F, color=TMAX_COLOR, linestyle=":", linewidth=1.0, zorder=2)
    ax.axhline(FROST_F, color=TMIN_COLOR, linestyle=":", linewidth=1.0, zorder=2)

    low = float(season["temp_min_f"].min())
    high = float(season["temp_max_f"].max())
    ax.set_ylim(min(low - 5.0, 28.0), max(high + 12.0, 104.0))

    ax.text(
        dates.iloc[0],
        HOT_DAY_F + 1.2,
        f"{HOT_DAY_F:.0f} \u00b0F hot-day threshold",
        ha="left",
        va="bottom",
        fontsize=8.6,
        color=TMAX_COLOR,
        bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="none", alpha=0.75),
    )
    ax.text(
        dates.iloc[0],
        FROST_F - 1.4,
        f"{FROST_F:.0f} \u00b0F frost threshold",
        ha="left",
        va="top",
        fontsize=8.6,
        color=TMIN_COLOR,
        bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="none", alpha=0.75),
    )

    heat_event = events[(events["year"] == year) & (events["category"] == "heat_extreme")]
    if not heat_event.empty:
        event = heat_event.iloc[0]
        heat_date = pd.Timestamp(event["date_start"])
        ax.annotate(
            f"{float(event['value']):.1f} \u00b0F\n{heat_date:%b %d}",
            xy=(heat_date, float(event["value"])),
            xytext=(-62, 10),
            textcoords="offset points",
            ha="right",
            va="bottom",
            fontsize=9.4,
            color=TMAX_COLOR,
            bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="#f5b7b1", linewidth=0.6),
            arrowprops=dict(arrowstyle="-", color=TMAX_COLOR, linewidth=0.7),
        )

    frost_event = events[
        (events["year"] == year) & (events["category"] == "frost_transition")
    ]
    frost_days = int((season["temp_min_f"] <= FROST_F).sum())
    if not frost_event.empty:
        event = frost_event.iloc[0]
        start = pd.Timestamp(event["date_start"])
        end = pd.Timestamp(event["date_end"])
        y_label = ax.get_ylim()[1] - 3.0
        ax.axvline(start, color=TMIN_COLOR, linestyle="--", linewidth=0.9, alpha=0.65, zorder=2)
        ax.text(
            start,
            y_label,
            f"last spring frost\n{start:%b %d}",
            ha="left",
            va="top",
            fontsize=8.6,
            color=TMIN_COLOR,
        )
        if end > start:
            ax.axvline(end, color=TMIN_COLOR, linestyle="--", linewidth=0.9, alpha=0.65, zorder=2)
            ax.text(
                end,
                y_label,
                f"first fall frost\n{end:%b %d}",
                ha="right",
                va="top",
                fontsize=8.6,
                color=TMIN_COLOR,
            )
        else:
            ax.text(
                pd.Timestamp(season["date"].iloc[-1]),
                y_label,
                "no fall frost \u2264 32 \u00b0F\nthrough Oct 31",
                ha="right",
                va="top",
                fontsize=8.6,
                color=TMIN_COLOR,
            )

    hot_days = int((season["temp_max_f"] >= HOT_DAY_F).sum())
    ax.set_ylabel("Temperature\n(\u00b0F)", fontsize=11.2)
    _panel_title(
        ax,
        "C \u00b7 Daily temperature \u2014 NASA POWER modeled highs and lows",
        f"{hot_days} days \u2265 {HOT_DAY_F:.0f} \u00b0F \u00b7 {frost_days} frost days",
    )


def _draw_gdd_panel(
    ax: plt.Axes,
    year: int,
    weather: pd.DataFrame,
    events: pd.DataFrame,
) -> None:
    season = weather[weather["year"] == year].sort_values("date")
    dates = season["date"]
    gdd = season["gdd_f_cumulative"]
    ax.fill_between(dates, 0.0, gdd, color="#f0c987", alpha=0.35, linewidth=0, zorder=1)
    ax.plot(dates, gdd, color=GDD_COLOR, linewidth=2.1, zorder=3)
    total = float(gdd.iloc[-1])
    ax.set_ylim(0.0, total * 1.10)

    milestone_event = events[
        (events["year"] == year) & (events["category"] == "gdd_milestone")
    ]
    if not milestone_event.empty:
        event = milestone_event.iloc[0]
        milestone_date = pd.Timestamp(event["date_start"])
        ax.scatter(
            [milestone_date],
            [GDD_MILESTONE_F],
            s=52,
            color=GDD_COLOR,
            edgecolor="white",
            linewidth=0.8,
            zorder=5,
        )
        ax.annotate(
            f"{GDD_MILESTONE_F:,.0f} \u00b0F-days\n{milestone_date:%b %d}",
            xy=(milestone_date, GDD_MILESTONE_F),
            xytext=(-12, 16),
            textcoords="offset points",
            ha="right",
            va="bottom",
            fontsize=9.4,
            color=GDD_COLOR,
            bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="#e6c79c", linewidth=0.6),
            arrowprops=dict(arrowstyle="-", color=GDD_COLOR, linewidth=0.7),
        )

    ax.annotate(
        f"{total:,.0f} \u00b0F-days",
        xy=(dates.iloc[-1], total),
        xytext=(-10, 10),
        textcoords="offset points",
        ha="right",
        va="bottom",
        fontsize=9.8,
        color=GDD_COLOR,
        fontweight="bold",
    )

    ax.set_ylabel("Cumulative GDD\n(\u00b0F-days)", fontsize=11.2)
    _panel_title(
        ax,
        "D \u00b7 Cumulative GDD \u2014 capped base 10 \u00b0C (50 \u00b0F), cap 30 \u00b0C (86 \u00b0F)",
        f"season total {total:,.0f} \u00b0F-days",
    )


def render_year_dashboard(
    year: int,
    tables: dict[str, Any],
    events: pd.DataFrame,
    out_path: Path,
    *,
    field_slug: str,
    dpi: int = DEFAULT_DPI,
    season_start: tuple[int, int] = DEFAULT_SEASON_START,
    season_end: tuple[int, int] = DEFAULT_SEASON_END,
) -> Path:
    weather = tables["weather"]
    observations = tables["observations"]
    crops = tables["crops"]
    summary = tables["summary"]

    crop_row = crops[crops["year"] == year]
    crop_name = str(crop_row.iloc[0]["crop_name"]) if not crop_row.empty else "Unknown"
    crop_purity = float(crop_row.iloc[0]["purity_pct"]) if not crop_row.empty else np.nan
    summary_row = summary[summary["year"] == year]
    in_season_obs = int(
        observations[
            (observations["year"] == year) & observations["used_in_panel"]
        ].shape[0]
    )

    year_start = pd.Timestamp(year=year, month=season_start[0], day=season_start[1])
    year_end = pd.Timestamp(year=year, month=season_end[0], day=season_end[1])

    fig, axes = plt.subplots(
        4,
        1,
        figsize=(14.0, 21.0),
        sharex=True,
        gridspec_kw={"height_ratios": [1.55, 1.0, 1.25, 1.05], "hspace": 0.13},
    )
    fig.patch.set_facecolor("white")
    fig.subplots_adjust(top=0.835, bottom=0.075, left=0.072, right=0.978)

    fig.text(
        0.072,
        0.988,
        f"{field_slug} \u00b7 {year} {crop_name}",
        fontsize=28.5,
        fontweight="bold",
        color="#1a1a1a",
        ha="left",
        va="top",
    )
    fig.text(
        0.978,
        0.986,
        f"CDL {year}: {crop_name} \u00b7 {crop_purity:.1f}% field purity",
        fontsize=12.0,
        color="#444444",
        ha="right",
        va="top",
    )
    fig.text(
        0.072,
        0.956,
        (
            "Field-season weather & NDVI storylines \u00b7 Iowa Demo Farm "
            f"(Kossuth County, IA) \u00b7 Apr 1 \u2013 Oct 31, {year} \u00b7 "
            f"{in_season_obs} in-season Sentinel-2 acquisitions"
        ),
        fontsize=12.5,
        color="#444444",
        ha="left",
        va="top",
    )
    fig.text(
        0.072,
        0.932,
        "Detected events \u00b7 fixed thresholds (full list: tables/event_summary.csv)",
        fontsize=10.8,
        fontweight="bold",
        color="#333333",
        ha="left",
        va="top",
    )

    _event_bullets(fig, select_headline_events(events, year))

    _draw_ndvi_panel(axes[0], year, observations, events)
    _draw_precip_panel(axes[1], year, weather, events)
    _draw_temperature_panel(axes[2], year, weather, events)
    _draw_gdd_panel(axes[3], year, weather, events)

    for ax in axes:
        _dress_axis(ax, year_start, year_end)
    for ax in axes[:-1]:
        ax.tick_params(labelbottom=False)
    axes[-1].set_xlabel(
        f"{year} season \u2014 Apr 1 to Oct 31 (shared calendar axis)",
        fontsize=11.5,
        labelpad=10,
    )

    total_precip = float(weather[weather["year"] == year]["precip_in"].sum())
    total_gdd = float(weather[weather["year"] == year]["gdd_f_cumulative"].iloc[-1])
    figure_number = DEFAULT_YEARS.index(year) + 1 if year in DEFAULT_YEARS else 1

    fig.text(
        0.072,
        0.044,
        (
            "Sources: Sentinel-2 L2A NDVI (field-masked; discrete acquisitions) \u00b7 "
            f"USDA CDL {year} crop class \u00b7 NASA POWER daily weather "
            "(modeled 0.5\u00b0 \u00d7 0.625\u00b0 grid, not an on-farm gauge)."
        ),
        fontsize=8.8,
        color="#555555",
        ha="left",
        va="bottom",
    )
    fig.text(
        0.072,
        0.028,
        (
            "No daily NDVI is interpolated. Weather is modeled data. Shared-calendar "
            "co-movement is descriptive, not causal."
        ),
        fontsize=8.8,
        color="#555555",
        ha="left",
        va="bottom",
    )
    fig.text(
        0.072,
        0.012,
        (
            "Phase 1 tables: "
            f"{display_path(Path(DATA_ROOT) / DEFAULT_TABLES_SUBDIR, Path(DATA_ROOT))}."
        ),
        fontsize=8.8,
        color="#555555",
        ha="left",
        va="bottom",
    )
    fig.text(
        0.978,
        0.012,
        (
            f"Figure {figure_number} of {len(DEFAULT_YEARS)} \u00b7 "
            f"season totals: {total_precip:.2f} in, {total_gdd:,.0f} \u00b0F-days"
        ),
        fontsize=8.8,
        color="#555555",
        ha="right",
        va="bottom",
    )

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        out_path,
        dpi=dpi,
        facecolor="white",
        pil_kwargs={"optimize": True, "compress_level": 9},
    )
    plt.close(fig)
    return out_path


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _parse_bool(series: pd.Series) -> pd.Series:
    if series.dtype == bool:
        return series
    return series.astype(str).str.strip().str.lower().isin({"true", "1", "yes"})


def _event_value_mismatches(
    events: pd.DataFrame,
    tables: dict[str, pd.DataFrame],
) -> list[str]:
    """Recompute every annotated value straight from the Phase 1 tables.

    This deliberately avoids ``detect_season_events`` so the check is an
    independent audit rather than a call to the code that produced the rows.
    """

    weather = tables["weather"].copy()
    weather["date"] = pd.to_datetime(weather["date"]).dt.normalize()
    observations = tables["observations"].copy()
    observations["scene_date"] = pd.to_datetime(observations["scene_date"]).dt.normalize()
    observations = observations[_parse_bool(observations["used_in_panel"])]

    problems: list[str] = []
    for _, event in events.iterrows():
        category = str(event["category"])
        year = int(event["year"])
        start = pd.Timestamp(event["date_start"]).normalize()
        end = pd.Timestamp(event["date_end"]).normalize()
        value = float(event["value"])
        season = weather[weather["year"] == year].sort_values("date")
        obs = observations[observations["year"] == year].sort_values("scene_date")
        label = f"{year} {category} ({event['event_id']})"

        if category == "ndvi_gap":
            expected = int((end - start).days)
            dates = list(obs["scene_date"])
            consecutive = (
                start in dates
                and end in dates
                and not any(start < date < end for date in dates)
            )
            if abs(value - expected) > 1e-9 or not consecutive:
                problems.append(f"{label}: value {value} vs {expected}d or non-consecutive")

        elif category == "ndvi_peak":
            if obs.empty:
                problems.append(f"{label}: no observations")
                continue
            peak = obs.loc[obs["ndvi_mean"].idxmax()]
            if abs(value - float(peak["ndvi_mean"])) > 1e-9 or start != peak["scene_date"]:
                problems.append(f"{label}: peak {value} {start} vs {peak['ndvi_mean']} {peak['scene_date']}")

        elif category == "ndvi_change":
            start_value = obs[obs["scene_date"] == start]["ndvi_mean"]
            end_value = obs[obs["scene_date"] == end]["ndvi_mean"]
            if start_value.empty or end_value.empty:
                problems.append(f"{label}: dates missing from observations")
                continue
            expected = float(end_value.iloc[0] - start_value.iloc[0])
            if abs(value - expected) > 1e-9:
                problems.append(f"{label}: value {value:+.3f} vs {expected:+.3f}")

        elif category == "heavy_rain":
            day = season[season["date"] == start]
            if day.empty or abs(value - float(day["precip_in"].iloc[0])) > 1e-9:
                problems.append(f"{label}: precip not found at {start:%Y-%m-%d}")
            elif abs(value - float(season["precip_in"].max())) > 1e-9:
                problems.append(f"{label}: {value:.2f} in is not the season maximum")

        elif category == "heat_extreme":
            day = season[season["date"] == start]
            if day.empty or abs(value - float(day["temp_max_f"].iloc[0])) > 1e-9:
                problems.append(f"{label}: Tmax not found at {start:%Y-%m-%d}")
            elif abs(value - float(season["temp_max_f"].max())) > 1e-9:
                problems.append(f"{label}: {value:.1f} degF is not the season maximum")

        elif category == "dry_spell":
            window = season[(season["date"] >= start) & (season["date"] <= end)]
            expected_days = int((window["precip_in"] < DRY_DAY_IN).sum())
            if len(window) != expected_days or abs(value - expected_days) > 1e-9:
                problems.append(
                    f"{label}: {value} vs {expected_days} dry days in window"
                )

        elif category == "frost_transition":
            frost = season[season["temp_min_f"] <= FROST_F]
            spring = frost[frost["date"].dt.month <= 6]["date"]
            autumn = frost[frost["date"].dt.month >= 7]["date"]
            expected_start = spring.max() if len(spring) else None
            expected_end = autumn.min() if len(autumn) else None
            if expected_start is not None and start != expected_start:
                problems.append(f"{label}: last spring frost {start:%b %d} vs {expected_start:%b %d}")
            if expected_end is not None and end != expected_end:
                problems.append(f"{label}: first fall frost {end:%b %d} vs {expected_end:%b %d}")

        elif category == "gdd_milestone":
            day = season[season["date"] == start]
            if day.empty:
                problems.append(f"{label}: milestone date missing")
                continue
            reached = float(day["gdd_f_cumulative"].iloc[0])
            prior = season[season["date"] < start]["gdd_f_cumulative"]
            if reached < GDD_MILESTONE_F or (
                not prior.empty and float(prior.iloc[-1]) >= GDD_MILESTONE_F
            ):
                problems.append(
                    f"{label}: {start:%b %d} GDD {reached:.0f} is not first crossing"
                )

    return problems


def validate_outputs(
    out_dir: Path,
    tables_dir: Path,
    years: Sequence[int] = DEFAULT_YEARS,
    field: str = DEFAULT_FIELD,
    *,
    min_width: int = 2400,
    min_height: int = 3400,
    min_bytes: int = 40_000,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def add(check_id: str, status: str, detail: str, values: Any = None) -> None:
        payload: dict[str, Any] = {"id": check_id, "status": status, "detail": detail}
        if values is not None:
            payload["values"] = values
        checks.append(payload)

    out_dir = Path(out_dir)
    tables_dir = Path(tables_dir)
    events_path = out_dir / "tables" / "event_summary.csv"

    if not events_path.exists():
        add("event_table_present", "fail", f"missing {events_path}")
        events = None
    else:
        events = pd.read_csv(events_path)
        add("event_table_present", "pass", f"{len(events)} events in event_summary.csv")

    if events is not None:
        tables = load_phase1_tables(tables_dir)
        expected = detect_season_events(
            tables["weather"], tables["observations"], tables["crops"]
        )
        key = ["event_id", "category", "date_start", "date_end", "value", "short_caption"]
        try:
            left = events[key].sort_values("event_id").reset_index(drop=True)
            right = expected[key].sort_values("event_id").reset_index(drop=True)
            pd.testing.assert_frame_equal(
                left, right, check_dtype=False, rtol=1e-9, atol=1e-9
            )
            add(
                "events_match_tables",
                "pass",
                f"{len(events)} event rows recompute exactly from Phase 1 tables",
            )
        except AssertionError as error:
            add("events_match_tables", "fail", f"event table mismatch: {error}")

        event_years = sorted(events["year"].astype(int).unique().tolist())
        add(
            "events_cover_years",
            "pass" if set(years).issubset(event_years) else "fail",
            f"event years: {event_years}",
        )

        tables_for_values = load_phase1_tables(tables_dir)
        mismatches = _event_value_mismatches(events, tables_for_values)
        add(
            "events_match_raw_values",
            "pass" if not mismatches else "fail",
            f"{len(events)} event values audited against Phase 1 tables"
            + (f"; {len(mismatches)} mismatches: {mismatches[:4]}" if mismatches else ""),
        )

    # PNG existence, readability, dimensions, and non-blank content.
    for year in years:
        path = out_dir / "figures" / f"fig_{field}_{year}_season_storyline.png"
        if not path.exists():
            add(f"png_{year}_exists", "fail", f"missing {path.name}")
            continue
        size = path.stat().st_size
        try:
            image = plt.imread(path)
        except Exception as error:  # pragma: no cover - defensive
            add(f"png_{year}_readable", "fail", f"{path.name}: {error}")
            continue
        height, width = image.shape[:2]
        variation = float(np.std(image))
        status = "pass"
        detail = (
            f"{path.name}: {width}x{height}px, {size / 1024:.0f} KiB, "
            f"pixel std {variation:.3f}"
        )
        if size < min_bytes or width < min_width or height < min_height or variation < 0.02:
            status = "fail"
        add(f"png_{year}_readable", status, detail)

    # Year level values used by the panels and captions.
    tables = load_phase1_tables(tables_dir)
    summary = tables["summary"]
    for year in years:
        row = summary[summary["year"] == year]
        if row.empty:
            add(f"summary_{year}_present", "fail", f"no year summary for {year}")
            continue
        weather = tables["weather"][tables["weather"]["year"] == year]
        observed = tables["observations"][
            (tables["observations"]["year"] == year)
            & _parse_bool(tables["observations"]["used_in_panel"])
        ]
        problems = []
        if not np.isclose(float(row.iloc[0]["precip_in_total"]), float(weather["precip_in"].sum())):
            problems.append("precip total")
        if not np.isclose(
            float(row.iloc[0]["gdd_f_season_total"]),
            float(weather["gdd_f_cumulative"].iloc[-1]),
        ):
            problems.append("GDD total")
        if int(row.iloc[0]["ndvi_observations"]) != int(len(observed)):
            problems.append("NDVI count")
        add(
            f"summary_{year}_values",
            "pass" if not problems else "fail",
            f"{year}: {len(weather)} weather days, {len(observed)} NDVI obs"
            + (f"; mismatches: {problems}" if problems else ""),
        )

    statuses = {check["status"] for check in checks}
    overall = "fail" if "fail" in statuses else ("warn" if "warn" in statuses else "pass")
    return {"status": overall, "checks": checks}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def _event_summary_json(events: pd.DataFrame) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for year, group in events.groupby("year"):
        payload[str(int(year))] = [
            {
                "event_id": str(row["event_id"]),
                "category": str(row["category"]),
                "date_start": str(row["date_start"]),
                "date_end": str(row["date_end"]),
                "value": float(row["value"]),
                "unit": str(row["unit"]),
                "short_caption": str(row["short_caption"]),
            }
            for _, row in group.iterrows()
        ]
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--field", default=DEFAULT_FIELD)
    parser.add_argument(
        "--tables-dir",
        type=Path,
        default=None,
        help=(
            "Phase 1 table directory; defaults to "
            f"$DATA_PIPELINE_DATA_ROOT/data-pipeline/{DEFAULT_TABLES_SUBDIR}"
        ),
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Report root; figures/ and tables/ are created underneath",
    )
    parser.add_argument("--years", type=int, nargs="+", default=list(DEFAULT_YEARS))
    parser.add_argument("--dpi", type=int, default=DEFAULT_DPI)
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Validate existing outputs and exit without redrawing",
    )
    args = parser.parse_args(argv)

    tables_dir = resolve_tables_dir(args.tables_dir)
    out_dir = (
        Path(args.out).expanduser().resolve()
        if args.out is not None
        else ensure_data_root_path(Path(DATA_ROOT) / "eda" / "assignment-3-storylines")
    )
    years = [int(year) for year in args.years]

    if args.check_only:
        result = validate_outputs(out_dir, tables_dir, years, field=args.field)
        print(f"Validation status: {result['status']}")
        for check in result["checks"]:
            print(f"  [{check['status'].upper():4}] {check['id']}: {check['detail']}")
        return 0 if result["status"] != "fail" else 2

    tables = load_phase1_tables(tables_dir)
    events = detect_season_events(tables["weather"], tables["observations"], tables["crops"])

    figures_dir = out_dir / "figures"
    report_tables_dir = out_dir / "tables"
    figures_dir.mkdir(parents=True, exist_ok=True)
    report_tables_dir.mkdir(parents=True, exist_ok=True)

    events_path = report_tables_dir / "event_summary.csv"
    events.to_csv(events_path, index=False)

    outputs: list[Path] = []
    for year in years:
        crop_row = tables["crops"][tables["crops"]["year"] == year]
        crop_name = str(crop_row.iloc[0]["crop_name"]) if not crop_row.empty else "Unknown"
        print(f"Rendering {args.field} {year} {crop_name} ...")
        path = render_year_dashboard(
            year,
            tables,
            events,
            figures_dir / f"fig_{args.field}_{year}_season_storyline.png",
            field_slug=args.field,
            dpi=args.dpi,
        )
        outputs.append(path)
        observed = tables["observations"][
            (tables["observations"]["year"] == year)
            & _parse_bool(tables["observations"]["used_in_panel"])
        ]
        print(
            f"  {len(observed)} NDVI obs, "
            f"{tables['weather'][tables['weather']['year'] == year]['precip_in'].sum():.2f} in, "
            f"{tables['weather'][tables['weather']['year'] == year]['gdd_f_cumulative'].iloc[-1]:,.0f} degF-days"
        )

    summary_path = report_tables_dir / "event_summary.json"
    write_json(summary_path, _event_summary_json(events))

    validation = validate_outputs(out_dir, tables_dir, years, field=args.field)

    imports = {"pandas": pd.__version__, "numpy": np.__version__, "matplotlib": matplotlib.__version__}
    manifest = {
        "label": "assignment-3-season-storylines",
        "phase": "Phase 2 dashboards",
        "generated_at": utc_timestamp(),
        "field": args.field,
        "years": years,
        "parameters": {
            "season_start": f"{DEFAULT_SEASON_START[0]:02d}-{DEFAULT_SEASON_START[1]:02d}",
            "season_end": f"{DEFAULT_SEASON_END[0]:02d}-{DEFAULT_SEASON_END[1]:02d}",
            "dpi": args.dpi,
            "figsize_inches": [14.0, 21.0],
            "gdd": {
                "definition": "max(0, (min(T2M_MAX, 30 degC) + T2M_MIN) / 2 - 10 degC)",
                "presentation": "degF-days = degC-days * 9/5",
                "base": "10 degC = 50 degF",
                "cap": "30 degC = 86 degF",
            },
            "thresholds": {
                "ndvi_gap_days": NDVI_GAP_WARN_DAYS,
                "ndvi_change_abs": NDVI_CHANGE_THRESHOLD,
                "heavy_rain_in": HEAVY_RAIN_IN,
                "hot_day_f": HOT_DAY_F,
                "dry_day_in": DRY_DAY_IN,
                "dry_spell_min_days": DRY_SPELL_MIN_DAYS,
                "frost_f": FROST_F,
                "gdd_milestone_f": GDD_MILESTONE_F,
            },
        },
        "inputs": [
            file_record(path, Path(DATA_ROOT))
            for path in tables["paths"].values()
        ],
        "outputs": [
            {
                "path": str(path.relative_to(out_dir)),
                "bytes": path.stat().st_size,
                "sha256": file_record(path, out_dir)["sha256"],
            }
            for path in outputs + [events_path, summary_path]
        ],
        "validation": {
            "status": validation["status"],
            "checks": validation["checks"],
        },
        "environment": imports,
        "notes": [
            "NDVI is shown only at actual Sentinel-2 acquisition dates; no daily interpolation.",
            "NASA POWER daily weather is modeled data, not an on-farm measurement.",
            "Every figure annotation is backed by tables/event_summary.csv and the Phase 1 tables.",
            "Phase 1 inputs are read-only; this renderer does not modify them.",
        ],
    }
    manifest_path = out_dir / "manifest.json"
    write_json(manifest_path, manifest)

    print("\nOutputs:")
    for path in outputs:
        print(f"  {path}")
    print(f"  {events_path}")
    print(f"  {summary_path}")
    print(f"  {manifest_path}")
    print(f"\nValidation status: {validation['status']}")
    for check in validation["checks"]:
        print(f"  [{check['status'].upper():4}] {check['id']}: {check['detail']}")

    return 0 if validation["status"] != "fail" else 2


if __name__ == "__main__":
    raise SystemExit(main())
