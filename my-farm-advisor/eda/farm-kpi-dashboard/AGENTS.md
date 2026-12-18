# Farm KPI Dashboard Local Instructions

## Purpose

This folder owns the interactive farm KPI subskill: one generator that rolls the
My Farm Advisor EDA and soil outputs up into one self-contained Plotly
**sustainability** dashboard — a Sustainability Index composite (rotation
diversity, rotation balance, climate balance, soil health) with Conservation
Priority — and links it from the grower dashboard hub, plus an opt-in local
Plotly Dash app that serves the same scorecard with grower, year, and
ranking-metric filters. (The subskill and file names keep the `kpi` label.)

## Safe edit scope

Keep edits inside `eda/farm-kpi-dashboard/`, except for the generator at
`data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py`. Do not
change sibling EDA guides, the static generators, the data-pipeline runtime
contract, or root policy from this folder unless the user explicitly asks.

## Read first

- `README.md` for the scorecard and how the hub links the page.
- `GUIDE.md` for the sustainability scorecard definitions, soil-score scales, determinism, and the app flags.
- `PROVENANCE.md` before changing inputs, sources, or the scales.
- `../../data-pipeline/src/scripts/lib/farm_kpi.py` for the shared KPI math and figures.
- `../plotly-interactive-dashboard/AGENTS.md` for the sibling companion's rules.
- `../../data-pipeline/AGENTS.md` for runtime rules.

## Runtime contract

- `DATA_PIPELINE_DATA_ROOT` must be absolute and outside the repository.
- Write outputs only under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/farm-kpi-dashboard/output/<run-name>/`.
- Run the generator from the runtime source copy, never from this checkout.
- Refresh the runtime source after editing the generator with
  `install.sh --non-interactive --force-refresh --no-install-deps --persist none`.

## Additive rule

This subskill is additive. Do not modify, replace, or delete the static
PNG/PDF/CSV artifacts or their generators. Read the static generators' CSVs; do
not duplicate their analysis logic. Keep each KPI's coverage visible and keep the
shared caveats with the page.

## Section rule

- Keep the five named sections (KPI, Exploratory Visualizations, Geospatial
  Analysis, Weather Health, Soil Health) and the closing Key findings narrative in
  one place on each surface: the static generator's `sections` list and the app's
  `SECTIONS` list. `PANELS`/`GRAPH_IDS` in the app are derived from `SECTIONS`.
- Grouping is presentational: do not move a figure's inputs or change its math when
  regrouping, and keep the six-card sustainability scorecard inside the KPI section.

## Metric rule

- The soil health score is a documented heuristic composite; keep its scales in
  the generator constants and echo them into `farm_kpi_metrics.json`.
- The Sustainability Index is the per-field mean of rotation diversity, rotation
  balance, climate balance, and soil health (skipna), computed in `soil_metric_table()`;
  keep its definition and the four lever means in the shared lib and echo the
  top-level `sustainability` block (index mean, lever means, per-grower index means,
  coverage) into `farm_kpi_metrics.json`.
- Keep KPIs keyed to their existing sources; do not invent a new data source in
  this folder.
- Report missing coverage (for example `ne-grower` NDVI and soil) rather than
  silently dropping a grower.

## Soil-health section rule

- Keep the five metrics in one shared `soil_metric_table()` so the static page and
  the app show identical values; echo the scales, coverage, means, and per-field
  values into `farm_kpi_metrics.json`.
- The scorecard, crop-stress breakdown, and conservation/variability panels cover
  only the six fields with SSURGO soil; label that coverage and keep
  Sustainability/Crop Stress available for all fields.
- Label the metrics as documented heuristics: Conservation Priority is a relative
  prioritisation and Field Variability is within-field soil heterogeneity from
  SSURGO map units, not NDVI or yield variability. The metrics use pooled all-year
  NDVI, so they must not change with the year selector.

## Exploratory-panel rule

- The pH-distribution and environmental-correlation panels run on the fields with
  soil/NDVI data only (six fields here). Keep them labelled exploratory and show
  the correlation sample size (`n`); do not present them as statistical tests.
- The monthly rainfall trend is multi-year by design and ignores the year
  selector; do not collapse it to a single year.

## Weather-analysis rule

- The weather section is multi-year (2021–2025) and ignores the year selector; it
  responds only to the grower filter. Keep the rainfall trend inside this section
  rather than duplicating a monthly-rainfall figure in exploratory.
- Use the field-EDA GDD convention (mean method, base 10 °C, Apr–Sep) in every
  weather panel so the numbers reconcile with `gdd_seasonal_mean`; keep the base
  and season months in the shared lib and echo them into `farm_kpi_metrics.json`
  under `weather_context`.
- Label anomalies as deviations from the **five-year** monthly record, not a
  30-year climate norm, and label the weather-to-NDVI outcome panel as exploratory
  (six fields, 30 field-years), not a yield model.
- The field-ranking metric is a dropdown input (`RANKING_METRICS` in the shared
  lib); keep the default seasonal rainfall and keep the metric list in one place.

## Geospatial map rule

- Draw the real field polygons (`field_boundary.geojson`) as schematic maps with
  `go.Choropleth` + `go.Scattergeo`; never add basemap tiles, tokens, or CDN
  assets — the page must stay self-contained.
- Fill only where data exists and label coverage: the sustainability fill covers
  every scored field (the soil detail shows only for the six fields with soil);
  NDVI-variability markers cover the six with scenes; the environmental-stress
  score covers all fields from the components each one has. Keep the stress scales
  in the shared lib and echo them into `farm_kpi_metrics.json` under
  `stress_scales`.
- Keep the texture label heuristic (derived from clay/sand) clearly labelled as
  display-only.

## Plotly rule

- Keep the page self-contained: inline Plotly.js, no CDN, no Plotly Cloud or any
  chart-hosting service (grower data is private).
- Keep runs deterministic: explicit `div_id`s, sorted iteration, a fixed palette,
  no timestamps.

## Dash app rule

- The Dash app is **opt-in and local/dev only**: bind `127.0.0.1`, no
  authentication, never expose it publicly or replace the static page with it.
- Keep the KPI math in one place: the app and the static generator must both
  import `data-pipeline/src/scripts/lib/farm_kpi.py`; do not fork the figures.
- Keep the six-card sustainability scorecard and the shared `key_findings()` narrative
  in sync between the app and the static page; both read `sustainability_summary()`.
- The app serves an ephemeral process; it produces no committed artifact. Keep
  `dash>=2.17` in `data-pipeline/requirements.txt`.

## Output policy

- HTML page, metrics JSON, and a manifest only; no report or PDF.
- No new data downloads; read persisted pipeline outputs.
- Do not commit generated artifacts.

## Validation

- `python3 -m py_compile data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py`
- `python3 -m py_compile data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py`
- `python3 -m py_compile data-pipeline/src/scripts/reporting/farm_kpi_dash_app.py`
- `python3 -m py_compile data-pipeline/src/scripts/lib/farm_kpi.py`
- `python3 -m py_compile data-pipeline/src/scripts/lib/farm_kpi_page.py`
- A runtime run that produces the HTML page, `farm_kpi_metrics.json`, and `manifest.json`.
- A repeat run compared by SHA-256 for determinism.
- The shared smoke test, run with the runtime venv: `"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/tests/smoke_kpi_dashboard.py"` (checks the caption helper and, when the runtime EDA inputs exist, that the full page builds with the five captions, 26 figures, and a byte-identical rebuild).
- A Dash smoke check: start the app on `127.0.0.1`, confirm `GET /` returns 200, and exercise the single callback (28 outputs: the cards, the findings body, and 26 figures).
- `./scripts/validate.sh` from the repository root after documentation changes.

## Keep it small

This is a roll-up meant to be reviewed. Add panels to the existing page, one
explicit story each — the sustainability story (headline index, its levers, where
to act, climate resilience, the soil foundation, and the coverage gaps) is the
through-line. The live Dash app is a bounded, opt-in filter surface over the same
scorecard — not a second analytics framework; keep it local/dev only and do not
let it drift from the shared KPI math.
