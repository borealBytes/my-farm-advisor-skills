"""Focused automated tests for Phase 1 data loaders and coverage."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src.charts import cdl_sequence_matrix, season_slice
from src.config import EXPECTED_FIELDS, RICH_FIELDS, ConfigurationError, load_config
from src.data import (
    DataNotFoundError,
    DataSchemaError,
    clear_caches,
    load_a2_cdl_primary_crop,
    load_a2_map_field_index,
    load_a2_table,
    load_a2_weather_seasonal,
    load_a3_crop_history,
    load_a3_daily_weather,
    load_a3_ndvi_observations,
    load_a3_table,
    load_a3_year_summary,
    load_boundaries,
    load_cdl_history,
    load_crop_rotation,
    load_farm_metadata,
    load_field_weather,
    load_ndvi_yearly_summary,
    load_soil_horizons,
    load_soil_summary,
    load_weather,
)
from src.mapping import boundary_feature_collection, field_centroids, map_scope
from src.metrics import (
    COVERAGE_COLUMNS,
    build_coverage_registry,
    build_dataset_inventory,
    build_farm_summary,
)
from tests.fixture_builder import build_fixture_runtime


class Phase1DataTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_fixture_runtime(self.base)
        self.config = load_config(self.base)
        clear_caches()

    def tearDown(self) -> None:
        clear_caches()
        self.temp_dir.cleanup()

    def test_config_uses_runtime_base_convention(self) -> None:
        self.assertEqual(self.config.data_root, self.base)
        self.assertEqual(self.config.runtime_root, self.base / "data-pipeline")

        with self.assertRaises(ConfigurationError):
            load_config(self.runtime_root)

    def test_config_reads_environment_runtime_base(self) -> None:
        with patch.dict(os.environ, {"DATA_PIPELINE_DATA_ROOT": str(self.base)}):
            config = load_config()
        self.assertEqual(config.runtime_root, self.base / "data-pipeline")

    def test_farm_metadata_and_boundaries_load(self) -> None:
        metadata = load_farm_metadata(self.runtime_root)
        self.assertEqual(metadata["display_name"], "Iowa Demo Farm")

        boundaries = load_boundaries(self.runtime_root)
        self.assertEqual(len(boundaries), 10)
        self.assertEqual(set(boundaries["field_id"]), set(EXPECTED_FIELDS))
        self.assertIn("geometry", boundaries.columns)
        self.assertFalse(boundaries["area_acres"].isna().any())

    def test_weather_schema_dates_and_field_slice(self) -> None:
        weather = load_weather(self.runtime_root)
        self.assertEqual(len(weather), 20)
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(weather["date"]))
        self.assertEqual(set(weather["year"]), {2021})
        self.assertFalse(weather.duplicated(["field_id", "date"]).any())

        field_weather = load_field_weather(self.runtime_root, "ia-r1")
        self.assertEqual(len(field_weather), 2)
        self.assertEqual(set(field_weather["field_id"]), {"ia-r1"})

    def test_cdl_history_and_rotation_load(self) -> None:
        cdl = load_cdl_history(self.runtime_root)
        self.assertEqual(len(cdl), 50)
        self.assertEqual(set(cdl["year"]), {2019, 2020, 2021, 2022, 2023})
        self.assertEqual(cdl["field_id"].nunique(), 10)
        self.assertTrue(cdl["source_file"].str.endswith(".csv").all())

        rotation = load_crop_rotation(self.runtime_root)
        self.assertEqual(len(rotation), 10)
        self.assertEqual(rotation["field_id"].nunique(), 10)

    def test_soil_summary_and_horizons_missing_behavior(self) -> None:
        soil = load_soil_summary(self.runtime_root)
        self.assertEqual(len(soil), 3)
        self.assertEqual(set(soil["field_id"]), set(RICH_FIELDS))
        self.assertEqual(float(soil["avg_om_pct"].mean()), 6.0)

        with self.assertRaises(DataNotFoundError):
            load_soil_horizons(self.runtime_root)

    def test_ndvi_summary_and_assignment3_tables_load(self) -> None:
        ndvi = load_ndvi_yearly_summary(self.runtime_root)
        self.assertEqual(len(ndvi), 6)
        self.assertEqual(set(ndvi["field_id"]), set(RICH_FIELDS))
        self.assertEqual(set(ndvi["year"]), {2021, 2022})

        observations = load_a3_ndvi_observations(self.runtime_root)
        self.assertEqual(len(observations), 2)
        self.assertEqual(set(observations["field_id"]), {"ia-r3"})

        year_summary = load_a3_year_summary(self.runtime_root)
        self.assertEqual(len(year_summary), 2)
        self.assertEqual(set(year_summary["field_id"]), {"ia-r3"})

        crop_history = load_a3_crop_history(self.runtime_root)
        self.assertEqual(len(crop_history), 2)
        self.assertEqual(set(crop_history["field_id"]), {"ia-r3"})

        daily_weather = load_a3_daily_weather(self.runtime_root)
        self.assertEqual(len(daily_weather), 2)

    def test_assignment2_tables_load(self) -> None:
        weather = load_a2_weather_seasonal(self.runtime_root)
        self.assertEqual(len(weather), 10)
        self.assertEqual(weather["field_id"].nunique(), 10)

        cdl = load_a2_cdl_primary_crop(self.runtime_root)
        self.assertEqual(len(cdl), 10)
        self.assertEqual(cdl["field_id"].nunique(), 10)

        index = load_a2_map_field_index(self.runtime_root)
        self.assertEqual(len(index), 10)

        generic = load_a2_table(self.runtime_root, "weather_seasonal_metrics.csv")
        self.assertEqual(len(generic), 10)
        generic_a3 = load_a3_table(self.runtime_root, "season_year_summary.csv")
        self.assertEqual(len(generic_a3), 2)

        with self.assertRaises(ValueError):
            load_a2_table(self.runtime_root, "../weather_seasonal_metrics.csv")

    def test_coverage_registry_marks_core_and_rich_fields(self) -> None:
        coverage = build_coverage_registry(self.runtime_root)
        self.assertEqual(tuple(coverage.columns), COVERAGE_COLUMNS)
        self.assertEqual(len(coverage), 10)
        self.assertEqual(set(coverage["field_id"]), set(EXPECTED_FIELDS))

        self.assertTrue(coverage["boundary"].all())
        self.assertTrue(coverage["weather"].all())
        self.assertTrue(coverage["cdl"].all())

        expected_rich = set(RICH_FIELDS)
        self.assertEqual(set(coverage.loc[coverage["soil"], "field_id"]), expected_rich)
        self.assertEqual(set(coverage.loc[coverage["terrain"], "field_id"]), expected_rich)
        self.assertEqual(set(coverage.loc[coverage["ndvi_composite"], "field_id"]), expected_rich)
        self.assertEqual(set(coverage.loc[coverage["rich_analytics"], "field_id"]), expected_rich)
        self.assertEqual(set(coverage.loc[coverage["ndvi_observations"], "field_id"]), {"ia-r3"})

        core_only = coverage.loc[coverage["field_id"].isin(["ia-r4", "ia-r10"])]
        self.assertTrue(core_only["coverage_label"].eq("Core").all())
        self.assertFalse(core_only["rich_analytics"].any())

    def test_farm_summary_and_inventory(self) -> None:
        boundaries = load_boundaries(self.runtime_root)
        soil = load_soil_summary(self.runtime_root)
        weather = load_weather(self.runtime_root)
        coverage = build_coverage_registry(self.runtime_root)

        summary = build_farm_summary(boundaries, soil, weather, coverage)
        self.assertEqual(summary.total_fields, 10)
        self.assertEqual(summary.total_acres, 6450.0)
        self.assertEqual(summary.rich_fields, 3)
        self.assertEqual(summary.soil_fields, 3)
        self.assertEqual(summary.weather_years, (2021,))
        self.assertEqual(summary.avg_om_pct, 6.0)

        inventory = build_dataset_inventory(self.runtime_root)
        self.assertEqual(len(inventory), 11)
        self.assertTrue(inventory["status"].eq("Available").all())
        self.assertGreater(int(inventory.loc[inventory["dataset"] == "Field boundaries", "rows"].iloc[0]), 0)

    def test_missing_required_dataset_raises_clear_error(self) -> None:
        soil_path = self.runtime_root / "growers" / "ia-grower" / "farms" / "iowa-demo-farm" / "derived" / "tables" / "iowa_ssurgo_summary.csv"
        soil_path.unlink()
        clear_caches()

        with self.assertRaises(DataNotFoundError):
            load_soil_summary(self.runtime_root)

        coverage = build_coverage_registry(self.runtime_root)
        self.assertFalse(coverage["soil"].any())
        self.assertFalse(coverage["rich_analytics"].any())

    def test_missing_optional_ndvi_summary_is_skipped(self) -> None:
        ndvi_path = self.runtime_root / "growers" / "ia-grower" / "farms" / "iowa-demo-farm" / "fields" / "ia-r2" / "derived" / "summaries" / "ndvi_yearly_summary.json"
        ndvi_path.unlink()
        clear_caches()

        ndvi = load_ndvi_yearly_summary(self.runtime_root)
        self.assertEqual(set(ndvi["field_id"]), {"ia-r1", "ia-r3"})

        coverage = build_coverage_registry(self.runtime_root)
        ia_r2 = coverage.loc[coverage["field_id"].eq("ia-r2")].iloc[0]
        self.assertFalse(bool(ia_r2["ndvi_composite"]))
        self.assertFalse(bool(ia_r2["rich_analytics"]))

    def test_invalid_weather_schema_raises_schema_error(self) -> None:
        weather_path = self.runtime_root / "growers" / "ia-grower" / "farms" / "iowa-demo-farm" / "derived" / "tables" / "iowa_weather_2021_2025.csv"
        weather_path.write_text("field_id,date\nia-r1,2021-01-01\n", encoding="utf-8")
        clear_caches()

        with self.assertRaises(DataSchemaError):
            load_weather(self.runtime_root)

    def test_chart_data_helpers(self) -> None:
        weather = load_weather(self.runtime_root)
        cdl = load_cdl_history(self.runtime_root)

        season = season_slice(weather, "ia-r1", 2021, start_month=1, end_month=1)
        self.assertEqual(len(season), 2)
        self.assertTrue(season["date"].is_monotonic_increasing)

        empty_season = season_slice(weather, "ia-r1", 2021)
        self.assertEqual(len(empty_season), 0)

        matrix = cdl_sequence_matrix(cdl)
        self.assertEqual(matrix.shape[0], 10)
        self.assertEqual(matrix.shape[1], 5)

    def test_mapping_helpers(self) -> None:
        boundaries = load_boundaries(self.runtime_root)
        collection = boundary_feature_collection(boundaries)
        self.assertEqual(collection["type"], "FeatureCollection")
        self.assertEqual(len(collection["features"]), 10)

        centroids = field_centroids(boundaries)
        self.assertEqual(len(centroids), 10)
        self.assertTrue(centroids[["latitude", "longitude"]].notna().all().all())

        scope = map_scope(boundaries)
        self.assertEqual(scope["field_count"], 10)
        self.assertLess(scope["min_longitude"], scope["max_longitude"])


if __name__ == "__main__":
    unittest.main()
