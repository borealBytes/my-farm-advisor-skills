"""Unit tests for the Phase 4 analytical metrics and soil intelligence layer."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

_SKILL_ROOT = Path(__file__).resolve().parents[1]
_SRC = _SKILL_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from row_crop_dashboard.analytics_benchmarking import (  # noqa: E402
    build_farm_benchmark_averages,
    build_field_benchmark_metrics,
)
from row_crop_dashboard.analytics_build import (  # noqa: E402
    JSON_OUTPUT_FILES,
    OUTPUT_SPECS,
    _write_analytics_outputs,
)
from row_crop_dashboard.analytics_interpretation import (  # noqa: E402
    build_farm_summary,
    build_insights,
    build_missing_data_notices,
    insights_to_frame,
)
from row_crop_dashboard.analytics_math import (  # noqa: E402
    acreage_weighted_average,
    as_bool,
    field_count_average,
    finite_float,
    join_semicolon,
    linear_trend,
    percent_departure,
    rank_descending,
    round_series,
    valid_pair_count,
)
from row_crop_dashboard.analytics_ndvi import (  # noqa: E402
    build_ndvi_consecutive_changes,
    build_ndvi_field_sensor_summary,
    build_ndvi_field_year_sensor_summary,
    build_ndvi_farm_year_sensor_summary,
    build_ndvi_historical_comparisons,
)
from row_crop_dashboard.analytics_overview import (  # noqa: E402
    build_annual_crop_distribution,
    build_crop_composition_summary,
    build_field_crop_rotation_history,
    build_field_overview,
    build_field_year_crop_rotation,
)
from row_crop_dashboard.analytics_soil import (  # noqa: E402
    SOILGRIDS_DEPTH_WEIGHTS,
    SOILGRIDS_SOURCE,
    SOILGRIDS_UNWEIGHTED_METHOD,
    SOILGRIDS_WEIGHTED_METHOD,
    SSURGO_SOURCE,
    SSURGO_UNWEIGHTED_METHOD,
    SSURGO_WEIGHTED_METHOD,
    build_soil_awc_availability,
    build_soil_farm_summary,
    build_soil_ssurgo_depth_profile,
    build_soil_ssurgo_drainage_summary,
    build_soil_ssurgo_field_property_summary,
    build_soil_ssurgo_map_unit_composition,
    build_soilgrids_0_30cm_summary,
    build_soilgrids_depth_profile,
)
from row_crop_dashboard.analytics_validation import (  # noqa: E402
    EXPLICIT_NEGATION_MARKERS,
    FORBIDDEN_INSIGHT_PATTERNS,
)
from row_crop_dashboard.analytics_weather import (  # noqa: E402
    WEATHER_METRIC_SPECS,
    build_weather_event_days,
    build_weather_farm_period_summary,
    build_weather_farm_year_summary,
    build_weather_field_year_metrics,
    build_weather_historical_comparisons,
)
from row_crop_dashboard.provenance import write_csv, write_json  # noqa: E402


# ---------------------------------------------------------------------------
# Shared synthetic fixtures
# ---------------------------------------------------------------------------


def _field_master() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "field_slug": "ia-r1",
                "field_registry_id": "IA_R1",
                "display_name": "Field 1",
                "county_name": "Story",
                "state": "IA",
                "centroid_lon": -93.60,
                "centroid_lat": 42.00,
                "geometry_area_ha": 40.4686,
                "geometry_area_acres": 100.0,
                "has_boundary": True,
                "has_weather": True,
                "has_ssurgo_horizons": True,
                "has_ssurgo_summary": True,
                "has_ssurgo_map": True,
                "has_soilgrids": True,
                "has_sentinel": True,
                "has_landsat": True,
                "has_ndvi_composite": True,
            },
            {
                "field_slug": "ia-r2",
                "field_registry_id": "IA_R2",
                "display_name": "Field 2",
                "county_name": "Story",
                "state": "IA",
                "centroid_lon": -93.61,
                "centroid_lat": 42.01,
                "geometry_area_ha": 121.4058,
                "geometry_area_acres": 300.0,
                "has_boundary": True,
                "has_weather": True,
                "has_ssurgo_horizons": True,
                "has_ssurgo_summary": True,
                "has_ssurgo_map": True,
                "has_soilgrids": True,
                "has_sentinel": True,
                "has_landsat": True,
                "has_ndvi_composite": True,
            },
        ]
    )


def _sensor_coverage_columns(sensor: str, *, gap: bool = False) -> dict[str, object]:
    return {
        f"{sensor}_year_status": "complete",
        f"{sensor}_coverage_status": "complete",
        f"{sensor}_scene_count": 2,
        f"{sensor}_in_season_scene_count": 2,
        f"{sensor}_in_season_eligible_scene_count": 2,
        f"{sensor}_in_season_low_quality_scene_count": 0,
        f"{sensor}_in_season_no_valid_scene_count": 0,
        f"{sensor}_coverage_months": "5;7",
        f"{sensor}_missing_months": "7" if gap else "",
        f"{sensor}_in_season_missing_months": "7" if gap else "",
        f"{sensor}_in_season_coverage_gap": bool(gap),
        f"{sensor}_min_valid_fraction_threshold": 0.8,
        f"{sensor}_min_valid_fraction_eligible": 0.9,
        f"{sensor}_min_valid_fraction_all_in_season": 0.9,
        f"{sensor}_scene_dates": "2023-05-01;2023-07-01",
    }


def _base_field_year_master(
    years: tuple[int, ...] = (2023, 2024),
    *,
    crop_sequences: dict[str, list[str]] | None = None,
    gap_notes: dict[tuple[str, int], str] | None = None,
) -> pd.DataFrame:
    fields = ["ia-r1", "ia-r2"]
    if crop_sequences is None:
        crop_sequences = {
            "ia-r1": ["Corn", "Soybeans", "Corn"][: len(years)],
            "ia-r2": ["Soybeans", "Soybeans", "Corn"][: len(years)],
        }
    gap_notes = gap_notes or {}
    sentinel_peaks = {
        ("ia-r1", 2023): (0.70, "2023-07-01"),
        ("ia-r1", 2024): (0.60, "2024-07-01"),
        ("ia-r2", 2023): (0.65, "2023-07-01"),
        ("ia-r2", 2024): (np.nan, ""),
    }
    landsat_peaks = {
        ("ia-r1", 2023): (np.nan, ""),
        ("ia-r1", 2024): (0.55, "2024-07-15"),
        ("ia-r2", 2023): (0.60, "2023-07-15"),
        ("ia-r2", 2024): (np.nan, ""),
    }
    rows: list[dict[str, object]] = []
    for field_slug in fields:
        for index, year in enumerate(years):
            crop_name = crop_sequences[field_slug][index]
            gap = gap_notes.get((field_slug, int(year)), "")
            sentinel_peak, sentinel_date = sentinel_peaks.get(
                (field_slug, int(year)), (np.nan, "")
            )
            landsat_peak, landsat_date = landsat_peaks.get(
                (field_slug, int(year)), (np.nan, "")
            )
            record: dict[str, object] = {
                "field_slug": field_slug,
                "year": int(year),
                "crop_code": 1 if crop_name == "Corn" else 5,
                "crop_name": crop_name,
                "crop_dominant_pct": 95.0,
                "crop_dominant_pixel_count": 950,
                "crop_source": "cdl",
                "crop_composition_pct_sum": 99.0,
                "crop_component_count": 2,
                "crop_classes": f"{crop_name}:95.00;Other:4.00",
                "crop_unclassified_pct": 1.0,
                "crop_unknown_flag": False,
                "crop_dominant_majority": True,
                "crop_purity_ge_80pct": True,
                "sentinel_peak_ndvi": sentinel_peak,
                "sentinel_peak_date": sentinel_date,
                "landsat_peak_ndvi": landsat_peak,
                "landsat_peak_date": landsat_date,
                "has_explicit_gap": bool(gap),
                "explicit_gap_notes": gap,
                "weather_complete_calendar_year": True,
                "weather_missing_days": 0,
                "weather_rows_full_year": 366 if year % 4 == 0 else 365,
                "weather_source": "nasa_power",
                "soil_is_static": True,
                "annual_soil_values_included": False,
            }
            record.update(_sensor_coverage_columns("sentinel", gap=False))
            record.update(_sensor_coverage_columns("landsat", gap=bool(gap)))
            rows.append(record)
    return pd.DataFrame(rows)


def _daily_weather() -> pd.DataFrame:
    precip_overrides = {
        ("ia-r1", 2023, "2023-04-10"): 30.0,
        ("ia-r2", 2023, "2023-04-10"): 10.0,
        ("ia-r1", 2023, "2023-01-15"): 40.0,
        ("ia-r2", 2023, "2023-01-15"): 40.0,
        ("ia-r1", 2024, "2024-06-01"): 20.0,
    }
    tmax_overrides = {
        ("ia-r1", 2023, "2023-07-01"): 36.0,
        ("ia-r2", 2023, "2023-07-01"): 31.0,
        ("ia-r1", 2023, "2023-01-15"): 40.0,
        ("ia-r2", 2023, "2023-01-15"): 40.0,
    }
    tmin_overrides = {
        ("ia-r1", 2023, "2023-04-02"): -1.0,
        ("ia-r1", 2023, "2023-01-15"): -5.0,
        ("ia-r2", 2023, "2023-01-15"): -5.0,
    }
    rows: list[dict[str, object]] = []
    for field_slug, base_t2m in [("ia-r1", 20.0), ("ia-r2", 22.0)]:
        for year in (2023, 2024):
            dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
            season = (dates.month >= 4) & (dates.month <= 9)
            gdd = np.where(season, 5.0, np.nan)
            cumulative = np.where(season, np.cumsum(np.where(season, 5.0, 0.0)), np.nan)
            for idx, date in enumerate(dates):
                date_text = date.strftime("%Y-%m-%d")
                key = (field_slug, year, date_text)
                precip = float(precip_overrides.get(key, 0.0))
                tmax = float(tmax_overrides.get(key, 28.0))
                tmin = float(tmin_overrides.get(key, 10.0))
                rows.append(
                    {
                        "field_slug": field_slug,
                        "year": year,
                        "date": date_text,
                        "in_growing_season": bool(season[idx]),
                        "T2M": base_t2m,
                        "T2M_MAX": tmax,
                        "T2M_MIN": tmin,
                        "PRECTOTCORR": precip,
                        "gdd_c_day": float(gdd[idx]) if season[idx] else np.nan,
                        "gdd_cumulative_c_day": (
                            float(cumulative[idx]) if season[idx] else np.nan
                        ),
                        "heavy_precipitation": bool(precip >= 25.0),
                        "hot_day": bool(tmax >= 30.0),
                        "extreme_heat": bool(tmax >= 35.0),
                        "frost": bool(tmin <= 0.0),
                        "weather_source": "nasa_power",
                    }
                )
    return pd.DataFrame(rows)


def _ndvi_observation(
    field_slug: str,
    year: int,
    sensor: str,
    scene_date: str,
    scene_id: str,
    *,
    in_season: bool = True,
    quality: str = "ok",
    mean_ndvi: float | None = 0.5,
    valid_pixels: int = 100,
    valid_fraction: float = 1.0,
) -> dict[str, object]:
    return {
        "field_slug": field_slug,
        "year": year,
        "sensor": sensor,
        "scene_date": scene_date,
        "scene_id": scene_id,
        "in_growing_season": in_season,
        "quality_flag": quality,
        "mean_ndvi": mean_ndvi if mean_ndvi is not None else np.nan,
        "valid_pixels": valid_pixels,
        "field_pixels": 100,
        "valid_fraction": valid_fraction,
        "meets_min_valid_fraction": bool(valid_fraction >= 0.8),
        "ndvi_delta": np.nan,
        "change_type": "baseline",
        "is_peak": False,
    }


def _ndvi_observations() -> pd.DataFrame:
    rows = [
        # ia-r1 2023 Sentinel: outside-season, eligible, low-valid, eligible, eligible.
        _ndvi_observation(
            "ia-r1", 2023, "sentinel", "2023-03-15", "s1", in_season=False, mean_ndvi=0.2
        ),
        _ndvi_observation(
            "ia-r1", 2023, "sentinel", "2023-05-01", "s2", mean_ndvi=0.4
        ),
        _ndvi_observation(
            "ia-r1",
            2023,
            "sentinel",
            "2023-06-01",
            "s3",
            quality="low_valid_fraction",
            mean_ndvi=0.9,
            valid_pixels=50,
            valid_fraction=0.5,
        ),
        _ndvi_observation(
            "ia-r1", 2023, "sentinel", "2023-07-01", "s4", mean_ndvi=0.7
        ),
        _ndvi_observation(
            "ia-r1", 2023, "sentinel", "2023-08-01", "s5", mean_ndvi=0.6
        ),
        # ia-r1 2023 Landsat: only non-ok scenes, so no eligible observations.
        _ndvi_observation(
            "ia-r1",
            2023,
            "landsat",
            "2023-05-15",
            "l1",
            quality="low_valid_fraction",
            mean_ndvi=0.5,
            valid_pixels=40,
            valid_fraction=0.4,
        ),
        _ndvi_observation(
            "ia-r1",
            2023,
            "landsat",
            "2023-06-15",
            "l2",
            quality="no_valid_pixels",
            mean_ndvi=None,
            valid_pixels=0,
            valid_fraction=0.0,
        ),
        # ia-r1 2024 Sentinel and Landsat.
        _ndvi_observation(
            "ia-r1", 2024, "sentinel", "2024-05-01", "s6", mean_ndvi=0.5
        ),
        _ndvi_observation(
            "ia-r1", 2024, "sentinel", "2024-07-01", "s7", mean_ndvi=0.6
        ),
        _ndvi_observation(
            "ia-r1", 2024, "landsat", "2024-05-15", "l3", mean_ndvi=0.45
        ),
        _ndvi_observation(
            "ia-r1", 2024, "landsat", "2024-07-15", "l4", mean_ndvi=0.55
        ),
        # ia-r2 2023 Sentinel and Landsat.
        _ndvi_observation(
            "ia-r2", 2023, "sentinel", "2023-05-01", "s8", mean_ndvi=0.55
        ),
        _ndvi_observation(
            "ia-r2", 2023, "sentinel", "2023-07-01", "s9", mean_ndvi=0.65
        ),
        _ndvi_observation(
            "ia-r2", 2023, "landsat", "2023-05-15", "l5", mean_ndvi=0.5
        ),
        _ndvi_observation(
            "ia-r2", 2023, "landsat", "2023-07-15", "l6", mean_ndvi=0.6
        ),
        # ia-r2 2024 has no observations for either sensor.
    ]
    return pd.DataFrame(rows)


def _soil_properties() -> pd.DataFrame:
    base = {
        "soil_record_id": "",
        "soil_source": SSURGO_SOURCE,
        "aggregation_level": "ssurgo_horizon",
        "property": "ph_1to1_water",
        "property_label": "pH 1:1 water",
        "depth_basis": "ssurgo_horizon_top_lt_30cm",
        "depth_label": "0-10cm",
        "depth_top_cm": 0.0,
        "depth_bottom_cm": 10.0,
        "unit": "pH (1:1 H2O)",
        "value": 6.0,
        "value_min": 5.5,
        "value_max": 6.5,
        "value_stdev": 0.2,
        "coverage_type": "area_fraction",
        "coverage_value": 1.0,
        "coverage_unit": "fraction",
        "coverage_note": "",
        "map_unit_area_ha": 20.2343,
        "map_unit_area_fraction": 0.5,
        "comppct_r": 60.0,
        "drainagecl": "Well drained",
        "mukey": 1,
        "compname": "Alpha",
        "n_pixels": np.nan,
        "nodata_ratio": np.nan,
        "scale_factor": np.nan,
        "source_band": "",
        "source_table": "ssurgo",
        "source_url": "",
        "accessed_at": "",
        "gdal_version": "",
    }
    rows: list[dict[str, object]] = []

    def add(**overrides: object) -> None:
        record = dict(base)
        record.update(overrides)
        record["soil_record_id"] = f"row-{len(rows) + 1}"
        rows.append(record)

    # SSURGO pH, ia-r1: two horizons with different map-unit/component weights.
    add(
        field_slug="ia-r1",
        property="ph_1to1_water",
        property_label="pH 1:1 water",
        unit="pH (1:1 H2O)",
        depth_label="0-10cm",
        depth_top_cm=0.0,
        depth_bottom_cm=10.0,
        value=6.0,
        value_min=5.5,
        value_max=6.5,
        map_unit_area_fraction=0.5,
        map_unit_area_ha=20.2343,
        comppct_r=60.0,
        drainagecl="Well drained",
        mukey=1,
        compname="Alpha",
    )
    add(
        field_slug="ia-r1",
        property="ph_1to1_water",
        property_label="pH 1:1 water",
        unit="pH (1:1 H2O)",
        depth_label="10-30cm",
        depth_top_cm=10.0,
        depth_bottom_cm=30.0,
        value=8.0,
        value_min=7.5,
        value_max=8.5,
        map_unit_area_fraction=0.5,
        map_unit_area_ha=20.2343,
        comppct_r=40.0,
        drainagecl="Poorly drained",
        mukey=2,
        compname="Beta",
    )
    # SSURGO AWC for ia-r1 only.
    add(
        field_slug="ia-r1",
        property="available_water_capacity_ratio",
        property_label="Available water capacity ratio (SSURGO awc_r)",
        unit="cm/cm",
        depth_label="0-30cm",
        depth_top_cm=0.0,
        depth_bottom_cm=30.0,
        value=0.18,
        value_min=0.15,
        value_max=0.21,
        map_unit_area_fraction=0.5,
        map_unit_area_ha=20.2343,
        comppct_r=60.0,
        drainagecl="Well drained",
        mukey=1,
        compname="Alpha",
    )
    # SSURGO pH for ia-r2.
    add(
        field_slug="ia-r2",
        property="ph_1to1_water",
        property_label="pH 1:1 water",
        unit="pH (1:1 H2O)",
        depth_label="0-20cm",
        depth_top_cm=0.0,
        depth_bottom_cm=20.0,
        value=5.0,
        value_min=4.7,
        value_max=5.3,
        map_unit_area_fraction=1.0,
        map_unit_area_ha=121.4058,
        comppct_r=100.0,
        drainagecl="Well drained",
        mukey=3,
        compname="Gamma",
    )
    # SoilGrids clay for ia-r1 only at three standard depths.
    for depth_label, top, bottom, value in [
        ("0-5cm", 0.0, 5.0, 20.0),
        ("5-15cm", 5.0, 15.0, 30.0),
        ("15-30cm", 15.0, 30.0, 40.0),
    ]:
        add(
            field_slug="ia-r1",
            soil_source=SOILGRIDS_SOURCE,
            aggregation_level="soilgrids_zonal",
            property="clay",
            property_label="Clay",
            unit="%",
            depth_basis="soilgrids_standard_interval",
            depth_label=depth_label,
            depth_top_cm=top,
            depth_bottom_cm=bottom,
            value=value,
            value_min=value - 1.0,
            value_max=value + 1.0,
            value_stdev=2.0,
            coverage_type="pixel_count",
            coverage_value=100.0,
            coverage_unit="pixels",
            coverage_note="",
            map_unit_area_ha=np.nan,
            map_unit_area_fraction=np.nan,
            comppct_r=np.nan,
            drainagecl="",
            mukey=np.nan,
            compname="",
            n_pixels=100,
            nodata_ratio=0.0,
            scale_factor=1.0,
            source_band="clay_0-5cm",
            source_table="soilgrids_field_stats.parquet",
        )
    return pd.DataFrame(rows)


def _legacy_ssurgo_summary() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "field_slug": "ia-r1",
                "n_mukeys": 2,
                "n_components": 2,
                "n_horizons": 2,
                "avg_om_pct": 3.5,
                "avg_ph": 7.0,
                "total_aws_inches": 5.0,
                "avg_cec": 15.0,
                "avg_clay_pct": 22.0,
                "avg_sand_pct": 30.0,
                "dominant_soil": "Alpha",
                "drainage_class": "Well drained",
            },
            {
                "field_slug": "ia-r2",
                "n_mukeys": 1,
                "n_components": 1,
                "n_horizons": 1,
                "avg_om_pct": 2.5,
                "avg_ph": 5.0,
                "total_aws_inches": 4.0,
                "avg_cec": 12.0,
                "avg_clay_pct": 18.0,
                "avg_sand_pct": 35.0,
                "dominant_soil": "Gamma",
                "drainage_class": "Well drained",
            },
        ]
    )


def _expected_ols_trend(days: list[int], values: list[float]) -> tuple[float, float]:
    slope, intercept = np.polyfit(np.asarray(days, dtype=float), np.asarray(values, dtype=float), 1)
    predictions = intercept + slope * np.asarray(days, dtype=float)
    residuals = np.asarray(values, dtype=float) - predictions
    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((np.asarray(values, dtype=float) - np.mean(values)) ** 2))
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0 else float("nan")
    return float(slope * 30.0), r_squared


def _synthetic_phase4_result() -> dict[str, object]:
    field_master = _field_master()
    field_year_master = _base_field_year_master(
        gap_notes={("ia-r1", 2023): "landsat_missing_in_season_months:7"}
    )
    daily_weather = _daily_weather()
    ndvi_observations = _ndvi_observations()
    soil_properties = _soil_properties()
    legacy_summary = _legacy_ssurgo_summary()

    field_overview = build_field_overview(field_master, field_year_master)
    field_crop_rotation_history = build_field_crop_rotation_history(
        field_master, field_year_master
    )
    field_year_crop_rotation = build_field_year_crop_rotation(
        field_master, field_year_master
    )
    annual_crop_distribution = build_annual_crop_distribution(
        field_master, field_year_master
    )
    crop_composition_summary = build_crop_composition_summary(
        field_master, field_year_master
    )

    weather_field_year_metrics = build_weather_field_year_metrics(
        field_master, field_year_master, daily_weather
    )
    weather_historical_comparisons = build_weather_historical_comparisons(
        weather_field_year_metrics
    )
    weather_event_days = build_weather_event_days(daily_weather, field_master)
    weather_farm_year_summary = build_weather_farm_year_summary(
        weather_field_year_metrics
    )
    weather_farm_period_summary = build_weather_farm_period_summary(
        weather_field_year_metrics, weather_farm_year_summary
    )

    ndvi_field_year_sensor_summary = build_ndvi_field_year_sensor_summary(
        field_master, field_year_master, ndvi_observations, change_threshold=0.05
    )
    ndvi_consecutive_changes = build_ndvi_consecutive_changes(
        ndvi_observations, change_threshold=0.05
    )
    ndvi_field_sensor_summary = build_ndvi_field_sensor_summary(
        ndvi_field_year_sensor_summary
    )
    ndvi_farm_year_sensor_summary = build_ndvi_farm_year_sensor_summary(
        ndvi_field_year_sensor_summary
    )
    ndvi_historical_comparisons = build_ndvi_historical_comparisons(
        ndvi_field_year_sensor_summary
    )

    soil_ssurgo_field_property_summary = build_soil_ssurgo_field_property_summary(
        field_master, soil_properties
    )
    soil_ssurgo_depth_profile = build_soil_ssurgo_depth_profile(
        field_master, soil_properties
    )
    soil_ssurgo_map_unit_composition = build_soil_ssurgo_map_unit_composition(
        field_master, soil_properties
    )
    (
        soil_ssurgo_drainage_summary,
        soil_ssurgo_drainage_farm_summary,
    ) = build_soil_ssurgo_drainage_summary(
        field_master, soil_ssurgo_map_unit_composition
    )
    soilgrids_depth_profile = build_soilgrids_depth_profile(
        field_master, soil_properties
    )
    soilgrids_0_30cm_summary = build_soilgrids_0_30cm_summary(
        field_master, soilgrids_depth_profile
    )
    soil_awc_availability = build_soil_awc_availability(soil_properties)
    soil_farm_summary = build_soil_farm_summary(
        field_master,
        soil_ssurgo_field_property_summary,
        legacy_summary,
        soilgrids_0_30cm_summary,
        soilgrids_depth_profile,
    )

    field_benchmark_metrics = build_field_benchmark_metrics(
        field_master,
        field_year_master,
        weather_field_year_metrics,
        ndvi_field_year_sensor_summary,
        soil_ssurgo_field_property_summary,
        soilgrids_0_30cm_summary,
    )
    farm_benchmark_averages = build_farm_benchmark_averages(field_benchmark_metrics)

    config_meta = {
        "phase": "test-phase-4",
        "project": "test-project",
        "grower_slug": "test-grower",
        "farm_slug": "test-farm",
        "farm_display_name": "Test Farm",
        "years": [2023, 2024],
        "definitions": {"ndvi_change_threshold": 0.05},
        "limitations": ["Descriptive test limitation."],
    }
    missing_data_notices = build_missing_data_notices(
        config_meta,
        field_year_master,
        ndvi_field_year_sensor_summary,
        soil_awc_availability,
        soil_farm_summary,
        field_master,
    )
    if not missing_data_notices.empty:
        missing_data_notices.insert(
            0,
            "notice_id",
            [f"notice-{idx:04d}" for idx in range(1, len(missing_data_notices) + 1)],
        )
    insights = build_insights(
        config_meta,
        field_overview,
        field_crop_rotation_history,
        annual_crop_distribution,
        crop_composition_summary,
        field_year_crop_rotation,
        weather_field_year_metrics,
        weather_farm_year_summary,
        weather_farm_period_summary,
        ndvi_field_year_sensor_summary,
        ndvi_field_sensor_summary,
        ndvi_farm_year_sensor_summary,
        soil_ssurgo_field_property_summary,
        soil_ssurgo_drainage_farm_summary,
        soilgrids_0_30cm_summary,
        soil_awc_availability,
        soil_farm_summary,
        missing_data_notices,
    )
    farm_summary = build_farm_summary(
        config_meta,
        field_overview,
        field_crop_rotation_history,
        annual_crop_distribution,
        crop_composition_summary,
        field_year_crop_rotation,
        weather_field_year_metrics,
        weather_farm_year_summary,
        weather_farm_period_summary,
        ndvi_field_year_sensor_summary,
        ndvi_field_sensor_summary,
        ndvi_farm_year_sensor_summary,
        soil_ssurgo_field_property_summary,
        soil_ssurgo_drainage_farm_summary,
        soilgrids_0_30cm_summary,
        soil_awc_availability,
        soil_farm_summary,
        missing_data_notices,
        farm_benchmark_averages,
    )
    return {
        "field_overview": field_overview,
        "field_crop_rotation_history": field_crop_rotation_history,
        "field_year_crop_rotation": field_year_crop_rotation,
        "annual_crop_distribution": annual_crop_distribution,
        "crop_composition_summary": crop_composition_summary,
        "weather_field_year_metrics": weather_field_year_metrics,
        "weather_historical_comparisons": weather_historical_comparisons,
        "weather_event_days": weather_event_days,
        "weather_farm_year_summary": weather_farm_year_summary,
        "weather_farm_period_summary": weather_farm_period_summary,
        "ndvi_field_year_sensor_summary": ndvi_field_year_sensor_summary,
        "ndvi_consecutive_changes": ndvi_consecutive_changes,
        "ndvi_field_sensor_summary": ndvi_field_sensor_summary,
        "ndvi_farm_year_sensor_summary": ndvi_farm_year_sensor_summary,
        "ndvi_historical_comparisons": ndvi_historical_comparisons,
        "soil_ssurgo_field_property_summary": soil_ssurgo_field_property_summary,
        "soil_ssurgo_depth_profile": soil_ssurgo_depth_profile,
        "soil_ssurgo_map_unit_composition": soil_ssurgo_map_unit_composition,
        "soil_ssurgo_drainage_summary": soil_ssurgo_drainage_summary,
        "soil_ssurgo_drainage_farm_summary": soil_ssurgo_drainage_farm_summary,
        "soilgrids_depth_profile": soilgrids_depth_profile,
        "soilgrids_0_30cm_summary": soilgrids_0_30cm_summary,
        "soil_awc_availability": soil_awc_availability,
        "soil_farm_summary": soil_farm_summary,
        "field_benchmark_metrics": field_benchmark_metrics,
        "farm_benchmark_averages": farm_benchmark_averages,
        "missing_data_notices": missing_data_notices,
        "insights": insights,
        "insights_frame": insights_to_frame(insights),
        "farm_summary": farm_summary,
        "config_meta": config_meta,
    }


# ---------------------------------------------------------------------------
# Math helpers
# ---------------------------------------------------------------------------


class AnalyticsMathTests(unittest.TestCase):
    def test_field_count_and_acreage_weighted_averages_exclude_missing(self):
        values = [10.0, np.nan, 30.0]
        weights = [100.0, 300.0, 300.0]
        self.assertAlmostEqual(field_count_average(values), 20.0)
        # Only rows with finite value and positive weight are used; weights renormalize.
        self.assertAlmostEqual(acreage_weighted_average(values, weights), (10 * 100 + 30 * 300) / 400)
        self.assertEqual(valid_pair_count(values), 2)
        self.assertEqual(valid_pair_count(values, weights), 2)
        self.assertTrue(np.isnan(field_count_average([np.nan, np.nan])))
        self.assertTrue(np.isnan(acreage_weighted_average([np.nan], [100.0])))
        with self.assertRaises(ValueError):
            acreage_weighted_average([1.0, 2.0], [1.0])

    def test_percent_departure_rank_and_missing_parsing(self):
        self.assertAlmostEqual(percent_departure(110.0, 100.0), 10.0)
        self.assertTrue(np.isnan(percent_departure(110.0, 0.0)))
        self.assertTrue(np.isnan(percent_departure(np.nan, 100.0)))
        ranks = rank_descending(pd.Series([0.7, np.nan, 0.5, 0.7]))
        self.assertEqual(ranks.tolist()[:1], [1])
        self.assertTrue(pd.isna(ranks.iloc[1]))
        self.assertEqual(int(ranks.iloc[2]), 3)
        self.assertFalse(as_bool("false"))
        self.assertFalse(as_bool(""))
        self.assertFalse(as_bool(np.nan))
        self.assertTrue(as_bool("true"))
        self.assertIsNone(finite_float(np.inf))
        self.assertIsNone(finite_float("not-a-number"))
        self.assertEqual(round_series(pd.Series([1.23456, np.nan]), 2).iloc[0], 1.23)
        self.assertEqual(join_semicolon(["a", "", None, "b"]), "a;b")

    def test_linear_trend_reports_slope_per_30_days_r2_and_count(self):
        days = [30, 91, 122]
        values = [0.4, 0.7, 0.6]
        slope, r2, count = linear_trend(days, values)
        expected_slope, expected_r2 = _expected_ols_trend(days, values)
        self.assertAlmostEqual(slope, expected_slope, places=9)
        self.assertAlmostEqual(r2, expected_r2, places=9)
        self.assertEqual(count, 3)
        slope, r2, count = linear_trend([1], [0.5])
        self.assertTrue(np.isnan(slope))
        self.assertTrue(np.isnan(r2))
        self.assertEqual(count, 1)
        slope, r2, count = linear_trend([1, 1], [0.5, 0.6])
        self.assertTrue(np.isnan(slope))
        self.assertEqual(count, 2)


# ---------------------------------------------------------------------------
# Overview, crop composition, and rotation
# ---------------------------------------------------------------------------


class OverviewAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.field_master = _field_master()
        self.field_year_master = _base_field_year_master(
            years=(2023, 2024, 2025),
            crop_sequences={
                "ia-r1": ["Corn", "Corn", "Soybeans"],
                "ia-r2": ["Soybeans", "Corn", "Corn"],
            },
        )

    def test_field_overview_and_rotation_history(self):
        overview = build_field_overview(self.field_master, self.field_year_master)
        self.assertEqual(overview["field_slug"].tolist(), ["ia-r1", "ia-r2"])
        r1 = overview.set_index("field_slug").loc["ia-r1"]
        r2 = overview.set_index("field_slug").loc["ia-r2"]
        self.assertAlmostEqual(r1["area_share_of_farm_pct"], 25.0, places=4)
        self.assertAlmostEqual(r2["area_share_of_farm_pct"], 75.0, places=4)
        self.assertEqual(int(r2["size_rank_largest"]), 1)
        self.assertEqual(int(r1["size_rank_largest"]), 2)
        self.assertEqual(r1["crop_sequence"], "Corn->Corn->Soybeans")
        self.assertEqual(r1["crop_by_year"], "2023:Corn;2024:Corn;2025:Soybeans")
        self.assertEqual(int(r1["crop_changes_count"]), 1)
        self.assertEqual(int(r1["same_crop_transitions"]), 1)
        self.assertEqual(int(r1["longest_same_crop_run"]), 2)
        self.assertEqual(int(r1["corn_years"]), 2)
        self.assertEqual(int(r1["soybean_years"]), 1)
        self.assertEqual(int(r1["field_years_observed"]), 3)
        self.assertTrue(bool(r1["soil_is_static"]))
        self.assertFalse(bool(r1["annual_soil_values_included"]))

        history = build_field_crop_rotation_history(
            self.field_master, self.field_year_master
        )
        self.assertEqual(history["field_slug"].tolist(), ["ia-r1", "ia-r2"])
        self.assertEqual(history.iloc[0]["crop_2023"], "Corn")
        self.assertEqual(history.iloc[0]["crop_2025"], "Soybeans")
        self.assertEqual(int(history.iloc[1]["longest_same_crop_run"]), 2)

    def test_field_year_rotation_and_annual_distribution(self):
        rotation = build_field_year_crop_rotation(
            self.field_master, self.field_year_master
        )
        self.assertEqual(len(rotation), 6)
        r1 = rotation[rotation["field_slug"] == "ia-r1"].sort_values("year")
        self.assertEqual(r1.iloc[0]["transition_type"], "first_observed_year")
        self.assertTrue(pd.isna(r1.iloc[0]["crop_changed_from_previous"]))
        self.assertEqual(r1.iloc[1]["transition_type"], "Corn->Corn")
        self.assertFalse(bool(r1.iloc[1]["crop_changed_from_previous"]))
        self.assertEqual(r1.iloc[2]["transition_type"], "Corn->Soybeans")
        self.assertTrue(bool(r1.iloc[2]["crop_changed_from_previous"]))
        self.assertEqual(int(r1.iloc[1]["previous_year"]), 2023)
        self.assertEqual(r1.iloc[1]["previous_crop"], "Corn")
        self.assertEqual(int(r1.iloc[1]["next_year"]), 2025)
        self.assertEqual(r1.iloc[1]["next_crop"], "Soybeans")
        self.assertTrue(pd.isna(r1.iloc[2]["next_year"]))

        annual = build_annual_crop_distribution(
            self.field_master, self.field_year_master
        )
        self.assertEqual(len(annual), 6)
        for year, group in annual.groupby("year"):
            self.assertEqual(int(group["field_count"].sum()), 2)
            self.assertAlmostEqual(float(group["field_count_share_pct"].sum()), 100.0)
            self.assertAlmostEqual(float(group["area_share_pct"].sum()), 100.0)
        y2023 = annual[annual["year"] == 2023].set_index("crop_name")
        self.assertEqual(int(y2023.loc["Corn", "field_count"]), 1)
        self.assertAlmostEqual(float(y2023.loc["Corn", "area_share_pct"]), 25.0)
        self.assertAlmostEqual(float(y2023.loc["Soybeans", "area_share_pct"]), 75.0)

    def test_crop_composition_summary_uses_field_years_and_area_shares(self):
        composition = build_crop_composition_summary(
            self.field_master, self.field_year_master
        )
        self.assertEqual(len(composition), 2)
        corn = composition.set_index("crop_name").loc["Corn"]
        soy = composition.set_index("crop_name").loc["Soybeans"]
        self.assertEqual(int(corn["field_year_count"]), 4)
        self.assertEqual(int(soy["field_year_count"]), 2)
        self.assertAlmostEqual(float(corn["field_year_share_pct"]), 4 / 6 * 100, places=3)
        self.assertAlmostEqual(float(corn["area_share_pct"]), 800 / 1200 * 100, places=3)
        self.assertAlmostEqual(float(soy["area_share_pct"]), 400 / 1200 * 100, places=3)
        self.assertEqual(int(corn["unique_fields"]), 2)


# ---------------------------------------------------------------------------
# Weather analytics
# ---------------------------------------------------------------------------


class WeatherAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.field_master = _field_master()
        self.field_year_master = _base_field_year_master()
        self.daily = _daily_weather()
        self.metrics = build_weather_field_year_metrics(
            self.field_master, self.field_year_master, self.daily
        )

    def test_field_year_metrics_thresholds_gdd_and_missing_days(self):
        self.assertEqual(len(self.metrics), 4)
        r1_2023 = self.metrics[
            (self.metrics["field_slug"] == "ia-r1")
            & (self.metrics["year"] == 2023)
        ].iloc[0]
        self.assertAlmostEqual(float(r1_2023["precip_total_mm"]), 30.0)
        self.assertAlmostEqual(float(r1_2023["mean_temp_c"]), 20.0)
        self.assertAlmostEqual(float(r1_2023["gdd_total_c_day"]), 183 * 5.0)
        self.assertEqual(int(r1_2023["heavy_precip_days"]), 1)
        self.assertEqual(int(r1_2023["hot_days_ge_30c"]), 1)
        self.assertEqual(int(r1_2023["extreme_heat_days_ge_35c"]), 1)
        self.assertEqual(int(r1_2023["frost_days_le_0c"]), 1)
        self.assertAlmostEqual(float(r1_2023["max_daily_precip_mm"]), 30.0)
        self.assertEqual(r1_2023["max_daily_precip_date"], "2023-04-10")
        self.assertAlmostEqual(float(r1_2023["hottest_day_max_c"]), 36.0)
        self.assertEqual(r1_2023["hottest_day_date"], "2023-07-01")
        self.assertAlmostEqual(float(r1_2023["min_temp_c"]), -1.0)
        self.assertEqual(r1_2023["min_temp_date"], "2023-04-02")
        self.assertEqual(r1_2023["frost_first_date"], "2023-04-02")
        self.assertEqual(r1_2023["frost_last_date"], "2023-04-02")
        self.assertEqual(r1_2023["gdd_milestone_500_date"], "2023-07-09")
        self.assertAlmostEqual(float(r1_2023["gdd_milestone_500_cumulative_c_day"]), 500.0)
        self.assertEqual(r1_2023["gdd_milestone_1000_date"], "")
        self.assertTrue(pd.isna(r1_2023["gdd_milestone_1000_cumulative_c_day"]))
        self.assertTrue(bool(r1_2023["weather_complete_calendar_year"]))
        self.assertEqual(int(r1_2023["weather_missing_days"]), 0)
        self.assertEqual(int(r1_2023["weather_rows_full_year"]), 365)

        r2_2023 = self.metrics[
            (self.metrics["field_slug"] == "ia-r2")
            & (self.metrics["year"] == 2023)
        ].iloc[0]
        self.assertAlmostEqual(float(r2_2023["precip_total_mm"]), 10.0)
        self.assertEqual(int(r2_2023["heavy_precip_days"]), 0)
        self.assertEqual(int(r2_2023["hot_days_ge_30c"]), 1)
        self.assertEqual(int(r2_2023["extreme_heat_days_ge_35c"]), 0)
        self.assertEqual(int(r2_2023["frost_days_le_0c"]), 0)
        self.assertEqual(r2_2023["frost_first_date"], "")

        r1_2024 = self.metrics[
            (self.metrics["field_slug"] == "ia-r1")
            & (self.metrics["year"] == 2024)
        ].iloc[0]
        self.assertAlmostEqual(float(r1_2024["precip_total_mm"]), 20.0)
        self.assertEqual(int(r1_2024["weather_rows_full_year"]), 366)

    def test_event_days_exclude_outside_season_and_satisfy_thresholds(self):
        events = build_weather_event_days(self.daily, self.field_master)
        self.assertEqual(len(events), 5)
        self.assertTrue(bool(events["in_growing_season"].all()))
        self.assertNotIn("2023-01-15", events["date"].tolist())
        counts = events.groupby("event_type").size().to_dict()
        self.assertEqual(
            counts,
            {"extreme_heat": 1, "frost": 1, "heavy_precipitation": 1, "hot_day": 2},
        )
        heavy = events[events["event_type"] == "heavy_precipitation"].iloc[0]
        self.assertEqual(heavy["field_slug"], "ia-r1")
        self.assertAlmostEqual(float(heavy["observed_value"]), 30.0)
        self.assertGreaterEqual(float(heavy["observed_value"]), 25.0)
        frost = events[events["event_type"] == "frost"].iloc[0]
        self.assertLessEqual(float(frost["observed_value"]), 0.0)
        hot = events[events["event_type"] == "hot_day"]
        self.assertEqual(set(hot["field_slug"].tolist()), {"ia-r1", "ia-r2"})
        self.assertTrue((hot["observed_value"] >= 30.0).all())

    def test_farm_summaries_distinguish_field_count_and_acreage_weighting(self):
        farm_year = build_weather_farm_year_summary(self.metrics)
        self.assertEqual(len(farm_year), 2)
        row_2023 = farm_year[farm_year["year"] == 2023].iloc[0]
        self.assertAlmostEqual(float(row_2023["precip_total_mm_field_count_mean"]), 20.0)
        self.assertAlmostEqual(float(row_2023["precip_total_mm_acreage_weighted_mean"]), 15.0)
        self.assertEqual(int(row_2023["precip_total_mm_valid_field_count"]), 2)
        self.assertAlmostEqual(float(row_2023["precip_total_mm_min"]), 10.0)
        self.assertAlmostEqual(float(row_2023["precip_total_mm_max"]), 30.0)
        # Mean temperature differs between the two fields and is also weighted separately.
        self.assertAlmostEqual(float(row_2023["mean_temp_c_field_count_mean"]), 21.0)
        self.assertAlmostEqual(float(row_2023["mean_temp_c_acreage_weighted_mean"]), 21.5)

        period = build_weather_farm_period_summary(self.metrics, farm_year)
        self.assertEqual(len(period), 1)
        p = period.iloc[0]
        self.assertEqual(int(p["field_count"]), 2)
        self.assertEqual(int(p["field_years"]), 4)
        self.assertAlmostEqual(float(p["precip_total_mm_pooled_field_year_mean"]), 15.0)
        self.assertAlmostEqual(float(p["precip_total_mm_pooled_acreage_weighted_mean"]), 10.0)
        self.assertAlmostEqual(float(p["precip_total_mm_mean_of_annual_field_count_means"]), 15.0)
        self.assertAlmostEqual(float(p["precip_total_mm_mean_of_annual_acreage_weighted_means"]), 10.0)
        self.assertTrue(any("field_count_mean" in c for c in period.columns))
        self.assertTrue(any("acreage_weighted" in c for c in period.columns))

    def test_historical_comparisons_match_field_and_farm_baselines(self):
        comparisons = build_weather_historical_comparisons(self.metrics)
        self.assertEqual(len(comparisons), 4 * len(WEATHER_METRIC_SPECS))
        r1_2023 = comparisons[
            (comparisons["field_slug"] == "ia-r1")
            & (comparisons["year"] == 2023)
            & (comparisons["metric"] == "precip_total_mm")
        ].iloc[0]
        self.assertAlmostEqual(float(r1_2023["field_value"]), 30.0)
        self.assertAlmostEqual(float(r1_2023["field_5yr_mean"]), 25.0)
        self.assertAlmostEqual(float(r1_2023["departure_from_field_5yr_mean"]), 5.0)
        self.assertAlmostEqual(float(r1_2023["departure_from_field_5yr_mean_pct"]), 20.0)
        self.assertEqual(r1_2023["field_vs_field_5yr_mean_direction"], "above")
        self.assertEqual(int(r1_2023["rank_in_field_5yr_1_highest"]), 1)
        self.assertAlmostEqual(float(r1_2023["farm_year_field_count_mean"]), 20.0)
        self.assertAlmostEqual(float(r1_2023["farm_year_acreage_weighted_mean"]), 15.0)
        self.assertAlmostEqual(float(r1_2023["departure_from_farm_year_field_count_mean"]), 10.0)
        self.assertAlmostEqual(float(r1_2023["departure_from_farm_year_acreage_weighted_mean"]), 15.0)
        self.assertEqual(r1_2023["field_vs_farm_year_acreage_weighted_mean_direction"], "above")
        r1_2024 = comparisons[
            (comparisons["field_slug"] == "ia-r1")
            & (comparisons["year"] == 2024)
            & (comparisons["metric"] == "precip_total_mm")
        ].iloc[0]
        self.assertEqual(int(r1_2024["rank_in_field_5yr_1_highest"]), 2)
        self.assertEqual(r1_2024["field_vs_field_5yr_mean_direction"], "below")


# ---------------------------------------------------------------------------
# NDVI analytics
# ---------------------------------------------------------------------------


class NdviAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.field_master = _field_master()
        self.field_year_master = _base_field_year_master(
            gap_notes={("ia-r1", 2023): "landsat_missing_in_season_months:7"}
        )
        self.observations = _ndvi_observations()
        self.summary = build_ndvi_field_year_sensor_summary(
            self.field_master,
            self.field_year_master,
            self.observations,
            change_threshold=0.05,
        )

    def test_eligible_filtering_sensor_separation_and_blank_missing_years(self):
        self.assertEqual(len(self.summary), 8)
        self.assertEqual(set(self.summary["sensor"]), {"sentinel", "landsat"})
        self.assertFalse(self.summary.duplicated(["field_slug", "year", "sensor"]).any())

        r1_2023_sentinel = self.summary[
            (self.summary["field_slug"] == "ia-r1")
            & (self.summary["year"] == 2023)
            & (self.summary["sensor"] == "sentinel")
        ].iloc[0]
        self.assertEqual(r1_2023_sentinel["data_status"], "observed")
        self.assertEqual(int(r1_2023_sentinel["total_scene_count"]), 5)
        self.assertEqual(int(r1_2023_sentinel["outside_season_scene_count"]), 1)
        self.assertEqual(int(r1_2023_sentinel["in_season_scene_count"]), 4)
        self.assertEqual(int(r1_2023_sentinel["in_season_eligible_observation_count"]), 3)
        self.assertEqual(int(r1_2023_sentinel["in_season_low_valid_fraction_count"]), 1)
        self.assertEqual(int(r1_2023_sentinel["in_season_no_valid_pixels_count"]), 0)
        self.assertAlmostEqual(float(r1_2023_sentinel["peak_ndvi"]), 0.7)
        self.assertEqual(r1_2023_sentinel["peak_date"], "2023-07-01")
        self.assertAlmostEqual(float(r1_2023_sentinel["mean_eligible_ndvi"]), (0.4 + 0.7 + 0.6) / 3, places=5)
        self.assertAlmostEqual(float(r1_2023_sentinel["min_eligible_ndvi"]), 0.4)
        self.assertAlmostEqual(float(r1_2023_sentinel["min_to_peak_gain"]), 0.3)
        self.assertEqual(int(r1_2023_sentinel["increase_events"]), 1)
        self.assertEqual(int(r1_2023_sentinel["decline_events"]), 1)
        self.assertEqual(int(r1_2023_sentinel["baseline_observations"]), 1)
        self.assertAlmostEqual(float(r1_2023_sentinel["largest_increase"]), 0.3)
        self.assertAlmostEqual(float(r1_2023_sentinel["largest_decline"]), -0.1)
        expected_slope, expected_r2 = _expected_ols_trend(
            [30, 91, 122], [0.4, 0.7, 0.6]
        )
        self.assertAlmostEqual(float(r1_2023_sentinel["ndvi_trend_per_30d"]), expected_slope, places=5)
        self.assertAlmostEqual(float(r1_2023_sentinel["ndvi_trend_r2"]), expected_r2, places=5)
        self.assertEqual(int(r1_2023_sentinel["ndvi_trend_n"]), 3)
        # Coverage flags from Phase 3 are retained with the sensor prefix.
        self.assertIn("sentinel_year_status", self.summary.columns)
        self.assertIn("landsat_year_status", self.summary.columns)
        self.assertIn("sentinel_in_season_coverage_gap", self.summary.columns)
        self.assertIn("landsat_in_season_coverage_gap", self.summary.columns)

        r1_2023_landsat = self.summary[
            (self.summary["field_slug"] == "ia-r1")
            & (self.summary["year"] == 2023)
            & (self.summary["sensor"] == "landsat")
        ].iloc[0]
        self.assertEqual(r1_2023_landsat["data_status"], "no_eligible_in_season_observations")
        self.assertEqual(r1_2023_landsat["missing_peak_reason"], "no_eligible_in_season_observations")
        self.assertTrue(pd.isna(r1_2023_landsat["peak_ndvi"]))
        self.assertTrue(pd.isna(r1_2023_landsat["ndvi_trend_per_30d"]))
        self.assertEqual(int(r1_2023_landsat["in_season_eligible_observation_count"]), 0)
        self.assertEqual(int(r1_2023_landsat["in_season_low_valid_fraction_count"]), 1)
        self.assertEqual(int(r1_2023_landsat["in_season_no_valid_pixels_count"]), 1)
        self.assertEqual(int(r1_2023_landsat["ndvi_trend_n"]), 0)

        # Missing sensor field-years stay blank, never zero.
        for field_slug, year, sensor in [
            ("ia-r2", 2024, "sentinel"),
            ("ia-r2", 2024, "landsat"),
        ]:
            row = self.summary[
                (self.summary["field_slug"] == field_slug)
                & (self.summary["year"] == year)
                & (self.summary["sensor"] == sensor)
            ].iloc[0]
            self.assertEqual(row["data_status"], "no_eligible_in_season_observations")
            self.assertTrue(pd.isna(row["peak_ndvi"]))
            self.assertTrue(pd.isna(row["mean_eligible_ndvi"]))
            self.assertTrue(pd.isna(row["ndvi_trend_per_30d"]))
            self.assertEqual(int(row["in_season_eligible_observation_count"]), 0)

        # Sentinel and Landsat peaks are never mixed for the same field-year.
        self.assertAlmostEqual(float(r1_2023_sentinel["peak_ndvi"]), 0.7)
        self.assertTrue(pd.isna(r1_2023_landsat["peak_ndvi"]))
        self.assertFalse(any("combined" in column.lower() for column in self.summary.columns))

    def test_consecutive_changes_preserve_all_rows_and_exclude_non_eligible(self):
        changes = build_ndvi_consecutive_changes(self.observations, change_threshold=0.05)
        self.assertEqual(len(changes), len(self.observations))
        self.assertFalse(changes.duplicated(["field_slug", "sensor", "scene_id"]).any())
        r1_2023_sentinel = changes[
            (changes["field_slug"] == "ia-r1")
            & (changes["year"] == 2023)
            & (changes["sensor"] == "sentinel")
        ].sort_values("scene_date")
        self.assertEqual(len(r1_2023_sentinel), 5)
        outside = r1_2023_sentinel.iloc[0]
        self.assertFalse(bool(outside["eligible_for_change_detection"]))
        self.assertEqual(outside["change_type"], "not_eligible")
        self.assertTrue(pd.isna(outside["ndvi_delta"]))
        self.assertEqual(outside["missing_change_reason"], "outside_growing_season")
        baseline = r1_2023_sentinel.iloc[1]
        self.assertTrue(bool(baseline["eligible_for_change_detection"]))
        self.assertEqual(baseline["change_type"], "baseline")
        self.assertTrue(pd.isna(baseline["ndvi_delta"]))
        low = r1_2023_sentinel.iloc[2]
        self.assertFalse(bool(low["eligible_for_change_detection"]))
        self.assertEqual(low["missing_change_reason"], "quality_flag:low_valid_fraction")
        self.assertTrue(pd.isna(low["ndvi_delta"]))
        peak = r1_2023_sentinel.iloc[3]
        self.assertTrue(bool(peak["is_peak"]))
        self.assertEqual(peak["change_type"], "increase")
        self.assertEqual(peak["previous_eligible_scene_date"], "2023-05-01")
        self.assertAlmostEqual(float(peak["previous_eligible_ndvi"]), 0.4)
        self.assertAlmostEqual(float(peak["ndvi_delta"]), 0.3)
        decline = r1_2023_sentinel.iloc[4]
        self.assertEqual(decline["change_type"], "decline")
        self.assertEqual(decline["previous_eligible_scene_date"], "2023-07-01")
        self.assertAlmostEqual(float(decline["ndvi_delta"]), -0.1)

        non_eligible = changes[~changes["eligible_for_change_detection"].astype(bool)]
        self.assertTrue(non_eligible["ndvi_delta"].isna().all())
        self.assertTrue((non_eligible["change_type"] == "not_eligible").all())

    def test_field_farm_summaries_and_historical_comparisons(self):
        field_sensor = build_ndvi_field_sensor_summary(self.summary)
        self.assertEqual(len(field_sensor), 4)
        r1_sentinel = field_sensor[
            (field_sensor["field_slug"] == "ia-r1")
            & (field_sensor["sensor"] == "sentinel")
        ].iloc[0]
        self.assertEqual(int(r1_sentinel["years_with_eligible_observations"]), 2)
        self.assertEqual(int(r1_sentinel["years_missing_eligible_observations"]), 0)
        self.assertAlmostEqual(float(r1_sentinel["mean_peak_ndvi"]), 0.65)
        expected_trend_2023, _ = _expected_ols_trend([30, 91, 122], [0.4, 0.7, 0.6])
        expected_trend_2024, _ = _expected_ols_trend([30, 91], [0.5, 0.6])
        self.assertAlmostEqual(
            float(r1_sentinel["mean_trend_per_30d"]),
            (expected_trend_2023 + expected_trend_2024) / 2.0,
            places=5,
        )
        r1_landsat = field_sensor[
            (field_sensor["field_slug"] == "ia-r1")
            & (field_sensor["sensor"] == "landsat")
        ].iloc[0]
        self.assertEqual(int(r1_landsat["years_with_eligible_observations"]), 1)
        self.assertEqual(r1_landsat["missing_years"], "2023")
        self.assertAlmostEqual(float(r1_landsat["mean_peak_ndvi"]), 0.55)

        farm_year = build_ndvi_farm_year_sensor_summary(self.summary)
        self.assertEqual(len(farm_year), 4)
        y2023_sentinel = farm_year[
            (farm_year["year"] == 2023) & (farm_year["sensor"] == "sentinel")
        ].iloc[0]
        self.assertEqual(int(y2023_sentinel["valid_field_count"]), 2)
        self.assertEqual(int(y2023_sentinel["missing_field_count"]), 0)
        self.assertAlmostEqual(float(y2023_sentinel["mean_peak_ndvi_field_count"]), 0.675)
        self.assertAlmostEqual(float(y2023_sentinel["mean_peak_ndvi_acreage_weighted"]), 0.6625)
        y2023_landsat = farm_year[
            (farm_year["year"] == 2023) & (farm_year["sensor"] == "landsat")
        ].iloc[0]
        self.assertEqual(int(y2023_landsat["valid_field_count"]), 1)
        self.assertEqual(int(y2023_landsat["missing_field_count"]), 1)
        self.assertEqual(y2023_landsat["missing_fields"], "ia-r1")
        self.assertAlmostEqual(float(y2023_landsat["mean_peak_ndvi_field_count"]), 0.6)
        self.assertAlmostEqual(float(y2023_landsat["mean_peak_ndvi_acreage_weighted"]), 0.6)
        y2024_sentinel = farm_year[
            (farm_year["year"] == 2024) & (farm_year["sensor"] == "sentinel")
        ].iloc[0]
        self.assertEqual(y2024_sentinel["missing_fields"], "ia-r2")
        self.assertEqual(int(y2024_sentinel["valid_field_count"]), 1)
        self.assertAlmostEqual(float(y2024_sentinel["mean_peak_ndvi_field_count"]), 0.6)

        comparisons = build_ndvi_historical_comparisons(self.summary)
        self.assertEqual(len(comparisons), 8)
        r1_2023_sentinel_cmp = comparisons[
            (comparisons["field_slug"] == "ia-r1")
            & (comparisons["year"] == 2023)
            & (comparisons["sensor"] == "sentinel")
        ].iloc[0]
        self.assertAlmostEqual(float(r1_2023_sentinel_cmp["peak_ndvi"]), 0.7)
        self.assertAlmostEqual(float(r1_2023_sentinel_cmp["peak_ndvi_field_5yr_mean"]), 0.65)
        self.assertAlmostEqual(float(r1_2023_sentinel_cmp["peak_ndvi_departure_from_field_5yr_mean"]), 0.05)
        self.assertAlmostEqual(float(r1_2023_sentinel_cmp["farm_year_peak_field_count_mean"]), 0.675)
        self.assertAlmostEqual(float(r1_2023_sentinel_cmp["farm_year_peak_acreage_weighted_mean"]), 0.6625)
        self.assertEqual(r1_2023_sentinel_cmp["peak_ndvi_vs_farm_year_field_count_mean_direction"], "above")
        self.assertEqual(int(r1_2023_sentinel_cmp["peak_ndvi_rank_in_field_5yr_1_highest"]), 1)
        r1_2023_landsat_cmp = comparisons[
            (comparisons["field_slug"] == "ia-r1")
            & (comparisons["year"] == 2023)
            & (comparisons["sensor"] == "landsat")
        ].iloc[0]
        self.assertTrue(pd.isna(r1_2023_landsat_cmp["peak_ndvi"]))
        self.assertTrue(pd.isna(r1_2023_landsat_cmp["peak_ndvi_departure_from_field_5yr_mean"]))
        self.assertEqual(r1_2023_landsat_cmp["peak_ndvi_vs_field_5yr_mean_direction"], "not_available")
        self.assertAlmostEqual(float(r1_2023_landsat_cmp["farm_year_peak_field_count_mean"]), 0.6)


# ---------------------------------------------------------------------------
# Soil analytics
# ---------------------------------------------------------------------------


class SoilAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.field_master = _field_master()
        self.soil_properties = _soil_properties()
        self.ssurgo_summary = build_soil_ssurgo_field_property_summary(
            self.field_master, self.soil_properties
        )
        self.ssurgo_depth = build_soil_ssurgo_depth_profile(
            self.field_master, self.soil_properties
        )
        self.map_units = build_soil_ssurgo_map_unit_composition(
            self.field_master, self.soil_properties
        )
        (
            self.drainage_field,
            self.drainage_farm,
        ) = build_soil_ssurgo_drainage_summary(self.field_master, self.map_units)
        self.soilgrids_depth = build_soilgrids_depth_profile(
            self.field_master, self.soil_properties
        )
        self.soilgrids_0_30 = build_soilgrids_0_30cm_summary(
            self.field_master, self.soilgrids_depth
        )
        self.awc = build_soil_awc_availability(self.soil_properties)
        self.soil_farm = build_soil_farm_summary(
            self.field_master,
            self.ssurgo_summary,
            _legacy_ssurgo_summary(),
            self.soilgrids_0_30,
            self.soilgrids_depth,
        )

    def test_ssurgo_weighted_and_unweighted_methods_and_units(self):
        self.assertEqual(len(self.ssurgo_summary), 3)
        r1_ph = self.ssurgo_summary[
            (self.ssurgo_summary["field_slug"] == "ia-r1")
            & (self.ssurgo_summary["property"] == "ph_1to1_water")
        ].iloc[0]
        # weights: 0.5*0.6*10 = 3 and 0.5*0.4*20 = 4 => (6*3 + 8*4)/7 = 50/7
        self.assertAlmostEqual(float(r1_ph["weighted_mean"]), 50.0 / 7.0, places=5)
        self.assertAlmostEqual(float(r1_ph["unweighted_mean"]), 7.0)
        self.assertEqual(r1_ph["weighted_method"], SSURGO_WEIGHTED_METHOD)
        self.assertEqual(r1_ph["unweighted_method"], SSURGO_UNWEIGHTED_METHOD)
        self.assertEqual(r1_ph["unit"], "pH (1:1 H2O)")
        self.assertEqual(int(r1_ph["horizon_row_count"]), 2)
        self.assertEqual(int(r1_ph["map_unit_count"]), 2)
        self.assertEqual(int(r1_ph["component_count"]), 2)
        self.assertAlmostEqual(float(r1_ph["depth_top_min_cm"]), 0.0)
        self.assertAlmostEqual(float(r1_ph["depth_bottom_max_cm"]), 30.0)
        self.assertTrue(bool(r1_ph["soil_is_static"]))
        self.assertFalse(bool(r1_ph["annual_soil_values_included"]))
        self.assertNotIn("year", self.ssurgo_summary.columns)

        r1_awc = self.ssurgo_summary[
            (self.ssurgo_summary["field_slug"] == "ia-r1")
            & (self.ssurgo_summary["property"] == "available_water_capacity_ratio")
        ].iloc[0]
        self.assertAlmostEqual(float(r1_awc["weighted_mean"]), 0.18)
        self.assertEqual(r1_awc["unit"], "cm/cm")
        r2_ph = self.ssurgo_summary[
            (self.ssurgo_summary["field_slug"] == "ia-r2")
            & (self.ssurgo_summary["property"] == "ph_1to1_water")
        ].iloc[0]
        self.assertAlmostEqual(float(r2_ph["weighted_mean"]), 5.0)
        self.assertAlmostEqual(float(r2_ph["unweighted_mean"]), 5.0)

        self.assertEqual(len(self.ssurgo_depth), 4)
        depth_0_10 = self.ssurgo_depth[
            (self.ssurgo_depth["field_slug"] == "ia-r1")
            & (self.ssurgo_depth["property"] == "ph_1to1_water")
            & (self.ssurgo_depth["depth_label"] == "0-10cm")
        ].iloc[0]
        self.assertAlmostEqual(float(depth_0_10["weighted_mean"]), 6.0)
        self.assertAlmostEqual(float(depth_0_10["unweighted_mean"]), 6.0)

    def test_map_unit_composition_and_drainage_area_shares(self):
        self.assertEqual(len(self.map_units), 3)
        r1_units = self.map_units[self.map_units["field_slug"] == "ia-r1"]
        self.assertAlmostEqual(float(r1_units["map_unit_area_fraction"].sum()), 1.0)
        self.assertAlmostEqual(float(r1_units["component_area_fraction_of_field"].sum()), 0.5)
        self.assertTrue(bool(r1_units["is_dominant_component_in_map_unit"].all()))
        r1_alpha = r1_units[r1_units["compname"] == "Alpha"].iloc[0]
        self.assertEqual(int(r1_alpha["horizon_record_count"]), 1)
        self.assertEqual(int(r1_units["mukey"].nunique()), 2)
        self.assertAlmostEqual(float(r1_alpha["component_area_fraction_of_field"]), 0.3)

        r1_drainage = self.drainage_field[self.drainage_field["field_slug"] == "ia-r1"]
        self.assertEqual(set(r1_drainage["drainage_class"]), {"Well drained", "Poorly drained"})
        well = r1_drainage[r1_drainage["drainage_class"] == "Well drained"].iloc[0]
        poorly = r1_drainage[r1_drainage["drainage_class"] == "Poorly drained"].iloc[0]
        self.assertAlmostEqual(float(well["map_unit_area_fraction_of_field"]), 0.5)
        self.assertAlmostEqual(float(well["component_area_fraction_of_field"]), 0.3)
        self.assertAlmostEqual(float(poorly["map_unit_area_fraction_of_field"]), 0.5)
        self.assertAlmostEqual(float(poorly["component_area_fraction_of_field"]), 0.2)
        self.assertAlmostEqual(float(r1_drainage["map_unit_area_fraction_of_field"].sum()), 1.0)
        self.assertIn("dominant", well["area_share_note"])
        self.assertIn("less than 100%", well["area_share_note"])
        self.assertTrue(bool(r1_drainage["soil_is_static"].all()))

        self.assertEqual(len(self.drainage_farm), 2)
        farm_well = self.drainage_farm[
            self.drainage_farm["drainage_class"] == "Well drained"
        ].iloc[0]
        farm_poorly = self.drainage_farm[
            self.drainage_farm["drainage_class"] == "Poorly drained"
        ].iloc[0]
        self.assertAlmostEqual(float(farm_well["farm_area_share_map_unit_pct"]), 87.5, places=3)
        self.assertAlmostEqual(float(farm_poorly["farm_area_share_map_unit_pct"]), 12.5, places=3)
        self.assertAlmostEqual(
            float(self.drainage_farm["farm_area_share_map_unit_pct"].sum()), 100.0, places=3
        )
        self.assertAlmostEqual(float(farm_well["farm_area_share_component_pct"]), 82.5, places=3)
        self.assertAlmostEqual(float(farm_poorly["farm_area_share_component_pct"]), 5.0, places=3)
        self.assertAlmostEqual(
            float(self.drainage_farm["farm_area_share_component_pct"].sum()), 87.5, places=3
        )
        self.assertEqual(int(farm_well["field_count_present"]), 2)

    def test_soilgrids_depth_weights_0_30cm_summary_and_awc_gap(self):
        self.assertEqual(len(self.soilgrids_depth), 3)
        self.assertEqual(set(self.soilgrids_depth["soil_source"]), {SOILGRIDS_SOURCE})
        self.assertEqual(set(self.soilgrids_depth["unit"]), {"%"})
        self.assertEqual(
            [round(float(v), 8) for v in self.soilgrids_depth["depth_thickness_weight"]],
            [round(SOILGRIDS_DEPTH_WEIGHTS[label], 8) for label in ["0-5cm", "5-15cm", "15-30cm"]],
        )
        self.assertTrue(bool(self.soilgrids_depth["soil_is_static"].all()))
        self.assertFalse(bool(self.soilgrids_depth["annual_soil_values_included"].any()))

        self.assertEqual(len(self.soilgrids_0_30), 1)
        clay = self.soilgrids_0_30.iloc[0]
        self.assertEqual(clay["soil_source"], SOILGRIDS_SOURCE)
        self.assertEqual(clay["property"], "clay")
        self.assertEqual(clay["unit"], "%")
        self.assertAlmostEqual(
            float(clay["weighted_mean_0_30cm"]),
            (20 * 5 + 30 * 10 + 40 * 15) / 30,
            places=5,
        )
        self.assertAlmostEqual(float(clay["unweighted_mean_0_30cm"]), 30.0)
        self.assertEqual(clay["weighted_method"], SOILGRIDS_WEIGHTED_METHOD)
        self.assertEqual(clay["unweighted_method"], SOILGRIDS_UNWEIGHTED_METHOD)
        self.assertEqual(clay["depth_labels_included"], "0-5cm;5-15cm;15-30cm")
        self.assertEqual(int(clay["depth_count"]), 3)
        self.assertIn("5/30", clay["weighted_method_note"])
        self.assertTrue(bool(clay["soil_is_static"]))
        self.assertFalse(bool(clay["annual_soil_values_included"]))
        self.assertNotIn("year", self.soilgrids_0_30.columns)

        self.assertEqual(len(self.awc), 2)
        awc_ssurgo = self.awc[self.awc["soil_source"] == SSURGO_SOURCE].iloc[0]
        awc_soilgrids = self.awc[self.awc["soil_source"] == SOILGRIDS_SOURCE].iloc[0]
        self.assertTrue(bool(awc_ssurgo["awc_supported"]))
        self.assertEqual(int(awc_ssurgo["fields_with_values"]), 1)
        self.assertFalse(bool(awc_soilgrids["awc_supported"]))
        self.assertEqual(int(awc_soilgrids["rows_total"]), 3)
        self.assertIn("No available-water-capacity band", awc_soilgrids["note"])
        self.assertIn("No AWC value is imputed", awc_soilgrids["note"])

    def test_soil_farm_summary_separates_sources_depths_and_methods(self):
        methods = set(self.soil_farm["aggregation_method"])
        self.assertTrue(
            {
                SSURGO_WEIGHTED_METHOD,
                SSURGO_UNWEIGHTED_METHOD,
                "ssurgo_legacy_summary_preserved",
                SOILGRIDS_WEIGHTED_METHOD,
                SOILGRIDS_UNWEIGHTED_METHOD,
                "soilgrids_depth_specific",
            }.issubset(methods)
        )
        self.assertEqual(set(self.soil_farm["soil_source"]), {SSURGO_SOURCE, SOILGRIDS_SOURCE})
        self.assertTrue(bool(self.soil_farm["soil_is_static"].all()))
        self.assertFalse(bool(self.soil_farm["annual_soil_values_included"].any()))

        weighted_ph = self.soil_farm[
            (self.soil_farm["soil_source"] == SSURGO_SOURCE)
            & (self.soil_farm["property"] == "ph_1to1_water")
            & (self.soil_farm["aggregation_method"] == SSURGO_WEIGHTED_METHOD)
        ].iloc[0]
        expected_weighted_mean = (50.0 / 7.0 + 5.0) / 2.0
        expected_acreage = ((50.0 / 7.0) * 100.0 + 5.0 * 300.0) / 400.0
        self.assertAlmostEqual(float(weighted_ph["field_count_mean"]), expected_weighted_mean, places=5)
        self.assertAlmostEqual(float(weighted_ph["acreage_weighted_mean"]), expected_acreage, places=5)
        self.assertEqual(int(weighted_ph["valid_field_count"]), 2)
        self.assertEqual(int(weighted_ph["missing_field_count"]), 0)

        unweighted_ph = self.soil_farm[
            (self.soil_farm["property"] == "ph_1to1_water")
            & (self.soil_farm["aggregation_method"] == SSURGO_UNWEIGHTED_METHOD)
        ].iloc[0]
        legacy_ph = self.soil_farm[
            (self.soil_farm["property"] == "ph_1to1_water")
            & (self.soil_farm["aggregation_method"] == "ssurgo_legacy_summary_preserved")
        ].iloc[0]
        self.assertAlmostEqual(float(unweighted_ph["field_count_mean"]), 6.0)
        self.assertAlmostEqual(float(legacy_ph["field_count_mean"]), 6.0)
        self.assertEqual(unweighted_ph["unit"], "pH (1:1 H2O)")

        weighted_awc = self.soil_farm[
            (self.soil_farm["property"] == "available_water_capacity_ratio")
            & (self.soil_farm["aggregation_method"] == SSURGO_WEIGHTED_METHOD)
        ].iloc[0]
        self.assertEqual(int(weighted_awc["valid_field_count"]), 1)
        self.assertEqual(int(weighted_awc["missing_field_count"]), 1)
        self.assertEqual(weighted_awc["missing_fields"], "ia-r2")
        self.assertAlmostEqual(float(weighted_awc["field_count_mean"]), 0.18)

        soilgrids_clay = self.soil_farm[
            (self.soil_farm["soil_source"] == SOILGRIDS_SOURCE)
            & (self.soil_farm["property"] == "clay")
            & (self.soil_farm["aggregation_method"] == SOILGRIDS_WEIGHTED_METHOD)
        ].iloc[0]
        self.assertEqual(int(soilgrids_clay["valid_field_count"]), 1)
        self.assertEqual(soilgrids_clay["missing_fields"], "ia-r2")
        self.assertAlmostEqual(float(soilgrids_clay["field_count_mean"]), 1000.0 / 30.0, places=5)
        self.assertEqual(soilgrids_clay["unit"], "%")
        self.assertEqual(soilgrids_clay["depth_label"], "0-30cm")

        depth_rows = self.soil_farm[
            (self.soil_farm["soil_source"] == SOILGRIDS_SOURCE)
            & (self.soil_farm["aggregation_method"] == "soilgrids_depth_specific")
        ]
        self.assertEqual(set(depth_rows["depth_label"]), {"0-5cm", "5-15cm", "15-30cm"})
        self.assertTrue((depth_rows["missing_fields"] == "ia-r2").all())


# ---------------------------------------------------------------------------
# Benchmarking
# ---------------------------------------------------------------------------


class BenchmarkingAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.field_master = _field_master()
        self.weather_metrics = pd.DataFrame(
            [
                {
                    "field_slug": "ia-r1",
                    "geometry_area_ha": 40.4686,
                    "geometry_area_acres": 100.0,
                    "precip_total_mm": 30.0,
                    "mean_temp_c": 20.0,
                    "gdd_total_c_day": 915.0,
                    "heavy_precip_days": 1,
                    "hot_days_ge_30c": 1,
                    "extreme_heat_days_ge_35c": 1,
                    "frost_days_le_0c": 1,
                },
                {
                    "field_slug": "ia-r2",
                    "geometry_area_ha": 121.4058,
                    "geometry_area_acres": 300.0,
                    "precip_total_mm": 10.0,
                    "mean_temp_c": 21.0,
                    "gdd_total_c_day": 900.0,
                    "heavy_precip_days": 0,
                    "hot_days_ge_30c": 1,
                    "extreme_heat_days_ge_35c": 0,
                    "frost_days_le_0c": 0,
                },
            ]
        )
        self.ndvi_field_year_sensor = pd.DataFrame(
            [
                {
                    "field_slug": "ia-r1",
                    "sensor": "sentinel",
                    "year": 2023,
                    "peak_ndvi": 0.7,
                    "ndvi_trend_per_30d": 0.10,
                },
                {
                    "field_slug": "ia-r2",
                    "sensor": "sentinel",
                    "year": 2023,
                    "peak_ndvi": 0.6,
                    "ndvi_trend_per_30d": 0.05,
                },
                {
                    "field_slug": "ia-r1",
                    "sensor": "landsat",
                    "year": 2023,
                    "peak_ndvi": np.nan,
                    "ndvi_trend_per_30d": np.nan,
                },
                {
                    "field_slug": "ia-r2",
                    "sensor": "landsat",
                    "year": 2023,
                    "peak_ndvi": 0.5,
                    "ndvi_trend_per_30d": 0.02,
                },
            ]
        )
        self.ssurgo_field_property = pd.DataFrame(
            [
                {
                    "field_slug": "ia-r1",
                    "property": "ph_1to1_water",
                    "property_label": "pH 1:1 water",
                    "unit": "pH (1:1 H2O)",
                    "weighted_mean": 50.0 / 7.0,
                },
                {
                    "field_slug": "ia-r2",
                    "property": "ph_1to1_water",
                    "property_label": "pH 1:1 water",
                    "unit": "pH (1:1 H2O)",
                    "weighted_mean": 5.0,
                },
                {
                    "field_slug": "ia-r1",
                    "property": "available_water_capacity_ratio",
                    "property_label": "Available water capacity ratio (SSURGO awc_r)",
                    "unit": "cm/cm",
                    "weighted_mean": 0.18,
                },
            ]
        )
        self.soilgrids_0_30 = pd.DataFrame(
            [
                {
                    "field_slug": "ia-r1",
                    "property": "clay",
                    "property_label": "Clay",
                    "unit": "%",
                    "weighted_mean_0_30cm": 1000.0 / 30.0,
                }
            ]
        )
        self.metrics = build_field_benchmark_metrics(
            self.field_master,
            pd.DataFrame(),
            self.weather_metrics,
            self.ndvi_field_year_sensor,
            self.ssurgo_field_property,
            self.soilgrids_0_30,
        )
        self.averages = build_farm_benchmark_averages(self.metrics)

    def test_benchmark_metrics_cover_sources_and_both_average_definitions(self):
        self.assertEqual(self.metrics["metric"].nunique(), 16)
        self.assertEqual(len(self.metrics), 32)
        self.assertEqual(len(self.averages), 16)
        self.assertFalse(self.metrics.duplicated(["metric", "field_slug"]).any())
        self.assertTrue(
            (self.metrics["farm_field_count_valid_fields"] + self.metrics["farm_field_count_missing_fields"] == 2).all()
        )
        self.assertTrue(
            self.metrics["average_definition_note"].str.contains("field-count mean").all()
        )
        self.assertTrue(
            self.metrics["average_definition_note"].str.contains("acreage-weighted").all()
        )

        area = self.metrics[self.metrics["metric"] == "geometry_area_acres"].set_index(
            "field_slug"
        )
        self.assertAlmostEqual(float(area.loc["ia-r1", "farm_field_count_mean"]), 200.0)
        self.assertAlmostEqual(float(area.loc["ia-r1", "farm_acreage_weighted_mean"]), 250.0)
        self.assertEqual(int(area.loc["ia-r2", "rank_among_fields_1_highest"]), 1)
        self.assertEqual(int(area.loc["ia-r1", "rank_among_fields_1_highest"]), 2)
        self.assertAlmostEqual(float(area.loc["ia-r1", "departure_from_field_count_mean"]), -100.0)
        self.assertAlmostEqual(float(area.loc["ia-r1", "departure_from_acreage_weighted_mean"]), -150.0)

        precip = self.metrics[
            self.metrics["metric"] == "precip_total_mm_5yr_mean"
        ].set_index("field_slug")
        self.assertAlmostEqual(float(precip.loc["ia-r1", "farm_field_count_mean"]), 20.0)
        self.assertAlmostEqual(float(precip.loc["ia-r1", "farm_acreage_weighted_mean"]), 15.0)
        self.assertAlmostEqual(float(precip.loc["ia-r1", "departure_from_field_count_mean"]), 10.0)
        self.assertAlmostEqual(float(precip.loc["ia-r1", "departure_from_field_count_mean_pct"]), 50.0)
        self.assertAlmostEqual(float(precip.loc["ia-r1", "departure_from_acreage_weighted_mean"]), 15.0)
        self.assertAlmostEqual(float(precip.loc["ia-r1", "departure_from_acreage_weighted_mean_pct"]), 100.0)

        ph = self.metrics[
            self.metrics["metric"] == "ssurgo_weighted_ph_1to1_water"
        ].set_index("field_slug")
        self.assertAlmostEqual(
            float(ph.loc["ia-r1", "farm_field_count_mean"]),
            (50.0 / 7.0 + 5.0) / 2.0,
            places=5,
        )
        self.assertAlmostEqual(
            float(ph.loc["ia-r1", "farm_acreage_weighted_mean"]),
            ((50.0 / 7.0) * 100.0 + 5.0 * 300.0) / 400.0,
            places=5,
        )
        self.assertEqual(ph.loc["ia-r1", "source_soil"], SSURGO_SOURCE)
        self.assertEqual(ph.loc["ia-r1", "unit"], "pH (1:1 H2O)")

        clay = self.metrics[self.metrics["metric"] == "soilgrids_0_30cm_clay"].set_index(
            "field_slug"
        )
        self.assertEqual(int(clay.loc["ia-r1", "valid_count"]), 1)
        self.assertEqual(clay.loc["ia-r1", "farm_missing_fields"], "ia-r2")
        self.assertEqual(int(clay.loc["ia-r1", "farm_field_count_valid_fields"]), 1)
        self.assertAlmostEqual(float(clay.loc["ia-r1", "value"]), 1000.0 / 30.0, places=5)
        self.assertTrue(pd.isna(clay.loc["ia-r2", "value"]))
        self.assertEqual(clay.loc["ia-r2", "source_soil"], SOILGRIDS_SOURCE)
        self.assertEqual(clay.loc["ia-r1", "aggregation_method"], SOILGRIDS_WEIGHTED_METHOD)

    def test_missing_ndvi_sensor_values_remain_blank_and_are_excluded(self):
        landsat = self.metrics[
            self.metrics["metric"] == "landsat_mean_peak_ndvi_5yr"
        ].set_index("field_slug")
        r1 = landsat.loc["ia-r1"]
        self.assertTrue(pd.isna(r1["value"]))
        self.assertEqual(int(r1["valid_count"]), 0)
        self.assertEqual(int(r1["total_count"]), 1)
        self.assertIn("missing eligible observations in years: 2023", r1["missing_note"])
        self.assertEqual(r1["farm_missing_fields"], "ia-r1")
        self.assertEqual(int(r1["farm_field_count_valid_fields"]), 1)
        self.assertAlmostEqual(float(r1["farm_field_count_mean"]), 0.5)
        self.assertAlmostEqual(float(r1["farm_acreage_weighted_mean"]), 0.5)
        self.assertTrue(pd.isna(r1["departure_from_field_count_mean"]))
        self.assertTrue(pd.isna(r1["rank_among_fields_1_highest"]))
        r2 = landsat.loc["ia-r2"]
        self.assertAlmostEqual(float(r2["value"]), 0.5)
        self.assertEqual(int(r2["rank_among_fields_1_highest"]), 1)

        avg_landsat = self.averages[
            self.averages["metric"] == "landsat_mean_peak_ndvi_5yr"
        ].iloc[0]
        self.assertEqual(int(avg_landsat["valid_field_count"]), 1)
        self.assertEqual(int(avg_landsat["missing_field_count"]), 1)
        self.assertEqual(avg_landsat["missing_fields"], "ia-r1")
        self.assertAlmostEqual(float(avg_landsat["field_count_mean"]), 0.5)
        self.assertAlmostEqual(float(avg_landsat["acreage_weighted_mean"]), 0.5)
        self.assertAlmostEqual(float(avg_landsat["total_area_acres_represented"]), 300.0)
        self.assertEqual(avg_landsat["source_sensor"], "landsat")

        avg_area = self.averages[
            self.averages["metric"] == "geometry_area_acres"
        ].iloc[0]
        self.assertEqual(int(avg_area["valid_field_count"]), 2)
        self.assertAlmostEqual(float(avg_area["field_count_mean"]), 200.0)
        self.assertAlmostEqual(float(avg_area["acreage_weighted_mean"]), 250.0)
        self.assertAlmostEqual(float(avg_area["range_max_minus_min"]), 200.0)


# ---------------------------------------------------------------------------
# Interpretation, missing-data notices, and deterministic output
# ---------------------------------------------------------------------------


class InterpretationAndDeterminismTests(unittest.TestCase):
    def test_missing_notices_cover_ndvi_soil_and_static_gaps(self):
        result = _synthetic_phase4_result()
        notices = result["missing_data_notices"]
        self.assertFalse(notices["notice_id"].duplicated().any())
        present = set(notices["notice_type"])
        self.assertTrue(
            {
                "ndvi_missing_eligible_observations",
                "ndvi_excluded_non_ok_scenes",
                "ndvi_coverage_gap",
                "crop_unclassified_remainder",
                "soil_property_unavailable",
                "soil_missing_fields",
                "soil_static_not_year_specific",
            }.issubset(present)
        )
        r1_2023_landsat = notices[
            (notices["notice_type"] == "ndvi_missing_eligible_observations")
            & (notices["field_slug"] == "ia-r1")
            & (notices["year"] == 2023)
            & (notices["sensor"] == "landsat")
        ]
        self.assertEqual(len(r1_2023_landsat), 1)
        self.assertIn("left blank", r1_2023_landsat.iloc[0]["notice"])
        awc_notices = notices[notices["notice_type"] == "soil_property_unavailable"]
        self.assertFalse(awc_notices.empty)
        self.assertIn("No AWC value is imputed", " ".join(awc_notices["notice"].tolist()))
        static_notice = notices[
            notices["notice_type"] == "soil_static_not_year_specific"
        ].iloc[0]
        self.assertIn("static", static_notice["notice"].lower())
        self.assertIn('"annual_soil_values_included":false', static_notice["evidence_json"])

        # Weather missing-day notice is emitted when the Phase 3 flag records a gap.
        config_meta = result["config_meta"]
        field_master = _field_master()
        field_year_master = _base_field_year_master()
        field_year_master.loc[
            (field_year_master["field_slug"] == "ia-r2")
            & (field_year_master["year"] == 2024),
            ["weather_complete_calendar_year", "weather_missing_days"],
        ] = [False, 1]
        ndvi_summary = result["ndvi_field_year_sensor_summary"]
        notices_with_weather = build_missing_data_notices(
            config_meta,
            field_year_master,
            ndvi_summary,
            result["soil_awc_availability"],
            result["soil_farm_summary"],
            field_master,
        )
        weather_notices = notices_with_weather[
            notices_with_weather["notice_type"] == "weather_missing_calendar_days"
        ]
        self.assertEqual(len(weather_notices), 1)
        self.assertEqual(weather_notices.iloc[0]["field_slug"], "ia-r2")
        self.assertIn("1 missing calendar day", weather_notices.iloc[0]["notice"])

    def test_insights_are_descriptive_with_limitations_and_no_forbidden_claims(self):
        result = _synthetic_phase4_result()
        insights = result["insights"]
        self.assertEqual(len(insights), 14)
        self.assertEqual(
            sum(1 for item in insights if item["scope"] == "field"),
            2,
        )
        ids = [item["insight_id"] for item in insights]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(any(item["category"] == "soil" for item in insights))
        self.assertTrue(any(item["category"] == "vegetation" for item in insights))
        for item in insights:
            self.assertTrue(item["limitations"])
            combined = f"{item['title']} {item['text']}"
            for label, pattern in FORBIDDEN_INSIGHT_PATTERNS:
                match = pattern.search(combined)
                if match:
                    window = combined[max(0, match.start() - 80) : match.end() + 80].lower()
                    self.assertTrue(
                        any(marker in window for marker in EXPLICIT_NEGATION_MARKERS),
                        f"forbidden {label} language in {item['insight_id']}: {match.group(0)!r}",
                    )
        combined_limits = " ".join(
            " ".join(item["limitations"]) for item in insights
        ).lower()
        self.assertIn("no yield", combined_limits)
        self.assertIn("soil-health score", combined_limits)

        frame = result["insights_frame"]
        self.assertEqual(len(frame), len(insights))
        self.assertTrue(
            {"supporting_metrics_json", "limitations_json"}.issubset(frame.columns)
        )
        for text in frame["supporting_metrics_json"]:
            json.loads(text)

    def test_farm_summary_flags_and_structure(self):
        result = _synthetic_phase4_result()
        summary = result["farm_summary"]
        self.assertEqual(summary["farm"]["field_count"], 2)
        self.assertEqual(summary["farm"]["field_year_count"], 4)
        self.assertTrue(summary["soil"]["static_only"])
        self.assertFalse(summary["soil"]["sources_merged"])
        self.assertTrue(summary["ndvi"]["sensor_separation"])
        self.assertTrue(summary["ndvi"]["no_interpolation"])
        self.assertTrue(summary["benchmarking"]["average_definitions_distinguished"])
        self.assertGreater(summary["benchmarking"]["metric_count"], 0)
        self.assertTrue(summary["limitations"])
        self.assertGreater(summary["data_coverage"]["missing_data_notice_rows"], 0)
        self.assertTrue(summary["soil"]["ssurgo_weighted_topsoil_farm_summary"])
        self.assertTrue(summary["soil"]["soilgrids_0_30cm_farm_summary"])
        self.assertEqual(
            summary["soil"]["awc_availability"][1]["awc_supported"], False
        )

    def test_all_phase4_outputs_serialize_deterministically(self):
        result = _synthetic_phase4_result()
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "first"
            second = Path(tmp) / "second"
            first_paths = _write_analytics_outputs(None, result, first)
            second_paths = _write_analytics_outputs(None, result, second)
            self.assertEqual(
                set(first_paths), set(OUTPUT_SPECS) | set(JSON_OUTPUT_FILES)
            )
            for key, first_path in first_paths.items():
                second_path = second_paths[key]
                self.assertTrue(first_path.is_file())
                self.assertTrue(second_path.is_file())
                self.assertGreater(first_path.stat().st_size, 0)
                self.assertEqual(
                    first_path.read_bytes(),
                    second_path.read_bytes(),
                    f"non-deterministic output: {first_path.name}",
                )
                if key in JSON_OUTPUT_FILES:
                    raw = first_path.read_text(encoding="utf-8")
                    self.assertNotIn("NaN", raw)
                    self.assertNotIn("Infinity", raw)

            # Writing the same frames again directly is also byte-identical.
            csv_path = Path(tmp) / "frame_a.csv"
            csv_path_b = Path(tmp) / "frame_b.csv"
            frame = result["ndvi_field_year_sensor_summary"]
            write_csv(frame, csv_path)
            write_csv(frame, csv_path_b)
            self.assertEqual(csv_path.read_bytes(), csv_path_b.read_bytes())

            json_a = Path(tmp) / "json_a.json"
            json_b = Path(tmp) / "json_b.json"
            payload = {
                "value": float("nan"),
                "insights": result["insights"],
            }
            write_json(json_a, payload)
            write_json(json_b, payload)
            self.assertEqual(json_a.read_bytes(), json_b.read_bytes())
            parsed = json.loads(json_a.read_text(encoding="utf-8"))
            self.assertIsNone(parsed["value"])


if __name__ == "__main__":
    unittest.main()
