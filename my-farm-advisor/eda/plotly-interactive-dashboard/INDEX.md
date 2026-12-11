# Plotly Interactive Dashboard Index

File-level navigation for the interactive Plotly dashboard subskill.

## Entry points

- [SKILL.md](SKILL.md) — routing entrypoint: when to use, scope, runtime contract, output policy.
- [README.md](README.md) — overview, pages, inputs, outputs, usage, linking the hub.
- [GUIDE.md](GUIDE.md) — panel catalogue, flags, determinism, troubleshooting.
- [PROVENANCE.md](PROVENANCE.md) — sources, licences, and policy.
- [AGENTS.md](AGENTS.md) — local editing rules for this subskill.

## Code

- [`../../data-pipeline/src/scripts/reporting/generate_interactive_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_interactive_dashboard.py) — the generator.
- [`../../data-pipeline/src/scripts/lib/ndvi_season.py`](../../data-pipeline/src/scripts/lib/ndvi_season.py) — shared NDVI-scene, phenology, and weather helpers.

## Runtime outputs

Generated under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/plotly-interactive-dashboard/output/<run-name>/`
and never committed:

- `interactive_field_eda.html`
- `interactive_field_season.html`
- `interactive_phenology.html`
- `index.html`
- `manifest.json`

## Dashboard hub

`dashboard-share/index.html` links the interactive pages under
`dashboard-share/interactive/`, produced with `--share-dir`.

## Related

- [../INDEX.md](../INDEX.md) — EDA subtree index.
- [../field-eda/INDEX.md](../field-eda/INDEX.md) — the boundary/CDL/weather EDA.
- [../ndvi-phenology-eda/INDEX.md](../ndvi-phenology-eda/INDEX.md) — the multi-field phenology EDA.
- [../field-season-dashboard/INDEX.md](../field-season-dashboard/INDEX.md) — the single field-year dashboard.
- [../../data-pipeline/README.md](../../data-pipeline/README.md) — runtime setup and pipeline commands.
