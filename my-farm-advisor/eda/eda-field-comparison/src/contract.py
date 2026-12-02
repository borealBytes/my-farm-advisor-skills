"""Fail-fast validation for the field-comparison EDA inputs.

Checks are grouped per farm and recorded individually so the run manifest can
show exactly what was verified.  The contract encodes the Assignment 2 data
window (CDL 2019-2023, weather 2021-2025) and the five-POWER-cell limitation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd

from .derive import (
    add_power_cells,
    crop_composition_summary,
    crop_composition_table,
    dominant_crop_table,
    rotation_transition_table,
)
from .load import CountyData, FarmData, REQUIRED_BOUNDARY_PROPERTIES, WEATHER_VARS


class ValidationError(RuntimeError):
    """Raised when the dataset violates the field-comparison contract."""


@dataclass
class Check:
    check_id: str
    description: str
    passed: bool
    detail: str


@dataclass
class ValidationResult:
    checks: list[Check] = field(default_factory=list)
    power_cells: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    summary: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)

    @property
    def failures(self) -> list[Check]:
        return [check for check in self.checks if not check.passed]


def _add(
    checks: list[Check],
    check_id: str,
    description: str,
    passed: bool,
    detail: str,
) -> None:
    checks.append(
        Check(
            check_id=check_id,
            description=description,
            passed=bool(passed),
            detail=detail,
        )
    )


def _centroid_delta(farm: FarmData) -> float:
    projected = farm.boundary.to_crs(farm.utm_epsg)
    centroids = gpd.GeoSeries(
        projected.geometry.centroid, crs=projected.crs
    ).to_crs(4326)
    expected = pd.DataFrame(
        {
            "field_id": farm.boundary["field_id"].to_numpy(),
            "centroid_lat": centroids.y.to_numpy(),
            "centroid_lon": centroids.x.to_numpy(),
        }
    )
    observed = (
        farm.weather.groupby("field_id")[["lat", "lon"]]
        .first()
        .reset_index()
        .rename(columns={"lat": "weather_lat", "lon": "weather_lon"})
    )
    merged = expected.merge(observed, on="field_id", how="inner")
    if merged.empty:
        return float("inf")
    return float(
        max(
            (merged["centroid_lat"] - merged["weather_lat"]).abs().max(),
            (merged["centroid_lon"] - merged["weather_lon"]).abs().max(),
        )
    )


def _cell_consistency(farm: FarmData) -> tuple[bool, str]:
    """Within a POWER cell, all fields must share identical daily values."""
    frame = add_power_cells(farm.weather)
    problems: list[str] = []
    for (cell_lat, cell_lon), sub in frame.groupby(["cell_lat", "cell_lon"]):
        field_count = sub["field_id"].nunique()
        if field_count < 2:
            continue
        for variable in WEATHER_VARS:
            pivot = sub.pivot(index="date", columns="field_id", values=variable)
            values = pivot.to_numpy(dtype="float64")
            reference = values[:, [0]]
            if not np.allclose(values, reference, rtol=0.0, atol=1e-6, equal_nan=True):
                problems.append(f"cell ({cell_lat:.3f},{cell_lon:.3f}) {variable}")
    if problems:
        return False, "non-identical values: " + "; ".join(problems[:6])
    return True, "all fields within each POWER cell share identical daily values"


def _area_consistency(farm: FarmData) -> tuple[bool, str]:
    """CSB area attributes should match projected polygon area."""
    projected = farm.boundary.to_crs(farm.utm_epsg)
    geometry_ha = projected.geometry.area / 10_000.0
    reported_ha = farm.boundary["area_ha_est"].astype(float)
    if (reported_ha <= 0).any():
        return False, "non-positive reported area"
    relative = ((geometry_ha - reported_ha).abs() / reported_ha).max()
    return relative < 0.01, f"max_relative_delta={relative:.6f}"


def _compactness_consistency(farm: FarmData) -> tuple[bool, str]:
    """Projected field polygons should yield compactness in (0, 1]."""
    projected = farm.boundary.to_crs(farm.utm_epsg)
    area_m2 = projected.geometry.area.astype(float)
    perimeter_m = projected.geometry.length.astype(float)
    if (area_m2 <= 0).any() or (perimeter_m <= 0).any():
        return False, "non-positive projected area or perimeter"
    compactness = 4.0 * np.pi * area_m2 / (perimeter_m**2)
    in_range = bool(
        ((compactness > 0) & (compactness <= 1.0 + 1e-9)).all()
    )
    return (
        in_range,
        f"min={compactness.min():.6f} max={compactness.max():.6f}",
    )


def _selection_consistency(farm: FarmData) -> tuple[bool, str]:
    """The existing CSB expansion manifest must explain the selected fields."""
    selection = farm.selection or {}
    diagnostics = selection.get("selection", {}).get("diagnostics", {})
    counts = diagnostics.get("eligible_counts", {})
    quintiles = diagnostics.get("quintiles", {})
    problems: list[str] = []
    ranges: dict[str, list[tuple[float, float]]] = {}
    for crop in ("Corn", "Soybeans"):
        rows = quintiles.get(crop, [])
        total = int(counts.get(crop, 0))
        if len(rows) != 5:
            problems.append(f"{crop} quintiles={len(rows)}")
            continue
        if total <= 0 or sum(int(row["count"]) for row in rows) != total:
            problems.append(f"{crop} eligible counts do not sum")
        spans = [
            (float(row["min_area_ha"]), float(row["max_area_ha"]))
            for row in rows
        ]
        if any(low > high for low, high in spans):
            problems.append(f"{crop} inverted range")
        if any(
            spans[index][0] < spans[index - 1][1] - 1e-9
            for index in range(1, len(spans))
        ):
            problems.append(f"{crop} overlapping ranges")
        ranges[crop] = spans

    boundary = farm.boundary.set_index("field_id")
    new_fields = selection.get("new_fields", [])
    if not new_fields:
        problems.append("no new fields")
    for row in new_fields:
        field_id = str(row["field_id"])
        if field_id not in boundary.index:
            problems.append(f"{field_id} absent from boundary")
            continue
        area = float(boundary.loc[field_id, "area_ha_est"])
        crop = str(boundary.loc[field_id, "crop"])
        if crop != str(row["crop"]):
            problems.append(f"{field_id} crop mismatch")
        quintile = int(row["quintile"])
        if crop not in ranges or not 1 <= quintile <= len(ranges[crop]):
            problems.append(f"{field_id} bad quintile")
            continue
        low, high = ranges[crop][quintile - 1]
        if not (low - 1e-9 <= area <= high + 1e-9):
            problems.append(f"{field_id} area outside quintile")
    detail = (
        f"eligible={counts} new={len(new_fields)} "
        f"problems={problems or 'none'}"
    )
    return not problems, detail


def _composition_consistency(farm: FarmData) -> tuple[bool, str]:
    """Area-weighted farm-year composition should close to 100%."""
    composition = crop_composition_table(
        farm.cdl,
        farm.boundary,
        farm=farm.key,
        state=farm.state,
        label=farm.label,
    )
    summary = crop_composition_summary(composition)
    parts = summary[
        [
            "corn_share_pct",
            "soybean_share_pct",
            "minor_crop_share_pct",
            "unmapped_share_pct",
        ]
    ].sum(axis=1)
    worst = float((parts - 100.0).abs().max())
    total_field_area = float(composition["total_field_area_ha"].iloc[0])
    boundary_area = float(farm.boundary["area_ha_est"].sum())
    area_delta = abs(total_field_area - boundary_area)
    return (
        worst < 0.01 and area_delta < 1e-6,
        f"max_share_delta={worst:.6f} area_delta_ha={area_delta:.6f}",
    )


def _weather_ranges(farm: FarmData) -> tuple[bool, str]:
    """Check physically plausible daily ranges and ordering."""
    frame = farm.weather
    problems: list[str] = []
    if (frame["PRECTOTCORR"] < 0).any():
        problems.append("negative precipitation")
    if not frame["RH2M"].between(0.0, 100.0).all():
        problems.append("relative humidity outside 0-100")
    if (frame["WS10M"] < 0).any():
        problems.append("negative wind speed")
    if not frame["T2M"].between(-60.0, 60.0).all():
        problems.append("T2M outside -60..60")
    if not (frame["T2M_MAX"] >= frame["T2M_MIN"]).all():
        problems.append("T2M_MAX below T2M_MIN")
    return not problems, ", ".join(problems) if problems else "ranges plausible"


def validate_dataset(
    farms: dict[str, FarmData],
    profile: dict[str, Any],
    counties: CountyData | None = None,
) -> ValidationResult:
    """Run the full contract and return per-check results."""
    checks: list[Check] = []
    expected = profile["expected"]
    expected_fields = int(expected["fields_per_farm"])
    expected_years = [int(year) for year in expected["cdl_years"]]
    weather_start = pd.Timestamp(expected["weather_start"])
    weather_end = pd.Timestamp(expected["weather_end"])
    expected_dates = set(pd.date_range(weather_start, weather_end, freq="D"))
    expected_rows = int(expected["weather_rows_per_field"])
    expected_crop_mix = dict(expected["crop_mix"])

    _add(
        checks,
        "farm_count",
        "Profile declares the expected number of farms",
        len(farms) == int(expected["farm_count"]),
        f"declared={len(farms)} expected={expected['farm_count']}",
    )

    county_spec = expected.get("county_layer")
    if county_spec:
        _add(
            checks,
            "county_layer",
            "Local county outlines are available for A2 context",
            counties is not None and len(counties.frame) == len(farms),
            (
                f"features={0 if counties is None else len(counties.frame)} "
                f"expected={len(farms)}"
            ),
        )
        if counties is not None:
            _add(
                checks,
                "county_layer_source",
                "County outlines use the approved local census layer",
                counties.source_name == str(county_spec["source_name"])
                and counties.vintage == str(county_spec["vintage"]),
                f"source={counties.source_name} vintage={counties.vintage}",
            )
            _add(
                checks,
                "county_layer_crs",
                "County outlines use EPSG:4326",
                counties.frame.crs is not None
                and counties.frame.crs.to_epsg() == 4326,
                f"crs={counties.frame.crs}",
            )
            _add(
                checks,
                "county_layer_geometry",
                "County outline geometries are valid and non-empty",
                bool(
                    counties.frame.geometry.is_valid.all()
                    and (~counties.frame.geometry.is_empty).all()
                ),
                f"invalid={int((~counties.frame.geometry.is_valid).sum())}",
            )

    power_cells: dict[str, list[dict[str, Any]]] = {}

    for key, farm in farms.items():
        prefix = f"{key}:"

        # ------------------------------------------------------------ boundary
        _add(
            checks,
            f"boundary_features_{key}",
            f"{prefix} boundary has {expected_fields} field features",
            len(farm.boundary) == expected_fields,
            f"features={len(farm.boundary)}",
        )
        _add(
            checks,
            f"boundary_unique_fields_{key}",
            f"{prefix} boundary field IDs are unique",
            farm.boundary["field_id"].nunique() == len(farm.boundary),
            f"unique={farm.boundary['field_id'].nunique()}",
        )
        _add(
            checks,
            f"inventory_matches_{key}",
            f"{prefix} inventory matches boundary field IDs",
            set(farm.inventory["field_id"]) == set(farm.boundary["field_id"]),
            f"inventory={len(farm.inventory)} boundary={len(farm.boundary)}",
        )
        _add(
            checks,
            f"geometry_valid_{key}",
            f"{prefix} all field geometries are valid",
            bool(farm.boundary.geometry.is_valid.all()),
            f"invalid={int((~farm.boundary.geometry.is_valid).sum())}",
        )
        crop_counts = farm.boundary["crop"].value_counts().to_dict()
        _add(
            checks,
            f"crop_mix_{key}",
            f"{prefix} boundary crop mix matches the profile",
            {str(k): int(v) for k, v in crop_counts.items()} == expected_crop_mix,
            f"observed={crop_counts} expected={expected_crop_mix}",
        )
        missing_properties = [
            prop
            for prop in REQUIRED_BOUNDARY_PROPERTIES
            if prop not in farm.boundary.columns
        ]
        empty_properties = [
            prop
            for prop in REQUIRED_BOUNDARY_PROPERTIES
            if prop in farm.boundary.columns
            and farm.boundary[prop].isna().any()
        ]
        _add(
            checks,
            f"boundary_properties_{key}",
            f"{prefix} boundary properties are present and populated",
            not missing_properties and not empty_properties,
            f"missing={missing_properties or 'none'} empty={empty_properties or 'none'}",
        )
        _add(
            checks,
            f"boundary_source_{key}",
            f"{prefix} boundary source is USDA CSB via FIBOA",
            set(farm.boundary["source"].astype(str)) == {"usda_csb_fiboa"},
            f"source={sorted(farm.boundary['source'].astype(str).unique())}",
        )
        area_ok, area_detail = _area_consistency(farm)
        _add(
            checks,
            f"field_area_{key}",
            f"{prefix} reported field areas match projected geometry",
            area_ok,
            area_detail,
        )
        compactness_ok, compactness_detail = _compactness_consistency(farm)
        _add(
            checks,
            f"field_compactness_{key}",
            f"{prefix} projected field compactness is within (0, 1]",
            compactness_ok,
            compactness_detail,
        )
        selection_ok, selection_detail = _selection_consistency(farm)
        _add(
            checks,
            f"csb_selection_{key}",
            f"{prefix} CSB selection diagnostics explain the sampled fields",
            selection_ok,
            selection_detail,
        )

        if counties is not None:
            match = counties.frame[
                counties.frame["fips"].astype(str) == farm.county_fips
            ]
            if match.empty:
                _add(
                    checks,
                    f"county_match_{key}",
                    f"{prefix} county outline matches the farm county",
                    False,
                    f"fips={farm.county_fips} not found",
                )
            else:
                county = match.geometry.iloc[0]
                county_name = str(match["county_name"].iloc[0])
                points = (
                    farm.boundary.to_crs(farm.utm_epsg)
                    .geometry.representative_point()
                )
                county_projected = (
                    match.to_crs(farm.utm_epsg).geometry.iloc[0]
                )
                inside = bool(
                    points.within(county_projected.buffer(10.0)).all()
                )
                _add(
                    checks,
                    f"county_match_{key}",
                    f"{prefix} county outline matches the farm county",
                    county_name.casefold() == farm.county.casefold() and inside,
                    f"name={county_name} fields_inside={inside}",
                )

        # ---------------------------------------------------------------- CDL
        observed_years = sorted(int(year) for year in farm.cdl["year"].unique())
        _add(
            checks,
            f"cdl_years_{key}",
            f"{prefix} CDL uses the approved 2019-2023 window",
            observed_years == expected_years,
            f"years={observed_years} expected={expected_years}",
        )
        per_year_fields = farm.cdl.groupby("year")["field_id"].nunique()
        _add(
            checks,
            f"cdl_fields_per_year_{key}",
            f"{prefix} every CDL year contains all {expected_fields} fields",
            bool(
                (per_year_fields == expected_fields).all()
                and len(per_year_fields) == len(expected_years)
            ),
            f"counts={per_year_fields.to_dict()}",
        )
        _add(
            checks,
            f"cdl_source_{key}",
            f"{prefix} CDL rows are sourced from the Cropland Data Layer",
            set(farm.cdl["crop_source"].astype(str)) == {"cdl"},
            f"sources={sorted(farm.cdl['crop_source'].astype(str).unique())}",
        )
        cdl_required = ["field_id", "year", "crop_code", "crop_name", "pixel_count", "pct"]
        cdl_nulls = int(farm.cdl[cdl_required].isna().sum().sum())
        _add(
            checks,
            f"cdl_nulls_{key}",
            f"{prefix} CDL has no null values",
            cdl_nulls == 0,
            f"null_cells={cdl_nulls}",
        )
        pct_sums = farm.cdl.groupby(["field_id", "year"])["pct"].sum()
        _add(
            checks,
            f"cdl_pct_sums_{key}",
            f"{prefix} CDL composition percentages are plausible",
            bool(pct_sums.between(90.0, 101.0).all()),
            f"min={pct_sums.min():.2f} max={pct_sums.max():.2f}",
        )
        _add(
            checks,
            f"cdl_no_future_years_{key}",
            f"{prefix} no 2024/2025 CDL rows are used",
            not any(year >= 2024 for year in observed_years),
            f"years={observed_years}",
        )
        dominant = dominant_crop_table(farm.cdl)
        transitions = rotation_transition_table(
            dominant,
            farm.field_ids,
            expected_years,
            farm=key,
            state=farm.state,
            label=farm.label,
        )
        expected_transitions = expected_fields * (len(expected_years) - 1)
        _add(
            checks,
            f"rotation_transitions_{key}",
            f"{prefix} every field has one transition per consecutive CDL year",
            len(transitions) == expected_transitions
            and not (transitions["from_crop"] == "Unknown").any()
            and not (transitions["to_crop"] == "Unknown").any(),
            f"transitions={len(transitions)} expected={expected_transitions}",
        )
        composition_ok, composition_detail = _composition_consistency(farm)
        _add(
            checks,
            f"composition_totals_{key}",
            f"{prefix} farm-year crop composition closes to 100%",
            composition_ok,
            composition_detail,
        )

        # ------------------------------------------------------------ weather
        _add(
            checks,
            f"weather_columns_{key}",
            f"{prefix} weather has the expected columns",
            set(WEATHER_VARS).issubset(set(farm.weather.columns))
            and {"field_id", "lat", "lon", "date"}.issubset(farm.weather.columns),
            f"columns={list(farm.weather.columns)}",
        )
        rows_per_field = farm.weather.groupby("field_id").size()
        _add(
            checks,
            f"weather_rows_{key}",
            f"{prefix} each field has {expected_rows} daily rows",
            bool((rows_per_field == expected_rows).all()),
            f"counts={sorted(rows_per_field.unique().tolist())}",
        )
        dates_ok = True
        bad_fields: list[str] = []
        for field_id, sub in farm.weather.groupby("field_id"):
            if set(sub["date"]) != expected_dates:
                dates_ok = False
                bad_fields.append(field_id)
        _add(
            checks,
            f"weather_dates_{key}",
            f"{prefix} weather covers every day from 2021-01-01 to 2025-12-31",
            dates_ok,
            f"min={farm.weather['date'].min().date()} max={farm.weather['date'].max().date()} "
            f"bad_fields={bad_fields or 'none'}",
        )
        weather_nulls = int(farm.weather[WEATHER_VARS + ["lat", "lon", "date"]].isna().sum().sum())
        _add(
            checks,
            f"weather_nulls_{key}",
            f"{prefix} weather has no null values",
            weather_nulls == 0,
            f"null_cells={weather_nulls}",
        )
        duplicates = int(farm.weather.duplicated(["field_id", "date"]).sum())
        _add(
            checks,
            f"weather_duplicates_{key}",
            f"{prefix} weather has no duplicate field/date rows",
            duplicates == 0,
            f"duplicates={duplicates}",
        )
        delta = _centroid_delta(farm)
        _add(
            checks,
            f"weather_centroids_{key}",
            f"{prefix} weather coordinates match field centroids",
            delta < 1e-4,
            f"max_delta_degrees={delta:.8f}",
        )
        consistent, detail = _cell_consistency(farm)
        _add(
            checks,
            f"weather_cells_{key}",
            f"{prefix} fields in the same POWER cell share one series",
            consistent,
            detail,
        )
        ranges_ok, ranges_detail = _weather_ranges(farm)
        _add(
            checks,
            f"weather_ranges_{key}",
            f"{prefix} daily weather values are physically plausible",
            ranges_ok,
            ranges_detail,
        )

        # -------------------------------------------------------- POWER cells
        frame = add_power_cells(farm.weather)
        cell_rows: list[dict[str, Any]] = []
        for (cell_lat, cell_lon), sub in frame.groupby(["cell_lat", "cell_lon"]):
            cell_rows.append(
                {
                    "cell_lat": float(cell_lat),
                    "cell_lon": float(cell_lon),
                    "field_count": int(sub["field_id"].nunique()),
                    "fields": sorted(sub["field_id"].unique().tolist()),
                }
            )
        cell_rows.sort(key=lambda row: (-row["field_count"], row["cell_lat"], row["cell_lon"]))
        power_cells[key] = cell_rows
        _add(
            checks,
            f"power_cells_{key}",
            f"{prefix} POWER grid grouping is resolved",
            1 <= len(cell_rows) <= expected_fields,
            f"distinct_cells={len(cell_rows)} fields_per_cell={[r['field_count'] for r in cell_rows]}",
        )
        expected_cells = int(expected.get("power_cells_per_farm", {}).get(key, 0))
        _add(
            checks,
            f"power_cell_count_{key}",
            f"{prefix} POWER cell count matches the profile",
            expected_cells > 0 and len(cell_rows) == expected_cells,
            f"observed={len(cell_rows)} expected={expected_cells}",
        )
        dedup = frame.drop_duplicates(["cell_lat", "cell_lon", "date"]).copy()
        dedup["year"] = dedup["date"].dt.year
        dedup["month"] = dedup["date"].dt.month
        n_cells = len(cell_rows)
        n_years = int(dedup["year"].nunique())
        month_rows = int(
            dedup.groupby(["cell_lat", "cell_lon", "year", "month"]).ngroups
        )
        cell_years = int(dedup.groupby(["cell_lat", "cell_lon", "year"]).ngroups)
        expected_weather_years = len(
            range(weather_start.year, weather_end.year + 1)
        )
        expected_month_rows = n_cells * n_years * 12
        expected_cell_years = n_cells * n_years
        _add(
            checks,
            f"weather_aggregation_{key}",
            f"{prefix} monthly and cell-year aggregation counts are complete",
            n_years == expected_weather_years
            and month_rows == expected_month_rows
            and cell_years == expected_cell_years,
            f"years={n_years} month_rows={month_rows} expected={expected_month_rows} "
            f"cell_years={cell_years} expected={expected_cell_years}",
        )

    # ------------------------------------------------------------- soil guard
    all_paths: list[str] = []
    for farm in farms.values():
        all_paths.extend(str(path) for path in farm.paths.values())
        all_paths.extend(farm.paths.get("weather_files", []))
    if counties is not None:
        all_paths.append(counties.path)
    _add(
        checks,
        "no_soil_inputs",
        "No soil artifact is read by this module",
        not any("/soil/" in path for path in all_paths),
        f"input_files={len(all_paths)}",
    )

    summary = {
        "farm_count": len(farms),
        "field_count": sum(len(farm.boundary) for farm in farms.values()),
        "cdl_years": expected_years,
        "weather_start": str(weather_start.date()),
        "weather_end": str(weather_end.date()),
        "weather_rows": int(sum(len(farm.weather) for farm in farms.values())),
        "power_cells": {key: len(rows) for key, rows in power_cells.items()},
        "county_layer": (
            None
            if counties is None
            else {
                "source_name": counties.source_name,
                "vintage": counties.vintage,
                "feature_count": int(len(counties.frame)),
                "path": counties.path,
            }
        ),
    }

    return ValidationResult(checks=checks, power_cells=power_cells, summary=summary)


def ensure_valid(result: ValidationResult) -> None:
    """Raise a compact :class:`ValidationError` when any check failed."""
    if result.passed:
        return
    lines = [f"{check.check_id}: {check.detail}" for check in result.failures]
    raise ValidationError(
        "Field-comparison contract failed:\n  " + "\n  ".join(lines)
    )
