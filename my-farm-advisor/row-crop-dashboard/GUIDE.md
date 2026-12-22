---
name: row-crop-dashboard
description: >
  Build, validate, and serve the configuration-driven Phase 3 integrated
  agricultural data model, Phase 4 analytical metrics and soil intelligence
  layer, Phase 5 read-only Streamlit dashboard, and opt-in Phase 6
  metadata-verified Sentinel-2 BOA_ADD_OFFSET correction with separately
  versioned outputs for the Row Crop Intelligence Data Dashboard. Integrates
  approved field boundaries, weather, crop composition, Sentinel-2/Landsat NDVI
  observations, and static SSURGO/SoilGrids soil properties with provenance,
  coverage manifests, descriptive metrics, benchmarking, validation evidence,
  and interactive grower/farm/field/year views.
version: 1.1.0
author: Boreal Bytes
tags: [row-crop, dashboard, integrated-data, analytics, weather, ndvi, soil, cdl, provenance, streamlit]
---

# Workflow: row-crop-dashboard

## Purpose

Use this workflow to build or validate the grower/farm-level integrated
agricultural data model for the Row Crop Intelligence Data Dashboard. It is
read-only and configuration-driven: it discovers the configured grower, farm,
fields, and years, validates inputs, and writes integrated tables plus a
coverage/provenance manifest and validation report under the farm's
`derived/integrated/` directory.

## Start here

1. Read [`README.md`](README.md) for scope, outputs, analytical rules, and
   limitations.
2. Read [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md) and
   [`docs/SCHEMAS.md`](docs/SCHEMAS.md) before consuming columns or joining
   tables. Read [`docs/ANALYTICS.md`](docs/ANALYTICS.md) for Phase 4 metric
   definitions, formulas, output paths, and limitations. Read
   [`docs/DASHBOARD.md`](docs/DASHBOARD.md) for the Phase 5/6 Streamlit app and
   [`docs/NDVI_AUDIT.md`](docs/NDVI_AUDIT.md) for the verified Sentinel-2 vs
   Landsat scaling audit and Phase 6 correction provenance.
3. Read [`AGENTS.md`](AGENTS.md) for local edit and validation rules.
4. Use the configuration [`config/story_east_phase3.json`](config/story_east_phase3.json)
   (integrated data model), [`config/story_east_phase4.json`](config/story_east_phase4.json)
   (analytical layer), or
   [`config/story_east_phase6.json`](config/story_east_phase6.json)
   (corrected Sentinel-2 `-v2` outputs; see commands below) and run:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime

PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/build_integrated_data.py

PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_integrated_data.py \
  --reproducibility --hash-all-baseline

# Phase 4 analytical metrics and soil intelligence
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/build_analytics.py

PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_analytics.py \
  --reproducibility --hash-all-baseline

# Phase 5 legacy interactive dashboard (read-only default)
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m streamlit run my-farm-advisor/row-crop-dashboard/app.py

PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --hash-all-baseline

# Phase 6 corrected Sentinel-2 versioned outputs (opt-in; preserves legacy outputs)
CONFIG=my-farm-advisor/row-crop-dashboard/config/story_east_phase6.json
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/build_integrated_data.py --config "$CONFIG"
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_integrated_data.py \
  --config "$CONFIG" --reproducibility
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/build_analytics.py --config "$CONFIG"
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_analytics.py \
  --config "$CONFIG" --reproducibility --hash-all-baseline

# Phase 6 corrected dashboard launch and validation
DASHBOARD_DATA_VERSION=phase6 \
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m streamlit run my-farm-advisor/row-crop-dashboard/app.py
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --config "$CONFIG" --hash-all-baseline
```

For the final project overview, external runtime requirements, and reviewer
instructions, read [`reports/final-project/README.md`](../../reports/final-project/README.md).

## Outputs

Phase 3 runtime outputs under
`growers/<grower>/farms/<farm>/derived/integrated/`:

- `field_master.geojson`, `field_master.csv` (10 fields)
- `field_year_master.csv` (50 field-years)
- `daily_weather.csv` (18,260 calendar-day rows)
- `ndvi_observations.csv` (863 sensor-separated observations)
- `soil_properties.csv` (1,838 static long property rows)
- `soil_ssurgo_summary.csv` (10 fields)
- `data_coverage_by_field_year.csv` (50 field-years)
- `data_coverage_manifest.json` (provenance, coverage, definitions, units, hashes)
- `validation_report.json` (validation results)

Phase 4 runtime outputs under
`growers/<grower>/farms/<farm>/derived/analytics/`: 28 CSV tables, plus
`farm_summary.json`, `insights.json`, `analytics_manifest.json`, and
`validation_report.json` (see [`docs/ANALYTICS.md`](docs/ANALYTICS.md)).

Phase 5/6 is a read-only Streamlit application (`app.py`) over the validated
runtime outputs with six sections: Farm Overview, Interactive Field Map,
Weather & Climate, NDVI & Vegetation (Sentinel-2 and Landsat separate), Soil
Intelligence (SSURGO and SoilGrids separate, static only), and Coverage &
Provenance. It writes no runtime files. Legacy mode reads
`derived/integrated/` and `derived/analytics/`; Phase 6 mode
(`DASHBOARD_DATA_VERSION=phase6`) reads `derived/integrated-v2/` and
`derived/analytics-v2/`. See [`docs/DASHBOARD.md`](docs/DASHBOARD.md).

Runtime datasets stay outside Git. Repository deliverables are documentation,
unit tests, and concise reports under `reports/final-project/phase-3/`,
`reports/final-project/phase-4/`, `reports/final-project/phase-5/`,
`reports/final-project/phase-6/`, and the final project reports at
`reports/final-project/`.

## Scope boundary

Approved scope is `ia-story-grower` / `story-east-farm`, Story County, Iowa,
all 10 fields (`ia-r1`–`ia-r10`), 2021–2025. This workflow does not expand to
Illinois or Nebraska, estimate yield, make causal or management claims,
classify agronomic risk, compute a composite soil-health score, or combine
Sentinel-2 and Landsat NDVI. Existing Assignment 1–3 runtime outputs, legacy
NDVI joins, Phase 3 integrated outputs, Phase 4 analytical outputs, and Phase 6
versioned outputs are read-only and must remain unchanged; only explicitly
configured `-v2` directories are written by Phase 6 build commands.
