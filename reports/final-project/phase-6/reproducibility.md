# Phase 6 Reproducibility and Preservation Record

## Inputs and configuration

- Repository root: `/home/coder/workspace/my-farm-advisor-skills-assignment-1`
- Runtime root (`DATA_PIPELINE_DATA_ROOT`):
  `/home/coder/my-farm-advisor-runtime`
- Python interpreter:
  `/home/coder/my-farm-advisor-runtime/data-pipeline/.venv/bin/python`
- Phase 6 configuration:
  `my-farm-advisor/row-crop-dashboard/config/story_east_phase6.json`
- Verified scene metadata snapshot:
  `my-farm-advisor/row-crop-dashboard/config/sentinel2_scene_metadata.json`
  (62 unique scenes, SHA-256
  `c3e66647e78a6d59c678b3ae158e78d59597307281f75b8a35942b800d79de52`)
- Original raw inputs: manifest `raw_tiffs` red/NIR/SCL bands (read-only) and
  the source scene metadata snapshot. Original `ndvi_tif` files are untouched.

## Versioned outputs

- `derived/integrated-v2`: 10 files, schema `2.0`, validation
  `phase6_corrected_sentinel2_integrated_model` (18/18 PASS)
- `derived/analytics-v2`: 32 files, schema `2.0`, validation
  `phase6_corrected_sentinel2_analytics` (11/11 PASS)
- Approved runtime prefixes (84 new files total across the four prefixes):
  `derived/integrated`, `derived/analytics`, `derived/integrated-v2`,
  `derived/analytics-v2`.
- Phase 2 baseline manifest SHA-256 stays
  `67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`;
  10,584 baseline files remain unchanged (0 changed, 0 missing).

## Deterministic rebuild commands

All commands set `PYTHONDONTWRITEBYTECODE=1` and use the Phase 6 config. They
write only to the versioned v2 directories; legacy Phase 3/4 outputs are
protected by approved-prefix preservation checks.

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
export PYTHONDONTWRITEBYTECODE=1
PY=/home/coder/my-farm-advisor-runtime/data-pipeline/.venv/bin/python
CONFIG=my-farm-advisor/row-crop-dashboard/config/story_east_phase6.json

# Integrated v2 build + validation with deterministic reproducibility
"$PY" my-farm-advisor/row-crop-dashboard/scripts/build_integrated_data.py \
  --config "$CONFIG"
"$PY" my-farm-advisor/row-crop-dashboard/scripts/validate_integrated_data.py \
  --config "$CONFIG" --reproducibility

# Analytics v2 build + validation with reproducibility and full baseline hashing
"$PY" my-farm-advisor/row-crop-dashboard/scripts/build_analytics.py \
  --config "$CONFIG"
"$PY" my-farm-advisor/row-crop-dashboard/scripts/validate_analytics.py \
  --config "$CONFIG" --reproducibility --hash-all-baseline

# Dashboard Phase 6 validation + snapshot + AppTest smoke
"$PY" my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --config "$CONFIG" --write-snapshot --hash-all-baseline

# Legacy regression validation (defaults preserved; report to /tmp so the
# preserved Phase 5 report is not overwritten)
"$PY" my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --hash-all-baseline --report-path /tmp/opencode/legacy_dashboard_validation.json

# Unit tests (legacy + Phase 6 coverage)
"$PY" -m unittest discover \
  -s my-farm-advisor/row-crop-dashboard/tests -p 'test_*.py' -v

# Repository validation
./scripts/validate.sh
```

## Reproducibility evidence

- Integrated validation check `reproducible_deterministic_outputs` rebuilds
  outputs and compares SHA-256 pairs for all primary rebuilt artifacts; all
  pairs match. Validation report records `reproducibility_checked = true`.
- Analytics validation check `reproducible_deterministic_outputs` rebuilds
  analytics outputs and compares SHA-256 pairs for every output file; all
  pairs match. Validation report records `reproducibility_checked = true`.
- Dashboard validation records the runtime snapshot for all 42 Phase 6 outputs
  in `reports/final-project/phase-6/runtime_output_hashes.json`, verifies every
  manifest output hash and byte size, verifies all 42 legacy Phase 3/4 outputs
  still match the Phase 5 snapshot, and compares all 10,584 baseline files
  with full SHA-256 recomputation (`sha256_all`) to confirm 0 changed and 0
  missing files.
- `ia-r8` 2024 investigation evidence is regenerated from the same Phase 6
  corrected observations loaded by the dashboard:
  `reports/final-project/phase-6/ia_r8_2024_investigation.json`.
- No original raster, Phase 2 baseline file, prior assignment output, or
  validated Phase 3/4 runtime output is modified by any Phase 6 command. The
  dashboard is read-only: its modules contain no write calls and runtime
  output hashes are unchanged after reads.
