"""Streamlit user interface for the Row Crop Intelligence dashboard.

Phase 5 delivers seven lazy-rendered views: Overview, Field Map, Season Story,
Weather, Soil & Sustainability, Rotation & Crops, and Data Quality. One shared
sidebar selection controls all views.
"""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from .charts import (
    build_crop_acreage_chart,
    build_field_acreage_chart,
    crop_acreage_frame,
)
from .config import (
    AppConfig,
    CROP_COLOR_HEX,
    FARM_DISPLAY_NAME,
)
from .data_quality import (
    DATASET_KEYS,
    DATASET_LABELS,
    STATUS_DEFINITIONS,
    STATUS_LABELS,
    DataQualityReport,
    build_data_quality_report,
)
from .data import (
    DataNotFoundError,
    DataSchemaError,
    load_a3_crop_history,
    load_a3_daily_weather,
    load_a3_ndvi_observations,
    load_a3_year_summary,
    load_boundaries,
    load_cdl_history,
    load_crop_rotation,
    load_farm_metadata,
    load_ndvi_yearly_summary,
    load_soil_summary,
    load_terrain_summary,
    load_weather,
)
from .mapping import build_field_map_deck
from .metrics import (
    FieldDetail,
    SelectedSeasonSummary,
    build_coverage_registry,
    build_farm_overview,
    build_field_detail,
    build_selected_season_summary,
)
from .season import (
    FROST_F,
    GDD_CAP_F,
    HEAT_DAY_F,
    HOT_DAY_F,
    SEASON_DAYS,
    THRESHOLD_DOCUMENTATION,
    build_season_story_context,
    build_season_story_interpretation,
    build_weather_context,
)
from .season_charts import (
    build_cumulative_gdd_figure,
    build_four_panel_season_figure,
    build_monthly_precip_figure,
    build_ndvi_composite_figure,
    build_seasonal_gdd_heatmap,
    build_seasonal_precip_heatmap,
    build_temperature_figure,
    build_weather_only_figure,
)
from .rotation import (
    build_rotation_context,
    build_rotation_interpretation,
)
from .rotation_charts import (
    build_crop_distribution_figure,
    build_rotation_heatmap_figure,
)
from .soil import (
    DRAINAGE_CLASS_SCORES,
    EROSION_RISK_SCORES,
    SOIL_RESILIENCE_WEIGHTS,
    build_soil_comparison,
    build_soil_interpretation,
    build_soil_resilience,
    build_soil_summary_display_table,
)
from .soil_charts import build_soil_bubble_figure, component_score_frame
from .state import DashboardSelection, render_sidebar_controls

DASHBOARD_VIEWS = (
    "Overview",
    "Field Map",
    "Season Story",
    "Weather",
    "Soil & Sustainability",
    "Rotation & Crops",
    "Data Quality",
)
VIEW_STATE_KEY = "dashboard_view"

_STYLES = """
<style>
  .block-container { padding-top: 1.4rem; padding-bottom: 2.5rem; max-width: 1500px; }
  div[data-testid="stMetric"] {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
    padding: 0.75rem 0.9rem;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    min-width: 0;
    height: 100%;
  }
  div[data-testid="stMetric"] > div { min-width: 0; }
  div[data-testid="stMetricLabel"] {
    font-size: 0.82rem;
    line-height: 1.25;
    color: #475569;
  }
  div[data-testid="stMetricLabel"] p,
  div[data-testid="stMetricLabel"] div[data-testid="stMarkdownContainer"] {
    white-space: normal !important;
    overflow: visible !important;
    text-overflow: clip !important;
    overflow-wrap: anywhere;
  }
  div[data-testid="stMetricValue"] {
    font-size: clamp(1.05rem, 1.35vw, 1.55rem);
    line-height: 1.2;
    overflow: visible !important;
    white-space: normal !important;
    text-overflow: clip !important;
  }
  div[data-testid="stMetricValue"] p,
  div[data-testid="stMetricValue"] div,
  div[data-testid="stMetricValue"] div[data-testid="stMarkdownContainer"] {
    overflow: visible !important;
    white-space: normal !important;
    text-overflow: clip !important;
    overflow-wrap: anywhere;
  }
  div[data-testid="stVegaLiteChart"] { overflow: visible !important; }
  .st-key-overview-kpis-row-1 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"],
  .st-key-overview-kpis-row-2 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"],
  .st-key-weather-kpis-row-1 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"],
  .st-key-weather-kpis-row-2 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"],
  .st-key-phase3-season-kpis-row div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"],
  .st-key-phase3-weather-kpis-row-1 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"],
  .st-key-phase3-weather-kpis-row-2 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"],
  .st-key-env-kpis-row div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"],
  .st-key-phase4-soil-kpis-row div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"],
  .st-key-phase4-rotation-kpis-row div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"],
  .st-key-overview-kpis-row-1 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"],
  .st-key-overview-kpis-row-2 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"],
  .st-key-weather-kpis-row-1 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"],
  .st-key-weather-kpis-row-2 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"],
  .st-key-phase3-season-kpis-row div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"],
  .st-key-phase3-weather-kpis-row-1 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"],
  .st-key-phase3-weather-kpis-row-2 div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"],
  .st-key-env-kpis-row div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"],
  .st-key-phase4-soil-kpis-row div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"],
  .st-key-phase4-rotation-kpis-row div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"] {
    height: 100%;
  }
  .map-legend {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.85rem;
    margin: 0.05rem 0 0.35rem 0;
    color: #334155;
    font-size: 0.88rem;
  }
  .legend-chip { display: inline-flex; align-items: center; gap: 0.4rem; font-weight: 600; }
  .legend-swatch {
    width: 15px;
    height: 15px;
    border-radius: 3px;
    display: inline-block;
    border: 1px solid rgba(15, 23, 42, 0.35);
  }
  .legend-outline {
    width: 15px;
    height: 15px;
    border-radius: 3px;
    display: inline-block;
    border: 3px solid #FDE047;
    outline: 2px solid #0f172a;
    background: transparent;
  }
  .field-detail {
    font-size: 0.9rem;
    color: #334155;
  }
  .detail-meta {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.45rem 0.65rem;
    margin-bottom: 0.55rem;
  }
  .detail-meta-item {
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    padding: 0.42rem 0.55rem;
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
  }
  .detail-meta-item span {
    font-size: 0.68rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: #64748b;
  }
  .detail-meta-item strong {
    font-size: 0.93rem;
    color: #0f172a;
    line-height: 1.25;
  }
  .detail-note {
    margin: 0 0 0.45rem 0;
    font-size: 0.76rem;
    line-height: 1.35;
    color: #64748b;
  }
  .availability-list {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }
  .availability-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 0.12rem 0.5rem;
    padding: 0.38rem 0.5rem;
    background: #ffffff;
    border: 1px solid #eef2f7;
    border-radius: 8px;
  }
  .availability-label {
    font-size: 0.82rem;
    font-weight: 700;
    color: #0f172a;
  }
  .status-pill {
    justify-self: end;
    align-self: start;
    padding: 0.1rem 0.42rem;
    border-radius: 999px;
    font-size: 0.66rem;
    font-weight: 700;
    white-space: nowrap;
  }
  .status-pill.available { background: #dcfce7; color: #166534; }
  .status-pill.missing { background: #fef3c7; color: #92400e; }
  .availability-text {
    grid-column: 1 / -1;
    font-size: 0.76rem;
    line-height: 1.35;
    color: #475569;
  }
  .rotation-history-wrap {
    overflow-x: auto;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
  }
  table.rotation-history-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.82rem;
    color: #334155;
  }
  table.rotation-history-table th {
    text-align: left;
    padding: 0.48rem 0.55rem;
    background: #f8fafc;
    color: #475569;
    font-size: 0.72rem;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    border-bottom: 1px solid #e2e8f0;
    white-space: nowrap;
  }
  table.rotation-history-table td {
    vertical-align: top;
    padding: 0.48rem 0.55rem;
    border-bottom: 1px solid #f1f5f9;
    line-height: 1.35;
  }
  table.rotation-history-table tr:last-child td { border-bottom: none; }
  table.rotation-history-table td.source-cell {
    min-width: 230px;
    white-space: normal;
    overflow-wrap: anywhere;
    word-break: break-word;
  }
  table.rotation-history-table td.numeric-cell { white-space: nowrap; }
  @media (max-width: 1300px) {
    .st-key-map-layout div[data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
    .st-key-map-layout div[data-testid="stColumn"] {
      flex: 1 1 100% !important;
      width: 100% !important;
      min-width: 100% !important;
    }
  }
  @media (max-width: 1150px) {
    div[data-testid="stMetricValue"] { font-size: 1.15rem; }
    div[data-testid="stMetricLabel"] { font-size: 0.78rem; }
    .st-key-overview-kpis-row-1 div[data-testid="stHorizontalBlock"],
    .st-key-overview-kpis-row-2 div[data-testid="stHorizontalBlock"],
    .st-key-phase3-season-kpis-row div[data-testid="stHorizontalBlock"],
    .st-key-phase3-weather-kpis-row-1 div[data-testid="stHorizontalBlock"],
    .st-key-phase3-weather-kpis-row-2 div[data-testid="stHorizontalBlock"],
    .st-key-env-kpis-row div[data-testid="stHorizontalBlock"],
    .st-key-phase4-soil-kpis-row div[data-testid="stHorizontalBlock"],
    .st-key-phase4-rotation-kpis-row div[data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
    .st-key-overview-kpis-row-1 div[data-testid="stColumn"],
    .st-key-overview-kpis-row-2 div[data-testid="stColumn"],
    .st-key-phase3-season-kpis-row div[data-testid="stColumn"],
    .st-key-phase3-weather-kpis-row-1 div[data-testid="stColumn"],
    .st-key-phase3-weather-kpis-row-2 div[data-testid="stColumn"],
    .st-key-env-kpis-row div[data-testid="stColumn"],
    .st-key-phase4-soil-kpis-row div[data-testid="stColumn"],
    .st-key-phase4-rotation-kpis-row div[data-testid="stColumn"] {
      flex: 1 1 calc(50% - 0.5rem) !important;
      width: calc(50% - 0.5rem) !important;
      min-width: 220px !important;
    }
  }
  @media (max-width: 1100px) {
    .st-key-overview-charts div[data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
    .st-key-overview-charts div[data-testid="stColumn"] {
      flex: 1 1 100% !important;
      width: 100% !important;
      min-width: 100% !important;
    }
    .st-key-phase3-heatmaps div[data-testid="stHorizontalBlock"],
    .st-key-phase4-rotation-detail div[data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
    .st-key-phase3-heatmaps div[data-testid="stColumn"],
    .st-key-phase4-rotation-detail div[data-testid="stColumn"] {
      flex: 1 1 100% !important;
      width: 100% !important;
      min-width: 100% !important;
    }
  }
  @media (max-width: 820px) {
    div[data-testid="stMetricValue"] { font-size: 1.05rem; }
    .st-key-overview-kpis-row-1 div[data-testid="stColumn"],
    .st-key-overview-kpis-row-2 div[data-testid="stColumn"],
    .st-key-phase3-season-kpis-row div[data-testid="stColumn"],
    .st-key-phase3-weather-kpis-row-1 div[data-testid="stColumn"],
    .st-key-phase3-weather-kpis-row-2 div[data-testid="stColumn"],
    .st-key-env-kpis-row div[data-testid="stColumn"],
    .st-key-weather-kpis-row-1 div[data-testid="stColumn"],
    .st-key-weather-kpis-row-2 div[data-testid="stColumn"],
    .st-key-phase4-soil-kpis-row div[data-testid="stColumn"],
    .st-key-phase4-rotation-kpis-row div[data-testid="stColumn"] {
      flex: 1 1 100% !important;
      width: 100% !important;
      min-width: 100% !important;
    }
    .detail-meta { grid-template-columns: 1fr; }
  }
  .quality-matrix-wrap {
    overflow-x: auto;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
  }
  table.quality-matrix-table {
    width: 100%;
    min-width: 880px;
    border-collapse: collapse;
    font-size: 0.78rem;
    color: #334155;
  }
  table.quality-matrix-table th {
    text-align: left;
    padding: 0.52rem 0.48rem;
    background: #f8fafc;
    color: #475569;
    font-size: 0.69rem;
    letter-spacing: 0.025em;
    text-transform: uppercase;
    border-bottom: 1px solid #e2e8f0;
    white-space: nowrap;
  }
  table.quality-matrix-table td {
    padding: 0.48rem 0.48rem;
    border-bottom: 1px solid #f1f5f9;
    white-space: nowrap;
  }
  table.quality-matrix-table tr:last-child td { border-bottom: none; }
  table.quality-matrix-table tr.selected-row td { background: #fffbeb; }
  table.quality-matrix-table tr.selected-row td:first-child { font-weight: 700; }
  .quality-badge {
    display: inline-block;
    padding: 0.14rem 0.48rem;
    border-radius: 999px;
    font-size: 0.68rem;
    font-weight: 700;
    line-height: 1.35;
  }
  .quality-badge.available { background: #dcfce7; color: #166534; }
  .quality-badge.partial { background: #fef3c7; color: #92400e; }
  .quality-badge.unavailable { background: #fee2e2; color: #991b1b; }
  .quality-definitions {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.65rem;
    margin: 0.25rem 0 0.5rem 0;
  }
  .quality-definition {
    padding: 0.6rem 0.7rem;
    border: 1px solid #e2e8f0;
    border-radius: 9px;
    background: #f8fafc;
    font-size: 0.8rem;
    line-height: 1.4;
    color: #334155;
  }
  .quality-definition strong { display: block; margin-bottom: 0.2rem; color: #0f172a; }
  .st-key-phase5-quality-kpis-row div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"],
  .st-key-phase5-quality-kpis-row div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"] {
    height: 100%;
  }
  @media (max-width: 1150px) {
    .quality-definitions { grid-template-columns: 1fr; }
    .st-key-phase5-quality-kpis-row div[data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
    .st-key-phase5-quality-kpis-row div[data-testid="stColumn"] {
      flex: 1 1 calc(50% - 0.5rem) !important;
      width: calc(50% - 0.5rem) !important;
      min-width: 220px !important;
    }
  }
  @media (max-width: 820px) {
    .st-key-phase5-quality-kpis-row div[data-testid="stColumn"] {
      flex: 1 1 100% !important;
      width: 100% !important;
      min-width: 100% !important;
    }
  }
</style>
"""


def _format_number(
    value: float | None,
    pattern: str = "{:,.1f}",
    suffix: str = "",
) -> str:
    if value is None:
        return "Not available"
    try:
        if pd.isna(value):
            return "Not available"
    except (TypeError, ValueError):
        pass
    return f"{pattern.format(float(value))}{suffix}"


def _optional_soil(config: AppConfig) -> pd.DataFrame:
    try:
        return load_soil_summary(config.runtime_root)
    except DataNotFoundError:
        return pd.DataFrame()


def _field_labels(
    boundaries: pd.DataFrame,
    coverage: pd.DataFrame,
) -> dict[str, str]:
    coverage_by_field = (
        coverage.set_index("field_id").to_dict("index")
        if not coverage.empty and "field_id" in coverage.columns
        else {}
    )
    labels: dict[str, str] = {}
    for record in boundaries.to_dict("records"):
        field_id = str(record.get("field_id"))
        coverage_row = coverage_by_field.get(field_id, {})
        acres = float(record.get("area_acres", 0.0) or 0.0)
        crop = str(coverage_row.get("crop_2025") or record.get("crop") or "Unknown")
        tier = str(coverage_row.get("coverage_label") or "Unavailable")
        labels[field_id] = f"{field_id} · {acres:,.1f} ac · {crop} · {tier}"
    return labels


def _map_legend_html() -> str:
    corn_color = CROP_COLOR_HEX.get("Corn", "#D97706")
    soybean_color = CROP_COLOR_HEX.get("Soybeans", "#15803D")
    return (
        '<div class="map-legend">'
        f'<span class="legend-chip"><span class="legend-swatch" '
        f'style="background:{corn_color};"></span>Corn (2025)</span>'
        f'<span class="legend-chip"><span class="legend-swatch" '
        f'style="background:{soybean_color};"></span>Soybeans (2025)</span>'
        '<span class="legend-chip"><span class="legend-outline"></span>'
        "Selected field</span>"
        "</div>"
    )


def _soil_detail_text(detail: FieldDetail) -> str:
    parts: list[str] = []
    if detail.soil_om_pct is not None:
        parts.append(f"OM {detail.soil_om_pct:.1f}%")
    if detail.soil_ph is not None:
        parts.append(f"pH {detail.soil_ph:.2f}")
    if detail.soil_aws_inches is not None:
        parts.append(f"water storage {detail.soil_aws_inches:.1f} in")
    return " · ".join(parts) if parts else "Field-specific SSURGO summary available"


def _terrain_detail_text(detail: FieldDetail) -> str:
    parts: list[str] = []
    if (
        detail.terrain_elevation_min_m is not None
        and detail.terrain_elevation_max_m is not None
    ):
        parts.append(
            f"elevation {detail.terrain_elevation_min_m:.1f}–"
            f"{detail.terrain_elevation_max_m:.1f} m"
        )
    if detail.terrain_slope_p50_pct is not None:
        parts.append(f"median slope {detail.terrain_slope_p50_pct:.2f}%")
    return " · ".join(parts) if parts else "Field-specific terrain summary available"


def _ndvi_composite_text(
    detail: FieldDetail,
    season_summary: SelectedSeasonSummary,
) -> str:
    if not detail.ndvi_composite_available:
        return "No NDVI composite for this field; no farm average substituted."
    if not season_summary.ndvi_composite_available:
        return f"Yearly composite exists for this field, but not for {season_summary.year}."
    parts: list[str] = []
    if season_summary.ndvi_scene_count is not None:
        parts.append(f"{season_summary.ndvi_scene_count} scenes in {season_summary.year}")
    if (
        season_summary.ndvi_crop_name
        and season_summary.ndvi_crop_name.strip()
        and season_summary.ndvi_crop_name.strip().lower() != "unknown"
    ):
        parts.append(f"crop label {season_summary.ndvi_crop_name}")
    return " · ".join(parts) if parts else f"Available for {season_summary.year}"


def _field_detail_html(
    detail: FieldDetail,
    season_summary: SelectedSeasonSummary,
) -> str:
    """Build a compact, balanced HTML detail panel for the selected field."""

    def esc(value: object) -> str:
        return html.escape(str(value))

    availability = [
        (
            "Soil summary",
            detail.soil_available,
            (
                _soil_detail_text(detail)
                if detail.soil_available
                else "No soil summary for this field; no farm average substituted."
            ),
        ),
        (
            "Terrain summary",
            detail.terrain_available,
            (
                _terrain_detail_text(detail)
                if detail.terrain_available
                else "No terrain summary for this field; no farm average substituted."
            ),
        ),
        (
            "NDVI composite",
            detail.ndvi_composite_available
            and season_summary.ndvi_composite_available,
            _ndvi_composite_text(detail, season_summary),
        ),
        (
            "NDVI observations",
            detail.ndvi_observations_available,
            (
                "Tidy Assignment #3 NDVI observations available for this field."
                if detail.ndvi_observations_available
                else "No tidy NDVI observations for this field; no farm average substituted."
            ),
        ),
    ]
    rows_html = "".join(
        (
            '<div class="availability-row">'
            f'<span class="availability-label">{esc(label)}</span>'
            f'<span class="status-pill {"available" if available else "missing"}">'
            f'{"Available" if available else "Not available"}</span>'
            f'<span class="availability-text">{esc(detail_text)}</span>'
            "</div>"
        )
        for label, available, detail_text in availability
    )
    note_html = (
        f'<div class="detail-note">{esc(detail.coverage_note)}</div>'
        if detail.coverage_note
        else ""
    )
    return (
        '<div class="field-detail">'
        '<div class="detail-meta">'
        '<div class="detail-meta-item"><span>Field ID</span>'
        f'<strong>{esc(detail.field_id)}</strong></div>'
        '<div class="detail-meta-item"><span>Acreage</span>'
        f'<strong>{detail.acres:,.1f} ac</strong></div>'
        '<div class="detail-meta-item"><span>2025 crop</span>'
        f'<strong>{esc(detail.crop_2025)}</strong></div>'
        '<div class="detail-meta-item"><span>Data-coverage tier</span>'
        f'<strong>{esc(detail.coverage_label)}</strong></div>'
        "</div>"
        f"{note_html}"
        f'<div class="availability-list">{rows_html}</div>'
        "</div>"
    )


def _render_overview(
    boundaries: pd.DataFrame,
    coverage: pd.DataFrame,
    overview,
    detail: FieldDetail,
    season_summary: SelectedSeasonSummary,
    selection: DashboardSelection,
) -> None:
    st.subheader("Farm overview")
    st.caption(
        "Farm-wide 2025 boundary totals and field-specific selected-field "
        "measurements. Missing soil or NDVI layers are labeled explicitly, "
        "never filled with farm averages."
    )

    corn_acres = overview.crop_acres.get("Corn", 0.0)
    soybean_acres = overview.crop_acres.get("Soybeans", 0.0)
    corn_fields = overview.crop_fields.get("Corn", 0)
    soybean_fields = overview.crop_fields.get("Soybeans", 0)

    with st.container(key="overview-kpis-row-1"):
        row_one = st.columns(4, gap="small")
        row_one[0].metric(
            "Total farm acreage",
            f"{overview.total_acres:,.1f} ac",
            help="Sum of the 10 field boundary areas in the canonical runtime GeoJSON.",
            border=True,
        )
        row_one[1].metric(
            "Fields",
            f"{overview.total_fields}",
            help="All 10 Iowa Demo Farm fields are covered by boundaries, weather, and CDL.",
            border=True,
        )
        row_one[2].metric(
            "2025 Corn acreage",
            f"{corn_acres:,.1f} ac",
            help=f"{corn_fields} fields with Corn as the 2025 boundary crop.",
            border=True,
        )
        row_one[3].metric(
            "2025 Soybean acreage",
            f"{soybean_acres:,.1f} ac",
            help=f"{soybean_fields} fields with Soybeans as the 2025 boundary crop.",
            border=True,
        )

    with st.container(key="overview-kpis-row-2"):
        row_two = st.columns(4, gap="small")
        row_two[0].metric(
            "Soil-data coverage",
            f"{overview.soil_fields} / {overview.total_fields} fields",
            help=(
                f"{overview.soil_acres:,.1f} ac · {overview.soil_share_pct:.1f}% of farm "
                "acreage. Rich soil/terrain/NDVI coverage exists for ia-r1–ia-r3."
            ),
            border=True,
        )
        row_two[1].metric(
            f"Selected field · {selection.field_id}",
            f"{detail.acres:,.1f} ac",
            help=f"2025 crop: {detail.crop_2025} · Coverage tier: {detail.coverage_label}",
            border=True,
        )
        row_two[2].metric(
            f"{selection.year} growing-season GDD",
            _format_number(season_summary.gdd_f, "{:,.0f}", " °F-days"),
            help=(
                f"{selection.field_id} · April 1–October 31 · base 50°F, "
                "86°F maximum cap (86/50°F GDD)."
            ),
            border=True,
        )
        row_two[3].metric(
            f"{selection.year} growing-season precipitation",
            _format_number(season_summary.precipitation_in, "{:,.2f}", " in"),
            help=f"{selection.field_id} · April 1–October 31 field-specific modeled weather.",
            border=True,
        )

    st.markdown("##### Overview charts")
    crop_frame = crop_acreage_frame(boundaries)
    with st.container(key="overview-charts"):
        chart_cols = st.columns([1.0, 1.25], gap="large")
        with chart_cols[0]:
            with st.container(border=True):
                st.altair_chart(build_crop_acreage_chart(boundaries), width="stretch")
                crop_summary = " · ".join(
                    f"{row.crop}: {row.acres:,.1f} ac ({int(row.fields)} fields, "
                    f"{row.share_pct:.1f}%)"
                    for row in crop_frame.itertuples(index=False)
                )
                st.caption(crop_summary)
        with chart_cols[1]:
            with st.container(border=True):
                st.altair_chart(
                    build_field_acreage_chart(boundaries, coverage, selection.field_id),
                    width="stretch",
                )
                st.caption(
                    "All 10 fields sorted by acreage. Colors match the 2025 crop "
                    "legend; the selected field is fully opaque with a dark outline."
                )

    st.markdown("##### Selected field environmental summary")
    st.caption(
        f"Field-specific measurements for {selection.field_id} in "
        f"{selection.year}. The growing season is April 1–October 31."
    )
    with st.container(key="weather-kpis-row-1"):
        weather_cards = st.columns(3, gap="small")
        weather_cards[0].metric(
            "Season days",
            f"{season_summary.weather_days}",
            help="Days in the April 1–October 31 growing season with weather data.",
            border=True,
        )
        weather_cards[1].metric(
            "GDD (86/50°F)",
            _format_number(season_summary.gdd_f, "{:,.0f}", " °F-days"),
            border=True,
        )
        weather_cards[2].metric(
            "Precipitation",
            _format_number(season_summary.precipitation_in, "{:,.2f}", " in"),
            border=True,
        )
    with st.container(key="weather-kpis-row-2"):
        weather_cards = st.columns(2, gap="small")
        weather_cards[0].metric(
            "Mean temperature",
            _format_number(season_summary.mean_temp_f, "{:,.1f}", " °F"),
            border=True,
        )
        if (
            season_summary.min_temp_f is not None
            and season_summary.max_temp_f is not None
        ):
            range_value = (
                f"{season_summary.min_temp_f:,.1f}–"
                f"{season_summary.max_temp_f:,.1f} °F"
            )
        else:
            range_value = "Not available"
        weather_cards[1].metric(
            "Min–max temperature",
            range_value,
            border=True,
        )

    with st.container(key="env-kpis-row"):
        env_cards = st.columns(4, gap="small")
        env_cards[0].metric(
            "Soil organic matter",
            _format_number(detail.soil_om_pct, "{:,.1f}", "%"),
            help="Field-specific SSURGO average; not a farm average.",
            border=True,
        )
        env_cards[1].metric(
            "Soil pH",
            _format_number(detail.soil_ph, "{:,.2f}"),
            help="Field-specific SSURGO average; not a farm average.",
            border=True,
        )
        if season_summary.ndvi_composite_available:
            if season_summary.ndvi_scene_count is not None:
                ndvi_value = f"{season_summary.ndvi_scene_count} scenes"
            else:
                ndvi_value = "Available"
        else:
            ndvi_value = "Not available"
        env_cards[2].metric(
            f"{selection.year} NDVI composite",
            ndvi_value,
            help=(
                "Field-specific yearly NDVI composite availability; no farm "
                "average is substituted when missing."
            ),
            border=True,
        )
        env_cards[3].metric(
            "Terrain median slope",
            _format_number(detail.terrain_slope_p50_pct, "{:,.2f}", "%"),
            help="Field-specific DEM terrain summary; not a farm average.",
            border=True,
        )


def _render_map_section(
    boundaries: pd.DataFrame,
    coverage: pd.DataFrame,
    detail: FieldDetail,
    season_summary: SelectedSeasonSummary,
    selection: DashboardSelection,
) -> None:
    st.subheader("Interactive field map")
    st.caption(
        "All 10 actual field boundaries from the runtime GeoJSON are colored "
        "by 2025 crop. Use the sidebar Field selector to move the highlight; "
        "hover any field for crop, acreage, coverage, and availability details."
    )

    with st.container(key="map-layout"):
        map_col, detail_col = st.columns([1.55, 1.0], gap="large")

        with map_col:
            with st.container(border=True):
                st.markdown(_map_legend_html(), unsafe_allow_html=True)
                deck = build_field_map_deck(
                    boundaries,
                    coverage,
                    selection.field_id,
                )
                st.pydeck_chart(
                    deck,
                    width="stretch",
                    height=680,
                    alt=(
                        "Interactive map of all 10 Iowa Demo Farm field boundaries "
                        "colored by 2025 crop, with the selected field "
                        f"{selection.field_id} highlighted."
                    ),
                )
                if deck.map_provider == "mapbox":
                    basemap_label = "Mapbox satellite imagery"
                else:
                    basemap_label = "CARTO Voyager basemap"
                st.caption(
                    f"Basemap: {basemap_label}. Field IDs are labeled at each field; "
                    f"{selection.field_id} is highlighted with a brighter fill and "
                    "a dark halo with yellow outline."
                )

        with detail_col:
            with st.container(border=True):
                st.markdown("#### Selected field detail")
                st.markdown(
                    _field_detail_html(detail, season_summary),
                    unsafe_allow_html=True,
                )


def _render_season_story(
    weather: pd.DataFrame,
    a3_daily_weather: pd.DataFrame,
    a3_observations: pd.DataFrame,
    a3_year_summary: pd.DataFrame,
    ndvi_yearly: pd.DataFrame,
    crop_history: pd.DataFrame,
    selection: DashboardSelection,
) -> None:
    st.subheader("Season story")
    st.caption(
        "Shared sidebar field and year · April 1–October 31 (214 days) · "
        "discrete Sentinel-2 NDVI observations at acquisition dates with no "
        "interpolation · NASA POWER modeled gridded weather, not on-farm "
        "station observations."
    )

    context = build_season_story_context(
        weather,
        a3_daily_weather,
        a3_observations,
        a3_year_summary,
        ndvi_yearly,
        crop_history,
        selection.field_id,
        selection.year,
    )
    availability = context.availability
    summary = context.year_summary

    with st.container(key="phase3-season-kpis-row"):
        kpis = st.columns(4, gap="small")
        if availability.status == "observations":
            ndvi_label = f"{selection.year} NDVI observations"
            ndvi_value = f"{availability.observation_count} observations"
            ndvi_help = availability.message
        elif availability.status == "composite_only":
            ndvi_label = f"{selection.year} NDVI composite"
            ndvi_value = (
                f"{availability.scene_count} scenes"
                if availability.scene_count is not None
                else "Composite only"
            )
            ndvi_help = availability.message
        else:
            ndvi_label = f"{selection.year} NDVI"
            ndvi_value = "Not available"
            ndvi_help = availability.message
        kpis[0].metric(
            ndvi_label,
            ndvi_value,
            help=ndvi_help,
            border=True,
        )
        kpis[1].metric(
            "Season precipitation",
            _format_number(summary.get("precip_in_total"), "{:,.2f}", " in"),
            help=(
                f"{selection.field_id} · April 1–October 31 field-specific "
                "NASA POWER modeled gridded weather (not on-farm station "
                "observations)."
            ),
            border=True,
        )
        kpis[2].metric(
            "Growing-season GDD",
            _format_number(summary.get("gdd_f_season_total"), "{:,.0f}", " °F-days"),
            help=(
                "April 1–October 31 capped base 50°F / 86°F GDD "
                "(base 10°C / cap 30°C)."
            ),
            border=True,
        )
        kpis[3].metric(
            "Mean temperature",
            _format_number(summary.get("temp_mean_f_season"), "{:,.1f}", " °F"),
            help="April 1–October 31 daily mean temperature from modeled weather.",
            border=True,
        )

    if availability.has_observations:
        with st.container(border=True):
            st.plotly_chart(
                build_four_panel_season_figure(context),
                width="stretch",
                config={"displaylogo": False},
            )
            st.caption(
                f"{context.source_note} Panel A shows {availability.observation_count} "
                "discrete used_in_panel NDVI observations with acquisition dates "
                "and p05–p95 field ranges at those dates; no line is drawn between "
                "acquisitions and no daily NDVI is interpolated."
            )
            st.markdown(
                "**Agricultural interpretation:** "
                + build_season_story_interpretation(context)
            )

        ndvi_parts: list[str] = [
            f"{availability.observation_count} in-season NDVI acquisition(s) "
            f"(used_in_panel=True) for {selection.field_id} in {selection.year}"
        ]
        if context.ndvi_peak is not None:
            peak_date = context.ndvi_peak.get("date")
            peak_mean = context.ndvi_peak.get("ndvi_mean")
            if peak_date is not None and pd.notna(peak_date) and peak_mean is not None:
                peak_text = (
                    f"peak {float(peak_mean):.3f} on "
                    f"{pd.Timestamp(peak_date).strftime('%b %d')}"
                )
                p05 = context.ndvi_peak.get("ndvi_p05")
                p95 = context.ndvi_peak.get("ndvi_p95")
                if p05 is not None and p95 is not None:
                    peak_text += f" (p05–p95 {float(p05):.3f}–{float(p95):.3f})"
                ndvi_parts.append(peak_text)
        season_mean = summary.get("ndvi_season_mean")
        if season_mean is not None and pd.notna(season_mean):
            ndvi_parts.append(f"season mean NDVI {float(season_mean):.3f}")
        if context.max_gap_days is not None:
            gap_text = f"largest observation gap {context.max_gap_days} days"
            if context.max_gap_start is not None and context.max_gap_end is not None:
                gap_text += (
                    f" ({context.max_gap_start.strftime('%b %d')}–"
                    f"{context.max_gap_end.strftime('%b %d')})"
                )
            ndvi_parts.append(gap_text)
        st.markdown("**NDVI summary:** " + " · ".join(ndvi_parts) + ".")

        if context.gap_warnings:
            for gap in context.gap_warnings:
                st.warning(
                    f"{selection.year} NDVI observation gap warning: "
                    f"{gap['caption']}. Sparse acquisitions (about seven per "
                    "season) cannot resolve daily canopy change."
                )
        elif context.max_gap_days is not None:
            st.info(
                f"Largest NDVI observation gap for {selection.year}: "
                f"{context.max_gap_days} days, below the 45-day warning threshold."
            )
        else:
            st.info(
                "No NDVI observation-gap warning is triggered for this field-year."
            )

        st.markdown("##### Detected events and weather summaries")
        st.caption(
            "Events are derived from the validated Assignment #3 daily weather "
            "and NDVI observation tables using fixed, documented rules; no "
            "events are invented."
        )
        if context.headline_events:
            for event in context.headline_events:
                st.markdown(f"- **{event['label']}** — {event['caption']}")
        else:
            st.info("No headline events were detected for this field-year.")
        if not context.events.empty:
            with st.expander(
                f"All detected events for {selection.year} "
                f"({len(context.events)})"
            ):
                event_table = context.events[
                    [
                        "category",
                        "label",
                        "date_start",
                        "date_end",
                        "value",
                        "unit",
                        "short_caption",
                    ]
                ].copy()
                st.dataframe(event_table, width="stretch", hide_index=True)
                st.caption(
                    "Fixed rules: NDVI gap ≥ 45 days; NDVI change ≥ 0.20; "
                    "heavy rain ≥ 1.00 in; hot day Tmax ≥ 95°F; dry spell ≥ 14 "
                    "days below 0.01 in/day; frost window Tmin ≤ 32°F; GDD "
                    "milestone 2,000 °F-days."
                )
    elif availability.status == "composite_only":
        st.info(availability.message)
        if not context.composite_yearly.empty:
            with st.container(border=True):
                st.markdown("#### NDVI composite metadata")
                st.plotly_chart(
                    build_ndvi_composite_figure(
                        context.composite_yearly,
                        selection.field_id,
                        selection.year,
                    ),
                    width="stretch",
                    config={"displaylogo": False},
                )
                composite_table = context.composite_yearly[
                    ["year", "crop_name", "scene_count", "composite_tif"]
                ].copy()
                st.dataframe(composite_table, width="stretch", hide_index=True)
                st.caption(
                    "Yearly composite scene counts and metadata only. These are "
                    "not acquisition dates or tidy daily NDVI observations, and "
                    "no observation timeline is plotted for this field."
                )
        if context.daily.empty:
            st.info(
                f"No field-specific daily weather is available for "
                f"{selection.field_id} in {selection.year}."
            )
        else:
            with st.container(border=True):
                st.plotly_chart(
                    build_weather_only_figure(context),
                    width="stretch",
                    config={"displaylogo": False},
                )
                st.caption(
                    f"Field-specific weather for {selection.field_id} in "
                    f"{selection.year}. {context.source_note}"
                )
    else:
        st.warning(availability.message)
        if context.daily.empty:
            st.info(
                f"No field-specific daily weather is available for "
                f"{selection.field_id} in {selection.year}."
            )
        else:
            with st.container(border=True):
                st.plotly_chart(
                    build_weather_only_figure(context),
                    width="stretch",
                    config={"displaylogo": False},
                )
                st.caption(
                    f"Field-specific weather for {selection.field_id} in "
                    f"{selection.year}. {context.source_note}"
                )


def _render_weather_section(
    weather: pd.DataFrame,
    selection: DashboardSelection,
) -> None:
    st.subheader("Weather")
    st.caption(
        "NASA POWER modeled gridded daily weather (0.5° × 0.625°), not "
        "on-farm station observations. Growing season is April 1–October 31 "
        "(214 days)."
    )
    context = build_weather_context(weather, selection.field_id, selection.year)
    selected = context.selected_metrics

    with st.expander("Methodology & Thresholds", expanded=False):
        st.markdown("**Documented thresholds and definitions (fixed rules):**")
        st.markdown(
            f"- **Season window:** {THRESHOLD_DOCUMENTATION['season']}\n"
            f"- **GDD:** {THRESHOLD_DOCUMENTATION['gdd']}\n"
            f"- **Frost day:** {THRESHOLD_DOCUMENTATION['frost_day']} "
            f"({FROST_F:.0f}°F)\n"
            f"- **Heat day:** {THRESHOLD_DOCUMENTATION['heat_day']} "
            f"({HEAT_DAY_F:.0f}°F)\n"
            f"- **Hot day:** {THRESHOLD_DOCUMENTATION['hot_day']} "
            f"({HOT_DAY_F:.0f}°F)\n"
            f"- **Heavy rain:** {THRESHOLD_DOCUMENTATION['heavy_rain']} · "
            f"**Dry spell:** {THRESHOLD_DOCUMENTATION['dry_spell']}"
        )

    if selected is None:
        st.warning(
            f"No 2021–2025 daily weather record is available for "
            f"{selection.field_id} in {selection.year}."
        )
    else:
        with st.container(key="phase3-weather-kpis-row-1"):
            row_one = st.columns(4, gap="small")
            row_one[0].metric(
                "Season precipitation",
                _format_number(selected.get("precip_in"), "{:,.2f}", " in"),
                help="April 1–October 31 field-specific NASA POWER modeled precipitation.",
                border=True,
            )
            row_one[1].metric(
                "Cumulative GDD",
                _format_number(selected.get("gdd_f"), "{:,.0f}", " °F-days"),
                help=(
                    "April 1–October 31 capped base 50°F / 86°F GDD "
                    f"(cap {GDD_CAP_F:.0f}°F)."
                ),
                border=True,
            )
            row_one[2].metric(
                "Mean temperature",
                _format_number(selected.get("mean_temp_f"), "{:,.1f}", " °F"),
                help="April 1–October 31 daily mean temperature from modeled weather.",
                border=True,
            )
            row_one[3].metric(
                "Season days",
                f"{int(selected.get('weather_days', 0))}",
                help=f"Expected canonical season length: {SEASON_DAYS} days.",
                border=True,
            )
        with st.container(key="phase3-weather-kpis-row-2"):
            row_two = st.columns(4, gap="small")
            row_two[0].metric(
                "Frost days (≤32°F)",
                f"{int(selected.get('frost_days', 0))}",
                help="Days with daily Tmin at or below 32°F (0°C).",
                border=True,
            )
            row_two[1].metric(
                "Heat days (≥86°F)",
                f"{int(selected.get('heat_days', 0))}",
                help="Days with daily Tmax at or above 86°F (30°C).",
                border=True,
            )
            row_two[2].metric(
                "Hot days (≥95°F)",
                f"{int(selected.get('hot_days', 0))}",
                help="Days with daily Tmax at or above 95°F (35°C).",
                border=True,
            )
            min_temp = selected.get("min_temp_f")
            max_temp = selected.get("max_temp_f")
            if (
                min_temp is not None
                and max_temp is not None
                and pd.notna(min_temp)
                and pd.notna(max_temp)
            ):
                range_value = f"{float(min_temp):,.1f}–{float(max_temp):,.1f} °F"
            else:
                range_value = "Not available"
            row_two[3].metric(
                "Min–max temperature",
                range_value,
                help="Season minimum and maximum daily temperature.",
                border=True,
            )

    st.markdown("##### Agricultural interpretation")
    for note in context.interpretations:
        st.markdown(f"- {note}")
    st.caption(
        "Interpretations are descriptive comparisons from NASA POWER modeled "
        "gridded weather, not on-farm station observations, and do not "
        "establish cause and effect."
    )

    with st.container(border=True):
        st.plotly_chart(
            build_monthly_precip_figure(context),
            width="stretch",
            config={"displaylogo": False},
        )
        st.caption(
            "Monthly bars compare the selected field-year with the 2021–2025 "
            "field mean; whiskers show the 5-year min–max range. All values "
            "are modeled NASA POWER gridded data."
        )

    with st.container(key="phase3-heatmaps"):
        heatmap_cols = st.columns(2, gap="large")
        with heatmap_cols[0]:
            with st.container(border=True):
                st.plotly_chart(
                    build_seasonal_precip_heatmap(
                        context.metrics,
                        selection.field_id,
                        selection.year,
                    ),
                    width="stretch",
                    config={"displaylogo": False},
                )
                st.caption(
                    "Seasonal precipitation totals (April 1–October 31) for all "
                    "10 fields and 2021–2025. The outlined cell is the shared "
                    "sidebar selection."
                )
        with heatmap_cols[1]:
            with st.container(border=True):
                st.plotly_chart(
                    build_seasonal_gdd_heatmap(
                        context.metrics,
                        selection.field_id,
                        selection.year,
                    ),
                    width="stretch",
                    config={"displaylogo": False},
                )
                st.caption(
                    "Seasonal capped base 50°F / 86°F GDD for all 10 fields and "
                    "2021–2025; same shared sidebar selection outline."
                )

    with st.container(border=True):
        st.plotly_chart(
            build_cumulative_gdd_figure(
                weather,
                selection.field_id,
                selection.year,
            ),
            width="stretch",
            config={"displaylogo": False},
        )
        st.caption(
            "Cumulative GDD uses season-day alignment across years so April "
            "1–October 31 dates line up; the selected year is emphasized."
        )

    with st.container(border=True):
        st.plotly_chart(
            build_temperature_figure(context),
            width="stretch",
            config={"displaylogo": False},
        )
        st.caption(
            "Daily Tmax/Tmin with documented thresholds: frost Tmin ≤ 32°F, "
            "heat Tmax ≥ 86°F, hot Tmax ≥ 95°F. NASA POWER is modeled gridded "
            "data, not on-farm station observations."
        )


def _soil_status_value(row: pd.Series) -> str:
    status = str(row.get("score_status") or "unavailable")
    if status == "complete":
        return f"{float(row['resilience_score']):.1f} / 100"
    if status == "incomplete":
        return "Incomplete"
    return "Unavailable"


def _render_soil_sustainability(
    soil: pd.DataFrame,
    boundaries: pd.DataFrame,
    selection: DashboardSelection,
) -> None:
    st.subheader("Soil & Sustainability")
    st.caption(
        "Field-level SSURGO summaries for ia-r1–ia-r3 · exploratory Soil "
        "Resilience Indicator (0–100) is a transparent screening aid, not "
        "validated soil health or a sustainability certification. "
        "ia-r4–ia-r10 have no field-level SSURGO summary and no score."
    )
    resilience = build_soil_resilience(soil)
    comparison = build_soil_comparison(resilience)
    selected_rows = resilience.loc[
        resilience["field_id"].astype(str).eq(str(selection.field_id))
    ]
    selected = selected_rows.iloc[0] if not selected_rows.empty else None

    if selected is not None:
        indicator_value = _soil_status_value(selected)
        if selected["score_status"] == "complete":
            indicator_help = (
                "Weighted 0–100 exploratory screening indicator from five "
                "SSURGO components; see methodology below."
            )
        elif selected["score_status"] == "incomplete":
            indicator_help = (
                "Missing component(s): "
                + str(selected["missing_components"])
                + ". No full score is fabricated."
            )
        else:
            indicator_help = (
                "No field-level SSURGO summary exists for this field; no "
                "score or farm average is substituted."
            )
    else:
        indicator_value = "Unavailable"
        indicator_help = "No field-level SSURGO summary exists for this field."

    with st.container(key="phase4-soil-kpis-row"):
        kpis = st.columns(5, gap="small")
        kpis[0].metric(
            "SSURGO organic matter",
            _format_number(
                selected.get("avg_om_pct") if selected is not None else None,
                "{:,.1f}",
                "%",
            ),
            help="Field-specific SSURGO average; no farm average substituted.",
            border=True,
        )
        kpis[1].metric(
            "SSURGO pH",
            _format_number(
                selected.get("avg_ph") if selected is not None else None,
                "{:,.2f}",
            ),
            help="Field-specific SSURGO average pH (1:1 water).",
            border=True,
        )
        kpis[2].metric(
            "SSURGO water storage",
            _format_number(
                selected.get("total_aws_inches") if selected is not None else None,
                "{:,.2f}",
                " in",
            ),
            help="Total available water storage (AWS) in inches from SSURGO.",
            border=True,
        )
        kpis[3].metric(
            "SSURGO CEC",
            _format_number(
                selected.get("avg_cec") if selected is not None else None,
                "{:,.1f}",
            ),
            help="Average cation exchange capacity from the field SSURGO summary.",
            border=True,
        )
        kpis[4].metric(
            "Soil Resilience Indicator",
            indicator_value,
            help=indicator_help,
            border=True,
        )

    if selected is None:
        st.warning(
            f"Soil Resilience Indicator unavailable for {selection.field_id}: "
            "no field-level SSURGO summary; no score or farm average substituted."
        )
    elif selected["score_status"] == "unavailable":
        st.warning(
            f"Soil Resilience Indicator unavailable for {selection.field_id}: "
            "no field-level SSURGO summary; no score or farm average substituted."
        )
    elif selected["score_status"] == "incomplete":
        st.warning(
            f"Soil Resilience Indicator incomplete for {selection.field_id}: "
            f"missing {selected['missing_components']}. Available components: "
            f"{selected['available_components']} "
            f"({float(selected['available_weight_pct']):.1f}% of total weight). "
            "No full score is shown."
        )
    else:
        texture_bits = []
        if pd.notna(selected.get("avg_clay_pct")):
            texture_bits.append(f"clay {float(selected['avg_clay_pct']):.1f}%")
        if pd.notna(selected.get("avg_silt_pct")):
            texture_bits.append(f"silt {float(selected['avg_silt_pct']):.1f}%")
        if pd.notna(selected.get("avg_sand_pct")):
            texture_bits.append(f"sand {float(selected['avg_sand_pct']):.1f}%")
        st.markdown(
            f"**Selected field soil · {selection.field_id}:** "
            f"dominant soil {selected.get('dominant_soil') or 'Not available'} · "
            f"drainage {selected.get('drainage_class') or 'Not available'} · "
            f"erosion screening {selected.get('erosion_risk') or 'Not available'} "
            "(screening metadata, not measured erosion) · texture "
            + (", ".join(texture_bits) if texture_bits else "Not available")
            + f" · available components: {selected.get('available_components') or 'none'}."
        )

    st.markdown("##### Organic matter vs available water storage")
    with st.container(border=True):
        st.plotly_chart(
            build_soil_bubble_figure(
                resilience, boundaries, selection.field_id
            ),
            width="stretch",
            config={"displaylogo": False},
        )
        st.caption(
            "Bubble area is field acreage; color is the documented SSURGO "
            "drainage class (hover shows erosion-risk screening metadata, which "
            "is not measured erosion). Only ia-r1–ia-r3 have field-level SSURGO "
            "summaries; missing fields are not imputed."
        )

    st.markdown("##### Concise comparison across soil-covered fields")
    st.markdown(comparison.text)
    if comparison.unavailable_fields:
        st.caption(
            "Unavailable scoring for "
            + ", ".join(comparison.unavailable_fields)
            + ": no field-level SSURGO summary; no resilience score is calculated."
        )

    st.markdown("**Soil interpretation:** " + build_soil_interpretation(resilience))
    st.markdown("##### Field-level soil summaries and screening scores")
    st.dataframe(
        build_soil_summary_display_table(resilience),
        width="stretch",
        hide_index=True,
    )
    st.caption(
        "Erosion screening is the runtime SSURGO categorical screening "
        "metadata (not measured erosion); terrain proxies are never treated as "
        "measured erosion. Blank values mean unavailable, never zero or a farm "
        "average."
    )

    with st.expander("Methodology & weights", expanded=False):
        weights_text = " · ".join(
            f"{label} {SOIL_RESILIENCE_WEIGHTS[key] * 100:.0f}%"
            for key, label in (
                ("organic_matter", "OM"),
                ("available_water_storage", "AWS"),
                ("ph_proximity", "pH proximity to 6.0–7.0"),
                ("erosion_screening", "erosion-risk screening"),
                ("drainage", "drainage class"),
            )
        )
        st.markdown(
            "**Exploratory Soil Resilience Indicator (0–100):** "
            f"{weights_text}. "
            "This is a transparent screening indicator only, not validated soil "
            "health, a sustainability certification, or a yield prediction."
        )
        st.markdown(
            "- **OM score:** average SSURGO OM percent normalized linearly on "
            "0–10% and clipped to 0–100.\n"
            "- **AWS score:** total available water storage in inches normalized "
            "linearly on 0–12 in and clipped to 0–100.\n"
            "- **pH score:** 100 inside pH 6.0–7.0; outside that band the score "
            "falls by 50 points per pH unit and is clipped to 0–100.\n"
            "- **Erosion-risk screening score:** maps the runtime categorical "
            "label "
            + ", ".join(
                f"{label} = {score:.0f}"
                for label, score in EROSION_RISK_SCORES.items()
            )
            + ". In this runtime the "
            "summary label is assigned as screening metadata (moderate for all "
            "three summarized fields); it is not a measured erosion rate and "
            "terrain proxies are not used as measured erosion.\n"
            "- **Drainage score:** maps SSURGO drainage classes to fixed "
            "screening scores: "
            + ", ".join(
                f"{label} = {score:.0f}"
                for label, score in DRAINAGE_CLASS_SCORES.items()
            )
            + ".\n"
            "- **Missing data:** every field receives a row. A field with no "
            "SSURGO summary is `Unavailable` with no score. A field with a "
            "summary but any missing/unmapped required component is "
            "`Incomplete`: present component scores and raw values remain "
            "visible, the available weight share is reported, and no full score "
            "is fabricated. No missing values are imputed."
        )
        st.dataframe(
            component_score_frame(resilience),
            width="stretch",
            hide_index=True,
        )


def _rotation_history_html(history: pd.DataFrame) -> str:
    """Render selected-field crop history with wrapped, readable provenance."""

    check_labels = {
        "cdl_primary": "CDL primary crop",
        "not_covered": "Composition not covered (label-only year)",
        "not_in_2019_2023_cdl_composition": "Outside 2019–2023 CDL composition window",
        "unavailable": "Unavailable",
    }

    def cell_text(value: object, fallback: str = "—") -> str:
        if value is None:
            return fallback
        try:
            if pd.isna(value):
                return fallback
        except (TypeError, ValueError):
            pass
        text = str(value).strip()
        return html.escape(text) if text else fallback

    rows_html: list[str] = []
    for _, row in history.iterrows():
        purity = row.get("purity_pct")
        try:
            purity_text = (
                f"{float(purity):.1f}%"
                if purity is not None and not pd.isna(purity)
                else "—"
            )
        except (TypeError, ValueError):
            purity_text = "—"
        pixels = row.get("pixel_count")
        try:
            pixels_text = (
                f"{int(float(pixels)):,}"
                if pixels is not None and not pd.isna(pixels)
                else "—"
            )
        except (TypeError, ValueError):
            pixels_text = "—"
        raw_check = row.get("composition_check")
        check_key = "" if raw_check is None else str(raw_check)
        if check_key in check_labels:
            check_text = html.escape(check_labels[check_key])
        else:
            check_text = cell_text(raw_check, fallback="—")
        rows_html.append(
            "<tr>"
            f"<td class=\"numeric-cell\">{int(row.get('year'))}</td>"
            f"<td>{cell_text(row.get('crop_name'))}</td>"
            f"<td class=\"numeric-cell\">{purity_text}</td>"
            f"<td class=\"numeric-cell\">{pixels_text}</td>"
            f"<td class=\"source-cell\">{cell_text(row.get('source'), fallback='Not available')}</td>"
            f"<td>{check_text}</td>"
            "</tr>"
        )
    return (
        '<div class="rotation-history-wrap">'
        '<table class="rotation-history-table">'
        "<thead><tr>"
        "<th>Year</th><th>Crop label</th><th>Purity</th><th>Pixels</th>"
        "<th>Source / provenance</th><th>Composition check</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table></div>"
    )


def _render_rotation_crops(
    cdl_history: pd.DataFrame,
    crop_rotation: pd.DataFrame,
    a3_crop_history: pd.DataFrame,
    boundaries: pd.DataFrame,
    selection: DashboardSelection,
) -> None:
    st.subheader("Rotation & Crops")
    st.caption(
        "2019–2023 crop composition comes from the CDL tables for all 10 "
        "fields. 2024–2025 are label-only observations where supported and are "
        "never treated as 2019–2023 CDL composition. Predicted next crop is a "
        "heuristic scenario only."
    )
    context = build_rotation_context(
        cdl_history,
        crop_rotation,
        a3_crop_history,
        boundaries,
        selection.field_id,
        selection.year,
    )
    if context.selected_year_available and context.selected_year_crop:
        selected_crop_value = str(context.selected_year_crop)
        if context.selected_year_label_only:
            selected_crop_help = (
                f"Label-only {selection.year} observation from "
                f"{context.selected_year_source}; not CDL composition."
            )
        else:
            selected_crop_help = (
                f"{selection.year} CDL primary crop (largest reported pixel share)."
            )
    else:
        selected_crop_value = "Not available"
        selected_crop_help = (
            f"No supported {selection.year} crop label for {selection.field_id}; "
            "no label is inferred from the heuristic outlook."
        )
    if context.selected_year_purity is not None:
        purity_value = f"{context.selected_year_purity:.1f}%"
        purity_help = (
            "Primary-crop purity for the selected field-year. For 2024–2025 "
            "this comes from the Assignment #3 crop-history label and is not "
            "2019–2023 CDL composition."
            if context.selected_year_label_only
            else "Selected-year CDL primary-crop pixel share."
        )
    else:
        purity_value = "Not available"
        purity_help = (
            "No purity is available for this selected field-year label "
            "(for example, a 2025 boundary crop label)."
        )
    if context.mean_purity_2019_2023 is not None:
        mean_purity_value = f"{context.mean_purity_2019_2023:.1f}%"
    else:
        mean_purity_value = "Not available"
    heuristic_value = (
        str(context.heuristic_next_crop)
        if context.heuristic_next_crop
        else "Not available"
    )

    with st.container(key="phase4-rotation-kpis-row"):
        kpis = st.columns(4, gap="small")
        kpis[0].metric(
            f"{selection.year} crop label",
            selected_crop_value,
            help=selected_crop_help,
            border=True,
        )
        kpis[1].metric(
            f"{selection.year} crop purity",
            purity_value,
            help=purity_help,
            border=True,
        )
        kpis[2].metric(
            "Mean 2019–2023 CDL purity",
            mean_purity_value,
            help="Mean primary-crop pixel share across the 2019–2023 CDL years for this field.",
            border=True,
        )
        kpis[3].metric(
            "Heuristic next crop (scenario)",
            heuristic_value,
            help=(
                "Heuristic rotation outlook only; not an observed 2024 CDL "
                "label, not a forecast, and not causal."
            ),
            border=True,
        )

    if not context.selected_year_available:
        st.warning(
            f"No supported {selection.year} crop label is available for "
            f"{selection.field_id}; no label is inferred from the heuristic "
            "outlook and 2024–2025 labels are never treated as 2019–2023 CDL "
            "composition."
        )
    else:
        provenance = (
            f"**Selected {selection.year} crop provenance · "
            f"{selection.field_id}:** {selected_crop_value} — "
            f"{context.selected_year_source}"
        )
        if context.selected_year_purity is not None:
            provenance += f" · purity {context.selected_year_purity:.1f}%"
        if context.selected_year_label_only:
            provenance += " · label-only observation, not 2019–2023 CDL composition"
        st.markdown(provenance + ".")

    st.markdown("##### Field-by-year crop rotation")
    with st.container(border=True):
        st.plotly_chart(
            build_rotation_heatmap_figure(
                context.history, selection.field_id, selection.year
            ),
            width="stretch",
            config={"displaylogo": False},
        )
        st.caption(
            "2019–2023 cells are CDL composition primary crops. 2024–2025 "
            "cells are label-only observations where supported and are marked "
            "with * (lighter colors); a dash means no supported label. For "
            "2025, all ten fields have a boundary crop label; 2024 is supported "
            "only for ia-r3 via Assignment #3 crop history. The outlined cell "
            "is the shared sidebar selection."
        )

    with st.container(key="phase4-rotation-detail"):
        detail_cols = st.columns([1.05, 1.0], gap="large")
        with detail_cols[0]:
            with st.container(border=True):
                st.markdown(f"#### Selected field history · {selection.field_id}")
                st.markdown(
                    _rotation_history_html(context.selected_history),
                    unsafe_allow_html=True,
                )
                st.caption(
                    "2019–2023 rows are CDL composition primary crops. "
                    "2024–2025 rows are label-only observations and are not CDL "
                    "composition; unsupported years remain blank."
                )
                summary_bits = []
                if context.rotation_sequence:
                    summary_bits.append(
                        "2019–2023 CDL sequence: "
                        + context.rotation_sequence.replace(" -> ", " → ")
                    )
                if context.rotation_patterns:
                    summary_bits.append(
                        "Patterns: "
                        + context.rotation_patterns.replace(" -> ", " → ")
                    )
                if context.crop_diversity is not None:
                    summary_bits.append(f"Crop diversity: {context.crop_diversity}")
                if context.corn_years is not None and context.soybean_years is not None:
                    summary_bits.append(
                        f"Corn years: {context.corn_years} · "
                        f"Soybean years: {context.soybean_years}"
                    )
                if summary_bits:
                    st.markdown(" · ".join(summary_bits) + ".")
        with detail_cols[1]:
            with st.container(border=True):
                st.plotly_chart(
                    build_crop_distribution_figure(context),
                    width="stretch",
                    config={"displaylogo": False},
                )
                st.caption(
                    "Bars compare the selected field's mean 2019–2023 CDL "
                    "composition with the area-weighted farm mean. Categories: "
                    "Corn, Soybeans, and Other (all remaining CDL classes); "
                    "reported pixel shares may sum slightly below 100% where "
                    "the CDL table omits minor classes or rounding."
                )

    if context.heuristic_next_crop:
        following = (
            f", then {context.heuristic_following_crop}"
            if context.heuristic_following_crop
            else ""
        )
        confidence = (
            f" (confidence: {context.heuristic_confidence})"
            if context.heuristic_confidence
            else ""
        )
        outlook = (
            f" {context.rotation_outlook}" if context.rotation_outlook else ""
        )
        st.info(
            "**Heuristic next-crop scenario only:** "
            f"{context.heuristic_next_crop}{following}{confidence}. "
            "This is a heuristic scenario derived from the recent rotation "
            "pattern, not an observed 2024 CDL label, not a forecast, and not "
            "a recommendation." + outlook
        )
    else:
        st.info(
            "**Heuristic next-crop scenario only:** no heuristic outlook is "
            "available for this field; no next crop is inferred."
        )

    st.markdown(
        "**Non-causal interpretation:** "
        + build_rotation_interpretation(context)
    )


def _quality_matrix_html(
    report: DataQualityReport,
    selection: DashboardSelection,
) -> str:
    def esc(value: object) -> str:
        return html.escape(str(value))

    header_cells = "".join(
        f"<th>{esc(DATASET_LABELS[key])}</th>" for key in DATASET_KEYS
    )
    rows_html: list[str] = []
    for _, row in report.matrix.iterrows():
        field_id = str(row["field_id"])
        selected_class = " selected-row" if field_id == selection.field_id else ""
        cells = [f"<td><strong>{esc(field_id)}</strong></td>"]
        for key in DATASET_KEYS:
            status = str(row[key])
            cells.append(
                f'<td><span class="quality-badge {esc(status)}">'
                f"{esc(STATUS_LABELS.get(status, status))}</span></td>"
            )
        rows_html.append(f'<tr class="{selected_class.strip()}">{"".join(cells)}</tr>')
    return (
        '<div class="quality-matrix-wrap">'
        '<table class="quality-matrix-table">'
        f"<thead><tr><th>Field</th>{header_cells}</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table>"
        "</div>"
    )


def _render_data_quality(
    report: DataQualityReport,
    selection: DashboardSelection,
) -> None:
    st.subheader("Data Quality")
    st.caption(
        "Verified field-by-dataset coverage for all 10 Iowa fields from runtime "
        "files, tables, metadata, and manifests. These statuses describe "
        "coverage, not accuracy or agronomic quality; missing data are never "
        "zero-filled or replaced with farm averages."
    )

    matrix = report.matrix
    total_fields = len(matrix)
    dataset_count = len(DATASET_KEYS)
    total_cells = total_fields * dataset_count
    available_cells = (
        int(sum(matrix[key].astype(str).eq("available").sum() for key in DATASET_KEYS))
        if total_fields
        else 0
    )
    partial_cells = (
        int(sum(matrix[key].astype(str).eq("partial").sum() for key in DATASET_KEYS))
        if total_fields
        else 0
    )
    unavailable_cells = (
        int(
            sum(
                matrix[key].astype(str).eq("unavailable").sum()
                for key in DATASET_KEYS
            )
        )
        if total_fields
        else 0
    )
    available_share = (
        f"{available_cells / total_cells * 100.0:.1f}%" if total_cells else "0.0%"
    )

    with st.container(key="phase5-quality-kpis-row"):
        cards = st.columns(4, gap="small")
        cards[0].metric(
            "Fields assessed",
            f"{total_fields}",
            help="All ten Iowa Demo Farm fields are assessed for each dataset.",
            border=True,
        )
        cards[1].metric(
            "Available cells",
            f"{available_cells} / {total_cells} ({available_share})",
            help="Dataset cells marked available. Coverage, not accuracy.",
            border=True,
        )
        cards[2].metric(
            "Partial cells",
            f"{partial_cells} / {total_cells}",
            help="Present with a documented coverage, sparsity, or screening caveat.",
            border=True,
        )
        cards[3].metric(
            "Unavailable cells",
            f"{unavailable_cells} / {total_cells}",
            help="Absent or not usable; no zero-fill or farm-average substitution.",
            border=True,
        )

    st.markdown("##### Verified executive summary")
    st.markdown(
        "\n".join(f"- {line}" for line in report.executive_summary)
    )

    st.markdown("##### Status definitions")
    definitions_html = "".join(
        '<div class="quality-definition">'
        f"<strong>{html.escape(label)}</strong>"
        f"{html.escape(meaning)}"
        "</div>"
        for _, label, meaning in STATUS_DEFINITIONS
    )
    st.markdown(
        f'<div class="quality-definitions">{definitions_html}</div>',
        unsafe_allow_html=True,
    )

    st.markdown("##### Field-by-dataset coverage matrix")
    st.caption(
        f"The highlighted row is the shared sidebar selection ({selection.field_id}). "
        "Statuses are verified against runtime tables, field metadata, and manifests; "
        "coverage, not accuracy."
    )
    st.markdown(
        _quality_matrix_html(report, selection),
        unsafe_allow_html=True,
    )

    st.markdown("##### Field-level dataset availability counts (coverage, not accuracy)")
    availability = report.availability
    availability_display = pd.DataFrame(
        {
            "Dataset": availability["dataset"],
            "Available (fields)": availability["available_count"],
            "Available %": availability["available_pct"].map(lambda value: f"{value:.1f}%"),
            "Partial (fields)": availability["partial_count"],
            "Partial %": availability["partial_pct"].map(lambda value: f"{value:.1f}%"),
            "Unavailable (fields)": availability["unavailable_count"],
            "Unavailable %": availability["unavailable_pct"].map(
                lambda value: f"{value:.1f}%"
            ),
        }
    )
    st.dataframe(availability_display, width="stretch", hide_index=True)
    st.caption(
        "Percentages are shares of all 10 fields. These are dataset coverage "
        "counts, not accuracy or quality scores; partial and unavailable fields "
        "are not filled with zero or farm averages."
    )

    st.markdown("##### ia-r3 NDVI acquisition counts and largest gaps by year")
    ndvi_table = report.ndvi_acquisitions
    if ndvi_table.empty:
        st.info(
            "No discrete ia-r3 NDVI acquisition records are available in this runtime."
        )
    else:
        ndvi_display = pd.DataFrame(
            {
                "Year": ndvi_table["year"],
                "Acquisitions": ndvi_table["acquisitions"],
                "Used in panel": ndvi_table["used_in_panel"],
                "Excluded by QC": ndvi_table["excluded_qc"],
                "Other not used": ndvi_table["other_not_used"],
                "Largest gap (days)": ndvi_table["max_gap_days"],
                "Gap window": [
                    f"{start} to {end}" if start and end else "—"
                    for start, end in zip(
                        ndvi_table["gap_start"], ndvi_table["gap_end"]
                    )
                ],
            }
        )
        st.dataframe(ndvi_display, width="stretch", hide_index=True)
        st.caption(
            "Acquisitions count every Assignment #3 Sentinel-2 NDVI observation row; "
            "Used in panel counts analysis-ready used_in_panel observations. Largest "
            "gaps are computed between consecutive used acquisitions. Sparse seasonal "
            "sampling cannot resolve daily canopy change; the 2021 gap is 55 days "
            "(April 01 to May 26)."
        )

    st.markdown("##### Source provenance")
    provenance_display = report.provenance.rename(
        columns={
            "dataset": "Dataset",
            "source": "Source",
            "scope_and_use": "Scope and use",
            "attribution_and_license": "Attribution / license",
            "runtime_evidence": "Runtime evidence",
        }
    )
    st.dataframe(provenance_display, width="stretch", hide_index=True)

    st.markdown("##### Known limitations")
    for limitation in report.limitations:
        st.markdown(f"- {limitation}")

    with st.expander(
        f"Status verification evidence ({len(report.evidence)} field-dataset checks)",
        expanded=False,
    ):
        evidence_display = report.evidence.rename(
            columns={
                "field_id": "Field",
                "dataset": "Dataset",
                "status": "Status",
                "evidence": "Runtime evidence",
            }
        )[["Field", "Dataset", "Status", "Runtime evidence"]]
        st.dataframe(evidence_display, width="stretch", hide_index=True)
        st.caption(
            "Each status is based on the presence of runtime files/tables and "
            "documented metadata or manifest coverage/warnings, never on "
            "zero-filling or farm-level substitution."
        )


def render_dashboard(config: AppConfig) -> None:
    """Render the Phase 5 dashboard with lazy active-view navigation."""

    runtime_root = config.runtime_root
    try:
        metadata = load_farm_metadata(runtime_root)
        boundaries = load_boundaries(runtime_root)
        coverage = build_coverage_registry(runtime_root)
    except (DataNotFoundError, DataSchemaError, OSError) as exc:
        st.error("The dashboard could not load the required runtime datasets.")
        st.exception(exc)
        st.stop()

    field_labels = _field_labels(boundaries, coverage)
    selection = render_sidebar_controls(
        list(boundaries["field_id"].astype(str)),
        field_labels,
    )

    st.markdown(_STYLES, unsafe_allow_html=True)

    county = (
        str(boundaries["county"].iloc[0])
        if not boundaries.empty and "county" in boundaries.columns
        else "Kossuth County"
    )
    display_name = str(metadata.get("display_name", FARM_DISPLAY_NAME))
    total_fields = len(boundaries) if not boundaries.empty else len(field_labels)

    st.title("Row Crop Intelligence Data Dashboard")
    st.markdown(
        f"**{display_name}** · {county} County, Iowa · "
        f"{total_fields}-field scope · {selection.year} growing season"
    )
    st.caption(
        "Phase 5 · Overview, Field Map, Season Story, Weather, Soil & "
        "Sustainability, Rotation & Crops, and Data Quality · shared sidebar "
        "selection · lazy active-view rendering · read-only cached runtime data"
    )

    if st.session_state.get(VIEW_STATE_KEY) not in DASHBOARD_VIEWS:
        st.session_state[VIEW_STATE_KEY] = DASHBOARD_VIEWS[0]
    active_view = st.radio(
        "Dashboard view",
        options=list(DASHBOARD_VIEWS),
        key=VIEW_STATE_KEY,
        horizontal=True,
        help=(
            "Switch views without losing the shared sidebar farm, field, or "
            "growing-season year selection."
        ),
    )
    if active_view not in DASHBOARD_VIEWS:
        active_view = DASHBOARD_VIEWS[0]
    st.caption(
        f"Active view: {active_view} · Sidebar selection {selection.field_id} · "
        f"{selection.year} growing season. Only the active view is rendered."
    )

    try:
        if active_view == "Overview":
            weather = load_weather(runtime_root)
            ndvi_yearly = load_ndvi_yearly_summary(runtime_root)
            soil = _optional_soil(config)
            terrain = load_terrain_summary(runtime_root)
            overview = build_farm_overview(boundaries, coverage, weather)
            detail = build_field_detail(
                boundaries,
                coverage,
                selection.field_id,
                soil=soil,
                terrain=terrain,
            )
            season_summary = build_selected_season_summary(
                weather,
                ndvi_yearly,
                selection.field_id,
                selection.year,
            )
            _render_overview(
                boundaries,
                coverage,
                overview,
                detail,
                season_summary,
                selection,
            )
        elif active_view == "Field Map":
            weather = load_weather(runtime_root)
            ndvi_yearly = load_ndvi_yearly_summary(runtime_root)
            soil = _optional_soil(config)
            terrain = load_terrain_summary(runtime_root)
            detail = build_field_detail(
                boundaries,
                coverage,
                selection.field_id,
                soil=soil,
                terrain=terrain,
            )
            season_summary = build_selected_season_summary(
                weather,
                ndvi_yearly,
                selection.field_id,
                selection.year,
            )
            _render_map_section(
                boundaries,
                coverage,
                detail,
                season_summary,
                selection,
            )
        elif active_view == "Season Story":
            weather = load_weather(runtime_root)
            ndvi_yearly = load_ndvi_yearly_summary(runtime_root)
            a3_daily_weather = load_a3_daily_weather(runtime_root)
            a3_observations = load_a3_ndvi_observations(runtime_root)
            a3_year_summary = load_a3_year_summary(runtime_root)
            a3_crop_history = load_a3_crop_history(runtime_root)
            _render_season_story(
                weather,
                a3_daily_weather,
                a3_observations,
                a3_year_summary,
                ndvi_yearly,
                a3_crop_history,
                selection,
            )
        elif active_view == "Weather":
            weather = load_weather(runtime_root)
            _render_weather_section(weather, selection)
        elif active_view == "Soil & Sustainability":
            soil = _optional_soil(config)
            _render_soil_sustainability(soil, boundaries, selection)
        elif active_view == "Rotation & Crops":
            cdl_history = load_cdl_history(runtime_root)
            crop_rotation = load_crop_rotation(runtime_root)
            a3_crop_history = load_a3_crop_history(runtime_root)
            _render_rotation_crops(
                cdl_history,
                crop_rotation,
                a3_crop_history,
                boundaries,
                selection,
            )
        elif active_view == "Data Quality":
            report = build_data_quality_report(runtime_root)
            _render_data_quality(report, selection)
    except (DataNotFoundError, DataSchemaError, OSError) as exc:
        st.error("The dashboard could not load the required runtime datasets.")
        st.exception(exc)
        st.stop()
    except (ValueError, KeyError) as exc:
        st.error("The dashboard could not resolve the selected field.")
        st.exception(exc)
        st.stop()

    st.divider()
    st.caption(
        "Phase 5 scope: Overview, Field Map, Season Story, Weather, Soil & "
        "Sustainability, Rotation & Crops, and Data Quality. Missing field "
        "measurements are labeled Not available and are never replaced with "
        "farm or grower averages. Data Quality statuses report coverage, not "
        "accuracy. Soil Resilience Indicator is an exploratory screening aid, "
        "not validated soil health or a sustainability certification; "
        "heuristic next-crop labels are scenarios only."
    )


# Backwards-compatible alias for the Phase 1 entrypoint name.
def render_landing_page(config: AppConfig) -> None:
    render_dashboard(config)
