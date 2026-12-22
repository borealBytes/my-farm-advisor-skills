"""Tiny runtime fixture builder for loader tests.

The fixture mirrors the real runtime layout but contains only a handful of rows
per dataset. It is generated in a temporary directory so no runtime data enters
Git.
"""

from __future__ import annotations

import csv
import json
import math
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

FIELD_IDS = [f"ia-r{i}" for i in range(1, 11)]
RICH_FIELDS = FIELD_IDS[:3]
CROPS_2025 = {
    "ia-r1": "Soybeans",
    "ia-r2": "Corn",
    "ia-r3": "Soybeans",
    "ia-r4": "Corn",
    "ia-r5": "Soybeans",
    "ia-r6": "Soybeans",
    "ia-r7": "Soybeans",
    "ia-r8": "Corn",
    "ia-r9": "Soybeans",
    "ia-r10": "Soybeans",
}


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _geometry(index: int) -> dict:
    longitude = -94.10 + index * 0.02
    latitude = 43.10 + index * 0.01
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [longitude, latitude],
                [longitude + 0.01, latitude],
                [longitude + 0.01, latitude + 0.01],
                [longitude, latitude + 0.01],
                [longitude, latitude],
            ]
        ],
    }


def build_fixture_runtime(base: Path) -> Path:
    """Create a minimal runtime tree under ``base`` and return its root."""

    runtime = base / "data-pipeline"
    farm = runtime / "growers" / "ia-grower" / "farms" / "iowa-demo-farm"
    farm_tables = farm / "derived" / "tables"
    a2_tables = runtime / "eda" / "assignment-2" / "tables"
    a3_tables = runtime / "eda" / "assignment-3-phase1" / "tables"

    (farm / "boundary").mkdir(parents=True, exist_ok=True)
    farm_tables.mkdir(parents=True, exist_ok=True)
    a2_tables.mkdir(parents=True, exist_ok=True)
    a3_tables.mkdir(parents=True, exist_ok=True)

    (farm / "farm.json").write_text(
        json.dumps(
            {
                "grower_slug": "ia-grower",
                "farm_slug": "iowa-demo-farm",
                "display_name": "Iowa Demo Farm",
                "state": "IA",
                "country": "US",
                "default_crs": "EPSG:4326",
            }
        ),
        encoding="utf-8",
    )

    features = []
    for index, field_id in enumerate(FIELD_IDS):
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "field_id": field_id,
                    "country": "US",
                    "state": "IA",
                    "year": "2025",
                    "area_ha_est": 250.0,
                    "crop": CROPS_2025[field_id],
                    "area_acres": 600.0 + index * 10,
                    "source": "fixture",
                    "csb_id": f"fixture-{field_id}",
                    "county": "Kossuth",
                    "state_fips": "19",
                    "county_filter": "Kossuth",
                },
                "geometry": _geometry(index),
            }
        )
    (farm / "boundary" / "field_boundaries.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": features}),
        encoding="utf-8",
    )

    weather_columns = [
        "field_id",
        "lat",
        "lon",
        "date",
        "T2M",
        "T2M_MAX",
        "T2M_MIN",
        "PRECTOTCORR",
        "ALLSKY_SFC_SW_DWN",
        "RH2M",
        "WS10M",
    ]
    weather_rows = []
    for index, field_id in enumerate(FIELD_IDS):
        for date in ("2021-01-01", "2021-01-02"):
            weather_rows.append(
                {
                    "field_id": field_id,
                    "lat": 43.1 + index * 0.01,
                    "lon": -94.1 + index * 0.02,
                    "date": date,
                    "T2M": 1.0,
                    "T2M_MAX": 5.0,
                    "T2M_MIN": -2.0,
                    "PRECTOTCORR": 0.0,
                    "ALLSKY_SFC_SW_DWN": 10.0,
                    "RH2M": 80.0,
                    "WS10M": 3.0,
                }
            )
    _write_csv(farm_tables / "iowa_weather_2021_2025.csv", weather_columns, weather_rows)

    cdl_columns = [
        "field_id",
        "year",
        "crop_code",
        "crop_name",
        "pixel_count",
        "pct",
        "crop_source",
    ]
    for year in range(2019, 2024):
        rows = []
        for field_id in FIELD_IDS:
            crop_name = "Corn" if year % 2 else "Soybeans"
            rows.append(
                {
                    "field_id": field_id,
                    "year": year,
                    "crop_code": 1 if crop_name == "Corn" else 5,
                    "crop_name": crop_name,
                    "pixel_count": 100,
                    "pct": 100.0,
                    "crop_source": "cdl",
                }
            )
        _write_csv(farm_tables / f"iowa_{year}_cdl.csv", cdl_columns, rows)

    rotation_columns = [
        "field_id",
        "rotation_sequence",
        "rotation_count",
        "rotation_patterns",
        "history_years",
        "history_start_year",
        "history_end_year",
        "crop_diversity",
        "corn_years",
        "soybean_years",
        "predicted_next_crop",
        "predicted_following_crop",
        "rotation_confidence",
        "rotation_outlook",
    ]
    rotation_rows = [
        {
            "field_id": field_id,
            "rotation_sequence": "Soybeans -> Corn -> Soybeans -> Corn -> Soybeans",
            "rotation_count": 4,
            "rotation_patterns": "Corn -> Soybeans",
            "history_years": 5,
            "history_start_year": 2019,
            "history_end_year": 2023,
            "crop_diversity": 2,
            "corn_years": 2,
            "soybean_years": 3,
            "predicted_next_crop": "Corn",
            "predicted_following_crop": "Soybeans",
            "rotation_confidence": "high",
            "rotation_outlook": "Fixture outlook",
        }
        for field_id in FIELD_IDS
    ]
    _write_csv(farm_tables / "iowa_crop_rotation.csv", rotation_columns, rotation_rows)

    soil_columns = [
        "field_id",
        "n_mukeys",
        "n_components",
        "n_horizons",
        "avg_om_pct",
        "avg_ph",
        "total_aws_inches",
        "avg_cec",
        "avg_clay_pct",
        "avg_sand_pct",
        "dominant_soil",
        "drainage_class",
        "soil_source",
        "ph_constraint",
        "erosion_risk",
    ]
    soil_rows = [
        {
            "field_id": field_id,
            "n_mukeys": 10,
            "n_components": 8,
            "n_horizons": 20,
            "avg_om_pct": 5.0 + index,
            "avg_ph": 6.5 + index * 0.1,
            "total_aws_inches": 7.0 + index,
            "avg_cec": 25.0,
            "avg_clay_pct": 25.0,
            "avg_sand_pct": 35.0,
            "dominant_soil": "Webster",
            "drainage_class": "Poorly drained",
            "soil_source": "ssurgo",
            "ph_constraint": "none",
            "erosion_risk": "moderate",
        }
        for index, field_id in enumerate(RICH_FIELDS)
    ]
    _write_csv(farm_tables / "iowa_ssurgo_summary.csv", soil_columns, soil_rows)

    for field_id in RICH_FIELDS:
        terrain_path = farm / "fields" / field_id / "derived" / "tables" / "dem_terrain_summary.csv"
        _write_csv(
            terrain_path,
            ["field_id", "elevation_min_m", "elevation_max_m", "slope_percent_p50"],
            [{"field_id": field_id, "elevation_min_m": 350.0, "elevation_max_m": 360.0, "slope_percent_p50": 2.0}],
        )

        ndvi_path = farm / "fields" / field_id / "derived" / "summaries" / "ndvi_yearly_summary.json"
        ndvi_path.parent.mkdir(parents=True, exist_ok=True)
        ndvi_path.write_text(
            json.dumps(
                {
                    "years": [
                        {
                            "field_id": field_id,
                            "field_slug": field_id,
                            "year": 2021,
                            "crop_name": "Corn",
                            "scene_count": 7,
                            "composite_tif": f"fields/{field_id}/ndvi_2021.tif",
                        },
                        {
                            "field_id": field_id,
                            "field_slug": field_id,
                            "year": 2022,
                            "crop_name": "Soybeans",
                            "scene_count": 8,
                            "composite_tif": f"fields/{field_id}/ndvi_2022.tif",
                        },
                    ]
                }
            ),
            encoding="utf-8",
        )

    a3_observation_columns = [
        "sensor",
        "scene_id",
        "scene_date",
        "year",
        "month",
        "day",
        "doy",
        "season_day",
        "in_season",
        "cloud_cover_pct",
        "ndvi_path",
        "qc_status",
        "qc_reason",
        "qc_detail",
        "qc_warning",
        "ndvi_mean",
        "ndvi_p05",
        "ndvi_p95",
        "ndvi_range",
        "ndvi_valid_pixels",
        "ndvi_field_pixels",
        "valid_pixel_fraction",
        "used_in_panel",
    ]
    a3_observation_rows = [
        {
            "sensor": "Sentinel-2",
            "scene_id": "fixture-1",
            "scene_date": "2021-05-01",
            "year": 2021,
            "month": 5,
            "day": 1,
            "doy": 121,
            "season_day": 31,
            "in_season": True,
            "cloud_cover_pct": 1.0,
            "ndvi_path": "fixture-1.tif",
            "qc_status": "pass",
            "qc_reason": "",
            "qc_detail": "",
            "qc_warning": "",
            "ndvi_mean": 0.35,
            "ndvi_p05": 0.25,
            "ndvi_p95": 0.45,
            "ndvi_range": 0.20,
            "ndvi_valid_pixels": 100,
            "ndvi_field_pixels": 100,
            "valid_pixel_fraction": 1.0,
            "used_in_panel": True,
        },
        {
            "sensor": "Sentinel-2",
            "scene_id": "fixture-2",
            "scene_date": "2021-06-01",
            "year": 2021,
            "month": 6,
            "day": 1,
            "doy": 152,
            "season_day": 62,
            "in_season": True,
            "cloud_cover_pct": 2.0,
            "ndvi_path": "fixture-2.tif",
            "qc_status": "pass",
            "qc_reason": "",
            "qc_detail": "",
            "qc_warning": "",
            "ndvi_mean": 0.55,
            "ndvi_p05": 0.45,
            "ndvi_p95": 0.65,
            "ndvi_range": 0.20,
            "ndvi_valid_pixels": 100,
            "ndvi_field_pixels": 100,
            "valid_pixel_fraction": 1.0,
            "used_in_panel": True,
        },
    ]
    _write_csv(a3_tables / "season_ndvi_observations.csv", a3_observation_columns, a3_observation_rows)

    a3_year_columns = [
        "year",
        "crop_name",
        "crop_purity_pct",
        "weather_days",
        "precip_in_total",
        "gdd_f_season_total",
        "temp_mean_f_season",
        "temp_max_f",
        "temp_min_f",
        "frost_days",
        "heat_days",
        "hot_days",
        "ndvi_observations",
        "ndvi_first_date",
        "ndvi_last_date",
        "ndvi_peak_mean",
        "ndvi_peak_date",
        "ndvi_season_mean",
        "ndvi_max_gap_days",
        "ndvi_gap_start",
        "ndvi_gap_end",
        "last_spring_frost",
        "first_fall_frost",
    ]
    _write_csv(
        a3_tables / "season_year_summary.csv",
        a3_year_columns,
        [
            {
                "year": 2021,
                "crop_name": "Soybeans",
                "crop_purity_pct": 98.6,
                "weather_days": 214,
                "precip_in_total": 20.0,
                "gdd_f_season_total": 3000.0,
                "temp_mean_f_season": 65.0,
                "temp_max_f": 100.0,
                "temp_min_f": 20.0,
                "frost_days": 10,
                "heat_days": 50,
                "hot_days": 5,
                "ndvi_observations": 7,
                "ndvi_first_date": "2021-05-01",
                "ndvi_last_date": "2021-10-01",
                "ndvi_peak_mean": 0.85,
                "ndvi_peak_date": "2021-08-01",
                "ndvi_season_mean": 0.45,
                "ndvi_max_gap_days": 45,
                "ndvi_gap_start": "2021-05-01",
                "ndvi_gap_end": "2021-06-15",
                "last_spring_frost": "2021-04-20",
                "first_fall_frost": "2021-10-20",
            },
            {
                "year": 2022,
                "crop_name": "Corn",
                "crop_purity_pct": 98.4,
                "weather_days": 214,
                "precip_in_total": 18.0,
                "gdd_f_season_total": 2900.0,
                "temp_mean_f_season": 64.0,
                "temp_max_f": 99.0,
                "temp_min_f": 21.0,
                "frost_days": 12,
                "heat_days": 45,
                "hot_days": 4,
                "ndvi_observations": 7,
                "ndvi_first_date": "2022-05-01",
                "ndvi_last_date": "2022-10-01",
                "ndvi_peak_mean": 0.80,
                "ndvi_peak_date": "2022-08-01",
                "ndvi_season_mean": 0.40,
                "ndvi_max_gap_days": 40,
                "ndvi_gap_start": "2022-05-01",
                "ndvi_gap_end": "2022-06-10",
                "last_spring_frost": "2022-04-22",
                "first_fall_frost": "2022-10-18",
            },
        ],
    )

    _write_csv(
        a3_tables / "season_crop_history.csv",
        [
            "field_slug",
            "year",
            "cdl_raster",
            "crop_code",
            "crop_name",
            "purity_pct",
            "pixel_count",
            "composition_crop_name",
            "composition_pct",
            "composition_check",
        ],
        [
            {
                "field_slug": "ia-r3",
                "year": 2021,
                "cdl_raster": "CDL_2021_19.tif",
                "crop_code": 5,
                "crop_name": "Soybeans",
                "purity_pct": 98.6,
                "pixel_count": 100,
                "composition_crop_name": "Soybeans",
                "composition_pct": 98.6,
                "composition_check": "match",
            },
            {
                "field_slug": "ia-r3",
                "year": 2022,
                "cdl_raster": "CDL_2022_19.tif",
                "crop_code": 1,
                "crop_name": "Corn",
                "purity_pct": 98.4,
                "pixel_count": 100,
                "composition_crop_name": "Corn",
                "composition_pct": 98.4,
                "composition_check": "match",
            },
        ],
    )

    _write_csv(
        a3_tables / "season_daily_weather.csv",
        ["field_id", "date", "year", "precip_in", "gdd_f_daily", "gdd_f_cumulative"],
        [
            {"field_id": "ia-r3", "date": "2021-04-01", "year": 2021, "precip_in": 0.0, "gdd_f_daily": 0.0, "gdd_f_cumulative": 0.0},
            {"field_id": "ia-r3", "date": "2021-04-02", "year": 2021, "precip_in": 0.1, "gdd_f_daily": 2.0, "gdd_f_cumulative": 2.0},
        ],
    )

    _write_csv(
        a2_tables / "weather_seasonal_metrics.csv",
        ["field_id", "grower", "year", "precip_in", "gdd_f", "frost_free_days"],
        [
            {
                "field_id": field_id,
                "grower": "IA",
                "year": 2021,
                "precip_in": 18.0,
                "gdd_f": 3000.0,
                "frost_free_days": 180,
            }
            for field_id in FIELD_IDS
        ],
    )
    _write_csv(
        a2_tables / "cdl_primary_crop.csv",
        ["grower", "field_id", "year", "primary_crop", "purity", "corn_pct", "soy_pct", "other_pct", "n_classes", "area_ac"],
        [
            {
                "grower": "IA",
                "field_id": field_id,
                "year": 2023,
                "primary_crop": "Corn",
                "purity": 98.0,
                "corn_pct": 98.0,
                "soy_pct": 1.0,
                "other_pct": 1.0,
                "n_classes": 3,
                "area_ac": 600.0,
            }
            for field_id in FIELD_IDS
        ],
    )
    _write_csv(
        a2_tables / "map_field_index.csv",
        ["field_id", "grower", "county", "centroid_lat", "centroid_lon", "crop_year", "crop", "area_ac"],
        [
            {
                "field_id": field_id,
                "grower": "IA",
                "county": "Kossuth",
                "centroid_lat": 43.1,
                "centroid_lon": -94.1,
                "crop_year": 2023,
                "crop": CROPS_2025[field_id],
                "area_ac": 600.0,
            }
            for field_id in FIELD_IDS
        ],
    )

    return runtime


def build_phase2_fixture_runtime(base: Path) -> Path:
    """Extend the base fixture with 2023-2024 growing-season weather and NDVI.

    Phase 2 defaults to the 2023 growing season, so the base fixture's two
    January 2021 weather rows are replaced with full April 1-October 31 daily
    seasons for every field plus yearly NDVI summaries covering 2021-2025.
    """

    runtime = build_fixture_runtime(base)
    farm = runtime / "growers" / "ia-grower" / "farms" / "iowa-demo-farm"
    farm_tables = farm / "derived" / "tables"

    weather_columns = [
        "field_id",
        "lat",
        "lon",
        "date",
        "T2M",
        "T2M_MAX",
        "T2M_MIN",
        "PRECTOTCORR",
        "ALLSKY_SFC_SW_DWN",
        "RH2M",
        "WS10M",
    ]
    year_parameters = {
        2023: {
            "T2M": 20.0,
            "T2M_MAX": 25.0,
            "T2M_MIN": 15.0,
            "PRECTOTCORR": 2.54,
        },
        2024: {
            "T2M": 18.5,
            "T2M_MAX": 32.0,
            "T2M_MIN": 16.0,
            "PRECTOTCORR": 3.81,
        },
    }
    weather_rows = []
    for index, field_id in enumerate(FIELD_IDS):
        latitude = 43.1 + index * 0.01
        longitude = -94.1 + index * 0.02
        for year, parameters in year_parameters.items():
            start = date(year, 4, 1)
            end = date(year, 10, 31)
            day = start
            while day <= end:
                weather_rows.append(
                    {
                        "field_id": field_id,
                        "lat": latitude,
                        "lon": longitude,
                        "date": day.isoformat(),
                        "T2M": parameters["T2M"] + index * 0.1,
                        "T2M_MAX": parameters["T2M_MAX"],
                        "T2M_MIN": parameters["T2M_MIN"] + index * 0.05,
                        "PRECTOTCORR": parameters["PRECTOTCORR"] + index * 0.127,
                        "ALLSKY_SFC_SW_DWN": 15.0,
                        "RH2M": 75.0,
                        "WS10M": 3.5,
                    }
                )
                day += timedelta(days=1)
    _write_csv(
        farm_tables / "iowa_weather_2021_2025.csv",
        weather_columns,
        weather_rows,
    )

    for field_id in RICH_FIELDS:
        ndvi_path = (
            farm
            / "fields"
            / field_id
            / "derived"
            / "summaries"
            / "ndvi_yearly_summary.json"
        )
        ndvi_path.parent.mkdir(parents=True, exist_ok=True)
        years = []
        for year in range(2021, 2026):
            if year == 2023:
                crop_name = CROPS_2025[field_id]
            else:
                crop_name = "Corn" if year % 2 == 0 else "Soybeans"
            years.append(
                {
                    "field_id": field_id,
                    "field_slug": field_id,
                    "year": year,
                    "crop_name": crop_name,
                    "scene_count": 9 if year == 2023 else 6 + (year % 3),
                    "composite_tif": f"fields/{field_id}/ndvi_{year}.tif",
                }
            )
        ndvi_path.write_text(
            json.dumps({"field_id": field_id, "field_slug": field_id, "years": years}),
            encoding="utf-8",
        )

    return runtime


PHASE3_NDVI_DATES = {
    2021: ("2021-04-01", "2021-05-26", "2021-06-05", "2021-07-20", "2021-08-22", "2021-09-01", "2021-10-26"),
    2022: ("2022-04-21", "2022-05-16", "2022-06-20", "2022-07-20", "2022-08-04", "2022-09-08", "2022-10-23"),
    2023: ("2023-04-06", "2023-05-04", "2023-06-20", "2023-07-10", "2023-08-22", "2023-09-08", "2023-10-21"),
    2024: ("2024-04-15", "2024-05-18", "2024-06-14", "2024-07-12", "2024-08-03", "2024-09-02", "2024-10-05"),
    2025: ("2025-04-08", "2025-05-10", "2025-06-19", "2025-07-14", "2025-08-26", "2025-09-27", "2025-10-10"),
}


def _phase3_weather_value(year: int, day_number: int, field_index: int) -> dict:
    """Return deterministic daily modeled weather in NASA POWER units."""

    progress = (day_number - 1) / 213.0
    seasonal = math.sin(math.pi * progress)
    year_offset = (year - 2023) * 0.5
    field_temp_offset = field_index * 0.25
    tmax_c = 16.0 + 14.0 * seasonal + year_offset + field_temp_offset
    tmin_c = tmax_c - 15.0 + 1.5 * seasonal
    if day_number <= 8 or day_number >= 207:
        tmin_c -= 5.0
    if day_number == 106:
        tmax_c += 7.0
    elif day_number == 105:
        tmax_c += 4.0
    tmean_c = (tmax_c + tmin_c) / 2.0

    precip_mm = 0.0
    scheduled = {
        20: 30.48,
        45: 10.0,
        75: 12.0,
        110: 8.0,
        140: 10.0,
        170: 9.0,
        200: 8.0,
    }
    if day_number in scheduled:
        year_factor = 1.0 + (year - 2023) * 0.05
        field_factor = 1.0 + field_index * 0.04
        precip_mm = scheduled[day_number] * year_factor * field_factor
    return {
        "T2M": tmean_c,
        "T2M_MAX": tmax_c,
        "T2M_MIN": tmin_c,
        "PRECTOTCORR": precip_mm,
    }


def build_phase3_fixture_runtime(base: Path) -> Path:
    """Extend the Phase 2 fixture with full 2021-2025 weather and A3 tables.

    Every field receives 214 April 1-October 31 daily weather rows for each
    year 2021-2025 with deterministic field and year differences. ``ia-r3``
    receives matching Assignment #3 daily weather, seven NDVI observations per
    year with p05/p95 ranges, year summaries, and crop history.
    """

    runtime = build_phase2_fixture_runtime(base)
    farm = runtime / "growers" / "ia-grower" / "farms" / "iowa-demo-farm"
    farm_tables = farm / "derived" / "tables"
    a3_tables = runtime / "eda" / "assignment-3-phase1" / "tables"

    weather_columns = [
        "field_id",
        "lat",
        "lon",
        "date",
        "T2M",
        "T2M_MAX",
        "T2M_MIN",
        "PRECTOTCORR",
        "ALLSKY_SFC_SW_DWN",
        "RH2M",
        "WS10M",
    ]
    weather_rows: list[dict] = []
    a3_daily_rows: list[dict] = []
    for index, field_id in enumerate(FIELD_IDS):
        latitude = 43.1 + index * 0.01
        longitude = -94.1 + index * 0.02
        for year in range(2021, 2026):
            day = date(year, 4, 1)
            day_number = 1
            while day.month <= 10:
                values = _phase3_weather_value(year, day_number, index)
                weather_rows.append(
                    {
                        "field_id": field_id,
                        "lat": latitude,
                        "lon": longitude,
                        "date": day.isoformat(),
                        **values,
                        "ALLSKY_SFC_SW_DWN": 15.0,
                        "RH2M": 72.0,
                        "WS10M": 3.5,
                    }
                )
                if field_id == "ia-r3":
                    tmax_f = values["T2M_MAX"] * 9.0 / 5.0 + 32.0
                    tmin_f = values["T2M_MIN"] * 9.0 / 5.0 + 32.0
                    tmean_f = values["T2M"] * 9.0 / 5.0 + 32.0
                    gdd_daily = (
                        max(
                            0.0,
                            (min(values["T2M_MAX"], 30.0) + values["T2M_MIN"])
                            / 2.0
                            - 10.0,
                        )
                        * 1.8
                    )
                    a3_daily_rows.append(
                        {
                            "field_id": "ia-r3",
                            "date": day.isoformat(),
                            "year": year,
                            "temp_max_f": tmax_f,
                            "temp_min_f": tmin_f,
                            "temp_mean_f": tmean_f,
                            "precip_in": values["PRECTOTCORR"] / 25.4,
                            "gdd_f_daily": gdd_daily,
                        }
                    )
                day += timedelta(days=1)
                day_number += 1
    _write_csv(
        farm_tables / "iowa_weather_2021_2025.csv",
        weather_columns,
        weather_rows,
    )

    a3_daily_frame = pd.DataFrame(a3_daily_rows)
    a3_daily_frame["gdd_f_cumulative"] = a3_daily_frame.groupby("year")[
        "gdd_f_daily"
    ].cumsum()
    _write_csv(
        a3_tables / "season_daily_weather.csv",
        [
            "field_id",
            "date",
            "year",
            "temp_max_f",
            "temp_min_f",
            "temp_mean_f",
            "precip_in",
            "gdd_f_daily",
            "gdd_f_cumulative",
        ],
        a3_daily_frame.to_dict("records"),
    )

    observation_columns = [
        "sensor",
        "scene_id",
        "scene_date",
        "year",
        "month",
        "day",
        "doy",
        "season_day",
        "in_season",
        "cloud_cover_pct",
        "ndvi_path",
        "qc_status",
        "qc_reason",
        "qc_detail",
        "qc_warning",
        "ndvi_mean",
        "ndvi_p05",
        "ndvi_p95",
        "ndvi_range",
        "ndvi_valid_pixels",
        "ndvi_field_pixels",
        "valid_pixel_fraction",
        "used_in_panel",
    ]
    observation_rows: list[dict] = []
    year_summary_rows: list[dict] = []
    crop_rows: list[dict] = []
    ndvi_shape = [0.20, 0.35, 0.55, 0.75, 0.85, 0.80, 0.55]
    for year in range(2021, 2026):
        crop_name = "Soybeans" if year % 2 == 1 else "Corn"
        crop_code = 5 if crop_name == "Soybeans" else 1
        crop_rows.append(
            {
                "field_slug": "ia-r3",
                "year": year,
                "cdl_raster": f"CDL_{year}_19.tif",
                "crop_code": crop_code,
                "crop_name": crop_name,
                "purity_pct": 98.5,
                "pixel_count": 100,
                "composition_crop_name": crop_name,
                "composition_pct": 98.5,
                "composition_check": "match",
            }
        )
        year_offset = -(year - 2023) * 0.01
        ndvi_means: list[float] = []
        ndvi_dates: list[str] = []
        for position, scene_date in enumerate(PHASE3_NDVI_DATES[year], start=1):
            timestamp = pd.Timestamp(scene_date)
            mean_value = round(ndvi_shape[position - 1] + year_offset, 3)
            p05 = round(mean_value - 0.06, 3)
            p95 = round(mean_value + 0.08, 3)
            ndvi_means.append(mean_value)
            ndvi_dates.append(scene_date)
            observation_rows.append(
                {
                    "sensor": "Sentinel-2",
                    "scene_id": f"fixture-{year}-{position}",
                    "scene_date": scene_date,
                    "year": year,
                    "month": timestamp.month,
                    "day": timestamp.day,
                    "doy": timestamp.day_of_year,
                    "season_day": (timestamp - pd.Timestamp(year=year, month=4, day=1)).days + 1,
                    "in_season": True,
                    "cloud_cover_pct": 1.0,
                    "ndvi_path": f"fixture-{year}-{position}.tif",
                    "qc_status": "pass",
                    "qc_reason": "",
                    "qc_detail": "",
                    "qc_warning": "",
                    "ndvi_mean": mean_value,
                    "ndvi_p05": p05,
                    "ndvi_p95": p95,
                    "ndvi_range": round(p95 - p05, 3),
                    "ndvi_valid_pixels": 100,
                    "ndvi_field_pixels": 100,
                    "valid_pixel_fraction": 1.0,
                    "used_in_panel": True,
                }
            )

        daily_year = a3_daily_frame.loc[a3_daily_frame["year"].eq(year)].copy()
        dates = pd.to_datetime(daily_year["date"])
        frost = daily_year.loc[daily_year["temp_min_f"] <= 32.0]
        frost_dates = pd.to_datetime(frost["date"])
        spring_frost = frost_dates.loc[frost_dates.dt.month <= 6]
        fall_frost = frost_dates.loc[frost_dates.dt.month >= 7]
        observation_dates = pd.to_datetime(pd.Series(ndvi_dates))
        gaps = observation_dates.diff().dt.days
        gap_position = int(gaps.idxmax())
        peak_position = int(pd.Series(ndvi_means).idxmax())
        year_summary_rows.append(
            {
                "year": year,
                "crop_name": crop_name,
                "crop_purity_pct": 98.5,
                "weather_days": len(daily_year),
                "precip_in_total": float(daily_year["precip_in"].sum()),
                "gdd_f_season_total": float(daily_year["gdd_f_cumulative"].iloc[-1]),
                "temp_mean_f_season": float(daily_year["temp_mean_f"].mean()),
                "temp_max_f": float(daily_year["temp_max_f"].max()),
                "temp_min_f": float(daily_year["temp_min_f"].min()),
                "frost_days": int((daily_year["temp_min_f"] <= 32.0).sum()),
                "heat_days": int((daily_year["temp_max_f"] >= 86.0).sum()),
                "hot_days": int((daily_year["temp_max_f"] >= 95.0).sum()),
                "ndvi_observations": len(ndvi_means),
                "ndvi_first_date": ndvi_dates[0],
                "ndvi_last_date": ndvi_dates[-1],
                "ndvi_peak_mean": ndvi_means[peak_position],
                "ndvi_peak_date": ndvi_dates[peak_position],
                "ndvi_season_mean": float(pd.Series(ndvi_means).mean()),
                "ndvi_max_gap_days": int(gaps.max()),
                "ndvi_gap_start": ndvi_dates[gap_position - 1],
                "ndvi_gap_end": ndvi_dates[gap_position],
                "last_spring_frost": (
                    spring_frost.max().strftime("%Y-%m-%d")
                    if not spring_frost.empty
                    else ""
                ),
                "first_fall_frost": (
                    fall_frost.min().strftime("%Y-%m-%d")
                    if not fall_frost.empty
                    else ""
                ),
            }
        )

    _write_csv(
        a3_tables / "season_ndvi_observations.csv",
        observation_columns,
        observation_rows,
    )
    _write_csv(
        a3_tables / "season_year_summary.csv",
        [
            "year",
            "crop_name",
            "crop_purity_pct",
            "weather_days",
            "precip_in_total",
            "gdd_f_season_total",
            "temp_mean_f_season",
            "temp_max_f",
            "temp_min_f",
            "frost_days",
            "heat_days",
            "hot_days",
            "ndvi_observations",
            "ndvi_first_date",
            "ndvi_last_date",
            "ndvi_peak_mean",
            "ndvi_peak_date",
            "ndvi_season_mean",
            "ndvi_max_gap_days",
            "ndvi_gap_start",
            "ndvi_gap_end",
            "last_spring_frost",
            "first_fall_frost",
        ],
        year_summary_rows,
    )
    _write_csv(
        a3_tables / "season_crop_history.csv",
        [
            "field_slug",
            "year",
            "cdl_raster",
            "crop_code",
            "crop_name",
            "purity_pct",
            "pixel_count",
            "composition_crop_name",
            "composition_pct",
            "composition_check",
        ],
        crop_rows,
    )
    return runtime


PHASE4_CROP_SEQUENCES: dict[str, tuple[str, str, str, str, str]] = {
    "ia-r1": ("Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"),
    "ia-r2": ("Corn", "Soybeans", "Corn", "Soybeans", "Corn"),
    "ia-r3": ("Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"),
    "ia-r4": ("Soybeans", "Corn", "Corn", "Soybeans", "Corn"),
    "ia-r5": ("Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"),
    "ia-r6": ("Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"),
    "ia-r7": ("Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"),
    "ia-r8": ("Corn", "Soybeans", "Corn", "Soybeans", "Corn"),
    "ia-r9": ("Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"),
    "ia-r10": ("Soybeans", "Corn", "Soybeans", "Corn", "Soybeans"),
}


def build_phase4_fixture_runtime(base: Path) -> Path:
    """Extend the Phase 3 fixture with Phase 4 soil and rotation detail.

    The fixture includes realistic 2019-2023 CDL composition with secondary
    crops, varied rotation sequences (including ia-r4 Corn -> Corn), the real
    ia-r1-ia-r3 SSURGO summary values, and ia-r3 2024-2025 label-only crop
    history. 2024 remains unsupported for the other nine fields; 2025 boundary
    crop labels exist for all ten fields.
    """

    runtime = build_phase3_fixture_runtime(base)
    farm = runtime / "growers" / "ia-grower" / "farms" / "iowa-demo-farm"
    farm_tables = farm / "derived" / "tables"
    a3_tables = runtime / "eda" / "assignment-3-phase1" / "tables"

    cdl_columns = [
        "field_id",
        "year",
        "crop_code",
        "crop_name",
        "pixel_count",
        "pct",
        "crop_source",
    ]
    for offset, year in enumerate(range(2019, 2024)):
        rows: list[dict] = []
        for index, field_id in enumerate(FIELD_IDS):
            primary = PHASE4_CROP_SEQUENCES[field_id][offset]
            secondary = "Corn" if primary == "Soybeans" else "Soybeans"
            primary_pct = 98.0 - index * 0.15 - (year - 2019) * 0.1
            secondary_pct = round(100.0 - primary_pct - 0.8, 2)
            rows.extend(
                [
                    {
                        "field_id": field_id,
                        "year": year,
                        "crop_code": 1 if primary == "Corn" else 5,
                        "crop_name": primary,
                        "pixel_count": int(round(primary_pct * 30)),
                        "pct": round(primary_pct, 2),
                        "crop_source": "cdl",
                    },
                    {
                        "field_id": field_id,
                        "year": year,
                        "crop_code": 1 if secondary == "Corn" else 5,
                        "crop_name": secondary,
                        "pixel_count": int(round(secondary_pct * 30)),
                        "pct": secondary_pct,
                        "crop_source": "cdl",
                    },
                    {
                        "field_id": field_id,
                        "year": year,
                        "crop_code": 176,
                        "crop_name": "Grass/Pasture",
                        "pixel_count": 24,
                        "pct": 0.8,
                        "crop_source": "cdl",
                    },
                ]
            )
        _write_csv(farm_tables / f"iowa_{year}_cdl.csv", cdl_columns, rows)

    rotation_columns = [
        "field_id",
        "rotation_sequence",
        "rotation_count",
        "rotation_patterns",
        "history_years",
        "history_start_year",
        "history_end_year",
        "crop_diversity",
        "corn_years",
        "soybean_years",
        "predicted_next_crop",
        "predicted_following_crop",
        "rotation_confidence",
        "rotation_outlook",
    ]
    rotation_rows: list[dict] = []
    for field_id in FIELD_IDS:
        sequence = list(PHASE4_CROP_SEQUENCES[field_id])
        patterns = sorted(
            {
                f"{sequence[index]} → {sequence[index + 1]}"
                for index in range(len(sequence) - 1)
            }
        )
        corn_years = sequence.count("Corn")
        soybean_years = sequence.count("Soybeans")
        if "Corn → Corn" in patterns:
            next_crop, following, confidence = "Corn", "Corn", "medium"
        elif sequence[-1] == "Corn":
            next_crop, following, confidence = "Soybeans", "Corn", "high"
        else:
            next_crop, following, confidence = "Corn", "Soybeans", "high"
        rotation_rows.append(
            {
                "field_id": field_id,
                "rotation_sequence": " -> ".join(sequence),
                "rotation_count": sum(
                    1
                    for index in range(len(sequence) - 1)
                    if sequence[index] != sequence[index + 1]
                ),
                "rotation_patterns": "; ".join(patterns),
                "history_years": 5,
                "history_start_year": 2019,
                "history_end_year": 2023,
                "crop_diversity": len(set(sequence)),
                "corn_years": corn_years,
                "soybean_years": soybean_years,
                "predicted_next_crop": next_crop,
                "predicted_following_crop": following,
                "rotation_confidence": confidence,
                "rotation_outlook": (
                    f"Heuristic outlook: {next_crop} next, then {following}, "
                    "based on the recent rotation pattern."
                ),
            }
        )
    _write_csv(farm_tables / "iowa_crop_rotation.csv", rotation_columns, rotation_rows)

    soil_columns = [
        "field_id",
        "n_mukeys",
        "n_components",
        "n_horizons",
        "avg_om_pct",
        "avg_ph",
        "total_aws_inches",
        "avg_cec",
        "avg_clay_pct",
        "avg_sand_pct",
        "dominant_soil",
        "drainage_class",
        "soil_source",
        "ph_constraint",
        "erosion_risk",
    ]
    soil_values = {
        "ia-r1": (7.862821, 6.989744, 8.00, 28.325641, 25.986486, 33.975676),
        "ia-r2": (9.425926, 6.918519, 5.51, 32.766667, 29.360000, 30.760000),
        "ia-r3": (5.917213, 6.865574, 11.65, 24.480328, 23.661017, 40.655932),
    }
    soil_rows = []
    for field_id in RICH_FIELDS:
        om, ph, aws, cec, clay, sand = soil_values[field_id]
        soil_rows.append(
            {
                "field_id": field_id,
                "n_mukeys": 20,
                "n_components": 12,
                "n_horizons": 30,
                "avg_om_pct": om,
                "avg_ph": ph,
                "total_aws_inches": aws,
                "avg_cec": cec,
                "avg_clay_pct": clay,
                "avg_sand_pct": sand,
                "dominant_soil": "Webster",
                "drainage_class": "Poorly drained",
                "soil_source": "ssurgo",
                "ph_constraint": "none",
                "erosion_risk": "moderate",
            }
        )
    _write_csv(farm_tables / "iowa_ssurgo_summary.csv", soil_columns, soil_rows)

    a3_crop_columns = [
        "field_slug",
        "year",
        "cdl_raster",
        "crop_code",
        "crop_name",
        "purity_pct",
        "pixel_count",
        "composition_crop_name",
        "composition_pct",
        "composition_check",
    ]
    a3_rows: list[dict] = []
    for offset, year in enumerate(range(2019, 2024)):
        crop = PHASE4_CROP_SEQUENCES["ia-r3"][offset]
        a3_rows.append(
            {
                "field_slug": "ia-r3",
                "year": year,
                "cdl_raster": f"CDL_{year}_19.tif",
                "crop_code": 1 if crop == "Corn" else 5,
                "crop_name": crop,
                "purity_pct": 98.5,
                "pixel_count": 100,
                "composition_crop_name": crop,
                "composition_pct": 98.5,
                "composition_check": "match",
            }
        )
    a3_rows.extend(
        [
            {
                "field_slug": "ia-r3",
                "year": 2024,
                "cdl_raster": "CDL_2024_19.tif",
                "crop_code": 1,
                "crop_name": "Corn",
                "purity_pct": 97.585,
                "pixel_count": 100,
                "composition_crop_name": "",
                "composition_pct": "",
                "composition_check": "not_covered",
            },
            {
                "field_slug": "ia-r3",
                "year": 2025,
                "cdl_raster": "CDL_2025_19.tif",
                "crop_code": 5,
                "crop_name": "Soybeans",
                "purity_pct": 90.439,
                "pixel_count": 100,
                "composition_crop_name": "",
                "composition_pct": "",
                "composition_check": "not_covered",
            },
        ]
    )
    _write_csv(a3_tables / "season_crop_history.csv", a3_crop_columns, a3_rows)
    return runtime


def _write_json_file(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


PHASE5_SENTINEL_COVERAGE: dict[str, dict[int, tuple[str, list[int], int]]] = {
    "ia-r1": {
        2021: ("partial", [3, 4, 5], 6),
        2022: ("partial", [3, 4, 5], 6),
        2023: ("partial", [3, 4, 5, 6], 5),
        2024: ("partial", [3], 8),
        2025: ("partial", [3], 8),
    },
    "ia-r2": {
        2021: ("partial", [3, 4], 7),
        2022: ("partial", [3, 4, 5, 6], 5),
        2023: ("partial", [3, 4, 5, 6, 7], 4),
        2024: ("partial", [3, 4], 7),
        2025: ("partial", [3], 8),
    },
    "ia-r3": {
        2021: ("full", [], 9),
        2022: ("full", [], 9),
        2023: ("full", [], 9),
        2024: ("full", [], 9),
        2025: ("full", [], 9),
    },
}


def build_phase5_fixture_runtime(base: Path) -> Path:
    """Extend the Phase 4 fixture with Phase 5 metadata and manifests.

    Adds weather/soil metadata for all ten fields, field-level soil summary
    files and empty soil stubs where appropriate, terrain manifests with the
    real runtime screening/conditioning warnings, Sentinel-2 yearly manifests
    with full coverage for ia-r3 and partial coverage for ia-r1/ia-r2, and
    NDVI composite build manifests.
    """

    runtime = build_phase4_fixture_runtime(base)
    farm = runtime / "growers" / "ia-grower" / "farms" / "iowa-demo-farm"
    farm_tables = farm / "derived" / "tables"
    field_manifests = farm / "manifests"
    field_manifests.mkdir(parents=True, exist_ok=True)

    _write_json_file(
        field_manifests / "csb_fields_provenance.json",
        {
            "source": "FIBOA us-usda-cropland (USDA NASS Crop Sequence Boundaries)",
            "url": "https://data.source.coop/fiboa/us-usda-cropland/us_usda_cropland.parquet",
            "license": "CC-BY-4.0 (FIBOA); USDA public (CSB)",
            "state": "IA",
            "state_fips": "19",
            "county_filter": "Kossuth",
            "fields": list(FIELD_IDS),
        },
    )
    _write_json_file(
        field_manifests / "soilgrids_provenance.json",
        {
            "source": "soilgrids_250m",
            "source_base": "https://files.isric.org/soilgrids/latest/data",
            "license": "CC-BY-4.0 (ISRIC data policy)",
            "grower_slug": "ia-grower",
            "farm_slug": "iowa-demo-farm",
            "fields": list(RICH_FIELDS),
        },
    )

    weather_frame = pd.read_csv(farm_tables / "iowa_weather_2021_2025.csv")
    soil_summary = pd.read_csv(farm_tables / "iowa_ssurgo_summary.csv")

    terrain_warnings = [
        "{'code': 'advisory_hydrology_proxy', 'severity': 'info', "
        "'message': 'hydrology_products_are_advisory_proxies_not_engineered_drainage_design'}",
        "{'code': 'conditioning_backend_unavailable', 'severity': 'warning', "
        "'message': 'Optional breach/fill backend unavailable; hydrology outputs use "
        "unconditioned DEM values.'}",
    ]

    for field_id in FIELD_IDS:
        field_root = farm / "fields" / field_id
        _write_json_file(
            field_root / "weather" / "metadata.json",
            {
                "dataset_name": "daily_weather",
                "source": "nasa-power",
                "spatial_scope": "field",
                "grower_slug": "ia-grower",
                "farm_slug": "iowa-demo-farm",
                "field_slug": field_id,
                "format": "csv",
                "crs": "EPSG:4326",
            },
        )
        _write_csv(
            field_root / "weather" / "daily_weather.csv",
            list(weather_frame.columns),
            weather_frame.loc[weather_frame["field_id"].eq(field_id)].to_dict("records"),
        )
        _write_json_file(
            field_root / "soil" / "metadata.json",
            {
                "dataset_name": "ssurgo_soil_types",
                "source": "usda-sda",
                "spatial_scope": "field",
                "grower_slug": "ia-grower",
                "farm_slug": "iowa-demo-farm",
                "field_slug": field_id,
                "format": "geojson",
                "crs": "EPSG:4326",
            },
        )

        if field_id in RICH_FIELDS:
            soil_rows = soil_summary.loc[soil_summary["field_id"].eq(field_id)]
            _write_csv(
                field_root / "soil" / "ssurgo_summary.csv",
                list(soil_summary.columns),
                soil_rows.to_dict("records"),
            )
            _write_csv(
                field_root / "soil" / "ssurgo_full.csv",
                ["field_id", "mukey", "compname", "comppct_r", "drainagecl"],
                [
                    {
                        "field_id": field_id,
                        "mukey": "1001",
                        "compname": "Webster",
                        "comppct_r": 100,
                        "drainagecl": "Poorly drained",
                    }
                ],
            )
            _write_json_file(
                field_root / "soil" / "ssurgo_soil_types.geojson",
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {"field_id": field_id, "mukey": "1001"},
                            "geometry": _geometry(0),
                        }
                    ],
                },
            )

            terrain_dir = field_root / "derived" / "tables"
            _write_csv(
                terrain_dir / "dem_terrain_summary.csv",
                [
                    "field_id",
                    "elevation_min_m",
                    "elevation_max_m",
                    "slope_percent_p05",
                    "slope_percent_p50",
                    "slope_percent_p95",
                    "conditioning_status",
                    "conditioning_backend",
                    "quality_warning_count",
                ],
                [
                    {
                        "field_id": field_id,
                        "elevation_min_m": 346.9,
                        "elevation_max_m": 361.5,
                        "slope_percent_p05": 0.49,
                        "slope_percent_p50": 1.94,
                        "slope_percent_p95": 6.24,
                        "conditioning_status": "skipped_backend_unavailable",
                        "conditioning_backend": "",
                        "quality_warning_count": 2,
                    }
                ],
            )
            _write_json_file(
                terrain_dir / "dem_terrain_summary.json",
                {
                    "field_id": field_id,
                    "conditioning_status": "skipped_backend_unavailable",
                    "conditioning_backend": None,
                    "quality_warning_count": 2,
                    "warnings": terrain_warnings,
                },
            )
            dem_path = field_root / "terrain" / "dem" / "dem_clipped.tif"
            dem_path.parent.mkdir(parents=True, exist_ok=True)
            dem_path.write_bytes(b"fixture-dem")
            _write_json_file(
                field_root / "terrain" / "dem" / "dem_source_reference.json",
                {
                    "selected_source": {
                        "adapter_id": "usgs_tnm_3dep",
                        "adapter_name": "USGS TNM 3DEP",
                        "citation": "U.S. Geological Survey 3D Elevation Program (3DEP), The National Map.",
                        "license": "Public domain (USGS 3DEP)",
                        "resolution_m": 1.0,
                        "acquisition_date": "2022-12-18",
                        "publication_date": "2022-12-09",
                    },
                    "warnings": terrain_warnings,
                },
            )
            _write_json_file(
                field_root / "manifests" / "dem_terrain_manifest.json",
                {
                    "status": "complete",
                    "field_id": field_id,
                    "selected_source": {
                        "adapter_id": "usgs_tnm_3dep",
                        "adapter_name": "USGS TNM 3DEP",
                        "citation": "U.S. Geological Survey 3D Elevation Program (3DEP), The National Map.",
                        "license": "Public domain (USGS 3DEP)",
                        "resolution_m": 1.0,
                        "acquisition_date": "2022-12-18",
                        "publication_date": "2022-12-09",
                    },
                    "warnings": terrain_warnings,
                },
            )
            _write_json_file(
                field_root / "manifests" / f"ndvi_composite_build_{field_id}.json",
                {
                    "status": "complete",
                    "step_name": f"ndvi_composite_build_{field_id}",
                },
            )
        else:
            _write_json_file(
                field_root / "soil" / "ssurgo_soil_types.geojson",
                {"type": "FeatureCollection", "features": []},
            )

        if field_id in PHASE5_SENTINEL_COVERAGE:
            years_payload = []
            for year, (coverage_status, missing_months, scene_count) in sorted(
                PHASE5_SENTINEL_COVERAGE[field_id].items()
            ):
                scenes = [
                    {
                        "scene_id": f"fixture-{field_id}-{year}-{index}",
                        "scene_date": f"{year}-{4 + (index % 7):02d}-{1 + (index % 20):02d}",
                        "cloud_cover": 1.0,
                        "status": "complete",
                    }
                    for index in range(scene_count)
                ]
                years_payload.append(
                    {
                        "year": year,
                        "status": "complete",
                        "scene_count": scene_count,
                        "coverage_months": [
                            month for month in range(1, 13) if month not in missing_months
                        ],
                        "missing_months": missing_months,
                        "coverage_status": coverage_status,
                        "scenes": scenes,
                    }
                )
        else:
            years_payload = []
        _write_json_file(
            field_root / "satellite" / "sentinel" / "manifest.json",
            {
                "dataset_name": "sentinel_imagery",
                "field_id": field_id,
                "field_slug": field_id,
                "grower_slug": "ia-grower",
                "farm_slug": "iowa-demo-farm",
                "years": years_payload,
            },
        )

    return runtime
