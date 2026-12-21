"""Unit tests for the field-season dashboard workflow."""

from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

_SKILL_ROOT = Path(__file__).resolve().parents[1]
_SRC = _SKILL_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from field_season_dashboard import (  # noqa: E402
    build_caption,
    compute_seasonal_weather,
    detect_events,
    events_to_dataframe,
    summarize_weather,
)
from field_season_dashboard.inputs import InputValidationError  # noqa: E402
from field_season_dashboard.ndvi import summarize_ndvi  # noqa: E402
from field_season_dashboard.render import render_dashboard  # noqa: E402
from field_season_dashboard.validation import validate_weather_season  # noqa: E402
from field_season_dashboard.weather import load_daily_weather  # noqa: E402


def _season_weather(tmax=30.0, tmin=10.0, precip=1.0) -> pd.DataFrame:
    dates = pd.date_range("2023-04-01", "2023-09-30", freq="D")
    return pd.DataFrame(
        {
            "date": dates,
            "T2M": (tmax + tmin) / 2.0,
            "T2M_MAX": tmax,
            "T2M_MIN": tmin,
            "PRECTOTCORR": precip,
        }
    )


class WeatherMetricTests(unittest.TestCase):
    def test_gdd_formula_base_cap_and_cumulative(self):
        weather = _season_weather(tmax=20.0, tmin=10.0, precip=0.0)
        # First three days: mean 25 -> 15; mean 35 -> capped 30 -> 20; mean 5 -> 0.
        weather.loc[0, ["T2M_MAX", "T2M_MIN"]] = [30.0, 20.0]
        weather.loc[1, ["T2M_MAX", "T2M_MIN"]] = [40.0, 30.0]
        weather.loc[2, ["T2M_MAX", "T2M_MIN"]] = [10.0, 0.0]
        season = compute_seasonal_weather(weather, 2023)
        self.assertEqual(len(season), 183)
        self.assertAlmostEqual(season.loc[0, "gdd_c_day"], 15.0)
        self.assertAlmostEqual(season.loc[1, "gdd_c_day"], 20.0)
        self.assertAlmostEqual(season.loc[2, "gdd_c_day"], 0.0)
        self.assertTrue((season["gdd_c_day"] >= 0).all())
        self.assertTrue((season["gdd_cumulative_c_day"].diff().dropna() >= 0).all())
        self.assertAlmostEqual(
            season.loc[3, "gdd_cumulative_c_day"], 40.0
        )

    def test_weather_validation_detects_missing_calendar_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "daily_weather.csv"
            dates = pd.date_range("2023-01-01", "2023-12-31", freq="D")
            frame = pd.DataFrame(
                {
                    "date": dates.strftime("%Y-%m-%d"),
                    "T2M": 15.0,
                    "T2M_MAX": 25.0,
                    "T2M_MIN": 5.0,
                    "PRECTOTCORR": 1.0,
                }
            )
            frame = frame[frame["date"] != "2023-07-04"]
            frame.to_csv(path, index=False)
            with self.assertRaises(InputValidationError):
                load_daily_weather(path, 2023)

    def test_weather_summary_and_validation(self):
        season = compute_seasonal_weather(
            _season_weather(tmax=36.0, tmin=-2.0, precip=30.0), 2023
        )
        summary = summarize_weather(season, 2023)
        self.assertEqual(summary["season_days"], 183)
        self.assertEqual(summary["heavy_precip_days"], 183)
        self.assertEqual(summary["extreme_heat_days_ge_35c"], 183)
        self.assertEqual(summary["frost_days_le_0c"], 183)
        self.assertAlmostEqual(summary["gdd_total_c_day"], 183 * 7.0)
        checks: list[dict] = []
        validate_weather_season(season, 2023, checks)
        self.assertTrue(all(item["passed"] for item in checks))


class EventAndCaptionTests(unittest.TestCase):
    def _synthetic_inputs(self):
        weather = pd.DataFrame(
            {
                "date": pd.to_datetime(
                    ["2023-04-01", "2023-04-02", "2023-04-03", "2023-04-04", "2023-04-05"]
                ),
                "PRECTOTCORR": [10.0, 25.0, 30.0, 0.0, 0.0],
                "T2M_MAX": [20.0, 30.0, 35.0, 36.0, 31.0],
                "T2M_MIN": [-1.0, 5.0, 10.0, 12.0, 0.0],
                "gdd_cumulative_c_day": [0.0, 100.0, 500.0, 1000.0, 1200.0],
            }
        )
        ndvi = pd.DataFrame(
            {
                "date": pd.to_datetime(
                    ["2023-04-01", "2023-04-20", "2023-05-10", "2023-06-01"]
                ),
                "in_growing_season": [True, True, True, True],
                "mean_ndvi": [0.2, 0.3, 0.6, 0.5],
                "ndvi_delta": [float("nan"), 0.1, 0.3, -0.1],
                "change_type": ["baseline", "increase", "increase", "decline"],
                "is_peak": [False, False, True, False],
            }
        )
        return weather, ndvi

    def test_event_detection_thresholds(self):
        weather, ndvi = self._synthetic_inputs()
        events = detect_events(weather, ndvi)
        counts: dict[str, int] = {}
        for event in events:
            counts[event["event_type"]] = counts.get(event["event_type"], 0) + 1
        self.assertEqual(counts["heavy_precipitation"], 2)
        self.assertEqual(counts["hot_day"], 2)
        self.assertEqual(counts["extreme_heat"], 2)
        self.assertEqual(counts["frost"], 2)
        self.assertEqual(counts["gdd_milestone"], 2)
        self.assertEqual(counts["ndvi_increase"], 2)
        self.assertEqual(counts["ndvi_decline"], 1)
        self.assertEqual(counts["ndvi_peak"], 1)
        frame = events_to_dataframe(events)
        self.assertEqual(len(frame), len(events))
        self.assertIn("heavy_precipitation", set(frame["event_type"]))
        peak_events = [item for item in events if item["event_type"] == "ndvi_peak"]
        self.assertTrue(peak_events[0]["label"].startswith("Observed peak NDVI"))

    def test_caption_is_evidence_based(self):
        weather, ndvi = self._synthetic_inputs()
        crop = {"crop_name": "Soybeans", "pct": 97.42}
        weather_summary = {
            "precip_total_mm": 65.0,
            "heavy_precip_days": 2,
            "max_daily_precip_mm": 30.0,
            "max_daily_precip_date": "2023-04-03",
            "hot_days_ge_30c": 4,
            "extreme_heat_days_ge_35c": 2,
            "hottest_day_max_c": 36.0,
            "hottest_day_date": "2023-04-04",
            "frost_days_le_0c": 2,
            "min_temp_c": -1.0,
            "min_temp_date": "2023-04-01",
            "frost_first_date": "2023-04-01",
            "frost_last_date": "2023-04-05",
            "gdd_total_c_day": 1200.0,
            "gdd_milestones": [
                {"threshold_c_day": 500.0, "date": "2023-04-03"},
                {"threshold_c_day": 1000.0, "date": "2023-04-04"},
            ],
        }
        ndvi_summary = {
            "in_season_scene_count": 4,
            "min_valid_fraction": 0.99,
            "first_date": "2023-04-01",
            "first_mean_ndvi": 0.2,
            "last_date": "2023-06-01",
            "last_mean_ndvi": 0.5,
            "peak_date": "2023-05-10",
            "peak_mean_ndvi": 0.6,
            "ndvi_increase_events": 2,
            "ndvi_decline_events": 1,
        }
        caption = build_caption("ia-r3", 2023, crop, weather_summary, ndvi_summary)
        for token in [
            "ia-r3",
            "Soybeans",
            "97.4%",
            "65.0 mm",
            "1,200.0 °C-day",
            "4 field-masked Sentinel-2 scenes",
            "observed peak",
            "0.60",
            "1 observed decline met the ≤−0.05 threshold.",
        ]:
            self.assertIn(token, caption)
        self.assertNotIn("because", caption.lower())
        self.assertNotIn("yield", caption.lower())

    def test_caption_explicitly_reports_no_observed_decline(self):
        crop = {"crop_name": "Soybeans", "pct": 97.42}
        weather_summary = {
            "precip_total_mm": 65.0,
            "heavy_precip_days": 0,
            "max_daily_precip_mm": 10.0,
            "max_daily_precip_date": "2023-04-03",
            "hot_days_ge_30c": 0,
            "extreme_heat_days_ge_35c": 0,
            "hottest_day_max_c": 25.0,
            "hottest_day_date": "2023-04-04",
            "frost_days_le_0c": 0,
            "min_temp_c": 5.0,
            "min_temp_date": "2023-04-01",
            "frost_first_date": None,
            "frost_last_date": None,
            "gdd_total_c_day": 500.0,
            "gdd_milestones": [],
        }
        ndvi_summary = {
            "in_season_scene_count": 2,
            "min_valid_fraction": 0.99,
            "first_date": "2023-04-01",
            "first_mean_ndvi": 0.2,
            "last_date": "2023-06-01",
            "last_mean_ndvi": 0.5,
            "peak_date": "2023-05-10",
            "peak_mean_ndvi": 0.6,
            "ndvi_increase_events": 0,
            "ndvi_decline_events": 0,
        }
        caption = build_caption("ia-r3", 2023, crop, weather_summary, ndvi_summary)
        self.assertIn("No observed decline met the ≤−0.05 threshold.", caption)
        self.assertIn("No observed increase met the ≥+0.05 threshold.", caption)
        self.assertIn("The observed peak of 0.60 occurred on May 10.", caption)


class RenderTests(unittest.TestCase):
    def test_render_has_shared_axis_and_deterministic_png(self):
        weather = _season_weather(tmax=30.0, tmin=12.0, precip=2.0)
        season = compute_seasonal_weather(weather, 2023)
        weather_summary = summarize_weather(season, 2023)
        ndvi = pd.DataFrame(
            {
                "date": pd.to_datetime(
                    [
                        "2023-04-06",
                        "2023-05-04",
                        "2023-06-20",
                        "2023-07-03",
                        "2023-08-22",
                        "2023-09-08",
                    ]
                ),
                "in_growing_season": [True] * 6,
                "mean_ndvi": [0.11, 0.11, 0.17, 0.26, 0.64, 0.62],
                "ndvi_delta": [float("nan"), 0.0, 0.06, 0.09, 0.38, -0.02],
                "change_type": [
                    "baseline",
                    "stable",
                    "increase",
                    "increase",
                    "increase",
                    "stable",
                ],
                "is_peak": [False, False, False, False, True, False],
                "valid_fraction": [0.99] * 6,
            }
        )
        ndvi_summary = summarize_ndvi(ndvi, 2023, 0.80)
        events = detect_events(season, ndvi)
        crop = {"crop_name": "Soybeans", "pct": 97.42}
        caption = build_caption("ia-r3", 2023, crop, weather_summary, ndvi_summary)
        with tempfile.TemporaryDirectory() as tmp:
            path_a = Path(tmp) / "a.png"
            path_b = Path(tmp) / "b.png"
            info_a = render_dashboard(
                "ia-r3",
                2023,
                crop,
                season,
                weather_summary,
                ndvi,
                ndvi_summary,
                events,
                caption,
                path_a,
                location_label="Story County, IA",
                dpi=80,
            )
            info_b = render_dashboard(
                "ia-r3",
                2023,
                crop,
                season,
                weather_summary,
                ndvi,
                ndvi_summary,
                events,
                caption,
                path_b,
                location_label="Story County, IA",
                dpi=80,
            )
            self.assertTrue(info_a["panels_aligned"])
            self.assertEqual(len(info_a["panel_xlims"]), 4)
            self.assertTrue(path_a.exists() and path_b.exists())
            hash_a = hashlib.sha256(path_a.read_bytes()).hexdigest()
            hash_b = hashlib.sha256(path_b.read_bytes()).hexdigest()
            self.assertEqual(hash_a, hash_b)


if __name__ == "__main__":
    unittest.main()
