from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from build_integrated_dataset import build
from row_crop_dashboard import follow_up_cues, render_map, selected_metric_frame


class IntegrationTests(unittest.TestCase):
    def test_build_writes_compact_outputs_and_preserves_nulls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data-pipeline"
            grower = root / "growers" / "sample-grower"
            farm = grower / "farms" / "sample-farm"
            (farm / "boundary").mkdir(parents=True)
            (farm / "derived" / "tables").mkdir(parents=True)
            (farm / "boundary" / "field_boundaries.geojson").write_text(json.dumps({
                "type": "FeatureCollection",
                "features": [{
                    "type": "Feature",
                    "properties": {"field_id": "sample-1", "area_acres": 10.0, "area_ha_est": 4.0, "crop": "Corn", "state": "IL", "county": "Test", "year": "2023"},
                    "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}
                }]
            }))
            (farm / "derived" / "tables" / "sample_ssurgo_summary.csv").write_text(
                "field_id,avg_om_pct,avg_ph,total_aws_inches,avg_cec,soil_source\nsample-1,3.0,6.5,3.0,15,ssurgo\n"
            )
            out = build("sample-grower", root)
            self.assertTrue((out / "field_summary.csv").is_file())
            self.assertTrue((out / "field_year.csv").is_file())
            self.assertTrue((out / "weather_monthly.csv").is_file())
            self.assertTrue((out / "manifest.json").is_file())
            import pandas as pd
            data = pd.read_csv(out / "field_summary.csv")
            self.assertEqual(len(data), 1)
            self.assertTrue(0 <= data.loc[0, "soil_health_score"] <= 100)
            self.assertTrue(pd.isna(data.loc[0, "ndvi_year_count"]) is False)
            self.assertEqual(data.loc[0, "ndvi_year_count"], 0)

    def test_build_writes_masked_seasonal_ndvi_and_preserves_no_coverage(self) -> None:
        import numpy as np
        import pandas as pd
        import rasterio
        from rasterio.transform import from_origin

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data-pipeline"
            farm = root / "growers" / "sample-grower" / "farms" / "sample-farm"
            (farm / "boundary").mkdir(parents=True)
            (farm / "fields" / "sample-1" / "satellite" / "sentinel" / "2023").mkdir(parents=True)
            (farm / "fields" / "sample-2" / "satellite").mkdir(parents=True)
            feature = {
                "type": "Feature",
                "properties": {"field_id": "sample-1", "area_acres": 10.0, "crop": "Corn"},
                "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 2], [0, 2], [0, 0]]]},
            }
            no_scene_feature = {
                "type": "Feature",
                "properties": {"field_id": "sample-2", "area_acres": 10.0, "crop": "Soybeans"},
                "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 2], [0, 2], [0, 0]]]},
            }
            (farm / "boundary" / "field_boundaries.geojson").write_text(json.dumps({
                "type": "FeatureCollection", "features": [feature, no_scene_feature],
            }))

            scene_root = farm / "fields" / "sample-1" / "satellite" / "sentinel" / "2023"
            scenes = {
                "sentinel_20230331": np.full((2, 2), 0.0, dtype="float32"),
                "sentinel_20230401": np.array([[0.1, 0.95], [0.3, 0.95]], dtype="float32"),
                "sentinel_20231031": np.array([[0.5, 0.99], [0.7, 0.99]], dtype="float32"),
                "sentinel_20231101": np.full((2, 2), 1.0, dtype="float32"),
            }
            for name, pixels in scenes.items():
                directory = scene_root / name
                directory.mkdir(parents=True)
                with rasterio.open(
                    directory / f"{name}_ndvi.tif", "w", driver="GTiff",
                    height=2, width=2, count=1, dtype="float32", crs="EPSG:4326",
                    transform=from_origin(0, 2, 1, 1), nodata=-9999,
                ) as dst:
                    dst.write(pixels, 1)

            out = build("sample-grower", root)
            year_data = pd.read_csv(out / "field_year.csv").set_index("field_id")
            field_data = pd.read_csv(out / "field_summary.csv").set_index("field_id")

        seasonal = year_data.loc["sample-1"]
        self.assertAlmostEqual(seasonal.seasonal_mean_ndvi, 0.4)
        self.assertAlmostEqual(seasonal.seasonal_min_ndvi, 0.1)
        self.assertAlmostEqual(seasonal.seasonal_max_ndvi, 0.7)
        self.assertEqual(seasonal.seasonal_scene_count, 2)
        self.assertEqual(seasonal.seasonal_pixel_count, 4)
        self.assertIn("April 1–October 31", seasonal.seasonal_ndvi_source)
        self.assertTrue(pd.isna(year_data.loc["sample-2", "seasonal_mean_ndvi"]))
        self.assertTrue(pd.isna(year_data.loc["sample-2", "seasonal_min_ndvi"]))
        self.assertEqual(year_data.loc["sample-2", "seasonal_scene_count"], 0)
        self.assertEqual(field_data.loc["sample-1", "seasonal_ndvi_year_count"], 1)
        self.assertEqual(field_data.loc["sample-2", "seasonal_ndvi_year_count"], 0)

    def test_runtime_inputs_are_required_and_absolute(self) -> None:
        from build_integrated_dataset import get_runtime_root
        previous = os.environ.get("DATA_PIPELINE_DATA_ROOT")
        try:
            os.environ.pop("DATA_PIPELINE_DATA_ROOT", None)
            with self.assertRaises(SystemExit):
                get_runtime_root()
            os.environ["DATA_PIPELINE_DATA_ROOT"] = "relative/path"
            with self.assertRaises(SystemExit):
                get_runtime_root()
        finally:
            if previous is None:
                os.environ.pop("DATA_PIPELINE_DATA_ROOT", None)
            else:
                os.environ["DATA_PIPELINE_DATA_ROOT"] = previous

    def test_build_merges_per_field_soil_summaries_with_farm_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data-pipeline"
            grower = root / "growers" / "sample-grower"
            farm = grower / "farms" / "sample-farm"
            (farm / "boundary").mkdir(parents=True)
            (farm / "derived" / "tables").mkdir(parents=True)
            features = []
            for field_id in ("sample-1", "sample-2"):
                features.append({
                    "type": "Feature",
                    "properties": {"field_id": field_id, "area_acres": 10.0, "crop": "Corn"},
                    "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]},
                })
            (farm / "boundary" / "field_boundaries.geojson").write_text(json.dumps({
                "type": "FeatureCollection", "features": features,
            }))
            (farm / "derived" / "tables" / "sample_ssurgo_summary.csv").write_text(
                "field_id,avg_om_pct,avg_ph,total_aws_inches,avg_cec,soil_source\n"
                "sample-1,3.0,6.5,3.0,15,ssurgo\n"
            )
            field_soil = farm / "fields" / "sample-2" / "soil"
            field_soil.mkdir(parents=True)
            (field_soil / "ssurgo_summary.csv").write_text(
                "field_id,avg_om_pct,avg_ph,total_aws_inches,avg_cec,soil_source\n"
                "sample-2,2.0,6.4,2.0,12,ssurgo\n"
            )

            out = build("sample-grower", root)
            import pandas as pd
            data = pd.read_csv(out / "field_summary.csv").set_index("field_id")
            self.assertEqual(len(data), 2)
            self.assertTrue(data.loc["sample-1", "soil_health_score"] > 0)
            self.assertTrue(data.loc["sample-2", "soil_health_score"] > 0)
            manifest = json.loads((out / "manifest.json").read_text())
            self.assertTrue(any("sample-2/soil/ssurgo_summary.csv" in p for p in manifest["inputs_sha256"]))

    def test_build_keeps_soilgrids_separate_from_ssurgo_score(self) -> None:
        import pandas as pd

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data-pipeline"
            grower = root / "growers" / "sample-grower"
            farm = grower / "farms" / "sample-farm"
            (farm / "boundary").mkdir(parents=True)
            (farm / "boundary" / "field_boundaries.geojson").write_text(json.dumps({
                "type": "FeatureCollection",
                "features": [{
                    "type": "Feature",
                    "properties": {"field_id": "sample-1", "area_acres": 10.0},
                    "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]},
                }],
            }))
            soilgrids = root / "shared" / "soilgrids" / "tables" / "soilgrids_field_stats.parquet"
            soilgrids.parent.mkdir(parents=True)
            pd.DataFrame([
                {"field_id": "sample-1", "band": "phh2o", "depth": "0-5cm", "mean": 6.1},
                {"field_id": "sample-1", "band": "soc", "depth": "0-5cm", "mean": 30.0},
                {"field_id": "sample-1", "band": "phh2o", "depth": "5-15cm", "mean": 6.4},
            ]).to_parquet(soilgrids, index=False)

            out = build("sample-grower", root)
            data = pd.read_csv(out / "field_summary.csv").iloc[0]
            self.assertEqual(data["soilgrids_ph_0_5cm"], 6.1)
            self.assertEqual(data["soilgrids_soc_0_5cm"], 30.0)
            self.assertTrue(pd.isna(data["avg_ph"]))
            self.assertTrue(pd.isna(data["soil_health_score"]))
            self.assertEqual(data["soilgrids_property_count"], 2)
            manifest = json.loads((out / "manifest.json").read_text())
            self.assertEqual(manifest["fields_with_soilgrids"], 1)

    def test_map_and_field_filter_keep_matching_geometry_only(self) -> None:
        import pandas as pd
        fields = pd.DataFrame([
            {"field_id": "one", "crop": "Corn", "area_acres": 10, "soil_health_score": 75, "avg_ph": 6.5, "avg_om_pct": 3.0, "data_status": "Complete"}
        ])
        years = pd.DataFrame([{
            "field_id": "one", "year": 2023, "seasonal_mean_ndvi": 0.6,
            "seasonal_min_ndvi": 0.2, "seasonal_max_ndvi": 0.9,
        }])
        geojson = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"field_id": "one"}, "geometry": {"type": "Polygon", "coordinates": [[[0,0],[1,0],[1,1],[0,0]]] }},
            {"type": "Feature", "properties": {"field_id": "two"}, "geometry": {"type": "Polygon", "coordinates": [[[2,0],[3,0],[3,1],[2,0]]] }},
        ]}
        view = selected_metric_frame(fields, years, 2023, "seasonal_mean_ndvi")
        fig = render_map(view, geojson, "seasonal_mean_ndvi")
        self.assertEqual(list(fig.data[0].locations), ["one"])
        self.assertEqual(len(fig.data[0].geojson["features"]), 1)
        self.assertIn("Seasonal min NDVI", fig.data[0].hovertemplate)
        self.assertIn("Seasonal max NDVI", fig.data[0].hovertemplate)
        self.assertEqual(list(fig.data[0].customdata[0][7:9]), [0.2, 0.9])
        self.assertAlmostEqual(fig.layout.map.center.lon, 0.5)
        self.assertAlmostEqual(fig.layout.map.center.lat, 0.5)
        self.assertGreater(fig.layout.map.zoom, 3)
        self.assertEqual(follow_up_cues(fields).iloc[0], "No single-metric flag")

    def test_map_uses_selected_year_metric_and_marks_missing_fields_neutral(self) -> None:
        import pandas as pd
        from row_crop_dashboard import render_map, selected_metric_frame

        fields = pd.DataFrame([
            {"field_id": "one", "farm_slug": "farm", "seasonal_mean_ndvi": 0.1, "area_acres": 10},
            {"field_id": "two", "farm_slug": "farm", "seasonal_mean_ndvi": 0.8, "area_acres": 20},
        ])
        years = pd.DataFrame([
            {"field_id": "one", "year": 2022, "seasonal_mean_ndvi": 0.42, "seasonal_min_ndvi": 0.1, "seasonal_max_ndvi": 0.8},
            {"field_id": "two", "year": 2022, "seasonal_mean_ndvi": None, "seasonal_min_ndvi": None, "seasonal_max_ndvi": None},
        ])
        geojson = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"field_id": fid}, "geometry": {"type": "Polygon", "coordinates": [[[x, 0], [x + 1, 0], [x + 1, 1], [x, 0]]]}}
            for fid, x in [("one", 0), ("two", 2)]
        ]}

        selected = selected_metric_frame(fields, years, 2022, "seasonal_mean_ndvi")
        self.assertAlmostEqual(selected.loc[selected.field_id == "one", "seasonal_mean_ndvi"].iloc[0], 0.42)
        self.assertAlmostEqual(selected.loc[selected.field_id == "one", "seasonal_min_ndvi"].iloc[0], 0.1)
        self.assertAlmostEqual(selected.loc[selected.field_id == "one", "seasonal_max_ndvi"].iloc[0], 0.8)
        self.assertTrue(pd.isna(selected.loc[selected.field_id == "two", "seasonal_mean_ndvi"].iloc[0]))
        fig = render_map(selected, geojson, "seasonal_mean_ndvi")
        self.assertEqual(list(fig.data[0].locations), ["one"])
        self.assertEqual(list(fig.data[0].z), [0.42])
        self.assertEqual(list(fig.data[1].locations), ["two"])
        self.assertFalse(fig.data[1].showscale)
        self.assertIn("unavailable", fig.data[1].hovertemplate)

    def test_seasonal_ndvi_grid_map_shows_cell_values_and_field_boundaries(self) -> None:
        import pandas as pd
        from row_crop_dashboard import render_seasonal_ndvi_grid_map

        grid = pd.DataFrame([
            {"field_id": "one", "longitude": -90.0, "latitude": 40.0,
             "seasonal_mean_ndvi": 0.35, "pixel_observation_count": 12,
             "scene_count": 3, "grid_x": 1, "grid_y": 2},
            {"field_id": "two", "longitude": -89.0, "latitude": 40.0,
             "seasonal_mean_ndvi": 0.72, "pixel_observation_count": 8,
             "scene_count": 2, "grid_x": 3, "grid_y": 2},
        ])
        geojson = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"field_id": fid},
             "geometry": {"type": "Polygon", "coordinates": [[[x, 0], [x + 1, 0], [x + 1, 1], [x, 0]]]}}
            for fid, x in [("one", 0), ("two", 2)]
        ]}

        fig = render_seasonal_ndvi_grid_map(grid, geojson, grid_size_m=250, field_ids=["one"])

        self.assertEqual(len(fig.data), 2)
        self.assertEqual(fig.data[0].name, "Seasonal NDVI grid")
        self.assertEqual(list(fig.data[0].z), [0.35])
        self.assertEqual(list(fig.data[0].customdata[0]), ["one", 12, 3])
        self.assertIn("Seasonal grid mean NDVI", fig.data[0].hovertemplate)
        self.assertEqual(fig.data[1].name, "Field boundaries")
        self.assertTrue(all(value is None for value in fig.data[1].lon if value is None))
        self.assertIn(0, fig.data[1].lon)
        self.assertNotIn(2, fig.data[1].lon)

    def test_seasonal_ndvi_label_and_monthly_weather_share_fixed_window(self) -> None:
        import pandas as pd
        from row_crop_dashboard import metric_label, seasonal_monthly_weather

        self.assertEqual(metric_label("seasonal_mean_ndvi"), "Seasonal mean NDVI")
        monthly = pd.DataFrame([
            {"field_id": field_id, "year": year, "month": month, "PRECTOTCORR": 1.0}
            for field_id, year, month in [
                ("one", 2022, 7), ("one", 2023, 3), ("one", 2023, 4),
                ("one", 2023, 10), ("one", 2023, 11), ("two", 2023, 6),
            ]
        ])

        result = seasonal_monthly_weather(monthly, ["one"], 2023)
        self.assertEqual(list(result.month), [4, 10])
        self.assertEqual(set(result.field_id), {"one"})

    def test_selection_coverage_and_field_selector_labels(self) -> None:
        import pandas as pd
        from row_crop_dashboard import field_option_label, selection_coverage

        fields = pd.DataFrame([
            {"field_id": "north", "soil_health_score": 72.0},
            {"field_id": "south", "soil_health_score": None},
        ])
        seasonal = pd.DataFrame([
            {"field_id": "north", "seasonal_mean_ndvi": 0.6, "seasonal_scene_count": 8},
            {"field_id": "south", "seasonal_mean_ndvi": None, "seasonal_scene_count": 0},
        ])
        monthly = pd.DataFrame([
            {"field_id": "north", "year": 2023, "month": 4, "PRECTOTCORR": 55.0},
            {"field_id": "north", "year": 2023, "month": 11, "PRECTOTCORR": 90.0},
            {"field_id": "south", "year": 2023, "month": 6, "PRECTOTCORR": None},
        ])

        coverage = selection_coverage(fields, seasonal, monthly, 2023)
        self.assertEqual(coverage, {
            "field_count": 2,
            "seasonal_ndvi_fields": 1,
            "weather_fields": 1,
            "soil_score_fields": 1,
            "seasonal_scene_count": 8,
        })
        self.assertEqual(field_option_label("north", "Corn", 412.3), "north · Corn · 412 ac")
        self.assertEqual(field_option_label("south", None, None), "south · Crop unavailable · —")

    def test_plotly_theme_uses_readable_dashboard_contrast(self) -> None:
        import plotly.io as pio
        from row_crop_dashboard import configure_plotly_theme

        configure_plotly_theme()
        template = pio.templates["row_crop_intelligence"]
        self.assertEqual(template.layout.font.family, "DM Sans, sans-serif")
        self.assertEqual(template.layout.font.color, "#263a30")
        self.assertEqual(template.layout.hoverlabel.bgcolor, "#ffffff")

    def test_map_interaction_config_enables_zoom_and_reset_controls(self) -> None:
        from row_crop_dashboard import map_interaction_config

        config = map_interaction_config()
        self.assertTrue(config["scrollZoom"])
        self.assertTrue(config["displayModeBar"])
        self.assertEqual(config["doubleClick"], "reset")

    def test_water_balance_applies_season_window_and_storage_limits(self) -> None:
        import numpy as np
        import pandas as pd
        from row_crop_dashboard import simulate_field_water_balance, water_balance_summary

        dates = pd.date_range("2023-01-01", "2024-01-01", freq="D")
        weather = pd.DataFrame({
            "field_id": "field-a",
            "date": dates,
            "PRECTOTCORR": 0.0,
            "T2M": 22.0,
            "T2M_MAX": 28.0,
            "T2M_MIN": 16.0,
            "RH2M": 60.0,
            "WS10M": 2.5,
            "ALLSKY_SFC_SW_DWN": 20.0,
        })
        weather.loc[weather.date.eq(pd.Timestamp("2023-04-01")), "PRECTOTCORR"] = 100.0
        weather.loc[weather.date.eq(pd.Timestamp("2023-10-31")), "PRECTOTCORR"] = 20.0

        daily = simulate_field_water_balance(weather, 2.0, "Corn", latitude=42.0, year=2023)
        summary = water_balance_summary(daily)

        self.assertEqual(len(daily), 214)
        self.assertEqual(daily.date.min(), pd.Timestamp("2023-04-01"))
        self.assertEqual(daily.date.max(), pd.Timestamp("2023-10-31"))
        self.assertTrue(daily.storage_mm.between(0, 2.0 * 25.4).all())
        self.assertGreater(daily.drainage_mm.max(), 0)
        self.assertTrue(summary["complete_season"])
        self.assertEqual(summary["valid_days"], 214)
        self.assertAlmostEqual(summary["seasonal_precip_mm"], 120.0)
        self.assertGreater(summary["seasonal_etc_mm"], 0)

    def test_water_balance_missing_day_keeps_later_bucket_state_unavailable(self) -> None:
        import numpy as np
        import pandas as pd
        from row_crop_dashboard import simulate_field_water_balance, water_balance_summary

        dates = pd.date_range("2024-04-01", "2024-10-31", freq="D")
        weather = pd.DataFrame({
            "date": dates,
            "PRECTOTCORR": 2.0,
            "T2M": 20.0,
            "T2M_MAX": 25.0,
            "T2M_MIN": 15.0,
            "RH2M": 60.0,
            "WS10M": 2.0,
            "ALLSKY_SFC_SW_DWN": 18.0,
        })
        missing_date = pd.Timestamp("2024-06-15")
        weather.loc[weather.date.eq(missing_date), "PRECTOTCORR"] = np.nan

        daily = simulate_field_water_balance(weather, 3.0, "Soybeans", year=2024)
        missing_index = daily.index[daily.date.eq(missing_date)][0]
        summary = water_balance_summary(daily)

        self.assertTrue(daily.loc[missing_index:, "storage_mm"].isna().all())
        self.assertFalse(summary["complete_season"])
        self.assertTrue(np.isnan(summary["seasonal_deficit_mm"]))
        self.assertEqual(summary["valid_days"], missing_index)
        self.assertEqual(summary["missing_days"], 214 - missing_index)

    def test_water_balance_rejects_missing_soil_and_unsupported_crop(self) -> None:
        import pandas as pd
        from row_crop_dashboard import simulate_field_water_balance

        weather = pd.DataFrame({
            "date": pd.date_range("2023-04-01", periods=2, freq="D"),
            "PRECTOTCORR": [1.0, 1.0],
            "T2M": [20.0, 20.0],
            "T2M_MAX": [25.0, 25.0],
            "T2M_MIN": [15.0, 15.0],
            "RH2M": [60.0, 60.0],
            "WS10M": [2.0, 2.0],
            "ALLSKY_SFC_SW_DWN": [18.0, 18.0],
        })

        self.assertTrue(simulate_field_water_balance(weather, None, "Corn", year=2023).empty)
        unsupported = simulate_field_water_balance(weather, 2.0, "Wheat", year=2023)
        self.assertTrue(unsupported.empty)

    def test_fao56_penman_monteith_reference_et_uses_required_inputs(self) -> None:
        import numpy as np
        import pandas as pd
        from row_crop_dashboard import reference_et0_fao56_penman_monteith

        weather = pd.DataFrame([{
            "date": "2023-07-15",
            "latitude": 42.0,
            "T2M": 20.0,
            "T2M_MAX": 25.0,
            "T2M_MIN": 15.0,
            "RH2M": 60.0,
            "WS10M": 2.0,
            "ALLSKY_SFC_SW_DWN": 18.0,
        }])
        et0 = reference_et0_fao56_penman_monteith(weather)

        self.assertTrue(np.isfinite(et0.iloc[0]))
        self.assertGreater(et0.iloc[0], 0.0)
        self.assertLess(et0.iloc[0], 10.0)
        self.assertAlmostEqual(et0.iloc[0], 4.3, delta=0.8)

        missing = weather.drop(columns=["RH2M"])
        self.assertTrue(reference_et0_fao56_penman_monteith(missing).isna().all())

    def test_water_balance_missing_fao_weather_keeps_bucket_unavailable(self) -> None:
        import numpy as np
        import pandas as pd
        from row_crop_dashboard import simulate_field_water_balance

        weather = pd.DataFrame({
            "date": pd.date_range("2024-04-01", periods=214, freq="D"),
            "PRECTOTCORR": 1.0,
            "T2M": 20.0,
            "T2M_MAX": 25.0,
            "T2M_MIN": 15.0,
            "RH2M": 60.0,
            "WS10M": 2.0,
            "ALLSKY_SFC_SW_DWN": 18.0,
        })
        weather.loc[20, "WS10M"] = np.nan

        daily = simulate_field_water_balance(weather, 3.0, "Corn", year=2024)

        self.assertTrue(daily.et0_mm.iloc[:20].notna().all())
        self.assertTrue(np.isnan(daily.et0_mm.iloc[20]))
        self.assertTrue(daily.et0_mm.iloc[21:].notna().all())
        self.assertTrue(daily.storage_mm.iloc[20:].isna().all())

    def test_water_balance_plot_distinguishes_reference_et_from_crop_et(self) -> None:
        import pandas as pd
        from row_crop_dashboard import water_inputs_figure

        series = pd.DataFrame([{
            "date": pd.Timestamp("2023-07-01"),
            "precip_mm": 3.0,
            "et0_mm": 5.0,
            "etc_mm": 6.0,
        }])
        fig = water_inputs_figure(series)

        self.assertEqual([trace.name for trace in fig.data], ["Precipitation", "Reference ET₀", "Estimated crop ETc"])

    def test_grower_selector_hides_default_grower_without_removing_others(self) -> None:
        from row_crop_dashboard import visible_growers

        with tempfile.TemporaryDirectory() as tmp:
            grower_dir = Path(tmp)
            for name in ["default-grower", "illinois-grower", "iowa-grower", "nebraska-grower"]:
                (grower_dir / name).mkdir()
            self.assertEqual(
                visible_growers(grower_dir),
                ["illinois-grower", "iowa-grower", "nebraska-grower"],
            )

    def test_yearly_trend_frame_filters_fields_and_preserves_missing_years(self) -> None:
        import pandas as pd
        from row_crop_dashboard import yearly_trend_frame

        years = pd.DataFrame([
            {"field_id": "one", "year": 2022, "ndvi_mean": 0.4, "season_precip_mm": 410},
            {"field_id": "one", "year": 2024, "ndvi_mean": 0.6, "season_precip_mm": 390},
            {"field_id": "two", "year": 2022, "ndvi_mean": 0.5, "season_precip_mm": None},
            {"field_id": "two", "year": 2024, "ndvi_mean": None, "season_precip_mm": 430},
        ])

        frame = yearly_trend_frame(years, ["one", "two"], "ndvi_mean")
        self.assertEqual(len(frame), 4)
        self.assertTrue(pd.isna(frame.loc[(frame.field_id == "two") & (frame.year == 2024), "ndvi_mean"]).all())
        self.assertEqual(set(yearly_trend_frame(years, ["two"], "season_precip_mm").field_id), {"two"})
        self.assertTrue(yearly_trend_frame(years, ["one"], "unavailable_metric")["unavailable_metric"].isna().all())

    def test_yearly_distribution_figure_uses_test_observations_and_omits_nulls(self) -> None:
        import pandas as pd
        from row_crop_dashboard import yearly_distribution_figure

        test_data = pd.DataFrame([
            {"field_id": "north", "year": 2022, "ndvi_mean": 0.35},
            {"field_id": "south", "year": 2022, "ndvi_mean": 0.55},
            {"field_id": "east", "year": 2022, "ndvi_mean": None},
            {"field_id": "north", "year": 2023, "ndvi_mean": 0.45},
            {"field_id": "south", "year": 2023, "ndvi_mean": 0.65},
        ])

        fig = yearly_distribution_figure(test_data, "ndvi_mean", "Annual mean NDVI", "NDVI distribution by year")
        self.assertEqual([trace.name for trace in fig.data], ["2022", "2023"])
        self.assertEqual(list(fig.data[0].y), [0.35, 0.55])
        self.assertEqual(list(fig.data[0].customdata[:, 0]), ["north", "south"])
        self.assertEqual(fig.data[0].boxpoints, "all")

    def test_field_distribution_figure_groups_daily_values_per_field(self) -> None:
        import pandas as pd
        from row_crop_dashboard import field_distribution_figure

        test_daily_values = pd.DataFrame([
            {"field_id": "north", "T2M": 10.0},
            {"field_id": "north", "T2M": 12.0},
            {"field_id": "north", "T2M": None},
            {"field_id": "south", "T2M": 20.0},
            {"field_id": "south", "T2M": 22.0},
        ])
        fig = field_distribution_figure(test_daily_values, "T2M", "Daily mean temperature (°C)", "Test daily distribution")

        self.assertEqual([trace.name for trace in fig.data], ["north", "south"])
        self.assertEqual(list(fig.data[0].y), [10.0, 12.0])
        self.assertEqual(fig.data[0].boxpoints, "outliers")
        self.assertEqual(fig.data[0].hovertemplate, "%{y:.3g}<extra>north</extra>")
        self.assertNotIn("Daily mean temperature", fig.data[0].hovertemplate)

        ndvi_fig = field_distribution_figure(
            pd.DataFrame([{"field_id": "north", "ndvi_pixel": 0.4}]),
            "ndvi_pixel",
            "NDVI pixel value",
            "NDVI test distribution",
            y_range=(0, 1),
        )
        self.assertEqual(tuple(ndvi_fig.layout.yaxis.range), (0, 1))

    def test_daily_weather_loader_reads_test_data_for_selected_year(self) -> None:
        import pandas as pd
        from row_crop_dashboard import load_daily_weather

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "growers" / "test-grower" / "farms" / "test-farm" / "fields" / "field-a" / "weather"
            path.mkdir(parents=True)
            pd.DataFrame([
                {"date": "2022-07-01", "T2M": 1.0, "PRECTOTCORR": 0.0},
                {"date": "2023-03-31", "T2M": 1.5, "PRECTOTCORR": 8.0},
                {"date": "2023-04-01", "T2M": 2.0, "PRECTOTCORR": 3.5},
                {"date": "2023-07-15", "T2M": None, "PRECTOTCORR": 1.5},
                {"date": "2023-10-31", "T2M": 3.0, "PRECTOTCORR": 0.0},
                {"date": "2023-11-01", "T2M": 4.0, "PRECTOTCORR": 5.0},
            ]).to_csv(path / "daily_weather.csv", index=False)

            frame = load_daily_weather(tmp, "test-grower", (("test-farm", "field-a"),), 2023)

        self.assertEqual(len(frame), 3)
        self.assertEqual(set(frame.field_id), {"field-a"})
        self.assertEqual(list(frame.PRECTOTCORR), [3.5, 1.5, 0.0])
        self.assertTrue(pd.isna(frame.loc[frame.date.dt.month.eq(7), "T2M"]).all())
        self.assertEqual(frame.date.min(), pd.Timestamp("2023-04-01"))
        self.assertEqual(frame.date.max(), pd.Timestamp("2023-10-31"))

    def test_gdd_series_calculation_and_plots_use_daily_observations(self) -> None:
        import pandas as pd
        from row_crop_dashboard import (
            add_gdd_columns,
            gdd_timeseries_figure,
            ndvi_timeseries_figure,
            weather_timeseries_figure,
        )

        weather = pd.DataFrame([
            {"field_id": "field-a", "date": "2023-04-01", "T2M": 8.0, "PRECTOTCORR": 0.0},
            {"field_id": "field-a", "date": "2023-04-02", "T2M": 12.0, "PRECTOTCORR": 4.0},
            {"field_id": "field-a", "date": "2023-04-03", "T2M": None, "PRECTOTCORR": None},
        ])
        gdd = add_gdd_columns(weather)

        self.assertEqual(list(gdd.daily_gdd10.iloc[:2]), [0.0, 2.0])
        self.assertTrue(pd.isna(gdd.daily_gdd10.iloc[2]))
        self.assertEqual(list(gdd.cumulative_gdd10.iloc[:2]), [0.0, 2.0])
        self.assertTrue(pd.isna(gdd.cumulative_gdd10.iloc[2]))
        self.assertEqual(len(gdd_timeseries_figure(gdd).data), 2)
        self.assertEqual(len(weather_timeseries_figure(weather, "PRECTOTCORR", "Daily precipitation (mm)", "Test").data), 1)

        ndvi = pd.DataFrame([
            {"field_id": "field-a", "date": "2023-05-01", "ndvi_median": 0.3},
            {"field_id": "field-a", "date": "2023-06-01", "ndvi_median": 0.7},
        ])
        ndvi_fig = ndvi_timeseries_figure(ndvi)
        self.assertEqual(list(ndvi_fig.data[0].y), [0.3, 0.7])
        self.assertEqual(tuple(ndvi_fig.layout.yaxis.range), (0, 1))

    def test_seasonal_ndvi_loader_uses_only_in_window_scenes(self) -> None:
        import numpy as np
        import pandas as pd
        import rasterio
        from rasterio.transform import from_origin
        from row_crop_dashboard import (
            load_field_ndvi_pixels, load_field_ndvi_timeseries,
            load_field_seasonal_ndvi, load_field_seasonal_ndvi_grid,
        )

        with tempfile.TemporaryDirectory() as tmp:
            satellite = Path(tmp) / "growers" / "test-grower" / "farms" / "test-farm" / "fields" / "field-a" / "satellite" / "sentinel" / "2023"
            for scene_name, values in [
                ("sentinel_20230320", np.full((2, 2), 0.1, dtype="float32")),
                ("sentinel_20230615", np.full((2, 2), 0.6, dtype="float32")),
                ("sentinel_20230820", np.array([[0.2, 0.8], [0.2, 0.8]], dtype="float32")),
                ("sentinel_20231105", np.full((2, 2), 0.9, dtype="float32")),
            ]:
                scene = satellite / scene_name
                scene.mkdir(parents=True)
                with rasterio.open(
                    scene / f"{scene_name}_ndvi.tif",
                    "w", driver="GTiff", height=2, width=2, count=1,
                    dtype="float32", crs="EPSG:4326",
                    transform=from_origin(0, 2, 1, 1), nodata=-9999,
                ) as dst:
                    dst.write(values, 1)
            geometry = json.dumps({
                "type": "Polygon",
                "coordinates": [[[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]],
            })

            geometries = (("test-farm", "field-a", geometry),)
            frame = load_field_ndvi_timeseries(
                tmp, "test-grower", geometries, 2023,
            )
            summary = load_field_seasonal_ndvi(tmp, "test-grower", geometries, 2023)
            pixels = load_field_ndvi_pixels(tmp, "test-grower", geometries, 2023)
            grid = load_field_seasonal_ndvi_grid(tmp, "test-grower", geometries, 2023, grid_size_m=100_000)

        self.assertEqual(len(frame), 2)
        self.assertEqual(frame.date.tolist(), [pd.Timestamp("2023-06-15"), pd.Timestamp("2023-08-20")])
        self.assertAlmostEqual(frame.ndvi_mean.iloc[0], 0.6)
        self.assertAlmostEqual(frame.ndvi_mean.iloc[1], 0.5)
        self.assertAlmostEqual(frame.ndvi_median.iloc[0], 0.6)
        self.assertEqual(frame.pixel_count.iloc[0], 4)
        self.assertEqual(summary.field_id.tolist(), ["field-a"])
        self.assertAlmostEqual(summary.seasonal_mean_ndvi.iloc[0], 0.55)
        self.assertAlmostEqual(summary.seasonal_min_ndvi.iloc[0], 0.2)
        self.assertAlmostEqual(summary.seasonal_max_ndvi.iloc[0], 0.8)
        self.assertEqual(summary.scene_count.iloc[0], 2)
        self.assertEqual(summary.pixel_count.iloc[0], 8)
        self.assertEqual(sorted(pixels.ndvi_pixel.round(2).unique().tolist()), [0.2, 0.6, 0.8])
        self.assertEqual(int(grid.pixel_observation_count.sum()), 8)
        self.assertAlmostEqual(
            float(np.average(grid.seasonal_mean_ndvi, weights=grid.pixel_observation_count)), 0.55,
        )
        self.assertLessEqual(int(grid.scene_count.max()), 2)

    def test_seasonal_ndvi_pixel_loader_masks_to_test_field_boundary(self) -> None:
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin
        from row_crop_dashboard import load_field_ndvi_pixels

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "growers" / "test-grower" / "farms" / "test-farm" / "fields" / "field-a" / "satellite" / "sentinel" / "2023" / "sentinel_20230615"
            path.mkdir(parents=True)
            raster = path / "sentinel_20230615_ndvi.tif"
            with rasterio.open(raster, "w", driver="GTiff", height=2, width=2,
                               count=1, dtype="float32", crs="EPSG:4326",
                               transform=from_origin(0, 2, 1, 1), nodata=-9999) as dst:
                dst.write(np.array([[0.1, 0.2], [0.3, 0.4]], dtype="float32"), 1)
            geometry = json.dumps({
                "type": "Polygon",
                "coordinates": [[[0, 0], [1, 0], [1, 2], [0, 2], [0, 0]]],
            })

            frame = load_field_ndvi_pixels(tmp, "test-grower", (("test-farm", "field-a", geometry),), 2023)

        self.assertEqual(frame.field_id.unique().tolist(), ["field-a"])
        self.assertEqual(sorted(frame.ndvi_pixel.round(2).tolist()), [0.1, 0.3])


if __name__ == "__main__":
    unittest.main()
