# Phase 5 Validation Report

**Result:** PASS — 11/11 checks, 0 failures
**Validated at (UTC):** 2026-12-21T23:47:15Z
**Machine-readable summary:** [`validation_summary.json`](validation_summary.json)
**Runtime output hash snapshot:** [`runtime_output_hashes.json`](runtime_output_hashes.json)

## Checks

| # | Check ID | Description | Result |
| ---: | --- | --- | --- |
| 1 | `dashboard_files_and_docs_present` | Phase 5 app, dashboard data/chart/validation modules, tests, validation script, docs, reports, and runtime snapshot are present, non-empty, and syntactically valid | PASS |
| 2 | `phase3_phase4_runtime_outputs_unchanged` | All 42 approved Phase 3/4 runtime outputs match the recorded Phase 5 runtime snapshot and manifest SHA-256/byte-size records; both prior validation reports remain passed | PASS |
| 3 | `prior_assignments_and_baseline_preserved` | Phase 2 baseline manifest is unchanged, all 10,584 baseline runtime files are preserved, no unexpected runtime files exist, the 42 approved Phase 3/4 runtime outputs are the only new runtime files, and Assignment 3 `ia-r3` artifacts remain | PASS |
| 4 | `dashboard_scope_and_filters` | Dashboard loads exact 10 fields, 5 years, 50 field-years, 863 NDVI observations, 1,838 soil rows, and 50 coverage rows; grower/farm/field/year filters, all-fields option, and invalid-filter rejection work across every view | PASS |
| 5 | `overview_crop_rotation_and_insights` | Farm overview acreage, field counts, crop composition, annual distribution, rotation metrics, and descriptive insight selection match the validated Phase 4 analytical outputs | PASS |
| 6 | `weather_climate_views` | Weather summary cards, acreage-weighted comparisons, full-calendar daily charts, cumulative GDD, extreme-event days, and historical comparisons match validated Phase 4 metrics and identify NASA POWER grid-cell data | PASS |
| 7 | `ndvi_sensor_separation_and_scaling_audit` | NDVI views keep Sentinel-2 and Landsat strictly separate, use eligible Apr 1–Sep 30 actual observation dates, leave `ia-r8` Landsat missing, and document the verified Sentinel-2 `BOA_ADD_OFFSET` scaling artifact before displaying Landsat | PASS |
| 8 | `interactive_map_layers_and_missing_data` | All 11 map layers build from the validated GeoJSON for all-fields and focused-field views; crop/size/NDVI/soil coloring, legends, units, static soil notes, and grey missing-field traces (including `ia-r8` Landsat) work | PASS |
| 9 | `soil_static_source_separation_and_drainage` | Soil views keep SSURGO and SoilGrids separate by source/property/depth/unit/method, keep all soil values static, mark SoilGrids AWC unavailable, and show consistent field/farm drainage map-unit shares without a composite soil score | PASS |
| 10 | `coverage_provenance_and_read_only_guards` | Coverage/provenance views expose 38 explicit field-year gaps, 19 Landsat gaps, 119 missing-data notices, and validation status; dashboard modules contain no runtime writes, deprecated width flags, or unsupported yield/recommendation/causal/risk/score claims, and runtime outputs are unchanged after reads | PASS |
| 11 | `streamlit_app_smoke_and_interactions` | Streamlit AppTest renders all six dashboard tabs, default metrics, grower/farm/field/year filters, separate Sentinel-2/Landsat views, missing `ia-r8` Landsat handling, and the Landsat map warning without exceptions | PASS |

## Validation evidence details

### Files, docs, and syntax

- Required Phase 5 files present and non-empty: `app.py`,
  `src/row_crop_dashboard/dashboard_data.py`,
  `src/row_crop_dashboard/dashboard_charts.py`,
  `src/row_crop_dashboard/dashboard_validation.py`,
  `tests/test_dashboard.py`, `scripts/validate_dashboard.py`,
  `docs/DASHBOARD.md`, `docs/NDVI_AUDIT.md`,
  `reports/final-project/phase-5/README.md`,
  `reports/final-project/phase-5/validation_report.md`, and
  `reports/final-project/phase-5/runtime_output_hashes.json`.
- Python sources compile without syntax errors.

### Runtime output preservation

- Snapshot records **42** runtime outputs: **10** under `derived/integrated/`
  and **32** under `derived/analytics/`.
- Every file's byte size and SHA-256 match the Phase 5 snapshot; every
  manifest-recorded output and analytics source-input hash matches.
- Phase 3 integrated manifest validation remains passed (16 checks, 0 failed);
  Phase 4 analytics manifest validation remains passed (10 checks, 0 failed)
  and `validation_report.json` remains passed 10/10.
- Key manifest hashes:
  - `derived/integrated/data_coverage_manifest.json`:
    `75ab3e2c7e4d39019d3dc477fe94d8c934e02060c885ea37b536e015deb4be22`
  - `derived/integrated/validation_report.json`:
    `629ee4b80e4f51d1949956cac10a07fdcae3c1cacb9234442de024869ccdcd94`
  - `derived/analytics/analytics_manifest.json`:
    `5602cec6ef726e32e5adf00731af619313723fbe1a517b07fbc3d4be2ff9bcae`
  - `derived/analytics/validation_report.json`:
    `5b8aedce674b57f8a267b54b61463e81018793d5b5c3708e88395098c8a8a382`

### Baseline and prior assignment preservation

- Phase 2 baseline manifest SHA-256 unchanged:
  `67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`.
- All **10,584** baseline runtime files verified preserved (0 changed, 0
  missing); verification mode `sha256_all` recomputed all 10,584 baseline
  SHA-256 hashes; **42** expected new runtime files (Phase 3 + Phase 4), **0**
  unexpected new files; expected prefixes only `derived/integrated/` and
  `derived/analytics/`.
- Assignment 3 `ia-r3` dashboard PNG/JSON artifacts remain present.

### Scope, filters, and overview

- Loads 10 fields (`ia-r1`–`ia-r10`), 5 years (2021–2025), 50 field-years,
  18,260 daily weather rows, 863 NDVI observations, 1,838 soil rows, 50
  coverage rows, and 10 GeoJSON features.
- Field filter validated for `ia-r1`, `ia-r8`, `ia-r10`; unknown field/farm
  filters raise `InputValidationError`; all-fields and year filters work across
  overview, weather, NDVI, coverage, and map views.
- All-fields total **3,178.518426 acres / 1,286.30077 ha**; smallest `ia-r6`
  (109.47 acres), largest `ia-r1` (536.90 acres); `ia-r1` 5 field-years.
- Crops: **29 Corn / 21 Soybeans** field-years; area shares **57.5015% /
  42.4985%**; 2025: 8 Corn / 2 Soybeans (82.166% / 17.834% area). Annual shares
  sum to 100% each year.
- Rotation: 40 transitions, 33 changed (82.5%), 7 same, longest run 4;
  `ia-r1`: 4 transitions, 3 changed, longest run 2.
- Insights: 12 farm insights for all-fields; 13 insights (12 farm + 1 field)
  for a selected field; descriptive only with limitations.

### Weather and climate

- 2025 all-fields field-count mean: precipitation **712.70015 mm**, mean
  temperature **19.18455°C**, GDD **1,729.755 °C-day**, heavy precipitation
  **8.0 days**, hot days ≥30°C **25.0**, extreme heat ≥35°C **0.0**, frost
  ≤0°C **6.5**; acreage-weighted precipitation **712.6395 mm**.
- Period (2021–2025) field-count mean precipitation **515.72021 mm** /
  acreage-weighted **515.7758 mm**; `ia-r1` 2025 precipitation **713.8801 mm**
  and GDD **1,705.6598 °C-day**.
- Daily aggregate: 365 rows for 2025 (Jan 1–Dec 31), 1,826 rows for all years;
  10 fields per day; `T2M` daily mean used (matches Phase 4 `mean_temp_c`;
  verified `ia-r1` 2021 growing-season `T2M` mean 19.960054 vs capped
  `tmean_c` 20.034371).
- Event days: 3,425 growing-season rows, none outside season. Precipitation
  and temperature chart titles disclose NASA POWER grid-cell data; app
  clarifies full-calendar daily charts vs Apr 1–Sep 30 summary cards.

### NDVI and scaling audit

- Sentinel-2: 10 valid fields, 50 valid field-years, 282 eligible in-season
  observations, mean peak NDVI **0.6733127**, no missing fields.
- Landsat: 9 valid fields, 45 valid field-years, 219 eligible in-season
  observations, mean peak NDVI **0.9018824**, missing fields exactly `ia-r8`
  (5 field-years, `no_eligible_in_season_observations`); `ia-r8` 2024 returns
  `Missing` with blank peak.
- Sensor scopes contain only their sensor; all eligible rows are
  `in_growing_season = true`, `quality_flag = "ok"`, dates in Apr 1–Sep 30,
  no duplicate field/date rows, scene year matches `year`. Non-eligible rows
  remain preserved (450 Sentinel / 413 Landsat) and excluded from peaks/trends.
- Audit metadata verified: reported Sentinel 0.6733 vs offset-corrected 0.8751;
  Landsat 0.9019; Sentinel 2021 0.8825; 2022+ 0.6210 → 0.8732; same-date
  Landsat−Sentinel differences 2021 0.0247 (26), 2023 0.1468→0.0250 (13),
  2024 0.1141→0.0402 (7).
- `docs/NDVI_AUDIT.md` documents scaling, cloud masking, valid-pixel filtering
  (`[-1, 1]`, min 0.80), Apr 1–Sep 30 seasonal filtering, Landsat scale
  **0.0000275** / offset **-0.2**, baseline **04.00** effective
  **2022-01-25**, `BOA_ADD_OFFSET = -1000`, `ia-r8` missingness, and that
  existing outputs are **not modified** with **no Phase 3** runtime rewrite.
- App surfaces the NDVI scaling audit callout before the sensor view; Landsat
  and Sentinel-2 views never mix; combined sensor requests are rejected.

### Interactive map

- GeoJSON contains 10 validated features; 11 unique map metric options.
- For every layer and for all-fields/focused-field and all-years/2024 scopes:
  values and missing fields partition the 10 fields; a choropleth trace is
  present; missing fields produce a grey `Missing data` trace; focused field
  zoom (12.4) is applied.
- Landsat map missing `ia-r8` for all years and 2024 (9 values); Sentinel map
  has 10 values with scaling-audit caveat; Landsat caveat states verified
  scaling.
- Crop map uses selected year or latest year 2025 with `Crop in 2025` label;
  `ia-r1` 2024 Corn, `ia-r2` 2024 Soybeans. Size map `ia-r1` 536.895492 acres.
- All 7 soil map layers are unchanged between 2021 and 2025 with static / no
  year dimension notes.

### Soil intelligence

- SSURGO scope: 80 rows, 8 properties, only source `ssurgo`, static flags
  true, no annual values; `ia-r1` pH weighted mean **6.671543**.
- SoilGrids scope: 90 rows, 9 properties, only source `soilgrids_250m`, static
  flags true, no annual values; AWC unsupported and absent; no soil summary
  table has a year column.
- Drainage: derived field/farm map-unit shares sum to 100%; field fractions
  sum to 1.0; derived all-fields shares match Phase 4 farm drainage summary
  within 0.01 percentage point; chart and UI labels explain dominant-component
  map-unit assignment and separate component shares.
- UI states static soil, no composite soil-health score, SoilGrids AWC
  unavailable, and renders the drainage chart.

### Coverage, provenance, and read-only guards

- Coverage: 50 field-year rows; 38 explicit gaps; 19 Landsat in-season gaps;
  0 Sentinel in-season gaps; `ia-r8` 2024 row present.
- Missing notices: 119 total, 32 in 2024, 24 for `ia-r8`.
- Quality summary matches Phase 4 manifest: validation passed, 10 checks, 0
  failed, 10 fields, 50 field-years, 3,425 weather event rows, 863 NDVI
  observations, 119 notices, sensors separate, soil static only, preservation
  preserved.
- Static checks confirm no runtime/repository write calls in `app.py`,
  `dashboard_data.py`, or `dashboard_charts.py`; no deprecated
  `use_container_width`; no unsupported yield/recommendation/causal/risk/score
  claim language outside explicit negations; runtime snapshot hashes unchanged
  after reads.
- Coverage/provenance UI contains validation/provenance, missing-notice
  details, field-year coverage/gaps, NDVI audit details, and documented
  limitations sections.

### Streamlit AppTest smoke and interactions

- Default run: 0 exceptions, 0 errors; six tabs in order; sidebar/control
  selectboxes present (`Grower`, `Farm`, `Field`, `Year`, `Map color`,
  `Focus field on map`, `SSURGO property`, `SoilGrids 0-30 cm property`);
  sensor radio options `Sentinel-2`, `Landsat`; default metrics include
  `Total acreage` = **3,178.5 ac**, `Sentinel-2 mean peak NDVI`, and
  `Seasonal precipitation`.
- Filter `ia-r8` + 2024: no exceptions; `Landsat peak NDVI (2024)` = `Missing`;
  `Crop 2024` = `Soybeans`.
- Switch sensor to Landsat: no exceptions; Landsat metric present, Sentinel
  metric absent.
- Reset field/year and select Landsat map color: no exceptions; explicit
  warning mentions `ia-r8`.

## Unit tests and repository validation

- Unit tests: **61/61 passed** via
  `python -m unittest discover -s my-farm-advisor/row-crop-dashboard/tests -p 'test_*.py' -v`
  (13 Phase 3 + 23 Phase 4 + 25 Phase 5).
- Repository validation: `./scripts/validate.sh` passed with **44 pass, 0
  warn, 0 fail**.

## Limitations and exclusions

- Weather is NASA POWER grid-cell data, not field-measured weather.
- Static soil properties are separate from annual observations; SSURGO and
  SoilGrids are not merged; SoilGrids is 250 m and lacks AWC.
- Sentinel-2 post-2022 NDVI magnitudes are preserved as validated but known
  biased low; Landsat scaling is verified. Sensors are never combined.
- `ia-r8` has no eligible in-season Landsat observations; Landsat has documented
  missing months for 19 field-years. Missing values are never zero-filled or
  interpolated.
- CDL leaves a small explicit unclassified remainder (0.10–2.11%).
- Dashboard is descriptive only: no yield estimates, fertilizer or management
  recommendations, causal claims, agronomic risk classifications, or composite
  soil-health scores.
- Phase 5 does not expand to Illinois/Nebraska, write runtime files, or
  commit/push/merge.
