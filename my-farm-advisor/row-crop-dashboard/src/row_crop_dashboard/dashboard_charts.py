"""Plotly chart builders for the Phase 5 Streamlit dashboard.

All figures use a restrained agricultural palette, readable labels, explicit
units, and actual observation dates. Missing values stay missing (never zero or
interpolated).
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .dashboard_data import (
    ALL_FIELDS_LABEL,
    MapMetric,
    SENSOR_LABELS,
    natural_field_key,
)

INK = "#1f2a22"
MUTED = "#5d6b60"
GREEN = "#2f6b3a"
GREEN_DARK = "#1d4a27"
GREEN_MID = "#5d9a67"
GREEN_LIGHT = "#a8cfa8"
GREEN_PALE = "#edf5ea"
GOLD = "#c9952f"
GOLD_LIGHT = "#ecd39a"
GREY = "#9aa59a"
GREY_LIGHT = "#d8ded8"
GRID = "#e1e8e1"
PAPER = "#ffffff"
PLOT_BG = "#ffffff"

CROP_COLORS = {"Corn": GREEN, "Soybeans": GOLD, "Other / unclassified": GREY}
SENSOR_COLORS = {"sentinel": GREEN, "landsat": "#7a5c2e"}
YEAR_COMPARISON_COLORS = [
    "#1d4a27",
    "#c9952f",
    "#4f7da5",
    "#c46a3a",
    "#7b5ea7",
    "#3f8f8a",
    "#9a6b3f",
]
MAP_BOUNDARY_COLOR = "#173d20"
MAP_MISSING_BOUNDARY_COLOR = "#556155"

PLOTLY_CONFIG = {
    "displayModeBar": False,
    "responsive": True,
    "scrollZoom": False,
}


def _empty(message: str, height: int = 280) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font=dict(color=MUTED, size=14),
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    fig.update_layout(
        height=height,
        paper_bgcolor=PAPER,
        plot_bgcolor=PLOT_BG,
        margin=dict(l=20, r=20, t=30, b=20),
    )
    return fig


def _style(
    fig: go.Figure,
    *,
    title: str | None = None,
    height: int | None = None,
    legend: bool = True,
    x_title: str | None = None,
    y_title: str | None = None,
    right_margin: int = 32,
    bottom_margin: int = 52,
) -> go.Figure:
    has_legend = bool(legend and any(trace.showlegend is not False for trace in fig.data))
    top_margin = 96 if (title and has_legend) else (74 if title else (58 if has_legend else 24))
    fig.update_layout(
        title=dict(
            text=title or "",
            font=dict(size=15, color=INK),
            x=0,
            xanchor="left",
            y=0.98,
            yanchor="top",
            automargin=True,
        )
        if title
        else None,
        font=dict(family="Inter, Segoe UI, Arial, sans-serif", size=12, color=INK),
        paper_bgcolor=PAPER,
        plot_bgcolor=PLOT_BG,
        margin=dict(l=62, r=right_margin, t=top_margin, b=bottom_margin),
        hoverlabel=dict(bgcolor="#ffffff", font_size=12, font_family="Inter, Segoe UI, Arial, sans-serif"),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0.0,
            bgcolor="rgba(255,255,255,0.88)",
            font=dict(size=11),
            itemwidth=30,
        )
        if has_legend
        else None,
        showlegend=has_legend,
        height=height,
    )
    fig.update_xaxes(
        showgrid=False,
        linecolor=GRID,
        tickfont=dict(color=MUTED, size=11),
        title_font=dict(color=MUTED, size=11),
    )
    fig.update_yaxes(
        gridcolor=GRID,
        zerolinecolor=GRID,
        linecolor=GRID,
        tickfont=dict(color=MUTED, size=11),
        title_font=dict(color=MUTED, size=11),
    )
    if x_title:
        fig.update_xaxes(title_text=x_title)
    if y_title:
        fig.update_yaxes(title_text=y_title)
    return fig


def _pad_axis_for_labels(fig: go.Figure, values: list[float], *, axis: str = "x", factor: float = 1.18) -> None:
    finite = [float(value) for value in values if pd.notna(value)]
    if not finite:
        return
    low, high = min(finite), max(finite)
    if axis == "x":
        fig.update_xaxes(range=[min(0.0, low), max(high, 1e-9) * factor])
    else:
        fig.update_yaxes(range=[min(0.0, low), max(high, 1e-9) * factor])


def overview_field_size_chart(
    overview: pd.DataFrame,
    selected_field: str | None = None,
) -> go.Figure:
    if overview.empty:
        return _empty("No fields match the selected filter.")
    frame = overview.sort_values("geometry_area_acres", ascending=True)
    colors = [
        GREEN_DARK if str(slug) == str(selected_field) else GREEN_MID
        for slug in frame["field_slug"]
    ]
    fig = go.Figure(
        go.Bar(
            x=frame["geometry_area_acres"],
            y=frame["field_slug"],
            orientation="h",
            marker=dict(color=colors, line=dict(color="rgba(0,0,0,0)")),
            text=[f"{value:,.0f}" for value in frame["geometry_area_acres"]],
            textposition="outside",
            cliponaxis=False,
            customdata=list(
                zip(
                    frame["crop_sequence"].astype(str),
                    frame["size_rank_largest"].astype(int),
                    frame["geometry_area_ha"],
                )
            ),
            hovertemplate=(
                "<b>%{y}</b><br>%{x:,.1f} acres<br>%{customdata[2]:,.1f} ha<br>"
                "Size rank: %{customdata[1]}<br>Crop sequence: %{customdata[0]}<extra></extra>"
            ),
        )
    )
    _style(
        fig,
        title="Field size (acres)",
        height=360,
        legend=False,
        x_title="Acres",
        right_margin=54,
    )
    fig.update_xaxes(gridcolor=GRID)
    _pad_axis_for_labels(fig, list(frame["geometry_area_acres"]), axis="x")
    fig.update_yaxes(title_text="")
    return fig


def crop_composition_chart(
    distribution: pd.DataFrame,
    *,
    title: str = "Crop distribution",
) -> go.Figure:
    if distribution.empty:
        return _empty("No crop records match the selected filter.")
    frame = distribution.sort_values("geometry_area_acres", ascending=True)
    colors = [CROP_COLORS.get(str(name), GREY) for name in frame["crop_name"]]
    fig = go.Figure(
        go.Bar(
            x=frame["geometry_area_acres"],
            y=frame["crop_name"].astype(str),
            orientation="h",
            marker_color=colors,
            text=[f"{share:.1f}% of acres" for share in frame["area_share_pct"]],
            textposition="outside",
            cliponaxis=False,
            customdata=list(
                zip(
                    frame["field_count"],
                    frame["field_year_count"],
                    frame["field_year_share_pct"],
                    frame["area_share_pct"],
                )
            ),
            hovertemplate=(
                "<b>%{y}</b><br>%{x:,.1f} acres (summed field-year area)<br>"
                "Fields: %{customdata[0]}<br>Field-years: %{customdata[1]} "
                "(%{customdata[2]:.1f}%)<br>"
                "Area share: %{customdata[3]:.1f}%<extra></extra>"
            ),
        )
    )
    _style(fig, title=title, height=300, legend=False, x_title="Acres", right_margin=70)
    fig.update_xaxes(gridcolor=GRID)
    _pad_axis_for_labels(fig, list(frame["geometry_area_acres"]), axis="x")
    return fig


def annual_crop_chart(annual: pd.DataFrame, selected_year: int | None = None) -> go.Figure:
    if annual.empty:
        return _empty("No annual crop history is available.")
    fig = go.Figure()
    years = sorted(annual["year"].astype(int).unique())
    all_crops = sorted(
        annual["crop_name"].astype(str).unique(),
        key=lambda name: (0 if name == "Corn" else 1 if name == "Soybeans" else 2, name),
    )
    for crop in all_crops:
        sub = annual[annual["crop_name"].astype(str) == crop].set_index("year")
        x = [str(year) for year in years]
        y = [float(sub.loc[year, "area_share_pct"]) if year in sub.index else 0.0 for year in years]
        custom = []
        for year in years:
            if year in sub.index:
                custom.append(
                    f"{int(sub.loc[year, 'field_count'])} fields / {float(sub.loc[year, 'geometry_area_acres']):,.0f} acres"
                )
            else:
                custom.append("No records")
        fig.add_bar(
            x=x,
            y=y,
            name=crop,
            marker_color=CROP_COLORS.get(crop, GREY),
            marker_line_color=[INK if selected_year == year else "rgba(0,0,0,0)" for year in years],
            marker_line_width=[2 if selected_year == year else 0 for year in years],
            customdata=custom,
            hovertemplate=(
                f"<b>{crop}</b> %{{x}}<br>%{{y:.1f}}% of acres<br>%{{customdata}}<extra></extra>"
            ),
        )
    _style(
        fig,
        title="Crop mix by year (% of acres)",
        height=360,
        x_title="Year",
        y_title="Share of field acres (%)",
    )
    fig.update_layout(barmode="stack")
    fig.update_yaxes(range=[0, 105])
    return fig


def weather_precip_chart(daily: pd.DataFrame, selected_year: int | None = None) -> go.Figure:
    if daily.empty:
        return _empty("No daily precipitation records match the selected filter.")
    years = sorted(daily["year"].astype(int).unique())
    if len(years) == 1:
        frame = daily.sort_values("date")
        fig = go.Figure(
            go.Bar(
                x=frame["date"],
                y=frame["precip_mm"],
                marker_color=GREEN_MID,
                marker_line_width=0,
                name="Daily precipitation",
                hovertemplate="%{x|%b %d, %Y}<br>%{y:.1f} mm<extra></extra>",
            )
        )
        _style(
            fig,
            title=f"Daily precipitation — {years[0]} (NASA POWER grid-cell)",
            height=320,
            legend=False,
            x_title="Date",
            y_title="mm/day",
        )
        return fig
    frame = daily.copy()
    frame["month"] = frame["date"].dt.month
    monthly = frame.groupby(["year", "month"], as_index=False)["precip_mm"].sum()
    fig = go.Figure()
    for idx, year in enumerate(years):
        sub = monthly[monthly["year"] == year].sort_values("month")
        base_color = YEAR_COMPARISON_COLORS[idx % len(YEAR_COMPARISON_COLORS)]
        fig.add_bar(
            x=sub["month"],
            y=sub["precip_mm"],
            name=str(year),
            marker_color=base_color,
            marker_line_color=INK if selected_year == year else base_color,
            marker_line_width=1.8 if selected_year == year else 0.0,
            opacity=1.0 if selected_year is None or selected_year == year else 0.72,
            hovertemplate=f"<b>{year}</b> month %{{x}}<br>%{{y:.1f}} mm<extra></extra>",
        )
    _style(
        fig,
        title="Monthly precipitation by year (NASA POWER grid-cell)",
        height=350,
        x_title="Month",
        y_title="Monthly total (mm)",
    )
    fig.update_xaxes(dtick=1, tickvals=list(range(1, 13)), ticktext=[str(m) for m in range(1, 13)])
    fig.update_layout(barmode="group")
    return fig


def weather_temp_chart(daily: pd.DataFrame, selected_year: int | None = None) -> go.Figure:
    if daily.empty:
        return _empty("No daily temperature records match the selected filter.")
    years = sorted(daily["year"].astype(int).unique())
    if len(years) == 1:
        frame = daily.sort_values("date")
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=frame["date"],
                y=frame["tmax_c"],
                mode="lines",
                name="Max",
                line=dict(color="#c46a3a", width=1.1),
                hovertemplate="%{x|%b %d}<br>Max %{y:.1f} °C<extra></extra>",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=frame["date"],
                y=frame["tmean_c"],
                mode="lines",
                name="Mean",
                line=dict(color=GREEN_DARK, width=1.8),
                hovertemplate="%{x|%b %d}<br>Mean %{y:.1f} °C<extra></extra>",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=frame["date"],
                y=frame["tmin_c"],
                mode="lines",
                name="Min",
                line=dict(color="#4f7da5", width=1.1),
                hovertemplate="%{x|%b %d}<br>Min %{y:.1f} °C<extra></extra>",
            )
        )
        _style(
            fig,
            title=f"Daily temperature — {years[0]} (NASA POWER grid-cell)",
            height=320,
            x_title="Date",
            y_title="Temperature (°C)",
        )
        return fig
    fig = go.Figure()
    for idx, year in enumerate(years):
        sub = daily[daily["year"] == year].sort_values("date")
        base_color = YEAR_COMPARISON_COLORS[idx % len(YEAR_COMPARISON_COLORS)]
        is_selected = selected_year == year
        fig.add_trace(
            go.Scatter(
                x=sub["date"],
                y=sub["tmean_c"],
                mode="lines",
                name=str(year),
                line=dict(
                    color=base_color,
                    width=2.6 if is_selected else 1.6,
                ),
                opacity=1.0 if selected_year is None or is_selected else 0.55,
                hovertemplate=f"<b>{year}</b> %{{x|%b %d}}<br>Mean %{{y:.1f}} °C<extra></extra>",
            )
        )
    _style(
        fig,
        title="Daily mean temperature by year (NASA POWER grid-cell)",
        height=350,
        x_title="Date",
        y_title="Temperature (°C)",
    )
    return fig


def weather_gdd_chart(daily: pd.DataFrame, selected_year: int | None = None) -> go.Figure:
    if daily.empty:
        return _empty("No cumulative GDD records match the selected filter.")
    years = sorted(daily["year"].astype(int).unique())
    fig = go.Figure()
    for idx, year in enumerate(years):
        sub = daily[daily["year"] == year].sort_values("date")
        sub = sub[sub["gdd_cumulative_c_day"].notna()]
        base_color = YEAR_COMPARISON_COLORS[idx % len(YEAR_COMPARISON_COLORS)]
        is_selected = selected_year == year
        fig.add_trace(
            go.Scatter(
                x=sub["date"],
                y=sub["gdd_cumulative_c_day"],
                mode="lines",
                name=str(year),
                line=dict(color=base_color, width=2.8 if is_selected else 1.7),
                opacity=1.0 if selected_year is None or is_selected else 0.58,
                hovertemplate=f"<b>{year}</b> %{{x|%b %d}}<br>%{{y:,.0f}} °C-day<extra></extra>",
            )
        )
    for milestone in (500.0, 1000.0):
        fig.add_hline(
            y=milestone,
            line_dash="dot",
            line_color=MUTED,
            annotation_text=f"{int(milestone):,} °C-day",
            annotation_position="bottom right",
            annotation_font_size=10,
        )
    _style(
        fig,
        title="Cumulative growing degree days (base 10°C, cap 30°C)",
        height=340,
        x_title="Date",
        y_title="Cumulative GDD (°C-day)",
    )
    return fig


def weather_event_chart(yearly: pd.DataFrame, selected_year: int | None = None) -> go.Figure:
    if yearly.empty:
        return _empty("No weather event summaries match the selected filter.")
    specs = [
        ("heavy_precip_days", "Heavy precipitation days (>=25 mm)", "#4f7da5"),
        ("frost_days_le_0c", "Frost days (<=0°C)", "#6b8fb0"),
        ("hot_days_ge_30c", "Hot days (>=30°C)", "#c46a3a"),
        ("extreme_heat_days_ge_35c", "Extreme heat days (>=35°C)", "#9e3f2c"),
    ]
    fig = make_subplots(
        rows=2,
        cols=2,
        subplot_titles=[spec[1] for spec in specs],
        vertical_spacing=0.20,
        horizontal_spacing=0.12,
    )
    years = yearly["year"].astype(int).tolist()
    x = [str(year) for year in years]
    for idx, (column, label, color) in enumerate(specs):
        row = idx // 2 + 1
        col = idx % 2 + 1
        values = pd.to_numeric(yearly[column], errors="coerce").tolist()
        colors = [GREEN_DARK if selected_year == year else color for year in years]
        fig.add_trace(
            go.Bar(
                x=x,
                y=values,
                name=label,
                marker_color=colors,
                showlegend=False,
                hovertemplate=f"<b>%{{x}}</b><br>{label}: %{{y:.1f}} days<extra></extra>",
            ),
            row=row,
            col=col,
        )
        fig.update_yaxes(title_text="Days", gridcolor=GRID, row=row, col=col)
        fig.update_xaxes(showgrid=False, row=row, col=col)
    fig.update_layout(
        title=dict(text="Growing-season extreme weather days by year", font=dict(size=15, color=INK), x=0),
        font=dict(family="Inter, Segoe UI, Arial, sans-serif", size=12, color=INK),
        paper_bgcolor=PAPER,
        plot_bgcolor=PLOT_BG,
        margin=dict(l=62, r=28, t=96, b=54),
        height=560,
        hoverlabel=dict(bgcolor="#ffffff", font_size=12),
    )
    return fig


def weather_historical_chart(
    yearly: pd.DataFrame,
    metric_column: str,
    metric_label: str,
    unit: str,
    selected_year: int | None = None,
) -> go.Figure:
    if yearly.empty or metric_column not in yearly.columns:
        return _empty("No historical weather comparison is available.")
    frame = yearly.sort_values("year")
    values = pd.to_numeric(frame[metric_column], errors="coerce")
    period_mean = float(values.mean()) if values.notna().any() else None
    colors = [
        GOLD
        if selected_year == int(year)
        else YEAR_COMPARISON_COLORS[index % len(YEAR_COMPARISON_COLORS)]
        for index, year in enumerate(frame["year"])
    ]
    line_colors = [
        INK if selected_year == int(year) else color
        for year, color in zip(frame["year"], colors)
    ]
    fig = go.Figure(
        go.Bar(
            x=frame["year"].astype(str),
            y=values,
            marker_color=colors,
            marker_line_color=line_colors,
            marker_line_width=[2.0 if selected_year == int(year) else 0.0 for year in frame["year"]],
            text=[f"{value:,.1f}" for value in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate=f"<b>%{{x}}</b><br>{metric_label}: %{{y:,.2f}} {unit}<extra></extra>",
        )
    )
    if period_mean is not None:
        fig.add_hline(
            y=period_mean,
            line_dash="dash",
            line_color=MUTED,
            annotation_text=f"5-yr mean {period_mean:,.1f}",
            annotation_position="top left",
            annotation_font_size=10,
        )
    _style(
        fig,
        title=f"{metric_label} by year vs 5-year mean",
        height=330,
        legend=False,
        x_title="Year",
        y_title=f"{metric_label} ({unit})",
        right_margin=42,
    )
    _pad_axis_for_labels(fig, list(values), axis="y", factor=1.20)
    return fig


def ndvi_seasonal_chart(
    observations: pd.DataFrame,
    sensor: str,
    field_filter: str | None,
    selected_year: int | None,
) -> go.Figure:
    sensor_label = SENSOR_LABELS.get(sensor, sensor)
    if observations.empty:
        return _empty(
            f"No eligible in-season {sensor_label} observations match the selected filters."
        )
    frame = observations.copy()
    frame["scene_date"] = pd.to_datetime(frame["scene_date"])
    frame["mean_ndvi"] = pd.to_numeric(frame["mean_ndvi"], errors="coerce")
    frame = frame.dropna(subset=["mean_ndvi", "scene_date"])
    if frame.empty:
        return _empty(
            f"No eligible in-season {sensor_label} observations match the selected filters."
        )
    years = sorted(frame["year"].astype(int).unique())
    if selected_year is not None or len(years) == 1:
        year = selected_year if selected_year is not None else years[0]
        sub = frame[frame["year"].astype(int) == year]
        return _ndvi_single_year_figure(sub, sensor_label, year, field_filter)
    n = len(years)
    cols = 2 if n > 1 else 1
    rows = (n + cols - 1) // cols
    fig = make_subplots(
        rows=rows,
        cols=cols,
        subplot_titles=[str(year) for year in years],
        shared_yaxes=True,
        vertical_spacing=0.10 if rows > 1 else 0.0,
        horizontal_spacing=0.08,
    )
    for idx, year in enumerate(years):
        row = idx // cols + 1
        col = idx % cols + 1
        sub = frame[frame["year"].astype(int) == year]
        if field_filter is not None:
            series = (
                sub.groupby("scene_date", as_index=False)["mean_ndvi"]
                .mean()
                .sort_values("scene_date")
            )
            fig.add_trace(
                go.Scatter(
                    x=series["scene_date"],
                    y=series["mean_ndvi"],
                    mode="lines+markers",
                    name=str(year),
                    line=dict(color=SENSOR_COLORS.get(sensor, GREEN), width=2),
                    marker=dict(size=5),
                    showlegend=False,
                    hovertemplate=f"<b>{field_filter}</b> %{{x|%Y-%m-%d}}<br>NDVI %{{y:.3f}}<extra></extra>",
                ),
                row=row,
                col=col,
            )
            peak = series.loc[series["mean_ndvi"].idxmax()]
        else:
            grouped = sub.groupby("scene_date")["mean_ndvi"].agg(["mean", "min", "max", "count"]).reset_index()
            fig.add_trace(
                go.Scatter(
                    x=grouped["scene_date"],
                    y=grouped["max"],
                    mode="lines",
                    line=dict(width=0),
                    showlegend=False,
                    hoverinfo="skip",
                ),
                row=row,
                col=col,
            )
            fig.add_trace(
                go.Scatter(
                    x=grouped["scene_date"],
                    y=grouped["min"],
                    mode="lines",
                    line=dict(width=0),
                    fill="tonexty",
                    fillcolor="rgba(93,154,103,0.18)",
                    showlegend=False,
                    hoverinfo="skip",
                ),
                row=row,
                col=col,
            )
            fig.add_trace(
                go.Scatter(
                    x=grouped["scene_date"],
                    y=grouped["mean"],
                    mode="lines+markers",
                    name=str(year),
                    line=dict(color=SENSOR_COLORS.get(sensor, GREEN), width=2),
                    marker=dict(size=5),
                    showlegend=False,
                    customdata=grouped[["count"]],
                    hovertemplate=(
                        f"<b>{year}</b> %{{x|%Y-%m-%d}}<br>Mean NDVI %{{y:.3f}}<br>"
                        "Fields: %{customdata[0]}<extra></extra>"
                    ),
                ),
                row=row,
                col=col,
            )
            peak = grouped.loc[grouped["mean"].idxmax()]
            peak = pd.Series({"scene_date": peak["scene_date"], "mean_ndvi": peak["mean"]})
        fig.add_trace(
            go.Scatter(
                x=[peak["scene_date"]],
                y=[peak["mean_ndvi"]],
                mode="markers",
                marker=dict(color=GOLD, size=10, line=dict(color=INK, width=1)),
                showlegend=False,
                hovertemplate=f"<b>Peak</b> %{{x|%Y-%m-%d}}<br>NDVI %{{y:.3f}}<extra></extra>",
            ),
            row=row,
            col=col,
        )
    fig.update_yaxes(range=[0, 1], gridcolor=GRID, title_text="Mean NDVI" if True else None)
    fig.update_xaxes(showgrid=False)
    fig.update_layout(
        title=dict(
            text=f"{sensor_label} seasonal NDVI — eligible in-season observations (actual scene dates)",
            font=dict(size=15, color=INK),
            x=0,
        ),
        font=dict(family="Inter, Segoe UI, Arial, sans-serif", size=12, color=INK),
        paper_bgcolor=PAPER,
        plot_bgcolor=PLOT_BG,
        margin=dict(l=55, r=24, t=70, b=48),
        height=620 if rows > 1 else 360,
        hoverlabel=dict(bgcolor="#ffffff", font_size=12),
    )
    return fig


def _ndvi_single_year_figure(
    frame: pd.DataFrame,
    sensor_label: str,
    year: int,
    field_filter: str | None,
) -> go.Figure:
    if frame.empty:
        return _empty(f"No eligible in-season {sensor_label} observations for {year}.")
    if field_filter is not None:
        series = (
            frame.groupby("scene_date", as_index=False)["mean_ndvi"]
            .mean()
            .sort_values("scene_date")
        )
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=series["scene_date"],
                y=series["mean_ndvi"],
                mode="lines+markers",
                name=field_filter,
                line=dict(color=SENSOR_COLORS.get("landsat" if sensor_label == "Landsat" else "sentinel", GREEN), width=2.4),
                marker=dict(size=7),
                hovertemplate=(
                    f"<b>{field_filter}</b> %{{x|%Y-%m-%d}}<br>Mean NDVI %{{y:.3f}}<extra></extra>"
                ),
            )
        )
        peak = series.loc[series["mean_ndvi"].idxmax()]
        peak_date = peak["scene_date"]
        peak_value = float(peak["mean_ndvi"])
        hover_note = ""
    else:
        grouped = frame.groupby("scene_date")["mean_ndvi"].agg(["mean", "min", "max", "count"]).reset_index()
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=grouped["scene_date"],
                y=grouped["max"],
                mode="lines",
                line=dict(width=0),
                showlegend=False,
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=grouped["scene_date"],
                y=grouped["min"],
                mode="lines",
                line=dict(width=0),
                fill="tonexty",
                fillcolor="rgba(93,154,103,0.18)",
                name="Field min-max range",
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=grouped["scene_date"],
                y=grouped["mean"],
                mode="lines+markers",
                name="Mean across fields",
                line=dict(color=GREEN, width=2.4),
                marker=dict(size=7),
                customdata=grouped[["count"]],
                hovertemplate=(
                    "<b>%{x|%Y-%m-%d}</b><br>Mean NDVI %{y:.3f}<br>"
                    "Fields: %{customdata[0]}<extra></extra>"
                ),
            )
        )
        peak = grouped.loc[grouped["mean"].idxmax()]
        peak_date = peak["scene_date"]
        peak_value = float(peak["mean"])
        hover_note = " (mean across fields)"
    fig.add_trace(
        go.Scatter(
            x=[peak_date],
            y=[peak_value],
            mode="markers+text",
            marker=dict(color=GOLD, size=12, line=dict(color=INK, width=1)),
            text=[f"Peak {peak_value:.3f} ({pd.Timestamp(peak_date):%b %d})"],
            textposition="top center",
            textfont=dict(size=10, color=INK),
            name="Observed peak",
            hovertemplate=f"<b>Observed peak{hover_note}</b><br>%{{x|%Y-%m-%d}}<br>NDVI %{{y:.3f}}<extra></extra>",
        )
    )
    _style(
        fig,
        title=f"{sensor_label} seasonal NDVI — {year} (actual observation dates)",
        height=360,
        x_title="Observation date",
        y_title="Mean NDVI (unitless)",
    )
    plotted_values: list[float] = []
    for trace in fig.data:
        trace_y = trace.y.tolist() if hasattr(trace.y, "tolist") else trace.y
        for value in trace_y if isinstance(trace_y, (list, tuple)) else [trace_y]:
            if value is not None and pd.notna(value):
                plotted_values.append(float(value))
    if plotted_values:
        low = max(0.0, min(plotted_values) - 0.08)
        high = min(1.08, max(plotted_values) + 0.15)
        if high <= low:
            high = min(1.08, low + 0.20)
        fig.update_yaxes(range=[low, high])
    else:
        fig.update_yaxes(range=[0, 1.08])
    return fig


def ndvi_heatmap(
    summary: pd.DataFrame,
    sensor: str,
    selected_year: int | None = None,
) -> go.Figure:
    if summary.empty:
        return _empty("No NDVI field-year summary matches the selected filter.")
    frame = summary.copy()
    frame["peak_ndvi"] = pd.to_numeric(frame["peak_ndvi"], errors="coerce")
    fields = sorted(frame["field_slug"].astype(str).unique(), key=natural_field_key)
    years = sorted(frame["year"].astype(int).unique())
    pivot = frame.pivot_table(
        index="field_slug", columns="year", values="peak_ndvi", aggfunc="first"
    ).reindex(index=fields, columns=years)
    z = pivot.to_numpy(dtype=float)
    text = []
    for row in z:
        text.append([f"{value:.3f}" if pd.notna(value) else "Missing" for value in row])
    valid = pivot.stack().dropna()
    if valid.empty:
        zmin, zmax = 0.0, 1.0
    else:
        zmin = max(0.0, float(valid.min()) - 0.03)
        zmax = min(1.0, float(valid.max()) + 0.03)
        if zmax - zmin < 0.08:
            mid = (zmin + zmax) / 2
            zmin = max(0.0, mid - 0.04)
            zmax = min(1.0, mid + 0.04)
    fig = go.Figure(
        go.Heatmap(
            z=z,
            x=[str(year) for year in years],
            y=fields,
            text=text,
            texttemplate="%{text}",
            textfont=dict(size=11),
            colorscale=[
                [0.0, "#edf5ea"],
                [0.35, "#b7d9b1"],
                [0.70, "#5d9a67"],
                [1.0, "#1d4a27"],
            ],
            zmin=zmin,
            zmax=zmax,
            colorbar=dict(title=dict(text="Peak NDVI", font=dict(size=11)), thickness=14),
            hoverongaps=False,
            hovertemplate="<b>%{y}</b> %{x}<br>Peak NDVI %{z:.3f}<extra></extra>",
            name=f"{SENSOR_LABELS.get(sensor, sensor)} peak NDVI",
        )
    )
    _style(
        fig,
        title=f"{SENSOR_LABELS.get(sensor, sensor)} observed peak NDVI by field and year",
        height=390,
        legend=False,
        x_title="Year",
    )
    fig.update_yaxes(title_text="")
    fig.update_xaxes(side="top")
    if selected_year is not None and selected_year in years:
        idx = years.index(selected_year)
        fig.add_shape(
            type="rect",
            x0=idx - 0.5,
            x1=idx + 0.5,
            y0=-0.5,
            y1=len(fields) - 0.5,
            line=dict(color=GOLD, width=2.5),
            fillcolor="rgba(0,0,0,0)",
        )
    return fig


def map_figure(
    geojson: dict[str, Any],
    metric: MapMetric,
    overview: pd.DataFrame,
    selected_field: str | None = None,
) -> go.Figure:
    if not geojson.get("features"):
        return _empty("Field boundary GeoJSON is unavailable.", height=520)
    overview_lookup = overview.set_index("field_slug")
    all_fields = [str(slug) for slug in overview["field_slug"].tolist()]
    locations = [slug for slug in all_fields if slug in metric.values]
    z_values = [metric.values[slug] for slug in locations]
    customdata = []
    for slug in locations:
        area = (
            f"{float(overview_lookup.loc[slug, 'geometry_area_acres']):,.1f} acres"
            if slug in overview_lookup.index
            else "Area unavailable"
        )
        sequence = (
            str(overview_lookup.loc[slug, "crop_sequence"])
            if slug in overview_lookup.index
            else "Crop history unavailable"
        )
        customdata.append(
            [slug, area, sequence, metric.display.get(slug, "Unavailable")]
        )

    fig = go.Figure()
    if metric.categorical:
        categories = metric.categories or {}
        if metric.key == "crop":
            colorscale = [
                [0.0, CROP_COLORS["Corn"]],
                [0.33, CROP_COLORS["Corn"]],
                [0.34, CROP_COLORS["Soybeans"]],
                [0.66, CROP_COLORS["Soybeans"]],
                [0.67, CROP_COLORS["Other / unclassified"]],
                [1.0, CROP_COLORS["Other / unclassified"]],
            ]
            tickvals = list(categories.keys())
            ticktext = [categories[key] for key in tickvals]
            cmin, cmax = -0.5, max(categories.keys()) + 0.5
        else:
            colorscale = [[0.0, GREEN_LIGHT], [1.0, GREEN_DARK]]
            tickvals = None
            ticktext = None
            cmin, cmax = (min(z_values) - 0.1, max(z_values) + 0.1) if z_values else (0, 1)
        fig.add_trace(
            go.Choroplethmap(
                geojson=geojson,
                locations=locations,
                z=z_values,
                featureidkey="properties.field_slug",
                colorscale=colorscale,
                zmin=cmin,
                zmax=cmax,
                colorbar=dict(
                    title=dict(text=metric.label, font=dict(size=11)),
                    thickness=14,
                    tickvals=tickvals,
                    ticktext=ticktext,
                    len=0.72,
                )
                if tickvals is not None
                else dict(title=dict(text=metric.label, font=dict(size=11)), thickness=14, len=0.72),
                marker=dict(opacity=0.90, line=dict(width=2.0, color=MAP_BOUNDARY_COLOR)),
                customdata=customdata,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>%{customdata[1]}<br>"
                    "%{customdata[2]}<br><b>%{customdata[3]}</b><extra></extra>"
                ),
                name=metric.label,
                showscale=True,
            )
        )
    else:
        if z_values:
            low, high = min(z_values), max(z_values)
            if abs(high - low) < 1e-9:
                low, high = low - 0.5, high + 0.5
            pad = (high - low) * 0.06
            zmin, zmax = low - pad, high + pad
        else:
            zmin, zmax = 0.0, 1.0
        fig.add_trace(
            go.Choroplethmap(
                geojson=geojson,
                locations=locations,
                z=z_values,
                featureidkey="properties.field_slug",
                colorscale=[
                    [0.0, "#edf5ea"],
                    [0.35, "#b7d9b1"],
                    [0.70, "#5d9a67"],
                    [1.0, "#1d4a27"],
                ],
                zmin=zmin,
                zmax=zmax,
                colorbar=dict(
                    title=dict(text=metric.unit or metric.label, font=dict(size=11)),
                    thickness=14,
                    len=0.72,
                ),
                marker=dict(opacity=0.90, line=dict(width=2.0, color=MAP_BOUNDARY_COLOR)),
                customdata=customdata,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>%{customdata[1]}<br>"
                    "%{customdata[2]}<br><b>%{customdata[3]}</b><extra></extra>"
                ),
                name=metric.label,
                showscale=True,
            )
        )
    if metric.missing_fields:
        missing_locations = [slug for slug in metric.missing_fields if slug in all_fields]
        missing_custom = []
        for slug in missing_locations:
            area = (
                f"{float(overview_lookup.loc[slug, 'geometry_area_acres']):,.1f} acres"
                if slug in overview_lookup.index
                else "Area unavailable"
            )
            sequence = (
                str(overview_lookup.loc[slug, "crop_sequence"])
                if slug in overview_lookup.index
                else "Crop history unavailable"
            )
            missing_custom.append(
                [slug, area, sequence, "Missing data — no value displayed"]
            )
        fig.add_trace(
            go.Choroplethmap(
                geojson=geojson,
                locations=missing_locations,
                z=[0.0] * len(missing_locations),
                featureidkey="properties.field_slug",
                colorscale=[[0.0, "#c7cec7"], [1.0, "#c7cec7"]],
                zmin=0.0,
                zmax=1.0,
                showscale=False,
                marker=dict(
                    opacity=0.88,
                    line=dict(width=2.0, color=MAP_MISSING_BOUNDARY_COLOR),
                ),
                customdata=missing_custom,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>%{customdata[1]}<br>"
                    "%{customdata[2]}<br><b>%{customdata[3]}</b><extra></extra>"
                ),
                name="Missing data",
            )
        )

    # Centroid labels for quick orientation. Split the focused field so its
    # label can be emphasized without passing an unsupported color array.
    for is_selected, color, size in [(False, "#33463a", 11), (True, INK, 13)]:
        label_lat = []
        label_lon = []
        label_text = []
        for slug in all_fields:
            if slug not in overview_lookup.index:
                continue
            if (slug == selected_field) != is_selected:
                continue
            lat = pd.to_numeric(overview_lookup.loc[slug, "centroid_lat"], errors="coerce")
            lon = pd.to_numeric(overview_lookup.loc[slug, "centroid_lon"], errors="coerce")
            if pd.isna(lat) or pd.isna(lon):
                continue
            label_lat.append(float(lat))
            label_lon.append(float(lon))
            label_text.append(slug)
        if label_lat:
            fig.add_trace(
                go.Scattermap(
                    lat=label_lat,
                    lon=label_lon,
                    mode="text",
                    text=label_text,
                    textfont=dict(size=size, color=color),
                    hoverinfo="skip",
                    showlegend=False,
                )
            )

    if selected_field and selected_field in overview_lookup.index:
        center_lat = float(overview_lookup.loc[selected_field, "centroid_lat"])
        center_lon = float(overview_lookup.loc[selected_field, "centroid_lon"])
        zoom = 12.4
    else:
        center_lat = 42.0365
        center_lon = -93.4502
        zoom = 10.5

    fig.update_layout(
        map_style="carto-positron",
        map_center=dict(lat=center_lat, lon=center_lon),
        map_zoom=zoom,
        margin=dict(l=0, r=0, t=0, b=0),
        height=540,
        paper_bgcolor=PAPER,
        font=dict(family="Inter, Segoe UI, Arial, sans-serif", size=12, color=INK),
        legend=dict(
            orientation="v",
            yanchor="bottom",
            y=0.02,
            xanchor="left",
            x=0.02,
            bgcolor="rgba(255,255,255,0.88)",
            bordercolor=GRID,
            borderwidth=1,
        ),
        hoverlabel=dict(bgcolor="#ffffff", font_size=12),
    )
    return fig


def soil_property_bar(
    frame: pd.DataFrame,
    value_column: str,
    label: str,
    unit: str,
    selected_field: str | None = None,
    *,
    title: str | None = None,
) -> go.Figure:
    if frame.empty or value_column not in frame.columns:
        return _empty("No soil values match the selected filter.")
    data = frame.dropna(subset=[value_column]).copy()
    if data.empty:
        return _empty("No soil values match the selected filter.")
    data = data.sort_values(value_column, ascending=True)
    colors = [
        GREEN_DARK if str(slug) == str(selected_field) else GREEN_MID
        for slug in data["field_slug"]
    ]
    custom = []
    for row in data.itertuples(index=False):
        method = getattr(row, "weighted_method", getattr(row, "weighted_method_0_30cm", ""))
        custom.append([str(method), f"{getattr(row, 'geometry_area_acres', 0):,.1f} acres"])
    fig = go.Figure(
        go.Bar(
            x=data[value_column],
            y=data["field_slug"].astype(str),
            orientation="h",
            marker_color=colors,
            text=[f"{value:,.2f}" for value in data[value_column]],
            textposition="outside",
            cliponaxis=False,
            customdata=custom,
            hovertemplate=(
                f"<b>%{{y}}</b><br>{label}: %{{x:,.3f}} {unit}<br>"
                "Method: %{customdata[0]}<br>Area: %{customdata[1]}<extra></extra>"
            ),
        )
    )
    _style(
        fig,
        title=title or f"{label} by field",
        height=max(300, 36 * len(data) + 120),
        legend=False,
        x_title=f"{label} ({unit})" if unit else label,
        right_margin=58,
    )
    fig.update_xaxes(gridcolor=GRID)
    _pad_axis_for_labels(fig, list(data[value_column]), axis="x")
    return fig


def soil_drainage_chart(drainage: pd.DataFrame, field_filter: str | None = None) -> go.Figure:
    if drainage.empty:
        return _empty("No SSURGO drainage summary matches the selected filter.")
    frame = drainage.copy()
    frame["map_unit_area_fraction_of_field"] = pd.to_numeric(
        frame["map_unit_area_fraction_of_field"], errors="coerce"
    ).fillna(0.0)
    frame["geometry_area_acres"] = pd.to_numeric(
        frame["geometry_area_acres"], errors="coerce"
    ).fillna(0.0)
    # Each row is one drainage class within a field and the class fractions sum
    # to 1.0 per field. Aggregate across fields by area so the farm view is an
    # acreage-weighted share rather than an equal-field average.
    frame["_area_share_acres"] = (
        frame["map_unit_area_fraction_of_field"] * frame["geometry_area_acres"]
    )
    total_area = frame.groupby("field_slug")["geometry_area_acres"].first().sum()
    grouped = (
        frame.groupby("drainage_class", as_index=False)
        .agg(
            area_share_acres=("_area_share_acres", "sum"),
            field_count=("field_slug", "nunique"),
        )
    )
    if total_area > 0:
        grouped["share_pct"] = 100.0 * grouped["area_share_acres"] / total_area
    else:
        grouped["share_pct"] = 0.0
    frame = grouped.sort_values("share_pct", ascending=True)
    fig = go.Figure(
        go.Bar(
            x=frame["share_pct"],
            y=frame["drainage_class"].astype(str),
            orientation="h",
            marker_color=GREEN_MID,
            text=[f"{share:.1f}%" for share in frame["share_pct"]],
            textposition="outside",
            cliponaxis=False,
            customdata=frame[["field_count"]],
            hovertemplate=(
                "<b>%{y}</b><br>Map-unit area share: %{x:.1f}%<br>"
                "Fields present: %{customdata[0]}<extra></extra>"
            ),
        )
    )
    _style(
        fig,
        title=(
            "SSURGO drainage share — selected field"
            if field_filter is not None
            else "SSURGO drainage share — acreage-weighted farm view"
        ),
        height=max(280, 36 * len(frame) + 120),
        legend=False,
        x_title="Map-unit area share (%)",
        right_margin=52,
    )
    fig.update_xaxes(gridcolor=GRID)
    _pad_axis_for_labels(fig, list(frame["share_pct"]), axis="x", factor=1.16)
    return fig
