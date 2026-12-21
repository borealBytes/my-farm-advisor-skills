---
name: field-season-dashboard
description: >
  Build a reusable, evidence-based field-season dashboard for one field and
  year from approved data-pipeline inputs. Aligns Sentinel-2 field-masked NDVI
  observations with daily precipitation, temperature extremes, and cumulative
  GDD on one growing-season axis, with deterministic event annotations,
  captions, and validation outputs.
version: 1.0.0
author: Boreal Bytes
tags: [weather, ndvi, sentinel-2, gdd, dashboard, field-season, cdl]
---

# Workflow: field-season-dashboard

## Purpose

Use this workflow when the task is a focused, reusable field-season storyline
for one field and one year rather than a multi-field research report. It reads
only approved runtime inputs, computes a shared April 1–September 30 timeline,
renders four aligned panels, and records provenance plus validation evidence.

## Approved inputs

All inputs come from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`:

- `growers/<grower>/farms/<farm>/fields/<field>/boundary/field_boundary.geojson`
- `growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv`
- `growers/<grower>/farms/<farm>/fields/<field>/satellite/sentinel/manifest.json`
  and the referenced `*_ndvi.tif` scenes
- `growers/<grower>/farms/<farm>/derived/tables/<farm_prefix>_<year>_cdl.csv`

The workflow does not download data, regenerate CDL tables, or modify existing
validated datasets.

## Start here

1. Read [`README.md`](README.md) for the definitions, thresholds, command, and
   limitations.
2. Read [`AGENTS.md`](AGENTS.md) for local edit and validation rules.
3. Run the CLI from the repository root:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime

python my-farm-advisor/weather/field-season-dashboard/scripts/run_field_season_dashboard.py \
  --field ia-r3 --year 2023 \
  --repo-output reports/assignment-3/dashboards/ia-r3_2023_field_season_dashboard.png
```

The command auto-discovers the grower and farm when omitted. Use `--grower` and
`--farm` to make the selection explicit.

## Outputs

Runtime sidecars and the canonical runtime PNG are written under the field's
`derived/dashboards/` directory by default:

- `<field>_<year>_field_season_dashboard.png`
- `<field>_<year>_manifest.json`
- `<field>_<year>_validation.json`
- `<field>_<year>_seasonal_weather.csv`
- `<field>_<year>_ndvi_observations.csv`
- `<field>_<year>_events.csv`
- `<field>_<year>_caption.txt`

When `--repo-output` is supplied, the identical PNG is copied to that
repository-accessible path. Runtime sidecars remain outside Git.

## Scope boundary

The current repository deliverable covers field `ia-r3` for **2021, 2022,
2023, 2024, and 2025**. The 2019–2023 CDL tables are existing validated inputs;
the additive 2024 and 2025 farm CDL tables were derived separately under the
approved Assignment 3 expansion using the existing `extract_crop_composition`
methodology. The dashboard workflow itself only reads those tables and does not
regenerate or modify CDL data. Expanding to other fields/years or deriving
additional CDL tables requires separate approval.
