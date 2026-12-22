# Phase 4 Validation Report

**Result:** PASS — 10/10 checks, 0 failures
**Validated at (UTC):** 2026-12-21T21:11:39Z
**Runtime validation report:**
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/analytics/validation_report.json`
**Machine-readable summary:** [`validation_summary.json`](validation_summary.json)

## Checks

| # | Check ID | Description | Result |
| ---: | --- | --- | --- |
| 1 | `analytics_files_and_manifest` | All Phase 4 analytical CSV/JSON outputs and the manifest exist, are non-empty, and match recorded SHA-256, byte size, row count, and scope | PASS |
| 2 | `phase3_integrated_inputs_unchanged` | Phase 3 integrated tables and manifest remain byte-identical to their validated hashes | PASS |
| 3 | `overview_and_crop_rotation_metrics` | Field overview, crop composition, annual distribution, and rotation history match Phase 3 crop labels and area totals | PASS |
| 4 | `weather_climate_metrics_and_comparisons` | Weather metrics match Phase 3 daily calculations, event-day thresholds and counts are exact, and field-count vs acreage-weighted averages are transparently computed | PASS |
| 5 | `ndvi_metrics_sensor_separation_and_missingness` | NDVI metrics preserve Sentinel-2 and Landsat separation, match eligible in-season observations, retain all quality/coverage flags, and leave missing values blank without interpolation | PASS |
| 6 | `soil_intelligence_sources_units_depths_and_methods` | Soil analytics are static, keep SSURGO and SoilGrids separate by source/depth/unit/method, recompute weighted and unweighted means exactly, preserve legacy summary agreement, and explicitly mark SoilGrids AWC unavailable | PASS |
| 7 | `field_benchmarking_averages_and_transparency` | Field benchmark metrics recompute from source analytical tables, ranks are 1=highest, missing NDVI stays blank, and field-count vs acreage-weighted averages are reported separately | PASS |
| 8 | `automated_insights_limitations_and_missing_notices` | Automated insights are descriptive, tied to verified metrics, include explicit limitations, avoid forbidden recommendation/prediction/causal/risk/score language, and missing-data notices cover all documented gaps | PASS |
| 9 | `prior_assignments_preserved_and_baseline_unchanged` | Phase 2 baseline manifest is unchanged, all 10,584 baseline runtime files are preserved, no unexpected runtime files exist, Phase 3 integrated outputs are unchanged, and Assignment 3 `ia-r3` artifacts remain | PASS |
| 10 | `reproducible_deterministic_outputs` | Rebuilding the Phase 4 analytical layer in a fresh temporary directory produces byte-identical CSV and JSON outputs | PASS |

## Validation evidence details

### Inputs and provenance

- All Phase 4 calculations read only the validated Phase 3 integrated tables
  under `derived/integrated/`.
- Phase 3 manifest hash and all 8 integrated table hashes/sizes verified before
  build and after validation; 0 changes.
- Scope matches config: `ia-story-grower` / `story-east-farm`, 10 fields
  (`ia-r1`–`ia-r10`), 2021–2025, 50 field-years.
- Manifest records config hash, definitions, units, input hashes, output
  hashes, coverage, limitations, preservation, and validation status.

### Overview, crop, and rotation

- Field areas and totals match Phase 3 `field_master.csv` (3,178.5 acres /
  1,286.3 ha).
- Crop counts match Phase 3: 29 Corn, 21 Soybeans; annual distributions sum to
  10 fields and 100% field-count/area shares per year.
- Crop sequence and transition metrics recomputed from Phase 3 field-year
  crop labels: 40 consecutive transitions, 33 changes, 7 same, longest run 4.

### Weather and climate

- 50 field-year metric rows recomputed from `daily_weather.csv`; GDD formula
  `max(0, min((T2M_MAX + T2M_MIN)/2, 30) - 10)` and milestones 500/1,000
  verified.
- 3,425 growing-season event rows match thresholds: heavy precipitation ≥25
  mm, hot day ≥30°C, extreme heat ≥35°C, frost ≤0°C; no outside-season rows.
- 350 historical comparison rows (50 field-years × 7 metrics) recomputed
  against field 5-year and farm-year baselines.
- Farm-year (5 rows) and period (1 row) summaries verify both field-count and
  acreage-weighted means, valid counts, min/max, and pooled vs mean-of-annual
  definitions.

### NDVI and vegetation

- 100 field-year-sensor rows (50 field-years × 2 sensors), no duplicate keys;
  Sentinel-2 and Landsat never mixed.
- 863 consecutive-change rows preserve every Phase 3 observation; only
  in-season `ok` observations have deltas/change types; excluded rows retain
  explicit reasons.
- Eligible observation counts match Phase 3: 282 Sentinel, 219 Landsat.
- Peak NDVI, mean/min eligible NDVI, min-to-peak gain, change counts, and OLS
  trend per 30 days with R² and `n` recomputed and matched.
- Five missing field-year-sensor rows (`ia-r8` Landsat 2021–2025) have blank
  peaks/trends, `data_status = "no_eligible_in_season_observations"`, and
  explicit missing notices; no zero filling or interpolation.
- All Phase 3 quality/coverage flags retained with sensor prefixes.

### Soil intelligence

- 80 SSURGO field-property summary rows, 992 depth-profile rows, 100
  map-unit/component rows, 46 field drainage rows, 7 farm drainage rows, 270
  SoilGrids depth rows, 90 SoilGrids 0–30 cm rows, 2 AWC availability rows,
  and 67 farm soil summary rows verified.
- SSURGO weighted method
  `ssurgo_area_component_thickness_weighted_topsoil_top_lt_30cm` recomputed
  with `map_unit_area_fraction * (comppct_r/100) * horizon_thickness_cm`
  normalized per field/property; unweighted method
  `ssurgo_unweighted_horizon_mean_top_lt_30cm` matches legacy summary.
- SoilGrids 0–30 cm weighted method
  `soilgrids_0_30cm_fixed_interval_thickness_weighted` uses weights 5/30,
  10/30, 15/30; unweighted depth mean also reported; depth-specific profile
  preserved.
- Sources, depths, units, and methods kept separate; all rows static
  (`soil_is_static = true`, `annual_soil_values_included = false`) with no year
  column.
- SoilGrids AWC explicitly unavailable (`awc_supported = false`) with no
  imputation.
- Map-unit fractions sum to 100% per field/farm; component shares cover
  tabulated components and can sum below 100%; both reported with
  `area_share_note`. Farm map-unit drainage shares sum to 100%; component
  shares sum to 86.12%.

### Benchmarking, insights, and notices

- 300 field benchmark rows (30 metrics × 10 fields) and 30 farm average rows
  recomputed from analytical source tables; ranks are 1=highest; missing
  values excluded from averages/ranks and listed in missing fields.
- Field-count and acreage-weighted averages reported separately with
  definitions, valid counts, and represented area.
- 22 insights (12 farm + 10 field) have unique IDs, supporting metric JSON,
  explicit limitations, and no forbidden recommendation/prediction/causal/
  risk/score language outside explicit negations.
- 119 missing-data notices: 76 NDVI coverage gaps, 35 excluded non-`ok` scene
  notices, 5 missing eligible observations, 1 CDL remainder, 1 SoilGrids AWC
  unavailable, and 1 static-soil notice.

### Preservation and reproducibility

- Phase 2 baseline manifest SHA-256 unchanged:
  `67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`.
- Full SHA-256 verification of 10,584 baseline files: 0 changed, 0 missing,
  0 metadata-only differences.
- New runtime files: 42 (10 Phase 3 integrated + 32 Phase 4 analytics), all
  under expected prefixes; unexpected new files: 0.
- Fresh temporary rebuild produced byte-identical SHA-256 for all 28 CSV
  tables plus `farm_summary.json` and `insights.json`.
- Assignment 3 `ia-r3` runtime dashboards and validation artifacts remain
  present.

### Output hashes

| Output | Rows | Bytes | SHA-256 |
| --- | ---: | ---: | --- |
| `field_overview.csv` | 10 | 3,884 | `7d64e0e469fa586358a83f6e715dfdf243bb685a9143667334820b6cb2e51030` |
| `field_crop_rotation_history.csv` | 10 | 1,828 | `0995ee024be13395cdcf8796b0ce57dc3b2f21d07cec0ac00ad05a2ac390ffb7` |
| `field_year_crop_rotation.csv` | 50 | 5,574 | `f86a822d3a7d0305bc2969a2924413e7b18726604f0be084dc6dd1a863d474b8` |
| `annual_crop_distribution.csv` | 10 | 1,183 | `c1c545b6c82d84d2189fd0e9a34a747991ae3aa2a0fbeb1f5256a16290525634` |
| `crop_composition_summary.csv` | 2 | 392 | `6156fad3247645d58b5ccad957f8d0fc08b90fc9707f9b02341065f7f4b31cd9` |
| `weather_field_year_metrics.csv` | 50 | 20,639 | `c8e1a0bbd43972d38b91634dd01f2f896be3dbd5bce135647c68e00ff6a77a76` |
| `weather_historical_comparisons.csv` | 350 | 113,416 | `4b8955468648da9c1e2f275a65276572ee1d2b2d39c2f391af44200ff5df5ec4` |
| `weather_event_days.csv` | 3,425 | 466,089 | `0f513252382a135ca62a349f143b4621996ee7f07372940cfd6912a0fb26f439` |
| `weather_farm_year_summary.csv` | 5 | 4,535 | `7686638d31fe35a63629cc201d79ff65e5fd5bf0df633427910171124f2ee11c` |
| `weather_farm_period_summary.csv` | 1 | 2,432 | `46928735aeaad05312317c7ee78a885278bd2ef4dbe8e9336efcbe78fce2d333` |
| `ndvi_field_year_sensor_summary.csv` | 100 | 46,732 | `198be8ceed8352082c049d0d5fcfc9b8bfd82af13ad53be80ca659af09378b9b` |
| `ndvi_consecutive_changes.csv` | 863 | 175,981 | `ddeedbc74db654cc6f164b5f3b33d1c2a50cc7e91116202a3a05adb292e501fa` |
| `ndvi_field_sensor_summary.csv` | 20 | 3,480 | `be71ee2df36ebe080da3aa51fc6373d83ddd6f34c05e8c3c92299d5b1a9f46e5` |
| `ndvi_farm_year_sensor_summary.csv` | 10 | 2,123 | `d0c31436dc89a5de6e004f6843d410e7a35663ba348a9a0ca5d350783bfe2de5` |
| `ndvi_historical_comparisons.csv` | 100 | 43,828 | `63dfed548659cc739b165eee5199b5258724006529570e5d5e81865d08635fa3` |
| `soil_ssurgo_field_property_summary.csv` | 80 | 42,175 | `6628748871ddbc0578d666c562ac7d2ca316f56bcf8d1016a35b53f00d5ac576` |
| `soil_ssurgo_depth_profile.csv` | 992 | 254,328 | `4809a3bb137401e3ca3caeb7fbf600665c6613e8e7e40613256ef93fc737b0c2` |
| `soil_ssurgo_map_unit_composition.csv` | 100 | 12,787 | `716c0b2fde21aa4ef09825cb6a5e2cc12baf4e5775a5dbbf4d493868c7b5c118` |
| `soil_ssurgo_drainage_summary.csv` | 46 | 16,739 | `b6f3c15e40fb9c370a104fbaea668303a2d5a99601880f3f1f36349e1e09b84f` |
| `soil_ssurgo_drainage_farm_summary.csv` | 7 | 2,737 | `04094b443ea9e143dc1a42df4a49a75129a45aa075cda960c61014e13ec3d060` |
| `soilgrids_depth_profile.csv` | 270 | 128,550 | `275bb62e467759d078e3f342f43b74f12187a65c9b80559760da318141898148` |
| `soilgrids_0_30cm_summary.csv` | 90 | 40,057 | `d38903312890b02eedc87a79915a0144d7236518dd1141e5443f10775ce73f85` |
| `soil_awc_availability.csv` | 2 | 643 | `9a9d909e1830670d7f109c3b15d3a610bc6f61e2ef8e1393afd45684417065e9` |
| `soil_farm_summary.csv` | 67 | 19,962 | `a5c4afc2e34c08afbd0246f52812162522721c9260ed4bdf383be1134bbf3236` |
| `field_benchmark_metrics.csv` | 300 | 172,301 | `6e613b629d207f284e557bdbded15a455a188a011a34181b8e68a5821a3d5ba4` |
| `farm_benchmark_averages.csv` | 30 | 14,479 | `5e1b2e45c1eafe8e173001d0891bedb71dd56ba30cd9e67604c3ac65e136f338` |
| `insights.csv` | 22 | 41,987 | `01cbc7bd235d89377b049972e0f67393c7d6e773c835dbce7d81640ae5be62c0` |
| `missing_data_notices.csv` | 119 | 49,799 | `9b80ecd944c68d4b8af04360f39a5724d82c0d43adc74084abcabc63bee3de18` |
| `farm_summary.json` | — | 135,890 | `7999768201b6be7411fae87c72955aaa1c7c537912bdb49412d1aa43e82bf401` |
| `insights.json` | — | 56,355 | `b9905db9ca787d78502f9e0f1601e2a08a33870c1a5370ba6ab1d5afe05821a1` |

## Unit tests and repository validation

- Unit tests: **36/36 passed** via
  `python -m unittest discover -s my-farm-advisor/row-crop-dashboard/tests -p 'test_*.py' -v`
  (13 Phase 3 tests + 23 Phase 4 tests).
- Repository validation: `./scripts/validate.sh` passed with **44 pass, 0
  warn, 0 fail**.

## Limitations and exclusions

- Static soil properties are separate from annual weather/crop/NDVI data; no
  soil value is assigned a year.
- SSURGO and SoilGrids are not merged; SoilGrids is 250 m and lacks AWC.
- SSURGO top-depth scope (<30 cm) and legacy unweighted summary are preserved
  alongside the weighted method.
- SSURGO component percentages can sum below 100%; map-unit vs component
  drainage shares are reported separately with notes.
- Landsat missing months/low-quality scenes and `ia-r8` missing eligible
  Landsat observations are explicit and not interpolated or zero-filled.
- Sentinel-2 and Landsat NDVI remain separate; no combined index.
- Weather is NASA POWER grid-cell data, not field-measured weather.
- CDL unclassified remainder is explicit and not reassigned.
- Automated insights are descriptive templates with limitations and
  missing-data notices; no yield estimates, management recommendations, causal
  claims, agronomic risk classifications, or composite soil-health scores.
- Phase 4 does not build the Streamlit interface, expand to Illinois/Nebraska,
  or commit/push/merge.
