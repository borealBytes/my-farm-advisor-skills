"""Unit tests for the Phase 3 integrated agricultural data model."""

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

from row_crop_dashboard.config import (  # noqa: E402
    discover_field_years,
    discover_fields,
    load_config,
    natural_sort_key,
)
from row_crop_dashboard.dependencies import InputValidationError, sha256_file  # noqa: E402
from row_crop_dashboard.integrate import build_field_year_master  # noqa: E402
from row_crop_dashboard.loaders import load_crop_composition  # noqa: E402
from row_crop_dashboard.preservation import compare_runtime_to_baseline  # noqa: E402
from row_crop_dashboard.provenance import write_csv, write_json  # noqa: E402
from row_crop_dashboard.validation import (  # noqa: E402
    classify_ndvi_quality,
    expected_change_type,
    gdd_daily_values,
)


def _make_runtime(tmp: Path, fields: list[str], years: list[int]) -> tuple[Path, Path]:
    runtime_root = tmp / "runtime"
    runtime_base = runtime_root / "data-pipeline"
    farm = runtime_base / "growers" / "test-grower" / "farms" / "test-farm"
    farm.mkdir(parents=True)
    (farm / "farm.json").write_text(
        json.dumps(
            {
                "grower_slug": "test-grower",
                "farm_slug": "test-farm",
                "state": "IA",
                "country": "US",
                "display_name": "Default Farm",
            }
        ),
        encoding="utf-8",
    )
    for field_slug in fields:
        field_dir = farm / "fields" / field_slug
        field_dir.mkdir(parents=True)
        (field_dir / "field.json").write_text(
            json.dumps(
                {
                    "grower_slug": "test-grower",
                    "farm_slug": "test-farm",
                    "field_slug": field_slug,
                    "field_id": field_slug.upper().replace("-", "_"),
                }
            ),
            encoding="utf-8",
        )
    config_data = {
        "config_version": "1.0",
        "project": "test-project",
        "phase": "test-phase",
        "scope": {
            "grower_slug": "test-grower",
            "farm_slug": "test-farm",
            "farm_display_name": "Test Farm",
            "years": years,
            "expected_field_count": len(fields),
            "expected_field_ids": fields,
            "expected_field_year_count": len(fields) * len(years),
            "authoritative_crop_table": "derived/tables/test_cdl_full_composition.csv",
            "ssurgo_horizons_table": "derived/tables/ssurgo_horizons.csv",
            "ssurgo_summary_table": "derived/tables/ssurgo_summary.csv",
            "soilgrids_stats_table": "shared/soilgrids/tables/stats.parquet",
            "farm_weather_table": "derived/tables/weather.csv",
            "output_subdir": "derived/integrated",
            "baseline_manifest": "baselines/manifest.csv",
            "phase2_baseline_summary": "baselines/summary.json",
        },
        "definitions": {"growing_season_label": "Apr 1-Sep 30"},
        "limitations": ["test limitation"],
    }
    config_path = tmp / "config.json"
    config_path.write_text(json.dumps(config_data), encoding="utf-8")
    return runtime_root, config_path


class ConfigAndDiscoveryTests(unittest.TestCase):
    def test_natural_sort_orders_r2_before_r10(self):
        values = ["ia-r10", "ia-r2", "ia-r1", "ia-r9"]
        self.assertEqual(
            sorted(values, key=natural_sort_key),
            ["ia-r1", "ia-r2", "ia-r9", "ia-r10"],
        )

    def test_discover_fields_and_field_years_from_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_root, config_path = _make_runtime(
                Path(tmp), ["ia-r2", "ia-r1"], [2021, 2022]
            )
            config = load_config(config_path, runtime_root)
            fields = discover_fields(config)
            self.assertEqual(fields, ["ia-r1", "ia-r2"])
            self.assertEqual(
                discover_field_years(config, fields),
                [("ia-r1", 2021), ("ia-r1", 2022), ("ia-r2", 2021), ("ia-r2", 2022)],
            )

    def test_config_rejects_path_escape_and_wrong_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_root, config_path = _make_runtime(Path(tmp), ["ia-r1"], [2021])
            data = json.loads(config_path.read_text(encoding="utf-8"))
            data["scope"]["authoritative_crop_table"] = "../escape.csv"
            config_path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(InputValidationError):
                load_config(config_path, runtime_root)

            data["scope"]["authoritative_crop_table"] = "derived/tables/crop.csv"
            data["scope"]["expected_field_year_count"] = 99
            config_path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(InputValidationError):
                load_config(config_path, runtime_root)

    def test_discover_fields_rejects_extra_field_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_root, config_path = _make_runtime(Path(tmp), ["ia-r1"], [2021])
            extra = (
                runtime_root
                / "data-pipeline"
                / "growers"
                / "test-grower"
                / "farms"
                / "test-farm"
                / "fields"
                / "ia-r2"
            )
            extra.mkdir(parents=True)
            config = load_config(config_path, runtime_root)
            with self.assertRaises(InputValidationError):
                discover_fields(config)


class CropResolutionTests(unittest.TestCase):
    def _write_crop_tables(self, config, rows: list[dict]) -> None:
        frame = pd.DataFrame(rows)
        frame.to_csv(config.authoritative_crop_table, index=False)
        for year in config.years:
            yearly = frame[frame["year"] == year].copy()
            path = config.authoritative_crop_table.parent / (
                f"{config.farm_slug.replace('-', '_').removesuffix('_farm')}_{year}_cdl.csv"
            )
            yearly.to_csv(path, index=False)

    def test_authoritative_composition_selects_dominant_and_marks_unclassified(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_root, config_path = _make_runtime(
                Path(tmp), ["ia-r1", "ia-r2"], [2021, 2022]
            )
            config = load_config(config_path, runtime_root)
            config.authoritative_crop_table.parent.mkdir(parents=True, exist_ok=True)
            rows = [
                {"field_id": "ia-r1", "year": 2021, "crop_code": 1, "crop_name": "Corn", "pixel_count": 900, "pct": 90.0, "crop_source": "cdl"},
                {"field_id": "ia-r1", "year": 2021, "crop_code": 5, "crop_name": "Soybeans", "pixel_count": 90, "pct": 9.0, "crop_source": "cdl"},
                {"field_id": "ia-r2", "year": 2021, "crop_code": 5, "crop_name": "Soybeans", "pixel_count": 1000, "pct": 100.0, "crop_source": "cdl"},
                {"field_id": "ia-r1", "year": 2022, "crop_code": 5, "crop_name": "Soybeans", "pixel_count": 850, "pct": 85.0, "crop_source": "cdl"},
                {"field_id": "ia-r2", "year": 2022, "crop_code": 1, "crop_name": "Corn", "pixel_count": 1000, "pct": 100.0, "crop_source": "cdl"},
            ]
            self._write_crop_tables(config, rows)
            result = load_crop_composition(config, ["ia-r1", "ia-r2"])
            dominant = result["dominant"].set_index(["field_slug", "year"])
            self.assertEqual(len(dominant), 4)
            self.assertEqual(dominant.loc[("ia-r1", 2021), "crop_name"], "Corn")
            self.assertAlmostEqual(dominant.loc[("ia-r1", 2021), "crop_dominant_pct"], 90.0)
            self.assertAlmostEqual(dominant.loc[("ia-r1", 2021), "crop_unclassified_pct"], 1.0)
            self.assertAlmostEqual(dominant.loc[("ia-r1", 2021), "crop_composition_pct_sum"], 99.0)
            self.assertTrue(dominant.loc[("ia-r1", 2021), "crop_dominant_majority"])
            self.assertTrue(dominant.loc[("ia-r1", 2021), "crop_purity_ge_80pct"])
            self.assertFalse(dominant.loc[("ia-r1", 2021), "crop_unknown_flag"])
            self.assertEqual(
                dominant.loc[("ia-r1", 2021), "crop_classes"],
                "Corn:90.00;Soybeans:9.00",
            )

    def test_unknown_crop_label_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_root, config_path = _make_runtime(Path(tmp), ["ia-r1"], [2021])
            config = load_config(config_path, runtime_root)
            config.authoritative_crop_table.parent.mkdir(parents=True, exist_ok=True)
            rows = [
                {"field_id": "ia-r1", "year": 2021, "crop_code": 0, "crop_name": "Unknown", "pixel_count": 1000, "pct": 100.0, "crop_source": "cdl"},
            ]
            self._write_crop_tables(config, rows)
            with self.assertRaises(InputValidationError):
                load_crop_composition(config, ["ia-r1"])

    def test_yearly_table_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_root, config_path = _make_runtime(Path(tmp), ["ia-r1"], [2021])
            config = load_config(config_path, runtime_root)
            config.authoritative_crop_table.parent.mkdir(parents=True, exist_ok=True)
            rows = [
                {"field_id": "ia-r1", "year": 2021, "crop_code": 1, "crop_name": "Corn", "pixel_count": 1000, "pct": 100.0, "crop_source": "cdl"},
            ]
            self._write_crop_tables(config, rows)
            yearly_path = config.authoritative_crop_table.parent / "test_2021_cdl.csv"
            yearly = pd.read_csv(yearly_path)
            yearly.loc[0, "pct"] = 99.0
            yearly.to_csv(yearly_path, index=False)
            with self.assertRaises(InputValidationError):
                load_crop_composition(config, ["ia-r1"])


class FieldYearJoinTests(unittest.TestCase):
    def _sensor_summary(self, *, missing_months=None, low_quality=0, no_valid=0):
        return {
            "year_status": "complete",
            "coverage_status": "complete",
            "scene_count": 2,
            "in_season_scene_count": 1,
            "in_season_eligible_scene_count": 1,
            "in_season_low_quality_scene_count": low_quality,
            "in_season_no_valid_scene_count": no_valid,
            "coverage_months": [4, 7],
            "missing_months": missing_months or [],
            "in_season_missing_months": missing_months or [],
            "in_season_coverage_gap": bool(missing_months),
            "min_valid_fraction_threshold": 0.8,
            "min_valid_fraction_eligible": 0.9,
            "min_valid_fraction_all_in_season": 0.9,
            "peak_ndvi": 0.7,
            "peak_date": "2021-07-01",
            "increase_events": 0,
            "decline_events": 0,
            "stable_events": 0,
            "baseline_observations": 1,
            "largest_increase": None,
            "largest_decline": None,
            "scene_dates": ["2021-07-01"],
        }

    def test_legacy_unknown_crop_resolved_without_duplicating_field_years(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_root, config_path = _make_runtime(Path(tmp), ["ia-r1"], [2021, 2022])
            config = load_config(config_path, runtime_root)
            crop_dominant = pd.DataFrame(
                [
                    {
                        "field_slug": "ia-r1",
                        "year": 2021,
                        "crop_code": 1,
                        "crop_name": "Corn",
                        "crop_dominant_pct": 95.0,
                        "crop_dominant_pixel_count": 950,
                        "crop_source": "cdl",
                        "crop_composition_pct_sum": 100.0,
                        "crop_component_count": 1,
                        "crop_classes": "Corn:100.00",
                        "crop_unclassified_pct": 0.0,
                        "crop_unknown_flag": False,
                        "crop_dominant_majority": True,
                        "crop_purity_ge_80pct": True,
                    },
                    {
                        "field_slug": "ia-r1",
                        "year": 2022,
                        "crop_code": 5,
                        "crop_name": "Soybeans",
                        "crop_dominant_pct": 96.0,
                        "crop_dominant_pixel_count": 960,
                        "crop_source": "cdl",
                        "crop_composition_pct_sum": 100.0,
                        "crop_component_count": 1,
                        "crop_classes": "Soybeans:100.00",
                        "crop_unclassified_pct": 0.0,
                        "crop_unknown_flag": False,
                        "crop_dominant_majority": True,
                        "crop_purity_ge_80pct": True,
                    },
                ]
            )
            legacy_joins = pd.DataFrame(
                [
                    {
                        "field_slug": "ia-r1",
                        "year": 2021,
                        "legacy_ndvi_join_crop_name": "Corn",
                        "legacy_ndvi_composite_scene_count": 4,
                        "legacy_ndvi_composite_tif": "composite_2021.tif",
                        "legacy_ndvi_composite_exists": True,
                        "legacy_ndvi_join_path": "join.csv",
                    },
                    {
                        "field_slug": "ia-r1",
                        "year": 2022,
                        "legacy_ndvi_join_crop_name": "Unknown",
                        "legacy_ndvi_composite_scene_count": 4,
                        "legacy_ndvi_composite_tif": "composite_2022.tif",
                        "legacy_ndvi_composite_exists": True,
                        "legacy_ndvi_join_path": "join.csv",
                    },
                ]
            )
            weather_summaries = {
                ("ia-r1", 2021): {
                    "weather_complete_calendar_year": True,
                    "weather_missing_days": 0,
                    "weather_rows_full_year": 365,
                    "weather_source": "nasa_power",
                },
                ("ia-r1", 2022): {
                    "weather_complete_calendar_year": True,
                    "weather_missing_days": 0,
                    "weather_rows_full_year": 365,
                    "weather_source": "nasa_power",
                },
            }
            ndvi_summaries = {}
            for year in [2021, 2022]:
                ndvi_summaries[f"ia-r1:{year}:sentinel"] = self._sensor_summary()
                ndvi_summaries[f"ia-r1:{year}:landsat"] = self._sensor_summary(
                    missing_months=[7] if year == 2022 else None,
                    low_quality=1 if year == 2022 else 0,
                )
            frame = build_field_year_master(
                config,
                ["ia-r1"],
                crop_dominant,
                legacy_joins,
                weather_summaries,
                {"summaries": ndvi_summaries},
            )
            self.assertEqual(len(frame), 2)
            self.assertFalse(frame.duplicated(subset=["field_slug", "year"]).any())
            row_2022 = frame[frame["year"] == 2022].iloc[0]
            self.assertEqual(row_2022["crop_name"], "Soybeans")
            self.assertEqual(row_2022["legacy_ndvi_join_crop_name"], "Unknown")
            self.assertTrue(bool(row_2022["legacy_crop_unknown_resolved"]))
            self.assertTrue(bool(row_2022["crop_label_changed_from_legacy"]))
            self.assertFalse(bool(row_2022["crop_unknown_flag"]))
            self.assertTrue(bool(row_2022["has_explicit_gap"]))
            self.assertIn("landsat_missing_in_season_months:7", str(row_2022["explicit_gap_notes"]))
            self.assertIn("landsat_low_quality_in_season_scenes:1", str(row_2022["explicit_gap_notes"]))
            self.assertTrue(bool(row_2022["ndvi_composite_scene_count_matches_sensors"]))
            self.assertFalse(bool(row_2022["annual_soil_values_included"]))
            self.assertTrue(bool(row_2022["soil_is_static"]))


class AnalyticalDefinitionTests(unittest.TestCase):
    def test_gdd_formula_base_cap_and_zero_floor(self):
        values = gdd_daily_values(
            np.array([20.0, 40.0, 10.0]),
            np.array([10.0, 30.0, 0.0]),
        )
        self.assertEqual(values.tolist(), [5.0, 20.0, 0.0])

    def test_ndvi_quality_flags_and_missing_scenes(self):
        self.assertEqual(classify_ndvi_quality(0, 100), "no_valid_pixels")
        self.assertEqual(classify_ndvi_quality(79, 100), "low_valid_fraction")
        self.assertEqual(classify_ndvi_quality(80, 100), "ok")
        self.assertEqual(classify_ndvi_quality(100, 100), "ok")

    def test_ndvi_change_type_threshold_boundaries(self):
        self.assertEqual(expected_change_type(None), "baseline")
        self.assertEqual(expected_change_type(0.05), "increase")
        self.assertEqual(expected_change_type(0.049), "stable")
        self.assertEqual(expected_change_type(-0.05), "decline")
        self.assertEqual(expected_change_type(-0.049), "stable")


class PreservationAndDeterminismTests(unittest.TestCase):
    def test_compare_runtime_to_baseline_detects_preserved_changed_and_unexpected(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_base = Path(tmp) / "data-pipeline"
            file_path = runtime_base / "growers" / "g" / "farms" / "f" / "keep.txt"
            file_path.parent.mkdir(parents=True)
            file_path.write_text("original", encoding="utf-8")
            baseline_path = Path(tmp) / "baseline.csv"
            stat = file_path.stat()
            pd.DataFrame(
                [
                    {
                        "relative_path": file_path.relative_to(runtime_base).as_posix(),
                        "bytes": stat.st_size,
                        "sha256": sha256_file(file_path),
                        "mtime_ns": stat.st_mtime_ns,
                    }
                ]
            ).to_csv(baseline_path, index=False)
            new_expected = (
                runtime_base
                / "growers"
                / "g"
                / "farms"
                / "f"
                / "derived"
                / "integrated"
                / "new.csv"
            )
            new_expected.parent.mkdir(parents=True)
            new_expected.write_text("new", encoding="utf-8")
            result = compare_runtime_to_baseline(
                runtime_base,
                baseline_path,
                expected_new_prefixes=["growers/g/farms/f/derived/integrated"],
            )
            self.assertTrue(result["preserved"])
            self.assertEqual(result["baseline_files_changed"], 0)
            self.assertEqual(result["expected_new_files"], 1)

            file_path.write_text("changed", encoding="utf-8")
            result = compare_runtime_to_baseline(
                runtime_base,
                baseline_path,
                expected_new_prefixes=["growers/g/farms/f/derived/integrated"],
            )
            self.assertFalse(result["preserved"])
            self.assertEqual(result["baseline_files_changed"], 1)

            unexpected = runtime_base / "growers" / "g" / "unexpected.txt"
            unexpected.write_text("oops", encoding="utf-8")
            result = compare_runtime_to_baseline(
                runtime_base,
                baseline_path,
                expected_new_prefixes=["growers/g/farms/f/derived/integrated"],
            )
            self.assertIn("growers/g/unexpected.txt", result["unexpected_new_files"])

    def test_csv_and_json_serialization_are_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            frame = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
            first = Path(tmp) / "first.csv"
            second = Path(tmp) / "second.csv"
            write_csv(frame, first)
            write_csv(frame, second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            first_json = Path(tmp) / "first.json"
            second_json = Path(tmp) / "second.json"
            payload = {"b": 2, "a": 1, "missing": float("nan")}
            write_json(first_json, payload)
            write_json(second_json, payload)
            self.assertEqual(first_json.read_bytes(), second_json.read_bytes())
            self.assertIsNone(json.loads(first_json.read_text(encoding="utf-8"))["missing"])


if __name__ == "__main__":
    unittest.main()
