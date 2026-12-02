"""C2: growing-season distributions and separation of POWER grid cells."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .derive import growing_season_cell_summary, growing_season_metrics
from .load import FarmData
from .style import (
    add_figure_footer,
    add_figure_header,
    save_figure,
    plt,
)


def _cell_tables(farms: dict[str, FarmData]) -> tuple[pd.DataFrame, pd.DataFrame]:
    parts: list[pd.DataFrame] = []
    for farm in farms.values():
        parts.append(
            growing_season_metrics(
                farm.weather,
                farm=farm.key,
                state=farm.state,
                label=farm.label,
            )
        )
    cell_year = pd.concat(parts, ignore_index=True)
    summary = growing_season_cell_summary(cell_year)
    return cell_year, summary


def _cell_offsets(count: int) -> list[float]:
    if count == 1:
        return [0.0]
    if count == 2:
        return [-0.17, 0.17]
    span = np.linspace(-0.28, 0.28, count)
    return [float(value) for value in span]


def plot_c2(
    farms: dict[str, FarmData],
    out_png: Path,
    cell_path: Path,
    summary_path: Path,
) -> dict[str, Path]:
    """Render cell-year points, cell means and farm means for two season metrics."""
    cell_year, summary = _cell_tables(farms)

    figure, (precip_ax, gdd_ax) = plt.subplots(1, 2, figsize=(15.8, 7.2))
    figure.subplots_adjust(left=0.065, right=0.985, top=0.80, bottom=0.22)

    positions = {farm.key: index for index, farm in enumerate(farms.values())}
    for farm in farms.values():
        center = positions[farm.key]
        farm_cells = summary[summary["farm"] == farm.key].sort_values("cell_id")
        offsets = _cell_offsets(len(farm_cells))
        for cell_index, (_, cell) in enumerate(farm_cells.iterrows()):
            cell_rows = cell_year[
                (cell_year["farm"] == farm.key)
                & (cell_year["cell_id"] == cell["cell_id"])
            ].sort_values("year")
            x = center + offsets[cell_index]
            marker = "o" if cell_index == 0 else "s"
            for ax, column in (
                (precip_ax, "apr_sep_precip_mm"),
                (gdd_ax, "gdd_base10_cap30"),
            ):
                values = cell_rows[column].to_numpy(dtype=float)
                jitter = np.linspace(-0.028, 0.028, len(values))
                ax.scatter(
                    np.full(len(values), x) + jitter,
                    values,
                    s=42,
                    marker=marker,
                    color=farm.color,
                    edgecolor="white",
                    linewidth=0.65,
                    alpha=0.78,
                    zorder=4,
                )
                ax.hlines(
                    float(np.mean(values)),
                    x - 0.095,
                    x + 0.095,
                    color="#222222",
                    linewidth=1.25,
                    zorder=6,
                )

        for ax, column in (
            (precip_ax, "apr_sep_precip_mm"),
            (gdd_ax, "gdd_base10_cap30"),
        ):
            ax.scatter(
                center,
                float(farm_cells[f"mean_{column}"].mean())
                if f"mean_{column}" in farm_cells
                else float(
                    cell_year.loc[cell_year["farm"] == farm.key, column].mean()
                ),
                marker="D",
                s=66,
                color=farm.color,
                edgecolor="#111111",
                linewidth=0.9,
                zorder=8,
            )

    for ax, title, ylabel in (
        (
            precip_ax,
            "Apr–Sep precipitation",
            "Growing-season precipitation (mm)",
        ),
        (
            gdd_ax,
            "Growing-season GDD",
            "GDD, base 10 °C, cap 30 °C",
        ),
    ):
        ax.set_title(title, fontsize=10.0, pad=8)
        ax.set_ylabel(ylabel, fontsize=9.0)
        ax.set_xticks(list(positions.values()))
        ax.set_xticklabels(
            [
                f"{farm.state}\n{len(summary[summary['farm'] == farm.key])} "
                f"cell{'s' if len(summary[summary['farm'] == farm.key]) != 1 else ''}"
                for farm in farms.values()
            ],
            fontsize=8.2,
        )
        ax.set_xlim(-0.48, len(farms) - 0.52)
        ax.grid(axis="y", color="#E8E8E8", linewidth=0.7, zorder=0)
        ax.tick_params(axis="x", length=0)
        ax.margins(y=0.12)

    handles = [
        plt.Line2D(
            [0],
            [0],
            marker="o",
            color="none",
            markerfacecolor="#777777",
            markeredgecolor="white",
            markersize=6.0,
            label="POWER cell-year (symbol distinguishes cells)",
        ),
        plt.Line2D(
            [0],
            [0],
            color="#222222",
            linewidth=1.25,
            label="Cell mean of five years",
        ),
        plt.Line2D(
            [0],
            [0],
            marker="D",
            color="none",
            markerfacecolor="#777777",
            markeredgecolor="#111111",
            markersize=6.5,
            label="Farm mean across its cells",
        ),
    ]
    figure.legend(
        handles=handles,
        loc="lower center",
        ncol=3,
        frameon=False,
        bbox_to_anchor=(0.5, 0.065),
        fontsize=7.8,
        columnspacing=1.6,
    )
    add_figure_header(
        figure,
        "C2 — Growing-season distributions, 2021–2025",
        "Each point is one POWER cell-year · bar = cell mean · diamond = farm mean across its cells",
    )
    add_figure_footer(
        figure,
        "Growing season = 1 Apr–30 Sep. Precipitation is the season total; GDD uses the daily mean clipped to "
        "10–30 °C. POWER cells are the weather unit: IL 1, IA 2, NE 2. Points within a cell are years, not "
        "independent field replicates; the five-year span is too short for distributional inference.",
    )

    save_figure(figure, out_png)
    cell_path.parent.mkdir(parents=True, exist_ok=True)
    cell_year.to_csv(cell_path, index=False)
    summary.to_csv(summary_path, index=False)
    return {
        "figure": out_png,
        "cells": cell_path,
        "summary": summary_path,
    }
