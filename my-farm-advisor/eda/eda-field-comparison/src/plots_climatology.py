"""C1: monthly temperature and precipitation climatology by farm."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .derive import monthly_cell_year_metrics, monthly_climatology
from .load import FarmData
from .style import (
    MONTH_ABBR,
    add_figure_footer,
    add_figure_header,
    save_figure,
    plt,
)


def _climatology_tables(farms: dict[str, FarmData]) -> pd.DataFrame:
    parts: list[pd.DataFrame] = []
    for farm in farms.values():
        parts.append(
            monthly_cell_year_metrics(
                farm.weather,
                farm=farm.key,
                state=farm.state,
                label=farm.label,
            )
        )
    cell_month = pd.concat(parts, ignore_index=True)
    return monthly_climatology(cell_month)


def plot_c1(
    farms: dict[str, FarmData],
    out_png: Path,
    table_path: Path,
) -> dict[str, Path]:
    """Render monthly farm envelopes for temperature and precipitation."""
    table = _climatology_tables(farms)
    months = np.arange(1, 13)

    figure, (temp_ax, precip_ax) = plt.subplots(
        2, 1, figsize=(15.8, 7.6), sharex=True
    )
    figure.subplots_adjust(left=0.075, right=0.985, top=0.81, bottom=0.20)

    for farm in farms.values():
        sub = table[table["farm"] == farm.key].sort_values("month")
        temp = sub.set_index("month").reindex(months)
        precip = sub.set_index("month").reindex(months)

        temp_ax.fill_between(
            months,
            temp["min_t2m_c"],
            temp["max_t2m_c"],
            color=farm.color,
            alpha=0.12,
            linewidth=0,
            zorder=1,
        )
        temp_ax.plot(
            months,
            temp["mean_t2m_c"],
            color=farm.color,
            linewidth=1.9,
            marker="o",
            markersize=4.2,
            markeredgecolor="white",
            markeredgewidth=0.6,
            label=farm.label,
            zorder=3,
        )

        precip_ax.fill_between(
            months,
            precip["min_precip_mm"],
            precip["max_precip_mm"],
            color=farm.color,
            alpha=0.11,
            linewidth=0,
            zorder=1,
        )
        precip_ax.plot(
            months,
            precip["mean_precip_mm"],
            color=farm.color,
            linewidth=1.9,
            marker="o",
            markersize=4.2,
            markeredgecolor="white",
            markeredgewidth=0.6,
            zorder=3,
        )

    for ax in (temp_ax, precip_ax):
        ax.axvspan(3.5, 9.5, color="#F3E8C8", alpha=0.32, zorder=0)
        ax.grid(color="#E8E8E8", linewidth=0.7, zorder=0)
        ax.set_xlim(0.6, 12.4)
        ax.set_xticks(months)
        ax.set_xticklabels(MONTH_ABBR, fontsize=8.2)
        ax.text(
            6.5,
            0.965,
            "Apr–Sep growing season",
            transform=ax.get_xaxis_transform(),
            ha="center",
            va="top",
            fontsize=7.2,
            color="#7A6A3A",
        )

    temp_ax.axhline(0.0, color="#777777", linewidth=0.8, linestyle=(0, (4, 3)))
    temp_ax.set_ylabel("Monthly mean T2M (°C)", fontsize=9.2)
    temp_ax.set_title("Temperature envelope", fontsize=9.6, loc="left", pad=7)

    precip_ax.set_ylabel("Monthly precipitation (mm)", fontsize=9.2)
    precip_ax.set_xlabel("Month", fontsize=9.0)
    precip_ax.set_title("Precipitation envelope", fontsize=9.6, loc="left", pad=7)
    precip_ax.set_ylim(bottom=0)

    figure.legend(
        handles=[
            plt.Line2D(
                [0],
                [0],
                color=farm.color,
                linewidth=2.0,
                marker="o",
                markersize=4.5,
                label=farm.label,
            )
            for farm in farms.values()
        ],
        loc="lower center",
        ncol=3,
        frameon=False,
        bbox_to_anchor=(0.5, 0.072),
        fontsize=8.3,
        title="Line = farm mean across POWER cell-years · band = observed min–max",
        title_fontsize=7.8,
    )
    add_figure_header(
        figure,
        "C1 — Seasonal climatology, 2021–2025",
        "Monthly mean temperature and monthly precipitation · lines are farm means across POWER cell-years · "
        "bands are observed min–max",
    )
    add_figure_footer(
        figure,
        "Daily NASA POWER values are collapsed to distinct 0.5° × 0.625° cells before aggregation. IL contributes "
        "five cell-years, IA and NE contribute ten each. Bands are observed ranges, not confidence intervals, and the "
        "period covers 2021–2025 only.",
    )

    save_figure(figure, out_png)
    table_path.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(table_path, index=False)
    return {"figure": out_png, "table": table_path}
