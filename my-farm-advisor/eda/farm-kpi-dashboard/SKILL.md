---
name: farm-kpi-dashboard
description: >
  Interactive Plotly farm KPI (sustainability) dashboard for My Farm Advisor. Use
  when a request needs one self-contained HTML page that tells a sustainability
  story: a Sustainability Index composite of rotation diversity, rotation balance,
  climate resilience, and soil health, plus Conservation Priority, grouped into
  five named sections (KPI, Exploratory Visualizations, Geospatial Analysis,
  Weather Health, Soil Health) with a closing key-findings narrative. The soil
  health section defines and scores five metrics (Soil Health, Sustainability,
  Crop Stress, Conservation Priority, Field Variability); the exploratory panels
  cover soil pH distribution, NDVI by field, environmental correlations, and a
  field ranking; the weather section covers rainfall trends, climate anomalies,
  temperature/GDD, seasonal variability, and a weather-to-NDVI outcome panel; and
  the key-findings narrative reports the sustainability headline, what drives it,
  where to act, climate resilience, the soil foundation, and the coverage gaps.
  It reads the field EDA, NDVI phenology, SSURGO soil, daily-weather, and field
  boundary outputs the pipeline already wrote; it downloads nothing and re-runs no
  upstream product.
license: Apache-2.0
metadata:
  author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  version: "0.1.0"
  skill-author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  skill-version: "0.1.0"
---

# Farm KPI Dashboard

Use this nested EDA subskill to roll the My Farm Advisor EDA outputs up into one
interactive, self-contained Plotly sustainability dashboard: a headline
scorecard (the Sustainability Index and its four levers, plus coverage) with
per-grower breakdowns and the context panels behind them. It reads data the
pipeline already wrote; it does not download anything or re-compute an upstream
product. It also ships an **optional local Plotly Dash app** that serves the same
scorecard with grower and year filters (see below); the static self-contained page
stays the canonical deliverable.

## Start Here

- Read [README.md](README.md) for the overview, KPIs, inputs, outputs, and usage.
- Read [GUIDE.md](GUIDE.md) for the KPI definitions, soil-score scales, panels, determinism, and troubleshooting.
- Read [INDEX.md](INDEX.md) for file-level navigation.
- Read [PROVENANCE.md](PROVENANCE.md) before changing inputs, sources, or the scales.
- Open [`../../data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py) for the static page generator.
- Open [`../../data-pipeline/src/scripts/lib/farm_kpi.py`](../../data-pipeline/src/scripts/lib/farm_kpi.py) for the shared KPI math and figure builders.
- Open [`../../data-pipeline/src/scripts/reporting/farm_kpi_dash_app.py`](../../data-pipeline/src/scripts/reporting/farm_kpi_dash_app.py) for the opt-in local Dash app.

## When To Use

Use this subskill when a request asks for:

- a single dashboard that answers "how sustainable is this operation, what drives it, and where should we act?" — a Sustainability Index composite (rotation diversity, rotation balance, climate resilience, soil health) plus Conservation Priority;
- a soil health section that explains how Soil Health, Sustainability, Crop Stress, Conservation Priority, and Field Variability are built and what each represents;
- per-grower KPI breakdowns and a soil health score across the fields with soil data;
- a self-contained interactive HTML page that can be served privately, with no CDN, server, or report/PDF rebuild;
- an opt-in local Plotly Dash app of the same scorecard with grower, year, and ranking-metric filters.

Do not use it for: replacing the static PNG/PDF/CSV deliverables (read them, do
not edit them); tiled basemap imagery (use
[`../../data-pipeline/grower-web-map/SKILL.md`](../../data-pipeline/grower-web-map/SKILL.md)
for the Leaflet grower maps); or re-downloading or re-computing data. For a
filtered live view, use the opt-in Dash app below — the self-contained page stays
static by design.

## KPIs

| Card / KPI | Source | Coverage |
| --- | --- | --- |
| Sustainability Index | per-field mean of the four levers (field EDA + soil + weather) | all fields (soil lever 6) |
| Soil health score | per-field `ssurgo_summary.csv` (heuristic composite) | fields with downloaded soil |
| Rotation diversity | rotation/CDL columns in `field_metrics.csv` | all fields |
| Conservation Priority | soil-health/erosion/water/diversity deficits | fields with soil |
| Climate balance | `100 − mean(water_stress, heat_stress)` | all fields |
| Coverage | fields scored / total fields, growers, and soil coverage | — |

Field count, acreage, average NDVI, and average rainfall appear as KPI panels, not
cards. Each KPI carries its own coverage label because they do not share one
population.

The **soil health section** adds four panels over the six fields with SSURGO soil:
a **metric-definitions table** (how each of the five metrics is built, what it
represents, its scale and direction, and its coverage), a **five-metric
scorecard** heatmap (Soil Health, Sustainability, Crop Stress, Conservation
Priority, Field Variability on one common sample; colour is a shared concern scale
where 0 = best and 100 = most concern, while the cell text is the metric's own
score), a **crop-stress breakdown** (the four components stacked as quarters of
the mean), and **conservation & variability** ranked bars. Soil Health,
Conservation Priority, and Field Variability cover the six soil fields;
Sustainability and Crop Stress are filled for all fields from the components each
one has.

## What It Renders

Both surfaces group every panel under five named sections, in this order, with the
closing Key findings narrative last: **KPI** (the six-card sustainability scorecard
plus the Sustainability Index by field and the rotation, soil-quality, and
water-vs-heat lever panels, then fields, acreage, NDVI, rainfall, and soil-health
panels), **Exploratory Visualizations**, **Geospatial Analysis**, **Weather
Health**, and **Soil Health**. The grouping is presentational — it makes the
existing panel families explicit and does not change any figure or its inputs. The
static page renders each section as `<section class="section">` with an `<h2
class="section-title">`; the Dash app renders the same sections from its `SECTIONS`
list, with the six-card scorecard inside the KPI section.

Beyond the six-card sustainability scorecard and the per-grower/sustainability
panels, both surfaces
add four exploratory panels: a **soil pH distribution**, an **NDVI distribution by
field**, an **environmental-variable correlation heatmap**, and a **field ranking**
(the app ranks by rainfall, NDVI, soil health, or acreage). The pH and correlation
panels cover only the fields with soil/NDVI data (six fields here), so they are
exploratory, not statistical; the rainfall-ranking panel covers all fields with
weather.

A multi-year **weather analysis** section adds five panels: **rainfall trends**
(monthly by year with the growing season shaded), **climate-anomaly heatmaps**
(precipitation and temperature vs the 2021–2025 record), **temperature and
cumulative GDD** (mean method, base 10 °C, Apr–Sep), **seasonal variability**
(field-year rainfall/GDD spread by year), and a **weather-to-NDVI outcome** scatter
with a linear fit (six fields × five years, n = 30). The section ignores the year
selector; anomalies use a five-year baseline, not a 30-year norm, and the outcome
link is exploratory.

Two **geospatial** maps draw the real field polygons (no basemap tiles): one fills
them by the Sustainability Index (soil detail in hover), the other by a documented
environmental-stress score with NDVI-variability markers. The index fills every
scored field; only the six fields with soil carry the soil detail; the stress score
covers all fields from the components each one has.

The page closes with a **Key findings** section: a data-derived narrative (not a
figure) that tells the sustainability story — the headline index, what drives it,
where to act, climate resilience, the soil foundation, and the coverage gaps. It is
computed by the shared `key_findings()` helper from the same data as the panels, so
it stays truthful and updates with the run.

## Runtime Contract

- `DATA_PIPELINE_DATA_ROOT` is required, absolute, and outside this repository.
- The dashboard reads the CSVs the static generators already wrote under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-eda/output/assignment-2/`
  and
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/assignment-3/`,
  plus the per-field SSURGO summaries under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/*/farms/*/fields/*/soil/ssurgo_summary.csv`
  (the Field Variability Rating also reads the sibling `ssurgo_full.csv` and
  `ssurgo_soil_types.geojson`),
  the daily-weather files under `.../weather/daily_weather.csv`, and the field
  boundaries under `.../boundary/field_boundary.geojson`.
  Run those generators first (or pass `--field-eda-dir` / `--phenology-dir`).
- Run the generator from the installed runtime copy, not from this checkout:
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python ${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py ...`
- Refresh the runtime source after editing the generator:
  `./data-pipeline/scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none`.

## Output

Everything lands under:

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/farm-kpi-dashboard/output/<run-name>/
```

It writes `farm_kpi_dashboard.html`, `farm_kpi_metrics.json`, and
`manifest.json`. The HTML page inlines the Plotly.js bundle, so it is
self-contained and works without a CDN. Pass `--share-dir` to also copy the page
into a dashboard-share folder.

## Command

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py" \
  --run-name assignment-3 --share-dir "${DATA_PIPELINE_DATA_ROOT}/dashboard-share/interactive"
```

## Live Dash app (opt-in)

The same KPIs are also available as a live local Plotly Dash app for filtered
exploration. It is additive and **local/dev only**: it binds `127.0.0.1`, has no
authentication, and never replaces the static page (which stays canonical).

- **Filters**: a grower multi-select, a year selector, and a field-ranking metric
  dropdown drive the six-card scorecard and all twenty-six `dcc.Graph` panels.
- **Year scope**: only the NDVI panels (per-grower NDVI bar, NDVI-by-field box,
  NDVI-variability markers and the vegetation component of the stress map, and the
  map's NDVI-coverage legend) change with the year, because phenology is
  the only per-year product. Field count, acreage, and rainfall are single-epoch
  field metrics and soil has no year — the app labels this. The monthly rainfall
  trend, the weather analysis section, and the soil-health section (which uses the
  pooled all-year NDVI for its vegetation component) are multi-year by design and
  ignore the year selector.
- **Missing coverage**: `ne-grower` has no NDVI or soil, so those cards and
  panels render empty with an explicit "—" rather than being dropped.
- **Shared logic**: both the static page and the app import
  [`../../data-pipeline/src/scripts/lib/farm_kpi.py`](../../data-pipeline/src/scripts/lib/farm_kpi.py),
  so they show identical numbers.
- **Dependency**: `dash>=2.17` is listed in `data-pipeline/requirements.txt`.

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/farm_kpi_dash_app.py" \
  --host 127.0.0.1 --port 8050
```

Then open `http://127.0.0.1:8050/`. Flags: `--run-name` (informational),
`--data-root`, `--host`, `--port`, `--debug`.

## Story Contract

The dashboard must show what the data supports and keep each KPI's coverage
visible. Keep the shared caveats: the soil health score is a documented
heuristic composite, not a validated agronomic index; average NDVI is the mean of
cloud-screened scene values, a greenness index rather than a biophysical crop
variable; average rainfall pools per-field NASA POWER means, so fields sharing a
weather cell are not independent samples; the weather analysis is multi-year and
its anomalies are relative to the five-year record, not a 30-year climate norm;
the weather-to-NDVI outcome panel is an exploratory association over 30 field-years,
not a yield model; and the centroid map is schematic, not a tiled basemap.
The five soil-health metrics are documented heuristics: Conservation Priority is
a relative prioritisation, not a cost-benefit model; the Crop Stress Indicator is
environmental pressure only, not pest, disease, or nutrient stress; and Field
Variability is within-field soil heterogeneity from SSURGO map units, not NDVI or
yield variability. Soil Health, Conservation Priority, and Field Variability cover
only the six fields with SSURGO soil.
`ne-grower` has boundaries and weather but no downloaded NDVI or soil, so its NDVI
and soil KPIs are reported as missing rather than dropped.

## Related

- [../grower-kpi-dashboard/SKILL.md](../grower-kpi-dashboard/SKILL.md) — the grower-scoped companion that renders the same panels for one grower.
- [../INDEX.md](../INDEX.md) — EDA subtree index.
- [../plotly-interactive-dashboard/SKILL.md](../plotly-interactive-dashboard/SKILL.md) — the interactive companion to the individual EDA dashboards.
- [../field-eda/SKILL.md](../field-eda/SKILL.md) — the boundary/CDL/weather EDA the field-count and rainfall KPIs read.
- [../ndvi-phenology-eda/SKILL.md](../ndvi-phenology-eda/SKILL.md) — the phenology EDA the NDVI KPI reads.
- [../../soil/ssurgo-soil/GUIDE.md](../../soil/ssurgo-soil/GUIDE.md) — the SSURGO soil guide behind the soil summaries.
- [../../data-pipeline/README.md](../../data-pipeline/README.md) — runtime setup and pipeline commands.
