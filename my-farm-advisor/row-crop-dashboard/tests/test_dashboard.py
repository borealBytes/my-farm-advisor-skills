"""Unit and runtime integration tests for the Phase 5 Streamlit dashboard."""

from __future__ import annotations

import json
import os
import re
import sys
import unittest
from pathlib import Path

import pandas as pd

_SKILL_ROOT = Path(__file__).resolve().parents[1]
_SRC = _SKILL_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from row_crop_dashboard.dashboard_charts import (  # noqa: E402
    MAP_BOUNDARY_COLOR,
    MAP_MISSING_BOUNDARY_COLOR,
    YEAR_COMPARISON_COLORS,
    annual_crop_chart,
    crop_composition_chart,
    map_figure,
    ndvi_heatmap,
    ndvi_seasonal_chart,
    overview_field_size_chart,
    soil_drainage_chart,
    soil_property_bar,
    weather_event_chart,
    weather_gdd_chart,
    weather_historical_chart,
    weather_precip_chart,
    weather_temp_chart,
)
from row_crop_dashboard.dashboard_data import (  # noqa: E402
    ALL_FIELDS_LABEL,
    ALL_YEARS_LABEL,
    DATA_VERSION_ENV_VAR,
    DATA_VERSION_LEGACY,
    DATA_VERSION_PATHS,
    DATA_VERSION_PHASE6,
    NDVI_SCALING_AUDIT,
    PHASE6_NDVI_AUDIT,
    SENSORS,
    DashboardData,
    MapMetric,
    annual_crop_series,
    build_map_metric,
    clear_dashboard_cache,
    coverage_scope,
    crop_distribution,
    daily_weather_aggregate,
    data_quality_summary,
    event_days_scope,
    field_overview_scope,
    field_slugs,
    filter_by_field,
    filter_by_year,
    format_validation_timestamp,
    friendly_table,
    load_dashboard_data,
    map_metric_options,
    missing_notices_scope,
    natural_field_key,
    ndvi_audit_for_data,
    ndvi_field_sensor_scope,
    ndvi_historical_scope,
    ndvi_observations_scope,
    ndvi_summary,
    ndvi_summary_scope,
    normalize_data_version,
    normalize_field_filter,
    normalize_year_filter,
    overview_metrics,
    pretty_column_name,
    resolve_dashboard_paths,
    rotation_summary,
    select_insights,
    soil_drainage_scope,
    soil_ssurgo_scope,
    soilgrids_scope,
    validate_field_filter,
    weather_metrics_scope,
    weather_summary,
    weather_yearly,
    year_values,
)
from row_crop_dashboard.dependencies import InputValidationError, sha256_file  # noqa: E402


def _runtime_available() -> bool:
    root = os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not root:
        return False
    farm = (
        Path(root)
        / "data-pipeline"
        / "growers"
        / "ia-story-grower"
        / "farms"
        / "story-east-farm"
    )
    return (farm / "derived" / "integrated" / "field_master.geojson").is_file() and (
        farm / "derived" / "analytics" / "field_overview.csv"
    ).is_file()


def _phase6_runtime_available() -> bool:
    root = os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not root:
        return False
    farm = (
        Path(root)
        / "data-pipeline"
        / "growers"
        / "ia-story-grower"
        / "farms"
        / "story-east-farm"
    )
    return (farm / "derived" / "integrated-v2" / "field_master.geojson").is_file() and (
        farm / "derived" / "analytics-v2" / "field_overview.csv"
    ).is_file()


RUNTIME_AVAILABLE = _runtime_available()
PHASE6_RUNTIME_AVAILABLE = _phase6_runtime_available()


def _synthetic_geojson() -> dict:
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"field_slug": "ia-r1"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [[-93.5, 42.0], [-93.4, 42.0], [-93.4, 42.1], [-93.5, 42.1], [-93.5, 42.0]]
                    ],
                },
            },
            {
                "type": "Feature",
                "properties": {"field_slug": "ia-r2"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [[-93.3, 42.0], [-93.2, 42.0], [-93.2, 42.1], [-93.3, 42.1], [-93.3, 42.0]]
                    ],
                },
            },
        ],
    }


def _synthetic_overview() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "field_slug": ["ia-r1", "ia-r2"],
            "geometry_area_acres": [120.0, 80.0],
            "geometry_area_ha": [48.56, 32.37],
            "crop_sequence": ["Corn -> Soybeans", "Soybeans -> Corn"],
            "size_rank_largest": [1, 2],
            "centroid_lat": [42.05, 42.05],
            "centroid_lon": [-93.45, -93.25],
        }
    )


class HelperAndAuditTests(unittest.TestCase):
    def test_natural_field_key_orders_r2_before_r10(self):
        self.assertEqual(
            sorted(["ia-r10", "ia-r2", "ia-r1"], key=natural_field_key),
            ["ia-r1", "ia-r2", "ia-r10"],
        )

    def test_filter_normalization(self):
        self.assertIsNone(normalize_field_filter(None))
        self.assertIsNone(normalize_field_filter(""))
        self.assertIsNone(normalize_field_filter(ALL_FIELDS_LABEL))
        self.assertEqual(normalize_field_filter("ia-r3"), "ia-r3")
        self.assertIsNone(normalize_year_filter(None))
        self.assertIsNone(normalize_year_filter(ALL_YEARS_LABEL))
        self.assertEqual(normalize_year_filter("2024"), 2024)

    def test_filter_by_field_and_year_validate_columns(self):
        frame = pd.DataFrame({"field_slug": ["ia-r1", "ia-r2"], "year": [2021, 2022]})
        self.assertEqual(len(filter_by_field(frame, None)), 2)
        self.assertEqual(filter_by_field(frame, "ia-r1")["field_slug"].tolist(), ["ia-r1"])
        self.assertEqual(filter_by_year(frame, 2022)["year"].tolist(), [2022])
        with self.assertRaises(InputValidationError):
            filter_by_field(pd.DataFrame({"year": [2021]}), "ia-r1")
        with self.assertRaises(InputValidationError):
            filter_by_year(pd.DataFrame({"field_slug": ["ia-r1"]}), 2021)

    def test_ndvi_scaling_audit_metadata_is_complete_and_consistent(self):
        audit = NDVI_SCALING_AUDIT
        self.assertEqual(audit["status"], "verified_scaling_artifact_in_sentinel_2")
        self.assertLess(
            audit["sentinel_2_peak_mean_reported"],
            audit["sentinel_2_peak_mean_offset_corrected"],
        )
        self.assertAlmostEqual(
            audit["sentinel_2_peak_mean_offset_corrected"], 0.8751, places=4
        )
        self.assertAlmostEqual(audit["landsat_peak_mean_reported"], 0.9019, places=4)
        self.assertAlmostEqual(audit["sentinel_2_2021_peak_mean"], 0.8825, places=4)
        self.assertLess(
            audit["sentinel_2_2022_plus_reported_peak_mean"],
            audit["sentinel_2_2022_plus_corrected_peak_mean"],
        )
        checks = " ".join(audit["verified_checks"]).lower()
        for phrase in [
            "scaling",
            "cloud",
            "valid-pixel",
            "seasonal",
            "0.0000275",
            "-1000 dn",
            "no phase 3",
        ]:
            self.assertIn(phrase, checks)
        guidance = audit["dashboard_guidance"].lower()
        self.assertIn("separate", guidance)
        self.assertIn("do not interpret", guidance)
        self.assertIn("caveat", guidance)
        for year, values in audit["same_date_landsat_minus_sentinel"].items():
            self.assertGreater(values["reported"], 0.0)
            self.assertGreater(values["rows"], 0)

    def test_sensor_constants_are_separate(self):
        self.assertEqual(SENSORS, ("sentinel", "landsat"))
        self.assertEqual(len(set(SENSORS)), 2)

    def test_map_metric_options_cover_all_required_layers(self):
        options = map_metric_options()
        self.assertEqual(len(options), len(set(options)))
        for key in [
            "crop",
            "size",
            "ndvi_sentinel",
            "ndvi_landsat",
            "ssurgo_ph",
            "ssurgo_om",
            "ssurgo_awc",
            "ssurgo_clay",
            "soilgrids_clay",
            "soilgrids_ph",
            "soilgrids_soc",
        ]:
            self.assertIn(key, options)


class ChartBuilderTests(unittest.TestCase):
    def test_empty_figures_render_explicit_messages(self):
        self.assertIn(
            "No fields",
            overview_field_size_chart(pd.DataFrame()).layout.annotations[0].text,
        )
        self.assertIn(
            "No eligible in-season Sentinel-2 observations",
            ndvi_seasonal_chart(pd.DataFrame(), "sentinel", None, None)
            .layout.annotations[0]
            .text,
        )
        self.assertIn(
            "No SSURGO drainage",
            soil_drainage_chart(pd.DataFrame()).layout.annotations[0].text,
        )
        self.assertIn(
            "No soil values",
            soil_property_bar(pd.DataFrame(), "weighted_mean", "pH", "")
            .layout.annotations[0]
            .text,
        )

    def test_overview_crop_and_weather_charts_use_supplied_values(self):
        overview = _synthetic_overview()
        fig = overview_field_size_chart(overview, "ia-r1")
        self.assertEqual(len(fig.data), 1)
        self.assertEqual(list(fig.data[0].y), ["ia-r2", "ia-r1"])
        self.assertEqual(list(fig.data[0].x), [80.0, 120.0])

        distribution = pd.DataFrame(
            {
                "crop_name": ["Corn", "Soybeans"],
                "field_count": [1, 1],
                "field_year_count": [2, 1],
                "geometry_area_acres": [150.0, 50.0],
                "field_count_share_pct": [50.0, 50.0],
                "field_year_share_pct": [66.7, 33.3],
                "area_share_pct": [75.0, 25.0],
            }
        )
        fig = crop_composition_chart(distribution, title="Crop distribution — 2024")
        self.assertIn("2024", fig.layout.title.text)
        self.assertEqual(list(fig.data[0].y), ["Soybeans", "Corn"])
        self.assertEqual(list(fig.data[0].x), [50.0, 150.0])

        annual = pd.DataFrame(
            {
                "year": [2021, 2021, 2022, 2022],
                "crop_name": ["Corn", "Soybeans", "Corn", "Soybeans"],
                "field_count": [1, 1, 1, 1],
                "geometry_area_acres": [120.0, 80.0, 100.0, 100.0],
                "area_share_pct": [60.0, 40.0, 50.0, 50.0],
            }
        )
        fig = annual_crop_chart(annual, selected_year=2022)
        self.assertEqual(fig.layout.barmode, "stack")
        self.assertEqual(len(fig.data), 2)
        self.assertIn("2022", fig.data[0].x)

        dates = pd.date_range("2024-01-01", periods=3, freq="D")
        daily = pd.DataFrame(
            {
                "year": [2024, 2024, 2024],
                "date": dates,
                "precip_mm": [0.0, 12.5, 3.0],
                "tmax_c": [1.0, 3.0, 5.0],
                "tmean_c": [-2.0, -1.0, 1.0],
                "tmin_c": [-5.0, -4.0, -3.0],
                "gdd_cumulative_c_day": [float("nan")] * 3,
            }
        )
        precip = weather_precip_chart(daily, 2024)
        self.assertIn("NASA POWER grid-cell", precip.layout.title.text)
        self.assertEqual(len(precip.data), 1)
        temp = weather_temp_chart(daily, 2024)
        self.assertEqual(len(temp.data), 3)
        self.assertEqual([trace.name for trace in temp.data], ["Max", "Mean", "Min"])
        gdd = weather_gdd_chart(daily, 2024)
        self.assertEqual(len(gdd.data), 1)
        self.assertEqual(len(gdd.data[0].x), 0)

        yearly = pd.DataFrame(
            {
                "year": [2021, 2022],
                "precip_total_mm": [500.0, 600.0],
                "heavy_precip_days": [2.0, 4.0],
                "frost_days_le_0c": [1.0, 2.0],
                "hot_days_ge_30c": [10.0, 20.0],
                "extreme_heat_days_ge_35c": [0.0, 1.0],
            }
        )
        event = weather_event_chart(yearly, 2022)
        self.assertEqual(len(event.data), 4)
        hist = weather_historical_chart(
            yearly, "precip_total_mm", "Seasonal precipitation", "mm", 2022
        )
        self.assertEqual(len(hist.data), 1)
        self.assertEqual(list(hist.data[0].x), ["2021", "2022"])

    def test_ndvi_charts_preserve_actual_dates_and_missing_cells(self):
        observations = pd.DataFrame(
            {
                "field_slug": ["ia-r1", "ia-r1", "ia-r1"],
                "year": [2024, 2024, 2024],
                "sensor": ["sentinel", "sentinel", "sentinel"],
                "scene_date": pd.to_datetime(["2024-05-01", "2024-07-15", "2024-09-01"]),
                "mean_ndvi": [0.25, 0.82, 0.55],
            }
        )
        fig = ndvi_seasonal_chart(observations, "sentinel", "ia-r1", 2024)
        line_trace = fig.data[0]
        self.assertEqual(
            list(pd.to_datetime(line_trace.x)),
            list(pd.to_datetime(["2024-05-01", "2024-07-15", "2024-09-01"])),
        )
        self.assertEqual(list(line_trace.y), [0.25, 0.82, 0.55])
        peak_trace = fig.data[-1]
        self.assertEqual(peak_trace.y[0], 0.82)

        multi = ndvi_seasonal_chart(
            pd.concat([observations, observations.assign(year=2023)]),
            "sentinel",
            None,
            None,
        )
        self.assertGreaterEqual(len(multi.data), 2)

        summary = pd.DataFrame(
            {
                "field_slug": ["ia-r1", "ia-r2", "ia-r1", "ia-r2"],
                "year": [2024, 2024, 2025, 2025],
                "sensor": ["landsat"] * 4,
                "peak_ndvi": [0.8, float("nan"), 0.85, 0.9],
            }
        )
        heat = ndvi_heatmap(summary, "landsat", 2024)
        self.assertEqual(heat.data[0].type, "heatmap")
        self.assertEqual(heat.data[0].text[1][0], "Missing")

    def test_map_figure_marks_missing_fields_with_grey_trace(self):
        overview = _synthetic_overview()
        metric = MapMetric(
            key="ndvi_landsat",
            label="NDVI — Landsat",
            unit="NDVI (unitless)",
            values={"ia-r1": 0.9},
            display={"ia-r1": "0.900 (5-year mean peak)"},
            missing_fields=["ia-r2"],
            caveat="verified",
            period_note="test",
        )
        fig = map_figure(_synthetic_geojson(), metric, overview, selected_field="ia-r1")
        names = [trace.name for trace in fig.data]
        self.assertIn("NDVI — Landsat", names)
        self.assertIn("Missing data", names)
        missing_trace = next(trace for trace in fig.data if trace.name == "Missing data")
        self.assertEqual(list(missing_trace.locations), ["ia-r2"])
        self.assertEqual(fig.layout.map.zoom, 12.4)
        self.assertAlmostEqual(fig.layout.map.center.lat, 42.05)
        self.assertAlmostEqual(fig.layout.map.center.lon, -93.45)

        all_present = MapMetric(
            key="size",
            label="Field size (acres)",
            unit="acres",
            values={"ia-r1": 120.0, "ia-r2": 80.0},
            display={"ia-r1": "120.0 acres", "ia-r2": "80.0 acres"},
            missing_fields=[],
        )
        fig_all = map_figure(_synthetic_geojson(), all_present, overview, selected_field=None)
        self.assertNotIn("Missing data", [trace.name for trace in fig_all.data])
        self.assertEqual(fig_all.layout.map.zoom, 10.5)

    def test_drainage_chart_is_acreage_weighted_across_fields(self):
        drainage = pd.DataFrame(
            {
                "field_slug": ["ia-r1", "ia-r1", "ia-r2", "ia-r2"],
                "drainage_class": ["Well drained", "Poorly drained", "Well drained", "Poorly drained"],
                "map_unit_area_fraction_of_field": [1.0, 0.0, 0.5, 0.5],
                "geometry_area_acres": [300.0, 300.0, 100.0, 100.0],
            }
        )
        fig = soil_drainage_chart(drainage, None)
        frame = pd.DataFrame(
            {
                "drainage_class": list(fig.data[0].y),
                "share": list(fig.data[0].x),
            }
        ).set_index("drainage_class")["share"]
        self.assertAlmostEqual(float(frame["Well drained"]), 87.5)
        self.assertAlmostEqual(float(frame["Poorly drained"]), 12.5)
        self.assertIn("acreage-weighted", fig.layout.title.text)

        fig_field = soil_drainage_chart(
            drainage[drainage["field_slug"] == "ia-r2"], "ia-r2"
        )
        self.assertAlmostEqual(sum(fig_field.data[0].x), 100.0)

    def test_soil_property_bar_uses_supplied_method_and_values(self):
        frame = pd.DataFrame(
            {
                "field_slug": ["ia-r1", "ia-r2"],
                "weighted_mean": [6.7, 6.2],
                "weighted_method": ["method_a", "method_a"],
                "geometry_area_acres": [120.0, 80.0],
            }
        )
        fig = soil_property_bar(
            frame, "weighted_mean", "SSURGO pH", "pH", selected_field="ia-r1"
        )
        self.assertEqual(list(fig.data[0].y), ["ia-r2", "ia-r1"])
        self.assertEqual(list(fig.data[0].x), [6.2, 6.7])


@unittest.skipUnless(RUNTIME_AVAILABLE, "Validated Phase 3/4 runtime outputs are unavailable")
class RuntimeDashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        clear_dashboard_cache()
        cls.data: DashboardData = load_dashboard_data()

    @classmethod
    def tearDownClass(cls):
        clear_dashboard_cache()

    def test_loader_scope_and_paths(self):
        data = self.data
        self.assertEqual(
            field_slugs(data),
            ["ia-r1", "ia-r2", "ia-r3", "ia-r4", "ia-r5", "ia-r6", "ia-r7", "ia-r8", "ia-r9", "ia-r10"],
        )
        self.assertEqual(year_values(data), [2021, 2022, 2023, 2024, 2025])
        self.assertEqual(len(data.field_overview), 10)
        self.assertEqual(len(data.field_year_master), 50)
        self.assertEqual(len(data.daily_weather), 18260)
        self.assertEqual(len(data.ndvi_observations), 863)
        self.assertEqual(len(data.soil_properties), 1838)
        self.assertEqual(len(data.data_coverage_by_field_year), 50)
        self.assertEqual(len(data.field_master_geojson["features"]), 10)
        self.assertEqual(data.paths.grower_slug, "ia-story-grower")
        self.assertEqual(data.paths.farm_slug, "story-east-farm")

    def test_unknown_filters_and_scope_raise(self):
        data = self.data
        with self.assertRaises(InputValidationError):
            validate_field_filter(data, "ia-r99")
        with self.assertRaises(InputValidationError):
            resolve_dashboard_paths(farm_slug="missing-farm")
        with self.assertRaises(InputValidationError):
            ndvi_summary_scope(data, "combined", None, None)
        with self.assertRaises(InputValidationError):
            build_map_metric(data, "unknown_metric", None, None)

    def test_overview_crop_and_rotation_metrics(self):
        data = self.data
        overview = overview_metrics(data, None)
        self.assertEqual(overview["field_count"], 10)
        self.assertEqual(overview["field_year_count"], 50)
        self.assertAlmostEqual(overview["total_area_acres"], 3178.518426, places=4)
        self.assertAlmostEqual(overview["total_area_ha"], 1286.30077, places=4)
        self.assertEqual(overview["smallest_field_slug"], "ia-r6")
        self.assertEqual(overview["largest_field_slug"], "ia-r1")
        r1 = overview_metrics(data, "ia-r1")
        self.assertEqual(r1["field_count"], 1)
        self.assertAlmostEqual(r1["total_area_acres"], 536.895492, places=4)
        self.assertEqual(r1["field_year_count"], 5)
        self.assertEqual(len(field_overview_scope(data, None)), 10)

        crops = crop_distribution(data, None, None)
        by_crop = crops.set_index("crop_name")
        self.assertEqual(int(by_crop.loc["Corn", "field_year_count"]), 29)
        self.assertEqual(int(by_crop.loc["Soybeans", "field_year_count"]), 21)
        self.assertAlmostEqual(float(by_crop.loc["Corn", "area_share_pct"]), 57.5015, places=3)
        self.assertAlmostEqual(float(by_crop.loc["Soybeans", "area_share_pct"]), 42.4985, places=3)
        self.assertAlmostEqual(float(crops["area_share_pct"].sum()), 100.0, places=6)
        self.assertAlmostEqual(float(crops["field_year_share_pct"].sum()), 100.0, places=6)

        crops_2025 = crop_distribution(data, None, 2025).set_index("crop_name")
        self.assertEqual(int(crops_2025.loc["Corn", "field_count"]), 8)
        self.assertEqual(int(crops_2025.loc["Soybeans", "field_count"]), 2)
        self.assertAlmostEqual(float(crops_2025.loc["Corn", "area_share_pct"]), 82.16614, places=3)

        annual = annual_crop_series(data, None)
        self.assertEqual(sorted(annual["year"].unique().tolist()), [2021, 2022, 2023, 2024, 2025])
        self.assertTrue((annual.groupby("year")["area_share_pct"].sum().round(6) == 100.0).all())

        rotation = rotation_summary(data, None)
        self.assertEqual(rotation["transitions"], 40)
        self.assertEqual(rotation["changed"], 33)
        self.assertEqual(rotation["same"], 7)
        self.assertAlmostEqual(rotation["change_pct"], 82.5)
        self.assertEqual(rotation["longest_same_crop_run"], 4)
        rotation_r1 = rotation_summary(data, "ia-r1")
        self.assertEqual(rotation_r1["transitions"], 4)
        self.assertEqual(rotation_r1["changed"], 3)
        self.assertEqual(rotation_r1["longest_same_crop_run"], 2)

    def test_weather_summary_and_daily_charts_use_validated_metrics(self):
        data = self.data
        summary = weather_summary(data, None, 2025)
        self.assertEqual(summary["field_count"], 10)
        self.assertEqual(summary["field_year_rows"], 10)
        self.assertAlmostEqual(summary["precip_total_mm"], 712.70015, places=4)
        self.assertAlmostEqual(summary["mean_temp_c"], 19.18455, places=4)
        self.assertAlmostEqual(summary["gdd_total_c_day"], 1729.755, places=3)
        self.assertAlmostEqual(summary["heavy_precip_days"], 8.0)
        self.assertAlmostEqual(summary["hot_days_ge_30c"], 25.0)
        self.assertAlmostEqual(summary["extreme_heat_days_ge_35c"], 0.0)
        self.assertAlmostEqual(summary["frost_days_le_0c"], 6.5)
        self.assertAlmostEqual(summary["acreage_weighted"]["precip_total_mm"], 712.6395, places=4)

        period = weather_summary(data, None, None)
        self.assertEqual(period["field_year_rows"], 50)
        self.assertAlmostEqual(period["precip_total_mm"], 515.72021, places=4)
        self.assertAlmostEqual(period["acreage_weighted"]["precip_total_mm"], 515.7758, places=4)

        r1 = weather_summary(data, "ia-r1", 2025)
        self.assertEqual(r1["field_count"], 1)
        self.assertAlmostEqual(r1["precip_total_mm"], 713.8801, places=4)
        self.assertAlmostEqual(r1["gdd_total_c_day"], 1705.6598, places=3)
        self.assertIsNone(r1["acreage_weighted"])
        self.assertEqual(len(weather_metrics_scope(data, "ia-r1", 2025)), 1)

        daily = daily_weather_aggregate(data, None, 2025)
        self.assertEqual(len(daily), 365)
        self.assertEqual(daily["date"].min(), pd.Timestamp("2025-01-01"))
        self.assertEqual(daily["date"].max(), pd.Timestamp("2025-12-31"))
        self.assertTrue((daily["field_count"] == 10).all())
        self.assertEqual(len(daily_weather_aggregate(data, None, None)), 1826)
        self.assertEqual(daily["tmean_c"].notna().all(), True)

        events = event_days_scope(data, None, None)
        self.assertEqual(len(events), 3425)
        self.assertTrue(events["in_growing_season"].fillna(False).astype(bool).all())
        self.assertEqual(len(weather_yearly(data, None)), 5)

    def test_ndvi_sensor_separation_summaries_and_missing_fields(self):
        data = self.data
        sentinel = ndvi_summary(data, "sentinel", None, None)
        landsat = ndvi_summary(data, "landsat", None, None)
        self.assertEqual(sentinel["valid_field_count"], 10)
        self.assertEqual(sentinel["valid_field_year_count"], 50)
        self.assertEqual(sentinel["eligible_observations"], 282)
        self.assertAlmostEqual(sentinel["mean_peak_ndvi"], 0.6733127, places=6)
        self.assertEqual(sentinel["missing_fields"], [])
        self.assertEqual(landsat["valid_field_count"], 9)
        self.assertEqual(landsat["valid_field_year_count"], 45)
        self.assertEqual(landsat["eligible_observations"], 219)
        self.assertAlmostEqual(landsat["mean_peak_ndvi"], 0.901882422222, places=6)
        self.assertEqual(landsat["missing_fields"], ["ia-r8"])
        self.assertEqual(landsat["missing_field_count"], 1)

        r8_landsat = ndvi_summary(data, "landsat", "ia-r8", 2024)
        self.assertEqual(r8_landsat["valid_field_year_count"], 0)
        self.assertIsNone(r8_landsat["mean_peak_ndvi"])
        self.assertEqual(r8_landsat["missing_fields"], ["ia-r8"])
        self.assertEqual(r8_landsat["data_status_counts"], {"no_eligible_in_season_observations": 1})

        sentinel_obs = ndvi_observations_scope(data, "sentinel", None, None)
        landsat_obs = ndvi_observations_scope(data, "landsat", None, None)
        self.assertEqual(len(sentinel_obs), 282)
        self.assertEqual(len(landsat_obs), 219)
        self.assertEqual(set(sentinel_obs["sensor"].astype(str)), {"sentinel"})
        self.assertEqual(set(landsat_obs["sensor"].astype(str)), {"landsat"})
        for frame in [sentinel_obs, landsat_obs]:
            self.assertTrue(frame["in_growing_season"].fillna(False).astype(bool).all())
            self.assertTrue((frame["quality_flag"].astype(str) == "ok").all())
            months = frame["scene_date"].dt.month
            self.assertTrue(months.between(4, 9).all())
            self.assertTrue((frame["scene_date"].dt.year == frame["year"]).all())
            self.assertFalse(frame.duplicated(["field_slug", "scene_date"]).any())

        # Only eligible observations feed seasonal lines; out-of-season/low-quality
        # rows remain excluded and are never interpolated.
        all_landsat = ndvi_observations_scope(
            data, "landsat", None, None, eligible_only=False
        )
        self.assertEqual(len(all_landsat), 413)
        self.assertGreater(len(all_landsat), len(landsat_obs))

        # Field sensor summary is sensor-specific and historical comparisons stay separate.
        sentinel_fields = ndvi_field_sensor_scope(data, "sentinel", None)
        landsat_fields = ndvi_field_sensor_scope(data, "landsat", None)
        self.assertEqual(len(sentinel_fields), 10)
        self.assertEqual(len(landsat_fields), 10)
        self.assertEqual(set(sentinel_fields["sensor"].astype(str)), {"sentinel"})
        self.assertEqual(set(landsat_fields["sensor"].astype(str)), {"landsat"})
        hist = ndvi_historical_scope(data, "landsat", None, None)
        self.assertEqual(set(hist["sensor"].astype(str)), {"landsat"})
        self.assertEqual(len(ndvi_summary_scope(data, "landsat", None, None)), 50)

    def test_map_metrics_all_layers_and_missing_handling(self):
        data = self.data
        all_fields = field_slugs(data)
        options = map_metric_options()
        self.assertEqual(len(options), 11)
        for key in options:
            metric = build_map_metric(data, key, None, None)
            self.assertTrue(set(metric.values).issubset(set(all_fields)))
            self.assertEqual(
                set(metric.values) | set(metric.missing_fields), set(all_fields)
            )
            self.assertTrue(set(metric.values).isdisjoint(metric.missing_fields))
            fig = map_figure(
                data.field_master_geojson,
                metric,
                field_overview_scope(data, None),
                selected_field=None,
            )
            self.assertGreaterEqual(len(fig.data), 1)
            self.assertEqual(fig.data[0].type, "choroplethmap")

        landsat = build_map_metric(data, "ndvi_landsat", None, None)
        self.assertEqual(len(landsat.values), 9)
        self.assertEqual(landsat.missing_fields, ["ia-r8"])
        self.assertIn("verified", landsat.caveat.lower())
        landsat_2024 = build_map_metric(data, "ndvi_landsat", None, 2024)
        self.assertEqual(len(landsat_2024.values), 9)
        self.assertEqual(landsat_2024.missing_fields, ["ia-r8"])
        sentinel = build_map_metric(data, "ndvi_sentinel", None, None)
        self.assertEqual(len(sentinel.values), 10)
        self.assertIn("scaling audit", sentinel.caveat.lower())
        self.assertEqual(len(build_map_metric(data, "ndvi_sentinel", None, 2024).values), 10)

        crop_2024 = build_map_metric(data, "crop", None, 2024)
        self.assertTrue(crop_2024.categorical)
        self.assertEqual(crop_2024.label, "Crop in 2024")
        self.assertEqual(crop_2024.display["ia-r1"], "Corn (2024)")
        self.assertEqual(crop_2024.display["ia-r2"], "Soybeans (2024)")
        crop_latest = build_map_metric(data, "crop", None, None)
        self.assertEqual(crop_latest.label, "Crop in 2025")
        self.assertIn("latest year 2025", crop_latest.period_note)

        size = build_map_metric(data, "size", None, None)
        self.assertEqual(len(size.values), 10)
        self.assertAlmostEqual(size.values["ia-r1"], 536.895492, places=4)

        # Soil map layers are static: year filter does not change values or labels.
        for key in [
            "ssurgo_ph",
            "ssurgo_om",
            "ssurgo_awc",
            "ssurgo_clay",
            "soilgrids_clay",
            "soilgrids_ph",
            "soilgrids_soc",
        ]:
            metric_2021 = build_map_metric(data, key, None, 2021)
            metric_2025 = build_map_metric(data, key, None, 2025)
            self.assertEqual(metric_2021.values, metric_2025.values)
            self.assertIn("static", metric_2021.period_note.lower())
            self.assertIn("no year dimension", metric_2021.period_note.lower())
            self.assertEqual(len(metric_2021.values), 10)

    def test_soil_intelligence_is_static_and_source_separated(self):
        data = self.data
        ssurgo = soil_ssurgo_scope(data, None)
        self.assertEqual(len(ssurgo), 80)
        self.assertEqual(ssurgo["property"].nunique(), 8)
        self.assertEqual(set(ssurgo["soil_source"].astype(str)), {"ssurgo"})
        self.assertTrue(ssurgo["soil_is_static"].fillna(False).astype(bool).all())
        self.assertFalse(ssurgo["annual_soil_values_included"].fillna(False).astype(bool).any())
        ph_r1 = soil_ssurgo_scope(data, "ia-r1", "ph_1to1_water")
        self.assertEqual(len(ph_r1), 1)
        self.assertAlmostEqual(float(ph_r1["weighted_mean"].iloc[0]), 6.671543, places=5)

        soilgrids = soilgrids_scope(data, None)
        self.assertEqual(len(soilgrids), 90)
        self.assertEqual(soilgrids["property"].nunique(), 9)
        self.assertEqual(set(soilgrids["soil_source"].astype(str)), {"soilgrids_250m"})
        self.assertTrue(soilgrids["soil_is_static"].fillna(False).astype(bool).all())
        self.assertFalse(soilgrids["annual_soil_values_included"].fillna(False).astype(bool).any())

        awc = data.soil_awc_availability.set_index("soil_source")
        self.assertTrue(bool(awc.loc["ssurgo", "awc_supported"]))
        self.assertFalse(bool(awc.loc["soilgrids_250m", "awc_supported"]))
        self.assertNotIn("available_water_capacity_ratio", set(soilgrids["property"].astype(str)))

        for frame in [
            data.soil_ssurgo_field_property_summary,
            data.soil_ssurgo_depth_profile,
            data.soil_ssurgo_drainage_summary,
            data.soil_ssurgo_drainage_farm_summary,
            data.soilgrids_depth_profile,
            data.soilgrids_0_30cm_summary,
            data.soil_farm_summary,
        ]:
            self.assertNotIn("year", frame.columns)

        drainage_all = soil_drainage_scope(data, None)
        fig_all = soil_drainage_chart(drainage_all, None)
        self.assertAlmostEqual(sum(fig_all.data[0].x), 100.0, places=4)
        fig_r1 = soil_drainage_chart(soil_drainage_scope(data, "ia-r1"), "ia-r1")
        self.assertAlmostEqual(sum(fig_r1.data[0].x), 100.0, places=4)
        # Derived field/farm drainage shares match the validated Phase 4 farm summary.
        derived_shares = pd.DataFrame(
            {
                "drainage_class": list(fig_all.data[0].y),
                "share_pct": list(fig_all.data[0].x),
            }
        ).set_index("drainage_class")["share_pct"]
        farm_summary = data.soil_ssurgo_drainage_farm_summary.set_index("drainage_class")[
            "farm_area_share_map_unit_pct"
        ]
        for drainage_class, expected in farm_summary.items():
            self.assertAlmostEqual(
                float(derived_shares[drainage_class]), float(expected), places=3
            )
        for field_slug, group in soil_drainage_scope(data, None).groupby("field_slug"):
            self.assertAlmostEqual(
                float(group["map_unit_area_fraction_of_field"].sum()), 1.0, places=5
            )

    def test_coverage_quality_and_insights(self):
        data = self.data
        coverage = coverage_scope(data, None, None)
        self.assertEqual(len(coverage), 50)
        self.assertEqual(
            int(coverage["has_explicit_gap"].fillna(False).astype(bool).sum()), 38
        )
        self.assertEqual(
            int(coverage["landsat_in_season_coverage_gap"].fillna(False).astype(bool).sum()),
            19,
        )
        self.assertEqual(
            int(coverage["sentinel_in_season_coverage_gap"].fillna(False).astype(bool).sum()),
            0,
        )
        self.assertEqual(len(coverage_scope(data, "ia-r8", 2024)), 1)
        self.assertEqual(len(missing_notices_scope(data, None, None)), 119)
        self.assertEqual(len(missing_notices_scope(data, None, 2024)), 32)
        self.assertEqual(len(missing_notices_scope(data, "ia-r8", None)), 24)

        quality = data_quality_summary(data)
        self.assertEqual(quality["validation_status"], "passed")
        self.assertEqual(quality["check_count"], 10)
        self.assertEqual(quality["failed_count"], 0)
        self.assertEqual(quality["field_count"], 10)
        self.assertEqual(quality["field_year_count"], 50)
        self.assertEqual(quality["ndvi_observation_rows"], 863)
        self.assertEqual(quality["missing_data_notice_rows"], 119)
        self.assertTrue(quality["ndvi_sensors_separate"])
        self.assertTrue(quality["soil_static_only"])
        self.assertTrue(quality["preservation_preserved"])

        farm_insights = select_insights(data, None)
        self.assertEqual(len(farm_insights), 12)
        self.assertEqual(set(farm_insights["scope"].astype(str)), {"farm"})
        field_insights = select_insights(data, "ia-r1")
        self.assertEqual(len(field_insights), 13)
        self.assertTrue((field_insights["scope"].astype(str) == "farm").any())
        self.assertTrue(
            ((field_insights["scope"].astype(str) == "field") & (field_insights["field_slug"].astype(str) == "ia-r1")).any()
        )

    def test_real_data_charts_build_for_both_sensors_and_representative_views(self):
        data = self.data
        overview = field_overview_scope(data, None)
        fig = overview_field_size_chart(overview, "ia-r1")
        self.assertEqual(len(fig.data), 1)
        fig = crop_composition_chart(crop_distribution(data, None, None))
        self.assertEqual(len(fig.data), 1)
        fig = annual_crop_chart(annual_crop_series(data, None), 2025)
        self.assertEqual(fig.layout.barmode, "stack")
        daily = daily_weather_aggregate(data, None, 2025)
        self.assertIn("NASA POWER grid-cell", weather_precip_chart(daily, 2025).layout.title.text)
        self.assertIn("NASA POWER grid-cell", weather_temp_chart(daily, 2025).layout.title.text)
        self.assertEqual(len(weather_gdd_chart(daily, 2025).data), 1)
        self.assertEqual(len(weather_event_chart(weather_yearly(data, None), 2025).data), 4)
        self.assertEqual(
            len(
                weather_historical_chart(
                    weather_yearly(data, None),
                    "precip_total_mm",
                    "Seasonal precipitation",
                    "mm",
                    2025,
                ).data
            ),
            1,
        )
        for sensor in SENSORS:
            obs = ndvi_observations_scope(data, sensor, None, None)
            seasonal = ndvi_seasonal_chart(obs, sensor, None, None)
            self.assertGreaterEqual(len(seasonal.data), 2)
            single = ndvi_seasonal_chart(
                ndvi_observations_scope(data, sensor, "ia-r1", 2024),
                sensor,
                "ia-r1",
                2024,
            )
            self.assertGreaterEqual(len(single.data), 1)
            summary = ndvi_summary_scope(data, sensor, None, None)
            heat = ndvi_heatmap(summary, sensor, 2024)
            self.assertEqual(heat.data[0].type, "heatmap")
        ssurgo_ph = soil_ssurgo_scope(data, None, "ph_1to1_water")
        self.assertEqual(
            len(soil_property_bar(ssurgo_ph, "weighted_mean", "SSURGO pH", "pH").data), 1
        )

    def test_dashboard_helpers_are_read_only_for_runtime_outputs(self):
        farm = (
            Path(os.environ["DATA_PIPELINE_DATA_ROOT"])
            / "data-pipeline"
            / "growers"
            / "ia-story-grower"
            / "farms"
            / "story-east-farm"
            / "derived"
        )
        before = {
            path.relative_to(farm).as_posix(): (path.stat().st_size, sha256_file(path))
            for subdir in ["integrated", "analytics"]
            for path in sorted((farm / subdir).iterdir())
            if path.is_file()
        }
        self.assertEqual(len(before), 42)

        clear_dashboard_cache()
        data = load_dashboard_data()
        overview_metrics(data, None)
        crop_distribution(data, None, None)
        weather_summary(data, None, 2025)
        ndvi_summary(data, "landsat", None, None)
        coverage_scope(data, None, None)
        for key in map_metric_options():
            build_map_metric(data, key, None, None)
        daily_weather_aggregate(data, None, 2025)
        ndvi_seasonal_chart(
            ndvi_observations_scope(data, "sentinel", None, None),
            "sentinel",
            None,
            None,
        )

        after = {
            path.relative_to(farm).as_posix(): (path.stat().st_size, sha256_file(path))
            for subdir in ["integrated", "analytics"]
            for path in sorted((farm / subdir).iterdir())
            if path.is_file()
        }
        self.assertEqual(before, after)

    def test_app_smoke_test_and_filter_interactions(self):
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(_SKILL_ROOT / "app.py"), default_timeout=120)
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual([e.value for e in at.error], [])
        self.assertEqual(
            [tab.label for tab in at.tabs],
            [
                "Farm Overview",
                "Field Map",
                "Weather & Climate",
                "NDVI & Vegetation",
                "Soil Intelligence",
                "Coverage & Provenance",
            ],
        )
        labels = {box.label: box for box in at.selectbox}
        for label in [
            "Grower",
            "Farm",
            "Field",
            "Year",
            "Map color",
            "Focus field on map",
            "SSURGO property",
            "SoilGrids 0-30 cm property",
        ]:
            self.assertIn(label, labels)
        self.assertEqual(labels["Field"].value, None)
        self.assertEqual(labels["Year"].value, None)
        self.assertEqual(len(at.radio), 1)
        self.assertEqual(at.radio[0].options, ["Sentinel-2", "Landsat"])
        metric_labels = [metric.label for metric in at.metric]
        self.assertIn("Total acreage", metric_labels)
        self.assertIn("Sentinel-2 mean peak NDVI", metric_labels)

        # Missing-data field/year: ia-r8 has no eligible Landsat observation.
        for box in at.selectbox:
            if box.label == "Field":
                box.set_value("ia-r8")
            if box.label == "Year":
                box.set_value(2024)
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        metric_map = {metric.label: metric.value for metric in at.metric}
        self.assertEqual(metric_map["Landsat peak NDVI (2024)"], "Missing")
        self.assertEqual(metric_map["Crop 2024"], "Soybeans")

        # Switch to the Landsat NDVI view and confirm sensor separation and caveat.
        at.radio[0].set_value("Landsat")
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        metric_map = {metric.label: metric.value for metric in at.metric}
        self.assertIn("Landsat mean peak NDVI", metric_map)
        self.assertNotIn("Sentinel-2 mean peak NDVI", metric_map)

        # Reset filters and map to Landsat all years: ia-r8 missing warning is explicit.
        for box in at.selectbox:
            if box.label == "Field":
                box.set_value(None)
            if box.label == "Year":
                box.set_value(None)
            if box.label == "Map color":
                box.set_value("ndvi_landsat")
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertTrue(any("ia-r8" in warning.value for warning in at.warning))

        # Map layer/focus selection and static soil property selectors update without errors.
        for box in at.selectbox:
            if box.label == "Map color":
                box.set_value("ndvi_sentinel")
            if box.label == "Focus field on map":
                box.set_value("ia-r3")
            if box.label == "SSURGO property":
                box.set_value("clay")
            if box.label == "SoilGrids 0-30 cm property":
                box.set_value("soil_organic_carbon")
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        metric_map = {metric.label: metric.value for metric in at.metric}
        self.assertIn("Selected map value", metric_map)
        control_values = {box.label: box.value for box in at.selectbox}
        self.assertEqual(control_values["Map color"], "ndvi_sentinel")
        self.assertEqual(control_values["Focus field on map"], "ia-r3")
        self.assertEqual(control_values["SSURGO property"], "clay")
        self.assertEqual(control_values["SoilGrids 0-30 cm property"], "soil_organic_carbon")


class AppStaticInvariantTests(unittest.TestCase):
    def test_app_and_dashboard_modules_contain_required_sections_and_disclaimers(self):
        app_text = (_SKILL_ROOT / "app.py").read_text(encoding="utf-8")
        data_text = (
            _SKILL_ROOT / "src" / "row_crop_dashboard" / "dashboard_data.py"
        ).read_text(encoding="utf-8")
        charts_text = (
            _SKILL_ROOT / "src" / "row_crop_dashboard" / "dashboard_charts.py"
        ).read_text(encoding="utf-8")
        combined = "\n".join([app_text, data_text, charts_text])

        for tab in [
            "Farm Overview",
            "Field Map",
            "Weather & Climate",
            "NDVI & Vegetation",
            "Soil Intelligence",
            "Coverage & Provenance",
        ]:
            self.assertIn(tab, app_text)
        for phrase in [
            "NASA POWER grid-cell",
            "NDVI scaling audit",
            "BOA_ADD_OFFSET",
            "Sentinel-2",
            "Landsat",
            "SSURGO",
            "SoilGrids",
            "soil-health score",
            "does not estimate yield",
            "Missing",
        ]:
            self.assertIn(phrase, combined)
        self.assertNotIn("use_container_width", app_text)

        # Dashboard modules must not write to the runtime or repository.
        write_pattern = re.compile(
            r"\b(?:write_text|write_bytes|to_csv|to_json|write_csv|write_json|json\.dump|mkdir|unlink|rmtree)\s*\("
        )
        for name, text in [
            ("app.py", app_text),
            ("dashboard_data.py", data_text),
            ("dashboard_charts.py", charts_text),
        ]:
            self.assertIsNone(write_pattern.search(text), f"write call found in {name}")

        # Avoid unsupported claim language unless the same line explicitly negates it.
        claim_patterns = [
            re.compile(r"\b(?:will|expected|predicted|forecast)\s+yield\b", re.I),
            re.compile(r"\byield\s+(?:prediction|estimate|forecast)\b", re.I),
            re.compile(r"\bwe\s+recommend\b|\bshould\s+(?:apply|plant|fertilize|irrigate|treat)\b", re.I),
            re.compile(r"\bfertiliz(?:er|ation)\s+(?:rate|recommendation|advice)\b", re.I),
            re.compile(r"\bcauses?\b|\bcaused\s+by\b", re.I),
            re.compile(r"\bhigh[- ]risk\b|\blow[- ]risk\b|\brisk\s+(?:level|class|rating)\b", re.I),
            re.compile(r"\bsoil[- ]health\s+(?:score|index|rating)\b", re.I),
        ]
        negations = (
            "no yield",
            "no fertilizer",
            "no causal",
            "no agronomic risk",
            "no composite",
            "no soil-health",
            "does not",
            "not estimate",
            "descriptive only",
            "do not interpret",
        )
        for name, text in [
            ("app.py", app_text),
            ("dashboard_data.py", data_text),
            ("dashboard_charts.py", charts_text),
        ]:
            for line in text.splitlines():
                for pattern in claim_patterns:
                    match = pattern.search(line)
                    if match:
                        self.assertTrue(
                            any(marker in line.lower() for marker in negations),
                            f"unsupported claim language in {name}: {line.strip()!r}",
                        )

    def test_phase5_docs_and_reports_exist(self):
        for path in [
            _SKILL_ROOT / "docs" / "DASHBOARD.md",
            _SKILL_ROOT / "docs" / "NDVI_AUDIT.md",
            _SKILL_ROOT.parents[1] / "reports" / "final-project" / "phase-5" / "README.md",
            _SKILL_ROOT.parents[1] / "reports" / "final-project" / "phase-5" / "validation_report.md",
        ]:
            self.assertTrue(path.is_file(), f"missing Phase 5 doc/report: {path}")
            self.assertGreater(path.stat().st_size, 0)


class Phase6HelperAndPresentationTests(unittest.TestCase):
    def test_data_version_aliases_and_paths(self):
        self.assertEqual(DATA_VERSION_PATHS[DATA_VERSION_LEGACY], ("derived/integrated", "derived/analytics"))
        self.assertEqual(DATA_VERSION_PATHS[DATA_VERSION_PHASE6], ("derived/integrated-v2", "derived/analytics-v2"))
        for alias in ["phase6", "phase-6", "corrected", "v2", "PHASE6"]:
            self.assertEqual(normalize_data_version(alias), DATA_VERSION_PHASE6)
        for alias in ["legacy", "phase3", "phase4", "phase5"]:
            self.assertEqual(normalize_data_version(alias), DATA_VERSION_LEGACY)
        with self.assertRaises(InputValidationError):
            normalize_data_version("unsupported-version")

    def test_phase6_audit_metadata_and_formatting_helpers(self):
        audit = PHASE6_NDVI_AUDIT
        self.assertEqual(audit["status"], "corrected_metadata_verified_boa_add_offset")
        self.assertAlmostEqual(audit["sentinel_2_peak_mean_reported"], 0.673313, places=6)
        self.assertAlmostEqual(audit["sentinel_2_peak_mean_offset_corrected"], 0.875092, places=6)
        self.assertAlmostEqual(audit["sentinel_2_2021_peak_mean"], 0.882534, places=6)
        self.assertAlmostEqual(audit["sentinel_2_2022_plus_reported_peak_mean"], 0.621007, places=6)
        self.assertAlmostEqual(audit["sentinel_2_2022_plus_corrected_peak_mean"], 0.873231, places=6)
        self.assertAlmostEqual(audit["landsat_peak_mean_reported"], 0.901882, places=6)
        checks = " ".join(audit["verified_checks"]).lower()
        for phrase in [
            "source scene metadata",
            "62 unique sentinel-2 scenes",
            "-1000 dn",
            "pre-04.00",
            "double-correction",
            "nearest-neighbor",
            "ia-r8 2024",
            "0.8506-0.9129",
            "no original raster",
        ]:
            self.assertIn(phrase, checks)
        self.assertEqual(format_validation_timestamp("2026-12-22T01:14:13Z"), "2026-12-22 01:14 UTC")
        self.assertEqual(format_validation_timestamp(None), "Unknown")
        frame = pd.DataFrame(
            {
                "field_slug": ["ia-r1"],
                "peak_ndvi": [0.2],
                "ndvi_trend_r2": [0.9],
                "explicit_gap_notes": ["note"],
            }
        )
        friendly = friendly_table(frame)
        self.assertEqual(list(friendly.columns), ["Field", "Peak NDVI", "Trend R²", "Coverage notes"])
        self.assertEqual(pretty_column_name("unknown_new_column"), "Unknown new column")

    def test_presentation_palette_boundaries_and_chart_spacing(self):
        self.assertGreaterEqual(len(set(YEAR_COMPARISON_COLORS)), 5)
        self.assertNotEqual(MAP_BOUNDARY_COLOR, MAP_MISSING_BOUNDARY_COLOR)
        self.assertLess(MAP_BOUNDARY_COLOR.lower(), "#808080")
        self.assertLess(MAP_MISSING_BOUNDARY_COLOR.lower(), "#808080")
        dates = pd.date_range("2024-01-01", periods=4, freq="D")
        daily = pd.DataFrame(
            {
                "year": [2024] * 4 + [2025] * 4,
                "date": list(dates) + list(dates),
                "precip_mm": [1.0, 2.0, 3.0, 4.0] * 2,
                "tmean_c": [5.0, 6.0, 7.0, 8.0] * 2,
            }
        )
        precip = weather_precip_chart(daily, 2025)
        temp = weather_temp_chart(daily, 2025)
        self.assertGreaterEqual(precip.layout.margin.t, 90)
        self.assertGreaterEqual(temp.layout.margin.t, 90)
        self.assertGreaterEqual(precip.layout.legend.y, 1.0)
        self.assertGreaterEqual(temp.layout.legend.y, 1.0)
        precip_colors = [trace.marker.color for trace in precip.data]
        temp_colors = [trace.line.color for trace in temp.data]
        self.assertEqual(len(precip_colors), len(set(precip_colors)))
        self.assertEqual(len(temp_colors), len(set(temp_colors)))


@unittest.skipUnless(PHASE6_RUNTIME_AVAILABLE, "Validated Phase 6 corrected runtime outputs are unavailable")
class Phase6RuntimeDashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        clear_dashboard_cache()
        cls.data: DashboardData = load_dashboard_data(data_version=DATA_VERSION_PHASE6)

    @classmethod
    def tearDownClass(cls):
        clear_dashboard_cache()

    def test_versioned_paths_provenance_and_cache_separation(self):
        data = self.data
        self.assertEqual(data.data_version, DATA_VERSION_PHASE6)
        self.assertEqual(data.paths.integrated_dir.name, "integrated-v2")
        self.assertEqual(data.paths.analytics_dir.name, "analytics-v2")
        correction = data.sentinel2_correction
        self.assertIsInstance(correction, dict)
        self.assertEqual(correction["status"], "applied_metadata_verified_boa_add_offset")
        self.assertEqual(correction["metadata_scene_count"], 62)
        self.assertEqual(correction["manifest_scene_count"], 62)
        self.assertEqual(correction["offset_applied_scene_count"], 52)
        self.assertEqual(correction["no_offset_scene_count"], 10)
        self.assertEqual(correction["metadata_snapshot_sha256"], "c3e66647e78a6d59c678b3ae158e78d59597307281f75b8a35942b800d79de52")
        self.assertEqual(ndvi_audit_for_data(data), PHASE6_NDVI_AUDIT)
        self.assertEqual(
            ndvi_audit_for_data(load_dashboard_data(data_version=DATA_VERSION_LEGACY)),
            NDVI_SCALING_AUDIT,
        )

        clear_dashboard_cache()
        legacy = load_dashboard_data(data_version=DATA_VERSION_LEGACY)
        phase6_again = load_dashboard_data(data_version=DATA_VERSION_PHASE6)
        phase6_third = load_dashboard_data(data_version=DATA_VERSION_PHASE6)
        self.assertIsNot(legacy, phase6_again)
        self.assertIs(phase6_again, phase6_third)
        self.assertAlmostEqual(ndvi_summary(legacy, "sentinel", None, None)["mean_peak_ndvi"], 0.6733127, places=6)
        self.assertAlmostEqual(ndvi_summary(data, "sentinel", None, None)["mean_peak_ndvi"], 0.87509164, places=6)

    def test_corrected_ndvi_statistics_and_ia_r8_investigation(self):
        data = self.data
        sentinel = ndvi_summary(data, "sentinel", None, None)
        landsat = ndvi_summary(data, "landsat", None, None)
        self.assertEqual(sentinel["valid_field_count"], 10)
        self.assertEqual(sentinel["valid_field_year_count"], 50)
        self.assertEqual(sentinel["eligible_observations"], 282)
        self.assertAlmostEqual(sentinel["mean_peak_ndvi"], 0.87509164, places=6)
        self.assertAlmostEqual(landsat["mean_peak_ndvi"], 0.901882422222, places=6)
        self.assertEqual(landsat["missing_fields"], ["ia-r8"])

        summary = ndvi_summary_scope(data, "sentinel", None, None)
        self.assertAlmostEqual(
            float(summary.loc[summary["year"].astype(int) == 2021, "peak_ndvi"].mean()),
            0.882534,
            places=6,
        )
        self.assertAlmostEqual(
            float(summary.loc[summary["year"].astype(int) >= 2022, "peak_ndvi"].mean()),
            0.873231,
            places=6,
        )

        sentinel_obs = data.ndvi_observations[data.ndvi_observations["sensor"].astype(str) == "sentinel"]
        landsat_obs = data.ndvi_observations[data.ndvi_observations["sensor"].astype(str) == "landsat"]
        self.assertEqual(len(sentinel_obs), 450)
        self.assertEqual(len(landsat_obs), 413)
        self.assertEqual(sentinel_obs["scene_id"].nunique(), 62)
        applied = sentinel_obs[sentinel_obs["sentinel2_offset_applied"].astype(bool)]
        not_applied = sentinel_obs[~sentinel_obs["sentinel2_offset_applied"].astype(bool)]
        self.assertEqual(applied["scene_id"].nunique(), 52)
        self.assertEqual(not_applied["scene_id"].nunique(), 10)
        self.assertTrue((applied["sentinel2_boa_add_offset_red_dn"] == -1000).all())
        self.assertTrue((applied["sentinel2_boa_add_offset_nir_dn"] == -1000).all())
        self.assertTrue(not_applied["sentinel2_boa_add_offset_red_dn"].isna().all())
        applied_valid = applied.dropna(subset=["mean_ndvi", "sentinel2_uncorrected_mean_ndvi"])
        self.assertTrue((applied_valid["mean_ndvi"] > applied_valid["sentinel2_uncorrected_mean_ndvi"]).all())
        not_applied_valid = not_applied.dropna(subset=["mean_ndvi", "sentinel2_uncorrected_mean_ndvi"])
        self.assertTrue((not_applied_valid["mean_ndvi"] - not_applied_valid["sentinel2_uncorrected_mean_ndvi"]).abs().lt(1e-12).all())
        self.assertTrue(
            (applied.loc[applied["mean_ndvi"].isna(), "quality_flag"].astype(str) == "no_valid_pixels").all()
        )
        self.assertTrue(landsat_obs["sentinel2_offset_applied"].isna().all())

        r8_summary = ndvi_summary(data, "sentinel", "ia-r8", 2024)
        self.assertEqual(r8_summary["valid_field_year_count"], 1)
        self.assertEqual(r8_summary["eligible_observations"], 3)
        self.assertAlmostEqual(r8_summary["mean_peak_ndvi"], 0.229933, places=6)
        self.assertEqual(str(r8_summary["mean_peak_date"]), "2024-06-09")
        r8_all = ndvi_observations_scope(data, "sentinel", "ia-r8", 2024, eligible_only=False).sort_values("scene_date")
        self.assertEqual(len(r8_all), 9)
        eligible = ndvi_observations_scope(data, "sentinel", "ia-r8", 2024).sort_values("scene_date")
        self.assertEqual([pd.Timestamp(d).strftime("%Y-%m-%d") for d in eligible["scene_date"]], ["2024-04-15", "2024-05-23", "2024-06-09"])
        self.assertEqual([round(float(v), 6) for v in eligible["mean_ndvi"]], [0.171340, 0.189130, 0.229933])
        low_valid = r8_all[r8_all["quality_flag"].astype(str) == "low_valid_fraction"]
        self.assertEqual([pd.Timestamp(d).strftime("%Y-%m-%d") for d in low_valid["scene_date"]], ["2024-07-27", "2024-08-01", "2024-09-30"])
        self.assertEqual([round(float(v), 6) for v in low_valid["mean_ndvi"]], [0.725946, 0.819600, 0.382124])
        out_of_season = r8_all[~r8_all["in_growing_season"].fillna(False).astype(bool)]
        self.assertEqual([pd.Timestamp(d).strftime("%Y-%m-%d") for d in out_of_season["scene_date"]], ["2024-03-09", "2024-10-27", "2024-11-01"])
        year_2024 = ndvi_summary_scope(data, "sentinel", None, 2024)
        other = year_2024[year_2024["field_slug"].astype(str) != "ia-r8"]["peak_ndvi"]
        self.assertEqual(len(other), 9)
        self.assertAlmostEqual(float(other.min()), 0.850611, places=6)
        self.assertAlmostEqual(float(other.max()), 0.912910, places=6)
        self.assertEqual(ndvi_summary(data, "landsat", "ia-r8", 2024)["valid_field_year_count"], 0)

    def test_phase6_quality_map_caveat_and_read_only_versioned_outputs(self):
        data = self.data
        quality = data_quality_summary(data)
        self.assertEqual(quality["validation_status"], "passed")
        self.assertEqual(quality["check_count"], 11)
        self.assertEqual(quality["failed_count"], 0)
        self.assertEqual(quality["data_version"], DATA_VERSION_PHASE6)
        self.assertEqual(quality["sentinel2_correction_status"], "applied_metadata_verified_boa_add_offset")
        sentinel = build_map_metric(data, "ndvi_sentinel", None, None)
        self.assertIn("phase 6 corrected", sentinel.caveat.lower())
        self.assertIn("ia-r8", sentinel.caveat.lower())
        self.assertEqual(len(sentinel.values), 10)

        farm = data.paths.farm_root / "derived"
        before = {
            path.relative_to(farm).as_posix(): (path.stat().st_size, sha256_file(path))
            for subdir in ["integrated-v2", "analytics-v2"]
            for path in sorted((farm / subdir).iterdir())
            if path.is_file()
        }
        self.assertEqual(len(before), 42)
        clear_dashboard_cache()
        loaded = load_dashboard_data(data_version=DATA_VERSION_PHASE6)
        ndvi_summary(loaded, "sentinel", None, None)
        overview_metrics(loaded, None)
        weather_summary(loaded, None, 2025)
        coverage_scope(loaded, None, None)
        map_figure(
            loaded.field_master_geojson,
            build_map_metric(loaded, "ndvi_landsat", None, None),
            field_overview_scope(loaded, None),
            selected_field=None,
        )
        after = {
            path.relative_to(farm).as_posix(): (path.stat().st_size, sha256_file(path))
            for subdir in ["integrated-v2", "analytics-v2"]
            for path in sorted((farm / subdir).iterdir())
            if path.is_file()
        }
        self.assertEqual(before, after)

    def test_phase6_app_smoke_corrected_mode(self):
        from streamlit.testing.v1 import AppTest

        previous = os.environ.get(DATA_VERSION_ENV_VAR)
        os.environ[DATA_VERSION_ENV_VAR] = DATA_VERSION_PHASE6
        try:
            clear_dashboard_cache()
            at = AppTest.from_file(str(_SKILL_ROOT / "app.py"), default_timeout=120)
            at.run()
            self.assertEqual([e.value for e in at.exception], [])
            self.assertEqual([e.value for e in at.error], [])
            self.assertEqual(
                [tab.label for tab in at.tabs],
                [
                    "Farm Overview",
                    "Field Map",
                    "Weather & Climate",
                    "NDVI & Vegetation",
                    "Soil Intelligence",
                    "Coverage & Provenance",
                ],
            )
            metrics = {metric.label: metric.value for metric in at.metric}
            self.assertEqual(metrics.get("Sentinel-2 mean peak NDVI"), "0.875")
            self.assertEqual(metrics.get("Phase 6 validation"), "Passed")
            self.assertRegex(str(metrics.get("Validated at (UTC)")), r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC$")
            self.assertTrue(any("Phase 6 corrected Sentinel-2" in msg.value for msg in at.markdown))
            columns = {str(column) for table in at.dataframe for column in getattr(table.value, "columns", [])}
            self.assertIn("Field", columns)
            self.assertIn("Peak NDVI", columns)

            for box in at.selectbox:
                if box.label == "Field":
                    box.set_value("ia-r8")
                if box.label == "Year":
                    box.set_value(2024)
            at.run()
            self.assertEqual([e.value for e in at.exception], [])
            metrics = {metric.label: metric.value for metric in at.metric}
            self.assertEqual(metrics.get("Sentinel-2 peak NDVI (2024)"), "0.230")
            self.assertEqual(metrics.get("Landsat peak NDVI (2024)"), "Missing")

            # Corrected Sentinel-2 map layer and focus selection render the corrected peak.
            for box in at.selectbox:
                if box.label == "Map color":
                    box.set_value("ndvi_sentinel")
                if box.label == "Focus field on map":
                    box.set_value("ia-r8")
            at.run()
            self.assertEqual([e.value for e in at.exception], [])
            metrics = {metric.label: metric.value for metric in at.metric}
            self.assertEqual(metrics.get("Selected map value"), "0.230 (peak 2024-06-09)")

            # Sensor switching keeps Landsat separate in Phase 6 mode.
            at.radio[0].set_value("Landsat")
            at.run()
            self.assertEqual([e.value for e in at.exception], [])
            metrics = {metric.label: metric.value for metric in at.metric}
            self.assertIn("Landsat mean peak NDVI", metrics)
            self.assertEqual(metrics.get("Landsat mean peak NDVI"), "Missing")
            self.assertNotIn("Sentinel-2 mean peak NDVI", metrics)

            # Static soil property selectors work in corrected mode.
            for box in at.selectbox:
                if box.label == "SSURGO property":
                    box.set_value("clay")
                if box.label == "SoilGrids 0-30 cm property":
                    box.set_value("soil_organic_carbon")
            at.run()
            self.assertEqual([e.value for e in at.exception], [])
            control_values = {box.label: box.value for box in at.selectbox}
            self.assertEqual(control_values["SSURGO property"], "clay")
            self.assertEqual(control_values["SoilGrids 0-30 cm property"], "soil_organic_carbon")
        finally:
            clear_dashboard_cache()
            if previous is None:
                os.environ.pop(DATA_VERSION_ENV_VAR, None)
            else:
                os.environ[DATA_VERSION_ENV_VAR] = previous


if __name__ == "__main__":
    unittest.main()
