---
name: field-season-dashboard
description: >
  Single field-year season dashboard subskill for My Farm Advisor. Use when a
  request needs one field and one year rendered as a focused NDVI-plus-weather
  dashboard: the seasonal greenness curve with phenology markers, greenness
  against cumulative heat and water, the season's precipitation and GDD, and a
  headline metrics panel. Static PNG plus CSV/JSON tables; no interactive
  framework and no multi-field comparison.
license: Apache-2.0
metadata:
  author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  version: "0.1.0"
  skill-author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  skill-version: "0.1.0"
---

# Field Season Dashboard

Use this nested EDA subskill to prototype or report a single field-year as one
page. It reads the satellite NDVI scenes and the daily weather the pipeline has
already written for the field, derives the same phenology metrics the NDVI
phenology EDA uses, and renders a six-panel dashboard plus data tables.

## Start Here

- Read [README.md](README.md) for the overview, inputs, outputs, and the reference field-year.
- Read [GUIDE.md](GUIDE.md) for panel definitions, flags, and troubleshooting.
- Read [INDEX.md](INDEX.md) for file-level navigation.
- Read [PROVENANCE.md](PROVENANCE.md) before changing inputs, sources, or the palette.
- Open [`../../data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py) for the generator, and [`../../data-pipeline/src/scripts/lib/ndvi_season.py`](../../data-pipeline/src/scripts/lib/ndvi_season.py) for the shared NDVI/weather helpers it uses.

## When To Use

Use this subskill when a request asks for:

- one field, one year, on a single page, pairing NDVI with weather;
- a prototype plot for a specific field-season before scaling to a report;
- the derived season start, peak, season end, length, amplitude, and integrated NDVI for one field-year;
- the season's water (precipitation) and heat (GDD) alongside the greenness curve;
- daily precipitation, temperature and extremes, cumulative GDD, and NDVI on a shared growing-season axis with notable events and coverage checks.

Do not use it for: multi-field or multi-year comparison (use
[`../ndvi-phenology-eda/SKILL.md`](../ndvi-phenology-eda/SKILL.md) or
[`../field-eda/SKILL.md`](../field-eda/SKILL.md)); live or interactive
dashboards; report/PDF assembly; or anything that needs a new data download.

## Comparison Axes

It is deliberately single-scope:

| Axis | Coverage |
| --- | --- |
| Within a field over time | the whole season, scene by scene |
| Across fields within a grower | — (not this subskill) |
| Across growers | — (not this subskill) |
| NDVI vs weather | heat (cumulative GDD) and temperature (daily min/max/mean) |

## Runtime Contract

- `DATA_PIPELINE_DATA_ROOT` is required, absolute, and outside this repository.
- Inputs are read from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/`:
  - `boundary/field_boundaries.geojson`
  - `fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif`
  - `fields/<field>/weather/daily_weather.csv`
  - `fields/<field>/derived/tables/ndvi_year_crop_join.csv`
  - `fields/<field>/derived/summaries/ndvi_yearly_summary.json`
- Run the generator from the installed runtime copy, not from this checkout:
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python ${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py ...`
- Refresh the runtime source after editing the generator or the shared lib:
  `./data-pipeline/scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none`.

## Output

Everything lands under:

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-dashboard/output/<run-name>/
```

The reference run is `--grower il-grower --field il-1 --year 2023 --run-name assignment-3`.
It writes a six-panel dashboard PNG and a focused four-panel PNG
(NDVI, precipitation, temperature/extremes, cumulative GDD) on one shared
growing-season axis, both with event callouts and generated captions, plus a
daily aligned weather+NDVI table, per-scene NDVI and daily weather tables, a
metrics JSON (phenology, season water/heat, coverage checks, notable events), and
a manifest. The time-series panels share one Mar 1 – Nov 30 axis, while the
water/heat totals keep the April–September window. Outputs are runtime
artifacts and must not be committed.

## Command

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  src/scripts/reporting/generate_field_season_dashboard.py \
  --grower il-grower --field il-1 --year 2023 \
  --run-name assignment-3
```

## Story Contract

The dashboard must show what the data supports. On the reference field-year:

- `il-1` 2023 (Corn) has 15 scenes across the season (7 Sentinel-2, 8 Landsat);
- the shared Mar 1–Nov 30 axis is covered complete by weather (275/275 days); the largest NDVI gap is 48 days (Mar 1 → Apr 18), with a 30-day May–Jun gap, so the field-year is flagged sparse;
- peak NDVI 0.87 on Aug 16, season start Jun 20, season end Oct 3;
- 417 mm April–September precipitation and 1,828 °C-day season GDD.

Label gaps and sparse sampling rather than smoothing them over.

## Related

- [../INDEX.md](../INDEX.md) — EDA subtree index.
- [../ndvi-phenology-eda/SKILL.md](../ndvi-phenology-eda/SKILL.md) — the multi-field phenology EDA that shares the metric definitions.
- [../field-eda/SKILL.md](../field-eda/SKILL.md) — the boundary/CDL/weather sibling EDA.
- [../../data-pipeline/README.md](../../data-pipeline/README.md) — runtime setup and pipeline commands.
