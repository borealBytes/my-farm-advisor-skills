"""Transparent field benchmarking with field-count and acreage-weighted averages."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .analytics_math import (
    acreage_weighted_average,
    field_count_average,
    percent_departure,
    rank_descending,
    valid_pair_count,
)
from .analytics_weather import WEATHER_METRIC_SPECS
from .config import natural_sort_key


def _metric_definition_rows(
    weather_metrics: pd.DataFrame,
    ndvi_field_year_sensor: pd.DataFrame,
    ssurgo_field_property: pd.DataFrame,
    soilgrids_0_30: pd.DataFrame,
    field_master: pd.DataFrame,
) -> list[dict[str, Any]]:
    definitions: list[dict[str, Any]] = [
        {
            "metric_group": "overview",
            "metric": "geometry_area_acres",
            "metric_label": "Field geometry area",
            "unit": "acres",
            "period": "static",
            "aggregation_method": "geometry_area",
            "source_sensor": "",
            "source_soil": "",
            "definition_note": "Field polygon area computed in EPSG:5070 and converted to acres.",
        },
        {
            "metric_group": "overview",
            "metric": "geometry_area_ha",
            "metric_label": "Field geometry area",
            "unit": "ha",
            "period": "static",
            "aggregation_method": "geometry_area",
            "source_sensor": "",
            "source_soil": "",
            "definition_note": "Field polygon area computed in EPSG:5070.",
        },
    ]
    for metric, label, unit in WEATHER_METRIC_SPECS:
        definitions.append(
            {
                "metric_group": "weather",
                "metric": f"{metric}_5yr_mean",
                "metric_label": f"{label} (5-year mean)",
                "unit": unit,
                "period": "2021-2025",
                "aggregation_method": "unweighted_mean_of_field_years",
                "source_sensor": "",
                "source_soil": "",
                "definition_note": (
                    "Mean of the field's annual growing-season (Apr 1-Sep 30) values "
                    "with valid years counted explicitly."
                ),
            }
        )
    for sensor in sorted(ndvi_field_year_sensor["sensor"].unique().tolist()):
        definitions.extend(
            [
                {
                    "metric_group": "ndvi",
                    "metric": f"{sensor}_mean_peak_ndvi_5yr",
                    "metric_label": f"{sensor.title()} mean seasonal peak NDVI (5-year mean)",
                    "unit": "NDVI index",
                    "period": "2021-2025",
                    "aggregation_method": "mean_of_valid_annual_peaks",
                    "source_sensor": sensor,
                    "source_soil": "",
                    "definition_note": (
                        "Mean of annual peak mean-NDVI values from eligible in-season "
                        "quality_flag=ok scenes for this sensor only; missing years excluded."
                    ),
                },
                {
                    "metric_group": "ndvi",
                    "metric": f"{sensor}_mean_trend_per_30d_5yr",
                    "metric_label": f"{sensor.title()} mean NDVI trend per 30 days (5-year mean)",
                    "unit": "NDVI index per 30 days",
                    "period": "2021-2025",
                    "aggregation_method": "mean_of_valid_annual_trends",
                    "source_sensor": sensor,
                    "source_soil": "",
                    "definition_note": (
                        "Mean of annual ordinary-least-squares mean-NDVI trends vs days "
                        "since Apr 1 for this sensor only; missing years excluded."
                    ),
                },
            ]
        )
    ssurgo_properties = sorted(ssurgo_field_property["property"].unique().tolist())
    for prop in ssurgo_properties:
        sample = ssurgo_field_property[ssurgo_field_property["property"] == prop].iloc[0]
        definitions.append(
            {
                "metric_group": "soil_ssurgo",
                "metric": f"ssurgo_weighted_{prop}",
                "metric_label": f"SSURGO weighted topsoil {sample['property_label']}",
                "unit": str(sample["unit"]),
                "period": "static",
                "aggregation_method": "ssurgo_area_component_thickness_weighted_topsoil_top_lt_30cm",
                "source_sensor": "",
                "source_soil": "ssurgo",
                "definition_note": (
                    "Area/component/thickness-weighted mean across SSURGO horizons with "
                    "top depth <30 cm; static property, not year-specific."
                ),
            }
        )
    soilgrids_properties = sorted(soilgrids_0_30["property"].unique().tolist())
    for prop in soilgrids_properties:
        sample = soilgrids_0_30[soilgrids_0_30["property"] == prop].iloc[0]
        definitions.append(
            {
                "metric_group": "soil_soilgrids",
                "metric": f"soilgrids_0_30cm_{prop}",
                "metric_label": f"SoilGrids 0-30 cm depth-weighted {sample['property_label']}",
                "unit": str(sample["unit"]),
                "period": "static",
                "aggregation_method": "soilgrids_0_30cm_fixed_interval_thickness_weighted",
                "source_sensor": "",
                "source_soil": "soilgrids_250m",
                "definition_note": (
                    "Fixed thickness-weighted 0-30 cm mean (5/30, 10/30, 15/30 for "
                    "0-5, 5-15, 15-30 cm); static property, not year-specific."
                ),
            }
        )
    return definitions


def build_field_benchmark_metrics(
    field_master: pd.DataFrame,
    field_year_master: pd.DataFrame,
    weather_metrics: pd.DataFrame,
    ndvi_field_year_sensor: pd.DataFrame,
    ssurgo_field_property: pd.DataFrame,
    soilgrids_0_30: pd.DataFrame,
) -> pd.DataFrame:
    """Build long-format field benchmark metrics with explicit farm baselines."""
    fields = sorted(
        field_master["field_slug"].astype(str).unique().tolist(), key=natural_sort_key
    )
    master = field_master.copy()
    master["field_slug"] = master["field_slug"].astype(str)
    master = master.set_index("field_slug")
    definitions = _metric_definition_rows(
        weather_metrics,
        ndvi_field_year_sensor,
        ssurgo_field_property,
        soilgrids_0_30,
        field_master,
    )

    # Build a field x metric value lookup with validity counts.
    values_by_metric: dict[str, dict[str, dict[str, Any]]] = {}

    def register(
        metric: str,
        field_slug: str,
        value: float,
        valid_count: int,
        total_count: int,
        missing_note: str,
    ) -> None:
        values_by_metric.setdefault(metric, {})[field_slug] = {
            "value": value,
            "valid_count": valid_count,
            "total_count": total_count,
            "missing_note": missing_note,
        }

    for field_slug in fields:
        row = master.loc[field_slug]
        register(
            "geometry_area_acres",
            field_slug,
            float(row["geometry_area_acres"]),
            1,
            1,
            "",
        )
        register(
            "geometry_area_ha",
            field_slug,
            float(row["geometry_area_ha"]),
            1,
            1,
            "",
        )

    for metric, _label, _unit in WEATHER_METRIC_SPECS:
        for field_slug in fields:
            group = weather_metrics[weather_metrics["field_slug"].astype(str) == field_slug]
            values = pd.to_numeric(group[metric], errors="coerce")
            valid = values.notna()
            register(
                f"{metric}_5yr_mean",
                field_slug,
                float(values.mean()) if valid.any() else np.nan,
                int(valid.sum()),
                int(len(group)),
                "" if valid.all() else f"missing {int((~valid).sum())} of {len(group)} years",
            )

    for sensor in sorted(ndvi_field_year_sensor["sensor"].unique().tolist()):
        for field_slug in fields:
            group = ndvi_field_year_sensor[
                (ndvi_field_year_sensor["field_slug"].astype(str) == field_slug)
                & (ndvi_field_year_sensor["sensor"].astype(str) == sensor)
            ]
            peaks = pd.to_numeric(group["peak_ndvi"], errors="coerce")
            trends = pd.to_numeric(group["ndvi_trend_per_30d"], errors="coerce")
            for suffix, series in [
                ("mean_peak_ndvi_5yr", peaks),
                ("mean_trend_per_30d_5yr", trends),
            ]:
                valid = series.notna()
                missing_years = group.loc[~valid, "year"].astype(str).tolist()
                register(
                    f"{sensor}_{suffix}",
                    field_slug,
                    float(series.mean()) if valid.any() else np.nan,
                    int(valid.sum()),
                    int(len(group)),
                    (
                        f"missing eligible observations in years: {','.join(missing_years)}"
                        if missing_years
                        else ""
                    ),
                )

    for prop in sorted(ssurgo_field_property["property"].unique().tolist()):
        subset = ssurgo_field_property[
            ssurgo_field_property["property"].astype(str) == prop
        ]
        for field_slug in fields:
            group = subset[subset["field_slug"].astype(str) == field_slug]
            value = (
                float(pd.to_numeric(group["weighted_mean"], errors="coerce").iloc[0])
                if len(group) == 1
                else np.nan
            )
            register(
                f"ssurgo_weighted_{prop}",
                field_slug,
                value,
                1 if not pd.isna(value) else 0,
                1,
                "" if not pd.isna(value) else "missing SSURGO weighted value",
            )

    for prop in sorted(soilgrids_0_30["property"].unique().tolist()):
        subset = soilgrids_0_30[soilgrids_0_30["property"].astype(str) == prop]
        for field_slug in fields:
            group = subset[subset["field_slug"].astype(str) == field_slug]
            value = (
                float(
                    pd.to_numeric(group["weighted_mean_0_30cm"], errors="coerce").iloc[0]
                )
                if len(group) == 1
                else np.nan
            )
            register(
                f"soilgrids_0_30cm_{prop}",
                field_slug,
                value,
                1 if not pd.isna(value) else 0,
                1,
                "" if not pd.isna(value) else "missing SoilGrids 0-30 cm value",
            )

    rows: list[dict[str, Any]] = []
    for definition in definitions:
        metric = definition["metric"]
        metric_values = values_by_metric.get(metric, {})
        all_values = [
            metric_values.get(field_slug, {}).get("value", np.nan) for field_slug in fields
        ]
        all_weights = [
            float(master.loc[field_slug, "geometry_area_acres"]) for field_slug in fields
        ]
        farm_field_mean = field_count_average(all_values)
        farm_acreage_mean = acreage_weighted_average(all_values, all_weights)
        farm_valid_count = valid_pair_count(all_values)
        missing_fields = sorted(
            [
                field_slug
                for field_slug in fields
                if pd.isna(metric_values.get(field_slug, {}).get("value", np.nan))
            ],
            key=natural_sort_key,
        )
        ranks = rank_descending(pd.Series(all_values))
        for idx, field_slug in enumerate(fields):
            item = metric_values.get(field_slug, {})
            value = item.get("value", np.nan)
            departure_field = (
                float(value) - farm_field_mean
                if not pd.isna(value) and not pd.isna(farm_field_mean)
                else np.nan
            )
            departure_acreage = (
                float(value) - farm_acreage_mean
                if not pd.isna(value) and not pd.isna(farm_acreage_mean)
                else np.nan
            )
            rows.append(
                {
                    "metric_group": definition["metric_group"],
                    "metric": metric,
                    "metric_label": definition["metric_label"],
                    "unit": definition["unit"],
                    "period": definition["period"],
                    "aggregation_method": definition["aggregation_method"],
                    "source_sensor": definition["source_sensor"],
                    "source_soil": definition["source_soil"],
                    "definition_note": definition["definition_note"],
                    "field_slug": field_slug,
                    "field_registry_id": str(master.loc[field_slug, "field_registry_id"]),
                    "geometry_area_ha": float(master.loc[field_slug, "geometry_area_ha"]),
                    "geometry_area_acres": float(
                        master.loc[field_slug, "geometry_area_acres"]
                    ),
                    "value": round(float(value), 6) if not pd.isna(value) else np.nan,
                    "valid_count": int(item.get("valid_count", 0)),
                    "total_count": int(item.get("total_count", 0)),
                    "missing_note": str(item.get("missing_note", "")),
                    "farm_field_count_mean": round(farm_field_mean, 6)
                    if not pd.isna(farm_field_mean)
                    else np.nan,
                    "farm_acreage_weighted_mean": round(farm_acreage_mean, 6)
                    if not pd.isna(farm_acreage_mean)
                    else np.nan,
                    "farm_field_count_valid_fields": int(farm_valid_count),
                    "farm_field_count_missing_fields": int(len(fields) - farm_valid_count),
                    "farm_missing_fields": ";".join(missing_fields),
                    "departure_from_field_count_mean": round(departure_field, 6)
                    if not pd.isna(departure_field)
                    else np.nan,
                    "departure_from_field_count_mean_pct": (
                        round(percent_departure(value, farm_field_mean), 2)
                        if not pd.isna(value) and not pd.isna(farm_field_mean)
                        else np.nan
                    ),
                    "departure_from_acreage_weighted_mean": round(departure_acreage, 6)
                    if not pd.isna(departure_acreage)
                    else np.nan,
                    "departure_from_acreage_weighted_mean_pct": (
                        round(percent_departure(value, farm_acreage_mean), 2)
                        if not pd.isna(value) and not pd.isna(farm_acreage_mean)
                        else np.nan
                    ),
                    "rank_among_fields_1_highest": ranks.iloc[idx],
                    "average_definition_note": (
                        "Farm field-count mean is the unweighted mean of valid field "
                        "values; farm acreage-weighted mean weights valid field values by "
                        "geometry_area_acres. They are reported separately and not combined."
                    ),
                }
            )
    result = pd.DataFrame(rows)
    result["_field_order"] = result["field_slug"].map(
        {value: idx for idx, value in enumerate(fields)}
    )
    metric_order = {definition["metric"]: idx for idx, definition in enumerate(definitions)}
    result["_metric_order"] = result["metric"].map(metric_order)
    return (
        result.sort_values(["_metric_order", "_field_order"])
        .drop(columns=["_field_order", "_metric_order"])
        .reset_index(drop=True)
    )


def build_farm_benchmark_averages(
    benchmark_metrics: pd.DataFrame,
) -> pd.DataFrame:
    """Summarize each benchmark metric with both average definitions."""
    rows: list[dict[str, Any]] = []
    group_columns = [
        "metric_group",
        "metric",
        "metric_label",
        "unit",
        "period",
        "aggregation_method",
        "source_sensor",
        "source_soil",
        "definition_note",
    ]
    for key, group in benchmark_metrics.groupby(group_columns, sort=False):
        record = dict(zip(group_columns, key))
        values = pd.to_numeric(group["value"], errors="coerce")
        valid = values.notna()
        record.update(
            {
                "field_count": int(len(group)),
                "valid_field_count": int(valid.sum()),
                "missing_field_count": int((~valid).sum()),
                "missing_fields": ";".join(
                    sorted(group.loc[~valid, "field_slug"].astype(str).tolist(), key=natural_sort_key)
                ),
                "field_count_mean": round(field_count_average(values), 6),
                "acreage_weighted_mean": round(
                    acreage_weighted_average(values, group["geometry_area_acres"]), 6
                ),
                "min_field_value": (
                    round(float(values.min()), 6) if valid.any() else np.nan
                ),
                "max_field_value": (
                    round(float(values.max()), 6) if valid.any() else np.nan
                ),
                "range_max_minus_min": (
                    round(float(values.max() - values.min()), 6)
                    if valid.any()
                    else np.nan
                ),
                "total_area_ha_represented": round(
                    float(group.loc[valid, "geometry_area_ha"].sum()), 6
                ),
                "total_area_acres_represented": round(
                    float(group.loc[valid, "geometry_area_acres"].sum()), 6
                ),
                "average_definition_note": (
                    "field_count_mean is unweighted across valid fields; "
                    "acreage_weighted_mean weights valid fields by geometry_area_acres."
                ),
            }
        )
        rows.append(record)
    result = pd.DataFrame(rows)
    metric_order = {
        metric: idx
        for idx, metric in enumerate(
            benchmark_metrics["metric"].drop_duplicates().tolist()
        )
    }
    result["_metric_order"] = result["metric"].map(metric_order)
    return (
        result.sort_values("_metric_order")
        .drop(columns=["_metric_order"])
        .reset_index(drop=True)
    )
