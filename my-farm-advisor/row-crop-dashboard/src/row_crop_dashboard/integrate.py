"""Build and write the Phase 3 integrated agricultural data model."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd

from .config import DashboardConfig, discover_field_years, discover_fields, natural_sort_key
from .dependencies import (
    BAND_SPECS,
    DEFAULT_MIN_VALID_FRACTION,
    GDD_BASE_C,
    GDD_CAP_C,
    GDD_MILESTONES_C_DAY,
    HEAVY_PRECIPITATION_MM,
    HOT_DAY_C,
    EXTREME_HEAT_C,
    FROST_C,
    NDVI_CHANGE_THRESHOLD,
    compute_seasonal_weather,
    growing_season_label,
    load_daily_weather,
    summarize_weather,
    validate_gdd_series,
)
from .loaders import (
    load_boundaries,
    load_crop_composition,
    load_farm_metadata,
    load_field_metadata,
    load_legacy_ndvi_joins,
    load_soilgrids_stats,
    load_ssurgo_map_unit_fractions,
    load_ssurgo_tables,
    resolve_field_paths,
)
from .preservation import compare_runtime_to_baseline
from .provenance import (
    file_record,
    hash_path_list,
    relative_to_runtime,
    to_json_safe,
    utc_now_iso,
    write_csv,
    write_json,
)
from .satellite import extract_all_ndvi_observations

ACRES_PER_HECTARE = 2.471053814671653
SSURGO_SOURCE_URL = "https://sdmdataaccess.sc.egov.usda.gov/Tabular/post.rest"

SSURGO_PROPERTIES: list[tuple[str, str, str, str]] = [
    ("om_r", "organic_matter", "Organic matter (SSURGO om_r)", "%"),
    ("ph1to1h2o_r", "ph_1to1_water", "pH 1:1 soil:water (SSURGO ph1to1h2o_r)", "pH (1:1 H2O)"),
    (
        "awc_r",
        "available_water_capacity_ratio",
        "Available water capacity ratio (SSURGO awc_r)",
        "cm/cm",
    ),
    ("claytotal_r", "clay", "Clay content (SSURGO claytotal_r)", "%"),
    ("sandtotal_r", "sand", "Sand content (SSURGO sandtotal_r)", "%"),
    ("silttotal_r", "silt", "Silt content (SSURGO silttotal_r)", "%"),
    (
        "dbthirdbar_r",
        "bulk_density_third_bar",
        "Bulk density, 1/3 bar (SSURGO dbthirdbar_r)",
        "g/cm3",
    ),
    ("cec7_r", "cec_ph7", "Cation exchange capacity at pH 7 (SSURGO cec7_r)", "cmol(+)/kg"),
]

SOILGRIDS_PROPERTIES: dict[str, tuple[str, str]] = {
    "bdod": ("bulk_density", "Bulk density (-100 kPa) (SoilGrids bdod)"),
    "cec": ("cec", "Cation exchange capacity (SoilGrids cec)"),
    "cfvo": ("coarse_fragments_volume", "Coarse fragments volume (SoilGrids cfvo)"),
    "clay": ("clay", "Clay content (SoilGrids clay)"),
    "nitrogen": ("total_nitrogen", "Total nitrogen (SoilGrids nitrogen)"),
    "phh2o": ("ph_h2o_1to2_5", "pH 1:2.5 soil:water (SoilGrids phh2o)"),
    "sand": ("sand", "Sand content (SoilGrids sand)"),
    "silt": ("silt", "Silt content (SoilGrids silt)"),
    "soc": ("soil_organic_carbon", "Soil organic carbon (SoilGrids soc)"),
}

SOIL_PROPERTY_COLUMNS = [
    "soil_record_id",
    "grower_slug",
    "farm_slug",
    "field_slug",
    "soil_source",
    "aggregation_level",
    "property",
    "property_label",
    "depth_basis",
    "depth_label",
    "depth_top_cm",
    "depth_bottom_cm",
    "unit",
    "value",
    "value_min",
    "value_max",
    "value_stdev",
    "coverage_type",
    "coverage_value",
    "coverage_unit",
    "coverage_note",
    "map_unit_area_ha",
    "map_unit_area_fraction",
    "mukey",
    "compname",
    "comppct_r",
    "drainagecl",
    "n_pixels",
    "nodata_ratio",
    "scale_factor",
    "source_band",
    "source_url",
    "accessed_at",
    "gdal_version",
    "source_table",
    "source_row_index",
    "note",
]

DAILY_WEATHER_COLUMNS = [
    "grower_slug",
    "farm_slug",
    "field_slug",
    "year",
    "date",
    "in_growing_season",
    "lat",
    "lon",
    "T2M",
    "T2M_MAX",
    "T2M_MIN",
    "PRECTOTCORR",
    "ALLSKY_SFC_SW_DWN",
    "RH2M",
    "WS10M",
    "tmean_c",
    "tmean_capped_c",
    "gdd_c_day",
    "gdd_cumulative_c_day",
    "heavy_precipitation",
    "hot_day",
    "extreme_heat",
    "frost",
    "weather_source",
]


def _sort_field_frame(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.sort_values(
        ["field_slug", "year"] if "year" in frame.columns else ["field_slug"],
        key=lambda col: col.map(natural_sort_key) if col.name == "field_slug" else col,
    ).reset_index(drop=True)


def _weather_summary_fields(summary: dict[str, Any]) -> dict[str, Any]:
    milestones = {
        int(round(float(item["threshold_c_day"]))): item
        for item in summary.get("gdd_milestones", [])
    }
    fields: dict[str, Any] = {
        "season_start": summary["season_start"],
        "season_end": summary["season_end"],
        "season_days": int(summary["season_days"]),
        "precip_total_mm": summary["precip_total_mm"],
        "heavy_precip_days": int(summary["heavy_precip_days"]),
        "max_daily_precip_mm": summary["max_daily_precip_mm"],
        "max_daily_precip_date": summary["max_daily_precip_date"],
        "hot_days_ge_30c": int(summary["hot_days_ge_30c"]),
        "extreme_heat_days_ge_35c": int(summary["extreme_heat_days_ge_35c"]),
        "hottest_day_max_c": summary["hottest_day_max_c"],
        "hottest_day_date": summary["hottest_day_date"],
        "frost_days_le_0c": int(summary["frost_days_le_0c"]),
        "min_temp_c": summary["min_temp_c"],
        "min_temp_date": summary["min_temp_date"],
        "frost_first_date": summary["frost_first_date"],
        "frost_last_date": summary["frost_last_date"],
        "mean_temp_c": summary["mean_temp_c"],
        "gdd_total_c_day": summary["gdd_total_c_day"],
        "gdd_base_c": summary["gdd_base_c"],
        "gdd_cap_c": summary["gdd_cap_c"],
        "gdd_formula": summary["gdd_formula"],
    }
    for threshold in GDD_MILESTONES_C_DAY:
        key = int(round(float(threshold)))
        item = milestones.get(key)
        fields[f"gdd_milestone_{key}_date"] = item["date"] if item else None
        fields[f"gdd_milestone_{key}_cumulative_c_day"] = (
            item["cumulative_c_day"] if item else None
        )
    fields["weather_rows_full_year"] = None
    fields["weather_complete_calendar_year"] = True
    fields["weather_missing_days"] = 0
    fields["weather_source"] = "nasa_power"
    return fields


def build_daily_weather(
    config: DashboardConfig,
    fields: list[str],
) -> tuple[pd.DataFrame, dict[tuple[str, int], dict[str, Any]], dict[str, Any]]:
    frames: list[pd.DataFrame] = []
    summaries: dict[tuple[str, int], dict[str, Any]] = {}
    meta: dict[str, Any] = {}
    for field_slug in sorted(fields, key=natural_sort_key):
        paths = resolve_field_paths(config, field_slug)
        field_meta: dict[str, Any] = {"source_path": relative_to_runtime(paths.weather, config.runtime_base)}
        for year in config.years:
            full = load_daily_weather(paths.weather, year)
            extra_columns = ["lat", "lon", "ALLSKY_SFC_SW_DWN", "RH2M", "WS10M"]
            missing_extra = [column for column in extra_columns if column not in full.columns]
            if missing_extra:
                raise ValueError(
                    f"Weather file {paths.weather} missing columns: {missing_extra}"
                )
            if full[["lat", "lon"]].nunique().max() > 1:
                raise ValueError(
                    f"Weather file {paths.weather} has multiple lat/lon values for {year}"
                )
            season = compute_seasonal_weather(full, year)
            gdd_errors = validate_gdd_series(season)
            if gdd_errors:
                raise ValueError(
                    f"GDD validation failed for {field_slug} {year}: {gdd_errors}"
                )
            summary = summarize_weather(season, year)
            season_columns = [
                "date",
                "tmean_c",
                "tmean_capped_c",
                "gdd_c_day",
                "gdd_cumulative_c_day",
                "heavy_precipitation",
                "hot_day",
                "extreme_heat",
                "frost",
            ]
            merged = full.merge(
                season[season_columns],
                on="date",
                how="left",
                validate="one_to_one",
            )
            merged["in_growing_season"] = merged["date"].isin(season["date"])
            merged["tmean_c"] = (merged["T2M_MAX"] + merged["T2M_MIN"]) / 2.0
            for bool_col in [
                "heavy_precipitation",
                "hot_day",
                "extreme_heat",
                "frost",
            ]:
                merged[bool_col] = merged[bool_col].astype("boolean")
            merged["grower_slug"] = config.grower_slug
            merged["farm_slug"] = config.farm_slug
            merged["field_slug"] = field_slug
            merged["year"] = int(year)
            merged["date"] = pd.to_datetime(merged["date"]).dt.strftime("%Y-%m-%d")
            merged["weather_source"] = "nasa_power"
            frames.append(merged[DAILY_WEATHER_COLUMNS].copy())
            summary_fields = _weather_summary_fields(summary)
            summary_fields["weather_rows_full_year"] = int(len(full))
            summaries[(field_slug, int(year))] = summary_fields
            field_meta.setdefault("years", {})[int(year)] = {
                "lat": float(full["lat"].iloc[0]),
                "lon": float(full["lon"].iloc[0]),
                "rows": int(len(full)),
                "season_days": int(len(season)),
            }
        first_lat = next(iter(field_meta["years"].values()))["lat"]
        first_lon = next(iter(field_meta["years"].values()))["lon"]
        if any(
            abs(item["lat"] - first_lat) > 1e-9 or abs(item["lon"] - first_lon) > 1e-9
            for item in field_meta["years"].values()
        ):
            raise ValueError(f"Weather lat/lon changes across years for {field_slug}")
        field_meta["lat"] = first_lat
        field_meta["lon"] = first_lon
        meta[field_slug] = field_meta
    daily = pd.concat(frames, ignore_index=True)
    daily["_field_order"] = daily["field_slug"].map(
        {field: idx for idx, field in enumerate(sorted(fields, key=natural_sort_key))}
    )
    daily = (
        daily.sort_values(["_field_order", "year", "date"])
        .drop(columns=["_field_order"])
        .reset_index(drop=True)
    )
    return daily, summaries, meta


def build_field_master(
    config: DashboardConfig,
    fields: list[str],
    farm_meta: dict[str, Any],
    farm_boundary: gpd.GeoDataFrame,
    weather_meta: dict[str, Any],
    ssurgo_fields: set[str],
    soilgrids_fields: set[str],
    legacy_joins: pd.DataFrame,
    ndvi_manifests: dict[str, Any],
) -> tuple[gpd.GeoDataFrame, pd.DataFrame]:
    boundary_by_field = farm_boundary.set_index("field_id", drop=False)
    records: list[dict[str, Any]] = []
    geometries: list[Any] = []
    for field_slug in sorted(fields, key=natural_sort_key):
        meta = load_field_metadata(config, field_slug)
        paths = resolve_field_paths(config, field_slug, meta)
        row = boundary_by_field.loc[field_slug]
        geometry = row.geometry
        projected = gpd.GeoSeries([geometry], crs="EPSG:4326").to_crs(5070)
        geometry_area_ha = float(projected.area.iloc[0]) / 10_000.0
        geometry_area_acres = geometry_area_ha * ACRES_PER_HECTARE
        centroid = geometry.centroid
        weather = weather_meta[field_slug]
        field_legacy = legacy_joins[legacy_joins["field_slug"] == field_slug]
        composites_present = bool(
            field_legacy["legacy_ndvi_composite_exists"].all()
        ) and len(field_legacy) == len(config.years)
        sensor_manifests = ndvi_manifests.get(field_slug, {})
        records.append(
            {
                "grower_slug": config.grower_slug,
                "farm_slug": config.farm_slug,
                "field_slug": field_slug,
                "field_registry_id": str(meta["field_id"]),
                "display_name": str(meta.get("display_name", field_slug)),
                "farm_display_name": config.farm_display_name,
                "country": str(row["country"]),
                "state": str(row["state"]),
                "state_fips": str(row["state_fips"]),
                "county_name": str(row["county_name"]),
                "county_fips": str(row["county_fips"]),
                "boundary_year": int(row["year"]) if str(row["year"]).isdigit() else str(row["year"]),
                "boundary_crop_label": str(row["crop"]),
                "boundary_area_ha_est": float(row["area_ha_est"]),
                "boundary_area_acres_est": float(row["area_acres"]),
                "geometry_area_ha": round(geometry_area_ha, 6),
                "geometry_area_acres": round(geometry_area_acres, 6),
                "area_ha_abs_diff": round(abs(geometry_area_ha - float(row["area_ha_est"])), 6),
                "geometry_valid": bool(geometry.is_valid),
                "geometry_type": str(geometry.geom_type),
                "centroid_lon": round(float(centroid.x), 6),
                "centroid_lat": round(float(centroid.y), 6),
                "weather_lat": round(float(weather["lat"]), 6),
                "weather_lon": round(float(weather["lon"]), 6),
                "crs": "EPSG:4326",
                "boundary_source": str(row["source"]),
                "csb_id": str(row["csb_id"]),
                "boundary_path": relative_to_runtime(paths.boundary, config.runtime_base),
                "field_json_path": relative_to_runtime(paths.field_json, config.runtime_base),
                "weather_path": relative_to_runtime(paths.weather, config.runtime_base),
                "ssurgo_map_path": relative_to_runtime(paths.ssurgo_geojson, config.runtime_base),
                "has_boundary": True,
                "has_weather": True,
                "has_ssurgo_horizons": field_slug in ssurgo_fields,
                "has_ssurgo_summary": field_slug in ssurgo_fields,
                "has_ssurgo_map": paths.ssurgo_geojson.is_file(),
                "has_soilgrids": field_slug in soilgrids_fields,
                "has_sentinel": bool(sensor_manifests.get("sentinel")),
                "has_landsat": bool(sensor_manifests.get("landsat")),
                "has_ndvi_composite": composites_present,
                "years_covered": ";".join(str(year) for year in config.years),
                "soil_static_only_note": "Static soil properties; not year-specific",
                "annual_soil_values_included": False,
            }
        )
        geometries.append(geometry)
    attributes = pd.DataFrame(records)
    gdf = gpd.GeoDataFrame(attributes, geometry=geometries, crs="EPSG:4326")
    return gdf, attributes.copy()


def build_field_year_master(
    config: DashboardConfig,
    fields: list[str],
    crop_dominant: pd.DataFrame,
    legacy_joins: pd.DataFrame,
    weather_summaries: dict[tuple[str, int], dict[str, Any]],
    ndvi_info: dict[str, Any],
) -> pd.DataFrame:
    base = crop_dominant.copy()
    base["grower_slug"] = config.grower_slug
    base["farm_slug"] = config.farm_slug
    legacy = legacy_joins.copy()
    legacy = legacy.rename(
        columns={
            "legacy_ndvi_join_crop_name": "legacy_ndvi_join_crop_name",
        }
    )
    merged = base.merge(
        legacy[
            [
                "field_slug",
                "year",
                "legacy_ndvi_join_crop_name",
                "legacy_ndvi_composite_scene_count",
                "legacy_ndvi_composite_tif",
                "legacy_ndvi_composite_exists",
            ]
        ],
        on=["field_slug", "year"],
        how="outer",
        validate="one_to_one",
        indicator=True,
    )
    if not (merged["_merge"] == "both").all():
        raise ValueError("Crop dominant and legacy NDVI joins do not cover identical field-years")
    merged = merged.drop(columns=["_merge"])
    merged["crop_label_changed_from_legacy"] = (
        merged["crop_name"].astype(str) != merged["legacy_ndvi_join_crop_name"].astype(str)
    )
    merged["legacy_crop_unknown_resolved"] = (
        (merged["legacy_ndvi_join_crop_name"].astype(str) == "Unknown")
        & (merged["crop_name"].astype(str) != "Unknown")
    )

    weather_rows = []
    for row in merged.itertuples(index=False):
        summary = weather_summaries[(str(row.field_slug), int(row.year))]
        weather_rows.append(summary)
    weather_frame = pd.DataFrame(weather_rows)
    merged = pd.concat([merged.reset_index(drop=True), weather_frame.reset_index(drop=True)], axis=1)

    sensor_columns = [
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
        "peak_ndvi",
        "peak_date",
        "increase_events",
        "decline_events",
        "stable_events",
        "baseline_observations",
        "largest_increase",
        "largest_decline",
        "scene_dates",
    ]
    for sensor in ["sentinel", "landsat"]:
        summary_rows = []
        for row in merged.itertuples(index=False):
            summary = ndvi_info["summaries"][
                f"{row.field_slug}:{int(row.year)}:{sensor}"
            ]
            item = {}
            for column in sensor_columns:
                value = summary.get(column)
                if column in {
                    "coverage_months",
                    "missing_months",
                    "in_season_missing_months",
                    "scene_dates",
                }:
                    value = ";".join(str(element) for element in (value or []))
                item[f"{sensor}_{column}"] = value
            summary_rows.append(item)
        merged = pd.concat(
            [merged.reset_index(drop=True), pd.DataFrame(summary_rows).reset_index(drop=True)],
            axis=1,
        )

    merged["ndvi_composite_scene_count_matches_sensors"] = (
        pd.to_numeric(merged["legacy_ndvi_composite_scene_count"])
        == pd.to_numeric(merged["sentinel_scene_count"])
        + pd.to_numeric(merged["landsat_scene_count"])
    )
    merged["has_crop"] = True
    merged["has_weather"] = True
    merged["has_sentinel_ndvi"] = pd.to_numeric(merged["sentinel_scene_count"]) > 0
    merged["has_landsat_ndvi"] = pd.to_numeric(merged["landsat_scene_count"]) > 0
    merged["ndvi_composite_sensor_mix"] = "sentinel+landsat"
    merged["annual_soil_values_included"] = False
    merged["soil_is_static"] = True

    def gap_notes(row: Any) -> str:
        notes: list[str] = []
        if not bool(row.weather_complete_calendar_year):
            notes.append("weather_incomplete_calendar_year")
        if int(row.sentinel_in_season_low_quality_scene_count) > 0:
            notes.append(
                f"sentinel_low_quality_in_season_scenes:{int(row.sentinel_in_season_low_quality_scene_count)}"
            )
        if bool(row.sentinel_in_season_coverage_gap):
            notes.append(
                f"sentinel_missing_in_season_months:{row.sentinel_in_season_missing_months}"
            )
        if int(row.landsat_in_season_low_quality_scene_count) > 0:
            notes.append(
                f"landsat_low_quality_in_season_scenes:{int(row.landsat_in_season_low_quality_scene_count)}"
            )
        if int(row.landsat_in_season_no_valid_scene_count) > 0:
            notes.append(
                f"landsat_no_valid_pixels_in_season_scenes:{int(row.landsat_in_season_no_valid_scene_count)}"
            )
        if bool(row.landsat_in_season_coverage_gap):
            notes.append(
                f"landsat_missing_in_season_months:{row.landsat_in_season_missing_months}"
            )
        return ";".join(notes)

    notes = [gap_notes(row) for row in merged.itertuples(index=False)]
    merged["explicit_gap_notes"] = notes
    merged["has_explicit_gap"] = [bool(note) for note in notes]
    merged = _sort_field_frame(merged)
    ordered_first = [
        "grower_slug",
        "farm_slug",
        "field_slug",
        "year",
        "crop_code",
        "crop_name",
        "crop_dominant_pct",
        "crop_dominant_pixel_count",
        "crop_source",
        "crop_composition_pct_sum",
        "crop_component_count",
        "crop_classes",
        "crop_unclassified_pct",
        "crop_unknown_flag",
        "crop_dominant_majority",
        "crop_purity_ge_80pct",
        "legacy_ndvi_join_crop_name",
        "crop_label_changed_from_legacy",
        "legacy_crop_unknown_resolved",
        "legacy_ndvi_composite_scene_count",
        "ndvi_composite_scene_count_matches_sensors",
        "ndvi_composite_sensor_mix",
        "legacy_ndvi_composite_tif",
        "legacy_ndvi_composite_exists",
    ]
    remaining = [column for column in merged.columns if column not in ordered_first]
    return merged[ordered_first + remaining]


def build_soil_tables(
    config: DashboardConfig,
    fields: list[str],
    ssurgo_tables: dict[str, pd.DataFrame],
    soilgrids_stats: pd.DataFrame,
    ssurgo_fractions: dict[str, dict[int, dict[str, Any]]],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    horizons = ssurgo_tables["horizons"]
    horizons_table_rel = relative_to_runtime(
        config.ssurgo_horizons_table, config.runtime_base
    )
    soilgrids_table_rel = relative_to_runtime(
        config.soilgrids_stats_table, config.runtime_base
    )
    records: list[dict[str, Any]] = []
    for row in horizons.itertuples(index=False):
        field_slug = str(row.field_id)
        mukey = int(row.mukey)
        fraction_info = ssurgo_fractions[field_slug].get(mukey)
        if fraction_info is None:
            raise ValueError(
                f"SSURGO map unit {mukey} for {field_slug} missing from soil map GeoJSON"
            )
        depth_label = f"{int(row.hzdept_r)}-{int(row.hzdepb_r)}cm"
        for source_column, property_name, property_label, unit in SSURGO_PROPERTIES:
            value = float(getattr(row, source_column))
            records.append(
                {
                    "soil_record_id": f"ssurgo|{field_slug}|{int(row.source_row_index)}|{property_name}",
                    "grower_slug": config.grower_slug,
                    "farm_slug": config.farm_slug,
                    "field_slug": field_slug,
                    "soil_source": "ssurgo",
                    "aggregation_level": "horizon",
                    "property": property_name,
                    "property_label": property_label,
                    "depth_basis": "ssurgo_horizon_top_lt_30cm",
                    "depth_label": depth_label,
                    "depth_top_cm": int(row.hzdept_r),
                    "depth_bottom_cm": int(row.hzdepb_r),
                    "unit": unit,
                    "value": value,
                    "value_min": np.nan,
                    "value_max": np.nan,
                    "value_stdev": np.nan,
                    "coverage_type": "map_unit_component",
                    "coverage_value": float(row.comppct_r),
                    "coverage_unit": "percent_of_map_unit",
                    "coverage_note": (
                        f"SSURGO component {row.compname} is {int(row.comppct_r)}% of "
                        f"map unit {mukey}; map unit covers "
                        f"{fraction_info['map_unit_area_fraction']:.6f} of field area"
                    ),
                    "map_unit_area_ha": round(fraction_info["map_unit_area_ha"], 6),
                    "map_unit_area_fraction": round(
                        fraction_info["map_unit_area_fraction"], 8
                    ),
                    "mukey": mukey,
                    "compname": str(row.compname),
                    "comppct_r": int(row.comppct_r),
                    "drainagecl": str(row.drainagecl),
                    "n_pixels": np.nan,
                    "nodata_ratio": np.nan,
                    "scale_factor": np.nan,
                    "source_band": "",
                    "source_url": SSURGO_SOURCE_URL,
                    "accessed_at": "",
                    "gdal_version": "",
                    "source_table": horizons_table_rel,
                    "source_row_index": int(row.source_row_index),
                    "note": "",
                }
            )
    depth_pattern = re.compile(r"^(\d+)-(\d+)cm$")
    nodata_pattern = re.compile(r"nodata_ratio=([0-9.]+)")
    for row in soilgrids_stats.itertuples(index=False):
        band = str(row.band)
        property_name, property_label = SOILGRIDS_PROPERTIES[band]
        depth_label = str(row.depth)
        match = depth_pattern.match(depth_label)
        if not match:
            raise ValueError(f"Unexpected SoilGrids depth label: {depth_label}")
        depth_top, depth_bottom = int(match.group(1)), int(match.group(2))
        note = str(row.note)
        nodata_match = nodata_pattern.search(note)
        nodata_ratio = float(nodata_match.group(1)) if nodata_match else np.nan
        n_pixels = int(row.n_pixels)
        records.append(
            {
                "soil_record_id": f"soilgrids_250m|{row.field_id}|{band}|{depth_label}",
                "grower_slug": config.grower_slug,
                "farm_slug": config.farm_slug,
                "field_slug": str(row.field_id),
                "soil_source": "soilgrids_250m",
                "aggregation_level": "zonal_stat_250m",
                "property": property_name,
                "property_label": property_label,
                "depth_basis": "soilgrids_standard_interval",
                "depth_label": depth_label,
                "depth_top_cm": depth_top,
                "depth_bottom_cm": depth_bottom,
                "unit": str(row.unit),
                "value": float(row.mean),
                "value_min": float(row.min),
                "value_max": float(row.max),
                "value_stdev": float(row.stdev),
                "coverage_type": "soilgrids_zonal_pixels",
                "coverage_value": float(n_pixels),
                "coverage_unit": "pixels",
                "coverage_note": (
                    f"n_pixels={n_pixels}; "
                    f"nodata_ratio={nodata_ratio if not np.isnan(nodata_ratio) else 'n/a'}"
                ),
                "map_unit_area_ha": np.nan,
                "map_unit_area_fraction": np.nan,
                "mukey": np.nan,
                "compname": "",
                "comppct_r": np.nan,
                "drainagecl": "",
                "n_pixels": n_pixels,
                "nodata_ratio": nodata_ratio,
                "scale_factor": float(row.scale),
                "source_band": band,
                "source_url": str(row.source_url),
                "accessed_at": str(row.accessed_at),
                "gdal_version": str(row.gdal_version),
                "source_table": soilgrids_table_rel,
                "source_row_index": int(row.source_row_index),
                "note": note,
            }
        )
    soil_properties = pd.DataFrame(records)[SOIL_PROPERTY_COLUMNS]
    soil_properties["_field_order"] = soil_properties["field_slug"].map(
        {field: idx for idx, field in enumerate(sorted(fields, key=natural_sort_key))}
    )
    soil_properties["_source_order"] = soil_properties["soil_source"].map(
        {"ssurgo": 0, "soilgrids_250m": 1}
    )
    soil_properties = (
        soil_properties.sort_values(
            ["_field_order", "_source_order", "depth_top_cm", "property", "soil_record_id"]
        )
        .drop(columns=["_field_order", "_source_order"])
        .reset_index(drop=True)
    )

    summary = ssurgo_tables["summary"].copy()
    summary = summary.rename(columns={"field_id": "field_slug"})
    summary.insert(0, "farm_slug", config.farm_slug)
    summary.insert(0, "grower_slug", config.grower_slug)
    for legacy_column in ["ph_constraint", "erosion_risk"]:
        if legacy_column in summary.columns:
            summary = summary.drop(columns=[legacy_column])
    summary["summary_method"] = "legacy_unweighted_horizon_summary"
    summary = summary.drop(columns=["source_row_index"], errors="ignore")
    summary = _sort_field_frame(summary)
    return soil_properties, summary


def build_coverage_by_field_year(field_year_master: pd.DataFrame) -> pd.DataFrame:
    columns = [
        "grower_slug",
        "farm_slug",
        "field_slug",
        "year",
        "crop_name",
        "crop_dominant_pct",
        "crop_composition_pct_sum",
        "crop_unclassified_pct",
        "crop_label_changed_from_legacy",
        "legacy_crop_unknown_resolved",
        "weather_complete_calendar_year",
        "weather_missing_days",
        "sentinel_year_status",
        "sentinel_scene_count",
        "sentinel_in_season_scene_count",
        "sentinel_in_season_low_quality_scene_count",
        "sentinel_in_season_missing_months",
        "sentinel_in_season_coverage_gap",
        "landsat_year_status",
        "landsat_scene_count",
        "landsat_in_season_scene_count",
        "landsat_in_season_eligible_scene_count",
        "landsat_in_season_low_quality_scene_count",
        "landsat_in_season_no_valid_scene_count",
        "landsat_missing_months",
        "landsat_in_season_missing_months",
        "landsat_in_season_coverage_gap",
        "ndvi_composite_scene_count_matches_sensors",
        "legacy_ndvi_composite_scene_count",
        "legacy_ndvi_composite_tif",
        "legacy_ndvi_composite_exists",
        "explicit_gap_notes",
        "has_explicit_gap",
    ]
    return field_year_master[columns].copy()


def _collect_source_provenance(
    config: DashboardConfig,
    fields: list[str],
    ndvi_info: dict[str, Any],
) -> dict[str, Any]:
    primary = {
        "config": file_record(config.config_path, config.runtime_base),
        "farm_metadata": file_record(config.farm_json_path, config.runtime_base),
        "farm_boundary": file_record(
            config.farm_root / "boundary" / "field_boundaries.geojson",
            config.runtime_base,
        ),
        "farm_weather_table": file_record(config.farm_weather_table, config.runtime_base),
        "authoritative_crop_table": file_record(
            config.authoritative_crop_table, config.runtime_base
        ),
        "ssurgo_horizons_table": file_record(
            config.ssurgo_horizons_table, config.runtime_base
        ),
        "ssurgo_summary_table": file_record(
            config.ssurgo_summary_table, config.runtime_base
        ),
        "soilgrids_stats_table": file_record(
            config.soilgrids_stats_table, config.runtime_base
        ),
        "phase2_baseline_manifest": file_record(
            config.baseline_manifest, config.runtime_base
        ),
        "phase2_baseline_summary": file_record(
            config.phase2_baseline_summary, config.runtime_base
        ),
    }
    for name, relative in [
        ("phase2_soil_extension_provenance", "manifests/phase2_soil_extension_provenance.json"),
        ("phase2_ndvi_extension_provenance", "manifests/phase2_ndvi_extension_provenance.json"),
    ]:
        path = config.farm_root / relative
        primary[name] = file_record(path, config.runtime_base)
    if config.sentinel2_correction_enabled and config.sentinel2_metadata_path is not None:
        primary["sentinel2_scene_metadata_snapshot"] = {
            **file_record(config.sentinel2_metadata_path, config.sentinel2_metadata_path.parent),
            "relative_path": config.sentinel2_metadata_path.name,
            "sha256": config.sentinel2_metadata_sha256,
        }
    per_field: dict[str, Any] = {}
    for field_slug in sorted(fields, key=natural_sort_key):
        paths = resolve_field_paths(config, field_slug)
        manifest_info = ndvi_info["manifests"][field_slug]
        sentinel_tifs = [
            config.runtime_base / tif
            for year in manifest_info["sentinel"]["years"].values()
            for tif in year["ndvi_tifs"]
        ]
        landsat_tifs = [
            config.runtime_base / tif
            for year in manifest_info["landsat"]["years"].values()
            for tif in year["ndvi_tifs"]
        ]
        sentinel_raw_tifs = [
            config.runtime_base / tif
            for year in manifest_info["sentinel"]["years"].values()
            for tif in year.get("raw_tifs", [])
        ]
        composite_paths = [
            config.runtime_base
            / str(path)
            for path in pd.read_csv(paths.ndvi_join)["composite_tif"].tolist()
        ]
        soilgrids_rasters = sorted(
            (config.runtime_base / "shared" / "soilgrids" / field_slug).glob("*.tif")
        )
        per_field[field_slug] = {
            "field_metadata": file_record(paths.field_json, config.runtime_base),
            "boundary": file_record(paths.boundary, config.runtime_base),
            "weather": file_record(paths.weather, config.runtime_base),
            "ssurgo_map": file_record(paths.ssurgo_geojson, config.runtime_base),
            "sentinel_manifest": file_record(
                paths.sentinel_manifest, config.runtime_base
            ),
            "landsat_manifest": file_record(
                paths.landsat_manifest, config.runtime_base
            ),
            "legacy_ndvi_join": file_record(paths.ndvi_join, config.runtime_base),
            "ndvi_yearly_summary": file_record(
                paths.ndvi_yearly_summary, config.runtime_base
            ),
            "ndvi_card_summary": file_record(
                paths.ndvi_card_summary, config.runtime_base
            ),
            "sentinel_ndvi_tifs": hash_path_list(sentinel_tifs, config.runtime_base),
            "landsat_ndvi_tifs": hash_path_list(landsat_tifs, config.runtime_base),
            **(
                {
                    "sentinel_raw_tiffs": hash_path_list(
                        sentinel_raw_tifs, config.runtime_base
                    )
                }
                if config.sentinel2_correction_enabled
                else {}
            ),
            "ndvi_composites": hash_path_list(composite_paths, config.runtime_base),
            "soilgrids_rasters": hash_path_list(
                soilgrids_rasters, config.runtime_base
            ),
        }
    return {"primary_tables": primary, "fields": per_field}


def _coverage_summary(
    config: DashboardConfig,
    field_master: pd.DataFrame,
    field_year_master: pd.DataFrame,
    daily_weather: pd.DataFrame,
    observations: pd.DataFrame,
    soil_properties: pd.DataFrame,
    soil_summary: pd.DataFrame,
) -> dict[str, Any]:
    crop_counts = (
        field_year_master["crop_name"].value_counts().sort_index().to_dict()
    )
    sentinel = observations[observations["sensor"] == "sentinel"]
    landsat = observations[observations["sensor"] == "landsat"]
    landsat_in_season = landsat[landsat["in_growing_season"]]
    sentinel_in_season = sentinel[sentinel["in_growing_season"]]

    def sensor_summary(frame: pd.DataFrame, in_season: pd.DataFrame) -> dict[str, Any]:
        return {
            "scenes": int(len(frame)),
            "field_years": int(
                frame.groupby(["field_slug", "year"]).ngroups
            ),
            "in_season_scenes": int(len(in_season)),
            "in_season_eligible_scenes": int(
                (in_season["quality_flag"] == "ok").sum()
            ),
            "in_season_low_valid_fraction_scenes": int(
                (in_season["quality_flag"] == "low_valid_fraction").sum()
            ),
            "in_season_no_valid_pixels_scenes": int(
                (in_season["quality_flag"] == "no_valid_pixels").sum()
            ),
            "out_of_season_scenes": int((~frame["in_growing_season"]).sum()),
            "min_valid_fraction_all_scenes": float(frame["valid_fraction"].min()),
            "min_valid_fraction_eligible_in_season": (
                float(in_season.loc[in_season["quality_flag"] == "ok", "valid_fraction"].min())
                if (in_season["quality_flag"] == "ok").any()
                else None
            ),
            "missing_months_field_years": int(
                (
                    field_year_master[f"{'sentinel' if frame is sentinel else 'landsat'}_missing_months"]
                    .astype(str)
                    .str.len()
                    > 0
                ).sum()
            ),
            "in_season_coverage_gap_field_years": int(
                field_year_master[
                    f"{'sentinel' if frame is sentinel else 'landsat'}_in_season_coverage_gap"
                ]
                .astype(bool)
                .sum()
            ),
            "quality_flag_counts": {
                str(key): int(value)
                for key, value in frame["quality_flag"].value_counts().sort_index().items()
            },
        }

    soil_sources = {}
    for source, group in soil_properties.groupby("soil_source", sort=True):
        soil_sources[str(source)] = {
            "long_property_rows": int(len(group)),
            "fields": int(group["field_slug"].nunique()),
            "properties": sorted(group["property"].unique().tolist()),
            "depth_labels": sorted(group["depth_label"].unique().tolist()),
            "depth_top_cm_min": int(group["depth_top_cm"].min()),
            "depth_bottom_cm_max": int(group["depth_bottom_cm"].max()),
            "units_by_property": {
                str(prop): sorted(part["unit"].unique().tolist())
                for prop, part in group.groupby("property", sort=True)
            },
        }
    gaps: list[dict[str, Any]] = []
    gap_rows = field_year_master[field_year_master["has_explicit_gap"]]
    for row in gap_rows.itertuples(index=False):
        gaps.append(
            {
                "gap_type": "annual_observation_coverage",
                "field_slug": str(row.field_slug),
                "year": int(row.year),
                "notes": str(row.explicit_gap_notes),
                "landsat_in_season_missing_months": [
                    int(item)
                    for item in str(row.landsat_in_season_missing_months).split(";")
                    if item
                ],
                "landsat_in_season_low_quality_scene_count": int(
                    row.landsat_in_season_low_quality_scene_count
                ),
                "landsat_in_season_no_valid_scene_count": int(
                    row.landsat_in_season_no_valid_scene_count
                ),
            }
        )
    legacy_resolved = field_year_master[field_year_master["legacy_crop_unknown_resolved"]]
    static_gaps = [
        {
            "gap_type": "soilgrids_missing_property",
            "soil_source": "soilgrids_250m",
            "property": "available_water_capacity",
            "note": "SoilGrids release used has no available-water-capacity band; no value is imputed.",
        },
        {
            "gap_type": "soilgrids_resolution",
            "soil_source": "soilgrids_250m",
            "note": "250 m global gridded product is coarser than SSURGO map units; zonal stats cover only 0-5, 5-15, and 15-30 cm.",
        },
        {
            "gap_type": "ssurgo_depth_scope",
            "soil_source": "ssurgo",
            "note": "Existing SSURGO horizon table includes horizons with hzdept_r < 30 cm; horizon bottoms may extend deeper than 30 cm.",
        },
        {
            "gap_type": "ssurgo_legacy_summary",
            "soil_source": "ssurgo",
            "note": "Legacy summary means and AWC sum are unweighted by horizon thickness/component share; legacy placeholder ph_constraint/erosion_risk columns are excluded from the integrated soil summary.",
        },
        {
            "gap_type": "weather_grid_cell",
            "note": "Weather is NASA POWER grid-cell data, not field-measured weather.",
        },
        {
            "gap_type": "scope_not_included",
            "note": "No yield, management/input history, or causal/prescriptive claims are included; no composite soil-health score is computed.",
        },
        {
            "gap_type": "assignment3_dashboards",
            "note": "Assignment 3 field-season dashboards exist only for ia-r3; other fields have NDVI composites/cards/joins but no rendered field-season dashboard artifacts.",
        },
    ]
    return {
        "fields": int(len(field_master)),
        "field_years": int(len(field_year_master)),
        "years": list(config.years),
        "crop": {
            "field_years_resolved": int(len(field_year_master)),
            "unknown_crop_field_years": int(
                (field_year_master["crop_name"].astype(str).str.lower() == "unknown").sum()
            ),
            "legacy_unknown_crop_field_years": int(
                (field_year_master["legacy_ndvi_join_crop_name"].astype(str) == "Unknown").sum()
            ),
            "legacy_unknown_crop_field_years_resolved": int(len(legacy_resolved)),
            "crop_counts": crop_counts,
            "dominant_share_min_pct": float(field_year_master["crop_dominant_pct"].min()),
            "dominant_share_median_pct": float(
                field_year_master["crop_dominant_pct"].median()
            ),
            "composition_pct_sum_min": float(
                field_year_master["crop_composition_pct_sum"].min()
            ),
            "composition_pct_sum_max": float(
                field_year_master["crop_composition_pct_sum"].max()
            ),
            "all_dominant_majority": bool(
                field_year_master["crop_dominant_majority"].all()
            ),
            "all_dominant_share_ge_80pct": bool(
                field_year_master["crop_purity_ge_80pct"].all()
            ),
            "legacy_crop_unknown_resolved_field_years": [
                {"field_slug": str(row.field_slug), "year": int(row.year)}
                for row in legacy_resolved.itertuples(index=False)
            ],
        },
        "weather": {
            "field_years": int(
                daily_weather.groupby(["field_slug", "year"]).ngroups
            ),
            "rows": int(len(daily_weather)),
            "rows_by_year": {
                str(int(year)): int(count)
                for year, count in daily_weather["year"].value_counts().sort_index().items()
            },
            "growing_season_rows": int(daily_weather["in_growing_season"].sum()),
            "full_calendar_year_field_years": int(
                field_year_master["weather_complete_calendar_year"].astype(bool).sum()
            ),
            "missing_days_total": int(
                field_year_master["weather_missing_days"].sum()
            ),
            "source": "nasa_power",
            "growing_season_label": growing_season_label(),
            "gdd_formula": "max(0, min((T2M_MAX + T2M_MIN) / 2, 30) - 10)",
            "gdd_base_c": GDD_BASE_C,
            "gdd_cap_c": GDD_CAP_C,
            "gdd_milestones_c_day": list(GDD_MILESTONES_C_DAY),
            "heavy_precipitation_mm": HEAVY_PRECIPITATION_MM,
            "hot_day_c": HOT_DAY_C,
            "extreme_heat_c": EXTREME_HEAT_C,
            "frost_c": FROST_C,
        },
        "ndvi": {
            "sensors": {
                "sentinel": sensor_summary(sentinel, sentinel_in_season),
                "landsat": sensor_summary(landsat, landsat_in_season),
            },
            "no_interpolation": True,
            "change_threshold": NDVI_CHANGE_THRESHOLD,
            "min_valid_fraction_threshold": DEFAULT_MIN_VALID_FRACTION,
            "combined_composite_scene_count_matches_sensors_field_years": int(
                field_year_master["ndvi_composite_scene_count_matches_sensors"]
                .astype(bool)
                .sum()
            ),
        },
        "soil": {
            "static_only": True,
            "sources": soil_sources,
            "ssurgo_summary_rows": int(len(soil_summary)),
            "ssurgo_summary_fields": int(soil_summary["field_slug"].nunique()),
            "legacy_placeholder_columns_excluded": [
                "ph_constraint",
                "erosion_risk",
            ],
        },
        "gaps": gaps,
        "static_gaps": static_gaps,
    }


def write_integrated_outputs(
    config: DashboardConfig,
    output_dir: Path,
    field_master: gpd.GeoDataFrame,
    field_master_csv: pd.DataFrame,
    field_year_master: pd.DataFrame,
    daily_weather: pd.DataFrame,
    observations: pd.DataFrame,
    soil_properties: pd.DataFrame,
    soil_summary: pd.DataFrame,
    coverage_by_field_year: pd.DataFrame,
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "field_master_geojson": output_dir / "field_master.geojson",
        "field_master_csv": output_dir / "field_master.csv",
        "field_year_master_csv": output_dir / "field_year_master.csv",
        "daily_weather_csv": output_dir / "daily_weather.csv",
        "ndvi_observations_csv": output_dir / "ndvi_observations.csv",
        "soil_properties_csv": output_dir / "soil_properties.csv",
        "soil_ssurgo_summary_csv": output_dir / "soil_ssurgo_summary.csv",
        "coverage_by_field_year_csv": output_dir / "data_coverage_by_field_year.csv",
    }
    write_csv(field_master_csv, paths["field_master_csv"])
    field_master.to_file(
        paths["field_master_geojson"],
        driver="GeoJSON",
        engine="pyogrio",
        index=False,
    )
    write_csv(field_year_master, paths["field_year_master_csv"])
    write_csv(daily_weather, paths["daily_weather_csv"])
    write_csv(observations, paths["ndvi_observations_csv"])
    write_csv(soil_properties, paths["soil_properties_csv"])
    write_csv(soil_summary, paths["soil_ssurgo_summary_csv"])
    write_csv(coverage_by_field_year, paths["coverage_by_field_year_csv"])
    return paths


def build_integrated_dataset(
    config: DashboardConfig,
    output_dir: str | Path | None = None,
    check_preservation: bool = True,
    hash_all_baseline: bool = False,
) -> dict[str, Any]:
    """Build, validate inputs, write integrated outputs, and write the manifest."""
    fields = discover_fields(config)
    field_years = discover_field_years(config, fields)
    farm_meta = load_farm_metadata(config)
    field_meta_map = {
        field_slug: load_field_metadata(config, field_slug) for field_slug in fields
    }
    farm_boundary, _ = load_boundaries(config, fields)
    crop_data = load_crop_composition(config, fields)
    legacy_joins = load_legacy_ndvi_joins(config, fields)
    ssurgo_tables = load_ssurgo_tables(config, fields)
    soilgrids_stats = load_soilgrids_stats(config, fields)
    ssurgo_fractions = {
        field_slug: load_ssurgo_map_unit_fractions(
            config,
            field_slug,
            set(
                int(value)
                for value in ssurgo_tables["horizons"].loc[
                    ssurgo_tables["horizons"]["field_id"] == field_slug, "mukey"
                ].unique()
            ),
        )
        for field_slug in sorted(fields, key=natural_sort_key)
    }
    daily_weather, weather_summaries, weather_meta = build_daily_weather(config, fields)
    observations, ndvi_info = extract_all_ndvi_observations(config, fields)
    field_master_gdf, field_master_csv = build_field_master(
        config,
        fields,
        farm_meta,
        farm_boundary,
        weather_meta,
        set(ssurgo_tables["horizons"]["field_id"]),
        set(soilgrids_stats["field_id"]),
        legacy_joins,
        ndvi_info["manifests"],
    )
    field_year_master = build_field_year_master(
        config,
        fields,
        crop_data["dominant"],
        legacy_joins,
        weather_summaries,
        ndvi_info,
    )
    soil_properties, soil_summary = build_soil_tables(
        config,
        fields,
        ssurgo_tables,
        soilgrids_stats,
        ssurgo_fractions,
    )
    coverage_by_field_year = build_coverage_by_field_year(field_year_master)
    target_dir = Path(output_dir).expanduser().resolve() if output_dir else config.output_dir
    output_paths = write_integrated_outputs(
        config,
        target_dir,
        field_master_gdf,
        field_master_csv,
        field_year_master,
        daily_weather,
        observations,
        soil_properties,
        soil_summary,
        coverage_by_field_year,
    )
    coverage = _coverage_summary(
        config,
        field_master_csv,
        field_year_master,
        daily_weather,
        observations,
        soil_properties,
        soil_summary,
    )
    coverage["fields"] = len(fields)
    coverage["field_years"] = len(field_years)
    coverage["farm_metadata_display_name"] = farm_meta.get("display_name")
    source_inputs = _collect_source_provenance(config, fields, ndvi_info)
    outputs = {}
    table_specs = {
        "field_master_geojson": ("field_slug", len(field_master_gdf), "EPSG:4326"),
        "field_master_csv": ("field_slug", len(field_master_csv), None),
        "field_year_master_csv": ("field_slug+year", len(field_year_master), None),
        "daily_weather_csv": ("field_slug+date", len(daily_weather), None),
        "ndvi_observations_csv": ("field_slug+sensor+scene_date+scene_id", len(observations), None),
        "soil_properties_csv": ("soil_record_id", len(soil_properties), None),
        "soil_ssurgo_summary_csv": ("field_slug", len(soil_summary), None),
        "coverage_by_field_year_csv": ("field_slug+year", len(coverage_by_field_year), None),
    }
    table_frames = {
        "field_master_geojson": field_master_gdf,
        "field_master_csv": field_master_csv,
        "field_year_master_csv": field_year_master,
        "daily_weather_csv": daily_weather,
        "ndvi_observations_csv": observations,
        "soil_properties_csv": soil_properties,
        "soil_ssurgo_summary_csv": soil_summary,
        "coverage_by_field_year_csv": coverage_by_field_year,
    }
    for key, path in output_paths.items():
        primary_key, rows, crs = table_specs[key]
        record = file_record(path, config.runtime_base)
        record.update(
            {
                "rows": int(rows),
                "primary_key": primary_key,
                "columns": [
                    column
                    for column in table_frames[key].columns
                    if column != "geometry"
                ],
                "crs": crs,
            }
        )
        outputs[key] = record

    preservation = None
    if check_preservation:
        if config.approved_new_output_prefixes:
            expected_prefixes = list(config.approved_runtime_prefixes)
        else:
            try:
                output_relative = target_dir.relative_to(config.runtime_base).as_posix()
                expected_prefixes = [output_relative]
            except ValueError:
                expected_prefixes = []
        preservation = compare_runtime_to_baseline(
            config.runtime_base,
            config.baseline_manifest,
            expected_new_prefixes=expected_prefixes,
            hash_all=hash_all_baseline,
        )
    manifest_schema_version = (
        "2.0" if config.sentinel2_correction_enabled else "1.0"
    )
    manifest = {
        "schema_version": manifest_schema_version,
        "phase": config.raw.get("phase"),
        "project": config.raw.get("project"),
        "generated_at_utc": utc_now_iso(),
        "config": {
            "path": str(config.config_path),
            "sha256": config.config_sha256,
            "config_version": config.raw.get("config_version"),
        },
        "scope": {
            "grower_slug": config.grower_slug,
            "farm_slug": config.farm_slug,
            "farm_display_name": config.farm_display_name,
            "runtime_farm_display_name": farm_meta.get("display_name"),
            "state": farm_meta.get("state"),
            "country": farm_meta.get("country"),
            "years": list(config.years),
            "fields": list(sorted(fields, key=natural_sort_key)),
            "field_count": len(fields),
            "field_year_count": len(field_years),
            "output_dir": relative_to_runtime(target_dir, config.runtime_base),
        },
        "definitions": {
            **config.definitions,
            "growing_season_label": growing_season_label(),
            "gdd_base_c": GDD_BASE_C,
            "gdd_cap_c": GDD_CAP_C,
            "gdd_milestones_c_day": list(GDD_MILESTONES_C_DAY),
            "heavy_precipitation_mm": HEAVY_PRECIPITATION_MM,
            "hot_day_c": HOT_DAY_C,
            "extreme_heat_c": EXTREME_HEAT_C,
            "frost_c": FROST_C,
            "ndvi_change_threshold": NDVI_CHANGE_THRESHOLD,
            "min_valid_fraction": DEFAULT_MIN_VALID_FRACTION,
        },
        "units": {
            "weather": {
                "T2M": "degC",
                "T2M_MAX": "degC",
                "T2M_MIN": "degC",
                "tmean_c": "degC",
                "tmean_capped_c": "degC",
                "PRECTOTCORR": "mm/day",
                "ALLSKY_SFC_SW_DWN": "MJ/m2/day",
                "RH2M": "%",
                "WS10M": "m/s",
                "gdd_c_day": "degC-day",
                "gdd_cumulative_c_day": "degC-day",
                "lat": "decimal_degrees",
                "lon": "decimal_degrees",
            },
            "ndvi": {
                "mean_ndvi": "index (-1 to 1)",
                "std_ndvi": "index",
                "min_ndvi": "index (-1 to 1)",
                "max_ndvi": "index (-1 to 1)",
                "p10_ndvi": "index (-1 to 1)",
                "p50_ndvi": "index (-1 to 1)",
                "p90_ndvi": "index (-1 to 1)",
                "ndvi_delta": "index difference",
                "valid_fraction": "fraction (0 to 1)",
                "cloud_cover_pct": "%",
            },
            "geometry": {
                "geometry_area_ha": "ha",
                "geometry_area_acres": "acres",
                "boundary_area_ha_est": "ha",
                "boundary_area_acres_est": "acres",
                "centroid_lon": "decimal_degrees",
                "centroid_lat": "decimal_degrees",
            },
            "crop": {
                "crop_dominant_pct": "% of field pixels",
                "crop_composition_pct_sum": "% of field pixels",
                "crop_unclassified_pct": "% of field pixels",
            },
            "soil": {
                "ssurgo_om_r": "%",
                "ssurgo_ph1to1h2o_r": "pH (1:1 H2O)",
                "ssurgo_awc_r": "cm/cm",
                "ssurgo_claytotal_r": "%",
                "ssurgo_sandtotal_r": "%",
                "ssurgo_silttotal_r": "%",
                "ssurgo_dbthirdbar_r": "g/cm3",
                "ssurgo_cec7_r": "cmol(+)/kg",
                "soilgrids_units_by_band": {
                    band: spec["unit"] for band, spec in BAND_SPECS.items()
                },
                "soilgrids_scale_factor_by_band": {
                    band: float(spec["scale"]) for band, spec in BAND_SPECS.items()
                },
                "map_unit_area_ha": "ha",
                "map_unit_area_fraction": "fraction (0 to 1)",
                "coverage_value": "percent_of_map_unit for SSURGO; pixels for SoilGrids",
            },
        },
        "source_inputs": source_inputs,
        "outputs": outputs,
        "coverage": coverage,
        "limitations": config.limitations,
        "preservation": preservation,
        "validation": {
            "status": "not_yet_run",
            "report_path": "validation_report.json",
        },
    }
    if ndvi_info.get("correction"):
        manifest["sentinel2_correction"] = ndvi_info["correction"]
    manifest_path = target_dir / "data_coverage_manifest.json"
    write_json(manifest_path, manifest)
    return {
        "tables": {
            "field_master": field_master_gdf,
            "field_master_csv": field_master_csv,
            "field_year_master": field_year_master,
            "daily_weather": daily_weather,
            "ndvi_observations": observations,
            "soil_properties": soil_properties,
            "soil_ssurgo_summary": soil_summary,
            "coverage_by_field_year": coverage_by_field_year,
        },
        "output_paths": output_paths,
        "manifest_path": manifest_path,
        "manifest": manifest,
    }
