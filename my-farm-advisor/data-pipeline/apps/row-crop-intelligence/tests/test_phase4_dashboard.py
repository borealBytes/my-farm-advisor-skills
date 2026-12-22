"""Focused Phase 4 tests for Soil & Sustainability and Rotation & Crops."""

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
from src.data import (
    clear_caches,
    load_a3_crop_history,
    load_boundaries,
    load_cdl_history,
    load_crop_rotation,
    load_soil_summary,
)
from src.rotation import (
    CDL_COMPOSITION_YEARS,
    LABEL_ONLY_YEARS,
    build_crop_distribution,
    build_crop_history,
    build_farm_crop_mix,
    build_rotation_context,
    build_rotation_interpretation,
    rotation_heatmap_data,
)
from src.rotation_charts import (
    ROTATION_CODE_LABELS,
    build_crop_distribution_figure,
    build_rotation_heatmap_figure,
)
from src.soil import (
    AWS_REFERENCE_MAX_INCHES,
    DRAINAGE_CLASS_SCORES,
    EROSION_RISK_SCORES,
    OM_REFERENCE_MAX_PCT,
    SOIL_RESILIENCE_WEIGHTS,
    build_soil_comparison,
    build_soil_interpretation,
    build_soil_resilience,
    build_soil_summary_display_table,
    score_available_water_storage,
    score_drainage_class,
    score_erosion_screening,
    score_organic_matter,
    score_ph_proximity,
)
from src.soil_charts import build_soil_bubble_figure, component_score_frame
from tests.fixture_builder import build_phase4_fixture_runtime

APP_DIR = Path(__file__).resolve().parents[1]


def _plotly_specs(at: AppTest) -> list[dict]:
    return [json.loads(item.proto.spec) for item in at.get("plotly_chart")]


def _spec_by_title(specs: list[dict], needle: str) -> dict:
    for spec in specs:
        title = spec.get("layout", {}).get("title", {})
        text = title.get("text", "") if isinstance(title, dict) else str(title)
        if needle in text:
            return spec
    raise AssertionError(f"chart spec not found: {needle}")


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
    return "\n".join(parts)


class Phase4SoilAnalyticsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase4_fixture_runtime(self.base)
        clear_caches()
        self.soil = load_soil_summary(self.runtime_root)
        self.boundaries = load_boundaries(self.runtime_root)
        self.resilience = build_soil_resilience(self.soil)

    def tearDown(self) -> None:
        clear_caches()
        self.temp_dir.cleanup()

    def test_soil_summary_values_and_coverage_match_runtime(self) -> None:
        self.assertEqual(self.soil["field_id"].tolist(), ["ia-r1", "ia-r2", "ia-r3"])
        lookup = self.soil.set_index("field_id")
        self.assertAlmostEqual(lookup.loc["ia-r1", "avg_om_pct"], 7.862821)
        self.assertAlmostEqual(lookup.loc["ia-r2", "avg_om_pct"], 9.425926)
        self.assertAlmostEqual(lookup.loc["ia-r3", "avg_om_pct"], 5.917213)
        self.assertAlmostEqual(lookup.loc["ia-r1", "avg_ph"], 6.989744)
        self.assertAlmostEqual(lookup.loc["ia-r2", "avg_ph"], 6.918519)
        self.assertAlmostEqual(lookup.loc["ia-r3", "avg_ph"], 6.865574)
        self.assertAlmostEqual(lookup.loc["ia-r1", "total_aws_inches"], 8.00)
        self.assertAlmostEqual(lookup.loc["ia-r2", "total_aws_inches"], 5.51)
        self.assertAlmostEqual(lookup.loc["ia-r3", "total_aws_inches"], 11.65)
        self.assertEqual(lookup["drainage_class"].unique().tolist(), ["Poorly drained"])
        self.assertEqual(lookup["erosion_risk"].unique().tolist(), ["moderate"])

        self.assertEqual(self.resilience["field_id"].tolist(), list(EXPECTED_FIELDS))
        self.assertEqual(len(self.resilience), 10)
        covered = self.resilience.loc[self.resilience["soil_available"]]
        self.assertEqual(covered["field_id"].tolist(), ["ia-r1", "ia-r2", "ia-r3"])
        self.assertTrue(covered["score_status"].eq("complete").all())
        self.assertTrue(covered["resilience_score"].notna().all())
        unavailable = self.resilience.loc[
            self.resilience["field_id"].isin([f"ia-r{i}" for i in range(4, 11)])
        ]
        self.assertFalse(unavailable["soil_available"].any())
        self.assertTrue(unavailable["score_status"].eq("unavailable").all())
        self.assertTrue(unavailable["resilience_score"].isna().all())
        self.assertTrue(unavailable["status_label"].str.startswith("Unavailable").all())

    def test_resilience_weights_bounds_and_normalization(self) -> None:
        self.assertAlmostEqual(sum(SOIL_RESILIENCE_WEIGHTS.values()), 1.0)
        self.assertEqual(
            SOIL_RESILIENCE_WEIGHTS,
            {
                "organic_matter": 0.30,
                "available_water_storage": 0.25,
                "ph_proximity": 0.15,
                "erosion_screening": 0.20,
                "drainage": 0.10,
            },
        )
        self.assertAlmostEqual(score_organic_matter(0.0), 0.0)
        self.assertAlmostEqual(score_organic_matter(OM_REFERENCE_MAX_PCT), 100.0)
        self.assertAlmostEqual(score_organic_matter(20.0), 100.0)
        self.assertAlmostEqual(score_organic_matter(-1.0), 0.0)
        self.assertIsNone(score_organic_matter(None))

        self.assertAlmostEqual(score_available_water_storage(0.0), 0.0)
        self.assertAlmostEqual(
            score_available_water_storage(AWS_REFERENCE_MAX_INCHES), 100.0
        )
        self.assertAlmostEqual(score_available_water_storage(24.0), 100.0)
        self.assertAlmostEqual(score_available_water_storage(-2.0), 0.0)

        for ph in (6.0, 6.5, 7.0):
            self.assertAlmostEqual(score_ph_proximity(ph), 100.0)
        self.assertAlmostEqual(score_ph_proximity(5.0), 50.0)
        self.assertAlmostEqual(score_ph_proximity(8.0), 50.0)
        self.assertAlmostEqual(score_ph_proximity(4.0), 0.0)
        self.assertAlmostEqual(score_ph_proximity(9.0), 0.0)

        for label, expected in EROSION_RISK_SCORES.items():
            self.assertAlmostEqual(score_erosion_screening(label), expected)
        self.assertIsNone(score_erosion_screening("unknown"))
        for label, expected in DRAINAGE_CLASS_SCORES.items():
            self.assertAlmostEqual(score_drainage_class(label.upper()), expected)
        self.assertIsNone(score_drainage_class(None))

        lookup = self.resilience.set_index("field_id")
        expected = {
            "ia-r1": 70.76,
            "ia-r2": 70.26,
            "ia-r3": 72.52,
        }
        for field_id, expected_score in expected.items():
            row = lookup.loc[field_id]
            manual = (
                row["om_score"] * 0.30
                + row["aws_score"] * 0.25
                + row["ph_score"] * 0.15
                + row["erosion_score"] * 0.20
                + row["drainage_score"] * 0.10
            )
            self.assertAlmostEqual(row["resilience_score"], expected_score, places=2)
            self.assertAlmostEqual(row["resilience_score"], manual, places=2)
            self.assertGreaterEqual(row["resilience_score"], 0.0)
            self.assertLessEqual(row["resilience_score"], 100.0)
            self.assertEqual(row["available_weight_pct"], 100.0)
            self.assertEqual(row["missing_components"], "")
            self.assertEqual(
                row["available_components"],
                "OM; AWS; pH; Erosion screening; Drainage",
            )

    def test_missing_components_produce_incomplete_not_full_score(self) -> None:
        modified = self.soil.copy()
        modified.loc[modified["field_id"].eq("ia-r1"), "avg_ph"] = pd.NA
        modified.loc[modified["field_id"].eq("ia-r2"), "drainage_class"] = "Unknown"
        modified.loc[modified["field_id"].eq("ia-r3"), "erosion_risk"] = pd.NA
        result = build_soil_resilience(modified).set_index("field_id")

        ia_r1 = result.loc["ia-r1"]
        self.assertEqual(ia_r1["score_status"], "incomplete")
        self.assertTrue(pd.isna(ia_r1["resilience_score"]))
        self.assertEqual(ia_r1["missing_components"], "pH")
        self.assertEqual(
            ia_r1["available_components"], "OM; AWS; Erosion screening; Drainage"
        )
        self.assertEqual(ia_r1["available_weight_pct"], 85.0)
        self.assertAlmostEqual(ia_r1["avg_om_pct"], 7.862821)
        self.assertTrue(pd.isna(ia_r1["ph_score"]))

        ia_r2 = result.loc["ia-r2"]
        self.assertEqual(ia_r2["score_status"], "incomplete")
        self.assertTrue(pd.isna(ia_r2["resilience_score"]))
        self.assertEqual(ia_r2["missing_components"], "Drainage")
        self.assertEqual(ia_r2["available_weight_pct"], 90.0)
        self.assertTrue(pd.isna(ia_r2["drainage_score"]))

        ia_r3 = result.loc["ia-r3"]
        self.assertEqual(ia_r3["score_status"], "incomplete")
        self.assertTrue(pd.isna(ia_r3["resilience_score"]))
        self.assertEqual(ia_r3["missing_components"], "Erosion screening")
        self.assertEqual(ia_r3["available_weight_pct"], 80.0)
        self.assertIn("Incomplete", ia_r3["status_label"])

        # No summary at all remains unavailable, not incomplete.
        empty = build_soil_resilience(pd.DataFrame()).set_index("field_id")
        self.assertTrue(empty["score_status"].eq("unavailable").all())
        self.assertTrue(empty["resilience_score"].isna().all())

        component_frame = component_score_frame(build_soil_resilience(modified))
        self.assertEqual(len(component_frame), 10)
        self.assertIn("Incomplete — missing pH", component_frame.iloc[0]["Status"])


    def test_soil_summary_display_precision_and_missing_markers(self) -> None:
        display = build_soil_summary_display_table(self.resilience)
        self.assertEqual(
            display.columns.tolist(),
            [
                "Field",
                "SSURGO summary",
                "OM (%)",
                "pH",
                "AWS (in)",
                "CEC",
                "Clay (%)",
                "Silt (%)",
                "Sand (%)",
                "Drainage class",
                "Erosion screening",
                "Resilience score (0–100)",
                "Score status",
            ],
        )
        by_field = display.set_index("Field")
        expected = {
            "ia-r1": ("7.9", "6.99", "8.00", "28.3", "26.0", "34.0", "70.8"),
            "ia-r2": ("9.4", "6.92", "5.51", "32.8", "29.4", "30.8", "70.3"),
            "ia-r3": ("5.9", "6.87", "11.65", "24.5", "23.7", "40.7", "72.5"),
        }
        for field_id, values in expected.items():
            row = by_field.loc[field_id]
            self.assertEqual(
                (
                    row["OM (%)"],
                    row["pH"],
                    row["AWS (in)"],
                    row["CEC"],
                    row["Sand (%)"],
                    row["Resilience score (0–100)"],
                ),
                (values[0], values[1], values[2], values[3], values[5], values[6]),
            )
            self.assertEqual(row["Drainage class"], "Poorly drained")
            self.assertEqual(row["Erosion screening"], "Moderate")
            self.assertEqual(row["Score status"], "Complete")

        unavailable = by_field.loc["ia-r4"]
        self.assertEqual(unavailable["SSURGO summary"], "Unavailable")
        for column in (
            "OM (%)",
            "pH",
            "AWS (in)",
            "CEC",
            "Clay (%)",
            "Silt (%)",
            "Sand (%)",
            "Drainage class",
            "Erosion screening",
            "Resilience score (0–100)",
        ):
            self.assertEqual(unavailable[column], "—")
        self.assertIn("Unavailable", unavailable["Score status"])
        self.assertNotIn("None", display.to_string())

        # Display formatting must not mutate underlying values or missing markers.
        underlying = self.resilience.set_index("field_id")
        self.assertAlmostEqual(underlying.loc["ia-r1", "avg_om_pct"], 7.862821, places=5)
        self.assertAlmostEqual(underlying.loc["ia-r2", "total_aws_inches"], 5.51)
        self.assertAlmostEqual(underlying.loc["ia-r3", "resilience_score"], 72.52)
        self.assertTrue(pd.isna(underlying.loc["ia-r4", "avg_om_pct"]))
        self.assertTrue(pd.isna(underlying.loc["ia-r4", "resilience_score"]))

        component = component_score_frame(self.resilience)
        self.assertEqual(component.loc[0, "OM score"], "78.6")
        self.assertEqual(component.loc[0, "Resilience score"], "70.8")
        self.assertEqual(component.loc[2, "Resilience score"], "72.5")
        self.assertEqual(component.loc[0, "Missing components"], "—")
        self.assertEqual(component.loc[3, "OM score"], "—")
        self.assertNotIn("None", component.to_string())

    def test_soil_interpretation_explains_contrasts_without_overclaiming(self) -> None:
        text = build_soil_interpretation(self.resilience)
        self.assertIn("Across the three soil-covered fields", text)
        self.assertIn("organic matter and available water storage differ", text)
        self.assertIn("OM 5.9%–9.4%", text)
        self.assertIn("AWS 5.51–11.65 in", text)
        self.assertIn(
            "share the same documented drainage class (Poorly drained)", text
        )
        self.assertIn("erosion-risk screening category (Moderate)", text)
        self.assertIn("differences of a few points", text)
        self.assertIn(
            "not be interpreted as validated differences in soil health", text
        )

        empty = build_soil_resilience(pd.DataFrame())
        self.assertIn(
            "No field-level SSURGO summaries are available",
            build_soil_interpretation(empty),
        )

    def test_soil_comparison_and_bubble_chart_selection(self) -> None:
        comparison = build_soil_comparison(self.resilience)
        self.assertEqual(comparison.covered_fields, ("ia-r1", "ia-r2", "ia-r3"))
        self.assertEqual(
            comparison.unavailable_fields,
            tuple(f"ia-r{i}" for i in range(4, 11)),
        )
        self.assertIn("OM ranges from 5.9% (ia-r3) to 9.4% (ia-r2)", comparison.text)
        self.assertIn("AWS ranges from 5.51 in (ia-r2) to 11.65 in (ia-r3)", comparison.text)
        self.assertIn("pH ranges from 6.87 (ia-r3) to 6.99 (ia-r1)", comparison.text)
        self.assertIn("CEC ranges from 24.5 (ia-r3) to 32.8 (ia-r2)", comparison.text)
        self.assertIn("exploratory screening indicator only", comparison.text)
        self.assertIn("not validated soil health", comparison.text)
        self.assertIn("sustainability certification", comparison.text)

        empty_comparison = build_soil_comparison(
            build_soil_resilience(pd.DataFrame())
        )
        self.assertIn("No field-level SSURGO soil summaries", empty_comparison.text)

        fig = build_soil_bubble_figure(self.resilience, self.boundaries, "ia-r3")
        self.assertEqual([trace.name for trace in fig.data], ["Poorly drained", "Selected field"])
        bubble = fig.data[0]
        self.assertEqual(list(bubble.x), [7.862821, 9.425926, 5.917213])
        self.assertEqual(list(bubble.y), [8.0, 5.51, 11.65])
        self.assertEqual(list(bubble.text), ["ia-r1", "ia-r2", "ia-r3"])
        self.assertEqual(bubble.marker.color, "#B45309")
        self.assertEqual(bubble.marker.sizemode, "area")
        plottable_acres = self.boundaries.loc[
            self.boundaries["field_id"].isin(["ia-r1", "ia-r2", "ia-r3"]),
            "area_acres",
        ]
        self.assertAlmostEqual(
            bubble.marker.sizeref,
            float(plottable_acres.max()) / (38.0**2),
        )
        selected = fig.data[1]
        self.assertEqual(list(selected.x), [5.917213])
        self.assertEqual(list(selected.y), [11.65])
        self.assertEqual(selected.marker.line.color, "#0F172A")
        self.assertTrue(
            any("Selected · ia-r3" in annotation.text for annotation in fig.layout.annotations)
        )
        self.assertTrue(
            any("Selected field ia-r4 has no SSURGO soil summary" in annotation.text
                for annotation in build_soil_bubble_figure(
                    self.resilience, self.boundaries, "ia-r4"
                ).layout.annotations)
        )


class Phase4RotationAnalyticsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase4_fixture_runtime(self.base)
        clear_caches()
        self.cdl = load_cdl_history(self.runtime_root)
        self.rotation = load_crop_rotation(self.runtime_root)
        self.a3_history = load_a3_crop_history(self.runtime_root)
        self.boundaries = load_boundaries(self.runtime_root)
        self.history = build_crop_history(
            self.cdl, self.a3_history, self.boundaries
        )

    def tearDown(self) -> None:
        clear_caches()
        self.temp_dir.cleanup()

    def test_crop_history_provenance_and_2024_2025_support(self) -> None:
        self.assertEqual(len(self.history), 70)
        self.assertEqual(self.history["field_id"].nunique(), 10)
        self.assertEqual(
            sorted(self.history["year"].unique().tolist()),
            [2019, 2020, 2021, 2022, 2023, 2024, 2025],
        )
        cdl_rows = self.history.loc[
            self.history["year"].isin(CDL_COMPOSITION_YEARS)
        ]
        self.assertTrue(cdl_rows["is_cdl_composition"].all())
        self.assertTrue(cdl_rows["crop_available"].all())
        self.assertFalse(cdl_rows["label_only"].any())
        self.assertTrue(cdl_rows["source"].str.contains("CDL composition").all())
        self.assertTrue(cdl_rows["composition_check"].eq("cdl_primary").all())

        # 2019-2023 primary crop and purity come from the actual CDL table.
        for field_id in ("ia-r3", "ia-r4"):
            for year in CDL_COMPOSITION_YEARS:
                subset = self.cdl.loc[
                    self.cdl["field_id"].eq(field_id) & self.cdl["year"].eq(year)
                ].sort_values("pct", ascending=False)
                row = self.history.loc[
                    self.history["field_id"].eq(field_id)
                    & self.history["year"].eq(year)
                ].iloc[0]
                self.assertEqual(row["crop_name"], subset.iloc[0]["crop_name"])
                self.assertAlmostEqual(row["purity_pct"], float(subset.iloc[0]["pct"]))

        rows_2024 = self.history.loc[self.history["year"].eq(2024)]
        supported_2024 = rows_2024.loc[rows_2024["crop_available"]]
        self.assertEqual(supported_2024["field_id"].tolist(), ["ia-r3"])
        self.assertEqual(supported_2024.iloc[0]["crop_name"], "Corn")
        self.assertAlmostEqual(supported_2024.iloc[0]["purity_pct"], 97.585)
        self.assertTrue(supported_2024.iloc[0]["label_only"])
        self.assertFalse(supported_2024.iloc[0]["is_cdl_composition"])
        self.assertEqual(supported_2024.iloc[0]["composition_check"], "not_covered")
        unsupported_2024 = rows_2024.loc[~rows_2024["crop_available"]]
        self.assertEqual(len(unsupported_2024), 9)
        self.assertTrue(unsupported_2024["crop_name"].isna().all())
        self.assertTrue(unsupported_2024["label_only"].all())

        rows_2025 = self.history.loc[self.history["year"].eq(2025)]
        self.assertTrue(rows_2025["crop_available"].all())
        self.assertTrue(rows_2025["label_only"].all())
        self.assertFalse(rows_2025["is_cdl_composition"].any())
        r3_2025 = rows_2025.loc[rows_2025["field_id"].eq("ia-r3")].iloc[0]
        self.assertEqual(r3_2025["crop_name"], "Soybeans")
        self.assertAlmostEqual(r3_2025["purity_pct"], 90.439)
        self.assertIn("Assignment #3 crop history", r3_2025["source"])
        r4_2025 = rows_2025.loc[rows_2025["field_id"].eq("ia-r4")].iloc[0]
        self.assertEqual(r4_2025["crop_name"], "Corn")
        self.assertTrue(pd.isna(r4_2025["purity_pct"]))
        self.assertIn("boundary crop label", r4_2025["source"])
        self.assertIn("not CDL composition", r4_2025["source"])

    def test_rotation_heatmap_categorical_axes_labels_and_highlight(self) -> None:
        data = rotation_heatmap_data(self.history)
        self.assertEqual(data.fields, tuple(EXPECTED_FIELDS))
        self.assertEqual(data.years, (2019, 2020, 2021, 2022, 2023, 2024, 2025))
        self.assertEqual(data.code_matrix.shape, (10, 7))
        self.assertEqual(data.text_matrix.shape, (10, 7))
        r3 = data.fields.index("ia-r3")
        r4 = data.fields.index("ia-r4")
        self.assertEqual(data.text_matrix[r3, 5], "Corn*")
        self.assertEqual(data.text_matrix[r3, 6], "Soybeans*")
        self.assertEqual(data.text_matrix[r4, 5], "—")
        self.assertEqual(data.text_matrix[r4, 6], "Corn*")
        self.assertEqual(data.code_matrix[r4, 5], 0.0)
        self.assertEqual(data.code_matrix[r3, 5], 4.0)
        self.assertEqual(data.code_matrix[r3, 6], 5.0)
        self.assertTrue(data.label_only_matrix[r3, 5])
        self.assertFalse(data.label_only_matrix[r3, 4])

        fig = build_rotation_heatmap_figure(self.history, "ia-r3", 2025)
        trace = fig.data[0]
        years = [str(year) for year in data.years]
        self.assertEqual(list(trace.x), years)
        self.assertEqual(list(trace.y), list(EXPECTED_FIELDS))
        self.assertEqual(fig.layout.xaxis.type, "category")
        self.assertEqual(fig.layout.xaxis.categoryorder, "array")
        self.assertEqual(list(fig.layout.xaxis.categoryarray), years)
        self.assertEqual(list(fig.layout.xaxis.tickvals), years)
        self.assertEqual(list(fig.layout.xaxis.ticktext), years)
        self.assertEqual(list(fig.layout.xaxis.range), [-0.5, 6.5])
        self.assertEqual(fig.layout.yaxis.type, "category")
        self.assertEqual(fig.layout.yaxis.categoryorder, "array")
        self.assertEqual(list(fig.layout.yaxis.categoryarray), list(EXPECTED_FIELDS))
        self.assertEqual(list(fig.layout.yaxis.tickvals), list(EXPECTED_FIELDS))
        self.assertEqual(list(fig.layout.yaxis.ticktext), list(EXPECTED_FIELDS))
        self.assertEqual(fig.layout.yaxis.autorange, "reversed")
        self.assertEqual(len(fig.layout.shapes), 1)
        shape = fig.layout.shapes[0]
        self.assertEqual(shape.x0, years.index("2025") - 0.5)
        self.assertEqual(shape.x1, years.index("2025") + 0.5)
        self.assertEqual(shape.y0, list(EXPECTED_FIELDS).index("ia-r3") - 0.5)
        self.assertEqual(shape.y1, list(EXPECTED_FIELDS).index("ia-r3") + 0.5)
        self.assertEqual(list(trace.colorbar.tickvals), list(range(7)))
        self.assertEqual(list(trace.colorbar.ticktext), list(ROTATION_CODE_LABELS))
        self.assertEqual(len(trace.colorscale), 14)
        self.assertNotEqual(
            trace.colorscale[1][1], trace.colorscale[9][1]
        )

    def test_rotation_context_rich_and_sparse_fields(self) -> None:
        r3_2024 = build_rotation_context(
            self.cdl,
            self.rotation,
            self.a3_history,
            self.boundaries,
            "ia-r3",
            2024,
        )
        self.assertTrue(r3_2024.selected_year_available)
        self.assertEqual(r3_2024.selected_year_crop, "Corn")
        self.assertAlmostEqual(r3_2024.selected_year_purity, 97.585)
        self.assertTrue(r3_2024.selected_year_label_only)
        self.assertFalse(r3_2024.selected_year_is_cdl_composition)
        self.assertIn("Assignment #3 crop history", r3_2024.selected_year_source)
        self.assertAlmostEqual(r3_2024.mean_purity_2019_2023, 97.5)
        self.assertEqual(
            r3_2024.rotation_sequence,
            "Soybeans -> Corn -> Soybeans -> Corn -> Soybeans",
        )
        self.assertEqual(r3_2024.crop_diversity, 2)
        self.assertEqual(r3_2024.corn_years, 2)
        self.assertEqual(r3_2024.soybean_years, 3)
        self.assertEqual(r3_2024.heuristic_next_crop, "Corn")
        self.assertEqual(r3_2024.heuristic_following_crop, "Soybeans")
        self.assertEqual(r3_2024.heuristic_confidence, "high")
        self.assertIn("ia-r4", r3_2024.corn_corn_fields)

        r4_2024 = build_rotation_context(
            self.cdl,
            self.rotation,
            self.a3_history,
            self.boundaries,
            "ia-r4",
            2024,
        )
        self.assertFalse(r4_2024.selected_year_available)
        self.assertIsNone(r4_2024.selected_year_crop)
        self.assertIsNone(r4_2024.selected_year_purity)
        self.assertEqual(r4_2024.rotation_patterns, "Corn → Corn; Corn → Soybeans; Soybeans → Corn")
        self.assertEqual(r4_2024.heuristic_next_crop, "Corn")
        self.assertEqual(r4_2024.heuristic_following_crop, "Corn")
        self.assertEqual(r4_2024.heuristic_confidence, "medium")

        r4_2025 = build_rotation_context(
            self.cdl,
            self.rotation,
            self.a3_history,
            self.boundaries,
            "ia-r4",
            2025,
        )
        self.assertTrue(r4_2025.selected_year_available)
        self.assertEqual(r4_2025.selected_year_crop, "Corn")
        self.assertIsNone(r4_2025.selected_year_purity)
        self.assertTrue(r4_2025.selected_year_label_only)
        self.assertIn("boundary crop label", r4_2025.selected_year_source)

        distribution = build_crop_distribution(self.cdl, self.boundaries)
        for field_id in ("ia-r3", "ia-r4"):
            rows = distribution.loc[distribution["field_id"].eq(field_id)]
            self.assertEqual(rows["category"].tolist(), ["Corn", "Soybeans", "Other"])
            self.assertAlmostEqual(rows["mean_pct"].sum(), 100.0, places=4)
        farm_mix = build_farm_crop_mix(self.cdl, self.boundaries)
        self.assertEqual(farm_mix["category"].tolist(), ["Corn", "Soybeans", "Other"])
        self.assertAlmostEqual(farm_mix["farm_mean_pct"].sum(), 100.0, places=4)
        self.assertGreater(
            float(farm_mix.loc[farm_mix["category"].eq("Soybeans"), "farm_mean_pct"].iloc[0]),
            float(farm_mix.loc[farm_mix["category"].eq("Corn"), "farm_mean_pct"].iloc[0]),
        )

    def test_crop_distribution_chart_and_interpretation(self) -> None:
        context = build_rotation_context(
            self.cdl,
            self.rotation,
            self.a3_history,
            self.boundaries,
            "ia-r3",
            2025,
        )
        fig = build_crop_distribution_figure(context)
        self.assertEqual(len(fig.data), 2)
        self.assertEqual(list(fig.data[0].x), ["Corn", "Soybeans", "Other"])
        self.assertEqual(fig.data[0].name, "ia-r3 mean")
        self.assertEqual(fig.data[1].name, "Farm area-weighted mean")
        self.assertAlmostEqual(float(fig.data[0].y[0]), 40.02, places=2)
        self.assertAlmostEqual(float(fig.data[0].y[1]), 59.18, places=2)
        self.assertAlmostEqual(float(fig.data[1].y[0]), 45.7373, places=3)

        text = build_rotation_interpretation(context)
        self.assertIn("2019–2023 CDL composition sequence is Soybeans → Corn", text)
        self.assertIn("label-only observation, not 2019–2023 CDL composition", text)
        self.assertIn("90.4% purity", text)
        self.assertIn("Mean 2019–2023 CDL primary-crop purity is 97.5%", text)
        self.assertIn("farm area-weighted mean", text)
        self.assertIn("ia-r4", text)
        self.assertIn("heuristic scenario only", text)
        self.assertIn("not an observed 2024 CDL label or a forecast", text)
        self.assertIn("do not establish cause and effect", text)

        sparse = build_rotation_context(
            self.cdl,
            self.rotation,
            self.a3_history,
            self.boundaries,
            "ia-r4",
            2024,
        )
        sparse_text = build_rotation_interpretation(sparse)
        self.assertIn("No supported 2024 crop label is available for ia-r4", sparse_text)
        self.assertIn("no label is inferred from the heuristic outlook", sparse_text)
        self.assertIn("heuristic scenario only", sparse_text)


    def test_crop_distribution_chart_legend_and_axis_spacing(self) -> None:
        context = build_rotation_context(
            self.cdl,
            self.rotation,
            self.a3_history,
            self.boundaries,
            "ia-r3",
            2025,
        )
        fig = build_crop_distribution_figure(context)
        layout = fig.layout
        self.assertEqual(layout.height, 460)
        self.assertEqual(layout.margin.b, 150)
        self.assertGreaterEqual(layout.margin.b, 130)
        self.assertEqual(layout.legend.orientation, "h")
        self.assertEqual(layout.legend.yanchor, "top")
        self.assertEqual(layout.legend.xanchor, "left")
        self.assertEqual(layout.legend.x, 0.0)
        self.assertAlmostEqual(layout.legend.y, -0.34)
        self.assertLess(layout.legend.y, -0.20)
        self.assertEqual(layout.xaxis.title.text, "Crop category")
        self.assertEqual(layout.xaxis.title.standoff, 8)
        # Legend top sits below the x-axis title zone inside the bottom margin.
        plot_height = layout.height - layout.margin.t - layout.margin.b
        legend_offset_px = abs(layout.legend.y) * plot_height
        self.assertGreater(legend_offset_px, 40.0)
        self.assertLess(legend_offset_px + 24.0, layout.margin.b)

    def test_rotation_history_html_preserves_readable_provenance(self) -> None:
        from src.ui import _rotation_history_html

        history = self.history.loc[self.history["field_id"].eq("ia-r3")].copy()
        long_source = (
            "Assignment #3 crop history (phase-1 field composite label; "
            "label-only observation, not 2019–2023 CDL composition)"
        )
        history.loc[history["year"].eq(2024), "source"] = long_source
        history.loc[history["year"].eq(2024), "pixel_count"] = pd.NA
        markup = _rotation_history_html(history)
        self.assertIn('class="rotation-history-wrap"', markup)
        self.assertIn('class="rotation-history-table"', markup)
        self.assertIn('class="source-cell"', markup)
        self.assertIn(long_source, markup)
        self.assertEqual(markup.count("<th>"), 6)
        self.assertEqual(markup.count("<tr>"), 8)
        self.assertIn("—", markup)
        self.assertIn("Composition not covered (label-only year)", markup)

        history.loc[history["year"].eq(2025), "source"] = "Label <unsafe> & long"
        escaped = _rotation_history_html(history)
        self.assertIn("Label &lt;unsafe&gt; &amp; long", escaped)
        self.assertNotIn("<unsafe>", escaped)


class Phase4AppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase4_fixture_runtime(self.base)
        clear_caches()
        self.env_patcher = patch.dict(
            os.environ, {"DATA_PIPELINE_DATA_ROOT": str(self.base)}
        )
        self.env_patcher.start()
        self.at = AppTest.from_file(
            str(APP_DIR / "app.py"), default_timeout=60
        ).run()

    def tearDown(self) -> None:
        self.env_patcher.stop()
        clear_caches()
        self.temp_dir.cleanup()

    def test_default_soil_and_rotation_sections_render(self) -> None:
        self.assertEqual(len(self.at.exception), 0)
        self.assertEqual(
            [item.value for item in self.at.subheader], ["Farm overview"]
        )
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
        self.assertEqual(len(self.at.get("plotly_chart")), 0)
        self.assertEqual(len(self.at.get("vega_lite_chart")), 2)
        self.assertEqual(len(self.at.get("deck_gl_json_chart")), 0)

        # Soil & Sustainability view.
        self.at.radio[0].set_value("Soil & Sustainability").run()
        self.assertEqual(len(self.at.exception), 0)
        self.assertEqual(
            [item.value for item in self.at.subheader],
            ["Soil & Sustainability"],
        )
        self.assertEqual(len(self.at.get("plotly_chart")), 1)
        self.assertEqual(len(self.at.dataframe), 2)

        metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(metrics["SSURGO organic matter"], "5.9%")
        self.assertEqual(metrics["SSURGO pH"], "6.87")
        self.assertEqual(metrics["SSURGO water storage"], "11.65 in")
        self.assertEqual(metrics["SSURGO CEC"], "24.5")
        self.assertEqual(metrics["Soil Resilience Indicator"], "72.5 / 100")

        text = _all_text(self.at)
        self.assertIn("exploratory Soil Resilience Indicator", text)
        self.assertIn("not validated soil health", text)
        self.assertIn("sustainability certification", text)
        self.assertIn("Unavailable scoring for ia-r4, ia-r5", text)
        self.assertIn("ia-r10", text)
        self.assertIn("no resilience score is calculated", text)
        self.assertIn("Erosion screening is the runtime SSURGO categorical", text)
        self.assertIn("not measured erosion", text)

        methodology = [
            item
            for item in self.at.expander
            if item.label == "Methodology & weights"
        ]
        self.assertEqual(len(methodology), 1)
        self.assertFalse(methodology[0].proto.expanded)
        methodology_text = "\n".join(item.value for item in methodology[0].markdown)
        self.assertIn("OM 30%", methodology_text)
        self.assertIn("AWS 25%", methodology_text)
        self.assertIn("pH proximity to 6.0–7.0 15%", methodology_text)
        self.assertIn("erosion-risk screening 20%", methodology_text)
        self.assertIn("drainage class 10%", methodology_text)
        self.assertIn("pH 6.0–7.0", methodology_text)
        self.assertIn("50 points per pH unit", methodology_text)
        self.assertIn("low = 100, moderate = 60, high = 20", methodology_text)
        self.assertIn("not a measured erosion rate", methodology_text)
        self.assertIn("Incomplete", methodology_text)
        self.assertIn("no full score is fabricated", methodology_text)

        soil_specs = _plotly_specs(self.at)
        soil_spec = _spec_by_title(soil_specs, "Soil organic matter vs")
        self.assertEqual(
            [trace["name"] for trace in soil_spec["data"]],
            ["Poorly drained", "Selected field"],
        )

        soil_df = next(
            item.value
            for item in self.at.dataframe
            if "SSURGO summary" in item.value.columns
        )
        by_field = soil_df.set_index("Field")
        self.assertEqual(by_field.loc["ia-r1", "OM (%)"], "7.9")
        self.assertEqual(by_field.loc["ia-r2", "pH"], "6.92")
        self.assertEqual(by_field.loc["ia-r3", "AWS (in)"], "11.65")
        self.assertEqual(by_field.loc["ia-r3", "Resilience score (0–100)"], "72.5")
        self.assertEqual(by_field.loc["ia-r4", "OM (%)"], "—")
        self.assertEqual(by_field.loc["ia-r4", "Resilience score (0–100)"], "—")
        self.assertNotIn("None", soil_df.to_string())
        self.assertIn(
            "Across the three soil-covered fields, organic matter and "
            "available water storage differ",
            text,
        )
        self.assertIn(
            "should not be interpreted as validated differences in soil health",
            text,
        )

        # Rotation & Crops view.
        self.at.radio[0].set_value("Rotation & Crops").run()
        self.assertEqual(len(self.at.exception), 0)
        self.assertEqual(
            [item.value for item in self.at.subheader], ["Rotation & Crops"]
        )
        self.assertEqual(len(self.at.get("plotly_chart")), 2)

        rotation_metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(rotation_metrics["2023 crop label"], "Soybeans")
        self.assertEqual(rotation_metrics["2023 crop purity"], "97.3%")
        self.assertEqual(rotation_metrics["Mean 2019–2023 CDL purity"], "97.5%")
        self.assertEqual(
            rotation_metrics["Heuristic next crop (scenario)"], "Corn"
        )
        rotation_text = _all_text(self.at)
        self.assertIn("2019–2023 crop composition comes from the CDL tables", rotation_text)
        self.assertIn("2024–2025 are label-only observations", rotation_text)
        self.assertIn("Heuristic next-crop scenario only", rotation_text)
        self.assertIn("not an observed 2024 CDL label, not a forecast", rotation_text)
        self.assertIn("Non-causal interpretation", rotation_text)
        self.assertIn("do not establish cause and effect", rotation_text)

        specs = _plotly_specs(self.at)
        heatmap = _spec_by_title(specs, "Crop rotation history")
        xaxis = heatmap["layout"]["xaxis"]
        yaxis = heatmap["layout"]["yaxis"]
        self.assertEqual(xaxis["type"], "category")
        self.assertEqual(
            xaxis["categoryarray"],
            ["2019", "2020", "2021", "2022", "2023", "2024", "2025"],
        )
        self.assertEqual(xaxis["tickvals"], xaxis["categoryarray"])
        self.assertEqual(xaxis["ticktext"], xaxis["categoryarray"])
        self.assertEqual(yaxis["type"], "category")
        self.assertEqual(yaxis["categoryarray"], list(EXPECTED_FIELDS))
        self.assertEqual(heatmap["data"][0]["y"], list(EXPECTED_FIELDS))
        self.assertEqual(len(heatmap["layout"]["shapes"]), 1)
        shape = heatmap["layout"]["shapes"][0]
        self.assertEqual(shape["x0"], 3.5)
        self.assertEqual(shape["x1"], 4.5)
        self.assertEqual(shape["y0"], 1.5)
        self.assertEqual(shape["y1"], 2.5)
        self.assertEqual(
            heatmap["data"][0]["colorbar"]["ticktext"],
            list(ROTATION_CODE_LABELS),
        )
        distribution = _spec_by_title(specs, "Crop distribution comparison")
        self.assertEqual(len(distribution["data"]), 2)
        self.assertEqual(distribution["layout"]["margin"]["b"], 150)
        self.assertAlmostEqual(distribution["layout"]["legend"]["y"], -0.34)
        self.assertEqual(distribution["layout"]["legend"]["yanchor"], "top")
        self.assertEqual(
            distribution["layout"]["xaxis"]["title"]["text"], "Crop category"
        )
        self.assertEqual(distribution["layout"]["xaxis"]["title"]["standoff"], 8)

        history_markup = next(
            item.value
            for item in self.at.markdown
            if 'class="rotation-history-wrap"' in str(item.value)
        )
        self.assertIn('class="source-cell"', history_markup)
        self.assertIn("CDL composition", history_markup)
        self.assertIn("2025", history_markup)

    def test_selection_updates_soil_rotation_highlights_and_sparse_fields(self) -> None:
        field_select = next(
            item for item in self.at.sidebar.selectbox if item.label == "Field"
        )
        year_select = next(
            item
            for item in self.at.sidebar.selectbox
            if item.label == "Growing-season year"
        )
        field_select.set_value("ia-r1").run()
        year_select.set_value(2024).run()
        self.assertEqual(len(self.at.exception), 0)
        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual((selection.field_id, selection.year), ("ia-r1", 2024))

        # Soil view reflects the shared selection.
        self.at.radio[0].set_value("Soil & Sustainability").run()
        self.assertEqual(len(self.at.exception), 0)
        metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(metrics["Soil Resilience Indicator"], "70.8 / 100")
        soil_spec = _spec_by_title(_plotly_specs(self.at), "Soil organic matter vs")
        self.assertTrue(
            any("Selected · ia-r1" in annotation.get("text", "")
                for annotation in soil_spec["layout"].get("annotations", []))
        )

        # Rotation view keeps the shared selection and shows no 2024 label for ia-r1.
        self.at.radio[0].set_value("Rotation & Crops").run()
        self.assertEqual(len(self.at.exception), 0)
        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual((selection.field_id, selection.year), ("ia-r1", 2024))
        rotation_metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(rotation_metrics["2024 crop label"], "Not available")
        self.assertEqual(rotation_metrics["2024 crop purity"], "Not available")
        self.assertEqual(
            rotation_metrics["Mean 2019–2023 CDL purity"], "97.8%"
        )
        self.assertEqual(
            rotation_metrics["Heuristic next crop (scenario)"], "Corn"
        )
        rotation_text = _all_text(self.at)
        self.assertIn("No supported 2024 crop label is available for ia-r1", rotation_text)
        self.assertIn("no label is inferred from the heuristic outlook", rotation_text)
        heatmap = _spec_by_title(_plotly_specs(self.at), "Crop rotation history")
        shape = heatmap["layout"]["shapes"][0]
        self.assertEqual(shape["x0"], 4.5)
        self.assertEqual(shape["x1"], 5.5)
        self.assertEqual(shape["y0"], -0.5)
        self.assertEqual(shape["y1"], 0.5)

        field_select = next(
            item for item in self.at.sidebar.selectbox if item.label == "Field"
        )
        field_select.set_value("ia-r4").run()
        self.assertEqual(len(self.at.exception), 0)
        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual((selection.field_id, selection.year), ("ia-r4", 2024))
        # Rotation view updates for sparse field ia-r4.
        rotation_metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(rotation_metrics["2024 crop label"], "Not available")
        self.assertEqual(rotation_metrics["2024 crop purity"], "Not available")
        rotation_text = _all_text(self.at)
        self.assertIn("No supported 2024 crop label is available for ia-r4", rotation_text)
        heatmap = _spec_by_title(_plotly_specs(self.at), "Crop rotation history")
        shape = heatmap["layout"]["shapes"][0]
        self.assertEqual(shape["x0"], 4.5)
        self.assertEqual(shape["x1"], 5.5)
        self.assertEqual(shape["y0"], 2.5)
        self.assertEqual(shape["y1"], 3.5)

        # Soil view updates for sparse field ia-r4 without substitution.
        self.at.radio[0].set_value("Soil & Sustainability").run()
        self.assertEqual(len(self.at.exception), 0)
        metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(metrics["Soil Resilience Indicator"], "Unavailable")
        self.assertEqual(metrics["SSURGO organic matter"], "Not available")
        soil_text = _all_text(self.at)
        self.assertIn("Soil Resilience Indicator unavailable for ia-r4", soil_text)
        self.assertIn("no score or farm average substituted", soil_text)
        soil_spec = _spec_by_title(_plotly_specs(self.at), "Soil organic matter vs")
        self.assertTrue(
            any("Selected field ia-r4 has no SSURGO soil summary" in annotation.get("text", "")
                for annotation in soil_spec["layout"].get("annotations", []))
        )

        self.at.radio[0].set_value("Rotation & Crops").run()
        self.assertEqual(len(self.at.exception), 0)
        year_select = next(
            item
            for item in self.at.sidebar.selectbox
            if item.label == "Growing-season year"
        )
        year_select.set_value(2025).run()
        self.assertEqual(len(self.at.exception), 0)
        metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(metrics["2025 crop label"], "Corn")
        self.assertEqual(metrics["2025 crop purity"], "Not available")
        self.assertEqual(metrics["Heuristic next crop (scenario)"], "Corn")
        text = _all_text(self.at)
        self.assertIn("2025 boundary crop label", text)
        self.assertNotIn("No supported 2025 crop label is available for ia-r4", text)
        heatmap = _spec_by_title(_plotly_specs(self.at), "Crop rotation history")
        shape = heatmap["layout"]["shapes"][0]
        self.assertEqual(shape["x0"], 5.5)
        self.assertEqual(shape["x1"], 6.5)


class Phase4MissingSoilAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase4_fixture_runtime(self.base)
        clear_caches()
        self.env_patcher = patch.dict(
            os.environ, {"DATA_PIPELINE_DATA_ROOT": str(self.base)}
        )
        self.env_patcher.start()

    def tearDown(self) -> None:
        self.env_patcher.stop()
        clear_caches()
        self.temp_dir.cleanup()

    def _soil_path(self) -> Path:
        return (
            self.runtime_root
            / "growers"
            / "ia-grower"
            / "farms"
            / "iowa-demo-farm"
            / "derived"
            / "tables"
            / "iowa_ssurgo_summary.csv"
        )

    def test_missing_soil_component_renders_incomplete_without_full_score(self) -> None:
        soil = pd.read_csv(self._soil_path())
        soil.loc[soil["field_id"].eq("ia-r1"), "avg_ph"] = pd.NA
        soil.to_csv(self._soil_path(), index=False)
        clear_caches()
        at = AppTest.from_file(str(APP_DIR / "app.py"), default_timeout=60).run()
        self.assertEqual(len(at.exception), 0)
        at.radio[0].set_value("Soil & Sustainability").run()
        self.assertEqual(len(at.exception), 0)
        field_select = next(
            item for item in at.sidebar.selectbox if item.label == "Field"
        )
        field_select.set_value("ia-r1").run()
        self.assertEqual(len(at.exception), 0)
        metrics = {metric.label: metric.value for metric in at.metric}
        self.assertEqual(metrics["Soil Resilience Indicator"], "Incomplete")
        self.assertEqual(metrics["SSURGO organic matter"], "7.9%")
        self.assertEqual(metrics["SSURGO pH"], "Not available")
        text = _all_text(at)
        self.assertIn("Soil Resilience Indicator incomplete for ia-r1", text)
        self.assertIn("missing pH", text)
        self.assertIn("Available components: OM; AWS; Erosion screening; Drainage", text)
        self.assertIn("85.0% of total weight", text)
        self.assertIn("No full score is shown", text)
        self.assertIn("Incomplete component coverage prevents a full score for ia-r1", text)
        self.assertNotIn("70.8 / 100", text)

    def test_missing_soil_file_fails_gracefully(self) -> None:
        self._soil_path().unlink()
        clear_caches()
        at = AppTest.from_file(str(APP_DIR / "app.py"), default_timeout=60).run()
        self.assertEqual(len(at.exception), 0)
        at.radio[0].set_value("Soil & Sustainability").run()
        self.assertEqual(len(at.exception), 0)
        metrics = {metric.label: metric.value for metric in at.metric}
        self.assertEqual(metrics["Soil Resilience Indicator"], "Unavailable")
        self.assertEqual(metrics["SSURGO organic matter"], "Not available")
        text = _all_text(at)
        self.assertIn("Soil Resilience Indicator unavailable for ia-r3", text)
        self.assertIn("No field-level SSURGO soil summaries are available", text)
        self.assertIn("Unavailable scoring for ia-r1", text)
        specs = _plotly_specs(at)
        soil_spec = _spec_by_title(specs, "Soil organic matter vs")
        self.assertEqual(soil_spec["data"], [])
        self.assertTrue(
            any("No SSURGO soil summary is available for any field" in annotation.get("text", "")
                for annotation in soil_spec["layout"].get("annotations", []))
        )


class Phase4RuntimeValidationTests(unittest.TestCase):
    @unittest.skipUnless(
        (DEFAULT_DATA_ROOT / "data-pipeline").is_dir(),
        "default runtime data root is not available",
    )
    def test_real_runtime_soil_and_rotation_values(self) -> None:
        runtime_root = DEFAULT_DATA_ROOT / "data-pipeline"
        clear_caches()
        try:
            soil = load_soil_summary(runtime_root)
            self.assertEqual(len(soil), 3)
            lookup = soil.set_index("field_id")
            self.assertAlmostEqual(lookup.loc["ia-r1", "avg_om_pct"], 7.862821, places=5)
            self.assertAlmostEqual(lookup.loc["ia-r2", "avg_om_pct"], 9.425926, places=5)
            self.assertAlmostEqual(lookup.loc["ia-r3", "avg_om_pct"], 5.917213, places=5)
            self.assertAlmostEqual(lookup.loc["ia-r1", "avg_ph"], 6.989744, places=5)
            self.assertAlmostEqual(lookup.loc["ia-r2", "avg_ph"], 6.918519, places=5)
            self.assertAlmostEqual(lookup.loc["ia-r3", "avg_ph"], 6.865574, places=5)
            self.assertAlmostEqual(lookup.loc["ia-r1", "total_aws_inches"], 8.00)
            self.assertAlmostEqual(lookup.loc["ia-r2", "total_aws_inches"], 5.51)
            self.assertAlmostEqual(lookup.loc["ia-r3", "total_aws_inches"], 11.65)
            self.assertEqual(set(lookup["drainage_class"]), {"Poorly drained"})
            self.assertEqual(set(lookup["erosion_risk"]), {"moderate"})

            resilience = build_soil_resilience(soil).set_index("field_id")
            expected_scores = {"ia-r1": 70.76, "ia-r2": 70.26, "ia-r3": 72.52}
            for field_id, expected in expected_scores.items():
                row = resilience.loc[field_id]
                self.assertEqual(row["score_status"], "complete")
                self.assertAlmostEqual(row["resilience_score"], expected, places=2)
            unavailable = resilience.loc[[f"ia-r{i}" for i in range(4, 11)]]
            self.assertTrue(unavailable["score_status"].eq("unavailable").all())
            self.assertTrue(unavailable["resilience_score"].isna().all())

            comparison = build_soil_comparison(build_soil_resilience(soil))
            self.assertIn("ia-r1, ia-r2, ia-r3", comparison.text)
            self.assertIn("not validated soil health", comparison.text)
            self.assertIn("sustainability certification", comparison.text)

            cdl = load_cdl_history(runtime_root)
            rotation = load_crop_rotation(runtime_root)
            a3_history = load_a3_crop_history(runtime_root)
            boundaries = load_boundaries(runtime_root)
            self.assertEqual(cdl["field_id"].nunique(), 10)
            self.assertEqual(sorted(cdl["year"].unique().tolist()), list(CDL_COMPOSITION_YEARS))
            self.assertEqual(rotation["field_id"].nunique(), 10)

            history = build_crop_history(cdl, a3_history, boundaries)
            self.assertEqual(len(history), 70)
            r3_2024 = history.loc[
                history["field_id"].eq("ia-r3") & history["year"].eq(2024)
            ].iloc[0]
            self.assertEqual(r3_2024["crop_name"], "Corn")
            self.assertAlmostEqual(r3_2024["purity_pct"], 97.585)
            self.assertTrue(r3_2024["label_only"])
            self.assertEqual(r3_2024["composition_check"], "not_covered")
            r3_2025 = history.loc[
                history["field_id"].eq("ia-r3") & history["year"].eq(2025)
            ].iloc[0]
            self.assertEqual(r3_2025["crop_name"], "Soybeans")
            self.assertAlmostEqual(r3_2025["purity_pct"], 90.439)
            r4_2024 = history.loc[
                history["field_id"].eq("ia-r4") & history["year"].eq(2024)
            ].iloc[0]
            self.assertFalse(bool(r4_2024["crop_available"]))
            r4_2025 = history.loc[
                history["field_id"].eq("ia-r4") & history["year"].eq(2025)
            ].iloc[0]
            self.assertEqual(r4_2025["crop_name"], "Corn")
            self.assertIn("boundary crop label", r4_2025["source"])
            rows_2025 = history.loc[history["year"].eq(2025)]
            self.assertTrue(rows_2025["crop_available"].all())
            self.assertTrue(rows_2025["label_only"].all())

            data = rotation_heatmap_data(history)
            self.assertEqual(data.code_matrix.shape, (10, 7))
            context = build_rotation_context(
                cdl, rotation, a3_history, boundaries, "ia-r3", 2025
            )
            self.assertEqual(context.selected_year_crop, "Soybeans")
            self.assertAlmostEqual(context.selected_year_purity, 90.439)
            self.assertAlmostEqual(context.mean_purity_2019_2023, 98.596, places=3)
            self.assertEqual(context.heuristic_next_crop, "Corn")
            self.assertIn("heuristic scenario only", build_rotation_interpretation(context))
            distribution = context.distribution
            r3_rows = distribution.loc[distribution["field_id"].eq("ia-r3")]
            self.assertGreaterEqual(r3_rows["mean_pct"].sum(), 99.0)
            self.assertLessEqual(r3_rows["mean_pct"].sum(), 100.5)
            self.assertGreaterEqual(context.farm_mix["farm_mean_pct"].sum(), 99.0)
            self.assertLessEqual(context.farm_mix["farm_mean_pct"].sum(), 100.5)
        finally:
            clear_caches()


if __name__ == "__main__":
    unittest.main()
