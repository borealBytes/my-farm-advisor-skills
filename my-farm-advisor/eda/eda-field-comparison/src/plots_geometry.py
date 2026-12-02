"""A4: field-boundary geometry comparison from projected field polygons."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.lines import Line2D

from .derive import boundary_geometry_summary, boundary_geometry_table
from .load import FarmData
from .style import (
    add_figure_footer,
    add_figure_header,
    save_figure,
    plt,
)

CROP_MARKERS = {"Corn": "o", "Soybeans": "^"}
SQUARE_COMPACTNESS = np.pi / 4.0


def _geometry_tables(
    farms: dict[str, FarmData],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    parts = [
        boundary_geometry_table(
            farm.boundary,
            farm_key=farm.key,
            farm_name=farm.farm,
            grower=farm.grower,
            state=farm.state,
            label=farm.label,
            utm_epsg=farm.utm_epsg,
        )
        for farm in farms.values()
    ]
    field_table = pd.concat(parts, ignore_index=True)
    farm_specs = [
        {
            "key": farm.key,
            "farm": farm.farm,
            "grower": farm.grower,
            "state": farm.state,
            "label": farm.label,
            "utm_epsg": farm.utm_epsg,
        }
        for farm in farms.values()
    ]
    summary = boundary_geometry_summary(field_table, farm_specs=farm_specs)
    return field_table, summary


def _rho_lookup(summary: pd.DataFrame) -> dict[str, tuple[float, int]]:
    return {
        str(row["farm_key"]): (
            float(row["spearman_area_compactness"]),
            int(row["spearman_n"]),
        )
        for _, row in summary.iterrows()
    }


def plot_a4(
    farms: dict[str, FarmData],
    out_png: Path,
    field_table_path: Path,
    summary_table_path: Path,
) -> dict[str, Path]:
    """Render area-vs-compactness and by-farm compactness panels."""
    field_table, summary = _geometry_tables(farms)
    rho = _rho_lookup(summary)
    farm_list = list(farms.values())

    figure, (ax_area, ax_shape) = plt.subplots(
        1,
        2,
        figsize=(15.2, 6.4),
        gridspec_kw={"width_ratios": [1.32, 1.0]},
    )
    figure.subplots_adjust(
        left=0.065, right=0.985, top=0.79, bottom=0.235, wspace=0.20
    )

    # --- Panel 1: area vs compactness -------------------------------------
    for farm in farm_list:
        sub = field_table[field_table["farm_key"] == farm.key]
        for crop, marker in CROP_MARKERS.items():
            points = sub[sub["crop"] == crop]
            if points.empty:
                continue
            ax_area.scatter(
                points["area_ha_geom"],
                points["compactness_polsby_popper"],
                s=64,
                marker=marker,
                facecolors=farm.color,
                edgecolors="white",
                linewidths=0.9,
                alpha=0.92,
                zorder=4,
            )

    ax_area.axhline(
        SQUARE_COMPACTNESS,
        color="#666666",
        linewidth=0.9,
        linestyle=(0, (4, 3)),
        zorder=1,
    )
    ax_area.text(
        0.28,
        SQUARE_COMPACTNESS + 0.006,
        "dashed line: square ≈ 0.785",
        transform=ax_area.get_yaxis_transform(),
        ha="center",
        va="bottom",
        fontsize=7.0,
        color="#555555",
    )
    ax_area.set_xlabel("Field area (ha, projected geometry)", fontsize=8.8)
    ax_area.set_ylabel("Polsby-Popper compactness (1 = circle)", fontsize=8.8)
    ax_area.set_title(
        "Field area vs compactness", fontsize=9.8, pad=8
    )
    ax_area.grid(color="#E6E6E6", linewidth=0.7, zorder=0)
    ax_area.tick_params(labelsize=7.6)
    ax_area.margins(x=0.04, y=0.06)

    farm_handles = []
    for farm in farm_list:
        rho_value, n_value = rho.get(farm.key, (float("nan"), 0))
        farm_handles.append(
            Line2D(
                [0],
                [0],
                marker="o",
                color="none",
                markerfacecolor=farm.color,
                markeredgecolor="white",
                markersize=7.5,
                label=f"{farm.label}: ρ = {rho_value:+.2f} (n={n_value})",
            )
        )
    pooled = summary[summary["farm_key"] == "ALL"].iloc[0]
    farm_legend = ax_area.legend(
        handles=farm_handles,
        loc="upper right",
        frameon=True,
        framealpha=0.92,
        edgecolor="#CCCCCC",
        title=(
            "Descriptive Spearman ρ (area vs compactness)\n"
            f"Pooled ρ = {float(pooled['spearman_area_compactness']):+.2f} "
            f"(n={int(pooled['spearman_n'])}) · not a test"
        ),
        title_fontsize=7.4,
        fontsize=7.4,
        handletextpad=0.5,
        borderpad=0.6,
    )
    ax_area.add_artist(farm_legend)

    crop_handles = [
        Line2D(
            [0],
            [0],
            marker=marker,
            color="none",
            markerfacecolor="#555555",
            markeredgecolor="#555555",
            markersize=7,
            label=crop,
        )
        for crop, marker in CROP_MARKERS.items()
    ]
    ax_area.legend(
        handles=crop_handles,
        loc="lower left",
        frameon=True,
        framealpha=0.92,
        edgecolor="#CCCCCC",
        title="Boundary crop",
        title_fontsize=7.8,
        fontsize=7.4,
    )

    pooled = summary[summary["farm_key"] == "ALL"].iloc[0]
    # --- Panel 2: compactness distributions by farm -----------------------
    positions = np.arange(1, len(farm_list) + 1)
    distributions = [
        field_table.loc[
            field_table["farm_key"] == farm.key, "compactness_polsby_popper"
        ].to_numpy(dtype="float64")
        for farm in farm_list
    ]
    box = ax_shape.boxplot(
        distributions,
        positions=positions,
        widths=0.46,
        patch_artist=True,
        showfliers=False,
        medianprops={"color": "#222222", "linewidth": 1.25},
        whiskerprops={"color": "#555555", "linewidth": 0.9},
        capprops={"color": "#555555", "linewidth": 0.9},
        boxprops={"linewidth": 0.9},
    )
    for patch, farm in zip(box["boxes"], farm_list):
        patch.set_facecolor(farm.color)
        patch.set_alpha(0.18)
        patch.set_edgecolor(farm.color)

    rng = np.random.default_rng(20240101)
    for position, farm in zip(positions, farm_list):
        sub = field_table[field_table["farm_key"] == farm.key]
        jitter = rng.uniform(-0.14, 0.14, len(sub))
        for crop, marker in CROP_MARKERS.items():
            mask = (sub["crop"] == crop).to_numpy()
            if not mask.any():
                continue
            ax_shape.scatter(
                position + jitter[mask],
                sub.loc[mask, "compactness_polsby_popper"],
                s=42,
                marker=marker,
                facecolors=farm.color,
                edgecolors="white",
                linewidths=0.75,
                alpha=0.92,
                zorder=5,
            )
        median = float(np.median(distributions[position - 1]))
        ax_shape.text(
            position,
            float(np.max(distributions[position - 1])) + 0.025,
            f"median {median:.2f}",
            ha="center",
            va="bottom",
            fontsize=7.2,
            color="#222222",
        )

    ax_shape.axhline(
        SQUARE_COMPACTNESS,
        color="#666666",
        linewidth=0.9,
        linestyle=(0, (4, 3)),
        zorder=1,
    )
    ax_shape.set_xticks(positions)
    ax_shape.set_xticklabels(
        [
            f"{farm.label}\nn = {int((field_table['farm_key'] == farm.key).sum())}"
            for farm in farm_list
        ],
        fontsize=8.0,
    )
    ax_shape.set_xlabel("Farm (10 selected fields each)", fontsize=8.8)
    ax_shape.set_ylabel("Polsby-Popper compactness", fontsize=8.8)
    ax_shape.set_title("Compactness distributions by farm", fontsize=9.8, pad=8)
    ax_shape.grid(axis="y", color="#E6E6E6", linewidth=0.7, zorder=0)
    ax_shape.tick_params(axis="y", labelsize=7.6)
    ax_shape.margins(y=0.10)

    add_figure_header(
        figure,
        "A4 — Field-boundary geometry comparison",
        "30 selected fields · projected UTM polygons · "
        "compactness = 4πA/P² (1.0 = circle, square ≈ 0.785)",
    )
    add_figure_footer(
        figure,
        "Area and perimeter are computed from each field polygon in its farm's UTM zone "
        "(EPSG:32614/32615/32616). Markers distinguish Corn (circle) and Soybeans (triangle); "
        "colours identify farms.\n"
        "Spearman values are descriptive associations, not hypothesis tests. The 30 fields are a "
        "purposive sample and do not represent a county, state, or statewide field population.",
    )

    save_figure(figure, out_png)
    field_table_path.parent.mkdir(parents=True, exist_ok=True)
    field_table.to_csv(field_table_path, index=False)
    summary.to_csv(summary_table_path, index=False)
    return {
        "figure": out_png,
        "geometry": field_table_path,
        "summary": summary_table_path,
    }
