"""NDVI and vegetation-monitoring analytics with strict sensor separation."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .analytics_math import (
    acreage_weighted_average,
    as_bool,
    as_bool_series,
    field_count_average,
    linear_trend,
    percent_departure,
    rank_descending,
    valid_pair_count,
)
from .config import natural_sort_key

SENSORS: tuple[str, ...] = ("sentinel", "landsat")
SENSOR_DISPLAY = {"sentinel": "Sentinel-2", "landsat": "Landsat"}

SENSOR_COVERAGE_COLUMNS: tuple[str, ...] = (
    "year_status",
    "coverage_status",
    "scene_count",
    "in_season_scene_count",
    "in_season_eligible_scene_count",
    "in_season_low_quality_scene_count",
    "in_season_no_valid_scene_count",
    "coverage_months",
    "missing_months",
    "in_season_missing_months",
    "in_season_coverage_gap",
    "min_valid_fraction_threshold",
    "min_valid_fraction_eligible",
    "min_valid_fraction_all_in_season",
    "scene_dates",
)


def _field_order(fields: list[str]) -> dict[str, int]:
    return {value: idx for idx, value in enumerate(sorted(fields, key=natural_sort_key))}


def _observation_frame(ndvi_observations: pd.DataFrame) -> pd.DataFrame:
    frame = ndvi_observations.copy()
    frame["field_slug"] = frame["field_slug"].astype(str)
    frame["sensor"] = frame["sensor"].astype(str)
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce").astype(int)
    frame["scene_date"] = pd.to_datetime(
        frame["scene_date"], errors="coerce"
    ).dt.strftime("%Y-%m-%d")
    frame["in_season_parsed"] = as_bool_series(frame["in_growing_season"])
    frame["quality_flag"] = frame["quality_flag"].astype(str)
    frame["eligible_parsed"] = frame["in_season_parsed"] & (frame["quality_flag"] == "ok")
    for column in ["mean_ndvi", "valid_fraction", "valid_pixels", "field_pixels"]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["days_since_apr1"] = (
        pd.to_datetime(frame["scene_date"]) - pd.to_datetime(
            frame["year"].astype(str) + "-04-01"
        )
    ).dt.days.astype(float)
    return frame


def _sensor_summary_from_observations(
    observations: pd.DataFrame,
    field_slug: str,
    year: int,
    sensor: str,
    change_threshold: float,
) -> dict[str, Any]:
    field_year = observations[
        (observations["field_slug"] == field_slug)
        & (observations["year"] == int(year))
        & (observations["sensor"] == sensor)
    ].sort_values("scene_date")
    in_season = field_year[field_year["in_season_parsed"]]
    eligible = in_season[in_season["eligible_parsed"]].sort_values("scene_date")
    outside = field_year[~field_year["in_season_parsed"]]

    record: dict[str, Any] = {
        "field_slug": field_slug,
        "year": int(year),
        "sensor": sensor,
        "sensor_display_name": SENSOR_DISPLAY.get(sensor, sensor),
        "total_scene_count": int(len(field_year)),
        "outside_season_scene_count": int(len(outside)),
        "in_season_scene_count": int(len(in_season)),
        "in_season_eligible_observation_count": int(len(eligible)),
        "in_season_low_valid_fraction_count": int(
            (in_season["quality_flag"] == "low_valid_fraction").sum()
        ),
        "in_season_no_valid_pixels_count": int(
            (in_season["quality_flag"] == "no_valid_pixels").sum()
        ),
        "in_season_non_ok_count": int((~in_season["eligible_parsed"]).sum()),
    }
    if eligible.empty:
        record.update(
            {
                "data_status": "no_eligible_in_season_observations",
                "first_eligible_date": "",
                "last_eligible_date": "",
                "first_eligible_ndvi": np.nan,
                "last_eligible_ndvi": np.nan,
                "mean_eligible_ndvi": np.nan,
                "min_eligible_ndvi": np.nan,
                "max_eligible_ndvi": np.nan,
                "peak_ndvi": np.nan,
                "peak_date": "",
                "min_to_peak_gain": np.nan,
                "ndvi_trend_per_30d": np.nan,
                "ndvi_trend_r2": np.nan,
                "ndvi_trend_n": 0,
                "increase_events": 0,
                "decline_events": 0,
                "stable_events": 0,
                "baseline_observations": 0,
                "largest_increase": np.nan,
                "largest_decline": np.nan,
                "missing_peak_reason": "no_eligible_in_season_observations",
            }
        )
        return record

    peak_value = float(eligible["mean_ndvi"].max())
    peak_date = str(
        eligible.loc[eligible["mean_ndvi"] == peak_value, "scene_date"].sort_values().iloc[0]
    )
    slope, r_squared, trend_n = linear_trend(
        eligible["days_since_apr1"], eligible["mean_ndvi"]
    )

    # Recompute consecutive-change sequence from eligible observations only.
    deltas = eligible["mean_ndvi"].diff()
    change_types: list[str] = []
    for position, delta in enumerate(deltas.tolist()):
        if position == 0 or pd.isna(delta):
            change_types.append("baseline")
        elif delta > change_threshold:
            change_types.append("increase")
        elif delta < -change_threshold:
            change_types.append("decline")
        else:
            change_types.append("stable")
    increase_events = int(sum(1 for item in change_types if item == "increase"))
    decline_events = int(sum(1 for item in change_types if item == "decline"))
    stable_events = int(sum(1 for item in change_types if item == "stable"))
    baseline_observations = int(sum(1 for item in change_types if item == "baseline"))
    valid_deltas = deltas.dropna()
    largest_increase = (
        float(valid_deltas.max())
        if not valid_deltas.empty and float(valid_deltas.max()) > 0
        else np.nan
    )
    largest_decline = (
        float(valid_deltas.min())
        if not valid_deltas.empty and float(valid_deltas.min()) < 0
        else np.nan
    )
    first_ndvi = float(eligible["mean_ndvi"].iloc[0])
    record.update(
        {
            "data_status": "observed",
            "first_eligible_date": str(eligible["scene_date"].iloc[0]),
            "last_eligible_date": str(eligible["scene_date"].iloc[-1]),
            "first_eligible_ndvi": round(first_ndvi, 6),
            "last_eligible_ndvi": round(float(eligible["mean_ndvi"].iloc[-1]), 6),
            "mean_eligible_ndvi": round(float(eligible["mean_ndvi"].mean()), 6),
            "min_eligible_ndvi": round(float(eligible["mean_ndvi"].min()), 6),
            "max_eligible_ndvi": round(peak_value, 6),
            "peak_ndvi": round(peak_value, 6),
            "peak_date": peak_date,
            "min_to_peak_gain": round(
                peak_value - float(eligible["mean_ndvi"].min()), 6
            ),
            "ndvi_trend_per_30d": (
                round(slope, 6) if not np.isnan(slope) else np.nan
            ),
            "ndvi_trend_r2": (
                round(r_squared, 6) if not np.isnan(r_squared) else np.nan
            ),
            "ndvi_trend_n": int(trend_n),
            "increase_events": increase_events,
            "decline_events": decline_events,
            "stable_events": stable_events,
            "baseline_observations": baseline_observations,
            "largest_increase": (
                round(largest_increase, 6) if not np.isnan(largest_increase) else np.nan
            ),
            "largest_decline": (
                round(largest_decline, 6) if not np.isnan(largest_decline) else np.nan
            ),
            "missing_peak_reason": "",
        }
    )
    return record


def build_ndvi_field_year_sensor_summary(
    field_master: pd.DataFrame,
    field_year_master: pd.DataFrame,
    ndvi_observations: pd.DataFrame,
    change_threshold: float = 0.05,
) -> pd.DataFrame:
    """Build one row per field-year-sensor, preserving all coverage flags."""
    observations = _observation_frame(ndvi_observations)
    fields = sorted(
        field_master["field_slug"].astype(str).unique().tolist(), key=natural_sort_key
    )
    years = sorted(
        pd.to_numeric(field_year_master["year"], errors="coerce").astype(int).unique().tolist()
    )
    fym = field_year_master.copy()
    fym["field_slug"] = fym["field_slug"].astype(str)
    fym["year"] = pd.to_numeric(fym["year"], errors="coerce").astype(int)
    area = field_master.set_index(field_master["field_slug"].astype(str))[
        ["field_registry_id", "geometry_area_ha", "geometry_area_acres"]
    ]

    rows: list[dict[str, Any]] = []
    for field_slug in fields:
        for year in years:
            master_row = fym[
                (fym["field_slug"] == field_slug) & (fym["year"] == int(year))
            ]
            if len(master_row) != 1:
                raise ValueError(
                    f"Expected one field-year master row for {field_slug} {year}"
                )
            master = master_row.iloc[0]
            for sensor in SENSORS:
                record = _sensor_summary_from_observations(
                    observations, field_slug, int(year), sensor, change_threshold
                )
                record.update(
                    {
                        "field_registry_id": str(
                            area.loc[field_slug, "field_registry_id"]
                        ),
                        "crop_name": str(master["crop_name"]),
                        "geometry_area_ha": float(
                            area.loc[field_slug, "geometry_area_ha"]
                        ),
                        "geometry_area_acres": float(
                            area.loc[field_slug, "geometry_area_acres"]
                        ),
                        "has_explicit_gap": as_bool(master["has_explicit_gap"]),
                        "explicit_gap_notes": str(master["explicit_gap_notes"]),
                        f"{sensor}_phase3_peak_ndvi": (
                            float(master[f"{sensor}_peak_ndvi"])
                            if not pd.isna(master[f"{sensor}_peak_ndvi"])
                            else np.nan
                        ),
                        f"{sensor}_phase3_peak_date": (
                            str(master[f"{sensor}_peak_date"])
                            if not pd.isna(master[f"{sensor}_peak_date"])
                            else ""
                        ),
                    }
                )
                for column in SENSOR_COVERAGE_COLUMNS:
                    value = master.get(f"{sensor}_{column}", np.nan)
                    if column in {"coverage_months", "missing_months", "in_season_missing_months", "scene_dates"}:
                        value = "" if pd.isna(value) else str(value)
                    elif column == "in_season_coverage_gap":
                        value = as_bool(value)
                    elif column in {"scene_count", "in_season_scene_count", "in_season_eligible_scene_count", "in_season_low_quality_scene_count", "in_season_no_valid_scene_count"}:
                        value = int(value) if not pd.isna(value) else 0
                    record[f"{sensor}_{column}"] = value
                # Prefer the exact Phase 3 coverage status field names without
                # dropping the sensor prefix, so both sensors remain explicit.
                rows.append(record)
    frame = pd.DataFrame(rows)
    frame["_field_order"] = frame["field_slug"].map(_field_order(fields))
    frame["_sensor_order"] = frame["sensor"].map(
        {sensor: idx for idx, sensor in enumerate(SENSORS)}
    )
    frame = (
        frame.sort_values(["_field_order", "year", "_sensor_order"])
        .drop(columns=["_field_order", "_sensor_order"])
        .reset_index(drop=True)
    )
    ordered = [
        "field_slug",
        "field_registry_id",
        "year",
        "crop_name",
        "sensor",
        "sensor_display_name",
        "geometry_area_ha",
        "geometry_area_acres",
        "data_status",
        "missing_peak_reason",
        "total_scene_count",
        "outside_season_scene_count",
        "in_season_scene_count",
        "in_season_eligible_observation_count",
        "in_season_low_valid_fraction_count",
        "in_season_no_valid_pixels_count",
        "in_season_non_ok_count",
        "first_eligible_date",
        "last_eligible_date",
        "first_eligible_ndvi",
        "last_eligible_ndvi",
        "mean_eligible_ndvi",
        "min_eligible_ndvi",
        "max_eligible_ndvi",
        "peak_ndvi",
        "peak_date",
        "min_to_peak_gain",
        "ndvi_trend_per_30d",
        "ndvi_trend_r2",
        "ndvi_trend_n",
        "increase_events",
        "decline_events",
        "stable_events",
        "baseline_observations",
        "largest_increase",
        "largest_decline",
        "has_explicit_gap",
        "explicit_gap_notes",
    ]
    coverage_columns = [
        f"{sensor}_{column}" for sensor in SENSORS for column in SENSOR_COVERAGE_COLUMNS
    ]
    phase3_columns = [
        column
        for sensor in SENSORS
        for column in (
            f"{sensor}_phase3_peak_ndvi",
            f"{sensor}_phase3_peak_date",
        )
    ]
    remaining = [
        column
        for column in frame.columns
        if column not in ordered + coverage_columns + phase3_columns
    ]
    return frame[ordered + coverage_columns + phase3_columns + remaining]


def build_ndvi_consecutive_changes(
    ndvi_observations: pd.DataFrame,
    change_threshold: float = 0.05,
) -> pd.DataFrame:
    """Preserve every observation with explicit change-detection eligibility.

    Non-eligible observations retain blank deltas/change types rather than
    being interpolated or treated as zero.
    """
    observations = _observation_frame(ndvi_observations)
    observations["ndvi_delta_phase3"] = pd.to_numeric(
        observations["ndvi_delta"], errors="coerce"
    )
    observations["change_type_phase3"] = observations["change_type"].astype(str)
    observations["is_peak_phase3"] = as_bool_series(observations["is_peak"])
    records: list[dict[str, Any]] = []
    for (field_slug, year, sensor), group in observations.groupby(
        ["field_slug", "year", "sensor"], sort=False
    ):
        ordered = group.sort_values("scene_date")
        eligible = ordered[ordered["eligible_parsed"]].sort_values("scene_date")
        eligible_dates = eligible["scene_date"].tolist()
        eligible_ndvi = eligible["mean_ndvi"].tolist()
        position_by_date = {
            date: idx for idx, date in enumerate(eligible_dates)
        }
        for row in ordered.itertuples(index=False):
            is_eligible = bool(row.eligible_parsed)
            if not is_eligible:
                previous_date = ""
                previous_ndvi = np.nan
                delta = np.nan
                change_type = "not_eligible"
                is_peak = False
            else:
                position = position_by_date[str(row.scene_date)]
                if position == 0:
                    previous_date = ""
                    previous_ndvi = np.nan
                    delta = np.nan
                    change_type = "baseline"
                else:
                    previous_date = eligible_dates[position - 1]
                    previous_ndvi = float(eligible_ndvi[position - 1])
                    delta = float(row.mean_ndvi) - previous_ndvi
                    if delta > change_threshold:
                        change_type = "increase"
                    elif delta < -change_threshold:
                        change_type = "decline"
                    else:
                        change_type = "stable"
                peak_value = max(eligible_ndvi) if eligible_ndvi else np.nan
                is_peak = bool(
                    not pd.isna(row.mean_ndvi)
                    and not pd.isna(peak_value)
                    and float(row.mean_ndvi) == float(peak_value)
                )
            records.append(
                {
                    "field_slug": str(row.field_slug),
                    "year": int(row.year),
                    "sensor": str(row.sensor),
                    "sensor_display_name": SENSOR_DISPLAY.get(str(row.sensor), str(row.sensor)),
                    "scene_date": str(row.scene_date),
                    "scene_id": str(row.scene_id),
                    "in_growing_season": bool(row.in_season_parsed),
                    "quality_flag": str(row.quality_flag),
                    "meets_min_valid_fraction": bool(row.meets_min_valid_fraction),
                    "valid_pixels": int(row.valid_pixels) if not pd.isna(row.valid_pixels) else 0,
                    "field_pixels": int(row.field_pixels) if not pd.isna(row.field_pixels) else 0,
                    "valid_fraction": round(float(row.valid_fraction), 6)
                    if not pd.isna(row.valid_fraction)
                    else np.nan,
                    "mean_ndvi": round(float(row.mean_ndvi), 6)
                    if not pd.isna(row.mean_ndvi)
                    else np.nan,
                    "eligible_for_change_detection": is_eligible,
                    "previous_eligible_scene_date": previous_date,
                    "previous_eligible_ndvi": (
                        round(previous_ndvi, 6)
                        if not pd.isna(previous_ndvi)
                        else np.nan
                    ),
                    "ndvi_delta": round(delta, 6) if not pd.isna(delta) else np.nan,
                    "change_type": change_type,
                    "change_threshold": float(change_threshold),
                    "is_peak": is_peak,
                    "phase3_ndvi_delta": (
                        round(float(row.ndvi_delta_phase3), 6)
                        if not pd.isna(row.ndvi_delta_phase3)
                        else np.nan
                    ),
                    "phase3_change_type": str(row.change_type_phase3),
                    "phase3_is_peak": bool(row.is_peak_phase3),
                    "missing_change_reason": (
                        ""
                        if is_eligible
                        else (
                            "outside_growing_season"
                            if not bool(row.in_season_parsed)
                            else f"quality_flag:{row.quality_flag}"
                        )
                    ),
                }
            )
    frame = pd.DataFrame(records)
    fields = sorted(frame["field_slug"].unique().tolist(), key=natural_sort_key)
    frame["_field_order"] = frame["field_slug"].map(_field_order(fields))
    frame["_sensor_order"] = frame["sensor"].map(
        {sensor: idx for idx, sensor in enumerate(SENSORS)}
    )
    return (
        frame.sort_values(["_field_order", "year", "_sensor_order", "scene_date"])
        .drop(columns=["_field_order", "_sensor_order"])
        .reset_index(drop=True)
    )


def build_ndvi_field_sensor_summary(
    field_year_sensor: pd.DataFrame,
) -> pd.DataFrame:
    """Summarize each field and sensor across the configured years."""
    rows: list[dict[str, Any]] = []
    for (field_slug, sensor), group in field_year_sensor.groupby(
        ["field_slug", "sensor"], sort=False
    ):
        group = group.sort_values("year")
        observed = group[group["data_status"] == "observed"]
        peaks = pd.to_numeric(observed["peak_ndvi"], errors="coerce")
        trends = pd.to_numeric(observed["ndvi_trend_per_30d"], errors="coerce")
        rows.append(
            {
                "field_slug": str(field_slug),
                "field_registry_id": str(group["field_registry_id"].iloc[0]),
                "sensor": str(sensor),
                "sensor_display_name": SENSOR_DISPLAY.get(str(sensor), str(sensor)),
                "geometry_area_ha": float(group["geometry_area_ha"].iloc[0]),
                "geometry_area_acres": float(group["geometry_area_acres"].iloc[0]),
                "years_covered": ";".join(str(int(year)) for year in group["year"]),
                "years_with_eligible_observations": int(len(observed)),
                "years_missing_eligible_observations": int(len(group) - len(observed)),
                "missing_years": ";".join(
                    str(int(year))
                    for year in group.loc[
                        group["data_status"] != "observed", "year"
                    ].tolist()
                ),
                "total_scene_count": int(pd.to_numeric(group["total_scene_count"]).sum()),
                "total_in_season_scene_count": int(
                    pd.to_numeric(group["in_season_scene_count"]).sum()
                ),
                "total_in_season_eligible_observations": int(
                    pd.to_numeric(group["in_season_eligible_observation_count"]).sum()
                ),
                "total_in_season_low_valid_fraction": int(
                    pd.to_numeric(group["in_season_low_valid_fraction_count"]).sum()
                ),
                "total_in_season_no_valid_pixels": int(
                    pd.to_numeric(group["in_season_no_valid_pixels_count"]).sum()
                ),
                "coverage_gap_years": int(
                    as_bool_series(group["has_explicit_gap"]).sum()
                ),
                "mean_peak_ndvi": (
                    round(float(peaks.mean()), 6) if not peaks.empty else np.nan
                ),
                "min_peak_ndvi": (
                    round(float(peaks.min()), 6) if not peaks.empty else np.nan
                ),
                "max_peak_ndvi": (
                    round(float(peaks.max()), 6) if not peaks.empty else np.nan
                ),
                "latest_year": int(group["year"].max()),
                "latest_year_peak_ndvi": (
                    round(float(group.iloc[-1]["peak_ndvi"]), 6)
                    if not pd.isna(group.iloc[-1]["peak_ndvi"])
                    else np.nan
                ),
                "mean_trend_per_30d": (
                    round(float(trends.mean()), 6) if not trends.empty else np.nan
                ),
                "positive_trend_years": int((trends > 0).sum()),
                "negative_trend_years": int((trends < 0).sum()),
            }
        )
    frame = pd.DataFrame(rows)
    fields = sorted(frame["field_slug"].unique().tolist(), key=natural_sort_key)
    frame["_field_order"] = frame["field_slug"].map(_field_order(fields))
    frame["_sensor_order"] = frame["sensor"].map(
        {sensor: idx for idx, sensor in enumerate(SENSORS)}
    )
    return (
        frame.sort_values(["_field_order", "_sensor_order"])
        .drop(columns=["_field_order", "_sensor_order"])
        .reset_index(drop=True)
    )


def build_ndvi_farm_year_sensor_summary(
    field_year_sensor: pd.DataFrame,
) -> pd.DataFrame:
    """Farm-level annual NDVI summaries per sensor with both average methods."""
    rows: list[dict[str, Any]] = []
    for (year, sensor), group in field_year_sensor.groupby(["year", "sensor"], sort=True):
        peaks = pd.to_numeric(group["peak_ndvi"], errors="coerce")
        trends = pd.to_numeric(group["ndvi_trend_per_30d"], errors="coerce")
        observed = group[group["data_status"] == "observed"]
        missing_fields = group.loc[
            group["data_status"] != "observed", "field_slug"
        ].tolist()
        rows.append(
            {
                "year": int(year),
                "sensor": str(sensor),
                "sensor_display_name": SENSOR_DISPLAY.get(str(sensor), str(sensor)),
                "field_count": int(len(group)),
                "valid_field_count": int(valid_pair_count(peaks)),
                "missing_field_count": int(len(group) - valid_pair_count(peaks)),
                "missing_fields": ";".join(
                    sorted(missing_fields, key=natural_sort_key)
                ),
                "total_area_ha": round(float(group["geometry_area_ha"].sum()), 6),
                "total_area_acres": round(float(group["geometry_area_acres"].sum()), 6),
                "mean_peak_ndvi_field_count": round(
                    field_count_average(peaks), 6
                ),
                "mean_peak_ndvi_acreage_weighted": round(
                    acreage_weighted_average(peaks, group["geometry_area_acres"]), 6
                ),
                "min_peak_ndvi": (
                    round(float(peaks.min()), 6) if peaks.notna().any() else np.nan
                ),
                "max_peak_ndvi": (
                    round(float(peaks.max()), 6) if peaks.notna().any() else np.nan
                ),
                "mean_trend_per_30d_field_count": round(
                    field_count_average(trends), 6
                ),
                "mean_trend_per_30d_acreage_weighted": round(
                    acreage_weighted_average(trends, group["geometry_area_acres"]), 6
                ),
                "total_in_season_eligible_observations": int(
                    pd.to_numeric(group["in_season_eligible_observation_count"]).sum()
                ),
                "coverage_gap_field_count": int(
                    as_bool_series(group["has_explicit_gap"]).sum()
                ),
                "valid_fields_with_eligible_observations": ";".join(
                    sorted(observed["field_slug"].tolist(), key=natural_sort_key)
                ),
            }
        )
    frame = pd.DataFrame(rows)
    frame["_sensor_order"] = frame["sensor"].map(
        {sensor: idx for idx, sensor in enumerate(SENSORS)}
    )
    return (
        frame.sort_values(["year", "_sensor_order"])
        .drop(columns=["_sensor_order"])
        .reset_index(drop=True)
    )


def build_ndvi_historical_comparisons(
    field_year_sensor: pd.DataFrame,
) -> pd.DataFrame:
    """Compare each field-year-sensor peak and trend with field/farm baselines."""
    frame = field_year_sensor.copy()
    farm_means: dict[tuple[int, str], tuple[float, float]] = {}
    for (year, sensor), group in frame.groupby(["year", "sensor"], sort=True):
        farm_means[(int(year), str(sensor))] = (
            field_count_average(group["peak_ndvi"]),
            acreage_weighted_average(group["peak_ndvi"], group["geometry_area_acres"]),
        )
    for column in ["peak_ndvi", "ndvi_trend_per_30d"]:
        values = pd.to_numeric(frame[column], errors="coerce")
        field_mean = values.groupby(frame["field_slug"]).transform("mean")
        field_sensor_mean = values.groupby(
            [frame["field_slug"], frame["sensor"]]
        ).transform("mean")
        frame[f"{column}_field_5yr_mean"] = field_sensor_mean.round(6)
        frame[f"{column}_departure_from_field_5yr_mean"] = (
            values - field_sensor_mean
        ).round(6)
        frame[f"{column}_departure_from_field_5yr_mean_pct"] = [
            round(percent_departure(value, mean), 2)
            if not (pd.isna(value) or pd.isna(mean))
            else np.nan
            for value, mean in zip(values, field_sensor_mean)
        ]
        frame[f"{column}_rank_in_field_5yr"] = (
            values.groupby([frame["field_slug"], frame["sensor"]])
            .transform(lambda series: rank_descending(series))
            .astype("Int64")
        )
    rows: list[dict[str, Any]] = []
    for row in frame.itertuples(index=False):
        key = (int(row.year), str(row.sensor))
        farm_field_mean, farm_acreage_mean = farm_means[key]
        peak = float(row.peak_ndvi) if not pd.isna(row.peak_ndvi) else np.nan
        trend = (
            float(row.ndvi_trend_per_30d)
            if not pd.isna(row.ndvi_trend_per_30d)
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

        peak_field_dep = (
            peak - float(row.peak_ndvi_field_5yr_mean)
            if not pd.isna(peak) and not pd.isna(row.peak_ndvi_field_5yr_mean)
            else np.nan
        )
        peak_farm_field_dep = (
            peak - farm_field_mean
            if not pd.isna(peak) and not pd.isna(farm_field_mean)
            else np.nan
        )
        peak_farm_acreage_dep = (
            peak - farm_acreage_mean
            if not pd.isna(peak) and not pd.isna(farm_acreage_mean)
            else np.nan
        )
        trend_field_dep = (
            trend - float(row.ndvi_trend_per_30d_field_5yr_mean)
            if not pd.isna(trend)
            and not pd.isna(row.ndvi_trend_per_30d_field_5yr_mean)
            else np.nan
        )
        rows.append(
            {
                "field_slug": str(row.field_slug),
                "year": int(row.year),
                "sensor": str(row.sensor),
                "sensor_display_name": str(row.sensor_display_name),
                "crop_name": str(row.crop_name),
                "geometry_area_ha": float(row.geometry_area_ha),
                "geometry_area_acres": float(row.geometry_area_acres),
                "data_status": str(row.data_status),
                "missing_peak_reason": str(row.missing_peak_reason),
                "peak_ndvi": round(peak, 6) if not pd.isna(peak) else np.nan,
                "peak_date": str(row.peak_date),
                "peak_ndvi_field_5yr_mean": round(
                    float(row.peak_ndvi_field_5yr_mean), 6
                )
                if not pd.isna(row.peak_ndvi_field_5yr_mean)
                else np.nan,
                "peak_ndvi_departure_from_field_5yr_mean": (
                    round(peak_field_dep, 6) if not pd.isna(peak_field_dep) else np.nan
                ),
                "peak_ndvi_departure_from_field_5yr_mean_pct": (
                    round(
                        percent_departure(peak, row.peak_ndvi_field_5yr_mean), 2
                    )
                    if not pd.isna(peak)
                    and not pd.isna(row.peak_ndvi_field_5yr_mean)
                    else np.nan
                ),
                "peak_ndvi_vs_field_5yr_mean_direction": direction(peak_field_dep),
                "peak_ndvi_rank_in_field_5yr_1_highest": row.peak_ndvi_rank_in_field_5yr,
                "farm_year_peak_field_count_mean": round(farm_field_mean, 6)
                if not pd.isna(farm_field_mean)
                else np.nan,
                "peak_ndvi_departure_from_farm_year_field_count_mean": (
                    round(peak_farm_field_dep, 6)
                    if not pd.isna(peak_farm_field_dep)
                    else np.nan
                ),
                "peak_ndvi_vs_farm_year_field_count_mean_direction": direction(
                    peak_farm_field_dep
                ),
                "farm_year_peak_acreage_weighted_mean": round(farm_acreage_mean, 6)
                if not pd.isna(farm_acreage_mean)
                else np.nan,
                "peak_ndvi_departure_from_farm_year_acreage_weighted_mean": (
                    round(peak_farm_acreage_dep, 6)
                    if not pd.isna(peak_farm_acreage_dep)
                    else np.nan
                ),
                "peak_ndvi_vs_farm_year_acreage_weighted_mean_direction": direction(
                    peak_farm_acreage_dep
                ),
                "ndvi_trend_per_30d": round(trend, 6)
                if not pd.isna(trend)
                else np.nan,
                "ndvi_trend_field_5yr_mean": round(
                    float(row.ndvi_trend_per_30d_field_5yr_mean), 6
                )
                if not pd.isna(row.ndvi_trend_per_30d_field_5yr_mean)
                else np.nan,
                "ndvi_trend_departure_from_field_5yr_mean": (
                    round(trend_field_dep, 6)
                    if not pd.isna(trend_field_dep)
                    else np.nan
                ),
                "ndvi_trend_vs_field_5yr_mean_direction": direction(trend_field_dep),
                "ndvi_trend_rank_in_field_5yr_1_highest": row.ndvi_trend_per_30d_rank_in_field_5yr,
                "comparison_note": (
                    "Sensors are not combined or interpolated. Departures compare "
                    "a field-year observation with the same field and sensor 5-year "
                    "mean; farm means are reported separately as field-count and "
                    "acreage-weighted averages of valid fields."
                ),
            }
        )
    result = pd.DataFrame(rows)
    fields = sorted(result["field_slug"].unique().tolist(), key=natural_sort_key)
    result["_field_order"] = result["field_slug"].map(_field_order(fields))
    result["_sensor_order"] = result["sensor"].map(
        {sensor: idx for idx, sensor in enumerate(SENSORS)}
    )
    return (
        result.sort_values(["_field_order", "year", "_sensor_order"])
        .drop(columns=["_field_order", "_sensor_order"])
        .reset_index(drop=True)
    )
