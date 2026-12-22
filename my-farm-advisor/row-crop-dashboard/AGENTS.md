# Local Instructions

## Purpose

This folder owns the reusable Phase 3 integrated agricultural data model,
Phase 4 analytical metrics and soil intelligence workflows, Phase 5 read-only
Streamlit dashboard, and Phase 6 metadata-verified Sentinel-2 correction and
dashboard presentation fixes for the Row Crop Intelligence Data Dashboard
under `my-farm-advisor/`.

## Safe edit scope

Edits should stay in this folder and its children plus the report folders
`reports/final-project/phase-3/`, `reports/final-project/phase-4/`,
`reports/final-project/phase-5/`, and `reports/final-project/phase-6/` (plus
the final-project overview/inventory docs under `reports/final-project/`)
unless the user explicitly asks for a broader skill change. Do not change
parent `SKILL.md`, sibling workflows, or root policy from a Phase 3/4/5/6 task
unless explicitly requested. Do not modify validated Assignment 1/2/3 runtime
inputs or outputs.

## Read nearby docs first

Read `README.md` for scope, definitions, commands, and limitations, then
`docs/DATA_DICTIONARY.md` and `docs/SCHEMAS.md` for column-level details. Read
`docs/ANALYTICS.md` for Phase 4 definitions, `docs/DASHBOARD.md` for the
Phase 5 app, and `docs/NDVI_AUDIT.md` for the NDVI scaling audit. If routing
context is needed, read `GUIDE.md` and the parent `my-farm-advisor/INDEX.md`.

## Approved inputs and outputs

- Read only approved runtime inputs under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`.
- Do not download data or regenerate CDL tables, NDVI composites, SSURGO
  tables, SoilGrids rasters, or weather files in this workflow.
- Phase 3 runtime outputs belong only under the farm's `derived/integrated/`
  directory and must stay outside Git. Phase 4 runtime outputs belong only under
  the farm's `derived/analytics/` directory, read Phase 3 integrated tables
  read-only, and must stay outside Git. Phase 5 is a read-only Streamlit app
  over the validated Phase 3/4 runtime outputs; it writes no runtime files and
  must not add anything outside `derived/integrated/` and `derived/analytics/`.
- Phase 6 corrected outputs belong only under `derived/integrated-v2/` and
  `derived/analytics-v2/` via `config/story_east_phase6.json`, and must stay
  outside Git. Phase 6 is opt-in; legacy Phase 3/4 configs, defaults, paths,
  and tests remain valid. The verified scene metadata snapshot is
  `config/sentinel2_scene_metadata.json`.
- Repository copies are limited to documentation, tests, and concise reports.
- Preserve all Phase 2 baseline files byte-for-byte; validation checks the
  baseline manifest hash and full runtime SHA-256 preservation. Preserve all
  Phase 3 integrated, Phase 4 analytical, and Phase 6 v2 outputs byte-for-byte
  during validation (snapshots:
  `reports/final-project/phase-5/runtime_output_hashes.json` and
  `reports/final-project/phase-6/runtime_output_hashes.json`).
- Do not add yield estimates, causal claims, arbitrary soil-health scores,
  management recommendations, agronomic risk classifications, or mix
  Sentinel-2 and Landsat observations.

## Local validation

Run unit tests with the runtime virtualenv Python, then the build/validation
scripts, then `./scripts/validate.sh` from the repository root:

```bash
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m unittest discover -s my-farm-advisor/row-crop-dashboard/tests -p 'test_*.py' -v

# Phase 5 dashboard validation (after docs/reports/snapshot exist)
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --hash-all-baseline

# Phase 6 corrected-Sentinel-2 dashboard validation (opt-in config)
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --config my-farm-advisor/row-crop-dashboard/config/story_east_phase6.json \
  --hash-all-baseline

./scripts/validate.sh
```

Use `PYTHONDONTWRITEBYTECODE=1` to avoid writing `__pycache__` into the repo.

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or
root files. Do not duplicate root-wide asset, vendor, or validation policy here
except this pointer to `../../../AGENTS.md`.
