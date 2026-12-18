# Farm KPI Dashboard Provenance

This file records the sources, licences, and policy decisions for the farm KPI
dashboard subskill. The generated HTML page, metrics JSON, and manifest are
runtime artifacts and stay outside this repository.

## What this is

This subskill is a **dashboard companion**, not a replacement. It reads data the
pipeline and the static EDA subskills already produced and renders one
interactive **sustainability** dashboard beside them. It does not change, re-run,
or supersede any static PNG/PDF/CSV output, and it introduces no new data source:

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
  downloads feeds the exploratory monthly rainfall-trend panel; the subskill adds
  no download of its own.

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

See [`../field-eda/PROVENANCE.md`](../field-eda/PROVENANCE.md),
[`../ndvi-phenology-eda/PROVENANCE.md`](../ndvi-phenology-eda/PROVENANCE.md), and
[`../../soil/ssurgo-soil/GUIDE.md`](../../soil/ssurgo-soil/GUIDE.md)
for the full upstream records.

## Derived metrics

- **Soil health score** is a heuristic composite of five SSURGO summary
  components. The reference scales live in the generator constants and are
  echoed into `farm_kpi_metrics.json` under `soil_score_scales`. It is a
  documented heuristic, not a validated agronomic index.
- **Sustainability Index** is the per-field mean of four levers — rotation
  diversity (`cdl_rotation_shannon` normalised against `ln(5)`), rotation balance
  (corn–soy share against an even split), climate balance
  (`100 − mean(water_stress, heat_stress)`), and soil health — computed with
  `skipna`, so it covers every field (the soil lever contributes only where SSURGO
  soil exists). It is a context scale, not a target. **Conservation Priority** (the
  mean of the soil-health, erosion, water, and diversity deficits) flags where
  intervention earns the most and covers the soil fields only. The index mean, the
  four lever means, the per-grower index means, and the scored/soil coverage are
  echoed into `farm_kpi_metrics.json` under `sustainability`.
- **Average NDVI** is the mean of cloud-screened scene values, a greenness
  index, not a biophysical crop variable.
- **Exploratory panels** (pH distribution, NDVI by field, environmental
  correlation, field ranking) are descriptive. The correlation panel runs on
  complete-case fields only — six fields here — so it is a screening aid, not a
  statistical test, and the page labels its sample size.
- **Weather analysis** derives seasonal rainfall and GDD from the per-field NASA
  POWER daily weather. GDD uses the field-EDA convention (mean method, base 10 °C,
  Apr–Sep), so it reconciles with `gdd_seasonal_mean`. Anomalies are relative to
  the 2021–2025 monthly record, **not** a 30-year climate norm. The
  weather-to-NDVI outcome panel covers the six fields with scenes (30 field-years)
  and is an exploratory association, not a yield model. The season window, GDD
  base, baseline years, and outcome sample size are echoed into
  `farm_kpi_metrics.json` under `weather_context`.
- **Soil-health metrics** are five documented heuristics built from the same
  SSURGO and field outputs: Soil Health (the composite above), Sustainability
  (rotation diversity/balance, climate balance, soil health), Crop Stress (water,
  heat, erosion, vegetation), Conservation Priority (soil-health, erosion, water,
  and diversity deficits), and Field Variability (map-unit mix plus area-weighted
  clay/AWC/pH spread from `ssurgo_soil_types.geojson` and `ssurgo_full.csv`). Soil
  Health, Conservation Priority, and Field Variability cover only the six fields
  with SSURGO soil; Sustainability and Crop Stress cover all 30 fields from the
  components each one has. Conservation Priority is a relative prioritisation, and
  Field Variability is spatial soil heterogeneity, not NDVI or yield variability.
  Scales, coverage, means, and per-field values are echoed into
  `farm_kpi_metrics.json` under `soil_metric_scales`, `soil_metric_coverage`,
  `soil_metric_means`, and `soil_metrics`.
- **Environmental stress** is a documented heuristic composite over the
  components available for each field: water (seasonal rain vs 600/420 mm), heat
  (GDD vs 1600/2200), erosion (`erosion_risk`), and vegetation (mean NDVI vs
  0.5/0.2), averaged with `skipna`. It is relative and exploratory, not a
  validated stress index; the scales are echoed into `farm_kpi_metrics.json`
  under `stress_scales`.
- **Texture class** is a simplified USDA classification derived from the SSURGO
  `avg_clay_pct`/`avg_sand_pct`; it is a display label, not a lab result.

## Plotly

- **Library**: Plotly.py (`plotly>=5.20`), MIT licensed, added to
  `data-pipeline/requirements.txt`.
- **Delivery (static page)**: Plotly.js is inlined with
  `plotly.offline.get_plotlyjs()`, so the page is self-contained and needs no CDN.
  That is why it is a few megabytes.
- **Dash app (opt-in)**: `dash>=2.17` (MIT licensed) is added to
  `data-pipeline/requirements.txt` for the optional local app. Dash serves its own
  Plotly.js assets from the installed package — still no CDN.
- **No external services**: neither the page nor the app calls Plotly Cloud,
  Chart Studio, or any chart-hosting service. Grower data stays private.
- **Maps are schematic**: the two geospatial maps draw real field polygons on a
  plain land outline (`go.Choropleth` + `go.Scattergeo`); they load no basemap
  tiles, tokens, or CDN assets, so the page stays self-contained.

## Manifest input record

`manifest.json` records what each run used:

- `field_eda` — the input CSV path and its SHA-256.
- `phenology` — the input CSV path and its SHA-256.
- `soil` — the count and paths of the SSURGO summary files read.
- `weather` — the count and paths of the daily-weather files read.
- `boundaries` — the count and paths of the field-boundary GeoJSON files read.
- `kpis` — the headline overall KPI values.
- `weather_context` (in `farm_kpi_metrics.json`) — GDD base, season months,
  anomaly baseline years, and the weather-to-NDVI sample size.
- `soil_metric_scales`, `soil_metric_coverage`, `soil_metric_means`, and
  `soil_metrics` (in `farm_kpi_metrics.json`) — the five soil-health metric
  scales, field coverage, means, and per-field values.
- `sustainability` (in `farm_kpi_metrics.json`) — the headline index mean, the four
  lever means, the per-grower index means, and the scored/soil coverage.
- `caveats` — the shared story caveats.

## Policy decisions

- **Additive.** No static output is modified; this only adds one dashboard page.
- **No new downloads.** Every input is a persisted pipeline output.
- **Privacy.** A self-contained page only, no chart-hosting services; the hub
  links to it the same way it links the private static dashboards. The optional
  Dash app is local/dev only — it binds `127.0.0.1` and has no authentication — so
  it is not exposed publicly.
- **Runtime-only outputs.** Artifacts are written under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/farm-kpi-dashboard/output/<run-name>/`
  and must not be committed.
- **Determinism.** Explicit `div_id`s, sorted iteration, a fixed palette, and no
  embedded timestamps make repeated runs byte-identical for a given Plotly
  version.

## Code

[`../../data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py)
was written for this subskill. The KPI math, soil-score scales, and figure
builders live in the shared
[`../../data-pipeline/src/scripts/lib/farm_kpi.py`](../../data-pipeline/src/scripts/lib/farm_kpi.py),
which both the static generator and the opt-in app
([`../../data-pipeline/src/scripts/reporting/farm_kpi_dash_app.py`](../../data-pipeline/src/scripts/reporting/farm_kpi_dash_app.py))
import. They follow the path helpers in
[`../../data-pipeline/src/scripts/lib/paths.py`](../../data-pipeline/src/scripts/lib/paths.py)
and the reporting conventions of the sibling
[`generate_interactive_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_interactive_dashboard.py).
None of it is copied from an external skill.
