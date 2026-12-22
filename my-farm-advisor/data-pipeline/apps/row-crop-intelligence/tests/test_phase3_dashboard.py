"""Focused Phase 3 tests for Season Story, Weather, and validated data."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from src.config import DEFAULT_DATA_ROOT
from src.data import (
    clear_caches,
    load_a3_crop_history,
    load_a3_daily_weather,
    load_a3_ndvi_observations,
    load_a3_year_summary,
    load_ndvi_yearly_summary,
    load_weather,
)
from src.season import (
    DRY_DAY_IN,
    FROST_F,
    GDD_MILESTONE_F,
    HEAT_DAY_F,
    HOT_DAY_F,
    NDVI_GAP_WARN_DAYS,
    SEASON_DAYS,
    THRESHOLD_DOCUMENTATION,
    build_field_year_metrics,
    build_monthly_precipitation,
    build_ndvi_availability,
    build_ndvi_composite_yearly,
    build_season_story_context,
    build_season_story_interpretation,
    build_weather_context,
    build_weather_interpretations,
    detect_season_events,
    prepare_daily_weather,
)
from src.season_charts import (
    build_cumulative_gdd_figure,
    build_four_panel_season_figure,
    build_monthly_precip_figure,
    build_ndvi_composite_figure,
    build_seasonal_gdd_heatmap,
    build_seasonal_precip_heatmap,
    build_temperature_figure,
    build_weather_only_figure,
)
from tests.fixture_builder import (
    FIELD_IDS,
    PHASE3_NDVI_DATES,
    build_phase3_fixture_runtime,
)

APP_DIR = Path(__file__).resolve().parents[1]


def _expected_from_weather(weather: pd.DataFrame, field_id: str, year: int) -> dict:
    prepared = prepare_daily_weather(weather)
    season = prepared.loc[
        prepared["field_id"].astype(str).eq(field_id)
        & prepared["year"].eq(year)
    ]
    return {
        "days": int(len(season)),
        "precip_in": float(season["precip_in"].sum()),
        "gdd_f": float(season["gdd_f_cumulative"].iloc[-1]),
        "mean_temp_f": float(season["temp_mean_f"].mean()),
        "max_temp_f": float(season["temp_max_f"].max()),
        "min_temp_f": float(season["temp_min_f"].min()),
        "frost_days": int((season["temp_min_f"] <= FROST_F).sum()),
        "heat_days": int((season["temp_max_f"] >= HEAT_DAY_F).sum()),
        "hot_days": int((season["temp_max_f"] >= HOT_DAY_F).sum()),
    }


def _heatmap_spec(specs: list[str], title_needle: str) -> dict:
    for spec in specs:
        parsed = json.loads(spec)
        title = parsed.get("layout", {}).get("title", {})
        title_text = title.get("text", "") if isinstance(title, dict) else str(title)
        if title_needle in title_text:
            return parsed
    raise AssertionError(f"heatmap spec not found: {title_needle}")


def _assert_categorical_heatmap_axes(
    figure,
    *,
    expected_years: list[str],
    expected_fields: list[str],
    selected_field: str,
    selected_year: int,
) -> None:
    trace = figure.data[0]
    assert list(trace.x) == expected_years
    assert list(trace.y) == expected_fields
    assert figure.layout.xaxis.type == "category"
    assert figure.layout.xaxis.categoryorder == "array"
    assert list(figure.layout.xaxis.categoryarray) == expected_years
    assert list(figure.layout.xaxis.tickvals) == expected_years
    assert list(figure.layout.xaxis.ticktext) == expected_years
    assert list(figure.layout.xaxis.range) == [-0.5, len(expected_years) - 0.5]
    assert figure.layout.yaxis.type == "category"
    assert figure.layout.yaxis.categoryorder == "array"
    assert list(figure.layout.yaxis.categoryarray) == expected_fields
    assert list(figure.layout.yaxis.tickvals) == expected_fields
    assert list(figure.layout.yaxis.ticktext) == expected_fields
    assert figure.layout.yaxis.autorange == "reversed"
    assert len(figure.layout.shapes) == 1
    shape = figure.layout.shapes[0]
    assert shape.x0 == expected_years.index(str(selected_year)) - 0.5
    assert shape.x1 == expected_years.index(str(selected_year)) + 0.5
    assert shape.y0 == expected_fields.index(selected_field) - 0.5
    assert shape.y1 == expected_fields.index(selected_field) + 0.5


class Phase3SeasonAndWeatherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase3_fixture_runtime(self.base)
        clear_caches()
        self.weather = load_weather(self.runtime_root)
        self.a3_daily = load_a3_daily_weather(self.runtime_root)
        self.a3_observations = load_a3_ndvi_observations(self.runtime_root)
        self.a3_summary = load_a3_year_summary(self.runtime_root)
        self.ndvi_yearly = load_ndvi_yearly_summary(self.runtime_root)
        self.crop_history = load_a3_crop_history(self.runtime_root)

    def tearDown(self) -> None:
        clear_caches()
        self.temp_dir.cleanup()

    def _story(self, field_id: str, year: int):
        return build_season_story_context(
            self.weather,
            self.a3_daily,
            self.a3_observations,
            self.a3_summary,
            self.ndvi_yearly,
            self.crop_history,
            field_id,
            year,
        )

    def test_ia_r3_four_panel_values_match_assignment3_tables(self) -> None:
        for year in range(2021, 2026):
            with self.subTest(year=year):
                context = self._story("ia-r3", year)
                self.assertEqual(context.availability.status, "observations")
                self.assertEqual(context.availability.observation_count, 7)
                self.assertTrue(context.availability.has_observations)

                summary = self.a3_summary.loc[
                    self.a3_summary["year"].eq(year)
                ].iloc[0]
                self.assertEqual(
                    context.availability.observation_count,
                    int(summary["ndvi_observations"]),
                )
                self.assertEqual(len(context.daily), SEASON_DAYS)
                self.assertEqual(len(context.observations), 7)
                self.assertEqual(
                    context.daily["date"].min(),
                    pd.Timestamp(year=year, month=4, day=1),
                )
                self.assertEqual(
                    context.daily["date"].max(),
                    pd.Timestamp(year=year, month=10, day=31),
                )
                self.assertEqual(
                    context.observations["scene_date"].dt.strftime("%Y-%m-%d").tolist(),
                    list(PHASE3_NDVI_DATES[year]),
                )
                self.assertTrue(
                    (
                        context.observations["ndvi_p05"]
                        <= context.observations["ndvi_mean"]
                    ).all()
                )
                self.assertTrue(
                    (
                        context.observations["ndvi_mean"]
                        <= context.observations["ndvi_p95"]
                    ).all()
                )

                self.assertAlmostEqual(
                    context.daily["precip_in"].sum(),
                    float(summary["precip_in_total"]),
                )
                self.assertAlmostEqual(
                    context.daily["gdd_f_cumulative"].iloc[-1],
                    float(summary["gdd_f_season_total"]),
                )
                self.assertAlmostEqual(
                    context.daily["temp_mean_f"].mean(),
                    float(summary["temp_mean_f_season"]),
                )
                self.assertAlmostEqual(
                    context.daily["temp_max_f"].max(),
                    float(summary["temp_max_f"]),
                )
                self.assertAlmostEqual(
                    context.daily["temp_min_f"].min(),
                    float(summary["temp_min_f"]),
                )
                self.assertEqual(
                    int((context.daily["temp_min_f"] <= FROST_F).sum()),
                    int(summary["frost_days"]),
                )
                self.assertEqual(
                    int((context.daily["temp_max_f"] >= HEAT_DAY_F).sum()),
                    int(summary["heat_days"]),
                )
                self.assertEqual(
                    int((context.daily["temp_max_f"] >= HOT_DAY_F).sum()),
                    int(summary["hot_days"]),
                )
                expected_weather = _expected_from_weather(
                    self.weather, "ia-r3", year
                )
                self.assertAlmostEqual(
                    context.daily["precip_in"].sum(),
                    expected_weather["precip_in"],
                )
                self.assertAlmostEqual(
                    context.daily["gdd_f_cumulative"].iloc[-1],
                    expected_weather["gdd_f"],
                )
                self.assertEqual(context.max_gap_days, int(summary["ndvi_max_gap_days"]))
                self.assertIsNotNone(context.ndvi_peak)
                self.assertAlmostEqual(
                    context.ndvi_peak["ndvi_mean"],
                    float(summary["ndvi_peak_mean"]),
                )
                self.assertEqual(
                    context.ndvi_peak["date"].strftime("%Y-%m-%d"),
                    str(summary["ndvi_peak_date"]),
                )

                figure = build_four_panel_season_figure(context)
                titles = [annotation.text for annotation in figure.layout.annotations[:4]]
                self.assertEqual(
                    titles,
                    [
                        "A · NDVI observations (7 acquisitions)",
                        "B · Daily precipitation",
                        "C · Daily min/max temperature",
                        "D · Cumulative GDD",
                    ],
                )
                self.assertEqual(figure.layout.xaxis.matches, "x4")
                self.assertEqual(figure.layout.xaxis2.matches, "x4")
                self.assertEqual(figure.layout.xaxis3.matches, "x4")
                names = [trace.name for trace in figure.data]
                self.assertIn("p05-p95 range at acquisition dates", names)
                self.assertIn("NDVI mean observation", names)
                self.assertIn("Daily precipitation", names)
                self.assertIn("Daily high", names)
                self.assertIn("Daily low", names)
                self.assertIn("Cumulative GDD", names)
                ndvi_trace = next(
                    trace for trace in figure.data if trace.name == "NDVI mean observation"
                )
                self.assertEqual(ndvi_trace.mode, "markers")
                self.assertEqual(len(ndvi_trace.x), 7)
                band_trace = next(
                    trace
                    for trace in figure.data
                    if trace.name == "p05-p95 range at acquisition dates"
                )
                self.assertEqual(band_trace.connectgaps, False)
                self.assertEqual(len(band_trace.x), 7 * 3)
                precip_trace = next(
                    trace for trace in figure.data if trace.name == "Daily precipitation"
                )
                self.assertEqual(precip_trace.type, "bar")
                self.assertEqual(len(precip_trace.y), SEASON_DAYS)
                self.assertAlmostEqual(sum(precip_trace.y), float(summary["precip_in_total"]))
                gdd_trace = next(
                    trace for trace in figure.data if trace.name == "Cumulative GDD"
                )
                self.assertEqual(len(gdd_trace.y), SEASON_DAYS)
                self.assertAlmostEqual(
                    float(gdd_trace.y[-1]), float(summary["gdd_f_season_total"])
                )
                annotation_text = " ".join(
                    str(annotation.text) for annotation in figure.layout.annotations
                )
                self.assertIn("NDVI gap" if context.gap_warnings else "Peak", annotation_text)
                self.assertIn("Peak", annotation_text)
                self.assertIn("in ·", annotation_text)
                self.assertIn("°F ·", annotation_text)
                self.assertIn("2,000 °F-days", annotation_text)
                self.assertEqual(figure.layout.showlegend, True)
                self.assertEqual(figure.layout.legend.orientation, "h")
                self.assertEqual(figure.layout.legend.xanchor, "center")
                self.assertAlmostEqual(figure.layout.legend.x, 0.5)
                self.assertGreaterEqual(figure.layout.margin.b, 110)
                self.assertEqual(figure.layout.legend.itemsizing, "constant")
                self.assertGreaterEqual(figure.layout.legend.borderwidth, 1)

                interpretation = build_season_story_interpretation(context)
                self.assertIn(
                    f"In {year}, ia-r3 has 7 discrete used_in_panel NDVI observation(s)",
                    interpretation,
                )
                self.assertIn("with a peak of", interpretation)
                self.assertIn("Sparse observations limit daily resolution", interpretation)
                self.assertIn("Modeled NASA POWER weather context", interpretation)
                self.assertIn("do not establish cause and effect", interpretation)
                lowered = interpretation.lower()
                self.assertNotIn("because", lowered)
                self.assertNotIn("caused by", lowered)
                self.assertNotIn("result of", lowered)

        interpretation_2023 = build_season_story_interpretation(self._story("ia-r3", 2023))
        self.assertIn("47 days (May 04-Jun 20)", interpretation_2023)
        interpretation_2021 = build_season_story_interpretation(self._story("ia-r3", 2021))
        self.assertIn("55 days (Apr 01-May 26)", interpretation_2021)
        self.assertIn("3 gaps reached the 45-day warning threshold", interpretation_2021)
        interpretation_2024 = build_season_story_interpretation(self._story("ia-r3", 2024))
        self.assertIn("below the 45-day warning threshold", interpretation_2024)

        self.assertEqual(
            [gap["days"] for gap in self._story("ia-r3", 2021).gap_warnings],
            [55, 45, 55],
        )
        self.assertIn("Apr 01", self._story("ia-r3", 2021).gap_warnings[0]["caption"])
        self.assertIn("May 26", self._story("ia-r3", 2021).gap_warnings[0]["caption"])
        self.assertEqual(
            [gap["days"] for gap in self._story("ia-r3", 2023).gap_warnings],
            [47],
        )
        self.assertEqual(self._story("ia-r3", 2024).gap_warnings, ())
        self.assertEqual(self._story("ia-r3", 2025).gap_warnings, ())

    def test_weather_comparisons_and_date_alignment_across_fields_and_years(self) -> None:
        reference_dates_by_year: dict[int, list[pd.Timestamp]] = {}
        metrics = build_field_year_metrics(self.weather)
        self.assertEqual(len(metrics), len(FIELD_IDS) * 5)
        self.assertTrue(metrics["weather_days"].eq(SEASON_DAYS).all())

        for year in range(2021, 2026):
            for field_id in ("ia-r1", "ia-r3", "ia-r4"):
                with self.subTest(field_id=field_id, year=year):
                    context = build_weather_context(
                        self.weather, field_id, year
                    )
                    self.assertEqual(len(context.daily), SEASON_DAYS)
                    self.assertEqual(
                        context.daily["date"].min(),
                        pd.Timestamp(year=year, month=4, day=1),
                    )
                    self.assertEqual(
                        context.daily["date"].max(),
                        pd.Timestamp(year=year, month=10, day=31),
                    )
                    dates = context.daily["date"].tolist()
                    if year not in reference_dates_by_year:
                        reference_dates_by_year[year] = dates
                    self.assertEqual(dates, reference_dates_by_year[year])
                    self.assertEqual(
                        context.daily["season_day"].tolist(), list(range(1, 215))
                    )
                    expected = _expected_from_weather(self.weather, field_id, year)
                    selected = context.selected_metrics
                    self.assertIsNotNone(selected)
                    self.assertAlmostEqual(selected["precip_in"], expected["precip_in"])
                    self.assertAlmostEqual(selected["gdd_f"], expected["gdd_f"])
                    self.assertAlmostEqual(
                        selected["mean_temp_f"], expected["mean_temp_f"]
                    )
                    self.assertAlmostEqual(selected["max_temp_f"], expected["max_temp_f"])
                    self.assertAlmostEqual(selected["min_temp_f"], expected["min_temp_f"])
                    self.assertEqual(selected["frost_days"], expected["frost_days"])
                    self.assertEqual(selected["heat_days"], expected["heat_days"])
                    self.assertEqual(selected["hot_days"], expected["hot_days"])

                    monthly = context.monthly_selected
                    self.assertEqual(len(monthly), 7)
                    direct_monthly = (
                        context.daily.assign(month=context.daily["date"].dt.month)
                        .groupby("month")["precip_in"]
                        .sum()
                        .reindex(range(4, 11))
                    )
                    for month, value in direct_monthly.items():
                        selected_month = monthly.loc[
                            monthly["month"].eq(month), "precip_in"
                        ].iloc[0]
                        self.assertAlmostEqual(float(selected_month), float(value))
                    self.assertAlmostEqual(
                        float(monthly["precip_in"].sum()),
                        expected["precip_in"],
                    )

                    climatology = context.monthly_climatology
                    self.assertEqual(len(climatology), 7)
                    monthly_all = build_monthly_precipitation(self.weather)
                    field_monthly = monthly_all.loc[
                        monthly_all["field_id"].eq(field_id)
                    ]
                    for month in range(4, 11):
                        values = field_monthly.loc[
                            field_monthly["month"].eq(month), "precip_in"
                        ]
                        row = climatology.loc[climatology["month"].eq(month)].iloc[0]
                        self.assertAlmostEqual(float(row["mean_in"]), float(values.mean()))
                        self.assertAlmostEqual(float(row["min_in"]), float(values.min()))
                        self.assertAlmostEqual(float(row["max_in"]), float(values.max()))

                    monthly_fig = build_monthly_precip_figure(context)
                    self.assertEqual(len(monthly_fig.data), 2)
                    self.assertEqual(
                        list(monthly_fig.data[0].y),
                        [float(value) for value in direct_monthly],
                    )
                    self.assertEqual(monthly_fig.data[1].name, "2021-2025 field mean (min-max range)")

                    precip_heatmap = build_seasonal_precip_heatmap(
                        metrics, field_id, year
                    )
                    gdd_heatmap = build_seasonal_gdd_heatmap(metrics, field_id, year)
                    self.assertEqual(precip_heatmap.data[0].type, "heatmap")
                    self.assertEqual(precip_heatmap.data[0].z.shape, (10, 5))
                    self.assertEqual(gdd_heatmap.data[0].z.shape, (10, 5))
                    pivot = metrics.pivot(
                        index="field_id", columns="year", values="precip_in"
                    )
                    self.assertTrue(
                        (abs(precip_heatmap.data[0].z - pivot.to_numpy()) < 1e-9).all()
                    )
                    self.assertEqual(len(precip_heatmap.layout.shapes), 1)
                    self.assertEqual(len(gdd_heatmap.layout.shapes), 1)
                    expected_years = [str(value) for value in range(2021, 2026)]
                    expected_fields = sorted(FIELD_IDS)
                    _assert_categorical_heatmap_axes(
                        precip_heatmap,
                        expected_years=expected_years,
                        expected_fields=expected_fields,
                        selected_field=field_id,
                        selected_year=year,
                    )
                    _assert_categorical_heatmap_axes(
                        gdd_heatmap,
                        expected_years=expected_years,
                        expected_fields=expected_fields,
                        selected_field=field_id,
                        selected_year=year,
                    )
                    gdd_pivot = metrics.pivot(
                        index="field_id", columns="year", values="gdd_f"
                    )
                    self.assertTrue(
                        (abs(gdd_heatmap.data[0].z - gdd_pivot.to_numpy()) < 1e-9).all()
                    )

                    cumulative = build_cumulative_gdd_figure(
                        self.weather, field_id, year
                    )
                    self.assertEqual(len(cumulative.data), 5)
                    selected_trace = next(
                        trace for trace in cumulative.data if trace.name == str(year)
                    )
                    self.assertEqual(selected_trace.line.width, 3.2)
                    self.assertEqual(list(selected_trace.x)[0], 1)
                    self.assertEqual(list(selected_trace.x)[-1], SEASON_DAYS)
                    self.assertAlmostEqual(
                        float(selected_trace.y[-1]), expected["gdd_f"]
                    )
                    self.assertEqual(
                        list(cumulative.layout.xaxis.tickvals),
                        [1, 31, 62, 92, 123, 154, 184],
                    )
                    self.assertEqual(
                        list(cumulative.layout.xaxis.ticktext),
                        ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct"],
                    )

                    temperature = build_temperature_figure(context)
                    names = [trace.name for trace in temperature.data]
                    self.assertIn("Daily high (Tmax)", names)
                    self.assertIn("Daily low (Tmin)", names)
                    self.assertIn("Hot days (Tmax ≥ 95 °F)", names)
                    self.assertIn("Frost days (Tmin ≤ 32 °F)", names)
                    horizontal_lines = {
                        float(shape.y0)
                        for shape in temperature.layout.shapes
                        if shape.type == "line"
                    }
                    self.assertEqual(horizontal_lines, {32.0, 86.0, 95.0})

        # Field-specific differences are real and do not get averaged away.
        first = build_weather_context(self.weather, "ia-r1", 2023).selected_metrics
        third = build_weather_context(self.weather, "ia-r3", 2023).selected_metrics
        fourth = build_weather_context(self.weather, "ia-r4", 2023).selected_metrics
        self.assertLess(first["precip_in"], third["precip_in"])
        self.assertLess(third["precip_in"], fourth["precip_in"])
        self.assertLess(first["gdd_f"], third["gdd_f"])
        self.assertLess(third["gdd_f"], fourth["gdd_f"])

    def test_ndvi_availability_states_and_missing_data_messages(self) -> None:
        for field_id in ("ia-r1", "ia-r2"):
            for year in range(2021, 2026):
                with self.subTest(field_id=field_id, year=year):
                    availability = build_ndvi_availability(
                        self.ndvi_yearly,
                        self.a3_observations,
                        field_id,
                        year,
                    )
                    self.assertEqual(availability.status, "composite_only")
                    self.assertTrue(availability.composite_available)
                    self.assertEqual(availability.observation_count, 0)
                    self.assertFalse(availability.has_observations)
                    expected_scenes = (
                        self.ndvi_yearly.loc[
                            self.ndvi_yearly["field_id"].eq(field_id)
                            & self.ndvi_yearly["year"].eq(year),
                            "scene_count",
                        ].iloc[0]
                    )
                    self.assertEqual(availability.scene_count, int(expected_scenes))
                    self.assertIn("composite metadata", availability.message)
                    self.assertIn("no tidy acquisition-level or daily NDVI", availability.message)
                    self.assertIn("no observation timeline is plotted", availability.message)
                    composite = build_ndvi_composite_yearly(self.ndvi_yearly, field_id)
                    self.assertEqual(len(composite), 5)
                    figure = build_ndvi_composite_figure(composite, field_id, year)
                    self.assertEqual(figure.data[0].type, "bar")
                    self.assertEqual(len(figure.data[0].x), 5)

        for field_id in FIELD_IDS[3:]:
            for year in range(2021, 2026):
                with self.subTest(field_id=field_id, year=year):
                    context = self._story(field_id, year)
                    availability = context.availability
                    self.assertEqual(availability.status, "unavailable")
                    self.assertFalse(availability.composite_available)
                    self.assertEqual(availability.observation_count, 0)
                    self.assertIsNone(availability.scene_count)
                    self.assertIn(
                        f"Detailed NDVI is unavailable for {field_id}",
                        availability.message,
                    )
                    self.assertIn("Field-specific weather remains available below", availability.message)
                    self.assertEqual(len(context.daily), SEASON_DAYS)
                    self.assertTrue(context.composite_yearly.empty)
                    figure = build_weather_only_figure(context)
                    subplot_titles = [
                        annotation.text
                        for annotation in figure.layout.annotations[:3]
                    ]
                    self.assertEqual(
                        subplot_titles,
                        [
                            "A · Daily precipitation",
                            "B · Daily min/max temperature",
                            "C · Cumulative GDD",
                        ],
                    )
                    self.assertNotIn("NDVI", [trace.name for trace in figure.data])
                    self.assertEqual(figure.layout.xaxis.matches, "x3")
                    self.assertEqual(figure.layout.xaxis2.matches, "x3")
                    self.assertEqual(len(figure.data), 4)

        missing = self._story("ia-r3", 2030)
        self.assertEqual(missing.availability.status, "unavailable")
        self.assertTrue(missing.daily.empty)
        self.assertTrue(missing.observations.empty)
        self.assertEqual(len(missing.events), 0)
        empty_figure = build_four_panel_season_figure(missing)
        self.assertEqual(len(empty_figure.data), 0)
        empty_weather = build_weather_only_figure(missing)
        self.assertEqual(len(empty_weather.data), 0)
        annotations = " ".join(
            str(annotation.text) for annotation in empty_figure.layout.annotations
        )
        self.assertIn("No tidy acquisition-level NDVI observations", annotations)
        self.assertIn("No daily weather available", annotations)

    def test_event_detection_matches_fixed_rules_and_2021_gap(self) -> None:
        events = detect_season_events(
            self.a3_daily,
            self.a3_observations,
            self.crop_history,
        )
        self.assertFalse(events.empty)
        self.assertTrue(
            {
                "ndvi_gap",
                "ndvi_peak",
                "ndvi_change",
                "heavy_rain",
                "heat_extreme",
                "dry_spell",
                "frost_transition",
                "gdd_milestone",
            }.issubset(set(events["category"]))
        )
        self.assertTrue(
            {
                "year",
                "crop_name",
                "label",
                "date_start",
                "date_end",
                "value",
                "unit",
                "caption",
                "short_caption",
                "evidence",
                "priority",
            }.issubset(events.columns)
        )
        event_2021 = events.loc[
            events["year"].eq(2021) & events["category"].eq("ndvi_gap")
        ]
        largest = event_2021.loc[event_2021["value"].eq(55)].iloc[0]
        self.assertEqual(largest["date_start"], "2021-04-01")
        self.assertEqual(largest["date_end"], "2021-05-26")
        self.assertEqual(largest["value"], 55.0)
        self.assertIn("55 days", largest["caption"])
        event_2023_gap = events.loc[
            events["year"].eq(2023) & events["category"].eq("ndvi_gap")
        ].iloc[0]
        self.assertEqual(event_2023_gap["value"], 47.0)
        self.assertEqual(event_2023_gap["date_start"], "2023-05-04")
        self.assertEqual(event_2023_gap["date_end"], "2023-06-20")

        for year in range(2021, 2026):
            year_daily = self.a3_daily.loc[self.a3_daily["year"].eq(year)]
            year_events = events.loc[events["year"].eq(year)]
            heavy = year_events.loc[
                year_events["category"].eq("heavy_rain")
            ].iloc[0]
            self.assertAlmostEqual(
                heavy["value"], float(year_daily["precip_in"].max())
            )
            self.assertGreaterEqual(heavy["value"], 1.0)
            hottest = year_events.loc[
                year_events["category"].eq("heat_extreme")
            ].iloc[0]
            self.assertAlmostEqual(
                hottest["value"], float(year_daily["temp_max_f"].max())
            )
            self.assertGreaterEqual(hottest["value"], HOT_DAY_F)
            dry = year_events.loc[
                year_events["category"].eq("dry_spell")
            ].iloc[0]
            self.assertGreaterEqual(dry["value"], 14)
            milestone = year_events.loc[
                year_events["category"].eq("gdd_milestone")
            ].iloc[0]
            reached = year_daily.loc[
                year_daily["date"].eq(pd.Timestamp(milestone["date_start"]))
            ].iloc[0]
            self.assertGreaterEqual(
                float(reached["gdd_f_cumulative"]), GDD_MILESTONE_F
            )
            self.assertLess(
                float(year_daily["gdd_f_cumulative"].iloc[-1]),
                99999,
            )
            # No event is fabricated beyond the fixed thresholds.
            for _, event in year_events.iterrows():
                if event["category"] == "ndvi_gap":
                    self.assertGreaterEqual(event["value"], NDVI_GAP_WARN_DAYS)
                if event["category"] == "ndvi_change":
                    self.assertGreaterEqual(abs(float(event["value"])), 0.20)
                if event["category"] == "dry_spell":
                    self.assertGreaterEqual(event["value"], 14)
                if event["category"] == "heavy_rain":
                    self.assertGreaterEqual(event["value"], 1.0)
        self.assertGreaterEqual(
            min(float(value) for value in self.a3_daily["precip_in"]), 0.0
        )
        self.assertEqual(DRY_DAY_IN, 0.01)
        self.assertIn("frost_day", THRESHOLD_DOCUMENTATION)
        self.assertIn("heat_day", THRESHOLD_DOCUMENTATION)
        self.assertIn("hot_day", THRESHOLD_DOCUMENTATION)

    def test_interpretations_are_data_supported_and_non_causal(self) -> None:
        context = build_weather_context(self.weather, "ia-r3", 2023)
        selected = context.selected_metrics
        notes = " ".join(context.interpretations)
        self.assertIn(f"{float(selected['precip_in']):.2f} in", notes)
        self.assertIn(f"{float(selected['gdd_f']):,.0f} °F-days", notes)
        self.assertIn("2021-2025 field mean", notes)
        self.assertIn("Fixed-threshold counts in 2023", notes)
        self.assertIn("Frost window (daily Tmin)", notes)
        self.assertIn("NASA POWER is modeled gridded data", notes)
        self.assertIn("not on-farm station observations", notes)
        self.assertIn("cause and effect", notes)
        lowered = notes.lower()
        self.assertNotIn("because", lowered)
        self.assertNotIn("caused by", lowered)
        self.assertNotIn("result of", lowered)

        missing_notes = build_weather_interpretations(
            context.metrics, None, context.monthly_selected, "ia-r3", 2030
        )
        self.assertIn("No 2021-2025 daily weather record is available", missing_notes[0])

        missing_context = build_weather_context(self.weather, "ia-r3", 2030)
        self.assertIsNone(missing_context.selected_metrics)
        self.assertTrue(missing_context.daily.empty)
        empty_temp = build_temperature_figure(missing_context)
        self.assertEqual(len(empty_temp.data), 0)
        empty_monthly = build_monthly_precip_figure(missing_context)
        self.assertEqual(len(empty_monthly.data), 1)
        self.assertIn(
            "No monthly precipitation is available",
            empty_monthly.layout.annotations[0].text,
        )


class Phase3AppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase3_fixture_runtime(self.base)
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

    def _all_text(self) -> str:
        parts: list[str] = []
        for collection in (
            self.at.title,
            self.at.subheader,
            self.at.markdown,
            self.at.caption,
            self.at.warning,
            self.at.info,
            self.at.metric,
        ):
            for item in collection:
                value = getattr(item, "value", None)
                if value is not None:
                    parts.append(str(value))
        for metric in self.at.metric:
            parts.append(metric.label)
            parts.append(str(metric.value))
        return "\n".join(parts)

    def test_default_ia_r3_season_story_and_weather_sections_render(self) -> None:
        self.assertEqual(len(self.at.exception), 0)
        self.assertEqual(len(self.at.error), 0)
        self.assertEqual([s.value for s in self.at.subheader], ["Farm overview"])
        self.assertEqual(len(self.at.get("plotly_chart")), 0)
        self.assertEqual(len(self.at.get("deck_gl_json_chart")), 0)
        self.assertEqual(len(self.at.get("vega_lite_chart")), 2)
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

        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual(
            (selection.farm_name, selection.field_id, selection.year),
            ("Iowa Demo Farm", "ia-r3", 2023),
        )

        # Season Story view.
        self.at.radio[0].set_value("Season Story").run()
        self.assertEqual(len(self.at.exception), 0)
        self.assertEqual(len(self.at.error), 0)
        self.assertEqual([s.value for s in self.at.subheader], ["Season story"])
        self.assertEqual(len(self.at.get("plotly_chart")), 1)
        self.assertEqual(len(self.at.get("deck_gl_json_chart")), 0)
        self.assertEqual(len(self.at.get("vega_lite_chart")), 0)

        metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(metrics["2023 NDVI observations"], "7 observations")
        self.assertEqual(metrics["Season precipitation"], "3.72 in")
        self.assertEqual(metrics["Growing-season GDD"], "3,211 °F-days")

        text = self._all_text()
        self.assertIn("Season story", text)
        self.assertIn("7 in-season NDVI acquisition(s)", text)
        self.assertIn("peak 0.850 on Aug 22", text)
        self.assertIn("largest observation gap 47 days (May 04–Jun 20)", text)
        self.assertIn("7 discrete used_in_panel NDVI observations", text)
        self.assertIn("discrete Sentinel-2 NDVI observations", text)
        self.assertIn("no interpolation", text)
        self.assertIn("p05–p95", text)
        self.assertIn("47-day NDVI observation gap between May 04 and Jun 20", text)
        self.assertIn("Detected events and weather summaries", text)
        self.assertIn("Events are derived from the validated Assignment #3", text)
        self.assertIn("Fixed rules: NDVI gap ≥ 45 days", text)
        self.assertIn("NASA POWER modeled gridded", text)
        self.assertIn("not on-farm station observations", text)
        self.assertIn("Agricultural interpretation:", text)
        self.assertIn("Sparse observations limit daily resolution", text)
        self.assertIn("47 days (May 04-Jun 20)", text)
        self.assertIn("Modeled NASA POWER weather context", text)
        self.assertIn("do not establish cause and effect", text)
        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual(
            (selection.farm_name, selection.field_id, selection.year),
            ("Iowa Demo Farm", "ia-r3", 2023),
        )

        # Weather view.
        self.at.radio[0].set_value("Weather").run()
        self.assertEqual(len(self.at.exception), 0)
        self.assertEqual(len(self.at.error), 0)
        self.assertEqual([s.value for s in self.at.subheader], ["Weather"])
        self.assertEqual(len(self.at.get("plotly_chart")), 5)
        weather_metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(weather_metrics["Cumulative GDD"], "3,211 °F-days")
        self.assertEqual(weather_metrics["Frost days (≤32°F)"], "16")
        self.assertEqual(weather_metrics["Heat days (≥86°F)"], "36")
        self.assertEqual(weather_metrics["Hot days (≥95°F)"], "1")
        self.assertEqual(weather_metrics["Season days"], "214")

        weather_text = self._all_text()
        self.assertIn("Weather", weather_text)
        self.assertIn("NASA POWER modeled gridded", weather_text)
        self.assertIn("not on-farm station observations", weather_text)
        self.assertIn("Agricultural interpretation", weather_text)
        self.assertIn("Descriptive comparison only", weather_text)
        self.assertIn(
            "outlined cell is the shared sidebar selection", weather_text
        )

        methodology = [
            item
            for item in self.at.expander
            if item.label == "Methodology & Thresholds"
        ]
        self.assertEqual(len(methodology), 1)
        self.assertFalse(methodology[0].proto.expanded)
        methodology_text = "\n".join(
            item.value for item in methodology[0].markdown
        )
        self.assertIn("Documented thresholds and definitions", methodology_text)
        self.assertIn("Daily Tmin <= 32 degF", methodology_text)
        self.assertIn("Daily Tmax >= 86 degF", methodology_text)
        self.assertIn("Daily Tmax >= 95 degF", methodology_text)
        self.assertIn(
            "Capped base 10 degC / 50 degF and cap 30 degC / 86 degF",
            methodology_text,
        )
        self.assertIn("Daily precipitation >= 1.00 in", methodology_text)
        self.assertIn(">= 14 consecutive days below 0.01 in/day", methodology_text)

        chart_specs = [item.proto.spec for item in self.at.get("plotly_chart")]
        for needle, expected_title in (
            ("Seasonal precipitation", "precip_in"),
            ("Seasonal GDD", "gdd_f"),
        ):
            parsed = _heatmap_spec(chart_specs, needle)
            xaxis = parsed["layout"]["xaxis"]
            yaxis = parsed["layout"]["yaxis"]
            self.assertEqual(xaxis["type"], "category")
            self.assertEqual(
                xaxis["categoryarray"],
                ["2021", "2022", "2023", "2024", "2025"],
            )
            self.assertEqual(xaxis["tickvals"], xaxis["categoryarray"])
            self.assertEqual(xaxis["ticktext"], xaxis["categoryarray"])
            self.assertEqual(yaxis["type"], "category")
            self.assertEqual(len(yaxis["categoryarray"]), 10)
            trace = parsed["data"][0]
            self.assertEqual(trace["x"], xaxis["categoryarray"])
            self.assertEqual(trace["y"], yaxis["categoryarray"])
            self.assertEqual(len(trace["y"]), 10)
            self.assertEqual(len(trace["text"]), 10)
            self.assertTrue(all(len(row) == 5 for row in trace["text"]))
            z = trace["z"]
            if isinstance(z, dict):
                self.assertEqual(z.get("dtype"), "f8")
                self.assertEqual(
                    len(base64.b64decode(z["bdata"])), 10 * 5 * 8
                )
            else:
                self.assertEqual(len(z), 10)
                self.assertTrue(all(len(row) == 5 for row in z))

        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual(
            (selection.farm_name, selection.field_id, selection.year),
            ("Iowa Demo Farm", "ia-r3", 2023),
        )

    def test_ia_r1_composite_and_ia_r4_unavailable_with_multiple_years(self) -> None:
        # Composite-only NDVI view for ia-r1.
        field_select = next(
            item for item in self.at.sidebar.selectbox if item.label == "Field"
        )
        field_select.set_value("ia-r1").run()
        self.assertEqual(len(self.at.exception), 0)
        self.at.radio[0].set_value("Season Story").run()
        self.assertEqual(len(self.at.exception), 0)
        self.assertEqual([s.value for s in self.at.subheader], ["Season story"])
        self.assertEqual(len(self.at.get("plotly_chart")), 2)
        text = self._all_text()
        self.assertIn("Yearly NDVI composite metadata is available for ia-r1", text)
        self.assertIn("Only yearly composite metadata exists for this field", text)
        self.assertIn("no tidy acquisition-level or daily NDVI observations", text)
        self.assertIn("not acquisition dates or tidy daily NDVI observations", text)
        chart_specs = [item.proto.spec for item in self.at.get("plotly_chart")]
        self.assertTrue(
            any("NDVI yearly composite scene counts" in spec for spec in chart_specs)
        )
        self.assertNotIn("NDVI observations (", text)
        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual((selection.field_id, selection.year), ("ia-r1", 2023))

        year_select = next(
            item
            for item in self.at.sidebar.selectbox
            if item.label == "Growing-season year"
        )
        year_select.set_value(2025).run()
        self.assertEqual(len(self.at.exception), 0)
        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual((selection.field_id, selection.year), ("ia-r1", 2025))
        text = self._all_text()
        self.assertIn("ia-r1 in 2025", text)
        self.assertIn("2025 NDVI composite", text)
        metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(metrics["2025 NDVI composite"], "6 scenes")
        self.assertEqual(len(self.at.get("plotly_chart")), 2)

        field_select = next(
            item for item in self.at.sidebar.selectbox if item.label == "Field"
        )
        field_select.set_value("ia-r4").run()
        self.assertEqual(len(self.at.exception), 0)
        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual((selection.field_id, selection.year), ("ia-r4", 2025))
        self.assertEqual(len(self.at.get("plotly_chart")), 1)
        text = self._all_text()
        self.assertIn("Detailed NDVI is unavailable for ia-r4", text)
        self.assertIn("Field-specific weather remains available below", text)
        self.assertIn("No NDVI composite or tidy acquisition-level observations", text)
        self.assertIn("2025 NDVI", text)
        metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(metrics["2025 NDVI"], "Not available")
        self.assertEqual(metrics["Season precipitation"], "4.24 in")

        year_select = next(
            item
            for item in self.at.sidebar.selectbox
            if item.label == "Growing-season year"
        )
        year_select.set_value(2021).run()
        self.assertEqual(len(self.at.exception), 0)
        selection = self.at.session_state["dashboard_selection"]
        self.assertEqual((selection.field_id, selection.year), ("ia-r4", 2021))
        metrics = {metric.label: metric.value for metric in self.at.metric}
        self.assertEqual(metrics["Season precipitation"], "3.47 in")
        self.assertEqual(len(self.at.get("plotly_chart")), 1)

        # Return to ia-r3 and verify the 2021 gap warning appears.
        field_select = next(
            item for item in self.at.sidebar.selectbox if item.label == "Field"
        )
        field_select.set_value("ia-r3").run()
        self.assertEqual(len(self.at.exception), 0)
        self.assertEqual(len(self.at.get("plotly_chart")), 1)
        text = self._all_text()
        self.assertIn("2021 NDVI observation gap warning", text)
        self.assertIn("55-day NDVI observation gap between Apr 01 and May 26", text)
        self.assertIn("45-day NDVI observation gap between Jun 05 and Jul 20", text)


class Phase3MissingDataAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.temp_dir.name)
        self.runtime_root = build_phase3_fixture_runtime(self.base)
        clear_caches()
        self.env_patcher = patch.dict(
            os.environ, {"DATA_PIPELINE_DATA_ROOT": str(self.base)}
        )
        self.env_patcher.start()

    def tearDown(self) -> None:
        self.env_patcher.stop()
        clear_caches()
        self.temp_dir.cleanup()

    def test_missing_weather_year_and_missing_a3_year_fail_gracefully(self) -> None:
        farm_tables = (
            self.runtime_root
            / "growers"
            / "ia-grower"
            / "farms"
            / "iowa-demo-farm"
            / "derived"
            / "tables"
        )
        weather_path = farm_tables / "iowa_weather_2021_2025.csv"
        weather = pd.read_csv(weather_path)
        weather = weather.loc[
            ~(
                weather["field_id"].eq("ia-r4")
                & pd.to_datetime(weather["date"]).dt.year.eq(2025)
            )
        ]
        weather.to_csv(weather_path, index=False)

        a3_tables = (
            self.runtime_root / "eda" / "assignment-3-phase1" / "tables"
        )
        for filename in (
            "season_daily_weather.csv",
            "season_ndvi_observations.csv",
            "season_year_summary.csv",
            "season_crop_history.csv",
        ):
            path = a3_tables / filename
            frame = pd.read_csv(path)
            frame = frame.loc[~frame["year"].eq(2025)]
            frame.to_csv(path, index=False)

        clear_caches()
        at = AppTest.from_file(
            str(APP_DIR / "app.py"), default_timeout=90
        ).run()
        self.assertEqual(len(at.exception), 0)
        # Phase 5: Season Story is its own lazily rendered view.
        at.radio[0].set_value("Season Story").run()
        self.assertEqual(len(at.exception), 0)

        # Missing A3 2025 for ia-r3: graceful composite-only fallback with farm weather.
        year_select = next(
            item
            for item in at.sidebar.selectbox
            if item.label == "Growing-season year"
        )
        year_select.set_value(2025).run()
        self.assertEqual(len(at.exception), 0)
        text = "\n".join(
            [item.value for item in at.info]
            + [item.value for item in at.caption]
            + [item.value for item in at.warning]
            + [item.value for item in at.markdown]
        )
        self.assertIn("Assignment #3 daily weather was unavailable for this field-year", text)
        self.assertIn("Yearly NDVI composite metadata is available for ia-r3 in 2025", text)
        metrics = {metric.label: metric.value for metric in at.metric}
        self.assertIn("2025 NDVI composite", metrics)
        self.assertEqual(metrics["Season precipitation"], "4.09 in")

        # Missing farm weather 2025 for ia-r4: explicit Not available warning, no crash.
        field_select = next(
            item
            for item in at.sidebar.selectbox
            if item.label == "Field"
        )
        field_select.set_value("ia-r4").run()
        self.assertEqual(len(at.exception), 0)
        warning_text = "\n".join(item.value for item in at.warning)
        info_text = "\n".join(item.value for item in at.info)
        self.assertIn("Detailed NDVI is unavailable for ia-r4", warning_text)
        self.assertIn(
            "No field-specific daily weather is available for ia-r4 in 2025",
            info_text,
        )
        # The weather-record warning lives in the Weather view.
        at.radio[0].set_value("Weather").run()
        self.assertEqual(len(at.exception), 0)
        self.assertIn(
            "No 2021–2025 daily weather record is available for ia-r4 in 2025",
            "\n".join(item.value for item in at.warning),
        )
        self.assertEqual(len(at.get("plotly_chart")), 5)


class Phase3RuntimeValidationTests(unittest.TestCase):
    @unittest.skipUnless(
        (DEFAULT_DATA_ROOT / "data-pipeline").is_dir(),
        "default runtime data root is not available",
    )
    def test_real_runtime_a3_values_events_and_weather_comparisons(self) -> None:
        runtime_root = DEFAULT_DATA_ROOT / "data-pipeline"
        clear_caches()
        try:
            weather = load_weather(runtime_root)
            a3_daily = load_a3_daily_weather(runtime_root)
            a3_observations = load_a3_ndvi_observations(runtime_root)
            a3_summary = load_a3_year_summary(runtime_root)
            ndvi_yearly = load_ndvi_yearly_summary(runtime_root)
            crop_history = load_a3_crop_history(runtime_root)

            # Deterministically derived events must match the committed A3 audit table.
            events = detect_season_events(
                a3_daily, a3_observations, crop_history
            )
            report_path = (
                APP_DIR.parents[1]
                / "reports"
                / "assignment-3-season-storylines"
                / "tables"
                / "event_summary.csv"
            )
            self.assertTrue(report_path.is_file())
            committed = pd.read_csv(report_path)
            self.assertEqual(len(events), len(committed))
            compare_columns = [
                "year",
                "category",
                "date_start",
                "date_end",
                "value",
                "short_caption",
                "caption",
            ]
            derived_sorted = events[compare_columns].sort_values(
                ["year", "category", "date_start", "date_end", "value"]
            ).reset_index(drop=True)
            committed_sorted = committed[compare_columns].sort_values(
                ["year", "category", "date_start", "date_end", "value"]
            ).reset_index(drop=True)
            pd.testing.assert_frame_equal(
                derived_sorted,
                committed_sorted,
                check_dtype=False,
            )

            for year in range(2021, 2026):
                with self.subTest(year=year):
                    context = build_season_story_context(
                        weather,
                        a3_daily,
                        a3_observations,
                        a3_summary,
                        ndvi_yearly,
                        crop_history,
                        "ia-r3",
                        year,
                    )
                    summary = a3_summary.loc[
                        a3_summary["year"].eq(year)
                    ].iloc[0]
                    self.assertEqual(
                        context.availability.status, "observations"
                    )
                    self.assertEqual(
                        context.availability.observation_count,
                        int(summary["ndvi_observations"]),
                    )
                    self.assertEqual(context.availability.observation_count, 7)
                    self.assertEqual(len(context.daily), SEASON_DAYS)
                    self.assertEqual(len(context.observations), 7)
                    self.assertTrue(
                        (
                            context.observations["ndvi_p05"]
                            <= context.observations["ndvi_mean"]
                        ).all()
                    )
                    self.assertTrue(
                        (
                            context.observations["ndvi_mean"]
                            <= context.observations["ndvi_p95"]
                        ).all()
                    )
                    self.assertTrue(
                        (
                            context.observations["ndvi_p05"].notna()
                            & context.observations["ndvi_p95"].notna()
                        ).all()
                    )
                    self.assertAlmostEqual(
                        context.daily["precip_in"].sum(),
                        float(summary["precip_in_total"]),
                    )
                    self.assertAlmostEqual(
                        context.daily["gdd_f_cumulative"].iloc[-1],
                        float(summary["gdd_f_season_total"]),
                    )
                    self.assertAlmostEqual(
                        context.daily["temp_mean_f"].mean(),
                        float(summary["temp_mean_f_season"]),
                    )
                    self.assertAlmostEqual(
                        context.daily["temp_max_f"].max(),
                        float(summary["temp_max_f"]),
                    )
                    self.assertAlmostEqual(
                        context.daily["temp_min_f"].min(),
                        float(summary["temp_min_f"]),
                    )
                    self.assertEqual(
                        int((context.daily["temp_min_f"] <= FROST_F).sum()),
                        int(summary["frost_days"]),
                    )
                    self.assertEqual(
                        int((context.daily["temp_max_f"] >= HEAT_DAY_F).sum()),
                        int(summary["heat_days"]),
                    )
                    self.assertEqual(
                        int((context.daily["temp_max_f"] >= HOT_DAY_F).sum()),
                        int(summary["hot_days"]),
                    )
                    self.assertEqual(
                        context.max_gap_days,
                        int(summary["ndvi_max_gap_days"]),
                    )
                    self.assertIsNotNone(context.ndvi_peak)
                    self.assertAlmostEqual(
                        context.ndvi_peak["ndvi_mean"],
                        float(summary["ndvi_peak_mean"]),
                    )
                    self.assertEqual(
                        context.ndvi_peak["date"].strftime("%Y-%m-%d"),
                        str(summary["ndvi_peak_date"]),
                    )
                    weather_metrics = _expected_from_weather(
                        weather, "ia-r3", year
                    )
                    self.assertAlmostEqual(
                        context.daily["precip_in"].sum(),
                        weather_metrics["precip_in"],
                    )
                    self.assertAlmostEqual(
                        context.daily["gdd_f_cumulative"].iloc[-1],
                        weather_metrics["gdd_f"],
                    )

            gap_2021 = build_season_story_context(
                weather,
                a3_daily,
                a3_observations,
                a3_summary,
                ndvi_yearly,
                crop_history,
                "ia-r3",
                2021,
            )
            self.assertEqual(gap_2021.max_gap_days, 55)
            self.assertIn(
                "55-day NDVI observation gap between Apr 01 and May 26",
                gap_2021.gap_warnings[0]["caption"],
            )
            gap_2023 = build_season_story_context(
                weather,
                a3_daily,
                a3_observations,
                a3_summary,
                ndvi_yearly,
                crop_history,
                "ia-r3",
                2023,
            )
            self.assertEqual(gap_2023.max_gap_days, 47)
            self.assertEqual(
                [gap["days"] for gap in gap_2023.gap_warnings], [47]
            )
            self.assertEqual(
                build_season_story_context(
                    weather,
                    a3_daily,
                    a3_observations,
                    a3_summary,
                    ndvi_yearly,
                    crop_history,
                    "ia-r3",
                    2024,
                ).gap_warnings,
                (),
            )

            # Field/year alignment and comparisons across the real 2021-2025 records.
            metrics = build_field_year_metrics(weather)
            self.assertEqual(len(metrics), 50)
            self.assertTrue(metrics["weather_days"].eq(SEASON_DAYS).all())
            reference_dates_by_year: dict[int, list[pd.Timestamp]] = {}
            for field_id in ("ia-r1", "ia-r3", "ia-r4"):
                for year in range(2021, 2026):
                    context = build_weather_context(weather, field_id, year)
                    self.assertEqual(len(context.daily), SEASON_DAYS)
                    dates = context.daily["date"].tolist()
                    if year not in reference_dates_by_year:
                        reference_dates_by_year[year] = dates
                    self.assertEqual(dates, reference_dates_by_year[year])
                    self.assertEqual(
                        context.daily["season_day"].tolist(), list(range(1, 215))
                    )
                    expected = _expected_from_weather(weather, field_id, year)
                    self.assertAlmostEqual(
                        context.selected_metrics["precip_in"],
                        expected["precip_in"],
                    )
                    self.assertAlmostEqual(
                        context.selected_metrics["gdd_f"],
                        expected["gdd_f"],
                    )
                    self.assertAlmostEqual(
                        float(context.monthly_selected["precip_in"].sum()),
                        expected["precip_in"],
                    )
            heatmap = build_seasonal_precip_heatmap(metrics, "ia-r3", 2023)
            self.assertEqual(heatmap.data[0].z.shape, (10, 5))
            self.assertEqual(len(heatmap.layout.shapes), 1)

            # Availability states for the real runtime.
            for field_id in ("ia-r1", "ia-r2"):
                availability = build_ndvi_availability(
                    ndvi_yearly, a3_observations, field_id, 2023
                )
                self.assertEqual(availability.status, "composite_only")
                self.assertIsNotNone(availability.scene_count)
                self.assertGreater(availability.scene_count, 0)
            for field_id in FIELD_IDS[3:]:
                context = build_season_story_context(
                    weather,
                    a3_daily,
                    a3_observations,
                    a3_summary,
                    ndvi_yearly,
                    crop_history,
                    field_id,
                    2023,
                )
                self.assertEqual(context.availability.status, "unavailable")
                self.assertEqual(len(context.daily), SEASON_DAYS)
        finally:
            clear_caches()


if __name__ == "__main__":
    unittest.main()
