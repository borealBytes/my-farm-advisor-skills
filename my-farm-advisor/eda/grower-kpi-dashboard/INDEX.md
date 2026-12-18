# Grower KPI Dashboard Index

File-level navigation for the grower KPI dashboard subskill.

## Entry points

- [SKILL.md](SKILL.md) — routing entrypoint: when to use, scope, runtime contract, output policy.
- [README.md](README.md) — overview, KPIs, inputs, outputs, usage, current-run values.
- [GUIDE.md](GUIDE.md) — the grower filter, sections, flags, determinism, troubleshooting.
- [PROVENANCE.md](PROVENANCE.md) — sources, licences, and policy.
- [AGENTS.md](AGENTS.md) — local editing rules for this subskill.

## Code

- [`../../data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py) — the grower page generator (`--grower` required).
- [`../../data-pipeline/src/scripts/lib/farm_kpi.py`](../../data-pipeline/src/scripts/lib/farm_kpi.py) — shared KPI math, figures, and `filter_frames_to_grower()`.
- [`../../data-pipeline/src/scripts/lib/farm_kpi_page.py`](../../data-pipeline/src/scripts/lib/farm_kpi_page.py) — shared static page builder (`build_dashboard`, `write_outputs`).
- [`../../data-pipeline/src/scripts/lib/paths.py`](../../data-pipeline/src/scripts/lib/paths.py) — runtime path helpers the generator uses.

## Runtime outputs

Generated under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/grower-kpi-dashboard/output/<grower>/<run-name>/`
and never committed:

- `grower_kpi_dashboard.html`
- `grower_kpi_metrics.json`
- `manifest.json`

## Related

- [../farm-kpi-dashboard/INDEX.md](../farm-kpi-dashboard/INDEX.md) — the all-growers roll-up and its opt-in local Dash app.
- [../INDEX.md](../INDEX.md) — EDA subtree index.
- [../plotly-interactive-dashboard/INDEX.md](../plotly-interactive-dashboard/INDEX.md) — the per-dashboard interactive companion.
- [../field-eda/INDEX.md](../field-eda/INDEX.md) — the boundary/CDL/weather EDA.
- [../ndvi-phenology-eda/INDEX.md](../ndvi-phenology-eda/INDEX.md) — the multi-field phenology EDA.
- [../../data-pipeline/README.md](../../data-pipeline/README.md) — runtime setup and pipeline commands.
