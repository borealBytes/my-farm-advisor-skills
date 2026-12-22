"""Interactive Row Crop Intelligence Dashboard (Streamlit).

Run from the repository root with the runtime virtualenv:

    export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
    "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/streamlit" run \
        my-farm-advisor/row-crop-dashboard/app.py

Set ``DASHBOARD_DATA_VERSION=phase6`` to display the separately versioned
Phase 6 corrected Sentinel-2 outputs (``derived/integrated-v2`` and
``derived/analytics-v2``). The default remains the preserved Phase 3/4
outputs (``legacy``), which are never modified.

The app reads only validated runtime outputs and never writes to the runtime.
It is descriptive only: no yield estimates, fertilizer or management
recommendations, causal claims, agronomic risk classifications, or composite
soil-health scores.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

_SKILL_ROOT = Path(__file__).resolve().parent
_SRC = _SKILL_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from row_crop_dashboard.dashboard_charts import (  # noqa: E402
    PLOTLY_CONFIG,
    annual_crop_chart,
    crop_composition_chart,
    map_figure,
    ndvi_heatmap,
    ndvi_seasonal_chart,
    overview_field_size_chart,
    soil_drainage_chart,
    soil_property_bar,
    weather_event_chart,
    weather_gdd_chart,
    weather_historical_chart,
    weather_precip_chart,
    weather_temp_chart,
)
from row_crop_dashboard.dashboard_data import (  # noqa: E402
    ALL_FIELDS_LABEL,
    DATA_VERSION_ENV_VAR,
    DATA_VERSION_LEGACY,
    DATA_VERSION_PATHS,
    DATA_VERSION_PHASE6,
    DEFAULT_FARM_SLUG,
    DEFAULT_GROWER_SLUG,
    NDVI_SCALING_AUDIT,
    SENSOR_LABELS,
    DashboardData,
    annual_crop_series,
    build_map_metric,
    coverage_scope,
    crop_distribution,
    daily_weather_aggregate,
    data_quality_summary,
    event_days_scope,
    field_overview_scope,
    field_slugs,
    filter_by_field,
    filter_by_year,
    format_validation_timestamp,
    friendly_table,
    load_dashboard_data,
    map_metric_options,
    missing_notices_scope,
    ndvi_audit_for_data,
    ndvi_field_sensor_scope,
    ndvi_historical_scope,
    ndvi_observations_scope,
    ndvi_summary,
    ndvi_summary_scope,
    normalize_data_version,
    overview_metrics,
    pretty_column_name,
    rotation_summary,
    select_insights,
    soil_drainage_scope,
    soil_ssurgo_scope,
    soilgrids_scope,
    weather_metrics_scope,
    weather_summary,
    weather_yearly,
    year_values,
)

st.set_page_config(
    page_title="Row Crop Intelligence Dashboard",
    page_icon="🌱",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    :root {
        --green-900: #173d20;
        --green-700: #1d4a27;
        --green-600: #2f6b3a;
        --green-100: #eaf3e8;
        --ink: #1f2a22;
        --muted: #5d6b60;
        --line: #dbe7dc;
        --paper: #ffffff;
        --surface: #f7faf7;
    }
    html, body, [class*="css"] {
        font-family: Inter, "Segoe UI", Arial, sans-serif;
    }
    .block-container {
        padding-top: 1.2rem;
        padding-bottom: 3rem;
        max-width: 1500px;
    }
    h1, h2, h3 {
        color: var(--green-900);
        letter-spacing: -0.01em;
    }
    .hero {
        background: linear-gradient(120deg, #173d20 0%, #2f6b3a 62%, #5d9a67 100%);
        color: #ffffff;
        border-radius: 18px;
        padding: 1.35rem 1.6rem 1.25rem 1.6rem;
        margin-bottom: 0.9rem;
        box-shadow: 0 6px 18px rgba(23, 61, 32, 0.16);
    }
    .hero .eyebrow {
        font-size: 0.72rem;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        opacity: 0.82;
        font-weight: 650;
    }
    .hero h1 {
        color: #ffffff;
        font-size: 2rem;
        margin: 0.2rem 0 0.25rem 0;
        font-weight: 700;
    }
    .hero p {
        margin: 0;
        color: #e9f4e7;
        font-size: 0.98rem;
    }
    .badge-row {
        display: flex;
        flex-wrap: wrap;
        gap: 0.45rem;
        margin-top: 0.75rem;
    }
    .badge {
        background: rgba(255, 255, 255, 0.14);
        border: 1px solid rgba(255, 255, 255, 0.25);
        color: #ffffff;
        border-radius: 999px;
        padding: 0.18rem 0.65rem;
        font-size: 0.76rem;
        font-weight: 550;
    }
    .section-intro {
        color: var(--muted);
        font-size: 0.92rem;
        margin: -0.35rem 0 0.9rem 0;
    }
    [data-testid="stMetric"] {
        background: var(--surface);
        border: 1px solid var(--line);
        border-radius: 12px;
        padding: 0.85rem 0.95rem;
        box-shadow: 0 1px 2px rgba(23, 61, 32, 0.05);
    }
    [data-testid="stMetricLabel"] {
        color: var(--muted);
        font-size: 0.78rem;
        font-weight: 550;
    }
    [data-testid="stMetricValue"] {
        color: var(--green-700);
        font-size: 1.5rem;
        font-weight: 680;
    }
    [data-testid="stSidebar"] {
        background: #f5f8f4;
        border-right: 1px solid var(--line);
    }
    .sidebar-brand {
        padding: 0.25rem 0 0.65rem 0;
        border-bottom: 1px solid var(--line);
        margin-bottom: 0.75rem;
    }
    .sidebar-brand .mark {
        color: var(--green-600);
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.12em;
        text-transform: uppercase;
    }
    .sidebar-brand .name {
        color: var(--green-900);
        font-size: 1.02rem;
        font-weight: 680;
        margin-top: 0.1rem;
    }
    .audit-box {
        background: #fff8e8;
        border: 1px solid #e8d39c;
        border-left: 5px solid #c9952f;
        border-radius: 10px;
        padding: 0.85rem 1rem;
        margin: 0.25rem 0 1rem 0;
        color: #3d3219;
        font-size: 0.88rem;
        line-height: 1.45;
    }
    .note-box {
        background: var(--green-100);
        border: 1px solid #cfe1cf;
        border-left: 5px solid var(--green-600);
        border-radius: 10px;
        padding: 0.8rem 1rem;
        margin: 0.2rem 0 1rem 0;
        color: #23432b;
        font-size: 0.88rem;
        line-height: 1.45;
    }
    .insight-card {
        background: var(--paper);
        border: 1px solid var(--line);
        border-radius: 11px;
        padding: 0.75rem 0.9rem;
        margin-bottom: 0.6rem;
    }
    .insight-card .title {
        color: var(--green-700);
        font-weight: 650;
        font-size: 0.88rem;
        margin-bottom: 0.18rem;
    }
    .insight-card .body {
        color: var(--ink);
        font-size: 0.83rem;
        line-height: 1.42;
    }
    .detail-card {
        background: var(--surface);
        border: 1px solid var(--line);
        border-radius: 12px;
        padding: 0.9rem 1rem;
    }
    .detail-card .field-name {
        color: var(--green-700);
        font-size: 1.15rem;
        font-weight: 700;
    }
    .detail-card .muted {
        color: var(--muted);
        font-size: 0.82rem;
    }
    .footer-note {
        color: var(--muted);
        font-size: 0.78rem;
        border-top: 1px solid var(--line);
        margin-top: 1.5rem;
        padding-top: 0.8rem;
        line-height: 1.5;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 0.35rem;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 9px 9px 0 0;
        padding: 0.55rem 0.9rem;
        font-weight: 600;
        color: var(--muted);
    }
    .stTabs [aria-selected="true"] {
        background: var(--green-100);
        color: var(--green-700);
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def fmt(value: Any, digits: int = 1, suffix: str = "", missing: str = "Missing") -> str:
    if value is None:
        return missing
    try:
        if pd.isna(value):
            return missing
    except (TypeError, ValueError):
        pass
    return f"{float(value):,.{digits}f}{suffix}"


def fmt_int(value: Any, missing: str = "Missing") -> str:
    if value is None:
        return missing
    try:
        if pd.isna(value):
            return missing
    except (TypeError, ValueError):
        pass
    return f"{int(round(float(value))):,}"


def scope_label(
    field_filter: str | None,
    year_filter: int | None,
    field_count: int = 10,
    years: tuple[int, int] = (2021, 2025),
) -> str:
    field_text = field_filter or f"All {field_count} fields"
    year_text = str(year_filter) if year_filter is not None else f"{years[0]}-{years[1]}"
    return f"{field_text} · {year_text}"


def render_insights(data: DashboardData, field_filter: str | None, categories: set[str]) -> None:
    frame = select_insights(data, field_filter)
    if frame.empty:
        return
    frame = frame[frame["category"].astype(str).isin(categories)]
    if frame.empty:
        return
    for row in frame.itertuples(index=False):
        st.markdown(
            "<div class='insight-card'>"
            f"<div class='title'>{row.title}</div>"
            f"<div class='body'>{row.text}</div>"
            "</div>",
            unsafe_allow_html=True,
        )


def discover_scopes(data_root: str, data_version: str = DATA_VERSION_LEGACY) -> list[tuple[str, str]]:
    """Discover growers/farms with validated outputs for the selected data version."""
    runtime = Path(data_root).expanduser().resolve(strict=False) / "data-pipeline"
    growers_root = runtime / "growers"
    integrated_subdir, analytics_subdir = DATA_VERSION_PATHS[data_version]
    scopes: list[tuple[str, str]] = []
    if growers_root.is_dir():
        for grower_dir in sorted(p for p in growers_root.iterdir() if p.is_dir()):
            farms_root = grower_dir / "farms"
            if not farms_root.is_dir():
                continue
            for farm_dir in sorted(p for p in farms_root.iterdir() if p.is_dir()):
                analytics = farm_dir / analytics_subdir / "farm_summary.json"
                integrated = farm_dir / integrated_subdir / "field_master.geojson"
                if analytics.is_file() and integrated.is_file():
                    scopes.append((grower_dir.name, farm_dir.name))
    if (DEFAULT_GROWER_SLUG, DEFAULT_FARM_SLUG) not in scopes:
        scopes.insert(0, (DEFAULT_GROWER_SLUG, DEFAULT_FARM_SLUG))
    return scopes


def selected_scope_label(data: DashboardData) -> str:
    return f"{data.farm_summary.get('farm', {}).get('farm_display_name', 'Story East Farm')}"


def metric_row(cards: list[tuple[str, str, str | None]]) -> None:
    columns = st.columns(len(cards))
    for column, (label, value, help_text) in zip(columns, cards):
        with column:
            st.metric(label, value, help=help_text)


def field_detail_rows(
    data: DashboardData,
    field_slug: str,
    year: int | None,
) -> dict[str, Any]:
    overview = data.field_overview[data.field_overview["field_slug"].astype(str) == field_slug]
    if overview.empty:
        return {}
    row = overview.iloc[0]
    selected_year = year if year is not None else max(year_values(data))
    crop_row = data.field_year_crop_rotation[
        (data.field_year_crop_rotation["field_slug"].astype(str) == field_slug)
        & (pd.to_numeric(data.field_year_crop_rotation["year"], errors="coerce") == selected_year)
    ]
    crop = str(crop_row["crop_name"].iloc[0]) if not crop_row.empty else "Unavailable"
    result: dict[str, Any] = {
        "field_slug": field_slug,
        "area_acres": float(row["geometry_area_acres"]),
        "area_ha": float(row["geometry_area_ha"]),
        "size_rank": int(row["size_rank_largest"]),
        "crop_sequence": str(row["crop_sequence"]),
        "crop_year": crop,
        "crop_year_value": selected_year,
        "dominant_pct": float(row["mean_crop_dominant_pct"]),
        "crop_changes": int(row["crop_changes_count"]),
        "longest_run": int(row["longest_same_crop_run"]),
    }
    for sensor in ("sentinel", "landsat"):
        summary = ndvi_summary(data, sensor, field_slug, year)
        result[f"{sensor}_peak"] = summary.get("mean_peak_ndvi")
        result[f"{sensor}_peak_date"] = summary.get("mean_peak_date")
        result[f"{sensor}_trend"] = summary.get("mean_trend_per_30d")
        result[f"{sensor}_missing"] = summary.get("missing_fields", [])
    ssurgo = data.soil_ssurgo_field_property_summary[
        data.soil_ssurgo_field_property_summary["field_slug"].astype(str) == field_slug
    ]
    for prop, key in [
        ("ph_1to1_water", "ph"),
        ("organic_matter", "om"),
        ("available_water_capacity_ratio", "awc"),
        ("clay", "clay"),
    ]:
        match = ssurgo[ssurgo["property"].astype(str) == prop]
        result[f"ssurgo_{key}"] = (
            float(match["weighted_mean"].iloc[0]) if not match.empty else None
        )
        result[f"ssurgo_{key}_unit"] = (
            str(match["unit"].iloc[0]) if not match.empty else ""
        )
    soilgrids = data.soilgrids_0_30cm_summary[
        data.soilgrids_0_30cm_summary["field_slug"].astype(str) == field_slug
    ]
    for prop, key in [("clay", "clay"), ("ph_h2o_1to2_5", "ph"), ("soil_organic_carbon", "soc")]:
        match = soilgrids[soilgrids["property"].astype(str) == prop]
        result[f"soilgrids_{key}"] = (
            float(match["weighted_mean_0_30cm"].iloc[0]) if not match.empty else None
        )
        result[f"soilgrids_{key}_unit"] = (
            str(match["unit"].iloc[0]) if not match.empty else ""
        )
    return result


# ---------------------------------------------------------------------------
# Load and filters
# ---------------------------------------------------------------------------

data_root = os.environ.get("DATA_PIPELINE_DATA_ROOT")
if not data_root:
    st.error(
        "DATA_PIPELINE_DATA_ROOT is not set. Set it to the absolute runtime root "
        "before starting the dashboard."
    )
    st.stop()

try:
    data_version = normalize_data_version(os.environ.get(DATA_VERSION_ENV_VAR))
except Exception as exc:  # pragma: no cover - UI error path
    st.error(f"Could not determine dashboard data version: {exc}")
    st.stop()
is_phase6 = data_version == DATA_VERSION_PHASE6

scopes = discover_scopes(data_root, data_version)
grower_options = sorted({grower for grower, _ in scopes})
default_grower = DEFAULT_GROWER_SLUG if DEFAULT_GROWER_SLUG in grower_options else grower_options[0]

with st.sidebar:
    st.markdown(
        "<div class='sidebar-brand'>"
        "<div class='mark'>Row Crop Intelligence</div>"
        "<div class='name'>Farm Analytics</div>"
        "</div>",
        unsafe_allow_html=True,
    )
    st.markdown("##### Filters")
    grower_filter = st.selectbox("Grower", options=grower_options, index=grower_options.index(default_grower))
    farm_options = sorted({farm for grower, farm in scopes if grower == grower_filter})
    default_farm = DEFAULT_FARM_SLUG if DEFAULT_FARM_SLUG in farm_options else farm_options[0]
    farm_filter = st.selectbox(
        "Farm",
        options=farm_options,
        index=farm_options.index(default_farm),
        format_func=lambda slug: "Story East Farm" if slug == DEFAULT_FARM_SLUG else slug,
    )

try:
    data = load_dashboard_data(
        data_root, grower_filter, farm_filter, data_version=data_version
    )
except Exception as exc:  # pragma: no cover - UI error path
    st.error(f"Could not load validated outputs ({data_version}): {exc}")
    st.stop()
audit = ndvi_audit_for_data(data)
version_label = "Phase 6 corrected Sentinel-2 (v2)" if is_phase6 else "Preserved Phase 3/4 (legacy)"

all_fields = field_slugs(data)
all_years = year_values(data)
overview_all = data.field_overview.set_index("field_slug")
field_format = {
    slug: f"{slug} ({float(overview_all.loc[slug, 'geometry_area_acres']):,.0f} ac)"
    if slug in overview_all.index
    else slug
    for slug in all_fields
}

with st.sidebar:
    field_filter = st.selectbox(
        "Field",
        options=[None] + all_fields,
        index=0,
        format_func=lambda value: ALL_FIELDS_LABEL if value is None else field_format.get(value, value),
    )
    year_filter = st.selectbox(
        "Year",
        options=[None] + all_years,
        index=0,
        format_func=lambda value: (
            f"All years ({all_years[0]}-{all_years[-1]})"
            if value is None
            else str(value)
        ),
    )
    st.markdown("---")
    st.caption(f"Active scope: {selected_scope_label(data)}")
    st.caption(f"Data version: {version_label}")
    st.caption(
        "Filters apply to overview, weather, NDVI, soil, and coverage views. "
        f"The field map always shows all {len(all_fields)} boundaries for spatial context."
    )
    if is_phase6:
        st.caption(
            "Data source: validated Phase 6 corrected Sentinel-2 outputs and unchanged "
            "Landsat outputs (separate sensors). Descriptive analytics only."
        )
    else:
        st.caption(
            "Data source: validated Phase 3 integrated tables and Phase 4 analytical "
            "outputs. Descriptive analytics only."
        )

farm_display = selected_scope_label(data)
total_acres = float(data.field_overview["geometry_area_acres"].sum())
county_name = (
    str(data.field_overview["county_name"].dropna().iloc[0])
    if "county_name" in data.field_overview.columns
    and data.field_overview["county_name"].notna().any()
    else "Story County"
)
state_name = (
    str(data.field_overview["state"].dropna().iloc[0])
    if "state" in data.field_overview.columns and data.field_overview["state"].notna().any()
    else "Iowa"
)
state_display = {"IA": "Iowa"}.get(state_name, state_name)
eyebrow = (
    "ELVTR Final Project · Phase 6 · Corrected Sentinel-2"
    if is_phase6
    else "ELVTR Final Project · Phase 5"
)
source_badge = (
    "Versioned corrected outputs (v2)"
    if is_phase6
    else "Validated Phase 3/4 outputs"
)
st.markdown(
    f"""
    <div class="hero">
        <div class="eyebrow">{eyebrow}</div>
        <h1>Row Crop Intelligence Dashboard</h1>
        <p>{farm_display} · {county_name}, {state_display} · {all_years[0]}-{all_years[-1]} · {len(all_fields)} fields · {total_acres:,.1f} acres</p>
        <div class="badge-row">
            <span class="badge">Grower: {grower_filter}</span>
            <span class="badge">Farm: {farm_filter}</span>
            <span class="badge">View: {scope_label(field_filter, year_filter, len(all_fields), (all_years[0], all_years[-1]))}</span>
            <span class="badge">{source_badge}</span>
            <span class="badge">Sensors separate</span>
            <span class="badge">Static soil</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

tab_overview, tab_map, tab_weather, tab_ndvi, tab_soil, tab_coverage = st.tabs(
    [
        "Farm Overview",
        "Field Map",
        "Weather & Climate",
        "NDVI & Vegetation",
        "Soil Intelligence",
        "Coverage & Provenance",
    ]
)

# ---------------------------------------------------------------------------
# 1. Farm Overview
# ---------------------------------------------------------------------------

with tab_overview:
    st.subheader("Farm overview")
    st.markdown(
        "<div class='section-intro'>Farm size, field sizes, crop mix, and crop rotation "
        "for the selected scope. Values are simple descriptive summaries from the "
        "validated data.</div>",
        unsafe_allow_html=True,
    )
    metrics = overview_metrics(data, field_filter)
    metric_row(
        [
            ("Total acreage", fmt(metrics["total_area_acres"], 1, " ac"), "Geometry area from validated field boundaries."),
            ("Fields in scope", fmt_int(metrics["field_count"]), "Selected field filter or all 10 fields."),
            ("Field-years", fmt_int(metrics["field_year_count"]), "Field x year records in scope."),
            ("Median field size", fmt(metrics["median_field_area_acres"], 1, " ac"), "Median geometry acres in scope."),
        ]
    )
    st.caption(
        f"Field sizes range from {metrics['min_field_area_acres']:,.1f} acres "
        f"({metrics['smallest_field_slug']}) to {metrics['max_field_area_acres']:,.1f} acres "
        f"({metrics['largest_field_slug']}). Total area: {metrics['total_area_ha']:,.1f} hectares."
    )

    overview_scope = field_overview_scope(data, field_filter)
    dist = crop_distribution(data, field_filter, year_filter)
    annual = annual_crop_series(data, field_filter)
    rotation = rotation_summary(data, field_filter)

    left, right = st.columns([1.25, 1.0], gap="large")
    with left:
        st.plotly_chart(
            overview_field_size_chart(overview_scope, field_filter),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="overview_size_chart",
        )
    with right:
        st.plotly_chart(
            crop_composition_chart(
                dist,
                title=(
                    f"Crop distribution — {year_filter}"
                    if year_filter is not None
                    else "Crop distribution — 2021-2025 field-years"
                ),
            ),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="overview_crop_chart",
        )
        rotation_label = "Selected-year crop" if year_filter is not None else "All-years crop distribution"
        if not dist.empty:
            crop_parts = [
                f"{row.crop_name} — {int(row.field_year_count)} field-year(s), "
                f"{float(row.area_share_pct):.1f}% of acres"
                for row in dist.itertuples(index=False)
            ]
            crop_summary = "; ".join(crop_parts)
        else:
            crop_summary = "no crop records"
        st.caption(
            f"{rotation_label}: {crop_summary}. Shares use field-year records and summed "
            "field-year area; CDL unclassified remainder is explicit."
        )

    st.plotly_chart(
        annual_crop_chart(annual, year_filter),
        width="stretch",
        config=PLOTLY_CONFIG,
        key="overview_annual_crop_chart",
    )
    st.caption(
        "Stacked bars show each year's share of field acres by crop; the selected year "
        "is outlined in dark ink. Historical composition always shows all five years "
        "for context."
    )

    col_a, col_b, col_c, col_d = st.columns(4)
    col_a.metric("Consecutive-year transitions", fmt_int(rotation["transitions"]))
    col_b.metric("Crop changed", fmt(rotation["change_pct"], 1, "%"))
    col_c.metric("Same-crop transitions", fmt_int(rotation["same"]))
    col_d.metric("Longest same-crop run", fmt_int(rotation["longest_same_crop_run"]), help="Years")
    st.caption(
        "Rotation metrics cover consecutive field-years across the full 2021-2025 history "
        "and are not changed by the year filter."
    )

    with st.expander("Field rotation history", expanded=False):
        history = filter_by_field(data.field_crop_rotation_history, field_filter)
        display_columns = [
            "field_slug",
            "geometry_area_acres",
            *[f"crop_{year}" for year in all_years],
            "crop_sequence",
            "crop_changes_count",
            "same_crop_transitions",
            "longest_same_crop_run",
            "coverage_gap_field_years",
        ]
        display = friendly_table(history, display_columns)
        if "Acres" in display.columns:
            display["Acres"] = display["Acres"].round(1)
        st.dataframe(display, width="stretch", hide_index=True)

    st.markdown("#### Descriptive insights")
    render_insights(
        data,
        field_filter,
        {"farm_overview", "crop_composition", "crop_rotation", "field_summary"},
    )

# ---------------------------------------------------------------------------
# 2. Interactive Field Map
# ---------------------------------------------------------------------------

with tab_map:
    st.subheader("Interactive field map")
    st.markdown(
        "<div class='section-intro'>Validated field boundaries (EPSG:4326 GeoJSON) colored by "
        "crop, field size, available NDVI, or static soil properties. Hover for details; "
        "select a field in the control or click a polygon to inspect it.</div>",
        unsafe_allow_html=True,
    )
    metric_labels = {
        "crop": "Crop (selected/latest year)",
        "size": "Field size (acres)",
        "ndvi_sentinel": "NDVI peak - Sentinel-2",
        "ndvi_landsat": "NDVI peak - Landsat",
        "ssurgo_ph": "SSURGO pH (1:1 water)",
        "ssurgo_om": "SSURGO organic matter (%)",
        "ssurgo_awc": "SSURGO available water capacity (cm/cm)",
        "ssurgo_clay": "SSURGO clay (%)",
        "soilgrids_clay": "SoilGrids 0-30 cm clay (%)",
        "soilgrids_ph": "SoilGrids 0-30 cm pH (H2O)",
        "soilgrids_soc": "SoilGrids 0-30 cm SOC (hg/m3)",
    }
    controls_a, controls_b = st.columns([1.2, 1.0])
    with controls_a:
        metric_key = st.selectbox(
            "Map color",
            options=map_metric_options(),
            format_func=lambda key: metric_labels.get(key, key),
            index=0,
            key="map_metric",
        )
    with controls_b:
        focus_options = [ALL_FIELDS_LABEL] + all_fields
        default_focus_index = 0
        if field_filter is not None and field_filter in all_fields:
            default_focus_index = all_fields.index(field_filter) + 1
        focus_selection = st.selectbox(
            "Focus field on map",
            options=focus_options,
            index=default_focus_index,
            key=f"map_focus_{field_filter or 'all'}",
        )
    map_metric = build_map_metric(data, metric_key, field_filter, year_filter)
    st.caption(f"{map_metric.period_note}. Units: {map_metric.unit or 'categorical crop classes'}.")
    if map_metric.caveat:
        box_class = "audit-box" if "Scaling audit" in map_metric.caveat else "note-box"
        st.markdown(f"<div class='{box_class}'>{map_metric.caveat}</div>", unsafe_allow_html=True)
    if map_metric.missing_fields:
        st.warning(
            "Missing data for this map layer: " + ", ".join(map_metric.missing_fields)
        )

    map_overview = field_overview_scope(data, None)
    figure = map_figure(
        data.field_master_geojson,
        map_metric,
        map_overview,
        selected_field=None
        if focus_selection == ALL_FIELDS_LABEL
        else focus_selection,
    )
    event = st.plotly_chart(
        figure,
        width="stretch",
        key="field_map_chart",
        on_select="rerun",
        selection_mode="points",
        config=PLOTLY_CONFIG,
    )
    clicked_field: str | None = None
    try:
        points = event.selection.points  # type: ignore[union-attr]
        if points:
            point = points[0]
            candidate = point.get("location") or (point.get("customdata") or [None])[0]
            if candidate in all_fields:
                clicked_field = str(candidate)
    except Exception:
        clicked_field = None

    detail_field: str | None = clicked_field
    if detail_field is None and focus_selection != ALL_FIELDS_LABEL:
        detail_field = focus_selection

    if detail_field is not None:
        details = field_detail_rows(data, detail_field, year_filter)
        st.markdown(
            f"<div class='detail-card'><div class='field-name'>{detail_field}</div>"
            f"<div class='muted'>{details.get('area_acres', 0):,.1f} acres "
            f"({details.get('area_ha', 0):,.1f} ha) · size rank {details.get('size_rank', '—')} · "
            f"crop sequence {details.get('crop_sequence', '—')}</div></div>",
            unsafe_allow_html=True,
        )
        detail_cols = st.columns(4)
        detail_cols[0].metric(
            f"Crop {details.get('crop_year_value')}",
            str(details.get("crop_year", "Unavailable")),
            help="Authoritative CDL dominant crop.",
        )
        detail_cols[1].metric(
            "Crop changes (2021-2025)",
            fmt_int(details.get("crop_changes")),
            help=f"Longest same-crop run: {details.get('longest_run')} years",
        )
        detail_cols[2].metric(
            "Mean crop dominance",
            fmt(details.get("dominant_pct"), 1, "%"),
            help="Mean dominant CDL crop share across field-years; remainder is explicit unclassified.",
        )
        detail_cols[3].metric(
            "Selected map value",
            map_metric.display.get(detail_field, "Missing"),
            help=map_metric.label,
        )
        ndvi_a, ndvi_b, soil_a, soil_b = st.columns(4)
        for sensor, column in [("sentinel", ndvi_a), ("landsat", ndvi_b)]:
            peak = details.get(f"{sensor}_peak")
            peak_date = details.get(f"{sensor}_peak_date")
            if year_filter is None:
                label = f"{SENSOR_LABELS[sensor]} mean peak NDVI (5-yr)"
                help_text = (
                    "5-year mean of observed field-year peak NDVI. "
                    "Select a year for a single observed peak date."
                )
            else:
                label = f"{SENSOR_LABELS[sensor]} peak NDVI ({year_filter})"
                help_text = f"Observed peak date: {peak_date or 'Missing'}"
            if peak is None:
                column.metric(label, "Missing", help="No eligible in-season observation for the selected scope.")
            else:
                column.metric(label, fmt(peak, 3), help=help_text)
        soil_a.metric(
            "SSURGO pH (1:1)",
            fmt(details.get("ssurgo_ph"), 2),
            help="Static SSURGO weighted topsoil mean (<30 cm top depth).",
        )
        soil_b.metric(
            "SSURGO AWC (cm/cm)",
            fmt(details.get("ssurgo_awc"), 3),
            help="Static SSURGO weighted topsoil mean; SoilGrids AWC is unavailable.",
        )
        if details.get("landsat_missing"):
            st.caption(
                "Landsat is missing for the selected field/year: no eligible in-season observation."
            )
        if details.get("sentinel_peak") is not None or details.get("landsat_peak") is not None:
            if is_phase6:
                st.caption(
                    "Sentinel-2 view (Phase 6 corrected): NDVI was recomputed from the "
                    "original raw red/NIR/SCL bands with the metadata-verified "
                    "BOA_ADD_OFFSET (-1000 DN) applied once to baseline 04.00+ scenes. "
                    "Landsat is unchanged and kept separate. ia-r8 2024 remains "
                    "unusually low after correction; observations are retained as-is."
                )
            else:
                st.caption(
                    "NDVI audit: Sentinel-2 post-2022 values in preserved Phase 3/4 outputs are "
                    "biased low because BOA_ADD_OFFSET (-1000 DN) was not applied; Landsat "
                    "scaling, QA masking, valid-pixel fraction, and seasonal filtering were "
                    "verified correct. See the NDVI & Vegetation tab for the full scaling audit "
                    "before comparing sensor magnitudes."
                )
    else:
        st.caption("Select a field above or click a polygon to inspect field details.")

    with st.expander("Map layer data table", expanded=False):
        table_rows = []
        for slug in all_fields:
            row = overview_all.loc[slug] if slug in overview_all.index else None
            table_rows.append(
                {
                    "field_slug": slug,
                    "geometry_area_acres": round(float(row["geometry_area_acres"]), 1) if row is not None else None,
                    "crop_sequence": str(row["crop_sequence"]) if row is not None else "",
                    "map_value": map_metric.display.get(slug, "Missing"),
                    "missing_indicator": "Missing" if slug in map_metric.missing_fields else "Present",
                }
            )
        st.dataframe(
            friendly_table(
                pd.DataFrame(table_rows),
                [
                    "field_slug",
                    "geometry_area_acres",
                    "crop_sequence",
                    "map_value",
                    "missing_indicator",
                ],
                labels={
                    "field_slug": "Field",
                    "geometry_area_acres": "Acres",
                    "crop_sequence": "Crop history",
                    "map_value": "Map value",
                    "missing_indicator": "Data status",
                },
            ),
            width="stretch",
            hide_index=True,
        )
        if map_metric.missing_fields:
            st.caption("Missing fields: " + ", ".join(map_metric.missing_fields))

# ---------------------------------------------------------------------------
# 3. Weather and Climate
# ---------------------------------------------------------------------------

with tab_weather:
    st.subheader("Weather and climate")
    st.markdown(
        "<div class='note-box'><b>Weather source:</b> NASA POWER grid-cell data, not "
        "field-measured weather observations. Growing-season metrics cover April 1 to "
        "September 30; GDD uses base 10°C and a 30°C mean-temperature cap. Weather values "
        "vary little across fields because they come from a grid cell.</div>",
        unsafe_allow_html=True,
    )
    w_summary = weather_summary(data, field_filter, year_filter)
    if not w_summary:
        st.info("No weather records match the selected filter.")
    else:
        metric_row(
            [
                ("Seasonal precipitation", fmt(w_summary.get("precip_total_mm"), 1, " mm"), "Apr 1-Sep 30 mean across selected fields."),
                ("Growing-season mean temp", fmt(w_summary.get("mean_temp_c"), 1, " °C"), "Mean of daily T2M over Apr 1-Sep 30."),
                ("Cumulative GDD", fmt(w_summary.get("gdd_total_c_day"), 0, " °C-day"), "Base 10°C, cap 30°C."),
                ("Heavy precipitation days", fmt(w_summary.get("heavy_precip_days"), 1), "Days >=25 mm/day in season."),
            ]
        )
        metric_row(
            [
                ("Hot days (>=30°C)", fmt(w_summary.get("hot_days_ge_30c"), 1), "Includes extreme-heat days."),
                ("Extreme heat days (>=35°C)", fmt(w_summary.get("extreme_heat_days_ge_35c"), 1), "Tmax >=35°C."),
                ("Frost days (<=0°C)", fmt(w_summary.get("frost_days_le_0c"), 1), "Tmin <=0°C in season."),
                ("Field-year records", fmt_int(w_summary.get("field_year_rows")), f"{w_summary.get('field_count', 0)} field(s) in scope."),
            ]
        )
        weighted = w_summary.get("acreage_weighted")
        if weighted:
            st.caption(
                "Field-count means shown above. Acreage-weighted means: "
                f"precipitation {weighted['precip_total_mm']:,.1f} mm, "
                f"mean temperature {weighted['mean_temp_c']:.1f} °C, "
                f"GDD {weighted['gdd_total_c_day']:,.0f} °C-day. "
                "Both averaging definitions are reported separately in the tables."
            )

    daily = daily_weather_aggregate(data, field_filter, year_filter)
    yearly = weather_yearly(data, field_filter)
    precip_col, temp_col = st.columns(2, gap="large")
    with precip_col:
        st.plotly_chart(
            weather_precip_chart(daily, year_filter),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="weather_precip_chart",
        )
    with temp_col:
        st.plotly_chart(
            weather_temp_chart(daily, year_filter),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="weather_temp_chart",
        )
    st.caption(
        "Daily precipitation and temperature charts show the full calendar year(s) from "
        "NASA POWER grid-cell data; the summary cards and historical comparisons use the "
        "approved April 1-September 30 growing-season window. GDD is base 10°C with a "
        "30°C mean-temperature cap and is blank outside the growing season."
    )
    gdd_col, hist_col = st.columns([1.15, 1.0], gap="large")
    with gdd_col:
        st.plotly_chart(
            weather_gdd_chart(daily, year_filter),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="weather_gdd_chart",
        )
    with hist_col:
        st.plotly_chart(
            weather_historical_chart(
                yearly,
                "precip_total_mm",
                "Seasonal precipitation",
                "mm",
                year_filter,
            ),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="weather_hist_precip_chart",
        )
    event_col, gdd_hist_col = st.columns([1.3, 1.0], gap="large")
    with event_col:
        st.plotly_chart(
            weather_event_chart(yearly, year_filter),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="weather_event_chart",
        )
    with gdd_hist_col:
        st.plotly_chart(
            weather_historical_chart(
                yearly,
                "gdd_total_c_day",
                "Cumulative GDD",
                "°C-day",
                year_filter,
            ),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="weather_hist_gdd_chart",
        )
        st.caption(
            "Each year has its own color. The selected year is highlighted with a gold "
            "fill and dark outline. Historical comparisons use field-count mean values "
            "across the selected fields. Extreme-event panels show growing-season "
            "threshold days (heavy precipitation >=25 mm, hot >=30°C, extreme heat "
            ">=35°C, frost <=0°C) as field-count means across selected fields."
        )

    with st.expander("Extreme weather event days and field-year comparisons", expanded=False):
        events = event_days_scope(data, field_filter, year_filter)
        if events.empty:
            st.info("No growing-season threshold event days match the selected filter.")
        else:
            summary = (
                events.groupby(["year", "event_type"], as_index=False)
                .agg(event_days=("date", "nunique"), field_events=("field_slug", "size"))
                .pivot(index="year", columns="event_type", values="event_days")
                .fillna(0)
                .reset_index()
            )
            st.markdown("**Event days by year**")
            st.dataframe(friendly_table(summary), width="stretch", hide_index=True)
            st.markdown("**Event day records (selected scope)**")
            display_cols = [
                "field_slug",
                "year",
                "date",
                "event_type",
                "threshold_value",
                "threshold_operator",
                "unit",
                "observed_value",
                "definition_note",
            ]
            st.dataframe(
                friendly_table(events, display_cols),
                width="stretch",
                hide_index=True,
                height=300,
            )
        comparisons = filter_by_field(data.weather_historical_comparisons, field_filter)
        comparisons = filter_by_year(comparisons, year_filter)
        if not comparisons.empty:
            st.markdown("**Field-year historical comparisons**")
            cols = [
                "field_slug",
                "year",
                "metric_label",
                "unit",
                "field_value",
                "field_5yr_mean",
                "departure_from_field_5yr_mean",
                "rank_in_field_5yr_1_highest",
                "farm_year_field_count_mean",
                "departure_from_farm_year_field_count_mean",
            ]
            st.dataframe(
                friendly_table(comparisons, cols),
                width="stretch",
                hide_index=True,
                height=300,
            )

    st.markdown("#### Descriptive weather insight")
    render_insights(data, field_filter, {"weather"})

# ---------------------------------------------------------------------------
# 4. NDVI and Vegetation Monitoring
# ---------------------------------------------------------------------------

with tab_ndvi:
    st.subheader("NDVI and vegetation monitoring")
    if is_phase6:
        st.markdown(
            "<div class='note-box'><b>NDVI scaling audit and Phase 6 Sentinel-2 correction "
            "(documented before displaying Landsat):</b> "
            f"{audit['summary']}<br><br>"
            "<b>Verified checks:</b> all 62 source scenes were checked against source "
            "metadata before correction. Baseline 04.00+ scenes declare "
            "BOA_ADD_OFFSET -1000 DN for red/NIR (52 scenes); pre-04.00 scenes declare "
            "no offset and are unchanged (10 scenes). Raw rasters are checked for "
            "scale/offset tags so the offset is applied once. SCL clouds (classes 3, 8, "
            "9, 10, 11), valid-pixel fraction >= 0.80, and Apr 1-Sep 30 seasonal "
            "filtering are unchanged. Landsat Collection 2 scaling (0.0000275, -0.2) "
            "and QA masking are unchanged and verified. No original output was modified; "
            "corrected values live only in derived/integrated-v2 and "
            "derived/analytics-v2. Sentinel-2 and Landsat remain strictly separate.</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            "<div class='audit-box'><b>NDVI scaling audit (documented before displaying Landsat):</b> "
            f"{NDVI_SCALING_AUDIT['summary']}<br><br>"
            "<b>Verified checks:</b> scaling, cloud/QA masking, valid-pixel fractions, and "
            "Apr 1-Sep 30 seasonal filtering were checked against raw Sentinel-2 and Landsat "
            "rasters. Landsat Collection 2 scaling (0.0000275, -0.2) and QA masking are correct. "
            "Sentinel-2 2021 scenes (pre-baseline 04.00) align with Landsat on the same dates; "
            "2022-2025 Sentinel-2 values are biased low in the preserved Phase 3/4 outputs. "
            "No validated runtime output was modified. Sentinel-2 and Landsat remain strictly "
            "separate; do not interpret the raw sensor magnitude difference as vegetation "
            "difference.</div>",
            unsafe_allow_html=True,
        )
    sensor_label = st.radio(
        "Sensor view (kept separate)",
        options=["Sentinel-2", "Landsat"],
        horizontal=True,
        key="ndvi_sensor_view",
    )
    sensor = "sentinel" if sensor_label == "Sentinel-2" else "landsat"
    if sensor == "sentinel":
        if is_phase6:
            st.markdown(
                "<div class='note-box'><b>Sentinel-2 view (Phase 6 corrected):</b> Values "
                "come from the separately versioned corrected outputs, recomputed from "
                "original raw red/NIR/SCL rasters with the metadata-verified -1000 DN "
                "BOA_ADD_OFFSET applied once to baseline 04.00+ scenes. The 5-year peak "
                "mean is 0.8751 (0.6733 in the preserved Phase 3/4 outputs); unchanged "
                "Landsat is 0.9019. ia-r8 2024 remains unusually low after correction "
                "(observed peak 0.230 versus 0.851-0.913 for other 2024 fields); its "
                "observations are retained and no values are removed or interpolated.</div>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                "<div class='audit-box'><b>Sentinel-2 view caveat:</b> Preserved Phase 3/4 "
                "Sentinel-2 peak values are systematically lower than Landsat because post-2022 "
                "scenes lack the -1000 DN BOA_ADD_OFFSET correction. The audit found the "
                "5-year peak mean would be 0.8751 after offset correction versus 0.6733 as "
                "preserved; Landsat is 0.9019. Displayed values are the approved Phase 4 "
                "outputs and are not adjusted in the dashboard.</div>",
                unsafe_allow_html=True,
            )
    else:
        st.markdown(
            "<div class='note-box'><b>Landsat view:</b> Scaling, QA masking, valid-pixel "
            "fraction, and seasonal filtering were verified as correct and Landsat is "
            "unchanged in Phase 6. Landsat has no eligible in-season observations for "
            "ia-r8 in 2021-2025; those peaks remain missing and are never zero-filled or "
            "interpolated.</div>",
            unsafe_allow_html=True,
        )

    ndvi_metrics = ndvi_summary(data, sensor, field_filter, year_filter)
    metric_row(
        [
            (
                f"{sensor_label} mean peak NDVI",
                fmt(ndvi_metrics.get("mean_peak_ndvi"), 3),
                "Mean of observed field-year peak NDVI for valid fields in scope.",
            ),
            (
                "Valid field-years",
                f"{ndvi_metrics.get('valid_field_year_count', 0)} / {ndvi_metrics.get('scope_field_year_count', 0)}",
                "Field-years with an eligible in-season peak in the selected scope.",
            ),
            (
                "Eligible in-season observations",
                fmt_int(ndvi_metrics.get("eligible_observations")),
                "Apr 1-Sep 30 and quality_flag = ok; actual scene dates only.",
            ),
            (
                "Mean trend per 30 days",
                fmt(ndvi_metrics.get("mean_trend_per_30d"), 3),
                "OLS slope of mean NDVI vs days since Apr 1, reported per 30 days.",
            ),
        ]
    )
    missing_fields = ndvi_metrics.get("missing_fields", [])
    if missing_fields:
        st.warning("Missing eligible in-season observations: " + ", ".join(missing_fields))
    if year_filter is not None and field_filter is not None:
        st.caption(
            f"Selected field-year peak date: {ndvi_metrics.get('mean_peak_date') or 'Missing'}"
        )

    observations = ndvi_observations_scope(data, sensor, field_filter, year_filter)
    st.plotly_chart(
        ndvi_seasonal_chart(observations, sensor, field_filter, year_filter),
        width="stretch",
        config=PLOTLY_CONFIG,
        key=f"ndvi_seasonal_chart_{sensor}",
    )
    st.caption(
        "Lines use only actual Sentinel-2/Landsat observation dates with quality_flag = ok "
        "and in_growing_season = true. Missing observations are not interpolated. "
        "When all fields are selected, the line is the field-count mean and the shaded band "
        "is the field min-max range. The chart's peak marker is the maximum of the plotted "
        "mean curve; the metric card above reports the mean of each field-year's observed "
        "peak NDVI (equal to the chart peak for a single field-year)."
    )

    heatmap_summary = ndvi_summary_scope(data, sensor, field_filter, None)
    heat_col, info_col = st.columns([1.25, 1.0], gap="large")
    with heat_col:
        st.plotly_chart(
            ndvi_heatmap(heatmap_summary, sensor, year_filter),
            width="stretch",
            config=PLOTLY_CONFIG,
            key=f"ndvi_heatmap_{sensor}",
        )
        st.caption(
            "Historical comparison: observed peak NDVI by field and year for the selected "
            "sensor; the selected year is outlined in gold. Missing cells are labeled "
            "Missing and never zero-filled."
        )
    with info_col:
        farm_year_ndvi = data.ndvi_farm_year_sensor_summary[
            data.ndvi_farm_year_sensor_summary["sensor"].astype(str) == sensor
        ]
        if field_filter is not None:
            farm_year_ndvi = filter_by_field(data.ndvi_field_sensor_summary, field_filter)
            farm_year_ndvi = farm_year_ndvi[
                farm_year_ndvi["sensor"].astype(str) == sensor
            ]
            display_cols = [
                "field_slug",
                "sensor_display_name",
                "years_with_eligible_observations",
                "years_missing_eligible_observations",
                "missing_years",
                "mean_peak_ndvi",
                "min_peak_ndvi",
                "max_peak_ndvi",
                "mean_trend_per_30d",
            ]
            st.markdown("**Field sensor summary**")
            st.dataframe(
                friendly_table(farm_year_ndvi, display_cols),
                width="stretch",
                hide_index=True,
            )
        else:
            display_cols = [
                "year",
                "valid_field_count",
                "missing_field_count",
                "missing_fields",
                "mean_peak_ndvi_field_count",
                "mean_peak_ndvi_acreage_weighted",
                "mean_trend_per_30d_field_count",
                "total_in_season_eligible_observations",
            ]
            st.markdown("**Farm-year sensor summary**")
            st.dataframe(
                friendly_table(farm_year_ndvi, display_cols),
                width="stretch",
                hide_index=True,
            )
        st.caption(
            "Field-count and acreage-weighted means are reported separately. Missing "
            "field-years remain blank and are listed explicitly."
        )

    summary_table = ndvi_summary_scope(data, sensor, field_filter, year_filter)
    if not summary_table.empty:
        st.markdown(f"**{sensor_label} field-year summary (selected scope)**")
        display_columns = [
            "field_slug",
            "year",
            "crop_name",
            "data_status",
            "peak_ndvi",
            "peak_date",
            "ndvi_trend_per_30d",
            "ndvi_trend_r2",
            "ndvi_trend_n",
            "in_season_eligible_observation_count",
            "missing_peak_reason",
            "explicit_gap_notes",
        ]
        display = summary_table[
            [col for col in display_columns if col in summary_table.columns]
        ].copy()
        display["peak_ndvi"] = [
            f"{value:.3f}" if pd.notna(value) else "Missing"
            for value in pd.to_numeric(display["peak_ndvi"], errors="coerce")
        ]
        display["peak_date"] = display["peak_date"].fillna("Missing")
        display["ndvi_trend_per_30d"] = [
            f"{value:.3f}" if pd.notna(value) else "Missing"
            for value in pd.to_numeric(display["ndvi_trend_per_30d"], errors="coerce")
        ]
        display["ndvi_trend_r2"] = [
            f"{value:.2f}" if pd.notna(value) else "Missing"
            for value in pd.to_numeric(display["ndvi_trend_r2"], errors="coerce")
        ]
        st.dataframe(
            friendly_table(display),
            width="stretch",
            hide_index=True,
            height=300,
        )

    with st.expander("Historical NDVI comparisons and consecutive changes", expanded=False):
        hist = ndvi_historical_scope(data, sensor, field_filter, year_filter)
        if not hist.empty:
            cols = [
                "field_slug",
                "year",
                "crop_name",
                "data_status",
                "peak_ndvi",
                "peak_date",
                "peak_ndvi_field_5yr_mean",
                "peak_ndvi_departure_from_field_5yr_mean",
                "peak_ndvi_rank_in_field_5yr_1_highest",
                "farm_year_peak_field_count_mean",
                "peak_ndvi_departure_from_farm_year_field_count_mean",
                "ndvi_trend_per_30d",
                "comparison_note",
            ]
            st.dataframe(
                friendly_table(hist, cols),
                width="stretch",
                hide_index=True,
                height=300,
            )
        changes = filter_by_field(data.ndvi_consecutive_changes, field_filter)
        changes = filter_by_year(changes, year_filter)
        changes = changes[changes["sensor"].astype(str) == sensor]
        if not changes.empty:
            cols = [
                "field_slug",
                "year",
                "sensor",
                "scene_date",
                "in_growing_season",
                "quality_flag",
                "mean_ndvi",
                "eligible_for_change_detection",
                "previous_eligible_scene_date",
                "previous_eligible_ndvi",
                "ndvi_delta",
                "change_type",
                "is_peak",
                "missing_change_reason",
            ]
            st.dataframe(
                friendly_table(changes, cols),
                width="stretch",
                hide_index=True,
                height=300,
            )
        st.caption(
            "All observations are preserved; only in-season quality_flag = ok "
            "observations are eligible for change detection. The ±0.05 threshold is "
            "applied only to consecutive eligible observations."
        )

    st.markdown("#### Descriptive vegetation insight")
    render_insights(data, field_filter, {"vegetation"})

# ---------------------------------------------------------------------------
# 5. Soil Intelligence
# ---------------------------------------------------------------------------

with tab_soil:
    st.subheader("Soil intelligence")
    st.markdown(
        "<div class='note-box'><b>Static soil properties:</b> soil values are not year-specific "
        "and are unaffected by the year filter. SSURGO and SoilGrids 250 m are kept separate "
        "by source, property, depth, unit, and aggregation method; sources are never merged "
        "or averaged across each other. SoilGrids has no available-water-capacity band in "
        "this release, so AWC is explicitly missing for SoilGrids and no value is imputed. "
        "No composite soil-health score or agronomic risk classification is produced.</div>",
        unsafe_allow_html=True,
    )
    ssurgo_scope = soil_ssurgo_scope(data, field_filter)
    soilgrids_scope_df = soilgrids_scope(data, field_filter)
    drainage_scope = soil_drainage_scope(data, field_filter)

    def soil_mean(frame: pd.DataFrame, property_name: str, value_col: str) -> float | None:
        subset = frame[frame["property"].astype(str) == property_name][value_col]
        values = pd.to_numeric(subset, errors="coerce").dropna()
        return float(values.mean()) if not values.empty else None

    metric_row(
        [
            ("SSURGO pH (1:1 water)", fmt(soil_mean(ssurgo_scope, "ph_1to1_water", "weighted_mean"), 2), "Weighted topsoil mean (<30 cm top depth)."),
            ("SSURGO organic matter", fmt(soil_mean(ssurgo_scope, "organic_matter", "weighted_mean"), 2, "%"), "Weighted topsoil mean."),
            ("SSURGO AWC", fmt(soil_mean(ssurgo_scope, "available_water_capacity_ratio", "weighted_mean"), 3, " cm/cm"), "Available from SSURGO; not converted to inches."),
            ("SSURGO clay", fmt(soil_mean(ssurgo_scope, "clay", "weighted_mean"), 1, "%"), "Weighted topsoil mean."),
        ]
    )
    metric_row(
        [
            ("SoilGrids 0-30 cm clay", fmt(soil_mean(soilgrids_scope_df, "clay", "weighted_mean_0_30cm"), 1, "%"), "Fixed-thickness-weighted 0-30 cm mean."),
            ("SoilGrids 0-30 cm pH", fmt(soil_mean(soilgrids_scope_df, "ph_h2o_1to2_5", "weighted_mean_0_30cm"), 2), "SoilGrids pH (H2O)."),
            ("SoilGrids 0-30 cm SOC", fmt(soil_mean(soilgrids_scope_df, "soil_organic_carbon", "weighted_mean_0_30cm"), 1, " hg/m3"), "Soil organic carbon."),
            ("SoilGrids AWC", "Not available", "No AWC band in the SoilGrids release; no imputation."),
        ]
    )
    if field_filter is None:
        st.caption(
            "Cards show field-count means across the 10 fields. SSURGO weighted means use "
            "map-unit area x component share x horizon thickness; SoilGrids 0-30 cm means "
            "use fixed interval thickness weights 5/30, 10/30, 15/30. Field-count and "
            "acreage-weighted farm summaries are both available in the tables below."
        )
    else:
        st.caption(f"Cards show the selected field: {field_filter}. Soil values are static and not year-specific.")

    ssurgo_property_labels = {
        row["property"]: f"{row['property_label']} [{row['unit']}]"
        for _, row in data.soil_ssurgo_field_property_summary[
            ["property", "property_label", "unit"]
        ]
        .drop_duplicates()
        .iterrows()
    }
    soilgrids_property_labels = {
        row["property"]: f"{row['property_label']} [{row['unit']}]"
        for _, row in data.soilgrids_0_30cm_summary[
            ["property", "property_label", "unit"]
        ]
        .drop_duplicates()
        .iterrows()
    }
    ssurgo_property = st.selectbox(
        "SSURGO property",
        options=sorted(ssurgo_property_labels.keys()),
        format_func=lambda prop: ssurgo_property_labels.get(prop, prop),
        index=sorted(ssurgo_property_labels.keys()).index("ph_1to1_water")
        if "ph_1to1_water" in ssurgo_property_labels
        else 0,
        key="ssurgo_property",
    )
    ssurgo_chart_frame = soil_ssurgo_scope(data, field_filter, ssurgo_property)
    ssurgo_unit = (
        str(ssurgo_chart_frame["unit"].iloc[0]) if not ssurgo_chart_frame.empty else ""
    )
    ssurgo_label = (
        str(ssurgo_chart_frame["property_label"].iloc[0])
        if not ssurgo_chart_frame.empty
        else ssurgo_property
    )
    soilgrids_property = st.selectbox(
        "SoilGrids 0-30 cm property",
        options=sorted(soilgrids_property_labels.keys()),
        format_func=lambda prop: soilgrids_property_labels.get(prop, prop),
        index=sorted(soilgrids_property_labels.keys()).index("clay")
        if "clay" in soilgrids_property_labels
        else 0,
        key="soilgrids_property",
    )
    soilgrids_chart_frame = soilgrids_scope(data, field_filter, soilgrids_property)
    soilgrids_unit = (
        str(soilgrids_chart_frame["unit"].iloc[0])
        if not soilgrids_chart_frame.empty
        else ""
    )
    soilgrids_label = (
        str(soilgrids_chart_frame["property_label"].iloc[0])
        if not soilgrids_chart_frame.empty
        else soilgrids_property
    )

    ssurgo_col, soilgrids_col = st.columns(2, gap="large")
    with ssurgo_col:
        st.plotly_chart(
            soil_property_bar(
                ssurgo_chart_frame,
                "weighted_mean",
                ssurgo_label,
                ssurgo_unit,
                field_filter,
                title=f"SSURGO — {ssurgo_label}",
            ),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="ssurgo_property_chart",
        )
        st.caption(
            "Static SSURGO weighted topsoil means (<30 cm top depth). The unweighted "
            "legacy-compatible means are reported separately in the table below."
        )
    with soilgrids_col:
        st.plotly_chart(
            soil_property_bar(
                soilgrids_chart_frame,
                "weighted_mean_0_30cm",
                soilgrids_label,
                soilgrids_unit,
                field_filter,
                title=f"SoilGrids 0-30 cm — {soilgrids_label}",
            ),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="soilgrids_property_chart",
        )
        st.caption(
            "Static SoilGrids 250 m fixed-thickness-weighted 0-30 cm means. Depth-specific "
            "0-5, 5-15, and 15-30 cm profiles are available in the summary tables."
        )

    drain_col, awc_col = st.columns([1.25, 1.0], gap="large")
    with drain_col:
        st.plotly_chart(
            soil_drainage_chart(drainage_scope, field_filter),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="soil_drainage_chart",
        )
        st.caption(
            "Map-unit area share assigns each unique map unit to its dominant component "
            "and is acreage-weighted across selected fields. It is derived read-only from "
            "the validated map-unit composition table so each map unit is counted "
            "once; component area shares are reported separately in the drainage "
            "tables and can sum below 100% because tabulated component percentages do not "
            "always total 100%."
        )
    with awc_col:
        st.markdown("**Available water capacity availability**")
        st.dataframe(
            friendly_table(
                data.soil_awc_availability,
                [
                    "soil_source",
                    "property_label",
                    "awc_supported",
                    "unit",
                    "fields_with_values",
                    "note",
                ],
            ),
            width="stretch",
            hide_index=True,
        )
        st.caption(
            "SSURGO AWC is available; SoilGrids AWC is explicitly unavailable and not imputed."
        )

    with st.expander("SSURGO and SoilGrids field summaries", expanded=False):
        st.markdown("**SSURGO field-property summary (selected scope)**")
        ssurgo_cols = [
            "field_slug",
            "property_label",
            "unit",
            "weighted_mean",
            "unweighted_mean",
            "weighted_method",
            "min_horizon_value",
            "max_horizon_value",
            "soil_is_static",
            "annual_soil_values_included",
        ]
        st.dataframe(
            friendly_table(ssurgo_scope, ssurgo_cols),
            width="stretch",
            hide_index=True,
            height=280,
        )
        st.markdown("**SoilGrids 0-30 cm summary (selected scope)**")
        sg_cols = [
            "field_slug",
            "property_label",
            "unit",
            "weighted_mean_0_30cm",
            "unweighted_mean_0_30cm",
            "weighted_method",
            "min_depth_value",
            "max_depth_value",
            "soil_is_static",
            "annual_soil_values_included",
        ]
        st.dataframe(
            friendly_table(soilgrids_scope_df, sg_cols),
            width="stretch",
            hide_index=True,
            height=280,
        )
        st.markdown("**SSURGO depth profile (selected scope)**")
        depth = data.soil_ssurgo_depth_profile.copy()
        if field_filter is not None:
            depth = depth[depth["field_slug"].astype(str) == field_filter]
        depth = depth[depth["property"].astype(str) == ssurgo_property]
        depth_cols = [
            "field_slug",
            "property_label",
            "depth_label",
            "depth_top_cm",
            "depth_bottom_cm",
            "weighted_mean",
            "weighted_method",
            "unit",
        ]
        st.dataframe(
            friendly_table(depth, depth_cols),
            width="stretch",
            hide_index=True,
            height=260,
        )

    st.markdown("#### Descriptive soil insights")
    render_insights(data, field_filter, {"soil"})

# ---------------------------------------------------------------------------
# 6. Coverage and Provenance
# ---------------------------------------------------------------------------

with tab_coverage:
    st.subheader("Coverage, validation, and provenance")
    st.markdown(
        "<div class='section-intro'>Validation status, missing-data notices, data "
        "sources, limitations, and the NDVI scaling audit. The dashboard reads runtime "
        "outputs read-only and never changes them.</div>",
        unsafe_allow_html=True,
    )
    quality = data_quality_summary(data)
    validation_label = "Phase 6 validation" if is_phase6 else "Phase 4 validation"
    sentinel_note = (
        "Versioned Phase 6 corrected outputs; metadata-verified BOA_ADD_OFFSET applied once "
        "to original raw red/NIR bands; ia-r8 2024 observations retained as-is."
        if is_phase6
        else "Separate sensor view; SCL cloud mask; min valid fraction 0.80; scaling audit documented."
    )
    metric_row(
        [
            (validation_label, f"{quality.get('validation_status', 'unknown').title()}", f"{quality.get('check_count', 0)} checks, {quality.get('failed_count', 0)} failures."),
            ("Validated at (UTC)", format_validation_timestamp(quality.get("validated_at_utc")), "Runtime validation_report.json timestamp (UTC, minute resolution)."),
            ("Phase 2 baseline preserved", "Yes" if quality.get("preservation_preserved") else "Check", "All 10,584 baseline files unchanged in validation."),
            ("Missing-data notices", fmt_int(quality.get("missing_data_notice_rows")), "Explicit NDVI, crop, soil, and static-soil notices."),
        ]
    )
    metric_row(
        [
            ("Fields / field-years", f"{quality.get('field_count')} / {quality.get('field_year_count')}", "Exact scope from validated manifests."),
            ("NDVI observations preserved", fmt_int(quality.get("ndvi_observation_rows")), "All Sentinel-2 and Landsat observations retained."),
            ("Sensors separate", "Yes" if quality.get("ndvi_sensors_separate") else "No", "No combined or interpolated NDVI index."),
            ("Soil static only", "Yes" if quality.get("soil_static_only") else "No", "No annual soil values; no soil-health score."),
        ]
    )

    source_col, coverage_col = st.columns([1.15, 1.0], gap="large")
    with source_col:
        st.markdown("**Data sources and provenance**")
        provenance = pd.DataFrame(
            [
                {
                    "source": "Field boundaries",
                    "use": "Field area, centroids, map polygons (EPSG:4326)",
                    "note": f"Validated {'Phase 6' if is_phase6 else 'Phase 3'} field_master.geojson; {len(all_fields)} fields in Story County, Iowa.",
                },
                {
                    "source": "Crop Data Layer (CDL)",
                    "use": "Authoritative dominant crop and composition, 2021-2025",
                    "note": "Explicit unclassified remainder (0.10-2.11%); legacy Unknown labels resolved.",
                },
                {
                    "source": "NASA POWER",
                    "use": "Daily precipitation, temperature, GDD, and threshold event days",
                    "note": "Grid-cell weather, not field-measured observations; growing season Apr 1-Sep 30.",
                },
                {
                    "source": "Sentinel-2 L2A",
                    "use": "NDVI observations and observed peaks/trends",
                    "note": sentinel_note,
                },
                {
                    "source": "Landsat Collection 2 L2",
                    "use": "NDVI observations and observed peaks/trends",
                    "note": "Separate sensor view; scale 0.0000275/-0.2 verified; QA_PIXEL bits 1-5 masked; ia-r8 missing.",
                },
                {
                    "source": "SSURGO",
                    "use": "Static topsoil properties and drainage classes",
                    "note": "Top-depth <30 cm horizon scope; weighted and unweighted methods labeled; static only.",
                },
                {
                    "source": "SoilGrids 250 m",
                    "use": "Static 0-30 cm properties and depth profiles",
                    "note": "Fixed interval weights 5/30, 10/30, 15/30; AWC band unavailable and not imputed.",
                },
            ]
        )
        st.dataframe(provenance, width="stretch", hide_index=True, height=300)
        st.caption(
            f"Runtime inputs: {data.paths.integrated_dir} and {data.paths.analytics_dir}. "
            "All inputs are read-only; runtime artifacts stay outside Git."
        )

    with coverage_col:
        st.markdown("**NDVI quality summary by sensor**")
        quality_rows = data.farm_summary.get("ndvi", {}).get("quality_summary_by_sensor", [])
        if quality_rows:
            st.dataframe(
                friendly_table(pd.DataFrame(quality_rows)),
                width="stretch",
                hide_index=True,
            )
        st.markdown("**Missing-data notices by type**")
        notices = missing_notices_scope(data, field_filter, year_filter)
        if not notices.empty:
            counts = (
                notices.groupby("notice_type", as_index=False)
                .agg(notices=("notice_id", "size"))
                .sort_values("notices", ascending=False)
            )
            st.dataframe(
                friendly_table(counts, labels={"notice_type": "Notice type", "notices": "Notices"}),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No missing-data notices match the selected filter.")

    with st.expander("Missing-data notice details (selected scope)", expanded=False):
        notices = missing_notices_scope(data, field_filter, year_filter)
        notice_cols = [
            "notice_id",
            "notice_type",
            "scope",
            "field_slug",
            "year",
            "sensor",
            "notice",
            "source_table",
        ]
        st.dataframe(
            friendly_table(notices, notice_cols),
            width="stretch",
            hide_index=True,
            height=340,
        )

    coverage = coverage_scope(data, field_filter, year_filter)
    with st.expander("Field-year coverage and explicit gaps (selected scope)", expanded=False):
        if coverage.empty:
            st.info("No field-year coverage records match the selected filter.")
        else:
            gap_field_years = int(
                coverage["has_explicit_gap"].fillna(False).astype(bool).sum()
            )
            sentinel_gap = int(
                coverage["sentinel_in_season_coverage_gap"].fillna(False).astype(bool).sum()
            )
            landsat_gap = int(
                coverage["landsat_in_season_coverage_gap"].fillna(False).astype(bool).sum()
            )
            st.caption(
                f"{len(coverage)} field-year record(s): {gap_field_years} with an explicit "
                f"coverage/quality gap; {sentinel_gap} Sentinel-2 in-season coverage gap(s); "
                f"{landsat_gap} Landsat in-season coverage gap(s)."
            )
            coverage_cols = [
                "field_slug",
                "year",
                "crop_name",
                "weather_complete_calendar_year",
                "weather_missing_days",
                "sentinel_year_status",
                "sentinel_in_season_scene_count",
                "sentinel_in_season_missing_months",
                "sentinel_in_season_coverage_gap",
                "landsat_year_status",
                "landsat_in_season_scene_count",
                "landsat_in_season_eligible_scene_count",
                "landsat_in_season_low_quality_scene_count",
                "landsat_in_season_missing_months",
                "landsat_in_season_coverage_gap",
                "has_explicit_gap",
                "explicit_gap_notes",
            ]
            st.dataframe(
                friendly_table(coverage, coverage_cols),
                width="stretch",
                hide_index=True,
                height=340,
            )
            st.caption(
                "Coverage fields come from the validated "
                "data_coverage_by_field_year table; missing observations remain explicit "
                "and are never zero-filled or interpolated."
            )

    with st.expander("NDVI scaling audit details", expanded=False):
        if is_phase6:
            correction = data.sentinel2_correction or {}
            audit_rows = [
                ("Sentinel-2 5-year peak mean (preserved Phase 3/4)", fmt(audit["sentinel_2_peak_mean_reported"], 4)),
                ("Sentinel-2 5-year peak mean (Phase 6 corrected)", fmt(audit["sentinel_2_peak_mean_offset_corrected"], 4)),
                ("Landsat 5-year peak mean (unchanged)", fmt(audit["landsat_peak_mean_reported"], 4)),
                ("Sentinel-2 2021 peak mean (no offset needed)", fmt(audit["sentinel_2_2021_peak_mean"], 4)),
                ("Sentinel-2 2022+ peak mean (preserved)", fmt(audit["sentinel_2_2022_plus_reported_peak_mean"], 4)),
                ("Sentinel-2 2022+ peak mean (Phase 6 corrected)", fmt(audit["sentinel_2_2022_plus_corrected_peak_mean"], 4)),
                ("Source scenes checked", str(correction.get("metadata_scene_count", "Missing"))),
                ("Scenes with -1000 DN offset applied", str(correction.get("offset_applied_scene_count", "Missing"))),
                ("Scenes with no offset (unchanged)", str(correction.get("no_offset_scene_count", "Missing"))),
                ("Metadata snapshot SHA-256", str(correction.get("metadata_snapshot_sha256", "Missing"))),
            ]
        else:
            audit_rows = [
                ("Sentinel-2 5-year peak mean (preserved)", fmt(NDVI_SCALING_AUDIT["sentinel_2_peak_mean_reported"], 4)),
                ("Sentinel-2 5-year peak mean (offset-corrected audit)", fmt(NDVI_SCALING_AUDIT["sentinel_2_peak_mean_offset_corrected"], 4)),
                ("Landsat 5-year peak mean (verified)", fmt(NDVI_SCALING_AUDIT["landsat_peak_mean_reported"], 4)),
                ("Sentinel-2 2021 peak mean (pre-baseline 04.00)", fmt(NDVI_SCALING_AUDIT["sentinel_2_2021_peak_mean"], 4)),
                ("Sentinel-2 2022+ peak mean (preserved)", fmt(NDVI_SCALING_AUDIT["sentinel_2_2022_plus_reported_peak_mean"], 4)),
                ("Sentinel-2 2022+ peak mean (offset-corrected audit)", fmt(NDVI_SCALING_AUDIT["sentinel_2_2022_plus_corrected_peak_mean"], 4)),
            ]
        st.dataframe(
            pd.DataFrame(audit_rows, columns=["Audit metric", "Value"]),
            width="stretch",
            hide_index=True,
        )
        if is_phase6:
            st.markdown(
                "**ia-r8 2024 investigation:** 9 Sentinel-2 scenes retained. Eligible "
                "in-season corrected means are 0.1713 (2024-04-15), 0.1891 (2024-05-23), "
                "and 0.2299 (2024-06-09, observed peak), far below the other nine 2024 "
                "fields (0.8506-0.9129). Low-valid scenes on 2024-07-27, 2024-08-01, "
                "and 2024-09-30 stay flagged (corrected means 0.7259, 0.8196, 0.3821). "
                "No observations were removed, interpolated, or explained away."
            )
        else:
            st.markdown(
                "**Same-date Landsat minus Sentinel-2 mean NDVI:** "
                "2021 (no offset applicable) 0.0247 reported / 0.0247 offset-corrected; "
                "2023 0.1468 reported / 0.0250 corrected; 2024 0.1141 reported / 0.0402 corrected. "
                "This confirms the gap is a Sentinel-2 post-2022 BOA_ADD_OFFSET scaling artifact, "
                "not a Landsat masking/valid-pixel/seasonal-filter error."
            )
        for check in audit["verified_checks"]:
            st.markdown(f"- {check}")
        st.caption(audit["dashboard_guidance"])

    with st.expander("Documented limitations", expanded=False):
        for limitation in data.farm_summary.get("limitations", []):
            st.markdown(f"- {limitation}")

    st.markdown("#### Descriptive coverage insight")
    render_insights(data, field_filter, {"data_coverage"})

footer_source = (
    "validated Phase 6 corrected Sentinel-2 outputs and unchanged Landsat outputs"
    if is_phase6
    else "validated Phase 3 integrated datasets and Phase 4 analytical outputs"
)
st.markdown(
    "<div class='footer-note'>"
    "<b>Scope and use:</b> Story East Farm, Story County, Iowa; 10 fields; 2021-2025. "
    f"This dashboard is descriptive and built from {footer_source}. "
    "It does not estimate yield or make management or fertilizer recommendations. "
    "No causal claims, no agronomic risk classifications, and no composite soil-health score are produced. "
    "Sentinel-2 and Landsat NDVI remain separate; static soil properties "
    "are not year-specific. Weather is NASA POWER grid-cell data, not field-measured weather. "
    "See docs/NDVI_AUDIT.md for the NDVI scaling audit details."
    "</div>",
    unsafe_allow_html=True,
)
