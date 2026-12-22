# Phase 6 Validation Report

Validation date: 2026-12-22

## Summary

| Validation | Result |
| --- | --- |
| Phase 6 integrated corrected-Sentinel-2 model (`--reproducibility`) | **PASS 18/18**, 0 failures |
| Phase 6 analytics corrected-Sentinel-2 outputs (`--reproducibility --hash-all-baseline`) | **PASS 11/11**, 0 failures |
| Phase 6 dashboard (`--write-snapshot --hash-all-baseline`) | **PASS 14/14**, 0 failures |
| Legacy dashboard regression (`--hash-all-baseline`, default Phase 3/4 mode) | **PASS 11/11**, 0 failures |
| Python unit and AppTest suite (legacy + Phase 6 coverage) | **PASS 68/68** tests |
| Repository validation (`./scripts/validate.sh`) | **PASS** |

Machine-readable dashboard results:
[`validation_summary.json`](validation_summary.json) (14 checks, 0 failed).
Runtime artifact hashes:
[`runtime_output_hashes.json`](runtime_output_hashes.json) (42 Phase 6 files).

## Phase 6 dashboard validation (14/14)

Command:

```bash
DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime \
PYTHONDONTWRITEBYTECODE=1 \
/home/coder/my-farm-advisor-runtime/data-pipeline/.venv/bin/python \
  my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --config my-farm-advisor/row-crop-dashboard/config/story_east_phase6.json \
  --write-snapshot --hash-all-baseline
```

Checks:

- `dashboard_files_and_docs_present` — PASS: Phase 6 app, data/chart/validation
  modules, tests, validation script, docs, investigation/validation/
  reproducibility reports, and runtime snapshot are present, non-empty, and
  syntactically valid.
- `phase6_corrected_runtime_outputs_unchanged` — PASS: all 42 Phase 6 outputs
  match the recorded snapshot and manifest SHA-256/byte-size records; v2
  integrated validation remains 18/18 PASS and v2 analytics validation remains
  11/11 PASS, both with correction provenance.
- `prior_assignments_and_baseline_preserved` — PASS: Phase 2 baseline manifest
  SHA-256 unchanged (`67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`),
  all 10,584 baseline runtime files preserved (0 changed, 0 missing), no
  unexpected runtime files, 42 Phase 3/4 outputs + 42 separately versioned
  Phase 6 outputs = 84 approved new runtime files, and Assignment 3 `ia-r3`
  artifacts remain.
- `dashboard_scope_and_filters` — PASS: exact 10 fields, 5 years, 50
  field-years, 863 NDVI observations, 1,838 soil rows, 50 coverage rows;
  filters and invalid-filter rejection work.
- `overview_crop_rotation_and_insights` — PASS: farm overview, crop
  composition, annual distribution, rotation metrics, and insights match
  validated outputs.
- `weather_climate_views` — PASS: weather cards, comparisons, full-calendar
  charts, GDD, extreme events, historical comparisons, and NASA POWER
  grid-cell identification match validated metrics.
- `ndvi_sensor_separation_and_scaling_audit` — PASS: Phase 6 views keep
  Sentinel-2 and Landsat strictly separate, use eligible Apr 1–Sep 30 actual
  dates, leave `ia-r8` Landsat missing, display metadata-verified corrected
  Sentinel-2 values, retain low `ia-r8` 2024 observations, and document
  correction provenance.
- `interactive_map_layers_and_missing_data` — PASS: all 11 map layers build
  for all-fields and focused views with legends, units, static soil notes, and
  missing-field traces.
- `soil_static_source_separation_and_drainage` — PASS: SSURGO and SoilGrids
  stay separate by source/property/depth/unit/method, soil values remain
  static, SoilGrids AWC is explicitly unavailable, drainage shares are
  consistent, and no composite soil score exists.
- `coverage_provenance_and_read_only_guards` — PASS: 38 field-year gaps, 19
  Landsat gaps, 119 notices, correction provenance/validation status,
  minute-resolution timestamps, no runtime writes/deprecated flags/forbidden
  claims, and versioned outputs unchanged after reads.
- `streamlit_app_smoke_and_interactions` — PASS: AppTest renders six tabs in
  corrected mode, displays `0.875` default corrected peak and `0.230` `ia-r8`
  2024 peak, truncates timestamps, uses readable table headings, and preserves
  filter/sensor separation, missing `ia-r8` Landsat handling, and Landsat map
  warning without exceptions.
- `phase6_versioned_data_paths_cache_and_provenance` — PASS: dashboard loads
  only `derived/integrated-v2` and `derived/analytics-v2`; cache is version-
  aware and separate from legacy; correction provenance, baseline/offset flags,
  and scene counts propagate into NDVI observations.
- `phase6_corrected_sentinel2_statistics_and_ia_r8_investigation` — PASS:
  corrected Sentinel-2 peak mean `0.875092` (from `0.673313`); 2021 unchanged
  at `0.882534`; 2022+ `0.873231` (from `0.621007`); Landsat unchanged at
  `0.901882`; `ia-r8` 2024 retains all 9 scenes with eligible peak `0.2299`
  well below other 2024 fields (`0.8506–0.9129`).
- `dashboard_presentation_and_readability_fixes` — PASS: chart title/legend
  spacing and value-label padding, distinct multi-year weather colors with
  selected-year outline, dark high-contrast map boundaries (including missing
  fields), data-driven single-year NDVI peak range, minute-resolution
  timestamps, and readable table headings/labels.

## Integrated and analytics v2 validation

- Integrated build/validation:
  `validate_integrated_data.py --config config/story_east_phase6.json --reproducibility`
  → **PASS 18/18**, including
  `sentinel2_correction_provenance`, `sentinel2_corrected_ndvi_provenance`,
  preservation, and `reproducible_deterministic_outputs`.
- Analytics build/validation:
  `build_analytics.py --config config/story_east_phase6.json` then
  `validate_analytics.py --config config/story_east_phase6.json --reproducibility --hash-all-baseline`
  → **PASS 11/11**, including
  `sentinel2_correction_provenance_consistent`,
  preservation, and `reproducible_deterministic_outputs`.

## Legacy regression, unit tests, and repository validation

- Legacy dashboard validation with default Phase 3/4 mode:
  **PASS 11/11**, 0 failures (preserved 42 Phase 3/4 outputs; Phase 2 baseline
  and prior assignment artifacts unchanged; legacy `0.673313` Sentinel-2 and
  `0.901882` Landsat behavior retained).
- Unit/AppTest suite:
  `python -m unittest discover -s my-farm-advisor/row-crop-dashboard/tests -p 'test_*.py' -v`
  → **68 tests, OK** (61 existing legacy tests preserved plus 7 Phase 6 helper,
  presentation, provenance/cache, corrected-statistics, `ia-r8`, read-only,
  and AppTest checks).
- Repository validation:
  `./scripts/validate.sh` → **PASS**.

## Preservation confirmation

- Original Sentinel-2 `ndvi_tif` files and source raw red/NIR/SCL rasters were
  read only; no original raster was modified.
- Phase 2 baseline: 10,584 files and manifest SHA-256 unchanged.
- Validated Phase 3/4 outputs: 42 files under `derived/integrated` and
  `derived/analytics` match the preserved Phase 5 snapshot.
- Phase 6 corrected outputs: 42 files under `derived/integrated-v2` and
  `derived/analytics-v2` match the new Phase 6 snapshot.
- Prior assignment outputs, including Assignment 3 `ia-r3` dashboard artifacts,
  remain present and unchanged.
- No commit, push, merge, or PR was performed.

## Limitations

- `ia-r8` 2024 Sentinel-2 remains unusually low after verified correction
  (eligible peak `0.229933`); all 9 observations are retained without removal,
  interpolation, or forced explanation.
- Weather is NASA POWER grid-cell data; static soil sources remain separate and
  static; no yield estimates, management/fertilizer recommendations, causal
  claims, agronomic risk classifications, or composite soil-health scores are
  produced.
