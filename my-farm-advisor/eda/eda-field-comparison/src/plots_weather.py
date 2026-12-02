"""C3: farm-year climate-space comparison for 2021-2025."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.lines import Line2D

from .derive import (
    convex_hull_points,
    farm_year_climate,
    gdd_definition,
    growing_season_metrics,
    safe_spearman,
)
from .load import FarmData
from .style import (
    add_figure_footer,
    add_figure_header,
    save_figure,
    text_color_for,
    plt,
)


def _climate_tables(farms: dict[str, FarmData]) -> tuple[pd.DataFrame, pd.DataFrame]:
    cell_parts: list[pd.DataFrame] = []
    for farm in farms.values():
        cell_parts.append(
            growing_season_metrics(
                farm.weather,
                farm=farm.key,
                state=farm.state,
                label=farm.label,
            )
        )
    cell_year = pd.concat(cell_parts, ignore_index=True)
    cell_year["n_cells"] = 1
    farm_year = farm_year_climate(cell_year)
    return cell_year, farm_year


def plot_c3(
    farms: dict[str, FarmData],
    out_png: Path,
    table_path: Path,
) -> dict[str, Path]:
    """Render the farm-year precipitation/GDD climate space and write its table."""
    cell_year, farm_year = _climate_tables(farms)

    figure, ax = plt.subplots(figsize=(9.8, 7.6))
    figure.subplots_adjust(left=0.095, right=0.975, top=0.86, bottom=0.205)

    for farm in farms.values():
        cells = cell_year[cell_year["farm"] == farm.key]
        years = farm_year[farm_year["farm"] == farm.key]

        hull = convex_hull_points(
            years["apr_sep_precip_mm"], years["gdd_base10_cap30"]
        )
        if hull is not None:
            ax.fill(
                hull[:, 0],
                hull[:, 1],
                color=farm.color,
                alpha=0.05,
                linewidth=0,
                zorder=1,
            )
            ax.plot(
                hull[:, 0],
                hull[:, 1],
                color=farm.color,
                linewidth=0.9,
                linestyle="--",
                alpha=0.48,
                zorder=2,
            )

        ax.scatter(
            cells["apr_sep_precip_mm"],
            cells["gdd_base10_cap30"],
            facecolors="none",
            edgecolors=farm.color,
            s=30,
            linewidths=0.8,
            alpha=0.48,
            zorder=3,
        )
        ax.scatter(
            years["apr_sep_precip_mm"],
            years["gdd_base10_cap30"],
            color=farm.color,
            s=185,
            edgecolors="white",
            linewidths=1.2,
            zorder=5,
        )

        # The two-digit year sits inside the farm-year marker, removing fifteen
        # external labels that previously competed with the cell-year points.
        for _, row in years.iterrows():
            ax.text(
                row["apr_sep_precip_mm"],
                row["gdd_base10_cap30"],
                f"{int(row['year']) % 100:02d}",
                ha="center",
                va="center",
                fontsize=6.7,
                fontweight="bold",
                color=text_color_for(farm.color),
                zorder=6,
            )

    rho, n = safe_spearman(
        farm_year["apr_sep_precip_mm"], farm_year["gdd_base10_cap30"]
    )
    annotation = (
        f"Descriptive Spearman ρ = {rho:+.2f}".replace("-", "−")
        + f"\nn = {n} farm-years · 5 POWER cells\nnot a hypothesis test"
    )
    ax.text(
        0.02,
        0.03,
        annotation,
        transform=ax.transAxes,
        ha="left",
        va="bottom",
        fontsize=7.6,
        color="#222222",
        linespacing=1.35,
        bbox={
            "boxstyle": "round,pad=0.35",
            "facecolor": "white",
            "edgecolor": "#BBBBBB",
            "alpha": 0.93,
        },
        zorder=20,
    )

    cell_counts = {
        farm.key: int(
            cell_year.loc[cell_year["farm"] == farm.key, ["cell_lat", "cell_lon"]]
            .drop_duplicates()
            .shape[0]
        )
        for farm in farms.values()
    }
    grid_text = " · ".join(
        f"{farm.state} {cell_counts[farm.key]} cell{'s' if cell_counts[farm.key] != 1 else ''}"
        for farm in farms.values()
    )

    ax.set_xlabel("Apr–Sep precipitation (mm)", fontsize=10)
    ax.set_ylabel("Growing-season GDD, base 10 °C, cap 30 °C", fontsize=10)
    ax.grid(color="#E6E6E6", linewidth=0.7, zorder=0)
    ax.margins(x=0.04, y=0.09)

    farm_handles = [
        Line2D(
            [0],
            [0],
            marker="o",
            color="none",
            markerfacecolor=farm.color,
            markeredgecolor="white",
            markersize=9,
            label=f"{farm.state} · {farm.county}",
        )
        for farm in farms.values()
    ]
    handle_open = Line2D(
        [0],
        [0],
        marker="o",
        color="none",
        markerfacecolor="none",
        markeredgecolor="#555555",
        markersize=6.5,
        label="POWER cell-year",
    )
    handle_hull = Line2D(
        [0],
        [0],
        color="#777777",
        linewidth=0.9,
        linestyle="--",
        label="Farm envelope",
    )
    figure.legend(
        handles=farm_handles + [handle_open, handle_hull],
        loc="lower center",
        ncol=5,
        frameon=False,
        bbox_to_anchor=(0.5, 0.058),
        fontsize=8,
        handletextpad=0.45,
        columnspacing=1.5,
        title="Farm · filled = farm-year mean (year inside)  ·  open = POWER cell-year",
        title_fontsize=8,
    )

    add_figure_header(
        figure,
        "C3 — Farm-year climate space, 2021–2025",
        "Filled = farm-year mean, equal weight per distinct POWER cell · "
        "open = POWER cell-year · 2-digit year inside each filled marker",
    )
    add_figure_footer(
        figure,
        "Farm-year mean = unweighted mean of distinct POWER cells; each cell counts once regardless of how many fields it contains. "
        f"All fields in one 0.5° × 0.625° cell share one series, so replication is {grid_text}, not 30 fields.\n"
        "Spearman ρ is descriptive only (n = 15 farm-years, 5 cells). "
        + gdd_definition()
        + ".",
    )
    save_figure(figure, out_png)

    cell_table = cell_year.copy()
    cell_table["level"] = "power_cell_year"
    farm_table = farm_year.copy()
    farm_table["level"] = "farm_year_mean"
    farm_table["cell_lat"] = np.nan
    farm_table["cell_lon"] = np.nan

    columns = [
        "level",
        "farm",
        "state",
        "year",
        "cell_lat",
        "cell_lon",
        "n_cells",
        "apr_sep_precip_mm",
        "may_sep_t2m_c",
        "gdd_base10_cap30",
        "annual_precip_mm",
    ]
    combined = pd.concat(
        [cell_table[columns], farm_table[columns]], ignore_index=True
    )
    combined = combined.sort_values(
        ["level", "state", "farm", "year", "cell_lat", "cell_lon"]
    ).reset_index(drop=True)
    numeric = [
        "apr_sep_precip_mm",
        "may_sep_t2m_c",
        "gdd_base10_cap30",
        "annual_precip_mm",
    ]
    combined[numeric] = combined[numeric].round(2)
    table_path.parent.mkdir(parents=True, exist_ok=True)
    combined.to_csv(table_path, index=False)

    return {"figure": out_png, "table": table_path}
