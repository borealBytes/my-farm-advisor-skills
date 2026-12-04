# Field Season Dashboard Index

File-level navigation for the single field-year season dashboard subskill.

## Entry points

- [SKILL.md](SKILL.md) — routing entrypoint: when to use, scope, runtime contract, output policy.
- [README.md](README.md) — overview, reference field-year, outputs, measured findings.
- [GUIDE.md](GUIDE.md) — panel definitions, flags, metric definitions, determinism, troubleshooting.
- [PROVENANCE.md](PROVENANCE.md) — NDVI, weather, and boundary sources, licences, and policy.
- [AGENTS.md](AGENTS.md) — local editing rules for this subskill.

## Code

- [`../../data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py) — the generator.
- [`../../data-pipeline/src/scripts/lib/ndvi_season.py`](../../data-pipeline/src/scripts/lib/ndvi_season.py) — shared NDVI-scene, phenology, and weather helpers.

## Runtime outputs

Generated under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-dashboard/output/<run-name>/`
and never committed:

- `field_season_dashboard.png`
- `field_season_ndvi.csv`
- `field_season_weather.csv`
- `field_season_metrics.json`
- `manifest.json`

## Related

- [../INDEX.md](../INDEX.md) — EDA subtree index.
- [../ndvi-phenology-eda/INDEX.md](../ndvi-phenology-eda/INDEX.md) — the multi-field phenology EDA.
- [../field-eda/INDEX.md](../field-eda/INDEX.md) — the boundary/CDL/weather EDA.
- [../../data-pipeline/README.md](../../data-pipeline/README.md) — runtime setup and pipeline commands.
