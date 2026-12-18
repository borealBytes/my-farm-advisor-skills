---
name: grower-kpi-dashboard
description: >
  Interactive Plotly grower KPI (sustainability) dashboard for My Farm Advisor. Use
  when a request needs one grower's sustainability story — a Sustainability Index
  composite of rotation diversity, rotation balance, climate resilience, and soil
  health, plus Conservation Priority — scoped across all of that grower's fields in
  one self-contained HTML page, grouped into five named sections (KPI, Exploratory
  Visualizations, Geospatial Analysis, Weather Health, Soil Health) plus a closing
  key-findings narrative. It is the grower-scoped companion to the farm-kpi-dashboard
  subskill: same panels, same shared logic, but scoped to a single grower's fields.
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

# Grower KPI Dashboard

Use this nested EDA subskill to roll one grower's My Farm Advisor EDA outputs up
into one interactive, self-contained Plotly sustainability dashboard: the same
scorecard and panel families as the all-growers dashboard, scoped to that grower's
fields. It reads data the pipeline already wrote; it does not download anything or
re-compute an upstream product.

It is the **grower-scoped companion** to
[`../farm-kpi-dashboard/SKILL.md`](../farm-kpi-dashboard/SKILL.md). Both generators
import the same KPI math and figures
([`../../data-pipeline/src/scripts/lib/farm_kpi.py`](../../data-pipeline/src/scripts/lib/farm_kpi.py))
and the same static page builder
([`../../data-pipeline/src/scripts/lib/farm_kpi_page.py`](../../data-pipeline/src/scripts/lib/farm_kpi_page.py)),
so the two dashboards can never drift apart. This subskill ships a **static page
only**; the all-growers subskill's opt-in local Dash app already filters by grower
interactively, so there is no separate grower-scoped app.

## Start Here

- Read [README.md](README.md) for the overview, KPIs, inputs, outputs, and usage.
- Read [GUIDE.md](GUIDE.md) for the shared KPI definitions, sustainability index, soil-score scales, panels, determinism, and troubleshooting.
- Read [INDEX.md](INDEX.md) for file-level navigation.
- Read [PROVENANCE.md](PROVENANCE.md) before changing inputs, sources, or the scales.
- Open [`../../data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py) for the grower generator.
- Open [`../../data-pipeline/src/scripts/lib/farm_kpi.py`](../../data-pipeline/src/scripts/lib/farm_kpi.py) for the shared KPI math, figures, and the `filter_frames_to_grower()` helper.
- Open [`../../data-pipeline/src/scripts/lib/farm_kpi_page.py`](../../data-pipeline/src/scripts/lib/farm_kpi_page.py) for the shared static page builder.

## When To Use

Use this subskill when a request asks for:

- a dashboard scoped to **one grower** across all of its fields, rather than the whole operation;
- that grower's sustainability scorecard (the Sustainability Index and its four levers) plus the context panels behind it in one page;
- the same five-section layout as the all-growers dashboard (KPI, Exploratory Visualizations, Geospatial Analysis, Weather Health, Soil Health) plus the closing Key findings narrative;
- a self-contained interactive HTML page for one grower that can be served privately, with no CDN, server, or report/PDF rebuild.

Do not use it for: the whole-operation roll-up (use
[`../farm-kpi-dashboard/SKILL.md`](../farm-kpi-dashboard/SKILL.md)); a live
filtered view (the all-growers Dash app already filters by grower); replacing the
static PNG/PDF/CSV deliverables (read them, do not edit them); tiled basemap
imagery (use
[`../../data-pipeline/grower-web-map/SKILL.md`](../../data-pipeline/grower-web-map/SKILL.md)
for the Leaflet grower maps); or re-downloading or re-computing data.

## KPIs

The scorecard is identical to the all-growers dashboard, computed over the grower's
fields only:

| Card / KPI | Source | Coverage |
| --- | --- | --- |
| Sustainability Index | per-field mean of the four levers (field EDA + soil + weather), filtered to the grower | the grower's fields (soil lever 3) |
| Soil health score | per-field `ssurgo_summary.csv` (heuristic composite) | the grower's fields with downloaded soil |
| Rotation diversity | rotation/CDL columns in `field_metrics.csv` | the grower's fields |
| Conservation Priority | soil-health/erosion/water/diversity deficits | the grower's fields with soil |
| Climate balance | `100 − mean(water_stress, heat_stress)` | the grower's fields |
| Coverage | fields scored / total fields, growers, and soil coverage | — |

Field count, acreage, average NDVI, and average rainfall appear as KPI panels. Each
card carries its own coverage label because they do not share one population. A
grower with no downloaded NDVI or soil (for example `ne-grower`) reports those KPIs
as missing rather than dropping the grower (its Sustainability Index still computes
from rotation and climate).

## What It Renders

The grower page groups every panel under the same five named sections, in this
order, with the closing Key findings narrative last: **KPI**, **Exploratory
Visualizations**, **Geospatial Analysis**, **Weather Health**, and **Soil Health**.
The layout, panels, and figure code are shared with the all-growers page; only the
data is scoped to one grower. The page renders each section as
`<section class="section">` with an `<h2 class="section-title">`.

See [`../farm-kpi-dashboard/SKILL.md`](../farm-kpi-dashboard/SKILL.md) and
[GUIDE.md](GUIDE.md) for the full panel catalogue (six-card sustainability
scorecard; Sustainability Index by field; rotation, soil-quality, and water-vs-heat
lever panels; fields, acreage, NDVI, rainfall, and soil health panels; four
exploratory panels; three geospatial maps; five weather panels; four soil-health
panels; and the Key findings narrative). This subskill does not add or change any
panel.

## Runtime Contract

- `DATA_PIPELINE_DATA_ROOT` is required, absolute, and outside this repository.
- The dashboard reads the CSVs the static generators already wrote under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-eda/output/assignment-2/`
  and
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/assignment-3/`,
  plus the per-field SSURGO summaries under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/*/fields/*/soil/ssurgo_summary.csv`
  (the Field Variability Rating also reads the sibling `ssurgo_full.csv` and
  `ssurgo_soil_types.geojson`),
  the daily-weather files under `.../weather/daily_weather.csv`, and the field
  boundaries under `.../boundary/field_boundary.geojson`.
  Run those generators first (or pass `--field-eda-dir` / `--phenology-dir`).
- Run the generator from the installed runtime copy, not from this checkout:
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python ${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py ...`
- Refresh the runtime source after editing the generator:
  `./data-pipeline/scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none`.

## Output

Everything lands under, one directory per grower:

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/grower-kpi-dashboard/output/<grower>/<run-name>/
```

It writes `grower_kpi_dashboard.html`, `grower_kpi_metrics.json`, and
`manifest.json`. The HTML page inlines the Plotly.js bundle, so it is
self-contained and works without a CDN. Pass `--share-dir` to also copy the page
into a dashboard-share folder.

## Command

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py" \
  --grower ia-grower --run-name assignment-3 \
  --share-dir "${DATA_PIPELINE_DATA_ROOT}/dashboard-share/interactive"
```

`--grower` is required. Run it once per grower to produce one page each.

## Story Contract

The dashboard must show what the data supports and keep each KPI's coverage
visible. Keep the shared caveats: the soil health score is a documented
heuristic composite, not a validated agronomic index; average NDVI is the mean of
cloud-screened scene values, a greenness index rather than a biophysical crop
variable; average rainfall pools per-field NASA POWER means, so fields sharing a
weather cell are not independent samples; the weather analysis is multi-year and
its anomalies are relative to the five-year record, not a 30-year climate norm;
the weather-to-NDVI outcome panel is an exploratory association, not a yield
model; and the maps are schematic, not a tiled basemap.
The five soil-health metrics are documented heuristics: Conservation Priority is
a relative prioritisation, not a cost-benefit model; the Crop Stress Indicator is
environmental pressure only, not pest, disease, or nutrient stress; and Field
Variability is within-field soil heterogeneity from SSURGO map units, not NDVI or
yield variability. Soil Health, Conservation Priority, and Field Variability cover
only the fields with SSURGO soil.
A grower with boundaries and weather but no downloaded NDVI or soil (for example
`ne-grower`) reports those KPIs as missing rather than dropped.

## Related

- [../farm-kpi-dashboard/SKILL.md](../farm-kpi-dashboard/SKILL.md) — the all-growers roll-up and its opt-in local Dash app.
- [../INDEX.md](../INDEX.md) — EDA subtree index.
- [../plotly-interactive-dashboard/SKILL.md](../plotly-interactive-dashboard/SKILL.md) — the interactive companion to the individual EDA dashboards.
- [../field-eda/SKILL.md](../field-eda/SKILL.md) — the boundary/CDL/weather EDA the field-count and rainfall KPIs read.
- [../ndvi-phenology-eda/SKILL.md](../ndvi-phenology-eda/SKILL.md) — the phenology EDA the NDVI KPI reads.
- [../../soil/ssurgo-soil/GUIDE.md](../../soil/ssurgo-soil/GUIDE.md) — the SSURGO soil guide behind the soil summaries.
- [../../data-pipeline/README.md](../../data-pipeline/README.md) — runtime setup and pipeline commands.
