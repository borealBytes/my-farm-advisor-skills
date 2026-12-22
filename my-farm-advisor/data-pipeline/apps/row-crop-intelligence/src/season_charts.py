"""Plotly figure builders for the Phase 3 Season Story and Weather sections."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .season import (
    FROST_F,
    GDD_MILESTONE_F,
    HEAT_DAY_F,
    HOT_DAY_F,
    MONTH_LABELS,
    SEASON_END_MONTH,
    SEASON_START_MONTH,
    SeasonStoryContext,
    WeatherContext,
    prepare_daily_weather,
)

NDVI_COLOR = "#15803D"
NDVI_BAND_COLOR = "rgba(21, 128, 61, 0.22)"
PRECIP_COLOR = "#2563EB"
TMAX_COLOR = "#DC2626"
TMIN_COLOR = "#2563EB"
GDD_COLOR = "#B45309"
HOT_THRESHOLD_COLOR = "#DC2626"
HEAT_THRESHOLD_COLOR = "#F97316"
FROST_THRESHOLD_COLOR = "#0EA5E9"
GRID_COLOR = "#E2E8F0"
TEXT_COLOR = "#0F172A"
MUTED_COLOR = "#475569"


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
        margin={"l": 58, "r": 26, "t": 86, "b": 72},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font={"family": "sans-serif", "size": 12, "color": TEXT_COLOR},
        hoverlabel={"bgcolor": "#FFFFFF", "font": {"size": 12, "color": TEXT_COLOR}},
        showlegend=show_legend,
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.13,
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


def _season_x_axis(start: pd.Timestamp, end: pd.Timestamp) -> dict[str, Any]:
    return {
        "range": [start, end],
        "dtick": "M1",
        "tickformat": "%b",
        "showgrid": True,
        "gridcolor": GRID_COLOR,
        "showspikes": True,
        "spikemode": "across",
        "spikesnap": "cursor",
        "spikecolor": "#64748B",
        "spikethickness": 1,
        "spikedash": "dot",
    }


def _season_bounds(year: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    start = pd.Timestamp(year=int(year), month=SEASON_START_MONTH, day=1)
    end = pd.Timestamp(year=int(year), month=SEASON_END_MONTH, day=31)
    return start, end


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


def _add_precip_panel(
    fig: go.Figure,
    daily: pd.DataFrame,
    *,
    row: int,
    events: pd.DataFrame | None = None,
) -> None:
    fig.add_trace(
        go.Bar(
            x=daily["date"],
            y=daily["precip_in"],
            name="Daily precipitation",
            marker_color=PRECIP_COLOR,
            marker_line_width=0,
            hovertemplate="%{x|%b %d, %Y}<br>%{y:.2f} in<extra></extra>",
        ),
        row=row,
        col=1,
    )
    fig.update_yaxes(title_text="Precip (in)", row=row, col=1)
    if events is not None and not events.empty:
        rain_events = events.loc[events["category"].eq("heavy_rain")]
        if not rain_events.empty:
            event = rain_events.iloc[0]
            fig.add_annotation(
                x=pd.Timestamp(event["date_start"]),
                y=float(event["value"]),
                text=f"{float(event['value']):.2f} in · {pd.Timestamp(event['date_start']).strftime('%b %d')}",
                showarrow=True,
                arrowhead=2,
                ax=0,
                ay=-24,
                font={"size": 10, "color": PRECIP_COLOR},
                bgcolor="rgba(255,255,255,0.82)",
                bordercolor=PRECIP_COLOR,
                borderwidth=0.6,
                row=row,
                col=1,
            )


def _add_temperature_panel(
    fig: go.Figure,
    daily: pd.DataFrame,
    *,
    row: int,
    events: pd.DataFrame | None = None,
) -> None:
    fig.add_trace(
        go.Scatter(
            x=daily["date"],
            y=daily["temp_max_f"],
            mode="lines",
            name="Daily high",
            line={"color": TMAX_COLOR, "width": 1.25},
            hovertemplate="%{x|%b %d, %Y}<br>High %{y:.1f} °F<extra></extra>",
        ),
        row=row,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=daily["date"],
            y=daily["temp_min_f"],
            mode="lines",
            name="Daily low",
            line={"color": TMIN_COLOR, "width": 1.25},
            hovertemplate="%{x|%b %d, %Y}<br>Low %{y:.1f} °F<extra></extra>",
        ),
        row=row,
        col=1,
    )
    fig.add_hline(
        y=HOT_DAY_F,
        line={"color": HOT_THRESHOLD_COLOR, "width": 1.1, "dash": "dot"},
        annotation_text=f"{HOT_DAY_F:.0f} °F hot threshold",
        annotation_position="top right",
        annotation_font={"size": 10, "color": HOT_THRESHOLD_COLOR},
        row=row,
        col=1,
    )
    fig.add_hline(
        y=HEAT_DAY_F,
        line={"color": HEAT_THRESHOLD_COLOR, "width": 1.1, "dash": "dash"},
        annotation_text=f"{HEAT_DAY_F:.0f} °F heat threshold",
        annotation_position="top left",
        annotation_font={"size": 10, "color": HEAT_THRESHOLD_COLOR},
        row=row,
        col=1,
    )
    fig.add_hline(
        y=FROST_F,
        line={"color": FROST_THRESHOLD_COLOR, "width": 1.1, "dash": "dash"},
        annotation_text=f"{FROST_F:.0f} °F frost threshold",
        annotation_position="bottom right",
        annotation_font={"size": 10, "color": FROST_THRESHOLD_COLOR},
        row=row,
        col=1,
    )
    if events is not None and not events.empty:
        heat_events = events.loc[events["category"].eq("heat_extreme")]
        if not heat_events.empty:
            event = heat_events.iloc[0]
            fig.add_annotation(
                x=pd.Timestamp(event["date_start"]),
                y=float(event["value"]),
                text=f"{float(event['value']):.1f} °F · {pd.Timestamp(event['date_start']).strftime('%b %d')}",
                showarrow=True,
                arrowhead=2,
                ax=0,
                ay=-26,
                font={"size": 10, "color": TMAX_COLOR},
                bgcolor="rgba(255,255,255,0.82)",
                bordercolor=TMAX_COLOR,
                borderwidth=0.6,
                row=row,
                col=1,
            )
    fig.update_yaxes(title_text="Temp (°F)", row=row, col=1)


def _add_gdd_panel(
    fig: go.Figure,
    daily: pd.DataFrame,
    *,
    row: int,
    events: pd.DataFrame | None = None,
) -> None:
    fig.add_trace(
        go.Scatter(
            x=daily["date"],
            y=daily["gdd_f_cumulative"],
            mode="lines",
            name="Cumulative GDD",
            line={"color": GDD_COLOR, "width": 2.0},
            fill="tozeroy",
            fillcolor="rgba(180, 83, 9, 0.10)",
            hovertemplate="%{x|%b %d, %Y}<br>%{y:,.0f} °F-days<extra></extra>",
        ),
        row=row,
        col=1,
    )
    milestone_events = (
        events.loc[events["category"].eq("gdd_milestone")]
        if events is not None and not events.empty
        else pd.DataFrame()
    )
    if not milestone_events.empty:
        event = milestone_events.iloc[0]
        reached_date = pd.Timestamp(event["date_start"])
        reached_value = float(
            daily.loc[daily["date"].eq(reached_date), "gdd_f_cumulative"].iloc[0]
        )
        fig.add_trace(
            go.Scatter(
                x=[reached_date],
                y=[reached_value],
                mode="markers",
                name="2,000 °F-day milestone",
                marker={"size": 9, "color": GDD_COLOR, "line": {"color": "#FFFFFF", "width": 1}},
                hovertemplate="%{x|%b %d, %Y}<br>2,000 °F-days<extra></extra>",
            ),
            row=row,
            col=1,
        )
        fig.add_annotation(
            x=reached_date,
            y=reached_value,
            text=f"2,000 °F-days · {reached_date.strftime('%b %d')}",
            showarrow=True,
            arrowhead=2,
            ax=0,
            ay=-24,
            font={"size": 10, "color": GDD_COLOR},
            bgcolor="rgba(255,255,255,0.82)",
            bordercolor=GDD_COLOR,
            borderwidth=0.6,
            row=row,
            col=1,
        )
    fig.update_yaxes(title_text="GDD (°F-days)", row=row, col=1)


def _add_ndvi_panel(
    fig: go.Figure,
    context: SeasonStoryContext,
) -> None:
    observations = context.observations
    if observations is None or observations.empty:
        fig.add_annotation(
            text=(
                f"No tidy acquisition-level NDVI observations are available for "
                f"{context.field_id} in {context.year}."
            ),
            xref="x domain",
            yref="y domain",
            x=0.5,
            y=0.5,
            showarrow=False,
            font={"size": 13, "color": MUTED_COLOR},
            row=1,
            col=1,
        )
        fig.update_yaxes(title_text="NDVI", range=[0, 1], row=1, col=1)
        return

    band_x: list[Any] = []
    band_y: list[Any] = []
    for row in observations.itertuples(index=False):
        p05 = getattr(row, "ndvi_p05", None)
        p95 = getattr(row, "ndvi_p95", None)
        if p05 is not None and p95 is not None and pd.notna(p05) and pd.notna(p95):
            date = pd.Timestamp(row.scene_date)
            band_x.extend([date, date, None])
            band_y.extend([float(p05), float(p95), None])
    if band_x:
        fig.add_trace(
            go.Scatter(
                x=band_x,
                y=band_y,
                mode="lines",
                name="p05-p95 range at acquisition dates",
                line={"color": NDVI_BAND_COLOR, "width": 9},
                connectgaps=False,
                hoverinfo="skip",
            ),
            row=1,
            col=1,
        )

    customdata = []
    for row in observations.itertuples(index=False):
        p05 = getattr(row, "ndvi_p05", None)
        p95 = getattr(row, "ndvi_p95", None)
        customdata.append(
            [
                f"{float(p05):.3f}" if p05 is not None and pd.notna(p05) else "n/a",
                f"{float(p95):.3f}" if p95 is not None and pd.notna(p95) else "n/a",
            ]
        )
    fig.add_trace(
        go.Scatter(
            x=observations["scene_date"],
            y=observations["ndvi_mean"],
            mode="markers",
            name="NDVI mean observation",
            marker={
                "size": 11,
                "color": NDVI_COLOR,
                "line": {"color": "#FFFFFF", "width": 1.5},
            },
            customdata=customdata,
            hovertemplate=(
                "%{x|%b %d, %Y}<br>NDVI mean %{y:.3f}"
                "<br>p05-p95 %{customdata[0]}-%{customdata[1]}<extra></extra>"
            ),
        ),
        row=1,
        col=1,
    )

    for gap in context.gap_warnings:
        fig.add_vrect(
            x0=gap["start"],
            x1=gap["end"],
            fillcolor="#F59E0B",
            opacity=0.13,
            line_width=0,
            row=1,
            col=1,
        )
    if context.gap_warnings:
        largest = max(context.gap_warnings, key=lambda item: item["days"])
        midpoint = largest["start"] + (largest["end"] - largest["start"]) / 2
        fig.add_annotation(
            x=midpoint,
            y=0.96,
            xref="x",
            yref="y domain",
            text=f"{largest['days']}-day NDVI gap",
            showarrow=False,
            font={"size": 10, "color": "#92400E"},
            bgcolor="rgba(255,251,235,0.88)",
            bordercolor="#F59E0B",
            borderwidth=0.6,
        )

    if context.ndvi_peak is not None:
        peak_date = context.ndvi_peak.get("date")
        peak_mean = context.ndvi_peak.get("ndvi_mean")
        if peak_date is not None and pd.notna(peak_date) and peak_mean is not None:
            fig.add_annotation(
                x=pd.Timestamp(peak_date),
                y=float(peak_mean),
                text=(
                    f"Peak {float(peak_mean):.3f} · "
                    f"{pd.Timestamp(peak_date).strftime('%b %d')}"
                ),
                showarrow=True,
                arrowhead=2,
                ax=0,
                ay=-28,
                font={"size": 10, "color": NDVI_COLOR},
                bgcolor="rgba(255,255,255,0.85)",
                bordercolor=NDVI_COLOR,
                borderwidth=0.6,
            )
    fig.update_yaxes(title_text="NDVI", range=[0, 1], row=1, col=1)


def build_four_panel_season_figure(context: SeasonStoryContext) -> go.Figure:
    """Build the synchronized four-panel ia-r3 Season Story figure."""

    start, end = _season_bounds(context.year)
    observation_count = int(len(context.observations))
    crop_text = f" · {context.crop_name}" if context.crop_name else ""
    titles = (
        f"A · NDVI observations ({observation_count} acquisitions)",
        "B · Daily precipitation",
        "C · Daily min/max temperature",
        "D · Cumulative GDD",
    )
    fig = make_subplots(
        rows=4,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.055,
        row_heights=[1.25, 0.95, 1.0, 0.95],
        subplot_titles=titles,
    )
    _add_ndvi_panel(fig, context)
    if context.daily is None or context.daily.empty:
        for row in (2, 3, 4):
            fig.add_annotation(
                text=f"No daily weather available for {context.field_id} in {context.year}.",
                xref="x domain",
                yref="y domain",
                x=0.5,
                y=0.5,
                showarrow=False,
                font={"size": 12, "color": MUTED_COLOR},
                row=row,
                col=1,
            )
    else:
        _add_precip_panel(fig, context.daily, row=2, events=context.events)
        _add_temperature_panel(fig, context.daily, row=3, events=context.events)
        _add_gdd_panel(fig, context.daily, row=4, events=context.events)

    for row in range(1, 5):
        fig.update_xaxes(**_season_x_axis(start, end), row=row, col=1)
        if row < 4:
            fig.update_xaxes(showticklabels=False, row=row, col=1)
    fig.update_xaxes(title_text="Growing-season date (April 1-October 31)", row=4, col=1)
    fig.update_layout(
        hovermode="x unified",
        title=_title_dict(
            f"Season story · {context.field_id} · {context.year}{crop_text}",
            (
                "April 1-October 31 · discrete Sentinel-2 NDVI observations at "
                "acquisition dates (no interpolation) · NASA POWER modeled "
                "gridded weather (not on-farm station observations)"
            ),
        ),
        height=1010,
        margin={"l": 64, "r": 28, "t": 92, "b": 124},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font={"family": "sans-serif", "size": 12, "color": TEXT_COLOR},
        showlegend=True,
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.105,
            "xanchor": "center",
            "x": 0.5,
            "font": {"size": 11.5},
            "bgcolor": "rgba(255,255,255,0.94)",
            "bordercolor": "#CBD5E1",
            "borderwidth": 1,
            "itemsizing": "constant",
            "tracegroupgap": 10,
        },
        hoverlabel={"bgcolor": "#FFFFFF", "font": {"size": 12, "color": TEXT_COLOR}},
    )
    fig.update_yaxes(
        showgrid=True,
        gridcolor=GRID_COLOR,
        linecolor="#CBD5E1",
        tickfont={"color": MUTED_COLOR, "size": 11},
        title_font={"size": 12, "color": TEXT_COLOR},
        zeroline=False,
    )
    return fig


def build_weather_only_figure(context: SeasonStoryContext) -> go.Figure:
    """Build a three-panel weather figure for fields without tidy NDVI."""

    start, end = _season_bounds(context.year)
    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.075,
        row_heights=[1.0, 1.0, 0.95],
        subplot_titles=(
            "A · Daily precipitation",
            "B · Daily min/max temperature",
            "C · Cumulative GDD",
        ),
    )
    if context.daily is None or context.daily.empty:
        for row in (1, 2, 3):
            fig.add_annotation(
                text=f"No daily weather available for {context.field_id} in {context.year}.",
                xref="x domain",
                yref="y domain",
                x=0.5,
                y=0.5,
                showarrow=False,
                font={"size": 12, "color": MUTED_COLOR},
                row=row,
                col=1,
            )
    else:
        _add_precip_panel(fig, context.daily, row=1, events=None)
        _add_temperature_panel(fig, context.daily, row=2, events=None)
        _add_gdd_panel(fig, context.daily, row=3, events=None)

    for row in range(1, 4):
        fig.update_xaxes(**_season_x_axis(start, end), row=row, col=1)
        if row < 3:
            fig.update_xaxes(showticklabels=False, row=row, col=1)
    fig.update_xaxes(title_text="Growing-season date (April 1-October 31)", row=3, col=1)
    fig.update_layout(
        hovermode="x unified",
        title=_title_dict(
            f"Field weather · {context.field_id} · {context.year}",
            (
                "April 1-October 31 · NASA POWER modeled gridded weather "
                "(not on-farm station observations) · detailed NDVI not plotted"
            ),
        ),
        height=760,
        margin={"l": 64, "r": 28, "t": 92, "b": 78},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font={"family": "sans-serif", "size": 12, "color": TEXT_COLOR},
        showlegend=True,
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.11,
            "xanchor": "left",
            "x": 0.0,
            "font": {"size": 11},
        },
        hoverlabel={"bgcolor": "#FFFFFF", "font": {"size": 12, "color": TEXT_COLOR}},
    )
    fig.update_yaxes(
        showgrid=True,
        gridcolor=GRID_COLOR,
        linecolor="#CBD5E1",
        tickfont={"color": MUTED_COLOR, "size": 11},
        title_font={"size": 12, "color": TEXT_COLOR},
        zeroline=False,
    )
    return fig


def build_ndvi_composite_figure(
    composite_yearly: pd.DataFrame,
    field_id: str,
    selected_year: int,
) -> go.Figure:
    """Build a yearly composite scene-count chart for ia-r1/ia-r2 metadata."""

    fig = go.Figure()
    if composite_yearly is None or composite_yearly.empty:
        _add_empty_annotation(
            fig,
            f"No NDVI yearly composite metadata is available for {field_id}.",
        )
    else:
        frame = composite_yearly.sort_values("year").copy()
        colors = [
            "#166534" if int(year) == int(selected_year) else "#86EFAC"
            for year in frame["year"]
        ]
        fig.add_trace(
            go.Bar(
                x=frame["year"].astype(str),
                y=frame["scene_count"],
                marker_color=colors,
                text=[
                    f"{int(value)} scenes" if pd.notna(value) else "—"
                    for value in frame["scene_count"]
                ],
                textposition="outside",
                name="Composite scenes",
                hovertemplate=(
                    "%{x}<br>%{y} composite scene(s)"
                    "<br>Yearly composite metadata only<extra></extra>"
                ),
            )
        )
    _base_layout(
        fig,
        title=f"NDVI yearly composite scene counts · {field_id}",
        subtitle=(
            "Yearly composite metadata only — no acquisition-level or daily "
            "tidy NDVI observations exist for this field"
        ),
        height=340,
        show_legend=False,
    )
    fig.update_xaxes(title_text="Year")
    fig.update_yaxes(title_text="Composite scenes", rangemode="tozero")
    return fig


def build_monthly_precip_figure(context: WeatherContext) -> go.Figure:
    """Build monthly precipitation comparison for the selected field-year."""

    fig = go.Figure()
    months = list(MONTH_LABELS.values())
    selected = context.monthly_selected
    climatology = context.monthly_climatology
    if selected is None or selected.empty:
        _add_empty_annotation(
            fig,
            (
                f"No monthly precipitation is available for {context.field_id} "
                f"in {context.year}."
            ),
        )
    else:
        selected_map = {
            str(row["month_label"]): float(row["precip_in"])
            for _, row in selected.iterrows()
        }
        selected_values = [selected_map.get(label, 0.0) for label in months]
        fig.add_trace(
            go.Bar(
                x=months,
                y=selected_values,
                name=f"{context.year} precipitation",
                marker_color=PRECIP_COLOR,
                text=[f"{value:.2f}" for value in selected_values],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{x} " + str(context.year) + "<br>%{y:.2f} in<extra></extra>",
            )
        )
    if climatology is not None and not climatology.empty:
        clim_map = {
            str(row["month_label"]): row for _, row in climatology.iterrows()
        }
        mean_values = [
            float(clim_map[label]["mean_in"]) if label in clim_map else np.nan
            for label in months
        ]
        min_values = [
            float(clim_map[label]["min_in"]) if label in clim_map else np.nan
            for label in months
        ]
        max_values = [
            float(clim_map[label]["max_in"]) if label in clim_map else np.nan
            for label in months
        ]
        upper = [
            max(0.0, max_v - mean_v) if pd.notna(max_v) and pd.notna(mean_v) else 0.0
            for max_v, mean_v in zip(max_values, mean_values)
        ]
        lower = [
            max(0.0, mean_v - min_v) if pd.notna(min_v) and pd.notna(mean_v) else 0.0
            for min_v, mean_v in zip(min_values, mean_values)
        ]
        fig.add_trace(
            go.Scatter(
                x=months,
                y=mean_values,
                mode="lines+markers",
                name="2021-2025 field mean (min-max range)",
                line={"color": TEXT_COLOR, "width": 2.0},
                marker={"size": 7, "color": TEXT_COLOR},
                error_y={
                    "type": "data",
                    "symmetric": False,
                    "array": upper,
                    "arrayminus": lower,
                    "color": "#64748B",
                    "thickness": 1.2,
                    "width": 4,
                },
                hovertemplate="%{x}<br>Mean %{y:.2f} in<extra></extra>",
            )
        )
    _base_layout(
        fig,
        title=(
            f"Monthly precipitation · {context.field_id} {context.year} "
            "vs 2021-2025 field normal"
        ),
        subtitle=(
            "April 1-October 31 · NASA POWER modeled gridded data "
            "(not on-farm station observations)"
        ),
        height=390,
    )
    fig.update_xaxes(title_text="Month", categoryorder="array", categoryarray=months)
    fig.update_yaxes(title_text="Precipitation (in)", rangemode="tozero")
    fig.update_layout(hovermode="x unified", barmode="group")
    return fig


def _heatmap_figure(
    metrics: pd.DataFrame,
    *,
    value_column: str,
    field_id: str,
    year: int,
    title: str,
    subtitle: str,
    colorscale: str,
    colorbar_title: str,
    text_format: str,
    hover_unit: str,
) -> go.Figure:
    fig = go.Figure()
    if metrics is None or metrics.empty or value_column not in metrics.columns:
        _add_empty_annotation(
            fig,
            f"No 2021-2025 seasonal weather records are available for {value_column}.",
        )
        _base_layout(fig, title=title, subtitle=subtitle, height=430, show_legend=False)
        return fig

    years = sorted(int(value) for value in metrics["year"].dropna().unique())
    fields = sorted(str(value) for value in metrics["field_id"].dropna().unique())
    pivot = metrics.pivot_table(
        index="field_id",
        columns="year",
        values=value_column,
        aggfunc="first",
    )
    pivot = pivot.reindex(index=fields, columns=years)
    z = pivot.to_numpy(dtype="float64")
    text = np.empty_like(z, dtype=object)
    for i in range(z.shape[0]):
        for j in range(z.shape[1]):
            value = z[i, j]
            text[i, j] = "—" if np.isnan(value) else format(float(value), text_format)

    valid = z[~np.isnan(z)]
    zmin = float(valid.min()) if valid.size else 0.0
    zmax = float(valid.max()) if valid.size else 1.0
    year_labels = [str(value) for value in years]
    fig.add_trace(
        go.Heatmap(
            z=z,
            x=year_labels,
            y=fields,
            colorscale=colorscale,
            zmin=zmin,
            zmax=zmax,
            text=text,
            texttemplate="%{text}",
            textfont={"size": 11},
            colorbar={
                "title": {"text": colorbar_title, "side": "right"},
                "thickness": 14,
                "len": 0.88,
                "outlinewidth": 0,
            },
            hovertemplate=(
                "Field %{y}<br>%{x}<br>%{z:.2f} " + hover_unit + "<extra></extra>"
            ),
        )
    )
    if str(field_id) in fields and int(year) in years:
        x_index = years.index(int(year))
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
        height=500,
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
    fig.update_layout(
        hovermode="closest",
        margin={"l": 76, "r": 92, "t": 100, "b": 72},
    )
    return fig


def build_seasonal_precip_heatmap(metrics: pd.DataFrame, field_id: str, year: int) -> go.Figure:
    return _heatmap_figure(
        metrics,
        value_column="precip_in",
        field_id=field_id,
        year=year,
        title="Seasonal precipitation · field × year",
        subtitle=(
            "April 1-October 31 totals (in) · all 10 fields, 2021-2025 · "
            "outlined cell is the shared sidebar selection"
        ),
        colorscale="Blues",
        colorbar_title="in",
        text_format=".1f",
        hover_unit="in",
    )


def build_seasonal_gdd_heatmap(metrics: pd.DataFrame, field_id: str, year: int) -> go.Figure:
    return _heatmap_figure(
        metrics,
        value_column="gdd_f",
        field_id=field_id,
        year=year,
        title="Seasonal GDD · field × year",
        subtitle=(
            "April 1-October 31 capped base 50 °F / 86 °F GDD (°F-days) · "
            "all 10 fields, 2021-2025 · outlined cell is the selection"
        ),
        colorscale="Oranges",
        colorbar_title="°F-days",
        text_format=",.0f",
        hover_unit="°F-days",
    )


def build_cumulative_gdd_figure(
    weather: pd.DataFrame,
    field_id: str,
    year: int,
) -> go.Figure:
    """Build cumulative GDD for all available years of one field."""

    fig = go.Figure()
    prepared = prepare_daily_weather(weather)
    if prepared.empty or prepared["field_id"].astype(str).eq(str(field_id)).sum() == 0:
        _add_empty_annotation(
            fig,
            f"No 2021-2025 daily weather is available for {field_id}.",
        )
        _base_layout(
            fig,
            title=f"Cumulative GDD · {field_id} {year} vs 2021-2025",
            subtitle="April 1-October 31 · NASA POWER modeled gridded data",
            height=420,
        )
        return fig

    field_daily = prepared.loc[prepared["field_id"].astype(str).eq(str(field_id))]
    years = sorted(int(value) for value in field_daily["year"].dropna().unique())
    for available_year in years:
        group = field_daily.loc[
            field_daily["year"].eq(available_year)
        ].sort_values("season_day")
        if group.empty:
            continue
        is_selected = int(available_year) == int(year)
        fig.add_trace(
            go.Scatter(
                x=group["season_day"],
                y=group["gdd_f_cumulative"],
                mode="lines",
                name=f"{available_year}",
                line={
                    "color": GDD_COLOR if is_selected else "#94A3B8",
                    "width": 3.2 if is_selected else 1.4,
                },
                opacity=1.0 if is_selected else 0.75,
                customdata=group["date"].dt.strftime("%b %d"),
                hovertemplate=(
                    f"{available_year} · %{{customdata}}<br>"
                    "%{y:,.0f} °F-days<extra></extra>"
                ),
            )
        )
    fig.add_hline(
        y=GDD_MILESTONE_F,
        line={"color": "#64748B", "width": 1, "dash": "dot"},
        annotation_text="2,000 °F-days",
        annotation_position="bottom right",
        annotation_font={"size": 10, "color": MUTED_COLOR},
    )
    _base_layout(
        fig,
        title=f"Cumulative GDD · {field_id} {year} vs 2021-2025",
        subtitle=(
            "April 1-October 31 · capped base 50 °F / 86 °F GDD · "
            "NASA POWER modeled gridded data (not on-farm station observations)"
        ),
        height=430,
    )
    fig.update_xaxes(
        title_text="Month (season days aligned across years)",
        tickmode="array",
        tickvals=[1, 31, 62, 92, 123, 154, 184],
        ticktext=["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct"],
        range=[1, 214],
    )
    fig.update_yaxes(title_text="Cumulative GDD (°F-days)", rangemode="tozero")
    fig.update_layout(hovermode="x unified")
    return fig


def build_temperature_figure(context: WeatherContext) -> go.Figure:
    """Build daily temperature patterns with documented thresholds."""

    fig = go.Figure()
    daily = context.daily
    if daily is None or daily.empty:
        _add_empty_annotation(
            fig,
            (
                f"No daily weather is available for {context.field_id} in "
                f"{context.year}."
            ),
        )
    else:
        fig.add_trace(
            go.Scatter(
                x=daily["date"],
                y=daily["temp_max_f"],
                mode="lines",
                name="Daily high (Tmax)",
                line={"color": TMAX_COLOR, "width": 1.35},
                hovertemplate="%{x|%b %d, %Y}<br>High %{y:.1f} °F<extra></extra>",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=daily["date"],
                y=daily["temp_min_f"],
                mode="lines",
                name="Daily low (Tmin)",
                line={"color": TMIN_COLOR, "width": 1.35},
                hovertemplate="%{x|%b %d, %Y}<br>Low %{y:.1f} °F<extra></extra>",
            )
        )
        hot_days = daily.loc[daily["temp_max_f"] >= HOT_DAY_F]
        if not hot_days.empty:
            fig.add_trace(
                go.Scatter(
                    x=hot_days["date"],
                    y=hot_days["temp_max_f"],
                    mode="markers",
                    name="Hot days (Tmax ≥ 95 °F)",
                    marker={"size": 7, "color": HOT_THRESHOLD_COLOR, "symbol": "circle"},
                    hovertemplate="%{x|%b %d, %Y}<br>Hot day %{y:.1f} °F<extra></extra>",
                )
            )
        frost_days = daily.loc[daily["temp_min_f"] <= FROST_F]
        if not frost_days.empty:
            fig.add_trace(
                go.Scatter(
                    x=frost_days["date"],
                    y=frost_days["temp_min_f"],
                    mode="markers",
                    name="Frost days (Tmin ≤ 32 °F)",
                    marker={"size": 7, "color": FROST_THRESHOLD_COLOR, "symbol": "diamond"},
                    hovertemplate="%{x|%b %d, %Y}<br>Frost day %{y:.1f} °F<extra></extra>",
                )
            )
        fig.add_hline(
            y=HOT_DAY_F,
            line={"color": HOT_THRESHOLD_COLOR, "width": 1.1, "dash": "dot"},
            annotation_text="95 °F hot threshold",
            annotation_position="top right",
            annotation_font={"size": 10, "color": HOT_THRESHOLD_COLOR},
        )
        fig.add_hline(
            y=HEAT_DAY_F,
            line={"color": HEAT_THRESHOLD_COLOR, "width": 1.1, "dash": "dash"},
            annotation_text="86 °F heat threshold",
            annotation_position="top left",
            annotation_font={"size": 10, "color": HEAT_THRESHOLD_COLOR},
        )
        fig.add_hline(
            y=FROST_F,
            line={"color": FROST_THRESHOLD_COLOR, "width": 1.1, "dash": "dash"},
            annotation_text="32 °F frost threshold",
            annotation_position="bottom right",
            annotation_font={"size": 10, "color": FROST_THRESHOLD_COLOR},
        )
    _base_layout(
        fig,
        title=f"Temperature patterns · {context.field_id} {context.year}",
        subtitle=(
            "Daily Tmax/Tmin · documented thresholds: frost Tmin ≤ 32 °F · "
            "heat Tmax ≥ 86 °F · hot Tmax ≥ 95 °F · NASA POWER modeled gridded data"
        ),
        height=430,
    )
    fig.update_xaxes(**_season_x_axis(*_season_bounds(context.year)))
    fig.update_xaxes(title_text="Growing-season date (April 1-October 31)")
    fig.update_yaxes(title_text="Temperature (°F)")
    fig.update_layout(hovermode="x unified")
    return fig
