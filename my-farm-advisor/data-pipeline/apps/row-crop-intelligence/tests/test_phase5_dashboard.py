"""Focused Phase 5 tests for Data Quality coverage, provenance, and navigation."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from src.config import DEFAULT_DATA_ROOT, EXPECTED_FIELDS
from src.data import clear_caches
from src.data_quality import (
    DATASET_KEYS,
    STATUS_AVAILABLE,
    STATUS_PARTIAL,
    STATUS_UNAVAILABLE,
    build_data_quality_report,
)
from src.ui import DASHBOARD_VIEWS
from tests.fixture_builder import build_phase5_fixture_runtime

APP_DIR = Path(__file__).resolve().parents[1]

EXPECTED_MATRIX = {
    "ia-r1": {
        "boundaries": "available",
        "weather": "available",
        "cdl_composition": "available",
        "crop_rotation": "available",
        "soil": "available",
        "terrain": "partial",
        "ndvi_composites": "partial",
        "discrete_observations": "unavailable",
    },
    "ia-r2": {
        "boundaries": "available",
        "weather": "available",
        "cdl_composition": "available",
        "crop_rotation": "available",
        "soil": "available",
        "terrain": "partial",
        "ndvi_composites": "partial",
        "discrete_observations": "unavailable",
    },
    "ia-r3": {
        "boundaries": "available",
        "weather": "available",
        "cdl_composition": "available",
        "crop_rotation": "available",
        "soil": "available",
        "terrain": "partial",
        "ndvi_composites": "available",
        "discrete_observations": "partial",
    },
}
for _field in EXPECTED_FIELDS[3:]:
    EXPECTED_MATRIX[_field] = {
        "boundaries": "available",
        "weather": "available",
        "cdl_composition": "available",
        "crop_rotation": "available",
        "soil": "unavailable",
        "terrain": "unavailable",
        "ndvi_composites": "unavailable",
        "discrete_observations": "unavailable",
    }


def _all_text(at: AppTest) -> str:
    parts: list[str] = []
    for collection in (
        at.title,
        at.subheader,
        at.markdown,
        at.caption,
        at.warning,
        at.info,
        at.metric,
    ):
        for item in collection:
            value = getattr(item, "value", None)
            if value is not None:
                parts.append(str(value))
    for metric in at.metric:
        parts.append(metric.label)
        parts.append(str(metric.value))
    for frame in at.dataframe:
        parts.append(frame.value.to_string())
    return "\n".join(parts)


def _dataframe_with_column(at: AppTest, column: str) -> pd.DataFrame:
    for item in at.dataframe:
        if column in item.value.columns:
            return item.value
    raise AssertionError(f"dataframe with column {column!r} not found")


class Phase5DataQualityAnalyticsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase5_fixture_runtime(self.base)
        clear_caches()
        self.report = build_data_quality_report(self.runtime_root)

    def tearDown(self) -> None:
        clear_caches()
        self.temp_dir.cleanup()

    def _farm_root(self) -> Path:
        return (
            self.runtime_root
            / "growers"
            / "ia-grower"
            / "farms"
            / "iowa-demo-farm"
        )

    def test_coverage_matrix_and_status_definitions(self) -> None:
        matrix = self.report.matrix.set_index("field_id")
        self.assertEqual(matrix.index.tolist(), list(EXPECTED_FIELDS))
        self.assertEqual(list(self.report.matrix.columns), ["field_id", *DATASET_KEYS])
        for field_id, expected in EXPECTED_MATRIX.items():
            self.assertEqual(
                {key: matrix.loc[field_id, key] for key in DATASET_KEYS},
                expected,
                msg=field_id,
            )
        self.assertEqual(len(self.report.evidence), 10 * len(DATASET_KEYS))

    def test_availability_counts_and_percentages_are_coverage_not_accuracy(self) -> None:
        availability = self.report.availability.set_index("dataset_key")
        expected = {
            "boundaries": (10, 0, 0, 100.0, 0.0, 0.0),
            "weather": (10, 0, 0, 100.0, 0.0, 0.0),
            "cdl_composition": (10, 0, 0, 100.0, 0.0, 0.0),
            "crop_rotation": (10, 0, 0, 100.0, 0.0, 0.0),
            "soil": (3, 0, 7, 30.0, 0.0, 70.0),
            "terrain": (0, 3, 7, 0.0, 30.0, 70.0),
            "ndvi_composites": (1, 2, 7, 10.0, 20.0, 70.0),
            "discrete_observations": (0, 1, 9, 0.0, 10.0, 90.0),
        }
        for key, (
            available_count,
            partial_count,
            unavailable_count,
            available_pct,
            partial_pct,
            unavailable_pct,
        ) in expected.items():
            row = availability.loc[key]
            self.assertEqual(int(row["total_fields"]), 10)
            self.assertEqual(int(row["available_count"]), available_count)
            self.assertEqual(int(row["partial_count"]), partial_count)
            self.assertEqual(int(row["unavailable_count"]), unavailable_count)
            self.assertAlmostEqual(float(row["available_pct"]), available_pct)
            self.assertAlmostEqual(float(row["partial_pct"]), partial_pct)
            self.assertAlmostEqual(float(row["unavailable_pct"]), unavailable_pct)

    def test_missing_soil_terrain_ndvi_states_do_not_imply_zeros_or_averages(self) -> None:
        matrix = self.report.matrix.set_index("field_id")
        for field_id in EXPECTED_FIELDS[3:]:
            self.assertEqual(matrix.loc[field_id, "soil"], STATUS_UNAVAILABLE)
            self.assertEqual(matrix.loc[field_id, "terrain"], STATUS_UNAVAILABLE)
            self.assertEqual(
                matrix.loc[field_id, "ndvi_composites"], STATUS_UNAVAILABLE
            )
        evidence = self.report.evidence
        soil_evidence = evidence.loc[
            evidence["field_id"].eq("ia-r4")
            & evidence["dataset_key"].eq("soil")
        ].iloc[0]
        self.assertIn("metadata/stub exists", soil_evidence["evidence"])
        self.assertIn("not usable as soil data", soil_evidence["evidence"])
        terrain_evidence = evidence.loc[
            evidence["field_id"].eq("ia-r4")
            & evidence["dataset_key"].eq("terrain")
        ].iloc[0]
        self.assertIn("No field-level DEM terrain summary", terrain_evidence["evidence"])

    def test_provenance_covers_required_sources_and_terrain_details(self) -> None:
        provenance = self.report.provenance.set_index("dataset")
        required = {
            "Field boundaries",
            "SSURGO soil",
            "NASA POWER weather",
            "CDL composition",
            "Sentinel-2 NDVI",
            "Terrain DEM",
        }
        self.assertTrue(required.issubset(set(provenance.index)))
        self.assertIn("SSURGO", provenance.loc["SSURGO soil", "source"])
        self.assertIn(
            "Soil Data Access",
            provenance.loc["SSURGO soil", "attribution_and_license"],
        )
        self.assertIn("NASA POWER", provenance.loc["NASA POWER weather", "source"])
        self.assertIn(
            "modeled",
            provenance.loc["NASA POWER weather", "scope_and_use"],
        )
        self.assertIn("Cropland Data Layer", provenance.loc["CDL composition", "source"])
        self.assertIn(
            "Sentinel-2",
            provenance.loc["Sentinel-2 NDVI", "source"],
        )
        terrain = provenance.loc["Terrain DEM"]
        self.assertIn("USGS", terrain["source"])
        self.assertIn("3DEP", terrain["source"])
        self.assertIn("Public domain", terrain["attribution_and_license"])
        self.assertIn("1 m", terrain["scope_and_use"])
        self.assertIn("conditioning_backend_unavailable", terrain["runtime_evidence"])
        self.assertIn("advisory_hydrology_proxy", terrain["runtime_evidence"])

    def test_known_limitations_and_executive_summary(self) -> None:
        limitations = "\n".join(self.report.limitations)
        self.assertIn("Sparse NDVI", limitations)
        self.assertIn("7 used_in_panel", limitations)
        self.assertIn("55-day gap", limitations)
        self.assertIn("2021-04-01", limitations)
        self.assertIn("2021-05-26", limitations)
        self.assertIn("Modeled weather", limitations)
        self.assertIn("NASA POWER", limitations)
        self.assertIn("0.5° × 0.625°", limitations)
        self.assertIn("Missing soil/terrain", limitations)
        self.assertIn("ia-r4–ia-r10", limitations)
        self.assertIn("Terrain screening warnings", limitations)
        self.assertIn("conditioning_backend_unavailable", limitations)
        self.assertIn("advisory_hydrology_proxy", limitations)
        self.assertIn("Unsupported crop-year composition", limitations)
        self.assertIn("2024–2025 composition is unsupported", limitations)

        summary = "\n".join(self.report.executive_summary)
        self.assertIn("Coverage, not accuracy", summary)
        self.assertIn("Screening considerations", summary)
        self.assertIn("no yield, economic, or causal claims", summary)
        self.assertNotIn("increase yield", summary.lower())
        self.assertNotIn("caused", summary.lower())

    def test_ia_r3_ndvi_acquisition_counts_and_largest_gaps(self) -> None:
        table = self.report.ndvi_acquisitions.set_index("year")
        self.assertEqual(table.index.tolist(), [2021, 2022, 2023, 2024, 2025])
        expected_gaps = {
            2021: (55, "2021-04-01", "2021-05-26"),
            2022: (45, "2022-09-08", "2022-10-23"),
            2023: (47, "2023-05-04", "2023-06-20"),
            2024: (33, "2024-04-15", "2024-05-18"),
            2025: (43, "2025-07-14", "2025-08-26"),
        }
        for year, (gap, start, end) in expected_gaps.items():
            row = table.loc[year]
            self.assertEqual(int(row["acquisitions"]), 7)
            self.assertEqual(int(row["used_in_panel"]), 7)
            self.assertEqual(int(row["max_gap_days"]), gap)
            self.assertEqual(row["gap_start"], start)
            self.assertEqual(row["gap_end"], end)


class Phase5DataQualityEdgeTests(unittest.TestCase):
    def _build_fixture(self) -> tuple[tempfile.TemporaryDirectory, Path]:
        temp_dir = tempfile.TemporaryDirectory()
        base = Path(temp_dir.name)
        runtime = build_phase5_fixture_runtime(base)
        clear_caches()
        return temp_dir, runtime

    def test_missing_sentinel_manifest_marks_ia_r3_ndvi_composites_partial(self) -> None:
        temp_dir, runtime = self._build_fixture()
        try:
            farm = runtime / "growers" / "ia-grower" / "farms" / "iowa-demo-farm"
            (
                farm
                / "fields"
                / "ia-r3"
                / "satellite"
                / "sentinel"
                / "manifest.json"
            ).unlink()
            clear_caches()
            report = build_data_quality_report(runtime)
            matrix = report.matrix.set_index("field_id")
            self.assertEqual(
                matrix.loc["ia-r3", "ndvi_composites"], STATUS_PARTIAL
            )
            evidence = report.evidence.loc[
                report.evidence["field_id"].eq("ia-r3")
                & report.evidence["dataset_key"].eq("ndvi_composites")
            ].iloc[0]
            self.assertIn("manifest is unavailable", evidence["evidence"])
            summary = "\n".join(report.executive_summary)
            self.assertIn(
                "partial Sentinel-2 coverage for ia-r1, ia-r2, ia-r3",
                summary,
            )
        finally:
            clear_caches()
            temp_dir.cleanup()

    def test_missing_weather_year_marks_weather_partial(self) -> None:
        temp_dir, runtime = self._build_fixture()
        try:
            weather_path = (
                runtime
                / "growers"
                / "ia-grower"
                / "farms"
                / "iowa-demo-farm"
                / "derived"
                / "tables"
                / "iowa_weather_2021_2025.csv"
            )
            weather = pd.read_csv(weather_path)
            weather = weather.loc[
                ~(
                    weather["field_id"].eq("ia-r4")
                    & pd.to_datetime(weather["date"]).dt.year.eq(2025)
                )
            ]
            weather.to_csv(weather_path, index=False)
            clear_caches()
            report = build_data_quality_report(runtime)
            matrix = report.matrix.set_index("field_id")
            self.assertEqual(matrix.loc["ia-r4", "weather"], STATUS_PARTIAL)
            self.assertEqual(matrix.loc["ia-r3", "weather"], STATUS_AVAILABLE)
            availability = report.availability.set_index("dataset_key")
            self.assertEqual(int(availability.loc["weather", "available_count"]), 9)
            self.assertEqual(int(availability.loc["weather", "partial_count"]), 1)
        finally:
            clear_caches()
            temp_dir.cleanup()

    def test_missing_soil_component_marks_soil_partial_then_missing_row_unavailable(self) -> None:
        temp_dir, runtime = self._build_fixture()
        try:
            soil_path = (
                runtime
                / "growers"
                / "ia-grower"
                / "farms"
                / "iowa-demo-farm"
                / "derived"
                / "tables"
                / "iowa_ssurgo_summary.csv"
            )
            soil = pd.read_csv(soil_path)
            soil.loc[soil["field_id"].eq("ia-r1"), "avg_ph"] = pd.NA
            soil.to_csv(soil_path, index=False)
            clear_caches()
            report = build_data_quality_report(runtime)
            matrix = report.matrix.set_index("field_id")
            self.assertEqual(matrix.loc["ia-r1", "soil"], STATUS_PARTIAL)
            evidence = report.evidence.loc[
                report.evidence["field_id"].eq("ia-r1")
                & report.evidence["dataset_key"].eq("soil")
            ].iloc[0]
            self.assertIn("missing component", evidence["evidence"])
            self.assertIn("avg_ph", evidence["evidence"])

            soil = soil.loc[~soil["field_id"].eq("ia-r2")]
            soil.to_csv(soil_path, index=False)
            clear_caches()
            report = build_data_quality_report(runtime)
            matrix = report.matrix.set_index("field_id")
            self.assertEqual(matrix.loc["ia-r2", "soil"], STATUS_UNAVAILABLE)
        finally:
            clear_caches()
            temp_dir.cleanup()


class Phase5AppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase5_fixture_runtime(self.base)
        clear_caches()
        self.env_patcher = patch.dict(
            os.environ, {"DATA_PIPELINE_DATA_ROOT": str(self.base)}
        )
        self.env_patcher.start()
        self.at = AppTest.from_file(
            str(APP_DIR / "app.py"), default_timeout=90
        ).run()

    def tearDown(self) -> None:
        self.env_patcher.stop()
        clear_caches()
        self.temp_dir.cleanup()

    def test_seven_views_accessible_with_lazy_rendering_and_data_quality(self) -> None:
        self.assertEqual(len(self.at.exception), 0)
        self.assertEqual(len(self.at.error), 0)
        self.assertEqual(self.at.radio[0].options, list(DASHBOARD_VIEWS))
        self.assertEqual(
            self.at.radio[0].options,
            [
                "Overview",
                "Field Map",
                "Season Story",
                "Weather",
                "Soil & Sustainability",
                "Rotation & Crops",
                "Data Quality",
            ],
        )
        self.assertEqual(self.at.radio[0].value, "Overview")
        self.assertEqual([s.value for s in self.at.subheader], ["Farm overview"])
        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual(
            (selection.farm_name, selection.field_id, selection.year),
            ("Iowa Demo Farm", "ia-r3", 2023),
        )

        expected_views = {
            "Overview": ("Farm overview", 0, 2, 0),
            "Field Map": ("Interactive field map", 0, 0, 1),
            "Season Story": ("Season story", 1, 0, 0),
            "Weather": ("Weather", 5, 0, 0),
            "Soil & Sustainability": ("Soil & Sustainability", 1, 0, 0),
            "Rotation & Crops": ("Rotation & Crops", 2, 0, 0),
            "Data Quality": ("Data Quality", 0, 0, 0),
        }
        for view, (subheader, plotly, vega, deck) in expected_views.items():
            self.at.radio[0].set_value(view).run()
            self.assertEqual(len(self.at.exception), 0, msg=view)
            self.assertEqual(len(self.at.error), 0, msg=view)
            self.assertEqual(
                [s.value for s in self.at.subheader], [subheader], msg=view
            )
            self.assertEqual(
                len(self.at.get("plotly_chart")), plotly, msg=view
            )
            self.assertEqual(
                len(self.at.get("vega_lite_chart")), vega, msg=view
            )
            self.assertEqual(
                len(self.at.get("deck_gl_json_chart")), deck, msg=view
            )
            selection = self.at.session_state["dashboard_selection"]
            self.assertEqual(
                (selection.field_id, selection.year), ("ia-r3", 2023), msg=view
            )

        # Data Quality reflects the verification artifacts.
        text = _all_text(self.at)
        self.assertIn("coverage, not accuracy", text.lower())
        self.assertIn("Available", text)
        self.assertIn("Partial", text)
        self.assertIn("Unavailable", text)
        self.assertIn("Verified executive summary", text)
        self.assertIn("Screening considerations", text)
        self.assertIn("no yield, economic, or causal claims", text)
        self.assertIn("Source provenance", text)
        self.assertIn("Known limitations", text)
        self.assertIn("55-day gap", text)
        self.assertIn("conditioning_backend_unavailable", text)
        self.assertIn("2024–2025 composition is unsupported", text)

        matrix_markup = next(
            item.value
            for item in self.at.markdown
            if 'class="quality-matrix-table"' in str(item.value)
        )
        self.assertEqual(matrix_markup.count("<tbody>"), 1)
        self.assertEqual(matrix_markup.count("<tr"), 11)
        for field_id in EXPECTED_FIELDS:
            self.assertIn(f">{field_id}<", matrix_markup)
        self.assertIn('quality-badge available', matrix_markup)
        self.assertIn('quality-badge partial', matrix_markup)
        self.assertIn('quality-badge unavailable', matrix_markup)
        self.assertIn('class="selected-row"', matrix_markup)
        self.assertIn(
            "selected-row\"><td><strong>ia-r3</strong>", matrix_markup
        )

        availability = _dataframe_with_column(self.at, "Available (fields)")
        by_dataset = availability.set_index("Dataset")
        self.assertEqual(by_dataset.loc["Boundaries", "Available (fields)"], 10)
        self.assertEqual(by_dataset.loc["Soil", "Available (fields)"], 3)
        self.assertEqual(by_dataset.loc["Soil", "Unavailable %"], "70.0%")
        self.assertEqual(by_dataset.loc["Terrain", "Partial (fields)"], 3)
        self.assertEqual(
            by_dataset.loc["NDVI composites", "Available (fields)"], 1
        )
        self.assertEqual(
            by_dataset.loc["Discrete observations", "Partial %"], "10.0%"
        )

        ndvi_table = _dataframe_with_column(self.at, "Largest gap (days)")
        by_year = ndvi_table.set_index("Year")
        self.assertEqual(int(by_year.loc[2021, "Largest gap (days)"]), 55)
        self.assertEqual(
            by_year.loc[2021, "Gap window"], "2021-04-01 to 2021-05-26"
        )
        self.assertEqual(int(by_year.loc[2023, "Largest gap (days)"]), 47)
        self.assertEqual(int(by_year.loc[2025, "Excluded by QC"]), 0)

        provenance = _dataframe_with_column(self.at, "Scope and use")
        provenance_datasets = set(provenance["Dataset"])
        self.assertTrue(
            {
                "SSURGO soil",
                "NASA POWER weather",
                "CDL composition",
                "Sentinel-2 NDVI",
                "Terrain DEM",
            }.issubset(provenance_datasets)
        )

        # No user-facing NaN or None literals in Data Quality output.
        for collection in (self.at.markdown, self.at.caption, self.at.metric):
            for item in collection:
                value = str(getattr(item, "value", ""))
                self.assertNotIn("NaN", value)
                self.assertNotIn("None", value)

    def test_shared_sidebar_selection_persists_across_all_views(self) -> None:
        field_select = next(
            item for item in self.at.sidebar.selectbox if item.label == "Field"
        )
        year_select = next(
            item
            for item in self.at.sidebar.selectbox
            if item.label == "Growing-season year"
        )
        field_select.set_value("ia-r4").run()
        year_select.set_value(2025).run()
        self.assertEqual(len(self.at.exception), 0)

        for view in DASHBOARD_VIEWS:
            self.at.radio[0].set_value(view).run()
            self.assertEqual(len(self.at.exception), 0, msg=view)
            selection = self.at.session_state["dashboard_selection"]
            self.assertEqual(
                (selection.farm_name, selection.field_id, selection.year),
                ("Iowa Demo Farm", "ia-r4", 2025),
                msg=view,
            )

        # Data Quality highlights the shared selection without changing it.
        matrix_markup = next(
            item.value
            for item in self.at.markdown
            if 'class="quality-matrix-table"' in str(item.value)
        )
        self.assertIn(
            "selected-row\"><td><strong>ia-r4</strong>", matrix_markup
        )
        availability = _dataframe_with_column(self.at, "Available (fields)")
        self.assertEqual(len(availability), 8)
        self.assertEqual(self.at.radio[0].value, "Data Quality")

        # Change sidebar while on Data Quality: selection still drives the view.
        field_select = next(
            item for item in self.at.sidebar.selectbox if item.label == "Field"
        )
        field_select.set_value("ia-r3").run()
        self.assertEqual(len(self.at.exception), 0)
        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual((selection.field_id, selection.year), ("ia-r3", 2025))
        self.assertEqual(self.at.radio[0].value, "Data Quality")
        matrix_markup = next(
            item.value
            for item in self.at.markdown
            if 'class="quality-matrix-table"' in str(item.value)
        )
        self.assertIn(
            "selected-row\"><td><strong>ia-r3</strong>", matrix_markup
        )


class Phase5RuntimeTests(unittest.TestCase):
    @unittest.skipUnless(
        (DEFAULT_DATA_ROOT / "data-pipeline").is_dir(),
        "default runtime data root is not available",
    )
    def test_real_runtime_data_quality_and_all_views(self) -> None:
        clear_caches()
        runtime_root = DEFAULT_DATA_ROOT / "data-pipeline"
        report = build_data_quality_report(runtime_root)
        matrix = report.matrix.set_index("field_id")
        for field_id, expected in EXPECTED_MATRIX.items():
            self.assertEqual(
                {key: matrix.loc[field_id, key] for key in DATASET_KEYS},
                expected,
                msg=field_id,
            )
        table = report.ndvi_acquisitions.set_index("year")
        self.assertEqual(table["acquisitions"].tolist(), [9, 9, 9, 9, 9])
        self.assertEqual(table["used_in_panel"].tolist(), [7, 7, 7, 7, 7])
        self.assertEqual(table["max_gap_days"].tolist(), [55, 45, 47, 33, 43])
        self.assertEqual(int(table.loc[2025, "excluded_qc"]), 1)
        self.assertEqual(int(table.loc[2025, "other_not_used"]), 1)
        self.assertEqual(int(table.loc[2021, "other_not_used"]), 2)

        with patch.dict(
            os.environ,
            {"DATA_PIPELINE_DATA_ROOT": str(DEFAULT_DATA_ROOT)},
        ):
            clear_caches()
            at = AppTest.from_file(
                str(APP_DIR / "app.py"), default_timeout=120
            ).run()
            self.assertEqual(len(at.exception), 0)
            self.assertEqual(len(at.error), 0)
            self.assertEqual(at.radio[0].value, "Overview")
            for view in DASHBOARD_VIEWS:
                at.radio[0].set_value(view).run()
                self.assertEqual(len(at.exception), 0, msg=view)
                self.assertEqual(len(at.error), 0, msg=view)
            self.assertEqual([s.value for s in at.subheader], ["Data Quality"])
            text = _all_text(at)
            self.assertIn("Coverage, not accuracy", text)
            self.assertIn("ia-r4–ia-r10", text)
            self.assertIn("55-day gap", text)
            availability = _dataframe_with_column(at, "Available (fields)")
            self.assertEqual(len(availability), 8)
        clear_caches()


if __name__ == "__main__":
    unittest.main()
