"""Weather and climate analytical metrics, event days, and comparisons."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .analytics_math import (
    acreage_weighted_average,
    as_bool_series,
    field_count_average,
    percent_departure,
    rank_descending,
    valid_pair_count,
)
from .config import natural_sort_key

WEATHER_METRIC_SPECS: list[tuple[str, str, str]] = [
    ("precip_total_mm", "Seasonal precipitation (Apr 1-Sep 30)", "mm"),
    ("mean_temp_c", "Growing-season mean temperature", "degC"),
    ("gdd_total_c_day", "Growing-season cumulative GDD (base 10, cap 30)", "degC-day"),
    ("heavy_precip_days", "Heavy precipitation days (>=25 mm/day)", "days"),
    ("hot_days_ge_30c", "Hot days (Tmax >=30 degC)", "days"),
    ("extreme_heat_days_ge_35c", "Extreme heat days (Tmax >=35 degC)", "days"),
    ("frost_days_le_0c", "Frost days (Tmin <=0 degC)", "days"),
]

EVENT_SPECS: list[dict[str, Any]] = [
    {
        "event_type": "heavy_precipitation",
        "flag_column": "heavy_precipitation",
        "value_column": "PRECTOTCORR",
        "threshold_value": 25.0,
        "threshold_operator": ">=",
        "unit": "mm/day",
        "definition_note": "PRECTOTCORR >= 25 mm/day in the growing season.",
    },
    {
        "event_type": "hot_day",
        "flag_column": "hot_day",
        "value_column": "T2M_MAX",
        "threshold_value": 30.0,
        "threshold_operator": ">=",
        "unit": "degC",
        "definition_note": (
            "T2M_MAX >= 30 degC; approved Assignment 2/3 definition includes "
            "extreme-heat days (>=35 degC)."
        ),
    },
    {
        "event_type": "extreme_heat",
        "flag_column": "extreme_heat",
        "value_column": "T2M_MAX",
        "threshold_value": 35.0,
        "threshold_operator": ">=",
        "unit": "degC",
        "definition_note": "T2M_MAX >= 35 degC in the growing season.",
    },
    {
        "event_type": "frost",
        "flag_column": "frost",
        "value_column": "T2M_MIN",
        "threshold_value": 0.0,
        "threshold_operator": "<=",
        "unit": "degC",
        "definition_note": "T2M_MIN <= 0 degC in the growing season.",
    },
]


def _first_date_for_value(
    frame: pd.DataFrame,
    value_column: str,
    target: float,
    mode: str,
) -> str | None:
    values = pd.to_numeric(frame[value_column], errors="coerce")
    if mode == "max":
        mask = values == values.max()
    else:
        mask = values == values.min()
    hits = frame.loc[mask, "date"].sort_values()
    if hits.empty:
        return None
    return str(hits.iloc[0])


def _milestone(
    frame: pd.DataFrame, threshold: float
) -> tuple[str | None, float | None]:
    hits = frame[
        pd.to_numeric(frame["gdd_cumulative_c_day"], errors="coerce") >= threshold
    ].sort_values("date")
    if hits.empty:
        return None, None
    row = hits.iloc[0]
    return str(row["date"]), round(float(row["gdd_cumulative_c_day"]), 4)


def build_weather_field_year_metrics(
    field_master: pd.DataFrame,
    field_year_master: pd.DataFrame,
    daily_weather: pd.DataFrame,
) -> pd.DataFrame:
    """Compute field-year seasonal weather metrics and field 5-year comparisons.

    Base metrics are recomputed from the validated daily weather table using
    the approved growing-season, GDD, and threshold definitions, then compared
    with the Phase 3 field-year master by validation.
    """
    weather = daily_weather.copy()
    weather["field_slug"] = weather["field_slug"].astype(str)
    weather["year"] = pd.to_numeric(weather["year"], errors="coerce").astype(int)
    weather["date"] = pd.to_datetime(weather["date"], errors="coerce").dt.strftime(
        "%Y-%m-%d"
    )
    weather["_season"] = as_bool_series(weather["in_growing_season"])
    for column in [
        "heavy_precipitation",
        "hot_day",
        "extreme_heat",
        "frost",
    ]:
        weather[f"_{column}"] = as_bool_series(weather[column])

    area = field_master.set_index(field_master["field_slug"].astype(str))[
        ["field_registry_id", "geometry_area_ha", "geometry_area_acres"]
    ]
    rows: list[dict[str, Any]] = []
    for field_slug in sorted(area.index.tolist(), key=natural_sort_key):
        field_weather = weather[weather["field_slug"] == field_slug]
        for year in sorted(field_weather["year"].unique().tolist()):
            full = field_weather[field_weather["year"] == int(year)].sort_values("date")
            season = full[full["_season"]].sort_values("date")
            if season.empty:
                raise ValueError(
                    f"Field {field_slug} {year} has no growing-season weather rows"
                )
            expected_days = (
                366
                if pd.Timestamp(year=int(year), month=1, day=1).is_leap_year
                else 365
            )
            season_days = int(len(season))
            precip_total = round(
                float(pd.to_numeric(season["PRECTOTCORR"]).sum()), 4
            )
            mean_temp = round(float(pd.to_numeric(season["T2M"]).mean()), 4)
            gdd_total = round(float(pd.to_numeric(season["gdd_c_day"]).sum()), 4)
            milestone_500_date, milestone_500_value = _milestone(season, 500.0)
            milestone_1000_date, milestone_1000_value = _milestone(season, 1000.0)
            frost_rows = season[season["_frost"]].sort_values("date")
            precip_max = float(pd.to_numeric(season["PRECTOTCORR"]).max())
            hottest_max = float(pd.to_numeric(season["T2M_MAX"]).max())
            coldest_min = float(pd.to_numeric(season["T2M_MIN"]).min())
            record: dict[str, Any] = {
                "field_slug": field_slug,
                "field_registry_id": str(area.loc[field_slug, "field_registry_id"]),
                "year": int(year),
                "geometry_area_ha": float(area.loc[field_slug, "geometry_area_ha"]),
                "geometry_area_acres": float(
                    area.loc[field_slug, "geometry_area_acres"]
                ),
                "season_start": str(season["date"].iloc[0]),
                "season_end": str(season["date"].iloc[-1]),
                "season_days": season_days,
                "precip_total_mm": precip_total,
                "mean_temp_c": mean_temp,
                "gdd_total_c_day": gdd_total,
                "heavy_precip_days": int(season["_heavy_precipitation"].sum()),
                "hot_days_ge_30c": int(season["_hot_day"].sum()),
                "extreme_heat_days_ge_35c": int(season["_extreme_heat"].sum()),
                "frost_days_le_0c": int(season["_frost"].sum()),
                "max_daily_precip_mm": round(precip_max, 4),
                "max_daily_precip_date": _first_date_for_value(
                    season, "PRECTOTCORR", precip_max, "max"
                ),
                "hottest_day_max_c": round(hottest_max, 4),
                "hottest_day_date": _first_date_for_value(
                    season, "T2M_MAX", hottest_max, "max"
                ),
                "min_temp_c": round(coldest_min, 4),
                "min_temp_date": _first_date_for_value(
                    season, "T2M_MIN", coldest_min, "min"
                ),
                "frost_first_date": (
                    str(frost_rows["date"].iloc[0]) if not frost_rows.empty else ""
                ),
                "frost_last_date": (
                    str(frost_rows["date"].iloc[-1]) if not frost_rows.empty else ""
                ),
                "gdd_milestone_500_date": milestone_500_date or "",
                "gdd_milestone_500_cumulative_c_day": milestone_500_value,
                "gdd_milestone_1000_date": milestone_1000_date or "",
                "gdd_milestone_1000_cumulative_c_day": milestone_1000_value,
                "weather_rows_full_year": int(len(full)),
                "weather_complete_calendar_year": bool(len(full) == expected_days),
                "weather_missing_days": int(expected_days - len(full)),
                "weather_source": str(full["weather_source"].iloc[0]),
            }
            rows.append(record)

    metrics = pd.DataFrame(rows)
    metrics["_field_order"] = metrics["field_slug"].map(
        {value: idx for idx, value in enumerate(sorted(area.index, key=natural_sort_key))}
    )
    metrics = (
        metrics.sort_values(["_field_order", "year"])
        .drop(columns=["_field_order"])
        .reset_index(drop=True)
    )

    # Field-level 5-year historical comparisons for each transparent metric.
    for metric, _label, _unit in WEATHER_METRIC_SPECS:
        values = pd.to_numeric(metrics[metric], errors="coerce")
        field_mean = values.groupby(metrics["field_slug"]).transform("mean")
        metrics[f"{metric}_field_5yr_mean"] = field_mean.round(4)
        metrics[f"{metric}_departure_from_field_5yr_mean"] = (values - field_mean).round(4)
        metrics[f"{metric}_departure_from_field_5yr_mean_pct"] = [
            round(percent_departure(value, mean), 2)
            if not (pd.isna(value) or pd.isna(mean))
            else np.nan
            for value, mean in zip(values, field_mean)
        ]
        metrics[f"{metric}_rank_in_field_5yr"] = (
            values.groupby(metrics["field_slug"])
            .transform(lambda series: rank_descending(series))
            .astype("Int64")
        )
    return metrics


def build_weather_historical_comparisons(
    weather_metrics: pd.DataFrame,
) -> pd.DataFrame:
    """Build long field-year-metric comparisons against field and farm means."""
    frame = weather_metrics.copy()
    # Farm same-year field-count and acreage-weighted means.
    farm_means: dict[tuple[int, str], tuple[float, float]] = {}
    for year, group in frame.groupby("year", sort=True):
        for metric, _label, _unit in WEATHER_METRIC_SPECS:
            farm_means[(int(year), metric)] = (
                field_count_average(group[metric]),
                acreage_weighted_average(group[metric], group["geometry_area_acres"]),
            )
    rows: list[dict[str, Any]] = []
    for row in frame.itertuples(index=False):
        for metric, label, unit in WEATHER_METRIC_SPECS:
            value = float(getattr(row, metric))
            field_mean = float(getattr(row, f"{metric}_field_5yr_mean"))
            field_dep = float(getattr(row, f"{metric}_departure_from_field_5yr_mean"))
            field_dep_pct = getattr(row, f"{metric}_departure_from_field_5yr_mean_pct")
            rank = getattr(row, f"{metric}_rank_in_field_5yr")
            farm_field_mean, farm_acreage_mean = farm_means[(int(row.year), metric)]
            farm_field_dep = (
                value - farm_field_mean
                if not (pd.isna(value) or pd.isna(farm_field_mean))
                else np.nan
            )
            farm_acreage_dep = (
                value - farm_acreage_mean
                if not (pd.isna(value) or pd.isna(farm_acreage_mean))
                else np.nan
            )

            def direction(departure: float) -> str:
                if pd.isna(departure):
                    return "not_available"
                if departure > 1e-9:
                    return "above"
                if departure < -1e-9:
                    return "below"
                return "equal"

            rows.append(
                {
                    "field_slug": str(row.field_slug),
                    "year": int(row.year),
                    "metric": metric,
                    "metric_label": label,
                    "unit": unit,
                    "field_value": round(value, 4),
                    "field_5yr_mean": round(field_mean, 4),
                    "departure_from_field_5yr_mean": round(field_dep, 4),
                    "departure_from_field_5yr_mean_pct": (
                        round(float(field_dep_pct), 2)
                        if not pd.isna(field_dep_pct)
                        else np.nan
                    ),
                    "field_vs_field_5yr_mean_direction": direction(field_dep),
                    "rank_in_field_5yr_1_highest": rank,
                    "farm_year_field_count_mean": round(farm_field_mean, 4),
                    "departure_from_farm_year_field_count_mean": round(
                        farm_field_dep, 4
                    ),
                    "departure_from_farm_year_field_count_mean_pct": (
                        round(percent_departure(value, farm_field_mean), 2)
                        if not pd.isna(farm_field_mean)
                        else np.nan
                    ),
                    "field_vs_farm_year_field_mean_direction": direction(farm_field_dep),
                    "farm_year_acreage_weighted_mean": round(farm_acreage_mean, 4),
                    "departure_from_farm_year_acreage_weighted_mean": round(
                        farm_acreage_dep, 4
                    ),
                    "departure_from_farm_year_acreage_weighted_mean_pct": (
                        round(percent_departure(value, farm_acreage_mean), 2)
                        if not pd.isna(farm_acreage_mean)
                        else np.nan
                    ),
                    "field_vs_farm_year_acreage_weighted_mean_direction": direction(
                        farm_acreage_dep
                    ),
                    "comparison_note": (
                        "Field departure compares the field-year value with the field's "
                        "2021-2025 mean; farm-year values are field-count and acreage-weighted "
                        "means across fields in the same year."
                    ),
                }
            )
    result = pd.DataFrame(rows)
    order = {
        value: idx
        for idx, value in enumerate(
            sorted(result["field_slug"].astype(str).unique(), key=natural_sort_key)
        )
    }
    metric_order = {metric: idx for idx, (metric, _, _) in enumerate(WEATHER_METRIC_SPECS)}
    result["_field_order"] = result["field_slug"].map(order)
    result["_metric_order"] = result["metric"].map(metric_order)
    return (
        result.sort_values(["_field_order", "year", "_metric_order"])
        .drop(columns=["_field_order", "_metric_order"])
        .reset_index(drop=True)
    )


def build_weather_event_days(
    daily_weather: pd.DataFrame,
    field_master: pd.DataFrame,
) -> pd.DataFrame:
    """List every in-season heavy-rain, hot, extreme-heat, and frost field-day."""
    weather = daily_weather.copy()
    weather["field_slug"] = weather["field_slug"].astype(str)
    weather["year"] = pd.to_numeric(weather["year"], errors="coerce").astype(int)
    weather["date"] = pd.to_datetime(weather["date"], errors="coerce").dt.strftime(
        "%Y-%m-%d"
    )
    season = weather[as_bool_series(weather["in_growing_season"])].copy()
    rows: list[dict[str, Any]] = []
    for spec in EVENT_SPECS:
        flag = as_bool_series(season[spec["flag_column"]])
        subset = season[flag].copy()
        for row in subset.itertuples(index=False):
            value = getattr(row, spec["value_column"])
            rows.append(
                {
                    "field_slug": str(row.field_slug),
                    "year": int(row.year),
                    "date": str(row.date),
                    "event_type": spec["event_type"],
                    "threshold_value": float(spec["threshold_value"]),
                    "threshold_operator": spec["threshold_operator"],
                    "unit": spec["unit"],
                    "observed_value": round(float(value), 4),
                    "in_growing_season": True,
                    "definition_note": spec["definition_note"],
                }
            )
    result = pd.DataFrame(rows)
    if result.empty:
        return result
    field_order = {
        value: idx
        for idx, value in enumerate(
            sorted(field_master["field_slug"].astype(str), key=natural_sort_key)
        )
    }
    event_order = {spec["event_type"]: idx for idx, spec in enumerate(EVENT_SPECS)}
    result["_field_order"] = result["field_slug"].map(field_order)
    result["_event_order"] = result["event_type"].map(event_order)
    return (
        result.sort_values(["_field_order", "date", "_event_order"])
        .drop(columns=["_field_order", "_event_order"])
        .reset_index(drop=True)
    )


def build_weather_farm_year_summary(
    weather_metrics: pd.DataFrame,
) -> pd.DataFrame:
    """Summarize each year with field-count and acreage-weighted averages."""
    rows: list[dict[str, Any]] = []
    for year, group in weather_metrics.groupby("year", sort=True):
        record: dict[str, Any] = {
            "year": int(year),
            "field_count": int(len(group)),
            "total_area_ha": round(float(group["geometry_area_ha"].sum()), 6),
            "total_area_acres": round(float(group["geometry_area_acres"].sum()), 6),
        }
        for metric, _label, _unit in WEATHER_METRIC_SPECS:
            values = pd.to_numeric(group[metric], errors="coerce")
            record[f"{metric}_field_count_mean"] = round(
                field_count_average(values), 4
            )
            record[f"{metric}_acreage_weighted_mean"] = round(
                acreage_weighted_average(values, group["geometry_area_acres"]), 4
            )
            record[f"{metric}_min"] = round(float(values.min()), 4)
            record[f"{metric}_max"] = round(float(values.max()), 4)
            record[f"{metric}_valid_field_count"] = int(valid_pair_count(values))
        rows.append(record)
    frame = pd.DataFrame(rows).sort_values("year").reset_index(drop=True)
    # Period means are the mean of annual field-count means and annual
    # acreage-weighted means across the 5 years.
    for metric, _label, _unit in WEATHER_METRIC_SPECS:
        field_mean_period = float(
            pd.to_numeric(frame[f"{metric}_field_count_mean"]).mean()
        )
        acreage_mean_period = float(
            pd.to_numeric(frame[f"{metric}_acreage_weighted_mean"]).mean()
        )
        frame[f"{metric}_field_count_mean_departure_from_period_mean"] = (
            pd.to_numeric(frame[f"{metric}_field_count_mean"]) - field_mean_period
        ).round(4)
        frame[f"{metric}_acreage_weighted_mean_departure_from_period_mean"] = (
            pd.to_numeric(frame[f"{metric}_acreage_weighted_mean"]) - acreage_mean_period
        ).round(4)
        frame[f"{metric}_rank_in_period_field_count_mean"] = rank_descending(
            frame[f"{metric}_field_count_mean"]
        )
        frame[f"{metric}_rank_in_period_acreage_weighted_mean"] = rank_descending(
            frame[f"{metric}_acreage_weighted_mean"]
        )
    return frame


def build_weather_farm_period_summary(
    weather_metrics: pd.DataFrame,
    farm_year_summary: pd.DataFrame,
) -> pd.DataFrame:
    """Build a one-row period summary distinguishing average methods."""
    record: dict[str, Any] = {
        "field_count": int(weather_metrics["field_slug"].nunique()),
        "field_years": int(len(weather_metrics)),
        "first_year": int(weather_metrics["year"].min()),
        "last_year": int(weather_metrics["year"].max()),
        "unique_fields_area_ha": round(
            float(weather_metrics.drop_duplicates("field_slug")["geometry_area_ha"].sum()),
            6,
        ),
        "unique_fields_area_acres": round(
            float(
                weather_metrics.drop_duplicates("field_slug")["geometry_area_acres"].sum()
            ),
            6,
        ),
        "field_year_area_ha_sum": round(
            float(weather_metrics["geometry_area_ha"].sum()), 6
        ),
        "field_year_area_acres_sum": round(
            float(weather_metrics["geometry_area_acres"].sum()), 6
        ),
    }
    for metric, _label, _unit in WEATHER_METRIC_SPECS:
        values = pd.to_numeric(weather_metrics[metric], errors="coerce")
        record[f"{metric}_pooled_field_year_mean"] = round(
            field_count_average(values), 4
        )
        record[f"{metric}_pooled_acreage_weighted_mean"] = round(
            acreage_weighted_average(values, weather_metrics["geometry_area_acres"]), 4
        )
        record[f"{metric}_mean_of_annual_field_count_means"] = round(
            float(pd.to_numeric(farm_year_summary[f"{metric}_field_count_mean"]).mean()), 4
        )
        record[f"{metric}_mean_of_annual_acreage_weighted_means"] = round(
            float(
                pd.to_numeric(
                    farm_year_summary[f"{metric}_acreage_weighted_mean"]
                ).mean()
            ),
            4,
        )
        record[f"{metric}_min"] = round(float(values.min()), 4)
        record[f"{metric}_max"] = round(float(values.max()), 4)
        record[f"{metric}_valid_field_year_count"] = int(valid_pair_count(values))
    return pd.DataFrame([record])
