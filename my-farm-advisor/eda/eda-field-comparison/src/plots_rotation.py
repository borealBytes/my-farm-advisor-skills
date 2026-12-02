"""B3: corn-soybean rotation transitions and persistence by farm."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .derive import (
    dominant_crop_table,
    rotation_transition_summary,
    rotation_transition_table,
)
from .load import FarmData
from .style import (
    add_figure_footer,
    add_figure_header,
    crop_color,
    save_figure,
    text_color_for,
    plt,
)

GROUPS = ("Corn", "Soybeans")


def _transition_tables(
    farms: dict[str, FarmData], years: list[int]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    parts: list[pd.DataFrame] = []
    for farm in farms.values():
        dominant = dominant_crop_table(farm.cdl)
        parts.append(
            rotation_transition_table(
                dominant,
                farm.field_ids,
                years,
                farm=farm.key,
                state=farm.state,
                label=farm.label,
            )
        )
    transitions = pd.concat(parts, ignore_index=True)
    summary = rotation_transition_summary(transitions)
    return transitions, summary


def _matrix(transitions: pd.DataFrame, farm: str) -> np.ndarray:
    sub = transitions[(transitions["farm"] == farm) & transitions["matrix_eligible"]]
    counts = np.zeros((len(GROUPS), len(GROUPS)), dtype=int)
    for row_index, from_crop in enumerate(GROUPS):
        for column_index, to_crop in enumerate(GROUPS):
            counts[row_index, column_index] = int(
                ((sub["from_group"] == from_crop) & (sub["to_group"] == to_crop)).sum()
            )
    return counts


def plot_b3(
    farms: dict[str, FarmData],
    years: list[int],
    out_png: Path,
    transition_path: Path,
    summary_path: Path,
) -> dict[str, Path]:
    """Render row-normalised transition matrices and persistence rates."""
    transitions, summary = _transition_tables(farms, years)
    figure, axes = plt.subplots(
        1,
        4,
        figsize=(16.4, 6.5),
        gridspec_kw={"width_ratios": [1.0, 1.0, 1.0, 1.45]},
    )
    figure.subplots_adjust(
        left=0.055, right=0.985, top=0.79, bottom=0.20, wspace=0.34
    )

    for ax, farm in zip(axes[:3], farms.values()):
        counts = _matrix(transitions, farm.key)
        row_totals = counts.sum(axis=1, keepdims=True)
        percentages = np.divide(
            counts,
            row_totals,
            out=np.zeros_like(counts, dtype=float),
            where=row_totals > 0,
        ) * 100.0
        image = ax.imshow(
            percentages,
            cmap="Blues",
            vmin=0,
            vmax=100,
            aspect="equal",
        )
        for row_index, from_crop in enumerate(GROUPS):
            for column_index, to_crop in enumerate(GROUPS):
                percent = percentages[row_index, column_index]
                count = counts[row_index, column_index]
                label = f"{percent:.0f}%\n(n={count})" if count else "0%\n(n=0)"
                ax.text(
                    column_index,
                    row_index,
                    label,
                    ha="center",
                    va="center",
                    fontsize=8.2,
                    color=text_color_for(
                        "#08306B" if percent >= 55 else "#F7FBFF"
                    ),
                )
        n_matrix = int(counts.sum())
        ax.set_xticks(range(len(GROUPS)))
        ax.set_yticks(range(len(GROUPS)))
        ax.set_xticklabels(GROUPS, fontsize=8.0)
        ax.set_yticklabels(GROUPS, fontsize=8.0)
        ax.set_xlabel("Next year", fontsize=8.2)
        ax.set_ylabel("Current year", fontsize=8.2)
        subtitle = " · ".join(
            f"{crop} {percentages[index, index]:.0f}%"
            for index, crop in enumerate(GROUPS)
            if row_totals[index, 0] > 0
        )
        ax.set_title(
            f"{farm.label} · {farm.county} County\n"
            f"{n_matrix} C/S transitions · same-crop {subtitle}",
            fontsize=9.2,
            pad=8,
        )

    bar_ax = axes[3]
    x = np.arange(len(farms))
    width = 0.36
    for crop_index, crop in enumerate(GROUPS):
        rates = []
        samples = []
        for farm in farms.values():
            row = summary[
                (summary["farm"] == farm.key) & (summary["from_crop"] == crop)
            ]
            rates.append(float(row["persistence_pct"].iloc[0]) if len(row) else np.nan)
            samples.append(int(row["transitions"].iloc[0]) if len(row) else 0)
        bars = bar_ax.bar(
            x + (crop_index - 0.5) * width,
            rates,
            width,
            color=crop_color(crop),
            edgecolor="white",
            linewidth=0.8,
            label=crop,
            zorder=3,
        )
        for bar, rate, sample in zip(bars, rates, samples):
            bar_ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                bar.get_height() + 2.0,
                f"{rate:.0f}%\nn={sample}",
                ha="center",
                va="bottom",
                fontsize=7.0,
                color="#222222",
            )
    bar_ax.set_xticks(x)
    bar_ax.set_xticklabels(
        [f"{farm.state}\n{farm.county}" for farm in farms.values()],
        fontsize=8.0,
    )
    bar_ax.set_ylim(0, 112)
    bar_ax.set_ylabel("Same-crop persistence (%)", fontsize=8.6)
    bar_ax.set_title("Same-crop persistence by farm", fontsize=9.4, pad=8)
    bar_ax.grid(axis="y", color="#E8E8E8", linewidth=0.7, zorder=0)
    bar_ax.legend(frameon=False, fontsize=7.8, loc="upper left", ncol=2)

    add_figure_header(
        figure,
        "B3 — Rotation transitions, 2019–2023",
        "Consecutive-year dominant-crop transitions within each field · heatmaps are row-normalised · "
        "bars compare same-crop persistence",
    )
    add_figure_footer(
        figure,
        "Each field contributes four transitions (2019→2020 through 2022→2023); 120 total. Heatmaps include only "
        "transitions where both years are Corn or Soybeans; other/fallow transitions remain in the CSV. Persistence "
        "is the descriptive share of transitions that keep the same crop, not a probability model or hypothesis test.",
    )

    save_figure(figure, out_png)
    transition_path.parent.mkdir(parents=True, exist_ok=True)
    transitions.to_csv(transition_path, index=False)
    summary.to_csv(summary_path, index=False)
    return {
        "figure": out_png,
        "transitions": transition_path,
        "summary": summary_path,
    }
