"""Plotly figure builders for the Soil & Sustainability section."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go

GRID_COLOR = "#E2E8F0"
TEXT_COLOR = "#0F172A"
MUTED_COLOR = "#475569"

DRAINAGE_COLORS: dict[str, str] = {
    "Well drained": "#15803D",
    "Moderately well drained": "#65A30D",
    "Somewhat excessively drained": "#0D9488",
    "Excessively drained": "#0EA5E9",
    "Somewhat poorly drained": "#D97706",
    "Poorly drained": "#B45309",
    "Very poorly drained": "#7C3AED",
}
DEFAULT_DRAINAGE_COLOR = "#64748B"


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
        margin={"l": 68, "r": 28, "t": 92, "b": 84},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font={"family": "sans-serif", "size": 12, "color": TEXT_COLOR},
        hoverlabel={"bgcolor": "#FFFFFF", "font": {"size": 12, "color": TEXT_COLOR}},
        showlegend=show_legend,
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.18,
            "xanchor": "left",
            "x": 0.0,
            "font": {"size": 11},
            "title": {"font": {"size": 11}},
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


def _format_optional(value: object, pattern: str = ".2f", suffix: str = "") -> str:
    if value is None:
        return "n/a"
    try:
        converted = float(value)
    except (TypeError, ValueError):
        return "n/a"
    if pd.isna(converted):
        return "n/a"
    return f"{converted:{pattern}}{suffix}"


def _status_value(row: pd.Series) -> str:
    status = str(row.get("score_status") or "unavailable")
    if status == "complete":
        return f"{float(row['resilience_score']):.1f} / 100 (complete)"
    if status == "incomplete":
        missing = str(row.get("missing_components") or "components")
        return f"Incomplete — missing {missing}"
    return "Unavailable — no SSURGO summary"


def build_soil_bubble_figure(
    resilience: pd.DataFrame,
    boundaries: pd.DataFrame,
    selected_field_id: str | None = None,
) -> go.Figure:
    """OM versus AWS bubble chart sized by field acreage.

    Bubble color follows the documented SSURGO drainage class; hover text also
    shows the erosion-risk screening metadata. Only fields with an SSURGO
    summary and both OM and AWS values are plotted. No missing field is imputed.
    """

    title = "Soil organic matter vs available water storage"
    subtitle = (
        "SSURGO field summaries · bubble area = field acreage · "
        "color = documented drainage class · hover includes erosion screening"
    )
    fig = go.Figure()

    if resilience is None or resilience.empty:
        _add_empty_annotation(fig, "No SSURGO soil summary is available.")
        _base_layout(fig, title=title, subtitle=subtitle, height=470, show_legend=False)
        return fig

    frame = resilience.copy()
    frame["field_id"] = frame["field_id"].astype(str)
    frame["avg_om_pct"] = pd.to_numeric(frame.get("avg_om_pct"), errors="coerce")
    frame["total_aws_inches"] = pd.to_numeric(
        frame.get("total_aws_inches"), errors="coerce"
    )
    if boundaries is not None and not boundaries.empty and "field_id" in boundaries.columns:
        acres = (
            boundaries[["field_id", "area_acres"]]
            .assign(field_id=lambda item: item["field_id"].astype(str))
            .set_index("field_id")["area_acres"]
            .pipe(pd.to_numeric, errors="coerce")
        )
        frame["field_acres"] = frame["field_id"].map(acres)
    else:
        frame["field_acres"] = np.nan
    frame["field_acres"] = frame["field_acres"].fillna(0.0)

    if not frame["soil_available"].astype(bool).any():
        _add_empty_annotation(
            fig,
            "No SSURGO soil summary is available for any field; no bubble or resilience score is plotted.",
        )
        _base_layout(fig, title=title, subtitle=subtitle, height=470, show_legend=False)
        return fig

    plottable = frame.loc[
        frame["soil_available"].astype(bool)
        & frame["avg_om_pct"].notna()
        & frame["total_aws_inches"].notna()
    ].copy()
    if plottable.empty:
        _add_empty_annotation(
            fig,
            "No soil-covered field has both OM and AWS values; no bubble is plotted.",
        )
        _base_layout(fig, title=title, subtitle=subtitle, height=470, show_legend=False)
        return fig

    max_acres = float(plottable["field_acres"].max())
    sizeref = max_acres / (38.0**2) if max_acres > 0 else 1.0

    drainage_values = (
        plottable["drainage_class"].fillna("Not reported").astype(str).unique().tolist()
    )
    ordered_drainage = sorted(
        drainage_values,
        key=lambda value: (
            value == "Not reported",
            list(DRAINAGE_COLORS).index(value)
            if value in DRAINAGE_COLORS
            else len(DRAINAGE_COLORS),
            value,
        ),
    )
    for drainage in ordered_drainage:
        subset = plottable.loc[
            plottable["drainage_class"].fillna("Not reported").astype(str).eq(drainage)
        ].copy()
        hover_text = []
        for row in subset.itertuples(index=False):
            hover_text.append(
                f"<b>{row.field_id}</b> · {float(row.field_acres):,.1f} ac<br>"
                f"OM {_format_optional(row.avg_om_pct, '.2f', '%')} · "
                f"AWS {_format_optional(row.total_aws_inches, '.2f', ' in')}<br>"
                f"pH {_format_optional(row.avg_ph, '.2f')} · "
                f"CEC {_format_optional(row.avg_cec, '.1f')}<br>"
                f"Texture clay {_format_optional(row.avg_clay_pct, '.1f', '%')} / "
                f"sand {_format_optional(row.avg_sand_pct, '.1f', '%')}<br>"
                f"Drainage: {drainage} · "
                f"Erosion screening: {getattr(row, 'erosion_risk', None) or 'n/a'}<br>"
                f"Resilience: {_status_value(pd.Series(row._asdict()))}"
            )
        fig.add_trace(
            go.Scatter(
                x=subset["avg_om_pct"],
                y=subset["total_aws_inches"],
                mode="markers+text",
                name=drainage,
                text=subset["field_id"],
                textposition="top center",
                textfont={"size": 11, "color": TEXT_COLOR},
                customdata=np.column_stack(
                    [
                        subset["field_id"].astype(str),
                        subset["field_acres"].astype(float),
                    ]
                ),
                hovertext=hover_text,
                hovertemplate="%{hovertext}<extra></extra>",
                marker={
                    "size": subset["field_acres"],
                    "sizemode": "area",
                    "sizeref": sizeref,
                    "sizemin": 12,
                    "color": DRAINAGE_COLORS.get(drainage, DEFAULT_DRAINAGE_COLOR),
                    "opacity": 0.80,
                    "line": {"color": "#FFFFFF", "width": 1.4},
                },
            )
        )

    selected = plottable.loc[plottable["field_id"].eq(str(selected_field_id or ""))]
    if not selected.empty:
        row = selected.iloc[0]
        fig.add_trace(
            go.Scatter(
                x=[row["avg_om_pct"]],
                y=[row["total_aws_inches"]],
                mode="markers",
                name="Selected field",
                hoverinfo="skip",
                marker={
                    "size": max(22.0, 1.35 * (38.0 * np.sqrt(
                        max(float(row["field_acres"]), 0.0) / max_acres
                    ) if max_acres > 0 else 20.0)),
                    "symbol": "circle-open",
                    "color": "rgba(0,0,0,0)",
                    "line": {"color": TEXT_COLOR, "width": 3.0},
                },
            )
        )
        fig.add_annotation(
            x=float(row["avg_om_pct"]),
            y=float(row["total_aws_inches"]),
            text=f"Selected · {row['field_id']}",
            showarrow=False,
            yshift=28,
            font={"size": 10, "color": TEXT_COLOR},
            bgcolor="rgba(255,255,255,0.82)",
            bordercolor="#CBD5E1",
            borderwidth=0.6,
        )
    else:
        fig.add_annotation(
            text=(
                f"Selected field {selected_field_id} has no SSURGO soil summary; "
                "no bubble or resilience score is shown."
            ),
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.02,
            yanchor="bottom",
            showarrow=False,
            font={"size": 11, "color": MUTED_COLOR},
            bgcolor="rgba(255,255,255,0.88)",
        )

    _base_layout(fig, title=title, subtitle=subtitle, height=490)
    fig.update_xaxes(title_text="Soil organic matter (%)")
    fig.update_yaxes(title_text="Available water storage (in)")
    fig.update_layout(hovermode="closest")
    return fig


def component_score_frame(resilience: pd.DataFrame) -> pd.DataFrame:
    """Return a presentation-formatted component-score table.

    Numeric scores are rounded only for display (one decimal place), and
    missing entries are shown as an em dash. The underlying resilience frame
    retains the full-precision values and missing markers.
    """

    columns = [
        "Field",
        "Status",
        "OM score",
        "AWS score",
        "pH score",
        "Erosion score",
        "Drainage score",
        "Resilience score",
        "Available weight (%)",
        "Available components",
        "Missing components",
    ]
    if resilience is None or resilience.empty:
        return pd.DataFrame(columns=columns)

    def display_number(value: object) -> str:
        if value is None:
            return "—"
        try:
            if pd.isna(value):
                return "—"
            return f"{float(value):.1f}"
        except (TypeError, ValueError):
            return "—"

    def display_text(value: object) -> str:
        if value is None:
            return "—"
        try:
            if pd.isna(value):
                return "—"
        except (TypeError, ValueError):
            pass
        text = str(value).strip()
        return text if text else "—"

    rows: list[dict] = []
    for _, row in resilience.iterrows():
        rows.append(
            {
                "Field": str(row["field_id"]),
                "Status": display_text(row.get("status_label")),
                "OM score": display_number(row.get("om_score")),
                "AWS score": display_number(row.get("aws_score")),
                "pH score": display_number(row.get("ph_score")),
                "Erosion score": display_number(row.get("erosion_score")),
                "Drainage score": display_number(row.get("drainage_score")),
                "Resilience score": display_number(row.get("resilience_score")),
                "Available weight (%)": display_number(
                    row.get("available_weight_pct")
                ),
                "Available components": display_text(
                    row.get("available_components")
                ),
                "Missing components": display_text(row.get("missing_components")),
            }
        )
    return pd.DataFrame(rows, columns=columns)
