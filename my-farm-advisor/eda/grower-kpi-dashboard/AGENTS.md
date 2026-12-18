# Grower KPI Dashboard Local Instructions

## Purpose

This folder owns the grower-scoped KPI dashboard subskill: one generator that
rolls one grower's My Farm Advisor EDA and soil outputs up into one
self-contained Plotly **sustainability** dashboard. It is the grower-scoped
companion to the all-growers [farm-kpi-dashboard](../farm-kpi-dashboard/SKILL.md)
subskill and shares its KPI math, figures, page builder, and sustainability
scorecard.

## Safe edit scope

Keep edits inside `eda/grower-kpi-dashboard/`, except for the generator at
`data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py`. Do not
change sibling EDA guides, the static generators, the all-growers dashboard, the
data-pipeline runtime contract, or root policy from this folder unless the user
explicitly asks. The shared page builder and KPI math live in
`data-pipeline/src/scripts/lib/farm_kpi_page.py` and
`data-pipeline/src/scripts/lib/farm_kpi.py`; change those only when the change is
meant for both dashboards, then re-run both generators and record the new
all-growers page hash (both pages move in sync by design).

## Read first

- `README.md` for the scorecard and the current-run values.
- `GUIDE.md` for the filter, sections, flags, determinism, and troubleshooting.
- `PROVENANCE.md` before changing inputs, sources, or the scales.
- `../farm-kpi-dashboard/AGENTS.md` for the shared rules this subskill inherits.
- `../../data-pipeline/src/scripts/lib/farm_kpi.py` for the shared KPI math, figures, and `filter_frames_to_grower()`.
- `../../data-pipeline/src/scripts/lib/farm_kpi_page.py` for the shared page builder.
- `../../data-pipeline/AGENTS.md` for runtime rules.

## Runtime contract

- `DATA_PIPELINE_DATA_ROOT` must be absolute and outside the repository.
- Write outputs only under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/grower-kpi-dashboard/output/<grower>/<run-name>/`.
- Run the generator from the runtime source copy, never from this checkout.
- Refresh the runtime source after editing the generator with
  `install.sh --non-interactive --force-refresh --no-install-deps --persist none`.

## Additive rule

This subskill is additive. Do not modify, replace, or delete the static
PNG/PDF/CSV artifacts or their generators, and do not change the all-growers
dashboard's output. Read the static generators' CSVs; do not duplicate their
analysis logic. Keep each KPI's coverage visible and keep the shared caveats with
the page.

## Shared-logic rule

- The grower generator must import the shared KPI math and figures from
  `data-pipeline/src/scripts/lib/farm_kpi.py` and the page builder from
  `data-pipeline/src/scripts/lib/farm_kpi_page.py`; do not fork the figures or the
  page shell into this subskill.
- The five named sections (KPI, Exploratory Visualizations, Geospatial Analysis,
  Weather Health, Soil Health) and the closing Key findings narrative live in one
  place, the shared `build_dashboard()` section list. Do not add a grower-only
  section or panel.
- Scope data with `filter_frames_to_grower()`; do not re-implement the filter
  inline or mutate the loaded frames.

## Grower-scope rule

- `--grower` is required. Fail with the list of available slugs when it is not
  found, and fail when the grower has no fields.
- Keep the output path keyed by grower:
  `.../eda/grower-kpi-dashboard/output/<grower>/<run-name>/`, and keep
  `params: {grower, run_name}` in the manifest.
- Report missing coverage (for example `ne-grower` NDVI and soil) rather than
  silently dropping the grower.

## Static-only rule

- This subskill ships a static page only. Do not add a grower-scoped Dash app; the
  all-growers app already filters by grower interactively. Keep the static page
  self-contained (inlined Plotly.js, no CDN, no tiles).

## Plotly rule

- Keep the page self-contained: inline Plotly.js, no CDN, no Plotly Cloud or any
  chart-hosting service (grower data is private).
- Keep runs deterministic: explicit `div_id`s, sorted iteration, a fixed palette,
  no timestamps.

## Output policy

- HTML page, metrics JSON, and a manifest only; no report or PDF.
- No new data downloads; read persisted pipeline outputs.
- Do not commit generated artifacts.

## Validation

- `python3 -m py_compile data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py`
- `python3 -m py_compile data-pipeline/src/scripts/lib/farm_kpi.py`
- `python3 -m py_compile data-pipeline/src/scripts/lib/farm_kpi_page.py`
- A runtime run per grower that produces the HTML page, `grower_kpi_metrics.json`, and `manifest.json`.
- A repeat run compared by SHA-256 for determinism.
- The shared smoke test (see [`../farm-kpi-dashboard/AGENTS.md`](../farm-kpi-dashboard/AGENTS.md)), run with the runtime venv, covers the shared caption helper and the all-growers page.
- After any change to the shared lib, re-run the all-growers generator and every
  grower generator; the shared change moves both pages together, so record the new
  all-growers and per-grower page hashes rather than expecting the old ones.
- `./scripts/validate.sh` from the repository root after documentation changes.

## Keep it small

This is a scoped roll-up meant to be reviewed. It adds no panels of its own; it
scopes the shared dashboard to one grower. Keep it that way — a thin generator
over the shared lib.
