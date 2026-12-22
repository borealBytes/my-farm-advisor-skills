"""Chart-ready data preparation and chart builders for the dashboard."""

from __future__ import annotations

import altair as alt
import pandas as pd

from .config import CROP_COLOR_HEX, DEFAULT_CROP_COLOR_HEX


def _require_columns(frame: pd.DataFrame, columns: tuple[str, ...], name: str) -> None:
    missing = sorted(set(columns) - set(frame.columns))
    if missing:
        raise ValueError(f"{name} is missing columns: {', '.join(missing)}")


def _chart_title(text: str, subtitle: str) -> alt.Title:
    """Return a consistently styled, unclipped chart title."""

    return alt.Title(
        text=text,
        subtitle=subtitle,
        anchor="start",
        fontSize=17,
        subtitleFontSize=12,
        fontWeight="bold",
        subtitleFontWeight="normal",
        color="#0F172A",
        subtitleColor="#475569",
        lineHeight=24,
        subtitleLineHeight=18,
        offset=14,
    )


def season_slice(
    weather: pd.DataFrame,
    field_id: str,
    year: int,
    start_month: int = 4,
    end_month: int = 10,
) -> pd.DataFrame:
    """Return one field-year's Apr-Oct daily weather, sorted by date."""

    _require_columns(weather, ("field_id", "date", "T2M", "PRECTOTCORR"), "weather")
    frame = weather.loc[weather["field_id"].eq(field_id)].copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.loc[frame["date"].dt.year.eq(year)]
    frame = frame.loc[frame["date"].dt.month.between(start_month, end_month)]
    return frame.sort_values("date").reset_index(drop=True)


def cdl_sequence_matrix(cdl: pd.DataFrame) -> pd.DataFrame:
    """Pivot CDL composition into a field-by-year crop-name matrix."""

    _require_columns(cdl, ("field_id", "year", "crop_name"), "CDL history")
    matrix = cdl.pivot_table(
        index="field_id",
        columns="year",
        values="crop_name",
        aggfunc="first",
    )
    return matrix.sort_index()


def coverage_chart_frame(coverage: pd.DataFrame) -> pd.DataFrame:
    """Return the compact coverage frame used by later coverage charts."""

    _require_columns(coverage, ("field_id", "coverage_label", "rich_analytics"), "coverage")
    return coverage[["field_id", "coverage_label", "rich_analytics"]].copy()


def _crop_scale(frame: pd.DataFrame) -> alt.Scale:
    observed = set(frame["crop"].astype(str)) if "crop" in frame.columns else set()
    known = [crop for crop in CROP_COLOR_HEX if crop in observed]
    others = sorted(observed - set(known))
    domain = [*known, *others]
    color_range = [
        CROP_COLOR_HEX.get(crop, DEFAULT_CROP_COLOR_HEX) for crop in domain
    ]
    return alt.Scale(domain=domain, range=color_range)


def crop_acreage_frame(boundaries: pd.DataFrame) -> pd.DataFrame:
    """Aggregate 2025 boundary acreage by crop for the overview donut chart."""

    _require_columns(boundaries, ("field_id", "crop", "area_acres"), "boundaries")
    frame = boundaries[["field_id", "crop", "area_acres"]].copy()
    frame["crop"] = frame["crop"].fillna("Unknown").astype(str)
    frame["area_acres"] = pd.to_numeric(
        frame["area_acres"], errors="coerce"
    ).fillna(0.0)
    grouped = (
        frame.groupby("crop", as_index=False)
        .agg(acres=("area_acres", "sum"), fields=("field_id", "nunique"))
        .sort_values(["acres", "crop"], ascending=[False, True])
        .reset_index(drop=True)
    )
    total = float(grouped["acres"].sum())
    grouped["share_pct"] = (
        grouped["acres"] / total * 100.0 if total > 0 else 0.0
    )
    grouped["acres_label"] = grouped["acres"].map(lambda value: f"{value:,.1f} ac")
    grouped["share_label"] = grouped["share_pct"].map(lambda value: f"{value:.1f}%")
    return grouped


def field_acreage_frame(
    boundaries: pd.DataFrame,
    coverage: pd.DataFrame | None = None,
    selected_field_id: str | None = None,
) -> pd.DataFrame:
    """Return all field acreage rows with crop and selection context."""

    _require_columns(boundaries, ("field_id", "area_acres", "crop"), "boundaries")
    frame = boundaries[["field_id", "area_acres", "crop"]].copy()
    frame["field_id"] = frame["field_id"].astype(str)
    frame["acres"] = pd.to_numeric(frame["area_acres"], errors="coerce").fillna(0.0)
    frame["crop"] = frame["crop"].fillna("Unknown").astype(str)
    frame["coverage_label"] = "Unavailable"

    if coverage is not None and not coverage.empty:
        fallback_crop = dict(zip(frame["field_id"], frame["crop"]))
        if {"field_id", "crop_2025"}.issubset(coverage.columns):
            coverage_map = (
                coverage[["field_id", "crop_2025"]]
                .copy()
                .assign(
                    field_id=lambda item: item["field_id"].astype(str),
                    crop_2025=lambda item: item["crop_2025"].fillna("Unknown").astype(str),
                )
                .set_index("field_id")["crop_2025"]
                .to_dict()
            )
            frame["crop"] = frame["field_id"].map(
                lambda value: coverage_map.get(value, fallback_crop.get(value, "Unknown"))
            )
        if {"field_id", "coverage_label"}.issubset(coverage.columns):
            label_map = (
                coverage[["field_id", "coverage_label"]]
                .copy()
                .assign(
                    field_id=lambda item: item["field_id"].astype(str),
                    coverage_label=lambda item: item["coverage_label"].fillna("Unavailable").astype(str),
                )
                .set_index("field_id")["coverage_label"]
                .to_dict()
            )
            frame["coverage_label"] = frame["field_id"].map(
                lambda value: label_map.get(value, "Unavailable")
            )

    frame["selected"] = frame["field_id"].eq(str(selected_field_id or ""))
    frame["acres_label"] = frame["acres"].map(lambda value: f"{value:,.1f} ac")
    frame = frame.sort_values(["acres", "field_id"], ascending=[False, True]).reset_index(drop=True)
    return frame[["field_id", "crop", "acres", "coverage_label", "selected", "acres_label"]]


def build_crop_acreage_chart(boundaries: pd.DataFrame) -> alt.Chart:
    """Build the 2025 crop acreage distribution donut chart."""

    frame = crop_acreage_frame(boundaries)
    total_acres = float(frame["acres"].sum())
    total_fields = int(frame["fields"].sum())
    return (
        alt.Chart(frame)
        .mark_arc(innerRadius=68, outerRadius=118, cornerRadius=5, padAngle=0.025)
        .encode(
            theta=alt.Theta("acres:Q", title="Acres", stack=True),
            color=alt.Color(
                "crop:N",
                title="2025 crop",
                scale=_crop_scale(frame),
                legend=alt.Legend(
                    title="2025 crop",
                    orient="bottom",
                    direction="horizontal",
                    titleFontSize=12,
                    labelFontSize=12,
                    symbolType="square",
                    symbolSize=120,
                    offset=8,
                ),
            ),
            order=alt.Order("acres:Q", sort="descending"),
            tooltip=[
                alt.Tooltip("crop:N", title="Crop"),
                alt.Tooltip("acres:Q", title="Acres", format=",.1f"),
                alt.Tooltip("fields:Q", title="Fields", format="d"),
                alt.Tooltip("share_pct:Q", title="Share of farm", format=".1f"),
            ],
        )
        .properties(
            title=_chart_title(
                "2025 crop acreage distribution",
                f"Total {total_acres:,.1f} ac across {total_fields} fields",
            ),
            height=330,
            padding={"left": 10, "top": 8, "right": 12, "bottom": 6},
        )
        .configure_view(stroke=None)
    )


def build_field_acreage_chart(
    boundaries: pd.DataFrame,
    coverage: pd.DataFrame | None = None,
    selected_field_id: str | None = None,
) -> alt.Chart:
    """Build the sorted field acreage comparison chart with selection emphasis."""

    frame = field_acreage_frame(boundaries, coverage, selected_field_id)
    max_acres = float(frame["acres"].max()) if not frame.empty else 1.0
    x_scale = alt.Scale(domain=[0, max_acres * 1.30], nice=False, zero=True)
    y_encoding = alt.Y(
        "field_id:N",
        title="Field",
        sort="-x",
        axis=alt.Axis(
            labelLimit=100,
            labelFontSize=12,
            labelFontWeight="bold",
            labelColor="#0F172A",
            labelPadding=8,
            titleFontSize=12,
            titleFontWeight="bold",
            titlePadding=10,
            ticks=False,
            domain=False,
        ),
    )
    x_axis = alt.Axis(
        format=",.0f",
        labelFontSize=12,
        labelColor="#334155",
        titleFontSize=12,
        titleFontWeight="bold",
        titlePadding=10,
        gridColor="#E2E8F0",
        gridOpacity=0.7,
        domain=False,
        ticks=False,
    )
    bars = (
        alt.Chart(frame)
        .mark_bar(cornerRadiusEnd=5)
        .encode(
            x=alt.X("acres:Q", title="Acres", scale=x_scale, axis=x_axis),
            y=y_encoding,
            color=alt.Color(
                "crop:N",
                title="2025 crop",
                scale=_crop_scale(frame),
                legend=alt.Legend(
                    title="2025 crop",
                    orient="bottom",
                    direction="horizontal",
                    titleFontSize=12,
                    labelFontSize=12,
                    symbolType="square",
                    symbolSize=120,
                    offset=8,
                ),
            ),
            opacity=alt.condition(
                "datum.selected", alt.value(1.0), alt.value(0.78)
            ),
            stroke=alt.condition(
                "datum.selected", alt.value("#0F172A"), alt.value("#FFFFFF")
            ),
            strokeWidth=alt.condition(
                "datum.selected", alt.value(3.0), alt.value(1.0)
            ),
            tooltip=[
                alt.Tooltip("field_id:N", title="Field"),
                alt.Tooltip("crop:N", title="2025 crop"),
                alt.Tooltip("acres:Q", title="Acres", format=",.1f"),
                alt.Tooltip("coverage_label:N", title="Coverage"),
                alt.Tooltip("selected:N", title="Selected"),
            ],
        )
    )
    labels = (
        alt.Chart(frame)
        .mark_text(align="left", baseline="middle", dx=5, fontSize=12, fontWeight="bold", color="#0F172A")
        .encode(
            x=alt.X("acres:Q", scale=x_scale, axis=None),
            y=alt.Y("field_id:N", sort="-x", axis=None),
            text="acres_label:N",
        )
    )
    return (
        alt.layer(bars, labels)
        .properties(
            title=_chart_title(
                "Field acreage comparison",
                "All 10 fields · acres by 2025 crop · selected field outlined",
            ),
            height=430,
            padding={"left": 10, "top": 8, "right": 12, "bottom": 6},
        )
        .configure_view(stroke=None)
    )
