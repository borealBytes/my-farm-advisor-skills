"""A2: static small-multiple boundary maps for the three farms."""

from __future__ import annotations

import math
from pathlib import Path

import geopandas as gpd
import matplotlib.patheffects as path_effects
import matplotlib.patches as mpatches
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter

from .load import CountyData, FarmData
from .style import (
    add_figure_footer,
    add_figure_header,
    crop_color,
    save_figure,
    plt,
)

LABEL_FONT_SIZE = 6.6
LABEL_PAD_PX = 3.0


def _nice_scale_length(extent_m: float) -> int:
    """Choose a round scale-bar length that fits comfortably in the panel."""
    target = max(extent_m / 4.0, 500.0)
    for candidate in (500, 1_000, 2_000, 5_000, 10_000, 20_000, 50_000):
        if candidate >= target:
            return candidate
    return 50_000


def _add_scale_bar(ax, length_m: int) -> None:
    x_min, x_max = ax.get_xlim()
    y_min, y_max = ax.get_ylim()
    x0 = x_min + 0.05 * (x_max - x_min)
    y0 = y_min + 0.06 * (y_max - y_min)
    ax.plot(
        [x0, x0 + length_m],
        [y0, y0],
        color="#222222",
        linewidth=2.6,
        solid_capstyle="butt",
        zorder=20,
    )
    ax.text(
        x0 + length_m / 2.0,
        y0 + 0.018 * (y_max - y_min),
        f"{length_m / 1000:g} km",
        ha="center",
        va="bottom",
        fontsize=7.5,
        color="#222222",
        zorder=20,
    )


def _add_north_arrow(ax) -> None:
    ax.annotate(
        "N",
        xy=(0.94, 0.945),
        xytext=(0.94, 0.855),
        xycoords="axes fraction",
        textcoords="axes fraction",
        ha="center",
        va="center",
        fontsize=9,
        fontweight="bold",
        color="#222222",
        arrowprops={"arrowstyle": "-|>", "color": "#222222", "linewidth": 1.1},
        zorder=20,
    )


def _kilometre_formatter(value, _position) -> str:
    return f"{value / 1000:.0f}"


def _overlap_shift(
    position: np.ndarray,
    width: float,
    height: float,
    other: np.ndarray,
    other_width: float,
    other_height: float,
) -> np.ndarray:
    """Return a small display-space push that separates two label boxes."""
    delta = position - other
    overlap_x = (width + other_width) / 2.0 + LABEL_PAD_PX - abs(delta[0])
    overlap_y = (height + other_height) / 2.0 + LABEL_PAD_PX - abs(delta[1])
    if overlap_x <= 0 or overlap_y <= 0:
        return np.zeros(2)
    if overlap_x < overlap_y:
        return np.array([np.sign(delta[0] or 1.0) * overlap_x * 0.52, 0.0])
    return np.array([0.0, np.sign(delta[1] or 1.0) * overlap_y * 0.52])


def _place_field_labels(
    ax,
    fig,
    projected: gpd.GeoDataFrame,
    *,
    font_size: float = LABEL_FONT_SIZE,
) -> None:
    """Place field IDs around their polygons with collision avoidance.

    Labels start just outside the field cluster, repel each other and the north
    arrow, stay above the scale-bar strip, and keep a thin leader line back to
    the field.  The solver is deterministic for a fixed field order.
    """
    labels = projected["field_id"].astype(str).tolist()
    points = projected.geometry.representative_point()
    anchors = ax.transData.transform(
        np.column_stack([points.x.to_numpy(), points.y.to_numpy()])
    )

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    axes_box = ax.get_window_extent(renderer=renderer)
    point_px = fig.dpi / 72.0

    center = anchors.mean(axis=0)
    directions = anchors - center
    norms = np.linalg.norm(directions, axis=1, keepdims=True)
    directions = np.divide(
        directions,
        norms,
        out=np.tile(np.array([0.0, 1.0]), (len(labels), 1)),
        where=norms > 1e-6,
    )
    targets = anchors + directions * (12.0 * point_px)
    positions = targets.copy()

    widths = np.array([len(label) * font_size * 0.59 * point_px for label in labels])
    heights = np.full(len(labels), font_size * 1.35 * point_px)

    # Keep labels clear of the north-arrow block in the upper-right corner.
    obstacle = np.array(
        [
            axes_box.x0 + 0.86 * axes_box.width,
            axes_box.y0 + 0.83 * axes_box.height,
            axes_box.x0 + 1.00 * axes_box.width,
            axes_box.y0 + 1.00 * axes_box.height,
        ]
    )
    obstacle_centre = np.array(
        [(obstacle[0] + obstacle[2]) / 2.0, (obstacle[1] + obstacle[3]) / 2.0]
    )
    obstacle_size = np.array([obstacle[2] - obstacle[0], obstacle[3] - obstacle[1]])

    for _ in range(300):
        for index in range(len(labels)):
            for other in range(index + 1, len(labels)):
                push = _overlap_shift(
                    positions[index],
                    widths[index],
                    heights[index],
                    positions[other],
                    widths[other],
                    heights[other],
                )
                positions[index] += push
                positions[other] -= push

            push = _overlap_shift(
                positions[index],
                widths[index],
                heights[index],
                obstacle_centre,
                obstacle_size[0],
                obstacle_size[1],
            )
            positions[index] += push

        positions += (targets - positions) * 0.035

        positions[:, 0] = np.clip(
            positions[:, 0],
            axes_box.x0 + 4.0 + widths / 2.0,
            axes_box.x1 - 4.0 - widths / 2.0,
        )
        positions[:, 1] = np.clip(
            positions[:, 1],
            axes_box.y0 + 0.17 * axes_box.height + heights / 2.0,
            axes_box.y1 - 4.0 - heights / 2.0,
        )

    for index, label in enumerate(labels):
        offset = (positions[index] - anchors[index]) * 72.0 / fig.dpi
        distance = float(np.hypot(*offset))
        arrow = None
        if distance > 10.0:
            arrow = {
                "arrowstyle": "-",
                "color": "#4D4D4D",
                "linewidth": 0.55,
                "shrinkA": 2.0,
                "shrinkB": 1.5,
                "alpha": 0.8,
            }
        ax.annotate(
            label,
            xy=(points.iloc[index].x, points.iloc[index].y),
            xytext=(offset[0], offset[1]),
            textcoords="offset points",
            ha="center",
            va="center",
            fontsize=font_size,
            color="#111111",
            zorder=30,
            arrowprops=arrow,
            path_effects=[
                path_effects.withStroke(linewidth=2.4, foreground="white")
            ],
        )


def _metrics_table(
    farms: dict[str, FarmData], counties: CountyData | None
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    county_source = "" if counties is None else counties.source_name
    county_vintage = "" if counties is None else counties.vintage
    for farm in farms.values():
        projected = farm.boundary.to_crs(farm.utm_epsg)
        centroids = gpd.GeoSeries(
            projected.geometry.centroid, crs=projected.crs
        ).to_crs(4326)
        for index, row in projected.iterrows():
            geometry = row.geometry
            area_m2 = float(geometry.area)
            perimeter_m = float(geometry.length)
            min_x, min_y, max_x, max_y = geometry.bounds
            rows.append(
                {
                    "field_id": row["field_id"],
                    "farm_key": farm.key,
                    "grower": farm.grower,
                    "farm": farm.farm,
                    "state": farm.state,
                    "county": farm.county,
                    "county_fips": farm.county_fips,
                    "county_outline_source": county_source,
                    "county_outline_vintage": county_vintage,
                    "crop": row["crop"],
                    "area_ha_est": float(row["area_ha_est"]),
                    "area_acres": float(row["area_acres"]),
                    "area_ha_geom": area_m2 / 10_000.0,
                    "perimeter_m": perimeter_m,
                    "compactness_polsby_popper": (
                        4.0 * math.pi * area_m2 / (perimeter_m**2)
                        if perimeter_m > 0
                        else float("nan")
                    ),
                    "centroid_lat": float(centroids.iloc[index].y),
                    "centroid_lon": float(centroids.iloc[index].x),
                    "bbox_width_m": float(max_x - min_x),
                    "bbox_height_m": float(max_y - min_y),
                    "csb_id": str(row["csb_id"]),
                    "source": str(row["source"]),
                }
            )
    table = pd.DataFrame(rows)
    return table.sort_values(["state", "field_id"]).reset_index(drop=True)


def plot_a2(
    farms: dict[str, FarmData],
    counties: CountyData | None,
    out_png: Path,
    table_path: Path,
) -> dict[str, Path]:
    """Render one boundary map per farm and write the field geometry table."""
    figure, axes = plt.subplots(1, len(farms), figsize=(16.4, 6.5))
    if len(farms) == 1:
        axes = np.asarray([axes])
    figure.subplots_adjust(
        left=0.055, right=0.985, top=0.79, bottom=0.205, wspace=0.22
    )

    for ax, farm in zip(axes, farms.values()):
        projected = farm.boundary.to_crs(farm.utm_epsg)
        colors = [crop_color(str(crop)) for crop in projected["crop"]]

        if counties is not None:
            county = counties.frame[
                counties.frame["fips"].astype(str) == farm.county_fips
            ].to_crs(farm.utm_epsg)
            if not county.empty:
                county.boundary.plot(
                    ax=ax,
                    color="#8C8C8C",
                    linewidth=1.15,
                    linestyle=(0, (5, 3)),
                    zorder=2,
                )

        # White halo plus a dark edge keeps field shapes visible over the
        # county line and the light grid.
        projected.plot(
            ax=ax,
            color=colors,
            edgecolor="white",
            linewidth=2.5,
            alpha=0.96,
            zorder=4,
        )
        projected.boundary.plot(
            ax=ax,
            color="#1F1F1F",
            linewidth=0.95,
            zorder=5,
        )

        min_x, min_y, max_x, max_y = projected.total_bounds
        width = max(max_x - min_x, 1.0)
        height = max(max_y - min_y, 1.0)
        pad = 0.12 * max(width, height)
        ax.set_xlim(min_x - pad, max_x + pad)
        # The lower strip is reserved for the scale bar; the top pad keeps
        # labels clear of the panel title.
        ax.set_ylim(min_y - 0.20 * height, max_y + 0.10 * height)
        ax.set_aspect("equal", adjustable="box")
        ax.xaxis.set_major_formatter(FuncFormatter(_kilometre_formatter))
        ax.yaxis.set_major_formatter(FuncFormatter(_kilometre_formatter))
        ax.tick_params(labelsize=7)
        ax.set_xlabel(f"UTM {farm.utm_epsg % 100}N easting (km)", fontsize=8)
        ax.set_ylabel(f"UTM {farm.utm_epsg % 100}N northing (km)", fontsize=8)
        ax.grid(color="#E6E6E6", linewidth=0.6, zorder=0)

        _add_scale_bar(ax, _nice_scale_length(max(width, height)))
        _add_north_arrow(ax)
        _place_field_labels(ax, figure, projected)

        crop_counts = projected["crop"].value_counts()
        corn = int(crop_counts.get("Corn", 0))
        soy = int(crop_counts.get("Soybeans", 0))
        total_ha = float(projected["area_ha_est"].sum())
        min_ha = float(projected["area_ha_est"].min())
        max_ha = float(projected["area_ha_est"].max())
        ax.set_title(
            f"{farm.label} · {farm.county} County\n"
            f"{len(projected)} fields · {total_ha:,.0f} ha · "
            f"{min_ha:.0f}–{max_ha:.0f} ha · {corn} Corn / {soy} Soy",
            fontsize=9.2,
            pad=8,
        )

    handles = [
        mpatches.Patch(
            facecolor=crop_color("Corn"), edgecolor="#333333", label="Corn"
        ),
        mpatches.Patch(
            facecolor=crop_color("Soybeans"), edgecolor="#333333", label="Soybeans"
        ),
        Line2D(
            [0],
            [0],
            color="#8C8C8C",
            linewidth=1.15,
            linestyle=(0, (5, 3)),
            label="County boundary (TIGER 2025)",
        ),
    ]
    figure.legend(
        handles=handles,
        loc="lower center",
        ncol=3,
        frameon=False,
        bbox_to_anchor=(0.5, 0.055),
        fontsize=8.5,
        title="Crop class (CDL 2023 reference)",
        title_fontsize=8.5,
        columnspacing=2.0,
    )
    add_figure_header(
        figure,
        "A2 — Field boundary maps",
        "30 fields across 3 farms · crop class reference: CDL 2023 · "
        "county boundaries: Census TIGER 2025",
    )
    add_figure_footer(
        figure,
        "Crop labels are USDA CSB boundary attributes (2024 ingest) matching the CDL 2023 dominant class on all 30 fields; "
        "2024 is an ingest label, not an observation year.\n"
        "Fields and county outlines are drawn at true scale in each farm's UTM zone; no basemap or imagery is used.",
    )

    save_figure(figure, out_png)

    table = _metrics_table(farms, counties)
    table_path.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(table_path, index=False)
    return {"figure": out_png, "table": table_path}
