---
name: farm-kpi-dashboard
description: >
  Interactive Plotly farm KPI dashboard for My Farm Advisor. Use when a request
  needs headline farm KPIs (total field count, total acreage, average NDVI,
  average rainfall, a soil health score, and sustainability indicators) in one
  self-contained HTML page. It reads the field EDA, NDVI phenology, and SSURGO
  soil outputs the pipeline already wrote; it downloads nothing and re-runs no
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
interactive, self-contained Plotly KPI dashboard: headline cards plus per-grower
breakdowns for field count, acreage, NDVI, rainfall, soil health, and
sustainability. It reads data the pipeline already wrote; it does not download
anything or re-compute an upstream product.

## Start Here

- Read [README.md](README.md) for the overview, KPIs, inputs, outputs, and usage.
- Read [GUIDE.md](GUIDE.md) for the KPI definitions, soil-score scales, panels, determinism, and troubleshooting.
- Read [INDEX.md](INDEX.md) for file-level navigation.
- Read [PROVENANCE.md](PROVENANCE.md) before changing inputs, sources, or the scales.
- Open [`../../data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py) for the generator.

## When To Use

Use this subskill when a request asks for:

- a single dashboard with total field count, total acreage, average NDVI, average rainfall, soil health, and sustainability indicators;
- per-grower KPI breakdowns and a soil health score across the fields with soil data;
- a self-contained interactive HTML page that can be served privately, with no CDN, server, or report/PDF rebuild.

Do not use it for: a live Dash server or filtered app (a self-contained page is
static by design); replacing the static PNG/PDF/CSV deliverables (read them, do
not edit them); tiled basemap imagery (use
[`../../data-pipeline/grower-web-map/SKILL.md`](../../data-pipeline/grower-web-map/SKILL.md)
for the Leaflet grower maps); or re-downloading or re-computing data.

## What It Renders

| KPI | Source | Coverage |
| --- | --- | --- |
| Total field count, total acreage | `field_metrics.csv` (field EDA) | all fields |
| Average NDVI | `seasonal_series.csv` per-scene NDVI (`field_phenology_metrics.csv` peak alongside) | fields with downloaded scenes |
| Average rainfall | `field_metrics.csv` seasonal/annual precipitation means | all fields |
| Soil health score | per-field `ssurgo_summary.csv` (heuristic composite) | fields with downloaded soil |
| Sustainability indicators | rotation/CDL columns in `field_metrics.csv` + soil + weather | mixed |

Each KPI carries its own coverage label because the KPIs do not share one
population.

## Runtime Contract

- `DATA_PIPELINE_DATA_ROOT` is required, absolute, and outside this repository.
- The dashboard reads the CSVs the static generators already wrote under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-eda/output/assignment-2/`
  and
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/assignment-3/`,
  plus the per-field SSURGO summaries under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/*/farms/*/fields/*/soil/ssurgo_summary.csv`.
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

## Story Contract

The dashboard must show what the data supports and keep each KPI's coverage
visible. Keep the shared caveats: the soil health score is a documented
heuristic composite, not a validated agronomic index; average NDVI is the mean of
cloud-screened scene values, a greenness index rather than a biophysical crop
variable; average rainfall pools per-field NASA POWER means, so fields sharing a
weather cell are not independent samples; and the centroid map is schematic, not
a tiled basemap. `ne-grower` has boundaries and weather but no downloaded NDVI or
soil, so its NDVI and soil KPIs are reported as missing rather than dropped.

## Related

- [../INDEX.md](../INDEX.md) — EDA subtree index.
- [../plotly-interactive-dashboard/SKILL.md](../plotly-interactive-dashboard/SKILL.md) — the interactive companion to the individual EDA dashboards.
- [../field-eda/SKILL.md](../field-eda/SKILL.md) — the boundary/CDL/weather EDA the field-count and rainfall KPIs read.
- [../ndvi-phenology-eda/SKILL.md](../ndvi-phenology-eda/SKILL.md) — the phenology EDA the NDVI KPI reads.
- [../../soil/ssurgo-soil/GUIDE.md](../../soil/ssurgo-soil/GUIDE.md) — the SSURGO soil guide behind the soil summaries.
- [../../data-pipeline/README.md](../../data-pipeline/README.md) — runtime setup and pipeline commands.
