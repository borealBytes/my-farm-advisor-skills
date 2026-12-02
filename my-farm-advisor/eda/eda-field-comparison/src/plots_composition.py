"""B2: farm-year crop composition and minor-class share from CDL."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from .derive import crop_composition_summary, crop_composition_table
from .load import FarmData
from .style import (
    CROP_ORDER,
    UNMAPPED_COLOR,
    UNMAPPED_LABEL,
    add_figure_footer,
    add_figure_header,
    crop_color,
    save_figure,
    text_color_for,
    plt,
)


def _composition_tables(
    farms: dict[str, FarmData],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    composition_parts: list[pd.DataFrame] = []
    for farm in farms.values():
        composition_parts.append(
            crop_composition_table(
                farm.cdl,
                farm.boundary,
                farm=farm.key,
                state=farm.state,
                label=farm.label,
            )
        )
    composition = pd.concat(composition_parts, ignore_index=True)
    summary = crop_composition_summary(composition)
    return composition, summary


def plot_b2(
    farms: dict[str, FarmData],
    years: list[int],
    out_png: Path,
    composition_path: Path,
    summary_path: Path,
) -> dict[str, Path]:
    """Render area-weighted crop composition and minor-class share by farm-year."""
    composition, summary = _composition_tables(farms)
    present = set(composition["crop_name"])
    extra = sorted(present - set(CROP_ORDER) - {UNMAPPED_LABEL})
    classes = [crop for crop in CROP_ORDER if crop in present] + extra
    if UNMAPPED_LABEL in present:
        classes.append(UNMAPPED_LABEL)
    color_lookup = {
        crop: UNMAPPED_COLOR if crop == UNMAPPED_LABEL else crop_color(crop)
        for crop in classes
    }

    figure = plt.figure(figsize=(16.4, 8.8))
    grid = figure.add_gridspec(
        2,
        6,
        height_ratios=[2.15, 1.05],
        hspace=0.52,
        wspace=0.95,
    )
    figure.subplots_adjust(left=0.06, right=0.985, top=0.80, bottom=0.235)
    top_axes = [
        figure.add_subplot(grid[0, 0:2]),
        figure.add_subplot(grid[0, 2:4]),
        figure.add_subplot(grid[0, 4:6]),
    ]
    minor_ax = figure.add_subplot(grid[1, 0:3])
    unmapped_ax = figure.add_subplot(grid[1, 3:6])

    for ax, farm in zip(top_axes, farms.values()):
        sub = composition[composition["farm"] == farm.key]
        pivot = (
            sub.pivot_table(
                index="year",
                columns="crop_name",
                values="share_of_field_area_pct",
                fill_value=0.0,
            )
            .reindex(index=years, columns=classes, fill_value=0.0)
        )
        bottom = np.zeros(len(years), dtype=float)
        for crop in classes:
            values = pivot[crop].to_numpy(dtype=float)
            ax.bar(
                years,
                values,
                bottom=bottom,
                width=0.70,
                color=color_lookup[crop],
                edgecolor="white",
                linewidth=0.55,
                zorder=3,
            )
            if crop in {"Corn", "Soybeans"}:
                for year, value, base in zip(years, values, bottom):
                    if value >= 7.0:
                        ax.text(
                            year,
                            base + value / 2.0,
                            f"{value:.0f}%",
                            ha="center",
                            va="center",
                            fontsize=7.2,
                            fontweight="bold",
                            color=text_color_for(color_lookup[crop]),
                            zorder=6,
                        )
            bottom += values

        corn = summary[summary["farm"] == farm.key]["corn_share_pct"]
        soy = summary[summary["farm"] == farm.key]["soybean_share_pct"]
        ax.set_title(
            f"{farm.label} · {farm.county} County\n"
            f"Corn {corn.min():.0f}–{corn.max():.0f}% · "
            f"Soy {soy.min():.0f}–{soy.max():.0f}%",
            fontsize=9.4,
            pad=8,
        )
        ax.set_xticks(years)
        ax.set_xticklabels([str(year) for year in years], fontsize=8.0)
        ax.set_ylim(0, 100)
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.set_ylabel("Share of field area (%)", fontsize=8.4)
        ax.grid(axis="y", color="#E8E8E8", linewidth=0.7, zorder=0)
        ax.tick_params(axis="x", length=0)

    for ax, metric, title in (
        (minor_ax, "minor_crop_share_pct", "Minor crop classes"),
        (unmapped_ax, "unmapped_share_pct", "Unmapped / No Data"),
    ):
        for farm in farms.values():
            sub = summary[summary["farm"] == farm.key].sort_values("year")
            ax.plot(
                sub["year"],
                sub[metric],
                color=farm.color,
                linewidth=1.8,
                marker="o",
                markersize=5.2,
                markeredgecolor="white",
                markeredgewidth=0.7,
                zorder=3,
            )
        ax.set_title(title, fontsize=9.0)
        ax.set_xticks(years)
        ax.set_xticklabels([str(year) for year in years], fontsize=7.8)
        ax.set_ylim(bottom=0)
        ax.set_ylabel("Share of field area (%)", fontsize=7.8)
        ax.grid(axis="y", color="#E8E8E8", linewidth=0.7, zorder=0)
        ax.tick_params(axis="x", length=0)
        ax.tick_params(axis="y", labelsize=7.2)

    farm_handles = [
        Line2D(
            [0],
            [0],
            color=farm.color,
            linewidth=2.0,
            marker="o",
            markersize=4.8,
            label=farm.label,
        )
        for farm in farms.values()
    ]
    minor_ax.legend(
        handles=farm_handles,
        frameon=False,
        fontsize=7.2,
        loc="upper right",
        ncol=1,
    )

    crop_handles = [
        Patch(
            facecolor=color_lookup[crop],
            edgecolor="#333333" if crop != UNMAPPED_LABEL else "#777777",
            label=crop,
        )
        for crop in classes
    ]
    figure.legend(
        handles=crop_handles,
        loc="lower center",
        ncol=5,
        frameon=False,
        bbox_to_anchor=(0.5, 0.070),
        fontsize=7.7,
        columnspacing=1.5,
        title="CDL class (area-weighted)",
        title_fontsize=7.8,
    )
    add_figure_header(
        figure,
        "B2 — Farm-year crop composition, 2019–2023",
        "Area-weighted CDL composition of the 10 sampled fields · minor crop share excludes corn, soybeans, "
        "and unmapped area",
    )
    add_figure_footer(
        figure,
        "Class area = field area × CDL pixel share; shares use total selected-field area as the denominator, so "
        "Unmapped / No Data is the remainder to 100%. CDL is a classification product, not ground truth, and "
        "0–5.7% of pixels are unmapped. Minor classes include edge and rotation crops; 2024/2025 are not used.",
    )

    save_figure(figure, out_png)
    composition_path.parent.mkdir(parents=True, exist_ok=True)
    composition.to_csv(composition_path, index=False)
    summary.to_csv(summary_path, index=False)
    return {
        "figure": out_png,
        "composition": composition_path,
        "summary": summary_path,
    }
