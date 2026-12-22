# Final Project — Phase 4: Analytical Metrics and Soil Intelligence

## Scope and status

- **Branch:** `final-project-dashboard` (Phase 3/4 work uncommitted and
  unpushed, awaiting approval)
- **Grower / farm:** `ia-story-grower` / `story-east-farm` (Story County,
  Iowa; display label `Story East Farm`)
- **Coverage:** exact **10 fields** (`ia-r1`–`ia-r10`), **5 years**
  (2021–2025), exact **50 unique field-years**
- **Inputs:** validated Phase 3 integrated tables only, read read-only with
  SHA-256 verification against `derived/integrated/data_coverage_manifest.json`
- **Status:** Phase 4 build **PASS**; validation **PASS (10/10 checks, 0
  failures)**; unit tests **36/36 passed** (13 Phase 3 + 23 Phase 4);
  repository validation **PASS (44 pass, 0 warn, 0 fail)**
- **Not in this phase:** Streamlit interface, Illinois/Nebraska expansion,
  yield estimates, fertilizer or management recommendations, causal claims,
  agronomic risk classifications, composite soil-health scores, or Git
  commit/push/merge/PR

## Analytical outputs

Runtime location (outside Git):

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/analytics/
```

All outputs are deterministic: rebuilding in a fresh directory produces
byte-identical CSV and deterministic JSON outputs.

### Farm, field, crop, and rotation

- **`field_overview.csv`** (10 rows): acreage, farm area share, size rank,
  crop sequence and changes, dominant-share stats, coverage-gap counts, and
  availability flags.
- **`field_crop_rotation_history.csv`** (10 rows) and
  **`field_year_crop_rotation.csv`** (50 rows): wide and long rotation views
  with previous/next crop and transition type.
- **`annual_crop_distribution.csv`** (10 rows) and
  **`crop_composition_summary.csv`** (2 rows): annual and 2021–2025 crop
  field-count and acreage shares.

### Weather and climate

- **`weather_field_year_metrics.csv`** (50 rows): calendar-year precipitation
  and mean temperature; growing-season (Apr 1–Sep 30) GDD total, 500/1,000
  °C-day milestones, heavy precipitation (≥25 mm), hot day (≥30°C), extreme
  heat (≥35°C), and frost (≤0°C) counts; wettest/hottest/coldest dates.
- **`weather_event_days.csv`** (3,425 rows): growing-season threshold event
  days only.
- **`weather_historical_comparisons.csv`** (350 rows): field values vs field
  5-year means and farm-year field-count/acreage-weighted means.
- **`weather_farm_year_summary.csv`** (5 rows) and
  **`weather_farm_period_summary.csv`** (1 row): field-count and
  acreage-weighted averages reported separately with valid counts and ranges.

### NDVI and vegetation (Sentinel-2 and Landsat separate)

- **`ndvi_field_year_sensor_summary.csv`** (100 rows): per field-year-sensor
  eligible in-season metrics, quality/coverage flags, and missing status.
- **`ndvi_consecutive_changes.csv`** (863 rows): all Phase 3 observations
  preserved, with ±0.05 change detection and explicit exclusion reasons.
- **`ndvi_field_sensor_summary.csv`** (20 rows),
  **`ndvi_farm_year_sensor_summary.csv`** (10 rows), and
  **`ndvi_historical_comparisons.csv`** (100 rows): field-sensor, farm-year
  sensor, and historical baseline comparisons.
- Eligible observations: in-season (`in_growing_season = true`) and
  `quality_flag = "ok"`. Missing peaks/trends stay blank, never zero or
  interpolated. Trend is OLS slope per 30 days vs days since Apr 1, with R²
  and `n`.

### Static soil intelligence (SSURGO and SoilGrids separate)

- **`soil_ssurgo_field_property_summary.csv`** (80 rows): weighted and
  unweighted field-property means for 8 SSURGO properties.
- **`soil_ssurgo_depth_profile.csv`** (992 rows): SSURGO depth-interval
  profiles.
- **`soil_ssurgo_map_unit_composition.csv`** (100 rows),
  **`soil_ssurgo_drainage_summary.csv`** (46 rows), and
  **`soil_ssurgo_drainage_farm_summary.csv`** (7 rows): map-unit/component
  composition and drainage shares with explicit `area_share_note`.
- **`soilgrids_depth_profile.csv`** (270 rows),
  **`soilgrids_0_30cm_summary.csv`** (90 rows), and
  **`soil_awc_availability.csv`** (2 rows): SoilGrids depth-specific and
  0–30 cm fixed-thickness-weighted/unweighted summaries; AWC explicitly
  unavailable.
- **`soil_farm_summary.csv`** (67 rows): farm summaries separated by
  source/depth/unit/method, including preserved legacy SSURGO summary.
- All soil outputs carry `soil_is_static = true` and
  `annual_soil_values_included = false`; no year column exists.

### Benchmarking, interpretation, and provenance

- **`field_benchmark_metrics.csv`** (300 rows = 30 metrics × 10 fields) and
  **`farm_benchmark_averages.csv`** (30 rows): field values, ranks (1 =
  highest), departures, and both farm field-count and acreage-weighted
  averages with valid/missing counts and missing field lists.
- **`missing_data_notices.csv`** (119 rows): explicit NDVI, crop, soil, and
  static-soil notices.
- **`insights.csv`** (22 rows) and **`insights.json`**: 12 farm-level + 10
  field-level descriptive template insights with supporting metrics and
  limitations; no recommendation, prediction, causal, risk-classification, or
  score language.
- **`farm_summary.json`**: structured farm overview, crop, weather, NDVI,
  soil, benchmarking, coverage, and limitations with explicit flags.
- **`analytics_manifest.json`** and **`validation_report.json`**: scope,
  definitions, input/output hashes, coverage, preservation, and validation.

See [`docs/ANALYTICS.md`](../../../my-farm-advisor/row-crop-dashboard/docs/ANALYTICS.md)
for complete metric definitions, formulas, output paths, and limitations.

## Representative results

### Farm overview and crop rotation

- 10 fields totaling **3,178.5 acres (1,286.3 ha)**; field sizes 109.5 acres
  (`ia-r6`) to 536.9 acres (`ia-r1`), median 344.5 acres.
- 50 field-years: **29 Corn (58.0% of field-years, 57.5% of summed
  field-year area)** and **21 Soybeans (42.0% / 42.5%)**.
- 40 consecutive-year field transitions: **33 changed (82.5%)**, **7 same
  (17.5%)**; all 10 fields had at least one change; longest same-crop run was
  **4 consecutive years** (`ia-r4`).
- 2025 annual distribution: Corn 8 fields / 82.2% of acres; Soybeans 2 fields
  / 17.8% of acres.

### Weather and climate

- 2021–2025 growing-season precipitation: field-count mean **515.7202 mm**,
  acreage-weighted mean **515.7758 mm**; range 348.36–713.88 mm across
  field-years.
- Mean temperature: **19.7092°C** field-count / **19.7177°C**
  acreage-weighted; GDD total: **1,851.89** / **1,853.31 °C-day**.
- Event-day means (field-count / acreage-weighted): heavy precipitation
  **3.50 / 3.48 days**, hot days ≥30°C **50.50 / 50.62**, extreme heat ≥35°C
  **6.10 / 6.12**, frost ≤0°C **8.40 / 8.38**.
- Annual precipitation means ranged from 2023 (367.06 mm field-count) to 2025
  (712.70 mm); extreme-heat day means ranged from 0.0 (2025) to 13.0 (2023).

### NDVI and vegetation

- Quality summary: Sentinel-2 450 scenes (`ok=401`,
  `low_valid_fraction=46`, `no_valid_pixels=3`; 282 eligible in-season);
  Landsat 413 scenes (`ok=325`, `low_valid_fraction=83`,
  `no_valid_pixels=5`; 219 eligible in-season).
- Five field-year-sensor rows have no eligible in-season observations: Landsat
  for **`ia-r8` in all five years (2021–2025)**; these peaks/trends remain
  blank and `ia-r8` is listed as missing in Landsat benchmark averages.
- Sentinel 5-year mean peak NDVI **0.6733** field-count / **0.6791**
  acreage-weighted across 10 valid fields; Landsat **0.9019 / 0.9018** across
  9 valid fields.
- Sentinel 5-year mean trend **0.0690 / 0.0718** NDVI per 30 days; Landsat
  **0.0877 / 0.0890** (9 valid fields).

### Soil intelligence

- **SSURGO weighted topsoil means** (field-count / acreage-weighted):
  pH 1:1 **6.7247 / 6.6712**; organic matter **4.3717 / 4.5492%**; clay
  **27.0267 / 27.3476%**; sand **33.3314 / 32.8492%**; silt **39.6419 /
  39.8031%**; CEC pH 7 **22.5497 / 22.9659 cmol(+)/kg**; bulk density
  **1.2612 / 1.2492 g/cm3**; AWC ratio **0.1895 / 0.1901 cm/cm**.
- Unweighted SSURGO means reproduce legacy summary values (e.g., pH **6.8004**
  unweighted vs **6.7247** weighted), both reported and labeled.
- **SoilGrids 0–30 cm weighted means** (field-count / acreage-weighted): clay
  **32.8658 / 32.6206%**; sand **27.8602 / 27.8831%**; silt **39.2737 /
  39.4964%**; SOC **19.2378 / 19.1908 hg/cdm3**; total nitrogen **2.1230 /
  2.0893 g/kg**; CEC **22.8261 / 22.9322 cmol(+)/kg**; bulk density **1.5465
  / 1.5497 Mg/m3**; pH **6.4662 / 6.4656**; coarse fragments **1.9851 /
  1.9065 cm3/dm3**.
- SoilGrids AWC is explicitly unavailable; no value is imputed.
- SSURGO farm drainage map-unit area shares sum to 100% (dominant-component
  assignment): Poorly drained 37.96%, Well drained 33.04%, Somewhat poorly
  drained 18.29%, Moderately well drained 6.88%, Very poorly drained 3.25%,
  Somewhat excessively drained 0.46%, Excessively drained 0.11%. Component
  area shares sum to 86.12% because tabulated component percentages do not
  total 100% per map unit; the gap is documented in `area_share_note`.

### Benchmarking and missing data

- 30 benchmark metrics × 10 fields = 300 metric-field rows; 30 farm average
  rows. Field-count and acreage-weighted averages differ visibly for field
  size (200.0 vs 250.0 acres in unit tests; farm geometry acres 317.85 vs
  395.50 because field-count mean weights all fields equally and
  acreage-weighted mean weights by area).
- 119 missing-data notices: 76 NDVI coverage-gap notices, 35 excluded non-`ok`
  scene notices, 5 missing eligible field-year-sensor notices, 1 CDL
  unclassified-remainder notice, 1 SoilGrids AWC-unavailability notice, and 1
  static-soil notice.
- 22 descriptive insights (12 farm + 10 field), each with supporting metrics
  and limitations.

## Validation results

Validation passed **10/10 checks**:

| # | Check ID | Result |
| ---: | --- | --- |
| 1 | `analytics_files_and_manifest` | PASS |
| 2 | `phase3_integrated_inputs_unchanged` | PASS |
| 3 | `overview_and_crop_rotation_metrics` | PASS |
| 4 | `weather_climate_metrics_and_comparisons` | PASS |
| 5 | `ndvi_metrics_sensor_separation_and_missingness` | PASS |
| 6 | `soil_intelligence_sources_units_depths_and_methods` | PASS |
| 7 | `field_benchmarking_averages_and_transparency` | PASS |
| 8 | `automated_insights_limitations_and_missing_notices` | PASS |
| 9 | `prior_assignments_preserved_and_baseline_unchanged` | PASS |
| 10 | `reproducible_deterministic_outputs` | PASS |

Preservation and reproducibility:

- Phase 3 integrated tables and manifest remain byte-identical to their
  validated SHA-256 hashes.
- Phase 2 baseline manifest SHA-256 unchanged:
  `67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`.
- Full SHA-256 verification of all **10,584** baseline runtime files:
  **0 changed, 0 missing**.
- **42 new runtime files** under the expected prefixes
  `derived/integrated/` (10) and `derived/analytics/` (32); **0 unexpected new
  files**.
- Fresh temporary rebuild produced byte-identical SHA-256 for all 30
  deterministic CSV/JSON outputs (28 CSV tables + `farm_summary.json` +
  `insights.json`).
- Assignment 3 `ia-r3` runtime artifacts remain present.

Unit tests: **36/36 passed** — 13 Phase 3 tests in
`test_row_crop_dashboard.py` and 23 Phase 4 tests in `test_analytics.py`
covering math/averaging, overview/rotation, weather thresholds/comparisons,
NDVI eligible filtering/sensor separation/missingness, soil units/depths/
weighting/AWC gap/drainage shares, benchmarking baselines, missing notices,
insight restrictions, and deterministic serialization.

Repository validation: `./scripts/validate.sh` passed **44 pass, 0 warn,
0 fail**.

## Documentation and code locations

- Workflow docs: `my-farm-advisor/row-crop-dashboard/README.md`,
  `GUIDE.md`, `AGENTS.md`
- Phase 4 analytics documentation:
  `my-farm-advisor/row-crop-dashboard/docs/ANALYTICS.md`
- Configuration:
  `my-farm-advisor/row-crop-dashboard/config/story_east_phase4.json`
- Package modules:
  `my-farm-advisor/row-crop-dashboard/src/row_crop_dashboard/`
  (`analytics_config.py`, `analytics_inputs.py`, `analytics_math.py`,
  `analytics_overview.py`, `analytics_weather.py`, `analytics_ndvi.py`,
  `analytics_soil.py`, `analytics_benchmarking.py`,
  `analytics_interpretation.py`, `analytics_build.py`,
  `analytics_validation.py`)
- CLI scripts:
  `my-farm-advisor/row-crop-dashboard/scripts/build_analytics.py`,
  `validate_analytics.py`
- Unit tests:
  `my-farm-advisor/row-crop-dashboard/tests/test_analytics.py`
  (plus `test_row_crop_dashboard.py`)
- Validation summary:
  [`validation_summary.json`](validation_summary.json)
- Detailed validation report:
  [`validation_report.md`](validation_report.md)

## Key limitations

- Static soil properties are not year-specific and remain separate from annual
  observations.
- SSURGO and SoilGrids remain separate by source/property/depth/unit/method;
  SoilGrids is 250 m and lacks an AWC band, with no imputation.
- SSURGO horizons use the approved top-depth <30 cm scope (bottoms to 140 cm);
  weighted and legacy unweighted means are both reported.
- SSURGO component percentages can sum below 100%; map-unit and component
  drainage shares are reported separately with notes.
- Landsat has documented missing months for 19 field-years and `ia-r8` has no
  eligible in-season Landsat observations in 2021–2025; missing values remain
  blank and are excluded from averages/ranks.
- Sentinel-2 and Landsat NDVI remain strictly separate; no combined or
  interpolated index.
- Weather is NASA POWER grid-cell data, not field-measured weather.
- CDL composition retains a small explicit unclassified remainder (0.10–2.11%).
- Automated insights are descriptive templates only; no yield estimates,
  management recommendations, causal claims, agronomic risk classifications,
  or composite soil-health scores.
- Field-count and acreage-weighted averages are reported separately with valid
  counts and missing fields.
- The runtime `farm.json` display name is `Default Farm`; the dashboard config
  supplies `Story East Farm`.

## Next step

Stop after Phase 4 and await approval before Phase 5 or any scope expansion.
All Phase 3/4 work remains uncommitted and unpushed on
`final-project-dashboard`.
