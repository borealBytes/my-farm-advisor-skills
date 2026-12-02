"""A1: field-size distributions by farm and boundary crop."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .derive import field_size_table
from .load import FarmData
from .style import (
    CROP_ORDER,
    add_figure_footer,
    add_figure_header,
    crop_color,
    crop_legend_handles,
    save_figure,
    plt,
)


def _size_tables(farms: dict[str, FarmData]) -> pd.DataFrame:
    parts = [
        field_size_table(
            farm.boundary,
            farm=farm.key,
            state=farm.state,
            label=farm.label,
        )
        for farm in farms.values()
    ]
    return pd.concat(parts, ignore_index=True)


def plot_a1(
    farms: dict[str, FarmData],
    out_png: Path,
    table_path: Path,
) -> dict[str, Path]:
    """Render sorted field-area bars for each farm and write the size table."""
    table = _size_tables(farms)
    x_max = float(table["area_ha"].max()) * 1.22

    figure, axes = plt.subplots(1, len(farms), figsize=(15.8, 6.4), sharex=True)
    if len(farms) == 1:
        axes = np.asarray([axes])
    figure.subplots_adjust(
        left=0.065, right=0.985, top=0.80, bottom=0.21, wspace=0.22
    )

    for ax, farm in zip(axes, farms.values()):
        sub = table[table["farm"] == farm.key].sort_values(
            ["area_ha", "field_id"], ascending=[False, True]
        )
        y = np.arange(len(sub))
        bars = ax.barh(
            y,
            sub["area_ha"],
            color=[crop_color(str(crop)) for crop in sub["crop"]],
            edgecolor="white",
            linewidth=0.9,
            height=0.72,
            zorder=3,
        )
        for bar, area in zip(bars, sub["area_ha"]):
            ax.text(
                bar.get_width() + x_max * 0.012,
                bar.get_y() + bar.get_height() / 2.0,
                f"{area:.0f} ha",
                ha="left",
                va="center",
                fontsize=7.1,
                color="#222222",
            )
        median = float(sub["farm_median_ha"].iloc[0])
        ax.axvline(
            median,
            color="#333333",
            linewidth=1.0,
            linestyle=(0, (4, 3)),
            zorder=5,
        )
        ax.text(
            median + x_max * 0.01,
            -0.55,
            f"median {median:.0f} ha",
            fontsize=7.2,
            color="#333333",
            va="top",
        )

        total = float(sub["farm_total_ha"].iloc[0])
        min_ha = float(sub["farm_min_ha"].iloc[0])
        max_ha = float(sub["farm_max_ha"].iloc[0])
        ax.set_title(
            f"{farm.label} · {farm.county} County\n"
            f"{len(sub)} fields · {total:,.0f} ha total · "
            f"{min_ha:.0f}–{max_ha:.0f} ha",
            fontsize=9.4,
            pad=8,
        )
        ax.set_yticks(y)
        ax.set_yticklabels(sub["field_id"], fontsize=7.6)
        ax.set_ylim(len(sub) - 0.5, -0.65)
        ax.set_xlim(0, x_max)
        ax.grid(axis="x", color="#E6E6E6", linewidth=0.7, zorder=0)
        ax.tick_params(axis="x", labelsize=7.5)
        ax.tick_params(axis="y", length=0)

    classes = [crop for crop in CROP_ORDER if crop in set(table["crop"])]
    figure.supxlabel(
        "Field area (ha, CSB boundary attribute)",
        x=0.5,
        y=0.135,
        fontsize=8.6,
    )
    figure.legend(
        handles=crop_legend_handles(classes),
        loc="lower center",
        ncol=len(classes),
        frameon=False,
        bbox_to_anchor=(0.5, 0.035),
        fontsize=8.2,
        title="Boundary crop class",
        title_fontsize=8.2,
        columnspacing=1.8,
    )
    add_figure_header(
        figure,
        "A1 — Field-size distribution",
        "Bars are sorted by field area within each farm · 5 Corn + 5 Soybeans per farm · "
        "true areas from CSB boundary attributes",
    )
    add_figure_footer(
        figure,
        "Area is the CSB `area_ha_est` attribute; it matches projected geometry within 0.2% on all 30 fields. "
        "The sample is purposive (minimum 40 ha, in-county, non-overlapping, ≥1 km spacing), so these distributions "
        "describe the selected fields, not the county field population.",
    )

    save_figure(figure, out_png)
    table_path.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(table_path, index=False)
    return {"figure": out_png, "table": table_path}
