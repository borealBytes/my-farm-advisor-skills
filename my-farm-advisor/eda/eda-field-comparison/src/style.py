"""Shared plotting conventions for the field-comparison EDA module.

All figures are rendered with the non-interactive Agg backend so the module can
run headless on a server or inside the pipeline.  The module deliberately uses
only matplotlib and geopandas: no seaborn, no notebook state, no network.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb
from matplotlib.patches import Patch

# Preferred crop ordering for legends and heatmap rows.
CROP_ORDER = [
    "Corn",
    "Soybeans",
    "Winter Wheat",
    "Alfalfa",
    "Grass/Pasture",
    "Forest",
    "Fallow/Idle",
    "Open Water",
]

CROP_COLORS = {
    "Corn": "#E3B505",
    "Soybeans": "#3A7D44",
    "Winter Wheat": "#D9C7A3",
    "Alfalfa": "#8E6C88",
    "Grass/Pasture": "#A8C686",
    "Forest": "#2F5D3A",
    "Fallow/Idle": "#BDBDBD",
    "Open Water": "#5B8DB8",
    "Other": "#9E9E9E",
}

CROP_ABBR = {
    "Corn": "C",
    "Soybeans": "S",
    "Winter Wheat": "W",
    "Alfalfa": "A",
    "Grass/Pasture": "G",
    "Forest": "F",
    "Fallow/Idle": "I",
    "Open Water": "O",
}

ROTATION_ORDER = ["Continuous corn", "Corn–soybean", "Other / mixed"]
ROTATION_ABBR = {
    "Continuous corn": "CC",
    "Corn–soybean": "CS",
    "Other / mixed": "MX",
}

# Display groups for B1.  ``Corn–soybean`` is split into strict annual
# alternation and any other corn/soybean mixture so the two are not conflated.
PATTERN_ORDER = [
    "Continuous corn",
    "Strict alternation",
    "Corn–soybean mix",
    "Other / mixed",
]
PATTERN_ABBR = {
    "Continuous corn": "CC",
    "Strict alternation": "CS-ALT",
    "Corn–soybean mix": "CS-MIX",
    "Other / mixed": "MX",
}

FARM_COLORS = {
    "IL": "#2C7FB8",
    "IA": "#D95F02",
    "NE": "#7570B3",
}

UNMAPPED_LABEL = "Unmapped / No Data"
UNMAPPED_COLOR = "#D5D5D5"

MONTH_ABBR = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]

FIGURE_DPI = 300

plt.rcParams.update(
    {
        "figure.dpi": 120,
        "savefig.dpi": FIGURE_DPI,
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.titlesize": 11,
        "axes.labelsize": 9,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    }
)


def crop_color(name: str) -> str:
    """Return a stable colour for a CDL crop class."""
    return CROP_COLORS.get(name, CROP_COLORS["Other"])


def crop_legend_handles(names: list[str] | None = None) -> list[Patch]:
    """Build legend patches for the crop classes present in a figure."""
    selected = names or CROP_ORDER
    return [
        Patch(facecolor=crop_color(name), edgecolor="#333333", label=name)
        for name in selected
    ]


def text_color_for(hex_color: str) -> str:
    """Pick black or white text for readable labels on a coloured cell."""
    red, green, blue = to_rgb(hex_color)
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return "white" if luminance < 0.55 else "#111111"


def save_figure(fig: plt.Figure, path: Path) -> Path:
    """Write a 300 dpi PNG and close the figure."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=FIGURE_DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def add_figure_header(
    fig: plt.Figure,
    title: str,
    subtitle: str,
    *,
    title_y: float = 0.985,
    subtitle_y: float = 0.941,
) -> None:
    """Apply the shared title/subtitle hierarchy used by every figure."""
    fig.suptitle(title, fontsize=13, fontweight="bold", y=title_y)
    fig.text(
        0.5,
        subtitle_y,
        subtitle,
        ha="center",
        va="top",
        fontsize=8.3,
        color="#333333",
    )


def add_figure_footer(fig: plt.Figure, text: str, *, y: float = 0.012) -> None:
    """Apply the shared small-print footer used by every figure."""
    fig.text(
        0.5,
        y,
        text,
        ha="center",
        va="bottom",
        fontsize=6.8,
        color="#444444",
        linespacing=1.35,
    )
