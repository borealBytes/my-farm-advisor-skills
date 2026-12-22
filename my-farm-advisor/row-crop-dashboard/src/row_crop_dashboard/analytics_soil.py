"""Static soil-intelligence analytics preserving source, depth, unit, and method."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .analytics_math import (
    acreage_weighted_average,
    field_count_average,
    valid_pair_count,
)
from .config import natural_sort_key

SSURGO_SOURCE = "ssurgo"
SOILGRIDS_SOURCE = "soilgrids_250m"
SOILGRIDS_DEPTH_WEIGHTS: dict[str, float] = {
    "0-5cm": 5.0 / 30.0,
    "5-15cm": 10.0 / 30.0,
    "15-30cm": 15.0 / 30.0,
}
SSURGO_WEIGHTED_METHOD = (
    "ssurgo_area_component_thickness_weighted_topsoil_top_lt_30cm"
)
SSURGO_UNWEIGHTED_METHOD = "ssurgo_unweighted_horizon_mean_top_lt_30cm"
SOILGRIDS_WEIGHTED_METHOD = "soilgrids_0_30cm_fixed_interval_thickness_weighted"
SOILGRIDS_UNWEIGHTED_METHOD = "soilgrids_0_30cm_unweighted_depth_mean"


def _field_order(fields: list[str]) -> dict[str, int]:
    return {value: idx for idx, value in enumerate(sorted(fields, key=natural_sort_key))}


def _soil_frame(soil_properties: pd.DataFrame) -> pd.DataFrame:
    frame = soil_properties.copy()
    frame["field_slug"] = frame["field_slug"].astype(str)
    frame["soil_source"] = frame["soil_source"].astype(str)
    frame["property"] = frame["property"].astype(str)
    for column in [
        "value",
        "value_min",
        "value_max",
        "value_stdev",
        "depth_top_cm",
        "depth_bottom_cm",
        "map_unit_area_ha",
        "map_unit_area_fraction",
        "comppct_r",
        "n_pixels",
        "nodata_ratio",
        "scale_factor",
    ]:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


def _weighted_mean(
    values: pd.Series,
    weights: pd.Series,
) -> float:
    value_array = pd.to_numeric(values, errors="coerce").to_numpy(dtype="float64")
    weight_array = pd.to_numeric(weights, errors="coerce").to_numpy(dtype="float64")
    valid = (
        np.isfinite(value_array)
        & np.isfinite(weight_array)
        & (weight_array > 0)
    )
    if not valid.any():
        return float("nan")
    return float(np.sum(value_array[valid] * weight_array[valid]) / np.sum(weight_array[valid]))


def _ssurgo_horizon_weights(frame: pd.DataFrame) -> pd.Series:
    thickness = (
        pd.to_numeric(frame["depth_bottom_cm"], errors="coerce")
        - pd.to_numeric(frame["depth_top_cm"], errors="coerce")
    )
    weights = (
        pd.to_numeric(frame["map_unit_area_fraction"], errors="coerce")
        * (pd.to_numeric(frame["comppct_r"], errors="coerce") / 100.0)
        * thickness
    )
    return weights


def build_soil_ssurgo_field_property_summary(
    field_master: pd.DataFrame,
    soil_properties: pd.DataFrame,
) -> pd.DataFrame:
    """Weighted and unweighted SSURGO topsoil summaries per field/property."""
    frame = _soil_frame(soil_properties)
    ssurgo = frame[frame["soil_source"] == SSURGO_SOURCE].copy()
    if ssurgo.empty:
        raise ValueError("No SSURGO soil property rows found")
    fields = sorted(
        field_master["field_slug"].astype(str).unique().tolist(), key=natural_sort_key
    )
    area = field_master.set_index(field_master["field_slug"].astype(str))[
        ["field_registry_id", "geometry_area_ha", "geometry_area_acres"]
    ]
    rows: list[dict[str, Any]] = []
    for field_slug in fields:
        field_rows = ssurgo[ssurgo["field_slug"] == field_slug]
        properties = sorted(field_rows["property"].unique().tolist())
        for prop in properties:
            group = field_rows[field_rows["property"] == prop].copy()
            weights = _ssurgo_horizon_weights(group)
            values = pd.to_numeric(group["value"], errors="coerce")
            weighted = _weighted_mean(values, weights)
            unweighted = float(values.mean()) if values.notna().any() else float("nan")
            rows.append(
                {
                    "field_slug": field_slug,
                    "field_registry_id": str(area.loc[field_slug, "field_registry_id"]),
                    "geometry_area_ha": float(area.loc[field_slug, "geometry_area_ha"]),
                    "geometry_area_acres": float(
                        area.loc[field_slug, "geometry_area_acres"]
                    ),
                    "soil_source": SSURGO_SOURCE,
                    "property": prop,
                    "property_label": str(group["property_label"].iloc[0]),
                    "unit": str(group["unit"].iloc[0]),
                    "depth_basis": str(group["depth_basis"].iloc[0]),
                    "depth_top_min_cm": float(group["depth_top_cm"].min()),
                    "depth_bottom_max_cm": float(group["depth_bottom_cm"].max()),
                    "depth_label_count": int(group["depth_label"].nunique()),
                    "horizon_row_count": int(len(group)),
                    "map_unit_count": int(group["mukey"].nunique()),
                    "component_count": int(
                        group[["mukey", "compname"]].drop_duplicates().shape[0]
                    ),
                    "weighted_mean": round(weighted, 6) if not np.isnan(weighted) else np.nan,
                    "weighted_method": SSURGO_WEIGHTED_METHOD,
                    "weighted_method_note": (
                        "Weights = map_unit_area_fraction * (comppct_r / 100) * "
                        "horizon thickness (cm), normalized across included horizon rows."
                    ),
                    "unweighted_mean": round(unweighted, 6)
                    if not np.isnan(unweighted)
                    else np.nan,
                    "unweighted_method": SSURGO_UNWEIGHTED_METHOD,
                    "unweighted_method_note": (
                        "Unweighted mean across included SSURGO horizon rows; matches "
                        "the legacy SSURGO summary aggregation method."
                    ),
                    "min_horizon_value": round(float(values.min()), 6),
                    "max_horizon_value": round(float(values.max()), 6),
                    "valid_horizon_value_count": int(values.notna().sum()),
                    "missing_horizon_value_count": int(values.isna().sum()),
                    "soil_is_static": True,
                    "annual_soil_values_included": False,
                }
            )
    result = pd.DataFrame(rows)
    result["_field_order"] = result["field_slug"].map(_field_order(fields))
    return (
        result.sort_values(["_field_order", "property"])
        .drop(columns=["_field_order"])
        .reset_index(drop=True)
    )


def build_soil_ssurgo_depth_profile(
    field_master: pd.DataFrame,
    soil_properties: pd.DataFrame,
) -> pd.DataFrame:
    """SSURGO horizon-depth profile per field/property/depth label."""
    frame = _soil_frame(soil_properties)
    ssurgo = frame[frame["soil_source"] == SSURGO_SOURCE].copy()
    fields = sorted(
        field_master["field_slug"].astype(str).unique().tolist(), key=natural_sort_key
    )
    rows: list[dict[str, Any]] = []
    for (field_slug, prop, depth_label), group in ssurgo.groupby(
        ["field_slug", "property", "depth_label"], sort=True
    ):
        weights = _ssurgo_horizon_weights(group)
        values = pd.to_numeric(group["value"], errors="coerce")
        rows.append(
            {
                "field_slug": str(field_slug),
                "soil_source": SSURGO_SOURCE,
                "property": str(prop),
                "property_label": str(group["property_label"].iloc[0]),
                "unit": str(group["unit"].iloc[0]),
                "depth_basis": str(group["depth_basis"].iloc[0]),
                "depth_label": str(depth_label),
                "depth_top_cm": float(group["depth_top_cm"].iloc[0]),
                "depth_bottom_cm": float(group["depth_bottom_cm"].iloc[0]),
                "horizon_row_count": int(len(group)),
                "map_unit_count": int(group["mukey"].nunique()),
                "component_count": int(
                    group[["mukey", "compname"]].drop_duplicates().shape[0]
                ),
                "weighted_mean": round(_weighted_mean(values, weights), 6),
                "weighted_method": SSURGO_WEIGHTED_METHOD,
                "unweighted_mean": round(float(values.mean()), 6)
                if values.notna().any()
                else np.nan,
                "unweighted_method": SSURGO_UNWEIGHTED_METHOD,
                "min_horizon_value": round(float(values.min()), 6),
                "max_horizon_value": round(float(values.max()), 6),
                "soil_is_static": True,
                "annual_soil_values_included": False,
            }
        )
    result = pd.DataFrame(rows)
    result["_field_order"] = result["field_slug"].map(_field_order(fields))
    result["_depth_order"] = result["depth_top_cm"]
    return (
        result.sort_values(["_field_order", "property", "_depth_order", "depth_bottom_cm"])
        .drop(columns=["_field_order", "_depth_order"])
        .reset_index(drop=True)
    )


def build_soil_ssurgo_map_unit_composition(
    field_master: pd.DataFrame,
    soil_properties: pd.DataFrame,
) -> pd.DataFrame:
    """Unique SSURGO map-unit/component composition records per field."""
    frame = _soil_frame(soil_properties)
    ssurgo = frame[frame["soil_source"] == SSURGO_SOURCE].copy()
    fields = sorted(
        field_master["field_slug"].astype(str).unique().tolist(), key=natural_sort_key
    )
    area = field_master.set_index(field_master["field_slug"].astype(str))[
        ["geometry_area_ha", "geometry_area_acres"]
    ]
    columns = [
        "field_slug",
        "mukey",
        "compname",
        "comppct_r",
        "drainagecl",
        "map_unit_area_ha",
        "map_unit_area_fraction",
    ]
    unique = ssurgo[columns].drop_duplicates().copy()
    unique["mukey"] = pd.to_numeric(unique["mukey"], errors="coerce").astype("Int64")
    unique["compname"] = unique["compname"].fillna("").astype(str)
    unique["drainagecl"] = unique["drainagecl"].fillna("").astype(str)
    # Preserve only one record per map unit/component; duplicate property rows
    # are collapsed by exact map-unit/component attributes.
    grouped = (
        unique.groupby(
            [
                "field_slug",
                "mukey",
                "compname",
                "comppct_r",
                "drainagecl",
                "map_unit_area_ha",
                "map_unit_area_fraction",
            ],
            dropna=False,
        )
        .size()
        .reset_index(name="horizon_record_count")
    )
    grouped["component_area_fraction_of_field"] = (
        grouped["map_unit_area_fraction"] * grouped["comppct_r"] / 100.0
    )
    grouped["component_area_ha_of_field"] = (
        grouped["map_unit_area_ha"] * grouped["comppct_r"] / 100.0
    )
    grouped["component_area_acres_of_field"] = grouped[
        "component_area_ha_of_field"
    ] * 2.471053814671653
    grouped["field_area_ha"] = grouped["field_slug"].map(area["geometry_area_ha"])
    grouped["field_area_acres"] = grouped["field_slug"].map(area["geometry_area_acres"])
    # Flag the dominant component within each map unit (highest comppct_r).
    grouped["_max_comppct"] = grouped.groupby(["field_slug", "mukey"])[
        "comppct_r"
    ].transform("max")
    grouped["is_dominant_component_in_map_unit"] = (
        grouped["comppct_r"] == grouped["_max_comppct"]
    )
    grouped = grouped.drop(columns=["_max_comppct"])
    grouped["_field_order"] = grouped["field_slug"].map(_field_order(fields))
    grouped = grouped.sort_values(
        ["_field_order", "map_unit_area_fraction", "mukey", "comppct_r", "compname"],
        ascending=[True, False, True, False, True],
    ).drop(columns=["_field_order"])
    ordered = [
        "field_slug",
        "field_area_ha",
        "field_area_acres",
        "mukey",
        "compname",
        "comppct_r",
        "drainagecl",
        "is_dominant_component_in_map_unit",
        "map_unit_area_ha",
        "map_unit_area_fraction",
        "component_area_fraction_of_field",
        "component_area_ha_of_field",
        "component_area_acres_of_field",
        "horizon_record_count",
    ]
    result = grouped[ordered].reset_index(drop=True)
    for column in [
        "map_unit_area_ha",
        "map_unit_area_fraction",
        "component_area_fraction_of_field",
        "component_area_ha_of_field",
        "component_area_acres_of_field",
    ]:
        result[column] = pd.to_numeric(result[column], errors="coerce").round(8)
    return result


def build_soil_ssurgo_drainage_summary(
    field_master: pd.DataFrame,
    map_unit_composition: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Field and farm SSURGO drainage-class composition (static)."""
    fields = sorted(
        field_master["field_slug"].astype(str).unique().tolist(), key=natural_sort_key
    )
    area = field_master.set_index(field_master["field_slug"].astype(str))[
        ["geometry_area_ha", "geometry_area_acres"]
    ]
    frame = map_unit_composition.copy()
    frame["drainagecl"] = frame["drainagecl"].replace("", "Not reported").fillna(
        "Not reported"
    )
    # For map-unit area shares, assign each map unit to its dominant component
    # (highest comppct_r) so unique map-unit fractions sum to 100% of field/farm
    # area. Component area shares below still use every tabulated component.
    frame = frame.sort_values(
        ["field_slug", "map_unit_area_fraction", "mukey", "comppct_r", "compname"],
        ascending=[True, False, True, False, True],
    )
    rows: list[dict[str, Any]] = []
    for (field_slug, drainage), group in frame.groupby(
        ["field_slug", "drainagecl"], sort=True
    ):
        map_units = group.drop_duplicates("mukey")
        rows.append(
            {
                "field_slug": str(field_slug),
                "field_registry_id": "",
                "geometry_area_ha": float(area.loc[field_slug, "geometry_area_ha"]),
                "geometry_area_acres": float(
                    area.loc[field_slug, "geometry_area_acres"]
                ),
                "soil_source": SSURGO_SOURCE,
                "drainage_class": str(drainage),
                "map_unit_count": int(map_units["mukey"].nunique()),
                "component_count": int(len(group)),
                "map_unit_area_fraction_of_field": round(
                    float(map_units["map_unit_area_fraction"].sum()), 8
                ),
                "component_area_fraction_of_field": round(
                    float(group["component_area_fraction_of_field"].sum()), 8
                ),
                "component_area_ha_of_field": round(
                    float(group["component_area_ha_of_field"].sum()), 6
                ),
                "components": ";".join(
                    sorted(set(group["compname"].astype(str)))
                ),
                "area_share_note": (
                    "Map-unit area fraction assigns each map unit to its dominant "
                    "component (highest comppct_r) and sums to 100% of field area; "
                    "component area shares use all tabulated SSURGO components "
                    "(comppct_r) and can sum to less than 100% of field area."
                ),
                "soil_is_static": True,
                "annual_soil_values_included": False,
            }
        )
    field_summary = pd.DataFrame(rows)
    field_registry = field_master.set_index(field_master["field_slug"].astype(str))[
        "field_registry_id"
    ]
    field_summary["field_registry_id"] = field_summary["field_slug"].map(
        field_registry
    )
    field_summary["_field_order"] = field_summary["field_slug"].map(
        _field_order(fields)
    )
    field_summary = (
        field_summary.sort_values(
            ["_field_order", "component_area_fraction_of_field", "drainage_class"],
            ascending=[True, False, True],
        )
        .drop(columns=["_field_order"])
        .reset_index(drop=True)
    )

    farm_rows: list[dict[str, Any]] = []
    farm_total_area_ha = float(field_master["geometry_area_ha"].sum())
    farm_total_area_acres = float(field_master["geometry_area_acres"].sum())
    farm_map_units = frame.drop_duplicates(["field_slug", "mukey"])
    for drainage, group in frame.groupby("drainagecl", sort=True):
        map_unit_rows = farm_map_units[farm_map_units["drainagecl"] == drainage]
        area_ha = float(
            (map_unit_rows["map_unit_area_fraction"] * map_unit_rows["field_area_ha"]).sum()
        )
        component_area_ha = float(group["component_area_ha_of_field"].sum())
        component_area_acres = float(group["component_area_acres_of_field"].sum())
        farm_rows.append(
            {
                "soil_source": SSURGO_SOURCE,
                "drainage_class": str(drainage),
                "field_count_present": int(group["field_slug"].nunique()),
                "map_unit_count": int(map_unit_rows["mukey"].nunique()),
                "component_count": int(len(group)),
                "map_unit_area_ha": round(area_ha, 6),
                "component_area_ha": round(component_area_ha, 6),
                "component_area_acres": round(component_area_acres, 6),
                "farm_area_share_map_unit_pct": round(
                    area_ha / farm_total_area_ha * 100.0
                    if farm_total_area_ha > 0
                    else float("nan"),
                    4,
                ),
                "farm_area_share_component_pct": round(
                    component_area_ha / farm_total_area_ha * 100.0
                    if farm_total_area_ha > 0
                    else float("nan"),
                    4,
                ),
                "farm_total_area_ha": round(farm_total_area_ha, 6),
                "farm_total_area_acres": round(farm_total_area_acres, 6),
                "area_share_note": (
                    "Map-unit area share assigns each map unit to its dominant "
                    "component (highest comppct_r) and sums to 100% of farm area; "
                    "component area share covers all tabulated SSURGO components whose "
                    "comppct_r can sum to less than 100% per map unit."
                ),
                "soil_is_static": True,
                "annual_soil_values_included": False,
            }
        )
    farm_summary = pd.DataFrame(farm_rows).sort_values(
        ["component_area_ha", "drainage_class"], ascending=[False, True]
    ).reset_index(drop=True)
    return field_summary, farm_summary


def build_soilgrids_depth_profile(
    field_master: pd.DataFrame,
    soil_properties: pd.DataFrame,
) -> pd.DataFrame:
    """Preserve SoilGrids depth-specific zonal statistics per field/property."""
    frame = _soil_frame(soil_properties)
    soilgrids = frame[frame["soil_source"] == SOILGRIDS_SOURCE].copy()
    fields = sorted(
        field_master["field_slug"].astype(str).unique().tolist(), key=natural_sort_key
    )
    soilgrids["depth_thickness_weight"] = soilgrids["depth_label"].map(
        SOILGRIDS_DEPTH_WEIGHTS
    )
    area = field_master.set_index(field_master["field_slug"].astype(str))[
        ["geometry_area_ha", "geometry_area_acres"]
    ]
    soilgrids["geometry_area_ha"] = soilgrids["field_slug"].map(
        area["geometry_area_ha"]
    )
    soilgrids["geometry_area_acres"] = soilgrids["field_slug"].map(
        area["geometry_area_acres"]
    )
    soilgrids["_field_order"] = soilgrids["field_slug"].map(_field_order(fields))
    soilgrids["_depth_order"] = soilgrids["depth_top_cm"]
    ordered = [
        "field_slug",
        "geometry_area_ha",
        "geometry_area_acres",
        "soil_source",
        "aggregation_level",
        "property",
        "property_label",
        "unit",
        "depth_basis",
        "depth_label",
        "depth_top_cm",
        "depth_bottom_cm",
        "depth_thickness_weight",
        "value",
        "value_min",
        "value_max",
        "value_stdev",
        "coverage_type",
        "coverage_value",
        "coverage_unit",
        "coverage_note",
        "n_pixels",
        "nodata_ratio",
        "scale_factor",
        "source_band",
        "source_table",
        "source_url",
        "accessed_at",
        "gdal_version",
    ]
    result = (
        soilgrids.sort_values(["_field_order", "property", "_depth_order"])
        .drop(columns=["_field_order", "_depth_order"])
        .reset_index(drop=True)
    )
    for column in ordered:
        if column not in result.columns:
            result[column] = np.nan
    result["soil_is_static"] = True
    result["annual_soil_values_included"] = False
    return result[ordered + ["soil_is_static", "annual_soil_values_included"]]


def build_soilgrids_0_30cm_summary(
    field_master: pd.DataFrame,
    soilgrids_depth_profile: pd.DataFrame,
) -> pd.DataFrame:
    """Depth-weighted 0-30 cm SoilGrids summary using fixed interval weights."""
    fields = sorted(
        field_master["field_slug"].astype(str).unique().tolist(), key=natural_sort_key
    )
    area = field_master.set_index(field_master["field_slug"].astype(str))[
        ["field_registry_id", "geometry_area_ha", "geometry_area_acres"]
    ]
    rows: list[dict[str, Any]] = []
    for (field_slug, prop), group in soilgrids_depth_profile.groupby(
        ["field_slug", "property"], sort=True
    ):
        group = group.sort_values("depth_top_cm")
        weights = group["depth_label"].map(SOILGRIDS_DEPTH_WEIGHTS)
        values = pd.to_numeric(group["value"], errors="coerce")
        weighted = _weighted_mean(values, weights)
        rows.append(
            {
                "field_slug": str(field_slug),
                "field_registry_id": str(area.loc[field_slug, "field_registry_id"]),
                "geometry_area_ha": float(area.loc[field_slug, "geometry_area_ha"]),
                "geometry_area_acres": float(
                    area.loc[field_slug, "geometry_area_acres"]
                ),
                "soil_source": SOILGRIDS_SOURCE,
                "property": str(prop),
                "property_label": str(group["property_label"].iloc[0]),
                "unit": str(group["unit"].iloc[0]),
                "depth_basis": "soilgrids_0_30cm_fixed_intervals",
                "depth_labels_included": ";".join(
                    str(item) for item in group["depth_label"].tolist()
                ),
                "depth_count": int(len(group)),
                "weighted_mean_0_30cm": round(weighted, 6)
                if not np.isnan(weighted)
                else np.nan,
                "weighted_method": SOILGRIDS_WEIGHTED_METHOD,
                "weighted_method_note": (
                    "Weights are fixed interval thickness fractions: 0-5cm=5/30, "
                    "5-15cm=10/30, 15-30cm=15/30, normalized across available depths."
                ),
                "unweighted_mean_0_30cm": round(float(values.mean()), 6)
                if values.notna().any()
                else np.nan,
                "unweighted_method": SOILGRIDS_UNWEIGHTED_METHOD,
                "min_depth_value": round(float(values.min()), 6),
                "max_depth_value": round(float(values.max()), 6),
                "min_depth_value_min": round(
                    float(pd.to_numeric(group["value_min"], errors="coerce").min()), 6
                ),
                "max_depth_value_max": round(
                    float(pd.to_numeric(group["value_max"], errors="coerce").max()), 6
                ),
                "max_nodata_ratio": round(
                    float(pd.to_numeric(group["nodata_ratio"], errors="coerce").max()), 6
                ),
                "total_pixels": int(
                    pd.to_numeric(group["n_pixels"], errors="coerce").sum()
                ),
                "soil_is_static": True,
                "annual_soil_values_included": False,
            }
        )
    result = pd.DataFrame(rows)
    result["_field_order"] = result["field_slug"].map(_field_order(fields))
    return (
        result.sort_values(["_field_order", "property"])
        .drop(columns=["_field_order"])
        .reset_index(drop=True)
    )


def build_soil_awc_availability(
    soil_properties: pd.DataFrame,
) -> pd.DataFrame:
    """Document AWC support by source without imputing missing SoilGrids AWC."""
    frame = _soil_frame(soil_properties)
    rows: list[dict[str, Any]] = []
    ssurgo = frame[
        (frame["soil_source"] == SSURGO_SOURCE)
        & (frame["property"] == "available_water_capacity_ratio")
    ]
    rows.append(
        {
            "soil_source": SSURGO_SOURCE,
            "property": "available_water_capacity_ratio",
            "property_label": "Available water capacity ratio (SSURGO awc_r)",
            "awc_supported": True,
            "unit": "cm/cm",
            "depth_basis": "ssurgo_horizon_top_lt_30cm",
            "fields_with_values": int(
                ssurgo.loc[ssurgo["value"].notna(), "field_slug"].nunique()
            ),
            "rows_total": int(len(ssurgo)),
            "rows_with_values": int(ssurgo["value"].notna().sum()),
            "note": (
                "AWC ratio is available from SSURGO horizons. It is reported "
                "separately from SoilGrids and is not converted to inches."
            ),
        }
    )
    soilgrids = frame[frame["soil_source"] == SOILGRIDS_SOURCE]
    rows.append(
        {
            "soil_source": SOILGRIDS_SOURCE,
            "property": "available_water_capacity_ratio",
            "property_label": "Available water capacity (SoilGrids)",
            "awc_supported": False,
            "unit": "",
            "depth_basis": "soilgrids_standard_interval",
            "fields_with_values": 0,
            "rows_total": int(len(soilgrids)),
            "rows_with_values": 0,
            "note": (
                "No available-water-capacity band exists in the validated SoilGrids "
                "release used. No AWC value is imputed; this is an explicit missing-data notice."
            ),
        }
    )
    return pd.DataFrame(rows)


def build_soil_farm_summary(
    field_master: pd.DataFrame,
    ssurgo_field_property: pd.DataFrame,
    ssurgo_legacy_summary: pd.DataFrame,
    soilgrids_0_30_summary: pd.DataFrame,
    soilgrids_depth_profile: pd.DataFrame,
) -> pd.DataFrame:
    """Farm-level static soil summaries with field-count and acreage-weighted means."""
    fields = sorted(
        field_master["field_slug"].astype(str).unique().tolist(), key=natural_sort_key
    )
    rows: list[dict[str, Any]] = []

    def add_rows(
        source: str,
        frame: pd.DataFrame,
        property_column: str,
        value_column: str,
        method: str,
        method_note: str,
        depth_basis: str,
        depth_label: str,
        extra_group: list[str] | None = None,
    ) -> None:
        group_columns = [property_column] + (extra_group or [])
        for key, group in frame.groupby(group_columns, sort=True):
            if not isinstance(key, tuple):
                key = (key,)
            prop = str(key[0])
            extra_key = key[1:] if len(key) > 1 else ()
            values = pd.to_numeric(group[value_column], errors="coerce")
            valid_fields = group.loc[values.notna(), "field_slug"].astype(str)
            missing_fields = sorted(
                set(fields) - set(valid_fields.tolist()), key=natural_sort_key
            )
            record: dict[str, Any] = {
                "soil_source": source,
                "property": prop,
                "property_label": str(group["property_label"].iloc[0]),
                "unit": str(group["unit"].iloc[0]),
                "aggregation_method": method,
                "aggregation_method_note": method_note,
                "depth_basis": depth_basis,
                "depth_label": depth_label
                if depth_label
                else (
                    ";".join(
                        str(item) for item in group["depth_label"].unique().tolist()
                    )
                    if "depth_label" in group.columns
                    else ""
                ),
                "field_count": int(len(group)),
                "valid_field_count": int(valid_pair_count(values)),
                "missing_field_count": int(len(fields) - valid_pair_count(values)),
                "missing_fields": ";".join(missing_fields),
                "field_count_mean": round(field_count_average(values), 6),
                "acreage_weighted_mean": round(
                    acreage_weighted_average(values, group["geometry_area_acres"]), 6
                ),
                "min_field_value": (
                    round(float(values.min()), 6) if values.notna().any() else np.nan
                ),
                "max_field_value": (
                    round(float(values.max()), 6) if values.notna().any() else np.nan
                ),
                "total_area_ha_represented": round(
                    float(group.loc[values.notna(), "geometry_area_ha"].sum()), 6
                ),
                "total_area_acres_represented": round(
                    float(group.loc[values.notna(), "geometry_area_acres"].sum()), 6
                ),
                "soil_is_static": True,
                "annual_soil_values_included": False,
            }
            if extra_group:
                for column_name, value in zip(extra_group, extra_key):
                    record[column_name] = value
            rows.append(record)

    add_rows(
        SSURGO_SOURCE,
        ssurgo_field_property,
        "property",
        "weighted_mean",
        SSURGO_WEIGHTED_METHOD,
        "Field values use SSURGO area/component/thickness-weighted topsoil means.",
        "ssurgo_horizon_top_lt_30cm",
        "",
    )
    add_rows(
        SSURGO_SOURCE,
        ssurgo_field_property,
        "property",
        "unweighted_mean",
        SSURGO_UNWEIGHTED_METHOD,
        "Field values use unweighted SSURGO horizon means matching the legacy summary.",
        "ssurgo_horizon_top_lt_30cm",
        "",
    )
    # Preserve the legacy summary fields as a separate explicitly labeled method.
    legacy = ssurgo_legacy_summary.copy()
    legacy["field_slug"] = legacy["field_slug"].astype(str)
    legacy["geometry_area_ha"] = legacy["field_slug"].map(
        field_master.set_index(field_master["field_slug"].astype(str))["geometry_area_ha"]
    )
    legacy["geometry_area_acres"] = legacy["field_slug"].map(
        field_master.set_index(field_master["field_slug"].astype(str))[
            "geometry_area_acres"
        ]
    )
    legacy_specs = [
        ("avg_om_pct", "organic_matter", "Organic matter (legacy SSURGO avg_om_pct)", "%"),
        ("avg_ph", "ph_1to1_water", "pH 1:1 water (legacy SSURGO avg_ph)", "pH (1:1 H2O)"),
        ("avg_cec", "cec_ph7", "CEC pH 7 (legacy SSURGO avg_cec)", "cmol(+)/kg"),
        ("avg_clay_pct", "clay", "Clay (legacy SSURGO avg_clay_pct)", "%"),
        ("avg_sand_pct", "sand", "Sand (legacy SSURGO avg_sand_pct)", "%"),
        ("total_aws_inches", "total_aws_inches", "Total available water storage (legacy SSURGO total_aws_inches)", "inches"),
    ]
    for column, prop, label, unit in legacy_specs:
        if column not in legacy.columns:
            continue
        values = pd.to_numeric(legacy[column], errors="coerce")
        valid_fields = legacy.loc[values.notna(), "field_slug"].astype(str)
        missing_fields = sorted(
            set(fields) - set(valid_fields.tolist()), key=natural_sort_key
        )
        rows.append(
            {
                "soil_source": SSURGO_SOURCE,
                "property": prop,
                "property_label": label,
                "unit": unit,
                "aggregation_method": "ssurgo_legacy_summary_preserved",
                "aggregation_method_note": (
                    "Values copied from the validated Phase 3 soil_ssurgo_summary.csv "
                    "(legacy unweighted summary); reported separately for traceability."
                ),
                "depth_basis": "legacy_ssurgo_summary",
                "depth_label": "",
                "field_count": int(len(legacy)),
                "valid_field_count": int(valid_pair_count(values)),
                "missing_field_count": int(len(fields) - valid_pair_count(values)),
                "missing_fields": ";".join(missing_fields),
                "field_count_mean": round(field_count_average(values), 6),
                "acreage_weighted_mean": round(
                    acreage_weighted_average(values, legacy["geometry_area_acres"]), 6
                ),
                "min_field_value": (
                    round(float(values.min()), 6) if values.notna().any() else np.nan
                ),
                "max_field_value": (
                    round(float(values.max()), 6) if values.notna().any() else np.nan
                ),
                "total_area_ha_represented": round(
                    float(legacy.loc[values.notna(), "geometry_area_ha"].sum()), 6
                ),
                "total_area_acres_represented": round(
                    float(legacy.loc[values.notna(), "geometry_area_acres"].sum()), 6
                ),
                "soil_is_static": True,
                "annual_soil_values_included": False,
            }
        )
    add_rows(
        SOILGRIDS_SOURCE,
        soilgrids_0_30_summary,
        "property",
        "weighted_mean_0_30cm",
        SOILGRIDS_WEIGHTED_METHOD,
        "Field values use fixed thickness-weighted 0-30 cm SoilGrids summaries.",
        "soilgrids_0_30cm_fixed_intervals",
        "0-30cm",
    )
    add_rows(
        SOILGRIDS_SOURCE,
        soilgrids_0_30_summary,
        "property",
        "unweighted_mean_0_30cm",
        SOILGRIDS_UNWEIGHTED_METHOD,
        "Field values use unweighted means of the three SoilGrids standard depths.",
        "soilgrids_0_30cm_fixed_intervals",
        "0-30cm",
    )
    add_rows(
        SOILGRIDS_SOURCE,
        soilgrids_depth_profile,
        "property",
        "value",
        "soilgrids_depth_specific",
        "Field values are preserved depth-specific SoilGrids zonal means.",
        "soilgrids_standard_interval",
        "",
        extra_group=["depth_label"],
    )
    result = pd.DataFrame(rows)
    source_order = {SSURGO_SOURCE: 0, SOILGRIDS_SOURCE: 1}
    method_order = {
        SSURGO_WEIGHTED_METHOD: 0,
        SSURGO_UNWEIGHTED_METHOD: 1,
        "ssurgo_legacy_summary_preserved": 2,
        SOILGRIDS_WEIGHTED_METHOD: 3,
        SOILGRIDS_UNWEIGHTED_METHOD: 4,
        "soilgrids_depth_specific": 5,
    }
    result["_source_order"] = result["soil_source"].map(source_order)
    result["_method_order"] = result["aggregation_method"].map(method_order)
    return (
        result.sort_values(
            [
                "_source_order",
                "property",
                "_method_order",
                "depth_label",
            ]
        )
        .drop(columns=["_source_order", "_method_order"])
        .reset_index(drop=True)
    )
