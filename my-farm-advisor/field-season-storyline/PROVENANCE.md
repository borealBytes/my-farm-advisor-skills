# Provenance — field-season storyline

## Purpose

Assignment #03 reusable workflow for a single field-year aligned weather and vegetation dashboard.

## Approved input area

All runtime inputs are read from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline` and are not copied into Git.

- CDL crop-year table: `growers/illinois-grower/farms/illinois-farm/derived/tables/illinois_2023_cdl.csv`
- Selected CDL record: `field_id=il-r1`, `year=2023`, `crop_code=5`, `crop_name=Soybeans`, `pct=99.06`, `crop_source=cdl`
- Weather: `growers/illinois-grower/farms/illinois-farm/fields/il-r1/weather/daily_weather.csv`
- Sentinel NDVI: `growers/illinois-grower/farms/illinois-farm/fields/il-r1/satellite/sentinel/2021–2023/` (9 scenes per year; full monthly coverage in manifest)

## Processing

- NDVI is the mean of valid pixels inside the selected field boundary in each dated Sentinel NDVI raster; pixels outside the boundary are masked.
- The shared season window is the first through last valid Sentinel observation: 2023-03-26 through 2023-11-23.
- Weather is filtered to that same window.
- Precipitation uses `PRECTOTCORR` in millimetres.
- Temperature uses `T2M`, `T2M_MIN`, and `T2M_MAX` in degrees Celsius.
- GDD uses base 10 °C and `max(((TMAX + TMIN) / 2) - 10, 0)` with no upper cap; cumulative accumulation begins on the day after the last in-season date with `TMIN <= 0 °C`.
- The fastest GDD event is the maximum sum across a complete seven-consecutive-day window.
- The longest dry spell uses daily precipitation below 1 mm; missing dates break spells.

## Generated artifacts

The all-years runner found valid CDL, Sentinel, and weather coverage for 2021–2023. It generated one four-panel image and JSON sidecar per year under `outputs/assignment-3/`. Each figure has the required order: NDVI, precipitation, temperature/extremes, and cumulative GDD.

- 2021 Soybeans (`pct=98.31`), Sentinel window 2021-03-03–2021-11-28
- 2022 Corn (`pct=98.68`), Sentinel window 2022-03-16–2022-11-06
- 2023 Soybeans (`pct=99.06`), Sentinel window 2023-03-26–2023-11-23

Years 2024–2025 have Sentinel and weather files but no matching field CDL tables in the available runtime inputs; they are excluded rather than assigned inferred crops. The images and small JSON metrics are required submission outputs; raw runtime datasets remain external and ignored.
