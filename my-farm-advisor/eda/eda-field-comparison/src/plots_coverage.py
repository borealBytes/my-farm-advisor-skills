"""A3: selected fields versus the eligible CSB size-quintile pool."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.lines import Line2D

from .derive import eligible_quintile_table, selected_field_table
from .load import FarmData
from .style import (
    add_figure_footer,
    add_figure_header,
    crop_color,
    save_figure,
    plt,
)

CROPS = ("Corn", "Soybeans")
QUINTILE_OFFSETS = {
    1: -0.30,
    2: -0.15,
    3: 0.00,
    4: 0.15,
    5: 0.30,
}
EXISTING_Y = 5.55


def _coverage_tables(
    farms: dict[str, FarmData],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    quintile_parts: list[pd.DataFrame] = []
    selected_parts: list[pd.DataFrame] = []
    for farm in farms.values():
        quintile_parts.append(
            eligible_quintile_table(
                farm.selection,
                farm=farm.key,
                state=farm.state,
                label=farm.label,
            )
        )
        selected_parts.append(
            selected_field_table(
                farm.boundary,
                farm.selection,
                farm=farm.key,
                state=farm.state,
                label=farm.label,
            )
        )
    return (
        pd.concat(quintile_parts, ignore_index=True),
        pd.concat(selected_parts, ignore_index=True),
    )


def plot_a3(
    farms: dict[str, FarmData],
    out_png: Path,
    quintile_path: Path,
    selected_path: Path,
) -> dict[str, Path]:
    """Render eligible size spans and sampled fields for each crop and farm."""
    quintiles, selected = _coverage_tables(farms)

    figure, axes = plt.subplots(2, 3, figsize=(16.4, 8.4), sharex=True)
    figure.subplots_adjust(
        left=0.065, right=0.985, top=0.80, bottom=0.16, hspace=0.38, wspace=0.18
    )

    x_max = float(selected["area_ha"].max()) * 1.16
    for column, farm in enumerate(farms.values()):
        for row, crop in enumerate(CROPS):
            ax = axes[row, column]
            eligible = quintiles[
                (quintiles["farm"] == farm.key) & (quintiles["crop"] == crop)
            ].sort_values("quintile")
            sampled = selected[
                (selected["farm"] == farm.key) & (selected["crop"] == crop)
            ].copy()
            new = sampled[sampled["selection_origin"] == "new"]
            existing = sampled[sampled["selection_origin"] == "existing"]

            for _, item in eligible.iterrows():
                q = int(item["quintile"])
                y = q - 1 + QUINTILE_OFFSETS[q]
                ax.hlines(
                    y,
                    item["min_area_ha"],
                    item["max_area_ha"],
                    color=crop_color(crop),
                    linewidth=9.5,
                    alpha=0.24,
                    zorder=2,
                )
                ax.text(
                    item["max_area_ha"] + x_max * 0.012,
                    y,
                    f"n={int(item['eligible_count'])}",
                    ha="left",
                    va="center",
                    fontsize=6.2,
                    color="#555555",
                    zorder=4,
                )

            for index, (_, item) in enumerate(new.iterrows()):
                q = int(item["assigned_quintile"])
                y = q - 1 + QUINTILE_OFFSETS[q] + (0.05 if index % 2 else -0.05)
                ax.scatter(
                    item["area_ha"],
                    y,
                    s=58,
                    color=crop_color(crop),
                    edgecolor="#111111",
                    linewidth=0.8,
                    zorder=8,
                )
                ax.annotate(
                    str(item["field_id"]),
                    xy=(item["area_ha"], y),
                    xytext=(4, 6 if index % 2 else -8),
                    textcoords="offset points",
                    fontsize=6.2,
                    color="#111111",
                    zorder=9,
                )

            existing_offsets = (
                np.linspace(-0.32, 0.32, len(existing))
                if len(existing) > 1
                else [0.0]
            )
            for index, (_, item) in enumerate(existing.iterrows()):
                y = EXISTING_Y + float(existing_offsets[index])
                ax.scatter(
                    item["area_ha"],
                    y,
                    s=58,
                    facecolor="white",
                    edgecolor="#111111",
                    linewidth=1.0,
                    zorder=8,
                )
                ax.annotate(
                    str(item["field_id"]),
                    xy=(item["area_ha"], y),
                    xytext=(5, 0),
                    textcoords="offset points",
                    va="center",
                    fontsize=6.2,
                    color="#111111",
                    zorder=9,
                )

            eligible_total = int(eligible["eligible_total"].iloc[0])
            ax.set_title(
                f"{farm.state} · {crop}\n"
                f"eligible {eligible_total:,} · new {len(new)} · existing {len(existing)}",
                fontsize=9.0,
                pad=7,
            )
            ax.set_yticks(list(range(5)) + [EXISTING_Y])
            ax.set_yticklabels(
                ["Q1", "Q2", "Q3", "Q4", "Q5", "Existing"], fontsize=7.2
            )
            ax.set_ylim(EXISTING_Y + 0.78, -0.75)
            ax.set_xlim(0, x_max)
            ax.grid(axis="x", color="#E8E8E8", linewidth=0.6, zorder=0)
            ax.axhline(4.72, color="#999999", linewidth=0.8, zorder=1)
            ax.tick_params(axis="x", labelsize=7.2)
            ax.tick_params(axis="y", length=0)
            if row == 1:
                ax.set_xlabel("Field area (ha)", fontsize=8.2)
            if column == 0:
                ax.set_ylabel("Eligible size quintile", fontsize=8.0)

    handles = [
        Line2D(
            [0],
            [0],
            color="#8C8C8C",
            linewidth=7,
            alpha=0.35,
            label="Eligible pool range within a size quintile",
        ),
        Line2D(
            [0],
            [0],
            marker="o",
            color="none",
            markerfacecolor="#777777",
            markeredgecolor="#111111",
            markersize=7,
            label="New field drawn from the eligible pool",
        ),
        Line2D(
            [0],
            [0],
            marker="o",
            color="none",
            markerfacecolor="white",
            markeredgecolor="#111111",
            markersize=7,
            label="Pre-existing field (not in eligible pool)",
        ),
    ]
    figure.legend(
        handles=handles,
        loc="lower center",
        ncol=3,
        frameon=False,
        bbox_to_anchor=(0.5, 0.065),
        fontsize=7.8,
        columnspacing=1.8,
    )
    add_figure_header(
        figure,
        "A3 — Selected vs eligible sample coverage",
        "Eligible CSB pool by crop and size quintile · filled = new field drawn from pool · "
        "open = pre-existing retained field",
    )
    add_figure_footer(
        figure,
        "Eligible counts and area ranges come from the existing `csb_farm_expansion.json` diagnostics; individual "
        "eligible geometries are not read. The five pre-existing fields were retained, not sampled from the eligible "
        "pool. The design is purposive and stratified by size quintile, not a random sample; no population inference is made.",
    )

    save_figure(figure, out_png)
    quintile_path.parent.mkdir(parents=True, exist_ok=True)
    quintiles.to_csv(quintile_path, index=False)
    selected.to_csv(selected_path, index=False)
    return {
        "figure": out_png,
        "eligible_quintiles": quintile_path,
        "selected_fields": selected_path,
    }
