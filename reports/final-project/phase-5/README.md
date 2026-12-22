# Final Project — Phase 5: Interactive Row Crop Intelligence Dashboard

## Scope and status

- **Branch:** `final-project-dashboard` (Phase 3/4/5 work uncommitted and
  unpushed, awaiting approval)
- **Grower / farm:** `ia-story-grower` / `story-east-farm` (Story County,
  Iowa; display label `Story East Farm`)
- **Coverage:** exact **10 fields** (`ia-r1`–`ia-r10`), **5 years**
  (2021–2025), exact **50 unique field-years**
- **Inputs:** validated Phase 3 integrated datasets and Phase 4 analytical
  outputs only, read read-only; no runtime files are written by the dashboard
- **Status:** Phase 5 dashboard **PASS**; validation **PASS (11/11 checks, 0
  failures)**; unit tests **61/61 passed** (13 Phase 3 + 23 Phase 4 + 25
  Phase 5); repository validation **PASS (44 pass, 0 warn, 0 fail)**
- **Not in this phase:** Illinois/Nebraska expansion, yield estimates,
  fertilizer or management recommendations, causal claims, agronomic risk
  classifications, composite soil-health scores, combining Sentinel-2 and
  Landsat NDVI, or Git commit/push/merge/PR

## Application

A professional, read-only Streamlit application at
`my-farm-advisor/row-crop-dashboard/app.py` built from the validated Phase 3/4
runtime outputs. See
[`docs/DASHBOARD.md`](../../../my-farm-advisor/row-crop-dashboard/docs/DASHBOARD.md)
for architecture, sections, filters, and safeguards.

### Layout and design

- Clean agricultural analytics style with restrained green/gold palette,
  consistent typography, clear metric cards, readable Plotly charts, explicit
  units, and missing-data notices.
- Dynamic hero reflecting the selected grower/farm/field/year scope.
- Sidebar filters: **Grower**, **Farm**, **Field** (`All fields` + 10 fields),
  and **Year** (`All years (2021-2025)` + 2021–2025), propagating to all tabs.
- Six tabs: **Farm Overview**, **Field Map**, **Weather & Climate**,
  **NDVI & Vegetation**, **Soil Intelligence**, **Coverage & Provenance**.

### Farm Overview

- Total acreage (3,178.5 acres / 1,286.3 ha for all fields), field count,
  field-year count, selected-year crop summary, field size comparison, crop
  composition (field, field-year, and area shares), annual crop distribution,
  rotation/change summaries (40 transitions, 33 changed = 82.5%, longest
  same-crop run 4), and descriptive farm insights from Phase 4.

### Interactive Field Map

- Uses the validated `field_master.geojson` boundaries (10 fields, EPSG:4326)
  and always shows all 10 fields for spatial context; a focus selector zooms to
  and emphasizes a selected field, and map click selection populates field
  details.
- **11 map layers**: crop, field size, Sentinel-2 NDVI, Landsat NDVI, SSURGO
  pH, organic matter, AWC, clay, and SoilGrids 0–30 cm clay, pH, SOC.
- Legends, units, hover details, period notes, static-soil notes, and NDVI
  audit caveats are shown. Crop maps use the selected year or latest year
  (2025) for all-years; NDVI maps use selected-year observed peak or 5-year
  mean observed peak; soil layers are static.
- Missing fields are drawn with a grey `Missing data` trace and explicit
  warning (for example, `ia-r8` for Landsat NDVI). A collapsible data table
  lists values, units, and missing fields.

### Weather & Climate

- **NASA POWER grid-cell data**, not field-measured observations; disclosed in
  the tab and chart titles.
- Summary cards and historical comparisons use approved Phase 4 April 1–Sep 30
  growing-season field-year metrics, reporting field-count and acreage-weighted
  means separately where applicable (2025 precipitation 712.70 mm field-count /
  712.64 mm acreage-weighted; 2025 GDD 1,729.76 °C-day).
- Daily precipitation and temperature charts show the full calendar year(s);
  temperature uses `T2M` mean matching Phase 4 `mean_temp_c`.
- Cumulative GDD (`max(0, min((T2M_MAX + T2M_MIN)/2, 30) - 10)`), extreme event
  day counts (heavy precipitation ≥25 mm, hot day ≥30°C, extreme heat ≥35°C,
  frost ≤0°C), and historical comparisons.

### NDVI & Vegetation (sensor-separated)

- **Sentinel-2** and **Landsat** views are strictly separate; no combined or
  interpolated index exists.
- Charts use eligible in-season observations only (`in_growing_season == true`
  and `quality_flag == "ok"`) on actual scene dates; low/zero-valid and
  out-of-season scenes are never interpolated or zero-filled.
- Seasonal NDVI charts, observed peak NDVI and peak dates, field/year
  comparisons, and a field-year heatmap with explicit `Missing` cells.
- **NDVI scaling audit** is surfaced before the sensor view and before Landsat
  results: Sentinel-2 post-2022 scenes are biased low because
  `BOA_ADD_OFFSET = -1000` DN was not applied in preserved Phase 3 outputs
  (5-year mean peak 0.6733 reported vs 0.8751 offset-corrected); Landsat
  scaling is verified (0.9019; 45 field-years, `ia-r8` missing all years).
- Full evidence: [`docs/NDVI_AUDIT.md`](../../../my-farm-advisor/row-crop-dashboard/docs/NDVI_AUDIT.md).

### Soil Intelligence

- Static only: year filter does not change soil values; no year column exists
  in soil outputs.
- **SSURGO** and **SoilGrids 250 m** kept separate by source, property, depth,
  unit, and method; no cross-source merging or averaging.
- SSURGO weighted topsoil (<30 cm top depth) properties, depth profiles, and
  map-unit/component composition; SoilGrids 0–30 cm fixed-thickness-weighted
  summaries with **AWC explicitly unavailable** and not imputed.
- Drainage chart derives map-unit shares read-only from the validated Phase 4
  map-unit composition table by assigning each unique map unit to its dominant
  component, then acreage-weights across selected fields; field and farm shares
  sum to 100% and match the Phase 4 farm drainage summary. No composite
  soil-health score or agronomic risk classification.

### Coverage & Provenance

- Validation status (Phase 4 10/10 checks, 0 failures), counts (10 fields, 50
  field-years, 18,260 daily weather rows, 863 NDVI observations, 1,838 soil
  rows), sensor-separation and static-soil flags, and preservation status.
- Field-year coverage and explicit gaps: 38 field-years with explicit gaps, 19
  Landsat in-season gaps, 0 Sentinel-2 in-season gaps; missing-data notice
  details (119 notices; 32 in 2024; 24 for `ia-r8`) scoped to filters.
- Provenance sources, documented limitations, NDVI scaling-audit details, and
  a footer restating scope and non-claims.

## NDVI discrepancy investigation (summary)

Before displaying Landsat, all 863 Phase 3 observations were audited:

- Recompute matches integrated `mean_ndvi` within 5e-7 for both sensors.
- Sentinel-2 5-year field-year mean peak NDVI: **0.6733** reported (50
  field-years) vs **0.8751** with the `-1000` DN offset applied; 2021 (pre-
  baseline 04.00) is **0.8825** unaffected; 2022–2025 is **0.6210** reported vs
  **0.8732** corrected.
- Landsat 5-year field-year mean peak NDVI: **0.9019** (45 field-years; `ia-r8`
  missing all years).
- Same-date eligible overlap Landsat − Sentinel: 2021 **0.0247** (26 rows,
  unaffected); 2023 **0.1468 → 0.0250** after offset correction (13 rows); 2024
  **0.1141 → 0.0402** (7 rows).
- Scaling, cloud masking, valid-pixel filtering (`[-1, 1]`, min fraction
  **0.80**), and Apr 1–Sep 30 seasonal filtering verified; eligible
  observations: 282 Sentinel / 50 field-years, 219 Landsat / 45 field-years.
- **Root cause:** Sentinel-2 L2A processing baseline **04.00** (effective
  **2022-01-25**) carries `BOA_ADD_OFFSET = -1000` DN; Phase 3
  `compute_sentinel_ndvi` used raw red/NIR DN without subtracting the offset.
  Landsat Collection 2 scaling (**0.0000275**, offset **-0.2**) and `QA_PIXEL`
  bits 1–5 masking are correct.
- **Preservation:** no Phase 3 or Phase 4 runtime output was modified; the
  dashboard preserves validated values with explicit caveats and displays
  Landsat after this audit is documented.

## Validation results

Validation passed **11/11 checks**:

| # | Check ID | Result |
| ---: | --- | --- |
| 1 | `dashboard_files_and_docs_present` | PASS |
| 2 | `phase3_phase4_runtime_outputs_unchanged` | PASS |
| 3 | `prior_assignments_and_baseline_preserved` | PASS |
| 4 | `dashboard_scope_and_filters` | PASS |
| 5 | `overview_crop_rotation_and_insights` | PASS |
| 6 | `weather_climate_views` | PASS |
| 7 | `ndvi_sensor_separation_and_scaling_audit` | PASS |
| 8 | `interactive_map_layers_and_missing_data` | PASS |
| 9 | `soil_static_source_separation_and_drainage` | PASS |
| 10 | `coverage_provenance_and_read_only_guards` | PASS |
| 11 | `streamlit_app_smoke_and_interactions` | PASS |

- Runtime preservation: all 42 Phase 3/4 runtime files (10 integrated + 32
  analytics) match the Phase 5 snapshot and manifest SHA-256/byte records; 0
  unexpected runtime files; Phase 2 baseline manifest hash unchanged
  (`67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`); 10,584
  baseline files preserved; Assignment 3 `ia-r3` artifacts remain.
- Unit tests: **61/61 passed** (13 Phase 3 + 23 Phase 4 + 25 Phase 5).
- Repository validation: `./scripts/validate.sh` **PASS (44 pass, 0 warn, 0
  fail)**.
- Detailed report:
  [`validation_report.md`](validation_report.md); machine-readable summary:
  [`validation_summary.json`](validation_summary.json); runtime hashes:
  [`runtime_output_hashes.json`](runtime_output_hashes.json).

## Commands

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime

# Launch dashboard
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m streamlit run my-farm-advisor/row-crop-dashboard/app.py

# Validate dashboard, runtime hashes, baseline preservation, and AppTest smoke
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --hash-all-baseline

# Unit tests
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m unittest discover -s my-farm-advisor/row-crop-dashboard/tests -p 'test_*.py' -v

# Repository validation
./scripts/validate.sh
```

## Limitations and exclusions

- Weather is NASA POWER grid-cell data, not field-measured weather.
- Static soil properties are separate from annual observations; SSURGO and
  SoilGrids are never merged; SoilGrids lacks AWC.
- Sentinel-2 post-2022 NDVI magnitudes are preserved as validated but known
  biased low due to the unapplied `BOA_ADD_OFFSET`; Landsat scaling is verified.
  Sensors are never combined.
- `ia-r8` has no eligible in-season Landsat observations (all years); Landsat
  has documented missing months for 19 field-years. Missing values stay blank
  and are never interpolated or zero-filled.
- CDL leaves a small explicit unclassified remainder (0.10–2.11%).
- The dashboard is descriptive only: no yield estimates, fertilizer or
  management recommendations, causal claims, agronomic risk classifications,
  or composite soil-health scores.
- No commit, push, merge, or PR was performed; Phase 5 awaits approval.
