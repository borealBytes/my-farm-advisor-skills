# Grower KPI Dashboard Provenance

This file records the sources, licences, and policy decisions for the grower KPI
dashboard subskill. The generated HTML page, metrics JSON, and manifest are
runtime artifacts and stay outside this repository.

## What this is

This subskill is a **dashboard companion**, not a replacement, and a
**grower-scoped sibling** of the all-growers
[farm KPI dashboard](../farm-kpi-dashboard/PROVENANCE.md). It reads data the
pipeline and the static EDA subskills already produced and renders one
interactive **sustainability** dashboard for a single grower. It does not change,
re-run, or supersede any static PNG/PDF/CSV output, and it introduces no new data
source:

- **Assignment 2** — the field EDA figures and two-page PDF stay canonical
  ([`../field-eda/SKILL.md`](../field-eda/SKILL.md)); this subskill reads its
  `field_metrics.csv` for the field-count, acreage, and rainfall KPIs.
- **Assignment 3** — the NDVI phenology figures stay canonical
  ([`../ndvi-phenology-eda/SKILL.md`](../ndvi-phenology-eda/SKILL.md)); this
  subskill reads its `seasonal_series.csv` and `field_phenology_metrics.csv` for
  the NDVI KPI.
- **Soil** — the per-field SSURGO summaries are the pipeline's soil product
  ([`../../soil/ssurgo-soil/GUIDE.md`](../../soil/ssurgo-soil/GUIDE.md)); this
  subskill derives the soil health score from them.
- **Weather** — the per-field NASA POWER daily weather the pipeline already
  downloads feeds the weather-analysis panels; the subskill adds no download of
  its own.

## Data sources

All upstream data arrives through the same pipeline outputs the static subskills
use; no new downloads happen here:

- **Field boundaries and metrics** — `eda/field-eda/output/<run-name>/field_metrics.csv`
  (USDA NASS Crop Sequence Boundaries via the FIBOA GeoParquet mirror, public
  domain; NASA POWER weather, open, attribution required).
- **NDVI scenes** — `eda/ndvi-phenology-eda/output/<run-name>/seasonal_series.csv`
  and `field_phenology_metrics.csv` (Sentinel-2 Copernicus data, Landsat USGS
  public domain).
- **Soil** — `growers/<grower>/farms/<farm>/fields/<field>/soil/ssurgo_summary.csv`
  (USDA NRCS SSURGO, public domain). The Field Variability Rating also reads the
  sibling `ssurgo_full.csv` (per-mukey horizon properties) and
  `ssurgo_soil_types.geojson` (map-unit polygons) for the same field.
- **Weather** — `growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv`
  (NASA POWER daily means, open, attribution required).
- **Boundaries** — `growers/<grower>/farms/<farm>/fields/<field>/boundary/field_boundary.geojson`
  (USDA NASS Crop Sequence Boundaries via the FIBOA GeoParquet mirror, public
  domain); the geospatial maps draw these real field polygons.

See [`../farm-kpi-dashboard/PROVENANCE.md`](../farm-kpi-dashboard/PROVENANCE.md)
for the full upstream records and the derived-metric definitions (soil health
score, sustainability scales, the five soil-health metrics, the environmental
stress score, and the texture label). This subskill derives the same metrics from
the same inputs; only the field scope differs.

## Derived metrics

The derived metrics are identical to the all-growers dashboard — the Sustainability
Index (the composite of the four levers), Soil Health, Crop Stress, Conservation
Priority, Field Variability, the environmental-stress score, and the texture label
— computed over the grower's fields instead of the whole operation. The
`sustainability` block in `grower_kpi_metrics.json` echoes the index mean, the
lever means, and the coverage. See
[`../farm-kpi-dashboard/PROVENANCE.md`](../farm-kpi-dashboard/PROVENANCE.md) for
their definitions, scales, and coverage rules. The same caveats apply: the soil
health score is a documented heuristic, not a validated agronomic index; the
metrics use pooled all-year NDVI; and Field Variability is within-field soil
heterogeneity from SSURGO map units, not NDVI or yield variability.

## Plotly

- **Library**: Plotly.py (`plotly>=5.20`), MIT licensed, listed in
  `data-pipeline/requirements.txt`.
- **Delivery**: Plotly.js is inlined with `plotly.offline.get_plotlyjs()`, so the
  page is self-contained and needs no CDN. That is why it is a few megabytes.
- **No external services**: the page does not call Plotly Cloud, Chart Studio, or
  any chart-hosting service. Grower data stays private.
- **Maps are schematic**: the geospatial maps draw real field polygons on a plain
  land outline (`go.Choropleth` + `go.Scattergeo`); they load no basemap tiles,
  tokens, or CDN assets, so the page stays self-contained.
- **No Dash app**: this subskill ships a static page only. The all-growers
  subskill's opt-in local Dash app already filters by grower interactively, so no
  `dash` dependency is added here.

## Manifest input record

`manifest.json` records what each run used, with the same shape as the all-growers
manifest plus the grower parameter:

- `action` — `grower_kpi_dashboard`.
- `params` — `{grower, run_name}`.
- `field_eda` — the input CSV path and its SHA-256.
- `phenology` — the input CSV path and its SHA-256.
- `soil` — the count and paths of the SSURGO summary files read.
- `weather` — the count and paths of the daily-weather files read.
- `boundaries` — the count and paths of the field-boundary GeoJSON files read.
- `kpis` — the headline KPI values for the grower.
- `soil_metric_scales`, `soil_metric_coverage`, `soil_metric_means`, and
  `soil_metrics` (in `grower_kpi_metrics.json`) — the same five soil-health metric
  scales, coverage, means, and per-field values, scoped to the grower.
- `sustainability` (in `grower_kpi_metrics.json`) — the grower's index mean, the
  four lever means, and the scored/soil coverage.
- `caveats` — the shared story caveats.

## Policy decisions

- **Additive.** No static output is modified; this only adds one grower page.
- **No new downloads.** Every input is a persisted pipeline output.
- **Privacy.** A self-contained page only, no chart-hosting services. No server is
  exposed.
- **Runtime-only outputs.** Artifacts are written under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/grower-kpi-dashboard/output/<grower>/<run-name>/`
  and must not be committed.
- **Determinism.** Explicit `div_id`s, sorted iteration, a fixed palette, and no
  embedded timestamps make repeated runs byte-identical for a given Plotly
  version.

## Code

[`../../data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py)
was written for this subskill. It adds the `--grower` filter and the per-grower
output layout on top of the shared code: the KPI math, figures, and the
`filter_frames_to_grower()` helper in
[`../../data-pipeline/src/scripts/lib/farm_kpi.py`](../../data-pipeline/src/scripts/lib/farm_kpi.py),
and the page builder in
[`../../data-pipeline/src/scripts/lib/farm_kpi_page.py`](../../data-pipeline/src/scripts/lib/farm_kpi_page.py),
which the all-growers generator
([`generate_farm_kpi_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py))
also imports. None of it is copied from an external skill.
