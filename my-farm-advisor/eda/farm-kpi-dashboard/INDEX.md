# Farm KPI Dashboard Index

File-level navigation for the farm KPI dashboard subskill.

## Entry points

- [SKILL.md](SKILL.md) — routing entrypoint: when to use, scope, runtime contract, output policy, live Dash app.
- [README.md](README.md) — overview, KPIs, inputs, outputs, usage, live Dash app, linking the hub.
- [GUIDE.md](GUIDE.md) — KPI definitions, soil-score scales, sections, flags, determinism, troubleshooting.
- [PROVENANCE.md](PROVENANCE.md) — sources, licences, and policy.
- [AGENTS.md](AGENTS.md) — local editing rules for this subskill.

## Code

- [`../../data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py) — the static page generator.
- [`../../data-pipeline/src/scripts/reporting/farm_kpi_dash_app.py`](../../data-pipeline/src/scripts/reporting/farm_kpi_dash_app.py) — the opt-in local Plotly Dash app.
- [`../../data-pipeline/src/scripts/lib/farm_kpi.py`](../../data-pipeline/src/scripts/lib/farm_kpi.py) — shared KPI math and figure builders imported by both.
- [`../../data-pipeline/src/scripts/lib/paths.py`](../../data-pipeline/src/scripts/lib/paths.py) — runtime path helpers the generator uses.

## Runtime outputs

Generated under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/farm-kpi-dashboard/output/<run-name>/`
and never committed:

- `farm_kpi_dashboard.html`
- `farm_kpi_metrics.json`
- `manifest.json`

## Dashboard hub

`dashboard-share/index.html` links the page under `dashboard-share/interactive/`,
produced with `--share-dir`.

## Related

- [../INDEX.md](../INDEX.md) — EDA subtree index.
- [../plotly-interactive-dashboard/INDEX.md](../plotly-interactive-dashboard/INDEX.md) — the per-dashboard interactive companion.
- [../field-eda/INDEX.md](../field-eda/INDEX.md) — the boundary/CDL/weather EDA.
- [../ndvi-phenology-eda/INDEX.md](../ndvi-phenology-eda/INDEX.md) — the multi-field phenology EDA.
- [../../data-pipeline/README.md](../../data-pipeline/README.md) — runtime setup and pipeline commands.
