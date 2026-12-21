"""Publication-quality four-panel field-season dashboard renderer."""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.gridspec import GridSpec  # noqa: E402

from .constants import (  # noqa: E402
    EXTREME_HEAT_C,
    FROST_C,
    GDD_MILESTONES_C_DAY,
    HEAVY_PRECIPITATION_MM,
    HOT_DAY_C,
    NDVI_CHANGE_THRESHOLD,
    SHARED_GDD_Y_TOP,
    SHARED_NDVI_Y_MAX,
    SHARED_NDVI_Y_MIN,
    SHARED_PRECIP_Y_TOP,
    SHARED_TEMP_Y_MAX,
    SHARED_TEMP_Y_MIN,
    growing_season_bounds,
    growing_season_label,
)


def _short_date(value: Any) -> str:
    ts = pd.Timestamp(value)
    return f"{ts:%b} {ts.day}"


def _style_axis(ax, title: str, subtitle: str) -> None:
    ax.set_facecolor("#ffffff")
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#cbd5e0", linewidth=0.7, alpha=0.65)
    ax.grid(axis="x", color="#e2e8f0", linewidth=0.5, alpha=0.45)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color("#718096")
        ax.spines[spine].set_linewidth(0.8)
    ax.tick_params(axis="both", labelsize=9.2, colors="#2d3748")
    ax.set_title(title, loc="left", fontsize=13.2, fontweight="bold", color="#1a202c", pad=10)
    ax.text(
        0.995,
        0.965,
        subtitle,
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=9.0,
        color="#2d3748",
        bbox={"boxstyle": "round,pad=0.28", "facecolor": "#ffffff", "edgecolor": "#e2e8f0", "alpha": 0.88},
        zorder=10,
    )


def _format_month_axis(ax, year: int) -> None:
    start_date, end_date = growing_season_bounds(year)
    ax.set_xlim(pd.Timestamp(start_date), pd.Timestamp(end_date))
    month_starts = pd.date_range(
        pd.Timestamp(start_date), pd.Timestamp(end_date), freq="MS"
    )
    # Include the season start explicitly and avoid a tick outside the axis.
    ticks = sorted(set([pd.Timestamp(start_date)] + list(month_starts)))
    ticks = [tick for tick in ticks if pd.Timestamp(start_date) <= tick <= pd.Timestamp(end_date)]
    ax.set_xticks(ticks)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    ax.xaxis.set_minor_locator(mdates.DayLocator(bymonthday=[10, 20]))
    ax.tick_params(axis="x", which="minor", length=2, color="#a0aec0")
    ax.tick_params(axis="x", which="major", length=4, color="#718096")


def render_dashboard(
    field_slug: str,
    year: int,
    crop: dict[str, Any],
    weather_season: pd.DataFrame,
    weather_summary: dict[str, Any],
    ndvi_df: pd.DataFrame,
    ndvi_summary: dict[str, Any],
    events: list[dict[str, Any]],
    caption: str,
    output_path: Path,
    location_label: str = "",
    dpi: int = 200,
) -> dict[str, Any]:
    """Render the aligned four-panel dashboard PNG and return layout info."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    start_date, end_date = growing_season_bounds(year)
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    season = weather_season.sort_values("date").reset_index(drop=True)
    in_season = (
        ndvi_df[ndvi_df["in_growing_season"]].sort_values("date").reset_index(drop=True)
    )

    fig = plt.figure(figsize=(12, 16), facecolor="#f7fafc")
    gs = GridSpec(
        6,
        1,
        figure=fig,
        height_ratios=[0.8, 2.35, 1.75, 2.35, 2.25, 2.65],
        hspace=0.30,
    )
    ax_header = fig.add_subplot(gs[0])
    ax_header.axis("off")
    ax_ndvi = fig.add_subplot(gs[1])
    ax_precip = fig.add_subplot(gs[2], sharex=ax_ndvi)
    ax_temp = fig.add_subplot(gs[3], sharex=ax_ndvi)
    ax_gdd = fig.add_subplot(gs[4], sharex=ax_ndvi)
    ax_footer = fig.add_subplot(gs[5])
    ax_footer.axis("off")

    fig.subplots_adjust(left=0.075, right=0.975, top=0.965, bottom=0.018)

    # Header
    ax_header.text(
        0.0,
        0.78,
        f"Field-Season Weather & NDVI Storyline — {field_slug} · {year}",
        transform=ax_header.transAxes,
        fontsize=20.5,
        fontweight="bold",
        color="#1a202c",
        ha="left",
        va="center",
    )
    location_part = f"{location_label} · " if location_label else ""
    subtitle = (
        f"{location_part}CDL crop: {crop['crop_name']} "
        f"({crop['pct']:.1f}% of field pixels) · Growing season: {growing_season_label()}, {year}"
    )
    ax_header.text(
        0.0,
        0.25,
        subtitle,
        transform=ax_header.transAxes,
        fontsize=11.2,
        color="#4a5568",
        ha="left",
        va="center",
    )
    ax_header.plot(
        [0.0, 1.0],
        [0.0, 0.0],
        color="#2f855a",
        linewidth=2.2,
        transform=ax_header.transAxes,
        clip_on=False,
    )

    # NDVI panel
    _style_axis(
        ax_ndvi,
        "Sentinel-2 NDVI (field-masked scene means)",
        f"Observed scenes only · {ndvi_summary['in_season_scene_count']} scenes · "
        f"min valid {ndvi_summary['min_valid_fraction']:.1%}",
    )
    ax_ndvi.plot(
        in_season["date"],
        in_season["mean_ndvi"],
        color="#2f855a",
        linestyle="--",
        linewidth=1.25,
        alpha=0.65,
        zorder=2,
        label="Observed scene mean (dashed = connects observations)",
    )
    ax_ndvi.scatter(
        in_season["date"],
        in_season["mean_ndvi"],
        s=58,
        color="#2f855a",
        edgecolor="#ffffff",
        linewidth=1.1,
        zorder=4,
        label="Observed Sentinel scene",
    )
    ndvi_min = float(in_season["mean_ndvi"].min())
    ndvi_max = float(in_season["mean_ndvi"].max())
    ndvi_y_bottom = min(SHARED_NDVI_Y_MIN, ndvi_min - 0.06)
    ndvi_y_top = max(SHARED_NDVI_Y_MAX, ndvi_max + 0.08)
    ax_ndvi.set_ylim(ndvi_y_bottom, ndvi_y_top)
    for idx, row in in_season.iterrows():
        if bool(row["is_peak"]):
            continue
        value = float(row["mean_ndvi"])
        if ndvi_y_top - value < 0.10:
            offset = -18
            va = "top"
        else:
            offset = 11
            va = "bottom"
        ax_ndvi.annotate(
            f"{value:.2f}",
            xy=(row["date"], value),
            xytext=(0, offset),
            textcoords="offset points",
            ha="center",
            va=va,
            fontsize=8.6,
            color="#22543d",
            fontweight="bold",
            zorder=6,
        )
    peak = in_season[in_season["is_peak"]].iloc[0]
    ax_ndvi.scatter(
        [peak["date"]],
        [peak["mean_ndvi"]],
        marker="*",
        s=260,
        color="#d69e2e",
        edgecolor="#744210",
        linewidth=0.9,
        zorder=5,
    )
    ax_ndvi.annotate(
        f"Observed peak {peak['mean_ndvi']:.2f}\n{_short_date(peak['date'])}",
        xy=(peak["date"], peak["mean_ndvi"]),
        xytext=(16, -44),
        textcoords="offset points",
        ha="left",
        va="top",
        fontsize=9.0,
        fontweight="bold",
        color="#744210",
        bbox={"boxstyle": "round,pad=0.3", "facecolor": "#fffaf0", "edgecolor": "#d69e2e", "alpha": 0.95},
        arrowprops={"arrowstyle": "-", "color": "#b7791f", "linewidth": 0.9},
        zorder=7,
    )
    largest_increase = ndvi_summary.get("largest_increase")
    if largest_increase and largest_increase["delta"] >= NDVI_CHANGE_THRESHOLD:
        from_date = pd.Timestamp(largest_increase["from_date"])
        to_date = pd.Timestamp(largest_increase["to_date"])
        from_val = float(in_season.loc[in_season["date"] == from_date, "mean_ndvi"].iloc[0])
        to_val = float(in_season.loc[in_season["date"] == to_date, "mean_ndvi"].iloc[0])
        mid_date = from_date + (to_date - from_date) / 2
        mid_val = (from_val + to_val) / 2
        ax_ndvi.annotate(
            f"Largest observed increase\n+{largest_increase['delta']:.2f} "
            f"({_short_date(from_date)}→{_short_date(to_date)})",
            xy=(mid_date, mid_val),
            xytext=(-6, 34),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=8.4,
            color="#22543d",
            bbox={"boxstyle": "round,pad=0.25", "facecolor": "#f0fff4", "edgecolor": "#9ae6b4", "alpha": 0.92},
            arrowprops={"arrowstyle": "-", "color": "#38a169", "linewidth": 0.8},
            zorder=6,
        )
    ax_ndvi.set_ylabel("Mean NDVI", fontsize=10.2, color="#2d3748")
    ax_ndvi.legend(
        loc="upper left",
        bbox_to_anchor=(0.0, 0.92),
        fontsize=7.8,
        frameon=True,
        facecolor="#ffffff",
        edgecolor="#e2e8f0",
        framealpha=0.9,
    )

    # Precipitation panel
    _style_axis(
        ax_precip,
        "Daily precipitation (NASA POWER PRECTOTCORR)",
        f"Season total {weather_summary['precip_total_mm']:,.1f} mm · "
        f"{weather_summary['heavy_precip_days']} days ≥{HEAVY_PRECIPITATION_MM:.0f} mm",
    )
    bar_colors = [
        "#2b6cb0" if value >= HEAVY_PRECIPITATION_MM else "#90cdf4"
        for value in season["PRECTOTCORR"]
    ]
    ax_precip.bar(
        season["date"],
        season["PRECTOTCORR"],
        width=1.0,
        color=bar_colors,
        edgecolor="none",
        linewidth=0,
        zorder=3,
    )
    max_precip = float(season["PRECTOTCORR"].max())
    ax_precip.set_ylim(0, max(max_precip * 1.55, SHARED_PRECIP_Y_TOP))
    heavy_events = sorted(
        (item for item in events if item["event_type"] == "heavy_precipitation"),
        key=lambda item: item["date"],
    )
    # Stagger labels across two rows in the upper panel so close heavy-rain
    # dates do not overlap each other, the subtitle box, or the NDVI panel.
    row_last_x = {0: -1.0, 1: -1.0}
    row_y = {0: 0.78, 1: 0.55}
    min_spacing = 0.075
    season_days = max((end - start).days, 1)
    for event in heavy_events:
        event_date = pd.Timestamp(event["date"])
        value = float(event["value"])
        x_frac = float((event_date - start).days) / season_days
        x_frac = min(max(x_frac, 0.06), 0.94)
        chosen_row = next(
            (row for row in (0, 1) if x_frac - row_last_x[row] >= min_spacing),
            min(row_last_x, key=lambda row: row_last_x[row]),
        )
        row_last_x[chosen_row] = x_frac
        ax_precip.annotate(
            f"{_short_date(event_date)}\n{value:.1f} mm",
            xy=(event_date, value),
            xytext=(x_frac, row_y[chosen_row]),
            textcoords="axes fraction",
            ha="center",
            va="center",
            fontsize=8.6,
            color="#1a365d",
            fontweight="bold",
            bbox={"boxstyle": "round,pad=0.25", "facecolor": "#ebf8ff", "edgecolor": "#90cdf4", "alpha": 0.95},
            arrowprops={"arrowstyle": "-", "color": "#2b6cb0", "linewidth": 0.9},
            zorder=6,
        )
    ax_precip.set_ylabel("mm/day", fontsize=10.2, color="#2d3748")

    # Temperature panel
    _style_axis(
        ax_temp,
        "Temperature and extremes (daily Tmax / Tmin)",
        f"{weather_summary['hot_days_ge_30c']} days ≥{HOT_DAY_C:.0f}°C · "
        f"{weather_summary['extreme_heat_days_ge_35c']} ≥{EXTREME_HEAT_C:.0f}°C · "
        f"{weather_summary['frost_days_le_0c']} frost days",
    )
    ax_temp.fill_between(
        season["date"],
        season["T2M_MIN"],
        season["T2M_MAX"],
        color="#fbd38d",
        alpha=0.28,
        linewidth=0,
        zorder=1,
    )
    ax_temp.plot(season["date"], season["T2M_MAX"], color="#c53030", linewidth=1.35, label="Tmax", zorder=3)
    ax_temp.plot(season["date"], season["T2M_MIN"], color="#2b6cb0", linewidth=1.35, label="Tmin", zorder=3)
    ax_temp.plot(
        season["date"],
        season["T2M"],
        color="#4a5568",
        linewidth=0.85,
        linestyle=":",
        alpha=0.8,
        label="Tmean",
        zorder=2,
    )
    for threshold, color, label in [
        (FROST_C, "#2b6cb0", "0°C frost"),
        (HOT_DAY_C, "#dd6b20", "30°C hot"),
        (EXTREME_HEAT_C, "#c53030", "35°C extreme"),
    ]:
        ax_temp.axhline(threshold, color=color, linestyle="--", linewidth=0.8, alpha=0.55, zorder=0)
    frost = season[season["frost"]]
    if not frost.empty:
        ax_temp.scatter(
            frost["date"],
            frost["T2M_MIN"],
            s=22,
            color="#2b6cb0",
            edgecolor="#ffffff",
            linewidth=0.5,
            zorder=5,
            label="Frost day",
        )
    extreme = season[season["extreme_heat"]]
    if not extreme.empty:
        ax_temp.scatter(
            extreme["date"],
            extreme["T2M_MAX"],
            s=24,
            color="#c53030",
            edgecolor="#ffffff",
            linewidth=0.5,
            zorder=5,
            label="Extreme heat day",
        )
    hottest_date = pd.Timestamp(weather_summary["hottest_day_date"])
    hottest_val = float(weather_summary["hottest_day_max_c"])
    ax_temp.annotate(
        f"Hottest {hottest_val:.1f}°C\n{_short_date(hottest_date)}",
        xy=(hottest_date, hottest_val),
        xytext=(0.42, 0.88),
        textcoords="axes fraction",
        ha="center",
        va="center",
        fontsize=8.8,
        fontweight="bold",
        color="#742a2a",
        bbox={"boxstyle": "round,pad=0.28", "facecolor": "#fff5f5", "edgecolor": "#feb2b2", "alpha": 0.95},
        arrowprops={"arrowstyle": "-", "color": "#c53030", "linewidth": 0.9},
        zorder=7,
    )
    if int(weather_summary["frost_days_le_0c"]) > 0:
        min_date = pd.Timestamp(weather_summary["min_temp_date"])
        min_val = float(weather_summary["min_temp_c"])
        frost_note = (
            f"{weather_summary['frost_days_le_0c']} frost days\n"
            f"min {min_val:.1f}°C {_short_date(min_date)}"
        )
        ax_temp.annotate(
            frost_note,
            xy=(min_date, min_val),
            xytext=(0.015, 0.965),
            textcoords="axes fraction",
            ha="left",
            va="top",
            fontsize=8.4,
            color="#1a365d",
            bbox={"boxstyle": "round,pad=0.25", "facecolor": "#ebf8ff", "edgecolor": "#90cdf4", "alpha": 0.95},
            arrowprops={
                "arrowstyle": "-",
                "color": "#2b6cb0",
                "linewidth": 0.8,
                "connectionstyle": "arc3,rad=0.18",
            },
            zorder=7,
        )
    ax_temp.set_ylabel("Temperature (°C)", fontsize=10.2, color="#2d3748")
    temp_min = float(season["T2M_MIN"].min())
    temp_max = float(season["T2M_MAX"].max())
    ax_temp.set_ylim(
        min(temp_min - 4.0, SHARED_TEMP_Y_MIN),
        max(temp_max + 12.0, SHARED_TEMP_Y_MAX),
    )
    ax_temp.legend(
        loc="lower right",
        ncol=2,
        fontsize=7.6,
        frameon=True,
        facecolor="#ffffff",
        edgecolor="#e2e8f0",
        framealpha=0.92,
    )

    # GDD panel
    _style_axis(
        ax_gdd,
        "Cumulative growing degree days (GDD)",
        f"Total {weather_summary['gdd_total_c_day']:,.1f} °C-day · "
        f"base 10°C · 30°C mean cap",
    )
    ax_gdd.fill_between(
        season["date"],
        0,
        season["gdd_cumulative_c_day"],
        color="#9ae6b4",
        alpha=0.28,
        linewidth=0,
        zorder=1,
    )
    ax_gdd.plot(
        season["date"],
        season["gdd_cumulative_c_day"],
        color="#276749",
        linewidth=2.0,
        zorder=3,
    )
    milestone_events = [item for item in events if item["event_type"] == "gdd_milestone"]
    for idx, event in enumerate(milestone_events):
        event_date = pd.Timestamp(event["date"])
        value = float(event["value"])
        threshold = float(event["threshold"])
        offsets = [(-22, 22), (-36, -34), (12, 22)]
        xoff, yoff = offsets[idx % len(offsets)]
        ax_gdd.scatter(
            [event_date],
            [value],
            s=46,
            color="#d69e2e",
            edgecolor="#744210",
            linewidth=0.7,
            zorder=5,
        )
        ax_gdd.annotate(
            f"{threshold:,.0f} °C-day\n{_short_date(event_date)}",
            xy=(event_date, value),
            xytext=(xoff, yoff),
            textcoords="offset points",
            ha="center",
            va="bottom" if yoff >= 0 else "top",
            fontsize=8.6,
            fontweight="bold",
            color="#744210",
            bbox={"boxstyle": "round,pad=0.25", "facecolor": "#fffaf0", "edgecolor": "#d69e2e", "alpha": 0.95},
            arrowprops={"arrowstyle": "-", "color": "#b7791f", "linewidth": 0.8},
            zorder=6,
        )
    ax_gdd.text(
        end - pd.Timedelta(days=12),
        float(weather_summary["gdd_total_c_day"]) * 0.80,
        f"Season total\n{weather_summary['gdd_total_c_day']:,.1f} °C-day",
        ha="right",
        va="center",
        fontsize=9.2,
        fontweight="bold",
        color="#22543d",
        bbox={"boxstyle": "round,pad=0.25", "facecolor": "#f0fff4", "edgecolor": "#9ae6b4", "alpha": 0.95},
        zorder=6,
    )
    ax_gdd.set_ylabel("Cumulative GDD (°C-day)", fontsize=10.2, color="#2d3748")
    ax_gdd.set_ylim(0, max(float(weather_summary["gdd_total_c_day"]) * 1.18, SHARED_GDD_Y_TOP))
    ax_gdd.set_xlabel("Growing-season date (shared axis across all four panels)", fontsize=10.2, color="#2d3748")

    for ax in (ax_ndvi, ax_precip, ax_temp, ax_gdd):
        _format_month_axis(ax, year)
    for ax in (ax_ndvi, ax_precip, ax_temp):
        ax.tick_params(labelbottom=False)

    # Footer: generated caption and methods/limitations
    wrapped_caption = textwrap.fill(caption, width=142)
    ax_footer.text(
        0.0,
        0.99,
        "GENERATED CAPTION",
        transform=ax_footer.transAxes,
        ha="left",
        va="top",
        fontsize=8.8,
        fontweight="bold",
        color="#2d3748",
    )
    ax_footer.text(
        0.0,
        0.87,
        wrapped_caption,
        transform=ax_footer.transAxes,
        ha="left",
        va="top",
        fontsize=9.8,
        color="#1a202c",
        linespacing=1.35,
        bbox={
            "boxstyle": "round,pad=0.55",
            "facecolor": "#ffffff",
            "edgecolor": "#cbd5e0",
            "linewidth": 0.8,
        },
    )
    footnote = (
        f"Growing season: {growing_season_label()}, {year}. "
        f"GDD = max(0, min((Tmax + Tmin)/2, 30°C) − 10°C), summed daily. "
        f"Events: precipitation ≥{HEAVY_PRECIPITATION_MM:.0f} mm; Tmax ≥{HOT_DAY_C:.0f}°C "
        f"(extreme ≥{EXTREME_HEAT_C:.0f}°C); Tmin ≤{FROST_C:.0f}°C; NDVI change "
        f"≥+{NDVI_CHANGE_THRESHOLD:.2f}/≤−{NDVI_CHANGE_THRESHOLD:.2f} between consecutive scenes; "
        f"GDD milestones {', '.join(f'{m:,.0f}' for m in GDD_MILESTONES_C_DAY)} °C-day. "
        "Sentinel-2 points are actual acquisition dates; the dashed line connects observations and "
        "does not interpolate daily NDVI. Weather is NASA POWER grid-cell data, not field-measured. "
        "Caption is descriptive and does not imply causation or management outcomes."
    )
    ax_footer.text(
        0.0,
        0.075,
        textwrap.fill(footnote, width=172),
        transform=ax_footer.transAxes,
        ha="left",
        va="bottom",
        fontsize=7.8,
        color="#4a5568",
        linespacing=1.3,
    )

    fig.savefig(
        output_path,
        dpi=dpi,
        facecolor=fig.get_facecolor(),
        metadata={"Software": "My Farm Advisor field-season-dashboard"},
    )

    panel_xlims = [
        [float(value) for value in ax.get_xlim()]
        for ax in (ax_ndvi, ax_precip, ax_temp, ax_gdd)
    ]
    panels_aligned = all(
        abs(lim[0] - panel_xlims[0][0]) <= 1e-9 and abs(lim[1] - panel_xlims[0][1]) <= 1e-9
        for lim in panel_xlims
    )
    plt.close(fig)
    return {
        "panel_xlims": panel_xlims,
        "panels_aligned": panels_aligned,
        "output_path": str(output_path),
        "dpi": dpi,
    }
