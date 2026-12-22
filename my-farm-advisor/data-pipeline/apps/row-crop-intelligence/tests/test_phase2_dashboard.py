"""Focused Phase 2 tests for Overview, charts, map, and selection state."""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from src.charts import (
    build_crop_acreage_chart,
    build_field_acreage_chart,
    crop_acreage_frame,
    field_acreage_frame,
)
from src.config import (
    CROP_COLOR_HEX,
    DEFAULT_DATA_ROOT,
    DEFAULT_FIELD_ID,
    DEFAULT_GROWING_YEAR,
    EXPECTED_FIELDS,
)
from src.data import (
    clear_caches,
    load_boundaries,
    load_ndvi_yearly_summary,
    load_soil_summary,
    load_terrain_summary,
    load_weather,
)
from src.mapping import (
    FIELD_MAP_TOOLTIP,
    build_field_map_deck,
    map_scope,
    recommended_map_zoom,
)
from src.metrics import (
    build_coverage_registry,
    build_farm_overview,
    build_field_detail,
    build_selected_season_summary,
)
from src.state import DashboardSelection, SELECTION_STATE_KEY
from tests.fixture_builder import build_phase2_fixture_runtime

APP_DIR = Path(__file__).resolve().parents[1]


def _expected_weather_metrics(weather: pd.DataFrame, field_id: str, year: int) -> dict:
    dates = pd.to_datetime(weather["date"])
    season = weather.loc[
        weather["field_id"].astype(str).eq(field_id)
        & dates.dt.year.eq(year)
        & dates.dt.month.between(4, 10)
    ]
    tmax = pd.to_numeric(season["T2M_MAX"], errors="coerce")
    tmin = pd.to_numeric(season["T2M_MIN"], errors="coerce")
    gdd_c = ((tmax.clip(upper=30.0) + tmin) / 2.0 - 10.0).clip(lower=0.0)
    return {
        "days": len(season),
        "precip_in": float(
            pd.to_numeric(season["PRECTOTCORR"], errors="coerce").sum() / 25.4
        ),
        "gdd_f": float(gdd_c.sum() * 1.8),
        "mean_temp_f": float(
            pd.to_numeric(season["T2M"], errors="coerce").mean() * 1.8 + 32.0
        ),
    }


class Phase2MetricsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase2_fixture_runtime(self.base)
        clear_caches()
        self.boundaries = load_boundaries(self.runtime_root)
        self.weather = load_weather(self.runtime_root)
        self.coverage = build_coverage_registry(self.runtime_root)
        self.soil = load_soil_summary(self.runtime_root)
        self.terrain = load_terrain_summary(self.runtime_root)
        self.ndvi = load_ndvi_yearly_summary(self.runtime_root)

    def tearDown(self) -> None:
        clear_caches()
        self.temp_dir.cleanup()

    def test_farm_overview_totals_match_boundaries_and_crops(self) -> None:
        overview = build_farm_overview(
            self.boundaries, self.coverage, self.weather
        )
        self.assertEqual(overview.total_fields, 10)
        self.assertAlmostEqual(
            overview.total_acres,
            float(self.boundaries["area_acres"].sum()),
        )
        self.assertEqual(overview.total_acres, 6450.0)
        self.assertAlmostEqual(
            overview.crop_acres["Corn"],
            float(
                self.boundaries.loc[
                    self.boundaries["crop"].eq("Corn"), "area_acres"
                ].sum()
            ),
        )
        self.assertAlmostEqual(
            overview.crop_acres["Soybeans"],
            float(
                self.boundaries.loc[
                    self.boundaries["crop"].eq("Soybeans"), "area_acres"
                ].sum()
            ),
        )
        self.assertAlmostEqual(
            overview.crop_acres["Corn"] + overview.crop_acres["Soybeans"],
            overview.total_acres,
        )
        self.assertEqual(overview.crop_fields, {"Corn": 3, "Soybeans": 7})
        self.assertEqual(overview.soil_fields, 3)
        self.assertAlmostEqual(overview.soil_acres, 1830.0)
        self.assertAlmostEqual(
            overview.soil_share_pct, 1830.0 / 6450.0 * 100.0
        )

    def test_field_detail_reports_available_and_missing_measurements(self) -> None:
        rich = build_field_detail(
            self.boundaries,
            self.coverage,
            "ia-r3",
            soil=self.soil,
            terrain=self.terrain,
        )
        self.assertEqual(rich.field_id, "ia-r3")
        self.assertAlmostEqual(rich.acres, 620.0)
        self.assertEqual(rich.crop_2025, "Soybeans")
        self.assertEqual(rich.coverage_label, "Rich + observations")
        self.assertTrue(rich.soil_available)
        self.assertTrue(rich.terrain_available)
        self.assertTrue(rich.ndvi_composite_available)
        self.assertTrue(rich.ndvi_observations_available)
        self.assertIsNotNone(rich.soil_om_pct)
        self.assertIsNotNone(rich.soil_ph)
        self.assertIsNotNone(rich.terrain_slope_p50_pct)

        missing = build_field_detail(
            self.boundaries,
            self.coverage,
            "ia-r4",
            soil=self.soil,
            terrain=self.terrain,
        )
        self.assertAlmostEqual(missing.acres, 630.0)
        self.assertEqual(missing.crop_2025, "Corn")
        self.assertEqual(missing.coverage_label, "Core")
        self.assertFalse(missing.soil_available)
        self.assertFalse(missing.terrain_available)
        self.assertFalse(missing.ndvi_composite_available)
        self.assertFalse(missing.ndvi_observations_available)
        self.assertIsNone(missing.soil_om_pct)
        self.assertIsNone(missing.soil_ph)
        self.assertIsNone(missing.terrain_slope_p50_pct)

    def test_selected_season_summary_is_field_specific_and_year_aware(self) -> None:
        summary = build_selected_season_summary(
            self.weather, self.ndvi, "ia-r3", 2023
        )
        expected = _expected_weather_metrics(self.weather, "ia-r3", 2023)
        self.assertEqual(summary.weather_days, 214)
        self.assertEqual(summary.weather_days, expected["days"])
        self.assertAlmostEqual(summary.precipitation_in, expected["precip_in"])
        self.assertAlmostEqual(summary.precipitation_in, 23.54)
        self.assertAlmostEqual(summary.gdd_f, expected["gdd_f"])
        self.assertAlmostEqual(summary.gdd_f, 3871.26)
        self.assertAlmostEqual(summary.mean_temp_f, expected["mean_temp_f"])
        self.assertAlmostEqual(summary.mean_temp_f, 68.36)
        self.assertTrue(summary.ndvi_composite_available)
        self.assertEqual(summary.ndvi_scene_count, 9)
        self.assertEqual(summary.ndvi_crop_name, "Soybeans")

        other_field = build_selected_season_summary(
            self.weather, self.ndvi, "ia-r4", 2023
        )
        other_expected = _expected_weather_metrics(self.weather, "ia-r4", 2023)
        self.assertAlmostEqual(
            other_field.precipitation_in, other_expected["precip_in"]
        )
        self.assertNotAlmostEqual(
            other_field.precipitation_in, summary.precipitation_in
        )
        self.assertFalse(other_field.ndvi_composite_available)
        self.assertIsNone(other_field.ndvi_scene_count)

        next_year = build_selected_season_summary(
            self.weather, self.ndvi, "ia-r3", 2024
        )
        self.assertEqual(next_year.weather_days, 214)
        self.assertAlmostEqual(next_year.precipitation_in, 34.24)
        self.assertAlmostEqual(next_year.gdd_f, 5026.86)
        self.assertNotAlmostEqual(next_year.gdd_f, summary.gdd_f)


class Phase2ChartAndMapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase2_fixture_runtime(self.base)
        clear_caches()
        self.boundaries = load_boundaries(self.runtime_root)
        self.coverage = build_coverage_registry(self.runtime_root)

    def tearDown(self) -> None:
        clear_caches()
        self.temp_dir.cleanup()

    def test_crop_and_field_chart_frames_and_specs(self) -> None:
        crop_frame = crop_acreage_frame(self.boundaries)
        self.assertEqual(set(crop_frame["crop"]), {"Corn", "Soybeans"})
        self.assertAlmostEqual(crop_frame["acres"].sum(), 6450.0)
        crop_lookup = crop_frame.set_index("crop")["acres"].to_dict()
        self.assertAlmostEqual(crop_lookup["Corn"], 1910.0)
        self.assertAlmostEqual(crop_lookup["Soybeans"], 4540.0)

        crop_spec = build_crop_acreage_chart(self.boundaries).to_dict()
        self.assertEqual(
            crop_spec["title"]["text"], "2025 crop acreage distribution"
        )
        self.assertEqual(crop_spec["title"]["fontSize"], 17)
        self.assertEqual(crop_spec["title"]["subtitleFontSize"], 12)
        self.assertIn("Acres", crop_spec["encoding"]["theta"]["title"])
        color_encoding = crop_spec["encoding"]["color"]
        self.assertEqual(color_encoding["legend"]["title"], "2025 crop")
        self.assertEqual(color_encoding["scale"]["domain"], ["Corn", "Soybeans"])
        self.assertEqual(
            color_encoding["scale"]["range"],
            [CROP_COLOR_HEX["Corn"], CROP_COLOR_HEX["Soybeans"]],
        )
        tooltip_fields = {
            item["field"] for item in crop_spec["encoding"]["tooltip"]
        }
        self.assertTrue({"crop", "acres", "fields", "share_pct"} <= tooltip_fields)

        field_frame = field_acreage_frame(
            self.boundaries, self.coverage, "ia-r3"
        )
        self.assertEqual(len(field_frame), 10)
        self.assertEqual(set(field_frame["field_id"]), set(EXPECTED_FIELDS))
        self.assertEqual(
            field_frame.loc[field_frame["selected"], "field_id"].tolist(),
            ["ia-r3"],
        )
        self.assertTrue(
            field_frame["acres"].is_monotonic_decreasing
        )
        self.assertAlmostEqual(field_frame["acres"].sum(), 6450.0)
        field_spec = build_field_acreage_chart(
            self.boundaries, self.coverage, "ia-r3"
        ).to_dict()
        self.assertEqual(field_spec["title"]["text"], "Field acreage comparison")
        self.assertEqual(field_spec["title"]["fontSize"], 17)
        self.assertEqual(field_spec["height"], 430)
        self.assertEqual(len(field_spec["layer"]), 2)
        bar_layer = field_spec["layer"][0]
        self.assertEqual(bar_layer["encoding"]["x"]["title"], "Acres")
        self.assertEqual(bar_layer["encoding"]["y"]["title"], "Field")
        self.assertEqual(
            bar_layer["encoding"]["x"]["axis"]["labelFontSize"], 12
        )
        self.assertEqual(
            bar_layer["encoding"]["y"]["axis"]["labelFontSize"], 12
        )
        self.assertEqual(
            bar_layer["encoding"]["color"]["legend"]["title"], "2025 crop"
        )
        self.assertEqual(
            bar_layer["encoding"]["color"]["scale"]["range"],
            [CROP_COLOR_HEX["Corn"], CROP_COLOR_HEX["Soybeans"]],
        )
        self.assertIn("datum.selected", json.dumps(bar_layer["encoding"]["opacity"]))
        self.assertIn("datum.selected", json.dumps(bar_layer["encoding"]["stroke"]))

    def test_pydeck_map_has_all_actual_boundaries_and_selection_emphasis(self) -> None:
        deck = build_field_map_deck(
            self.boundaries, self.coverage, "ia-r3"
        )
        spec = json.loads(deck.to_json())
        layers = {layer["id"]: layer for layer in spec["layers"]}

        base_layer = layers["field-boundaries"]
        self.assertEqual(base_layer["@@type"], "GeoJsonLayer")
        self.assertTrue(base_layer["pickable"])
        features = base_layer["data"]["features"]
        self.assertEqual(len(features), 10)
        self.assertEqual(
            {feature["properties"]["field_id"] for feature in features},
            set(EXPECTED_FIELDS),
        )
        for feature in features:
            self.assertEqual(feature["geometry"]["type"], "Polygon")
            for ring in feature["geometry"]["coordinates"]:
                for longitude, latitude, *_ in ring:
                    self.assertAlmostEqual(longitude, -94.1, delta=0.5)
                    self.assertAlmostEqual(latitude, 43.15, delta=0.5)
            properties = feature["properties"]
            self.assertIn(properties["crop_2025"], ("Corn", "Soybeans"))
            self.assertIn("coverage_label", properties)
            self.assertIn("area_acres_display", properties)
            self.assertTrue(
                {"soil_status", "terrain_status", "ndvi_composite_status"}
                <= set(properties)
            )

        selected_base = [
            feature
            for feature in features
            if feature["properties"]["is_selected"]
        ]
        self.assertEqual(len(selected_base), 1)
        self.assertEqual(selected_base[0]["properties"]["field_id"], "ia-r3")
        selected_fill = selected_base[0]["properties"]["fill_color"]
        other_fill = next(
            feature["properties"]["fill_color"]
            for feature in features
            if not feature["properties"]["is_selected"]
        )
        self.assertGreater(selected_fill[3], other_fill[3])
        for feature in features:
            crop = feature["properties"]["crop_2025"]
            expected_rgb = {
                "Corn": (245, 158, 11),
                "Soybeans": (34, 197, 94),
            }[crop]
            self.assertEqual(tuple(feature["properties"]["fill_color"][:3]), expected_rgb)

        for layer_id in ("selected-field-halo", "selected-field-outline"):
            layer_features = layers[layer_id]["data"]["features"]
            self.assertEqual(len(layer_features), 1)
            self.assertEqual(
                layer_features[0]["properties"]["field_id"], "ia-r3"
            )
            self.assertFalse(layers[layer_id]["filled"])
            self.assertTrue(layers[layer_id]["stroked"])

        labels = layers["field-labels"]["data"]
        selected_label = layers["selected-field-label"]["data"]
        self.assertEqual(len(labels), 9)
        self.assertEqual([item["field_id"] for item in selected_label], ["ia-r3"])
        self.assertEqual(layers["field-labels"]["getText"], "@@=field_id")

        self.assertIn(
            spec["mapProvider"], ("carto", "mapbox", "maplibre")
        )
        map_style = spec["mapStyle"]
        self.assertTrue(
            "carto" in map_style
            or "satellite" in map_style
            or "arcgis" in map_style
        )
        view = spec["initialViewState"]
        scope = map_scope(self.boundaries)
        self.assertAlmostEqual(view["latitude"], scope["center_latitude"])
        self.assertAlmostEqual(view["longitude"], scope["center_longitude"])
        self.assertGreater(view["zoom"], 0)
        self.assertTrue(base_layer["lineWidthUnits"] == "pixels")
        self.assertEqual(
            layers["selected-field-outline"]["lineWidthUnits"], "pixels"
        )
        self.assertEqual(
            layers["selected-field-halo"]["getLineColor"], [15, 23, 42, 235]
        )
        self.assertEqual(
            layers["selected-field-outline"]["getLineColor"], [253, 224, 71, 255]
        )

        placeholders = set(
            re.findall(r"\{([a-zA-Z0-9_]+)\}", FIELD_MAP_TOOLTIP["html"])
        )
        self.assertTrue(
            {
                "field_id",
                "crop_2025",
                "area_acres_display",
                "coverage_label",
                "soil_status",
                "terrain_status",
                "ndvi_composite_status",
                "ndvi_observations_status",
            }
            <= placeholders
        )
        self.assertTrue(placeholders <= set(features[0]["properties"]))

        changed = build_field_map_deck(
            self.boundaries, self.coverage, "ia-r4"
        )
        changed_spec = json.loads(changed.to_json())
        changed_layers = {layer["id"]: layer for layer in changed_spec["layers"]}
        self.assertEqual(
            [
                feature["properties"]["field_id"]
                for feature in changed_layers["selected-field-outline"]["data"][
                    "features"
                ]
            ],
            ["ia-r4"],
        )

    def test_map_scope_uses_actual_boundaries_and_fits_all_polygons(self) -> None:
        scope = map_scope(self.boundaries)
        longitudes: list[float] = []
        latitudes: list[float] = []
        for geometry in self.boundaries["geometry"]:
            for ring in geometry["coordinates"]:
                for longitude, latitude, *_ in ring:
                    longitudes.append(float(longitude))
                    latitudes.append(float(latitude))
        self.assertAlmostEqual(scope["min_longitude"], min(longitudes))
        self.assertAlmostEqual(scope["max_longitude"], max(longitudes))
        self.assertAlmostEqual(scope["min_latitude"], min(latitudes))
        self.assertAlmostEqual(scope["max_latitude"], max(latitudes))
        self.assertAlmostEqual(
            scope["center_longitude"], (min(longitudes) + max(longitudes)) / 2.0
        )
        self.assertAlmostEqual(
            scope["center_latitude"], (min(latitudes) + max(latitudes)) / 2.0
        )

        width_px = 820.0
        height_px = 680.0
        zoom = recommended_map_zoom(
            scope, width_px=width_px, height_px=height_px
        )
        world_px = 512.0 * (2.0**zoom)

        def mercator_x(longitude: float) -> float:
            return (longitude + 180.0) / 360.0

        def mercator_y(latitude: float) -> float:
            sin_lat = math.sin(math.radians(latitude))
            return 0.5 - math.log((1.0 + sin_lat) / (1.0 - sin_lat)) / (
                4.0 * math.pi
            )

        center_x = mercator_x(scope["center_longitude"]) * world_px
        center_y = mercator_y(scope["center_latitude"]) * world_px
        for longitude in longitudes:
            px = mercator_x(longitude) * world_px - center_x + width_px / 2.0
            self.assertGreaterEqual(px, 0.0)
            self.assertLessEqual(px, width_px)
        for latitude in latitudes:
            py = mercator_y(latitude) * world_px - center_y + height_px / 2.0
            self.assertGreaterEqual(py, 0.0)
            self.assertLessEqual(py, height_px)


class Phase2AppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase2_fixture_runtime(self.base)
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

    def _all_text(self) -> str:
        parts = [
            item.value
            for collection in (
                self.at.title,
                self.at.subheader,
                self.at.markdown,
                self.at.caption,
                self.at.metric,
            )
            for item in collection
            if getattr(item, "value", None) is not None
        ]
        for metric in self.at.metric:
            parts.append(metric.label)
            parts.append(str(metric.value))
        return "\n".join(str(part) for part in parts)

    def test_default_dashboard_renders_overview_map_and_shared_state(self) -> None:
        self.assertEqual(len(self.at.exception), 0)
        selectboxes = list(self.at.sidebar.selectbox)
        self.assertEqual(
            [item.label for item in selectboxes],
            ["Farm", "Field", "Growing-season year"],
        )
        self.assertEqual(selectboxes[0].value, "Iowa Demo Farm")
        self.assertEqual(selectboxes[1].value, DEFAULT_FIELD_ID)
        self.assertEqual(selectboxes[2].value, DEFAULT_GROWING_YEAR)

        selection = self.at.session_state[SELECTION_STATE_KEY]
        self.assertIsInstance(selection, DashboardSelection)
        self.assertEqual(
            (selection.farm_name, selection.field_id, selection.year),
            ("Iowa Demo Farm", "ia-r3", 2023),
        )

        metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(metrics["Total farm acreage"], "6,450.0 ac")
        self.assertEqual(metrics["Fields"], "10")
        self.assertEqual(metrics["2025 Corn acreage"], "1,910.0 ac")
        self.assertEqual(metrics["2025 Soybean acreage"], "4,540.0 ac")
        self.assertEqual(metrics["Soil-data coverage"], "3 / 10 fields")
        self.assertEqual(metrics["Selected field · ia-r3"], "620.0 ac")
        self.assertEqual(metrics["2023 growing-season GDD"], "3,871 °F-days")
        self.assertEqual(metrics["2023 growing-season precipitation"], "23.54 in")
        self.assertEqual(metrics["Soil organic matter"], "7.0%")
        self.assertEqual(metrics["2023 NDVI composite"], "9 scenes")

        text = self._all_text()
        self.assertIn("Farm overview", text)
        self.assertIn("selected field is fully opaque", text)
        self.assertEqual([s.value for s in self.at.subheader], ["Farm overview"])
        self.assertEqual(len(self.at.get("vega_lite_chart")), 2)
        self.assertEqual(len(self.at.get("deck_gl_json_chart")), 0)

        style_markdown = next(
            item.value
            for item in self.at.markdown
            if "clamp(1.05rem" in item.value
        )
        self.assertIn(".st-key-map-layout", style_markdown)
        self.assertIn("overflow-wrap: anywhere", style_markdown)
        self.assertIn("@media (max-width: 1150px)", style_markdown)

        chart_specs = [
            json.loads(item.proto.spec)
            for item in self.at.get("vega_lite_chart")
        ]
        titles = {spec.get("title", {}).get("text") for spec in chart_specs}
        self.assertEqual(
            titles,
            {"2025 crop acreage distribution", "Field acreage comparison"},
        )

        # Phase 5 lazy navigation: Field Map renders only when selected.
        views = self.at.radio[0]
        self.assertEqual(
            views.options,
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
        views.set_value("Field Map").run()
        self.assertEqual(len(self.at.exception), 0)
        self.assertEqual(
            [s.value for s in self.at.subheader], ["Interactive field map"]
        )
        map_text = self._all_text()
        self.assertIn("Selected field detail", map_text)
        self.assertIn("Data-coverage tier", map_text)
        self.assertIn("Rich + observations", map_text)
        selection = self.at.session_state[SELECTION_STATE_KEY]
        self.assertEqual(
            (selection.farm_name, selection.field_id, selection.year),
            ("Iowa Demo Farm", "ia-r3", 2023),
        )
        detail_markdown = next(
            item.value
            for item in self.at.markdown
            if '<div class="field-detail">' in item.value
        )
        self.assertIn("detail-meta", detail_markdown)
        self.assertIn("status-pill available", detail_markdown)
        self.assertIn("Rich + observations", detail_markdown)

        decks = self.at.get("deck_gl_json_chart")
        self.assertEqual(len(decks), 1)
        deck_proto = decks[0].proto
        deck_spec = json.loads(deck_proto.json)
        base_layer = next(
            layer
            for layer in deck_spec["layers"]
            if layer["id"] == "field-boundaries"
        )
        self.assertEqual(len(base_layer["data"]["features"]), 10)
        selected_outline = next(
            layer
            for layer in deck_spec["layers"]
            if layer["id"] == "selected-field-outline"
        )
        self.assertEqual(
            selected_outline["data"]["features"][0]["properties"]["field_id"],
            "ia-r3",
        )
        self.assertIn("{field_id}", deck_proto.tooltip)
        self.assertIn("{coverage_label}", deck_proto.tooltip)

    def test_field_and_year_selection_rerun_without_missing_data_substitution(
        self,
    ) -> None:
        field_select = next(
            item for item in self.at.sidebar.selectbox if item.label == "Field"
        )
        field_select.set_value("ia-r4").run()
        self.assertEqual(len(self.at.exception), 0)
        selection = self.at.session_state[SELECTION_STATE_KEY]
        self.assertEqual(selection.field_id, "ia-r4")
        self.assertEqual(selection.year, 2023)

        metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(metrics["Selected field · ia-r4"], "630.0 ac")
        self.assertEqual(metrics["Soil organic matter"], "Not available")
        self.assertEqual(metrics["Soil pH"], "Not available")
        self.assertEqual(metrics["2023 NDVI composite"], "Not available")
        self.assertEqual(metrics["Terrain median slope"], "Not available")
        # The map/detail panel is the Field Map view in Phase 5.
        self.at.radio[0].set_value("Field Map").run()
        self.assertEqual(len(self.at.exception), 0)
        text = self._all_text()
        self.assertIn("No soil summary for this field; no farm average substituted", text)
        self.assertIn(
            "No terrain summary for this field; no farm average substituted", text
        )
        self.assertIn(
            "No NDVI composite for this field; no farm average substituted", text
        )
        self.assertNotIn("6.0%", text)
        self.assertNotIn("6.60", text)
        detail_markdown = next(
            item.value
            for item in self.at.markdown
            if '<div class="field-detail">' in item.value
        )
        self.assertIn("status-pill missing", detail_markdown)
        self.assertNotIn("status-pill available", detail_markdown)

        decks = self.at.get("deck_gl_json_chart")
        deck_spec = json.loads(decks[0].proto.json)
        base_layer = next(
            layer for layer in deck_spec["layers"] if layer["id"] == "field-boundaries"
        )
        selected_ids = [
            feature["properties"]["field_id"]
            for feature in base_layer["data"]["features"]
            if feature["properties"]["is_selected"]
        ]
        self.assertEqual(selected_ids, ["ia-r4"])

        year_select = next(
            item
            for item in self.at.sidebar.selectbox
            if item.label == "Growing-season year"
        )
        year_select.set_value(2024).run()
        self.assertEqual(len(self.at.exception), 0)
        selection = self.at.session_state[SELECTION_STATE_KEY]
        self.assertEqual((selection.field_id, selection.year), ("ia-r4", 2024))
        self.assertEqual(selection.farm_name, "Iowa Demo Farm")
        # Return to Overview to verify the selected-year overview metrics.
        self.at.radio[0].set_value("Overview").run()
        self.assertEqual(len(self.at.exception), 0)
        year_metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertIn("2024 growing-season GDD", year_metrics)
        self.assertEqual(
            year_metrics["2024 growing-season precipitation"], "35.31 in"
        )
        self.assertEqual(
            year_metrics["Selected field · ia-r4"], "630.0 ac"
        )

        field_select = next(
            item for item in self.at.sidebar.selectbox if item.label == "Field"
        )
        field_select.set_value("ia-r3").run()
        self.assertEqual(len(self.at.exception), 0)
        selection = self.at.session_state[SELECTION_STATE_KEY]
        self.assertEqual((selection.field_id, selection.year), ("ia-r3", 2024))
        metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(metrics["2024 NDVI composite"], "8 scenes")


class Phase2RuntimeDataValidationTests(unittest.TestCase):
    @unittest.skipUnless(
        (DEFAULT_DATA_ROOT / "data-pipeline").is_dir(),
        "default runtime data root is not available",
    )
    def test_real_runtime_totals_and_ia_r3_season_metrics(self) -> None:
        runtime_root = DEFAULT_DATA_ROOT / "data-pipeline"
        clear_caches()
        try:
            boundaries = load_boundaries(runtime_root)
            weather = load_weather(runtime_root)
            coverage = build_coverage_registry(runtime_root)
            overview = build_farm_overview(boundaries, coverage, weather)
            self.assertEqual(overview.total_fields, 10)
            self.assertAlmostEqual(overview.total_acres, 6409.2)
            self.assertAlmostEqual(overview.crop_acres["Corn"], 1959.0)
            self.assertAlmostEqual(overview.crop_acres["Soybeans"], 4450.2)
            self.assertEqual(overview.crop_fields, {"Corn": 3, "Soybeans": 7})
            self.assertEqual(overview.soil_fields, 3)
            self.assertAlmostEqual(overview.soil_acres, 2266.2)

            ndvi = load_ndvi_yearly_summary(runtime_root)
            summary = build_selected_season_summary(
                weather, ndvi, "ia-r3", 2023
            )
            a3_summary = pd.read_csv(
                runtime_root
                / "eda"
                / "assignment-3-phase1"
                / "tables"
                / "season_year_summary.csv"
            )
            row = a3_summary.loc[lambda frame: frame["year"].eq(2023)].iloc[0]
            self.assertEqual(summary.weather_days, int(row["weather_days"]))
            self.assertAlmostEqual(
                summary.precipitation_in, float(row["precip_in_total"])
            )
            self.assertAlmostEqual(summary.gdd_f, float(row["gdd_f_season_total"]))
            self.assertAlmostEqual(
                summary.mean_temp_f, float(row["temp_mean_f_season"])
            )
            self.assertAlmostEqual(summary.max_temp_f, float(row["temp_max_f"]))
            self.assertAlmostEqual(summary.min_temp_f, float(row["temp_min_f"]))
        finally:
            clear_caches()


if __name__ == "__main__":
    unittest.main()
