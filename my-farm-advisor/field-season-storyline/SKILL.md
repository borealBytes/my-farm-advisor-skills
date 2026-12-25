---
name: field-season-storyline
description: "Use when generating one aligned field-year weather and Sentinel NDVI storyline dashboard."
license: Apache-2.0
---

# Field-season storyline

Use this skill for a focused field-year mini-dashboard, not a farm-wide report.

## Start here

Read `README.md`, then run `scripts/generate_dashboard.py` with an explicit runtime
root, grower, farm, field, and year. The workflow requires a CDL crop-year table,
Sentinel NDVI rasters, and field-level `weather/daily_weather.csv` under the
external `${DATA_PIPELINE_DATA_ROOT}/data-pipeline` tree.

The generator validates CDL and weather coverage, masks NDVI to the field boundary, aligns data to the Sentinel observation window, and writes one four-panel PNG plus a JSON metrics sidecar. The dashboard panels are NDVI, precipitation with cumulative season total, temperature/extremes, and cumulative GDD. Runtime data remain outside the repository; the required output figure and small metrics sidecar are saved in the skill outputs directory.

See `README.md` for the selected example and rerun command.
