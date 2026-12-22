"""Plotly figure builders for the Rotation & Crops section."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from .rotation import (
    CROP_DISTRIBUTION_CATEGORIES,
    RotationContext,
    rotation_heatmap_data,
)

GRID_COLOR = "#E2E8F0"
TEXT_COLOR = "#0F172A"
MUTED_COLOR = "#475569"

# Discrete crop/source codes used in the categorical heatmap.
ROTATION_CODE_LABELS: tuple[str, ...] = (
    "Not available",
    "Corn · CDL",
    "Soybeans · CDL",
    "Other · CDL",
    "Corn · label-only",
    "Soybeans · label-only",
    "Other · label-only",
)
ROTATION_CODE_COLORS: tuple[str, ...] = (
    "#F1F5F9",  # unavailable
    "#D97706",  # Corn CDL
    "#15803D",  # Soybeans CDL
    "#64748B",  # Other CDL
    "#FBBF24",  # Corn label-only
    "#4ADE80",  # Soybeans label-only
    "#94A3B8",  # Other label-only
)


def _title_dict(title: str, subtitle: str) -> dict[str, Any]:
    return {
        "text": (
            f"{title}<br><span style='font-size:12px;font-weight:normal;"
            f"color:{MUTED_COLOR}'>{subtitle}</span>"
        ),
        "x": 0.0,
        "xanchor": "left",
        "font": {"size": 17, "color": TEXT_COLOR},
    }


def _base_layout(
    fig: go.Figure,
    *,
    title: str,
    subtitle: str,
    height: int,
    show_legend: bool = True,
) -> go.Figure:
    fig.update_layout(
        title=_title_dict(title, subtitle),
        height=height,
        margin={"l": 76, "r": 96, "t": 100, "b": 84},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font={"family": "sans-serif", "size": 12, "color": TEXT_COLOR},
        hoverlabel={"bgcolor": "#FFFFFF", "font": {"size": 12, "color": TEXT_COLOR}},
        showlegend=show_legend,
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.20,
            "xanchor": "left",
            "x": 0.0,
            "font": {"size": 11},
        },
    )
    fig.update_xaxes(
        showgrid=True,
        gridcolor=GRID_COLOR,
        gridwidth=1,
        linecolor="#CBD5E1",
        tickfont={"color": MUTED_COLOR, "size": 11},
        title_font={"size": 12, "color": TEXT_COLOR},
        zeroline=False,
    )
    fig.update_yaxes(
        showgrid=True,
        gridcolor=GRID_COLOR,
        gridwidth=1,
        linecolor="#CBD5E1",
        tickfont={"color": MUTED_COLOR, "size": 11},
        title_font={"size": 12, "color": TEXT_COLOR},
        zeroline=False,
    )
    return fig


def _add_empty_annotation(fig: go.Figure, text: str) -> None:
    fig.add_annotation(
        text=text,
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.5,
        showarrow=False,
        font={"size": 14, "color": MUTED_COLOR},
        align="center",
    )


def _discrete_colorscale() -> list[list[Any]]:
    colors = ROTATION_CODE_COLORS
    count = len(colors)
    scale: list[list[Any]] = []
    for index, color in enumerate(colors):
        scale.append([index / count, color])
        scale.append([(index + 1) / count, color])
    return scale


def build_rotation_heatmap_figure(
    history: pd.DataFrame,
    field_id: str,
    year: int,
) -> go.Figure:
    """Categorical field-by-year crop rotation heatmap with selection outline."""

    title = "Crop rotation history · field × year"
    subtitle = (
        "2019–2023 CDL composition primary crop · 2024–2025 label-only where "
        "supported (*) · outlined cell is the shared sidebar selection"
    )
    fig = go.Figure()
    data = rotation_heatmap_data(history)
    if not data.fields or not data.years:
        _add_empty_annotation(fig, "No crop history is available for any field.")
        _base_layout(fig, title=title, subtitle=subtitle, height=520, show_legend=False)
        return fig

    year_labels = [str(value) for value in data.years]
    fields = list(data.fields)
    text = data.text_matrix.astype(object)
    # Include the source and purity in hover customdata without altering labels.
    custom = np.empty((len(fields), len(data.years)), dtype=object)
    for i in range(len(fields)):
        for j in range(len(data.years)):
            source = str(data.source_matrix[i, j] or "")
            custom[i, j] = source

    fig.add_trace(
        go.Heatmap(
            z=data.code_matrix.astype(float),
            x=year_labels,
            y=fields,
            zmin=-0.5,
            zmax=len(ROTATION_CODE_LABELS) - 0.5,
            colorscale=_discrete_colorscale(),
            xgap=2,
            ygap=2,
            text=text,
            texttemplate="%{text}",
            textfont={"size": 11, "color": TEXT_COLOR},
            customdata=custom,
            colorbar={
                "title": {"text": "Crop / source", "side": "right"},
                "thickness": 14,
                "len": 0.90,
                "outlinewidth": 0,
                "tickmode": "array",
                "tickvals": list(range(len(ROTATION_CODE_LABELS))),
                "ticktext": list(ROTATION_CODE_LABELS),
                "tickfont": {"size": 10},
            },
            hovertemplate=(
                "Field %{y} · %{x}<br>%{text}<br>%{customdata}<extra></extra>"
            ),
        )
    )

    if str(field_id) in fields and int(year) in data.years:
        x_index = data.years.index(int(year))
        y_index = fields.index(str(field_id))
        fig.add_shape(
            type="rect",
            x0=x_index - 0.5,
            x1=x_index + 0.5,
            y0=y_index - 0.5,
            y1=y_index + 0.5,
            line={"color": TEXT_COLOR, "width": 3},
            fillcolor="rgba(0,0,0,0)",
        )

    _base_layout(
        fig,
        title=title,
        subtitle=subtitle,
        height=560,
        show_legend=False,
    )
    fig.update_xaxes(
        title_text="Year",
        type="category",
        categoryorder="array",
        categoryarray=year_labels,
        tickmode="array",
        tickvals=year_labels,
        ticktext=year_labels,
        range=[-0.5, len(year_labels) - 0.5],
        showgrid=False,
        tickangle=0,
    )
    fig.update_yaxes(
        title_text="Field",
        type="category",
        categoryorder="array",
        categoryarray=fields,
        tickmode="array",
        tickvals=fields,
        ticktext=fields,
        autorange="reversed",
        showgrid=False,
    )
    fig.update_layout(hovermode="closest")
    return fig


def build_crop_distribution_figure(context: RotationContext) -> go.Figure:
    """Grouped bars comparing selected field and farm 2019-2023 CDL mix."""

    field_id = context.field_id
    title = f"Crop distribution comparison · {field_id} vs farm"
    subtitle = (
        "Mean 2019–2023 CDL pixel share by crop category · "
        "farm mean area-weighted by field acres"
    )
    fig = go.Figure()
    distribution = context.distribution
    farm_mix = context.farm_mix
    selected_values: dict[str, float | None] = {}
    if distribution is not None and not distribution.empty:
        rows = distribution.loc[distribution["field_id"].eq(str(field_id))]
        selected_values = {
            str(row["category"]): (
                float(row["mean_pct"]) if pd.notna(row.get("mean_pct")) else None
            )
            for _, row in rows.iterrows()
        }
    farm_values: dict[str, float | None] = {}
    if farm_mix is not None and not farm_mix.empty:
        farm_values = {
            str(row["category"]): (
                float(row["farm_mean_pct"])
                if pd.notna(row.get("farm_mean_pct"))
                else None
            )
            for _, row in farm_mix.iterrows()
        }
    if not selected_values or all(value is None for value in selected_values.values()):
        _add_empty_annotation(
            fig,
            f"No 2019–2023 CDL composition is available for {field_id}.",
        )
        _base_layout(fig, title=title, subtitle=subtitle, height=420)
        return fig

    categories = list(CROP_DISTRIBUTION_CATEGORIES)
    selected_y = [selected_values.get(category) for category in categories]
    farm_y = [farm_values.get(category) for category in categories]
    fig.add_trace(
        go.Bar(
            x=categories,
            y=selected_y,
            name=f"{field_id} mean",
            marker_color="#2563EB",
            text=[f"{value:.1f}%" if value is not None else "n/a" for value in selected_y],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{x}<br>" + field_id + " mean %{y:.1f}%<extra></extra>",
        )
    )
    if any(value is not None for value in farm_y):
        fig.add_trace(
            go.Bar(
                x=categories,
                y=farm_y,
                name="Farm area-weighted mean",
                marker_color="#94A3B8",
                text=[f"{value:.1f}%" if value is not None else "n/a" for value in farm_y],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{x}<br>Farm mean %{y:.1f}%<extra></extra>",
            )
        )
    _base_layout(fig, title=title, subtitle=subtitle, height=460)
    fig.update_xaxes(title_text="Crop category", title_standoff=8)
    fig.update_yaxes(title_text="Mean CDL pixel share (%)", range=[0, 105])
    fig.update_layout(
        barmode="group",
        hovermode="x unified",
        margin={"l": 76, "r": 28, "t": 100, "b": 150},
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.34,
            "xanchor": "left",
            "x": 0.0,
            "font": {"size": 11},
        },
    )
    return fig
