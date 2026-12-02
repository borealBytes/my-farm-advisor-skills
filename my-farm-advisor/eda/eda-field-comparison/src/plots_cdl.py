"""B1: dominant-crop sequence heatmaps for the three farms."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.colors import ListedColormap

from .derive import crop_sequence_table, dominant_crop_table
from .load import FarmData
from .style import (
    CROP_ABBR,
    CROP_ORDER,
    PATTERN_ABBR,
    PATTERN_ORDER,
    add_figure_footer,
    add_figure_header,
    crop_color,
    crop_legend_handles,
    save_figure,
    text_color_for,
    plt,
)


def _pattern_rank(value: str) -> int:
    try:
        return PATTERN_ORDER.index(value)
    except ValueError:
        return len(PATTERN_ORDER)


def _prepare_tables(
    farms: dict[str, FarmData], years: list[int]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    dominant_parts: list[pd.DataFrame] = []
    summary_parts: list[pd.DataFrame] = []

    for farm in farms.values():
        dominant = dominant_crop_table(farm.cdl)
        dominant["farm_key"] = farm.key
        dominant["farm"] = farm.farm
        dominant["state"] = farm.state
        dominant["label"] = farm.label

        summary = crop_sequence_table(dominant, farm.field_ids, years)
        summary["farm_key"] = farm.key
        summary["farm"] = farm.farm
        summary["state"] = farm.state
        summary["label"] = farm.label
        summary["pattern_rank"] = summary["sequence_pattern"].map(_pattern_rank)
        summary = summary.sort_values(
            ["pattern_rank", "field_id"], kind="stable"
        ).reset_index(drop=True)
        summary["row_order"] = np.arange(len(summary))

        metadata = summary[
            [
                "field_id",
                "rotation_sequence",
                "rotation_class",
                "sequence_pattern",
                "strict_alternation",
                "crop_diversity",
            ]
        ]
        dominant = dominant.merge(metadata, on="field_id", how="left")
        dominant_parts.append(dominant)
        summary_parts.append(summary)

    return (
        pd.concat(dominant_parts, ignore_index=True),
        pd.concat(summary_parts, ignore_index=True),
    )


def plot_b1(
    farms: dict[str, FarmData],
    years: list[int],
    out_png: Path,
    long_table_path: Path,
    summary_table_path: Path,
) -> dict[str, Path]:
    """Render field-by-year dominant-crop heatmaps and write supporting tables."""
    dominant, summary = _prepare_tables(farms, years)
    present = [crop for crop in CROP_ORDER if crop in set(dominant["crop_name"])]
    extra = sorted(set(dominant["crop_name"]) - set(present))
    classes = present + extra
    class_index = {crop: index for index, crop in enumerate(classes)}
    cmap = ListedColormap([crop_color(crop) for crop in classes])

    figure, axes = plt.subplots(1, len(farms), figsize=(16.4, 6.8))
    if len(farms) == 1:
        axes = np.asarray([axes])
    figure.subplots_adjust(
        left=0.105, right=0.985, top=0.80, bottom=0.22, wspace=0.34
    )

    for ax, farm in zip(axes, farms.values()):
        farm_summary = summary[summary["farm_key"] == farm.key].copy()
        farm_summary = farm_summary.sort_values("row_order").reset_index(drop=True)
        matrix = np.full((len(farm_summary), len(years)), -1, dtype=int)
        for row_index, row in farm_summary.iterrows():
            for column_index, year in enumerate(years):
                crop = row[f"crop_{year}"]
                matrix[row_index, column_index] = class_index.get(str(crop), -1)

        ax.imshow(
            matrix,
            cmap=cmap,
            vmin=-0.5,
            vmax=len(classes) - 0.5,
            aspect="auto",
            interpolation="nearest",
        )

        ax.set_xticks(np.arange(len(years)))
        ax.set_xticklabels([str(year) for year in years], fontsize=8.5)
        ax.set_yticks(np.arange(len(farm_summary)))
        ax.set_yticklabels(
            [
                f"{row['field_id']}  [{PATTERN_ABBR.get(row['sequence_pattern'], '?')}]"
                for _, row in farm_summary.iterrows()
            ],
            fontsize=8.0,
        )
        ax.set_xticks(np.arange(-0.5, len(years), 1), minor=True)
        ax.set_yticks(np.arange(-0.5, len(farm_summary), 1), minor=True)
        ax.grid(which="minor", color="white", linewidth=1.5)
        ax.tick_params(which="minor", length=0)
        ax.tick_params(axis="both", length=0)
        for spine in ax.spines.values():
            spine.set_visible(False)

        # A thin rule marks each pattern group; labels alone can be easy to
        # miss when several groups are adjacent.
        patterns = farm_summary["sequence_pattern"].tolist()
        for row_index in range(1, len(patterns)):
            if patterns[row_index] != patterns[row_index - 1]:
                ax.axhline(
                    row_index - 0.5,
                    color="#4D4D4D",
                    linewidth=0.9,
                    alpha=0.55,
                    zorder=8,
                )

        for row_index, row in farm_summary.iterrows():
            for column_index, year in enumerate(years):
                crop = str(row[f"crop_{year}"])
                abbreviation = CROP_ABBR.get(crop, "?")
                ax.text(
                    column_index,
                    row_index,
                    abbreviation,
                    ha="center",
                    va="center",
                    fontsize=8.8,
                    fontweight="bold",
                    color=text_color_for(crop_color(crop)),
                )

        counts = farm_summary["sequence_pattern"].value_counts().to_dict()
        count_text = " · ".join(
            f"{PATTERN_ABBR[pattern]} {counts.get(pattern, 0)}"
            for pattern in PATTERN_ORDER
        )
        ax.set_title(
            f"{farm.label} · {farm.county} County\n"
            f"{len(farm_summary)} fields · {count_text}",
            fontsize=9.4,
            pad=8,
        )
        ax.set_xlabel("CDL year", fontsize=8.5)

    crop_handles = crop_legend_handles(classes)
    figure.legend(
        handles=crop_handles,
        loc="lower left",
        ncol=4,
        frameon=False,
        bbox_to_anchor=(0.055, 0.055),
        fontsize=8,
        title=(
            "Cell letter = dominant CDL class\n"
            "C Corn · S Soybeans · W Wheat · A Alfalfa · G Grass · F Forest · I Fallow · O Water"
        ),
        title_fontsize=7.4,
    )
    figure.text(
        0.985,
        0.055,
        "Pattern key\n"
        "CC  continuous corn\n"
        "CS-ALT  strict annual corn–soybean alternation\n"
        "CS-MIX  corn and soybean present, not strict alternation\n"
        "MX  other / mixed (includes fallow or other classes)",
        ha="right",
        va="bottom",
        fontsize=7.1,
        color="#333333",
        linespacing=1.35,
    )
    add_figure_header(
        figure,
        "B1 — Dominant CDL crop sequence, 2019–2023",
        "Rows are fields · cells show the highest-share CDL class · "
        "CS-ALT and CS-MIX separate strict annual alternation from other corn–soybean sequences",
    )
    add_figure_footer(
        figure,
        "Rows are sorted by pattern; cells show the highest-share CDL class for each field-year. "
        "CDL tables cover 2019–2023 only; 2024/2025 are not used. Minor classes are not shown (planned B2).",
    )
    save_figure(figure, out_png)

    long_columns = [
        "field_id",
        "farm_key",
        "state",
        "farm",
        "year",
        "crop_code",
        "crop_name",
        "dominant_pct",
        "rotation_class",
        "sequence_pattern",
        "strict_alternation",
        "rotation_sequence",
        "crop_diversity",
    ]
    long_table = dominant[long_columns].sort_values(
        ["state", "field_id", "year"]
    ).reset_index(drop=True)
    long_table_path.parent.mkdir(parents=True, exist_ok=True)
    long_table.to_csv(long_table_path, index=False)

    summary_columns = [
        "field_id",
        "farm_key",
        "state",
        "farm",
        "rotation_sequence",
        "rotation_class",
        "sequence_pattern",
        "strict_alternation",
        "crop_diversity",
        "corn_years",
        "soybean_years",
        "mean_dominant_pct",
        "min_dominant_pct",
    ] + [f"crop_{year}" for year in years]
    summary_table = summary[summary_columns].sort_values(
        ["state", "field_id"]
    ).reset_index(drop=True)
    summary_table_path.parent.mkdir(parents=True, exist_ok=True)
    summary_table.to_csv(summary_table_path, index=False)

    return {
        "figure": out_png,
        "long_table": long_table_path,
        "summary_table": summary_table_path,
    }
