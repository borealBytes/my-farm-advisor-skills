---
name: season-storylines
description: Build publication-quality field-season weather and NDVI storylines from validated Phase 1 tables. Produces one four-panel PNG per year with discrete Sentinel-2 NDVI observations, modeled daily precipitation and temperature, cumulative GDD, and fixed-threshold event callouts.
version: 1.0.0
author: Boreal Bytes
tags: [eda, time-series, ndvi, weather, gdd, dashboards, static-output]
---

# Workflow: season-storylines

## Description

Turn one field's validated daily weather and field-masked Sentinel-2 NDVI tables
into a small set of review-ready dashboards. Each PNG is a four-panel season
story on a shared April 1 - October 31 calendar:

1. NDVI at actual acquisition dates, with the 5th-95th percentile band.
2. Daily precipitation in inches.
3. Daily high and low temperature in degrees Fahrenheit.
4. Cumulative capped base-10 degC GDD, presented in degF-days.

Every figure states the crop and year, annotates fixed-threshold weather and
NDVI events, and labels NASA POWER weather as modeled data. NDVI is never
interpolated: a dashed connector is explicitly labelled as a connector between
discrete observations.

## When to Use This Workflow

- A field has quality-controlled NDVI observations and daily weather for one or
  more seasons.
- You need a reproducible visual story rather than a one-off plot.
- You need gaps in satellite coverage to stay visible.
- You need crop context and event callouts that trace back to tables.

Do not use it for yield analysis, irrigation inference, soil, terrain, or
multi-field comparison. Use `../field-level-eda/GUIDE.md` for cross-farm EDA.

## Inputs

The workflow consumes Phase 1 tables, not raw rasters:

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/assignment-3-phase1/tables/
├── season_daily_weather.csv
├── season_ndvi_observations.csv
├── season_ndvi_panel.csv
├── season_crop_history.csv
└── season_year_summary.csv
```

Build or refresh those tables with
`../../data-pipeline/src/scripts/eda/season_storylines_data.py`. Required
weather columns include `date`, `year`, `precip_in`, `temp_max_f`,
`temp_min_f`, and `gdd_f_cumulative`. Required NDVI columns include
`scene_date`, `year`, `ndvi_mean`, `ndvi_p05`, `ndvi_p95`,
`valid_pixel_fraction`, and `used_in_panel`.

## Runner

The runner is deployed by `install.sh` into the runtime source tree:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"

"$PY" scripts/reporting/render_season_storylines.py \
  --field ia-r3 \
  --out /absolute/path/to/repo/my-farm-advisor/data-pipeline/reports/assignment-3-season-storylines
```

`--out` may point inside the repository when the PNGs are a committed
deliverable; without `--out` the renderer writes under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/assignment-3-storylines`.

| Flag | Default | Meaning |
|---|---|---|
| `--field` | `ia-r3` | Field slug used in titles and filenames |
| `--tables-dir` | runtime `eda/assignment-3-phase1/tables` | Phase 1 table directory |
| `--out` | runtime `eda/assignment-3-storylines` | Report root for `figures/` and `tables/` |
| `--years` | `2021 2022 2023 2024 2025` | Seasons to render |
| `--dpi` | `200` | PNG resolution (2800 x 4200 px at the default figure size) |
| `--check-only` | off | Validate existing outputs without redrawing |

Validate after rendering:

```bash
"$PY" scripts/tests/check_season_storylines.py \
  --report-dir /absolute/path/to/repo/my-farm-advisor/data-pipeline/reports/assignment-3-season-storylines
```

## Output contract

```
<out>/
├── figures/
│   ├── fig_<field>_2021_season_storyline.png
│   ├── fig_<field>_2022_season_storyline.png
│   ├── fig_<field>_2023_season_storyline.png
│   ├── fig_<field>_2024_season_storyline.png
│   └── fig_<field>_2025_season_storyline.png
├── tables/
│   ├── event_summary.csv
│   └── event_summary.json
└── manifest.json
```

`event_summary.csv` is the audit trail for every callout: year, crop, category,
dates, value, unit, full caption, short caption, source table, and priority.
`manifest.json` records input hashes, parameters, thresholds, package versions,
output hashes, and the validation checks.

## Panels

| Panel | Data | Notes |
|---|---|---|
| A | Sentinel-2 NDVI mean, p05, p95 | Actual acquisition dates; dashed line is a connector only |
| B | Daily precipitation (in) | NASA POWER modeled; heavy-rain and dry-spell callouts |
| C | Daily Tmax/Tmin (degF) | 95 degF hot-day and 32 degF frost thresholds; frost dates |
| D | Cumulative GDD (degF-days) | Capped base 10 degC / 30 degC; 2,000 degF-day milestone |

## Event thresholds

| Event | Rule |
|---|---|
| Early/late NDVI gap | Consecutive used observations >= 45 days apart |
| NDVI peak | Maximum field-masked mean observation |
| Mean NDVI change | Absolute change between consecutive observations >= 0.20 |
| Heavy rain | Daily precipitation >= 1.00 in |
| Hot day | Daily Tmax >= 95 degF |
| Dry spell | >= 14 consecutive days below 0.01 in/day |
| Frost window | Last spring and first autumn day with Tmin <= 32 degF |
| GDD milestone | First day cumulative GDD reaches 2,000 degF-days |

Thresholds are renderer constants in
`../../data-pipeline/src/scripts/lib/season_storylines.py`.

## Method and units

- NDVI: field-masked mean of valid pixels inside the field boundary; only
  finite values in [-1, 1] count. Phase 1 QC rejects a scene when the valid
  field-pixel fraction is below 0.50.
- Weather: NASA POWER daily values. Model output, not an on-farm gauge.
- GDD: `max(0, (min(T2M_MAX, 30 degC) + T2M_MIN) / 2 - 10 degC)`, accumulated
  daily, then converted with `degF-day = degC-day * 9/5`. Base 50 degF, cap
  86 degF.
- Temperature: `degF = degC * 9/5 + 32`.
- Precipitation: `in = mm / 25.4`.
- NDVI connection lines are visual connectors between acquisition dates. No
  daily NDVI values are created.

## Limitations

- Seven in-season NDVI acquisitions per year cannot resolve daily canopy change.
- CDL is a 30 m annual primary-class map; double crops and cover crops are not
  resolved.
- NASA POWER is gridded model data at 0.5 x 0.625 degrees, not field-level
  sensing.
- Event thresholds are fixed for comparability across years, not tuned to this
  field.
- Shared-calendar co-movement is descriptive. The figures do not attribute NDVI
  changes to weather.
- One field, five seasons: no statistical inference and no yield, management,
  irrigation, or economic data.

## Related

- Field-level EDA: [../field-level-eda/GUIDE.md](../field-level-eda/GUIDE.md)
- Assignment #3 report: [../../data-pipeline/reports/assignment-3-season-storylines/README.md](../../data-pipeline/reports/assignment-3-season-storylines/README.md)
- Phase 1 table builder: `../../data-pipeline/src/scripts/eda/season_storylines_data.py`
