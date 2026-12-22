"""Automated farmer-friendly descriptive interpretation from verified metrics."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from .analytics_math import as_bool, as_bool_series
from .analytics_weather import WEATHER_METRIC_SPECS
from .config import natural_sort_key


def _fmt(value: Any, digits: int = 1) -> str:
    if value is None or pd.isna(value):
        return "not available"
    return f"{float(value):,.{digits}f}"


def _json_text(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _insight(
    insight_id: str,
    category: str,
    scope: str,
    title: str,
    text: str,
    supporting_metrics: dict[str, Any],
    field_slug: str = "",
    limitations: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "insight_id": insight_id,
        "category": category,
        "scope": scope,
        "field_slug": field_slug,
        "title": title,
        "text": text,
        "supporting_metrics": supporting_metrics,
        "limitations": limitations
        or [
            "Descriptive summary based only on validated Phase 3 integrated metrics; "
            "no yield prediction, management recommendation, causal claim, agronomic "
            "risk classification, or composite soil-health score is produced."
        ],
    }


def build_missing_data_notices(
    config_meta: dict[str, Any],
    field_year_master: pd.DataFrame,
    ndvi_field_year_sensor: pd.DataFrame,
    soil_awc_availability: pd.DataFrame,
    soil_farm_summary: pd.DataFrame,
    field_master: pd.DataFrame,
) -> pd.DataFrame:
    """Build explicit notices for gaps, exclusions, and unsupported properties."""
    notices: list[dict[str, Any]] = []
    fields = sorted(
        field_master["field_slug"].astype(str).unique().tolist(), key=natural_sort_key
    )
    farm_slug = config_meta["farm_slug"]
    grower_slug = config_meta["grower_slug"]

    def add(
        notice_type: str,
        scope: str,
        field_slug: str,
        year: Any,
        sensor: str,
        notice: str,
        evidence: dict[str, Any],
        source_table: str,
    ) -> None:
        notices.append(
            {
                "grower_slug": grower_slug,
                "farm_slug": farm_slug,
                "notice_type": notice_type,
                "scope": scope,
                "field_slug": field_slug,
                "year": year,
                "sensor": sensor,
                "notice": notice,
                "evidence_json": _json_text(evidence),
                "source_table": source_table,
            }
        )

    # NDVI missing eligible observations and non-ok excluded scenes.
    for row in ndvi_field_year_sensor.itertuples(index=False):
        if str(row.data_status) != "observed":
            add(
                "ndvi_missing_eligible_observations",
                "field_year_sensor",
                str(row.field_slug),
                int(row.year),
                str(row.sensor),
                (
                    f"{row.sensor_display_name} has no eligible in-season "
                    f"(Apr 1-Sep 30, quality_flag=ok) observations for {row.field_slug} "
                    f"in {int(row.year)}; peak NDVI, trend, and consecutive changes are "
                    "left blank rather than set to zero or interpolated."
                ),
                {
                    "in_season_scene_count": int(row.in_season_scene_count),
                    "in_season_eligible_observation_count": int(
                        row.in_season_eligible_observation_count
                    ),
                    "in_season_low_valid_fraction_count": int(
                        row.in_season_low_valid_fraction_count
                    ),
                    "in_season_no_valid_pixels_count": int(
                        row.in_season_no_valid_pixels_count
                    ),
                    "sensor_year_status": str(
                        getattr(row, f"{row.sensor}_year_status", "")
                    ),
                },
                "derived/analytics/ndvi_field_year_sensor_summary.csv",
            )
        non_ok = int(row.in_season_low_valid_fraction_count) + int(
            row.in_season_no_valid_pixels_count
        )
        if non_ok > 0:
            add(
                "ndvi_excluded_non_ok_scenes",
                "field_year_sensor",
                str(row.field_slug),
                int(row.year),
                str(row.sensor),
                (
                    f"{row.sensor_display_name} excluded {non_ok} in-season scene(s) "
                    f"for {row.field_slug} in {int(row.year)} from NDVI change, peak, "
                    "and trend calculations because quality_flag was not ok."
                ),
                {
                    "in_season_low_valid_fraction_count": int(
                        row.in_season_low_valid_fraction_count
                    ),
                    "in_season_no_valid_pixels_count": int(
                        row.in_season_no_valid_pixels_count
                    ),
                    "min_valid_fraction_threshold": float(
                        getattr(row, f"{row.sensor}_min_valid_fraction_threshold", np.nan)
                    ),
                },
                "derived/analytics/ndvi_field_year_sensor_summary.csv",
            )
        if as_bool(row.has_explicit_gap):
            add(
                "ndvi_coverage_gap",
                "field_year_sensor",
                str(row.field_slug),
                int(row.year),
                str(row.sensor),
                (
                    f"{row.sensor_display_name} coverage gap recorded for "
                    f"{row.field_slug} in {int(row.year)}: {row.explicit_gap_notes}"
                ),
                {
                    "explicit_gap_notes": str(row.explicit_gap_notes),
                    "in_season_missing_months": str(
                        getattr(row, f"{row.sensor}_in_season_missing_months", "")
                    ),
                    "missing_months": str(
                        getattr(row, f"{row.sensor}_missing_months", "")
                    ),
                },
                "derived/analytics/ndvi_field_year_sensor_summary.csv",
            )

    # Weather calendar-year completeness.
    for row in field_year_master.itertuples(index=False):
        if not as_bool(row.weather_complete_calendar_year):
            add(
                "weather_missing_calendar_days",
                "field_year",
                str(row.field_slug),
                int(row.year),
                "",
                (
                    f"Weather has {int(row.weather_missing_days)} missing calendar day(s) "
                    f"for {row.field_slug} in {int(row.year)}."
                ),
                {"weather_missing_days": int(row.weather_missing_days)},
                "derived/integrated/field_year_master.csv",
            )

    # Crop unclassified remainder summary (one farm-level notice).
    fym = field_year_master.copy()
    unclassified = pd.to_numeric(fym["crop_unclassified_pct"], errors="coerce")
    if unclassified.notna().any():
        add(
            "crop_unclassified_remainder",
            "farm",
            "",
            "",
            "",
            (
                f"CDL composition includes an explicit unclassified remainder ranging "
                f"from {_fmt(unclassified.min(), 2)}% to {_fmt(unclassified.max(), 2)}% "
                f"across {int(unclassified.notna().sum())} field-years; crop labels are "
                "reported from the authoritative CDL composition and are not inferred from NDVI."
            ),
            {
                "min_crop_unclassified_pct": round(float(unclassified.min()), 4),
                "max_crop_unclassified_pct": round(float(unclassified.max()), 4),
                "mean_crop_unclassified_pct": round(float(unclassified.mean()), 4),
                "field_years": int(unclassified.notna().sum()),
            },
            "derived/integrated/field_year_master.csv",
        )

    # Soil AWC availability.
    for row in soil_awc_availability.itertuples(index=False):
        if not as_bool(row.awc_supported):
            add(
                "soil_property_unavailable",
                "farm",
                "",
                "",
                "",
                str(row.note),
                {
                    "soil_source": str(row.soil_source),
                    "property": str(row.property),
                    "awc_supported": False,
                    "rows_total": int(row.rows_total),
                },
                "derived/analytics/soil_awc_availability.csv",
            )

    # Soil missing values by source/property at farm level.
    for row in soil_farm_summary.itertuples(index=False):
        if int(row.missing_field_count) > 0:
            add(
                "soil_missing_fields",
                "farm",
                "",
                "",
                "",
                (
                    f"{row.soil_source} {row.property} ({row.aggregation_method}) is "
                    f"missing for {int(row.missing_field_count)} field(s): "
                    f"{row.missing_fields}."
                ),
                {
                    "soil_source": str(row.soil_source),
                    "property": str(row.property),
                    "aggregation_method": str(row.aggregation_method),
                    "missing_field_count": int(row.missing_field_count),
                    "missing_fields": str(row.missing_fields),
                },
                "derived/analytics/soil_farm_summary.csv",
            )

    # Static soil notice (farm-level, explicit).
    add(
        "soil_static_not_year_specific",
        "farm",
        "",
        "",
        "",
        (
            "All soil properties are static (not year-specific) and are reported "
            "separately by source, depth, unit, and aggregation method; no annual soil "
            "value is created or assigned to a crop year."
        ),
        {
            "soil_sources": ["ssurgo", "soilgrids_250m"],
            "soil_static_only": True,
            "annual_soil_values_included": False,
        },
        "derived/analytics/soil_farm_summary.csv",
    )

    frame = pd.DataFrame(notices)
    if frame.empty:
        return frame
    type_order = {
        name: idx
        for idx, name in enumerate(
            [
                "ndvi_missing_eligible_observations",
                "ndvi_excluded_non_ok_scenes",
                "ndvi_coverage_gap",
                "weather_missing_calendar_days",
                "crop_unclassified_remainder",
                "soil_property_unavailable",
                "soil_missing_fields",
                "soil_static_not_year_specific",
            ]
        )
    }
    frame["_type_order"] = frame["notice_type"].map(type_order).fillna(99).astype(int)
    field_order = {value: idx for idx, value in enumerate(fields)}
    frame["_field_order"] = frame["field_slug"].map(field_order).fillna(99).astype(int)
    return (
        frame.sort_values(
            ["_type_order", "_field_order", "year", "sensor", "notice"]
        )
        .drop(columns=["_type_order", "_field_order"])
        .reset_index(drop=True)
    )


def build_insights(
    config_meta: dict[str, Any],
    field_overview: pd.DataFrame,
    field_crop_rotation_history: pd.DataFrame,
    annual_crop_distribution: pd.DataFrame,
    crop_composition_summary: pd.DataFrame,
    field_year_crop_rotation: pd.DataFrame,
    weather_field_year_metrics: pd.DataFrame,
    weather_farm_year_summary: pd.DataFrame,
    weather_farm_period_summary: pd.DataFrame,
    ndvi_field_year_sensor: pd.DataFrame,
    ndvi_field_sensor: pd.DataFrame,
    ndvi_farm_year_sensor: pd.DataFrame,
    ssurgo_field_property: pd.DataFrame,
    ssurgo_drainage_farm: pd.DataFrame,
    soilgrids_0_30: pd.DataFrame,
    soil_awc_availability: pd.DataFrame,
    soil_farm_summary: pd.DataFrame,
    missing_notices: pd.DataFrame,
) -> list[dict[str, Any]]:
    """Generate descriptive, non-recommendative insights from verified metrics."""
    insights: list[dict[str, Any]] = []
    farm_name = config_meta["farm_display_name"]
    years = config_meta["years"]
    period = f"{min(years)}-{max(years)}"

    # 1. Farm overview.
    total_acres = float(field_overview["geometry_area_acres"].sum())
    total_ha = float(field_overview["geometry_area_ha"].sum())
    largest = field_overview.sort_values("geometry_area_acres", ascending=False).iloc[0]
    smallest = field_overview.sort_values("geometry_area_acres", ascending=True).iloc[0]
    median_acres = float(field_overview["geometry_area_acres"].median())
    insights.append(
        _insight(
            "farm-overview-001",
            "farm_overview",
            "farm",
            f"{farm_name} field overview",
            (
                f"{farm_name} contains {len(field_overview)} fields totaling "
                f"{_fmt(total_acres, 1)} acres ({_fmt(total_ha, 1)} hectares). Field "
                f"sizes range from {_fmt(smallest['geometry_area_acres'], 1)} acres "
                f"({smallest['field_slug']}) to {_fmt(largest['geometry_area_acres'], 1)} "
                f"acres ({largest['field_slug']}), with a median field size of "
                f"{_fmt(median_acres, 1)} acres. Crop history covers {period} "
                f"({len(field_overview)} fields x {len(years)} years = "
                f"{int(field_overview['field_years_observed'].sum())} field-years)."
            ),
            {
                "field_count": int(len(field_overview)),
                "total_area_acres": round(total_acres, 6),
                "total_area_ha": round(total_ha, 6),
                "mean_field_area_acres": round(
                    float(field_overview["geometry_area_acres"].mean()), 6
                ),
                "median_field_area_acres": round(median_acres, 6),
                "smallest_field_slug": str(smallest["field_slug"]),
                "smallest_field_area_acres": round(
                    float(smallest["geometry_area_acres"]), 6
                ),
                "largest_field_slug": str(largest["field_slug"]),
                "largest_field_area_acres": round(
                    float(largest["geometry_area_acres"]), 6
                ),
                "period": period,
            },
        )
    )

    # 2. Crop composition.
    comp_rows = crop_composition_summary.to_dict("records")
    comp_text_parts = [
        f"{row['crop_name']} in {int(row['field_year_count'])} field-years "
        f"({_fmt(row['field_year_share_pct'], 1)}% of field-years; "
        f"{_fmt(row['area_share_pct'], 1)}% of summed field-year area)"
        for row in comp_rows
    ]
    insights.append(
        _insight(
            "crop-composition-001",
            "crop_composition",
            "farm",
            "Crop composition across field-years",
            (
                f"Across the {int(crop_composition_summary['field_year_count'].sum())} "
                f"field-years in {period}, the authoritative CDL composition recorded "
                + "; ".join(comp_text_parts)
                + ". Shares count field-years and summed field-year area separately; "
                "they are not annual acreage averages."
            ),
            {
                "period": period,
                "crops": [
                    {
                        "crop_name": str(row["crop_name"]),
                        "field_year_count": int(row["field_year_count"]),
                        "field_year_share_pct": float(row["field_year_share_pct"]),
                        "area_share_pct": float(row["area_share_pct"]),
                        "unique_fields": int(row["unique_fields"]),
                    }
                    for row in comp_rows
                ],
            },
        )
    )

    # 3. Annual crop distribution, latest year and range.
    latest_year = int(max(years))
    latest = annual_crop_distribution[
        annual_crop_distribution["year"] == latest_year
    ].sort_values("field_count", ascending=False)
    latest_parts = [
        f"{row.crop_name}: {int(row.field_count)} fields ({_fmt(row.area_share_pct, 1)}% of acres)"
        for row in latest.itertuples(index=False)
    ]
    annual_lines = []
    for year in sorted(years):
        year_rows = annual_crop_distribution[annual_crop_distribution["year"] == int(year)]
        year_text = ", ".join(
            f"{row.crop_name} {int(row.field_count)} fields / {_fmt(row.area_share_pct, 1)}% of acres"
            for row in year_rows.itertuples(index=False)
        )
        annual_lines.append(f"{year}: {year_text}")
    insights.append(
        _insight(
            "crop-distribution-001",
            "crop_composition",
            "farm",
            "Annual crop distribution",
            (
                f"Annual crop distribution by field count and acreage share: "
                + "; ".join(annual_lines)
                + f". In {latest_year}, the distribution was "
                + "; ".join(latest_parts)
                + "."
            ),
            {
                "annual_distribution": [
                    {
                        "year": int(row.year),
                        "crop_name": str(row.crop_name),
                        "field_count": int(row.field_count),
                        "field_count_share_pct": float(row.field_count_share_pct),
                        "geometry_area_acres": float(row.geometry_area_acres),
                        "area_share_pct": float(row.area_share_pct),
                    }
                    for row in annual_crop_distribution.itertuples(index=False)
                ]
            },
        )
    )

    # 4. Crop rotation.
    transitions = field_year_crop_rotation[
        field_year_crop_rotation["transition_type"] != "first_observed_year"
    ]
    changed = int(as_bool_series(transitions["crop_changed_from_previous"]).sum())
    total_transitions = int(len(transitions))
    same = total_transitions - changed
    fields_with_change = int(
        field_year_crop_rotation[
            (field_year_crop_rotation["transition_type"] != "first_observed_year")
            & as_bool_series(field_year_crop_rotation["crop_changed_from_previous"])
        ]["field_slug"].nunique()
    )
    insights.append(
        _insight(
            "crop-rotation-001",
            "crop_rotation",
            "farm",
            "Observed crop rotation history",
            (
                f"Across {total_transitions} consecutive-year field transitions in "
                f"{period}, crop labels changed in {changed} transitions "
                f"({_fmt(changed / total_transitions * 100.0 if total_transitions else np.nan, 1)}%) "
                f"and remained the same in {same} transitions "
                f"({_fmt(same / total_transitions * 100.0 if total_transitions else np.nan, 1)}%). "
                f"{fields_with_change} of {len(field_overview)} fields had at least one "
                "observed crop change; the longest same-crop run in any field was "
                f"{int(field_crop_rotation_history['longest_same_crop_run'].max())} consecutive years."
            ),
            {
                "period": period,
                "consecutive_year_transitions": total_transitions,
                "crop_changed_transitions": changed,
                "same_crop_transitions": same,
                "fields_with_at_least_one_crop_change": fields_with_change,
                "field_count": int(len(field_overview)),
                "longest_same_crop_run_years": int(
                    field_crop_rotation_history["longest_same_crop_run"].max()
                ),
            },
        )
    )

    # 5. Weather period summary.
    period_row = weather_farm_period_summary.iloc[0]
    precip_period_text = (
        f"Growing-season (Apr 1-Sep 30) precipitation averaged "
        f"{_fmt(period_row['precip_total_mm_mean_of_annual_field_count_means'], 1)} mm "
        f"using the field-count mean and "
        f"{_fmt(period_row['precip_total_mm_mean_of_annual_acreage_weighted_means'], 1)} mm "
        f"using the acreage-weighted mean across {period}; GDD (base 10 C, cap 30 C) "
        f"averaged {_fmt(period_row['gdd_total_c_day_mean_of_annual_field_count_means'], 1)} "
        f"degree-days (field-count mean) and "
        f"{_fmt(period_row['gdd_total_c_day_mean_of_annual_acreage_weighted_means'], 1)} "
        f"degree-days (acreage-weighted mean)."
    )
    insights.append(
        _insight(
            "weather-period-001",
            "weather",
            "farm",
            "Weather and climate period summary",
            (
                precip_period_text
                + " Period values are the mean of annual farm summaries, with the two "
                "average definitions reported separately."
            ),
            {
                "period": period,
                "field_count": int(period_row["field_count"]),
                "field_years": int(period_row["field_years"]),
                "metrics": {
                    metric: {
                        "unit": unit,
                        "pooled_field_year_mean": float(
                            period_row[f"{metric}_pooled_field_year_mean"]
                        ),
                        "pooled_acreage_weighted_mean": float(
                            period_row[f"{metric}_pooled_acreage_weighted_mean"]
                        ),
                        "mean_of_annual_field_count_means": float(
                            period_row[f"{metric}_mean_of_annual_field_count_means"]
                        ),
                        "mean_of_annual_acreage_weighted_means": float(
                            period_row[f"{metric}_mean_of_annual_acreage_weighted_means"]
                        ),
                    }
                    for metric, _label, unit in WEATHER_METRIC_SPECS
                },
            },
        )
    )

    # 6. Weather latest year summary.
    latest_weather = weather_farm_year_summary[
        weather_farm_year_summary["year"] == latest_year
    ]
    if len(latest_weather) == 1:
        lw = latest_weather.iloc[0]
        insights.append(
            _insight(
                "weather-year-001",
                "weather",
                "farm",
                f"{latest_year} growing-season weather summary",
                (
                    f"In {latest_year}, growing-season precipitation averaged "
                    f"{_fmt(lw['precip_total_mm_field_count_mean'], 1)} mm (field-count mean) "
                    f"and {_fmt(lw['precip_total_mm_acreage_weighted_mean'], 1)} mm "
                    f"(acreage-weighted mean); mean temperature was "
                    f"{_fmt(lw['mean_temp_c_field_count_mean'], 2)} C (field-count mean) "
                    f"and {_fmt(lw['mean_temp_c_acreage_weighted_mean'], 2)} C "
                    f"(acreage-weighted mean). Recorded event-day counts averaged "
                    f"{_fmt(lw['heavy_precip_days_field_count_mean'], 1)} heavy-precipitation "
                    f"days (>=25 mm/day), {_fmt(lw['hot_days_ge_30c_field_count_mean'], 1)} "
                    f"hot days (Tmax >=30 C), {_fmt(lw['extreme_heat_days_ge_35c_field_count_mean'], 1)} "
                    f"extreme-heat days (Tmax >=35 C), and {_fmt(lw['frost_days_le_0c_field_count_mean'], 1)} "
                    "frost days (Tmin <=0 C) per field (field-count means)."
                ),
                {
                    "year": latest_year,
                    "precip_total_mm_field_count_mean": float(
                        lw["precip_total_mm_field_count_mean"]
                    ),
                    "precip_total_mm_acreage_weighted_mean": float(
                        lw["precip_total_mm_acreage_weighted_mean"]
                    ),
                    "mean_temp_c_field_count_mean": float(
                        lw["mean_temp_c_field_count_mean"]
                    ),
                    "mean_temp_c_acreage_weighted_mean": float(
                        lw["mean_temp_c_acreage_weighted_mean"]
                    ),
                    "gdd_total_c_day_field_count_mean": float(
                        lw["gdd_total_c_day_field_count_mean"]
                    ),
                    "gdd_total_c_day_acreage_weighted_mean": float(
                        lw["gdd_total_c_day_acreage_weighted_mean"]
                    ),
                    "heavy_precip_days_field_count_mean": float(
                        lw["heavy_precip_days_field_count_mean"]
                    ),
                    "hot_days_ge_30c_field_count_mean": float(
                        lw["hot_days_ge_30c_field_count_mean"]
                    ),
                    "extreme_heat_days_ge_35c_field_count_mean": float(
                        lw["extreme_heat_days_ge_35c_field_count_mean"]
                    ),
                    "frost_days_le_0c_field_count_mean": float(
                        lw["frost_days_le_0c_field_count_mean"]
                    ),
                },
            )
        )

    # 7. NDVI per sensor, per year (strictly separate).
    for sensor in sorted(ndvi_farm_year_sensor["sensor"].unique().tolist()):
        sensor_rows = ndvi_farm_year_sensor[
            ndvi_farm_year_sensor["sensor"] == sensor
        ].sort_values("year")
        year_parts = [
            f"{int(row.year)}: {_fmt(row.mean_peak_ndvi_field_count, 3)} field-count mean "
            f"({int(row.valid_field_count)}/{int(row.field_count)} fields valid)"
            for row in sensor_rows.itertuples(index=False)
        ]
        missing_text = "; ".join(
            f"{int(row.year)} missing {row.missing_fields}"
            for row in sensor_rows.itertuples(index=False)
            if str(row.missing_fields)
        )
        latest_row = sensor_rows[sensor_rows["year"] == latest_year].iloc[0]
        insights.append(
            _insight(
                f"ndvi-{sensor}-001",
                "vegetation",
                "farm",
                f"{sensor.title()} seasonal peak NDVI by year",
                (
                    f"{sensor.title()} seasonal peak mean NDVI (eligible in-season "
                    f"quality_flag=ok observations only, reported separately by sensor) "
                    f"by year: " + "; ".join(year_parts) + ". "
                    f"In {latest_year}, the acreage-weighted mean peak NDVI was "
                    f"{_fmt(latest_row.mean_peak_ndvi_acreage_weighted, 3)} across "
                    f"{int(latest_row.valid_field_count)} valid fields. "
                    + (
                        f"Missing eligible observations: {missing_text}."
                        if missing_text
                        else "No fields were missing eligible observations for this sensor."
                    )
                    + " Sentinel-2 and Landsat values are not combined, averaged together, or interpolated."
                ),
                {
                    "sensor": sensor,
                    "years": [
                        {
                            "year": int(row.year),
                            "valid_field_count": int(row.valid_field_count),
                            "missing_field_count": int(row.missing_field_count),
                            "missing_fields": str(row.missing_fields),
                            "mean_peak_ndvi_field_count": float(
                                row.mean_peak_ndvi_field_count
                            ),
                            "mean_peak_ndvi_acreage_weighted": float(
                                row.mean_peak_ndvi_acreage_weighted
                            ),
                            "mean_trend_per_30d_field_count": float(
                                row.mean_trend_per_30d_field_count
                            ),
                            "mean_trend_per_30d_acreage_weighted": float(
                                row.mean_trend_per_30d_acreage_weighted
                            ),
                        }
                        for row in sensor_rows.itertuples(index=False)
                    ],
                },
            )
        )

    # 8. Soil SSURGO weighted summary.
    ssurgo_weighted_summary = soil_farm_summary[
        soil_farm_summary["aggregation_method"]
        == "ssurgo_area_component_thickness_weighted_topsoil_top_lt_30cm"
    ].sort_values("property")
    if not ssurgo_weighted_summary.empty:
        soil_parts = [
            f"{row.property_label.split(' (')[0]} {_fmt(row.field_count_mean, 3)} {row.unit} "
            f"(field-count mean; acreage-weighted {_fmt(row.acreage_weighted_mean, 3)}; "
            f"range {_fmt(row.min_field_value, 3)}-{_fmt(row.max_field_value, 3)})"
            for row in ssurgo_weighted_summary.itertuples(index=False)
        ]
        insights.append(
            _insight(
                "soil-ssurgo-001",
                "soil",
                "farm",
                "SSURGO topsoil soil properties",
                (
                    "Static SSURGO topsoil properties (horizons with top depth <30 cm; "
                    "area/component/thickness-weighted per field; not year-specific) "
                    "across 10 fields: " + "; ".join(soil_parts) + "."
                ),
                {
                    "soil_source": "ssurgo",
                    "aggregation_method": "ssurgo_area_component_thickness_weighted_topsoil_top_lt_30cm",
                    "properties": [
                        {
                            "property": str(row.property),
                            "unit": str(row.unit),
                            "field_count_mean": float(row.field_count_mean),
                            "acreage_weighted_mean": float(row.acreage_weighted_mean),
                            "min_field_value": float(row.min_field_value),
                            "max_field_value": float(row.max_field_value),
                            "valid_field_count": int(row.valid_field_count),
                        }
                        for row in ssurgo_weighted_summary.itertuples(index=False)
                    ],
                },
            )
        )

    # 9. SoilGrids 0-30 cm summary and AWC notice.
    soilgrids_summary = soil_farm_summary[
        soil_farm_summary["aggregation_method"]
        == "soilgrids_0_30cm_fixed_interval_thickness_weighted"
    ].sort_values("property")
    if not soilgrids_summary.empty:
        soilgrids_parts = [
            f"{row.property_label.split(' (')[0]} {_fmt(row.field_count_mean, 3)} {row.unit} "
            f"(field-count mean; acreage-weighted {_fmt(row.acreage_weighted_mean, 3)})"
            for row in soilgrids_summary.itertuples(index=False)
        ]
        awc_row = soil_awc_availability[
            soil_awc_availability["soil_source"] == "soilgrids_250m"
        ].iloc[0]
        insights.append(
            _insight(
                "soil-soilgrids-001",
                "soil",
                "farm",
                "SoilGrids 0-30 cm soil properties",
                (
                    "Static SoilGrids 0-30 cm depth-weighted properties (fixed interval "
                    "weights 5/30, 10/30, 15/30 for 0-5, 5-15, 15-30 cm; not "
                    "year-specific) across 10 fields: "
                    + "; ".join(soilgrids_parts)
                    + ". "
                    + str(awc_row["note"])
                    + " SoilGrids and SSURGO values are kept separate by source, depth, "
                    "unit, and aggregation method."
                ),
                {
                    "soil_source": "soilgrids_250m",
                    "aggregation_method": "soilgrids_0_30cm_fixed_interval_thickness_weighted",
                    "awc_supported": bool(awc_row["awc_supported"]),
                    "properties": [
                        {
                            "property": str(row.property),
                            "unit": str(row.unit),
                            "field_count_mean": float(row.field_count_mean),
                            "acreage_weighted_mean": float(row.acreage_weighted_mean),
                            "min_field_value": float(row.min_field_value),
                            "max_field_value": float(row.max_field_value),
                            "valid_field_count": int(row.valid_field_count),
                        }
                        for row in soilgrids_summary.itertuples(index=False)
                    ],
                },
            )
        )

    # 10. Drainage composition.
    if not ssurgo_drainage_farm.empty:
        drainage_parts = [
            f"{row.drainage_class}: {_fmt(row.farm_area_share_component_pct, 1)}% of farm "
            f"area by SSURGO component area ({_fmt(row.component_area_acres, 1)} acres)"
            for row in ssurgo_drainage_farm.itertuples(index=False)
        ]
        insights.append(
            _insight(
                "soil-drainage-001",
                "soil",
                "farm",
                "SSURGO drainage-class composition",
                (
                    "Static SSURGO drainage-class composition across the farm: "
                    + "; ".join(drainage_parts)
                    + ". Drainage class is a descriptive SSURGO map-unit component attribute, "
                    "not an agronomic risk classification or score."
                ),
                {
                    "soil_source": "ssurgo",
                    "drainage_classes": [
                        {
                            "drainage_class": str(row.drainage_class),
                            "field_count_present": int(row.field_count_present),
                            "component_area_ha": float(row.component_area_ha),
                            "component_area_acres": float(row.component_area_acres),
                            "farm_area_share_component_pct": float(
                                row.farm_area_share_component_pct
                            ),
                        }
                        for row in ssurgo_drainage_farm.itertuples(index=False)
                    ],
                },
            )
        )

    # 11. Data coverage notice summary.
    gap_field_years = int(
        pd.to_numeric(
            field_overview["coverage_gap_field_years"], errors="coerce"
        ).sum()
    )
    insights.append(
        _insight(
            "data-coverage-001",
            "data_coverage",
            "farm",
            "Data coverage and explicit limitations",
            (
                f"Explicit field-year coverage gaps are recorded for {gap_field_years} "
                f"field-years across {len(field_overview)} fields; missing or excluded "
                f"observations remain blank and are listed in "
                f"{len(missing_notices)} missing-data notice row(s). Sentinel-2 and "
                "Landsat NDVI remain separate; SoilGrids does not provide an AWC band; "
                "all soil values are static. Automated insights are descriptive only "
                "and include no yield estimates, fertilizer or management recommendations, "
                "causal claims, agronomic risk classifications, or composite soil-health scores."
            ),
            {
                "explicit_gap_field_years": gap_field_years,
                "missing_data_notice_rows": int(len(missing_notices)),
                "limitations_count": len(config_meta.get("limitations", [])),
            },
        )
    )

    # 12. Per-field descriptive summary (one per field, combining verified metrics).
    weather_5yr = weather_field_year_metrics.groupby("field_slug").mean(
        numeric_only=True
    )
    for row in field_overview.itertuples(index=False):
        field_slug = str(row.field_slug)
        field_ndvi = ndvi_field_sensor[ndvi_field_sensor["field_slug"] == field_slug]
        sensor_parts = []
        for sensor in sorted(field_ndvi["sensor"].unique().tolist()):
            srow = field_ndvi[field_ndvi["sensor"] == sensor].iloc[0]
            missing_years = str(srow["missing_years"])
            sensor_parts.append(
                f"{sensor.title()} mean peak NDVI {_fmt(srow['mean_peak_ndvi'], 3)} "
                f"across {int(srow['years_with_eligible_observations'])} valid years"
                + (
                    f" (missing {missing_years})"
                    if missing_years
                    else ""
                )
            )
        field_weather = weather_5yr.loc[field_slug] if field_slug in weather_5yr.index else None
        field_soil_ssurgo = ssurgo_field_property[
            ssurgo_field_property["field_slug"] == field_slug
        ]
        soil_lookup = {
            str(item.property): float(item.weighted_mean)
            for item in field_soil_ssurgo.itertuples(index=False)
        }
        field_soil_sg = soilgrids_0_30[
            soilgrids_0_30["field_slug"] == field_slug
        ]
        sg_lookup = {
            str(item.property): float(item.weighted_mean_0_30cm)
            for item in field_soil_sg.itertuples(index=False)
        }
        text = (
            f"{field_slug} covers {_fmt(row.geometry_area_acres, 1)} acres "
            f"({_fmt(row.geometry_area_ha, 1)} ha). Observed crop sequence {period}: "
            f"{row.crop_sequence}. "
            f"Growing-season 5-year mean precipitation was "
            f"{_fmt(field_weather['precip_total_mm'] if field_weather is not None else np.nan, 1)} mm "
            f"and mean GDD was "
            f"{_fmt(field_weather['gdd_total_c_day'] if field_weather is not None else np.nan, 1)} degree-days "
            f"(Apr 1-Sep 30; NASA POWER grid-cell weather). "
            + "; ".join(sensor_parts)
            + ". Static SSURGO weighted topsoil pH "
            f"{_fmt(soil_lookup.get('ph_1to1_water', np.nan), 2)}, organic matter "
            f"{_fmt(soil_lookup.get('organic_matter', np.nan), 2)}%, AWC ratio "
            f"{_fmt(soil_lookup.get('available_water_capacity_ratio', np.nan), 3)} cm/cm; "
            "SoilGrids 0-30 cm depth-weighted pH "
            f"{_fmt(sg_lookup.get('ph_h2o_1to2_5', np.nan), 2)} and clay "
            f"{_fmt(sg_lookup.get('clay', np.nan), 1)}% (separate source and depth basis)."
        )
        insights.append(
            _insight(
                f"field-{field_slug}-001",
                "field_summary",
                "field",
                f"{field_slug} descriptive field summary",
                text,
                {
                    "field_slug": field_slug,
                    "geometry_area_acres": float(row.geometry_area_acres),
                    "geometry_area_ha": float(row.geometry_area_ha),
                    "crop_sequence": str(row.crop_sequence),
                    "crop_changes_count": int(row.crop_changes_count),
                    "weather_5yr_mean": {
                        metric: float(field_weather[metric])
                        if field_weather is not None and not pd.isna(field_weather[metric])
                        else None
                        for metric, _label, _unit in WEATHER_METRIC_SPECS
                    },
                    "ndvi_by_sensor": {
                        str(item.sensor): {
                            "mean_peak_ndvi": float(item.mean_peak_ndvi)
                            if not pd.isna(item.mean_peak_ndvi)
                            else None,
                            "years_with_eligible_observations": int(
                                item.years_with_eligible_observations
                            ),
                            "missing_years": str(item.missing_years),
                        }
                        for item in field_ndvi.itertuples(index=False)
                    },
                    "ssurgo_weighted_topsoil": {
                        key: (round(value, 6) if not pd.isna(value) else None)
                        for key, value in soil_lookup.items()
                    },
                    "soilgrids_0_30cm": {
                        key: (round(value, 6) if not pd.isna(value) else None)
                        for key, value in sg_lookup.items()
                    },
                },
                field_slug=field_slug,
            )
        )

    return insights


def build_farm_summary(
    config_meta: dict[str, Any],
    field_overview: pd.DataFrame,
    field_crop_rotation_history: pd.DataFrame,
    annual_crop_distribution: pd.DataFrame,
    crop_composition_summary: pd.DataFrame,
    field_year_crop_rotation: pd.DataFrame,
    weather_field_year_metrics: pd.DataFrame,
    weather_farm_year_summary: pd.DataFrame,
    weather_farm_period_summary: pd.DataFrame,
    ndvi_field_year_sensor: pd.DataFrame,
    ndvi_field_sensor: pd.DataFrame,
    ndvi_farm_year_sensor: pd.DataFrame,
    ssurgo_field_property: pd.DataFrame,
    ssurgo_drainage_farm: pd.DataFrame,
    soilgrids_0_30: pd.DataFrame,
    soil_awc_availability: pd.DataFrame,
    soil_farm_summary: pd.DataFrame,
    missing_notices: pd.DataFrame,
    farm_benchmark_averages: pd.DataFrame,
) -> dict[str, Any]:
    """Build a structured farm-level summary JSON payload."""
    total_acres = float(field_overview["geometry_area_acres"].sum())
    total_ha = float(field_overview["geometry_area_ha"].sum())
    transitions = field_year_crop_rotation[
        field_year_crop_rotation["transition_type"] != "first_observed_year"
    ]
    changed = int(as_bool_series(transitions["crop_changed_from_previous"]).sum())
    gap_field_years = int(
        pd.to_numeric(
            field_overview["coverage_gap_field_years"], errors="coerce"
        ).sum()
    )
    ndvi_quality = (
        ndvi_field_year_sensor.groupby(["sensor"], as_index=False)
        .agg(
            total_scenes=("total_scene_count", "sum"),
            in_season_scenes=("in_season_scene_count", "sum"),
            eligible_in_season=("in_season_eligible_observation_count", "sum"),
            low_valid_fraction=("in_season_low_valid_fraction_count", "sum"),
            no_valid_pixels=("in_season_no_valid_pixels_count", "sum"),
            missing_eligible_field_years=(
                "data_status",
                lambda values: int(sum(1 for value in values if value != "observed")),
            ),
        )
        .to_dict("records")
    )
    return {
        "schema_version": "1.0",
        "phase": config_meta["phase"],
        "project": config_meta["project"],
        "farm": {
            "grower_slug": config_meta["grower_slug"],
            "farm_slug": config_meta["farm_slug"],
            "farm_display_name": config_meta["farm_display_name"],
            "years": list(config_meta["years"]),
            "field_count": int(len(field_overview)),
            "field_year_count": int(len(field_year_crop_rotation)),
        },
        "definitions": config_meta["definitions"],
        "farm_overview": {
            "total_area_acres": round(total_acres, 6),
            "total_area_ha": round(total_ha, 6),
            "mean_field_area_acres": round(
                float(field_overview["geometry_area_acres"].mean()), 6
            ),
            "median_field_area_acres": round(
                float(field_overview["geometry_area_acres"].median()), 6
            ),
            "min_field_area_acres": round(
                float(field_overview["geometry_area_acres"].min()), 6
            ),
            "max_field_area_acres": round(
                float(field_overview["geometry_area_acres"].max()), 6
            ),
            "fields": [
                {
                    "field_slug": str(row.field_slug),
                    "field_registry_id": str(row.field_registry_id),
                    "geometry_area_acres": float(row.geometry_area_acres),
                    "geometry_area_ha": float(row.geometry_area_ha),
                    "area_share_of_farm_pct": float(row.area_share_of_farm_pct),
                    "crop_sequence": str(row.crop_sequence),
                    "crop_changes_count": int(row.crop_changes_count),
                    "corn_years": int(row.corn_years),
                    "soybean_years": int(row.soybean_years),
                    "coverage_gap_field_years": int(row.coverage_gap_field_years),
                }
                for row in field_overview.itertuples(index=False)
            ],
        },
        "crop": {
            "composition": crop_composition_summary.to_dict("records"),
            "annual_distribution": annual_crop_distribution.to_dict("records"),
            "rotation": {
                "consecutive_year_transitions": int(len(transitions)),
                "crop_changed_transitions": changed,
                "same_crop_transitions": int(len(transitions) - changed),
                "longest_same_crop_run_years": int(
                    field_crop_rotation_history["longest_same_crop_run"].max()
                ),
            },
        },
        "weather": {
            "period_summary": weather_farm_period_summary.iloc[0].to_dict(),
            "annual_summary": weather_farm_year_summary.to_dict("records"),
            "field_year_metric_rows": int(len(weather_field_year_metrics)),
        },
        "ndvi": {
            "sensor_separation": True,
            "no_interpolation": True,
            "quality_summary_by_sensor": ndvi_quality,
            "farm_year_sensor_summary": ndvi_farm_year_sensor.to_dict("records"),
            "field_sensor_summary": ndvi_field_sensor.to_dict("records"),
            "field_year_sensor_rows": int(len(ndvi_field_year_sensor)),
        },
        "soil": {
            "static_only": True,
            "sources_merged": False,
            "ssurgo_weighted_topsoil_farm_summary": soil_farm_summary[
                soil_farm_summary["aggregation_method"]
                == "ssurgo_area_component_thickness_weighted_topsoil_top_lt_30cm"
            ].to_dict("records"),
            "ssurgo_unweighted_topsoil_farm_summary": soil_farm_summary[
                soil_farm_summary["aggregation_method"]
                == "ssurgo_unweighted_horizon_mean_top_lt_30cm"
            ].to_dict("records"),
            "ssurgo_legacy_summary_farm_summary": soil_farm_summary[
                soil_farm_summary["aggregation_method"]
                == "ssurgo_legacy_summary_preserved"
            ].to_dict("records"),
            "ssurgo_drainage_farm_summary": ssurgo_drainage_farm.to_dict("records"),
            "soilgrids_0_30cm_farm_summary": soil_farm_summary[
                soil_farm_summary["aggregation_method"]
                == "soilgrids_0_30cm_fixed_interval_thickness_weighted"
            ].to_dict("records"),
            "awc_availability": soil_awc_availability.to_dict("records"),
        },
        "benchmarking": {
            "metric_count": int(farm_benchmark_averages["metric"].nunique()),
            "field_count": int(farm_benchmark_averages["field_count"].max())
            if not farm_benchmark_averages.empty
            else 0,
            "average_definitions_distinguished": True,
            "farm_averages": farm_benchmark_averages.to_dict("records"),
        },
        "data_coverage": {
            "explicit_gap_field_years": gap_field_years,
            "missing_data_notice_rows": int(len(missing_notices)),
            "missing_data_notice_types": (
                missing_notices["notice_type"].value_counts().sort_index().to_dict()
                if not missing_notices.empty
                else {}
            ),
            "soil_static_only": True,
            "ndvi_sensors_separate": True,
        },
        "limitations": config_meta["limitations"],
    }


def insights_to_frame(insights: list[dict[str, Any]]) -> pd.DataFrame:
    """Serialize insights to a deterministic tabular form."""
    rows = []
    for item in insights:
        row = dict(item)
        row["supporting_metrics_json"] = _json_text(item.get("supporting_metrics", {}))
        row["limitations_json"] = _json_text(item.get("limitations", []))
        row.pop("supporting_metrics", None)
        row.pop("limitations", None)
        rows.append(row)
    frame = pd.DataFrame(rows)
    ordered = [
        "insight_id",
        "category",
        "scope",
        "field_slug",
        "title",
        "text",
        "supporting_metrics_json",
        "limitations_json",
    ]
    return frame[ordered + [c for c in frame.columns if c not in ordered]]
