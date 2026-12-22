# Phase 3 Validation Report

**Result:** PASS — 16/16 checks, 0 failures
**Validated at (UTC):** 2026-12-21T20:31:18Z
**Runtime validation report:**
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/integrated/validation_report.json`
**Machine-readable summary:** [`validation_summary.json`](validation_summary.json)

## Checks

| # | Check ID | Description | Result |
| ---: | --- | --- | --- |
| 1 | `all_output_files_exist` | All 8 integrated tables and coverage/provenance manifest exist and are non-empty | PASS |
| 2 | `manifest_output_hashes_match_files` | Manifest records exact SHA-256 and byte size for every output table | PASS |
| 3 | `manifest_required_sections_and_units` | Manifest contains required provenance sections and explicit weather/soil units | PASS |
| 4 | `manifest_scope_matches_config` | Manifest scope records exact grower/farm/10 fields/50 field-years/2021–2025 | PASS |
| 5 | `field_master_geometry_acreage_identifiers` | 10 valid EPSG:4326 geometries match farm/per-field boundaries, areas, registry IDs, and weather coordinates | PASS |
| 6 | `field_year_master_exact_50_unique` | Exact 10 fields × 5 years = 50 unique field-years, no duplicates | PASS |
| 7 | `crop_classification_cdl_purity_resolution` | Authoritative CDL composition, ≥80% purity, all 10 legacy r1–r5 2024/2025 `Unknown` labels resolved | PASS |
| 8 | `ndvi_legacy_join_integrity` | Legacy NDVI joins read-only, 1:1 field-year join, composite TIFs exist, composite scene counts match sensors | PASS |
| 9 | `weather_metrics_units_calendar` | 18,260 rows, 50 complete calendar years, explicit missing outside-season GDD/events, exact approved formulas/units | PASS |
| 10 | `ndvi_dates_sensors_quality_flags` | Separate Sentinel/Landsat sensor identity, manifest dates/IDs, quality flags, delta/change/peak only from in-season `ok`, explicit missing metrics | PASS |
| 11 | `soil_properties_static_depth_units_coverage` | Static source/property/depth/unit consistency, SSURGO/SoilGrids kept separate, matches sources and map-unit fractions | PASS |
| 12 | `soil_ssurgo_summary_no_placeholders` | 10 field rows match existing summary; legacy `ph_constraint`/`erosion_risk` excluded | PASS |
| 13 | `static_soil_separate_from_annual_observations` | Soil not assigned years; annual tables mark soil static/not included | PASS |
| 14 | `join_integrity_and_explicit_missing_indicators` | Consistent keys/1:1 joins; missing months, low-quality scenes, crop remainder, soil gaps explicit and not zero-filled | PASS |
| 15 | `prior_assignments_preserved_and_baseline_unchanged` | Baseline manifest unchanged; all 10,584 baseline files preserved; no unexpected runtime files; Assignment 3 `ia-r3` artifacts present | PASS |
| 16 | `reproducible_deterministic_outputs` | Fresh temporary rebuild produces byte-identical integrated tables | PASS |

## Validation evidence details

### Scope, geometry, and keys

- Exact 10 fields (`ia-r1`–`ia-r10`) in Story County, Iowa (`IA`, `US`);
  `field_registry_id` values `IA_R1`–`IA_R10` match `field.json`.
- Exact 50 unique `(field_slug, year)` combinations; no duplicates in field
  master, field-year master, or coverage table.
- All 10 geometries valid Polygons, EPSG:4326, identical to both farm and
  per-field boundary geometries. Recomputed EPSG:5070 area matches stored
  geometry area; maximum difference from boundary area estimate 0.026 ha.
- Weather coordinates agree with field centroids within 0.000001°.

### Crop classification

- 50 field-years resolved from authoritative
  `story_east_cdl_2021_2025_full_composition.csv` (148 rows) and matching
  yearly `story_east_<year>_cdl.csv` tables.
- Crop counts: Corn 29, Soybeans 21.
- Dominant share minimum 88.70%, median 97.39%; all field-years ≥80% and
  majority; composition percentage sum range 97.89–99.90%; unclassified
  remainder explicit (0.10–2.11%); zero `Unknown` labels in integrated output.
- 10 legacy `Unknown` field-years (r1–r5, 2024–2025) resolved in the
  integrated field-year master; legacy NDVI join labels preserved read-only.

### Weather

- 18,260 daily rows; 50 field-years; 1,826 calendar days per field across
  2021–2025; 9,150 growing-season rows (183 days per field-year, April 1–30
  September 30).
- GDD daily recomputed with
  `max(0, min((T2M_MAX + T2M_MIN)/2, 30) - 10)` and cumulative sum matches
  within 1e-6 °C-day.
- Threshold flags match: heavy precipitation ≥25 mm/day, hot day ≥30°C,
  extreme heat ≥35°C, frost ≤0°C.
- Outside-season GDD and event fields are blank/NA (explicit missing, not
  zero). Units recorded in manifest: °C, mm/day, MJ/m²/day, %, m/s, °C-day.

### NDVI observations

- 863 rows: Sentinel-2 450 scenes; Landsat 413 scenes. Scene dates and IDs
  match sensor manifests for all 50 field-years; no duplicate keys.
- Quality flags:
  - Sentinel: `ok=401`, `low_valid_fraction=46`, `no_valid_pixels=3`
  - Landsat: `ok=325`, `low_valid_fraction=83`, `no_valid_pixels=5`
- 8 zero-valid-pixel scenes retain blank metrics and `valid_fraction=0`
  (never zero-filled). All low/zero-valid in-season scenes use
  `insufficient_valid_pixels` and are excluded from delta/peak.
- `ndvi_delta`, `change_type` (±0.05), and `is_peak` recomputed from
  consecutive in-season `ok` scenes only; exactly one peak per eligible
  sensor-field-year. Out-of-season scenes use `outside_season`.
- Composite scene counts equal Sentinel + Landsat scene counts for all 50
  field-years; legacy composite TIFs exist.

### Soil

- 1,838 static rows: 1,568 SSURGO (196 horizon rows × 8 properties) and 270
  SoilGrids (9 bands × 3 depths × 10 fields).
- SSURGO: top depth <30 cm, valid depth intervals, horizon bottoms up to
  140 cm; 8 properties/units match approved definitions; values match source
  horizon rows; map-unit fractions from field soil GeoJSON match and sum to 1
  per field.
- SoilGrids: 9 bands with verified units/scale factors, depths `0-5cm`,
  `5-15cm`, `15-30cm`, means/depths match stats table, positive pixel counts.
- No cross-source merging/averaging; sources keep distinct aggregation level
  and depth basis. SoilGrids has no AWC band; no imputation.
- SSURGO summary: 10 rows, values match existing summary, legacy
  `ph_constraint`/`erosion_risk` excluded; `summary_method` documented.
- No year column in soil table; annual tables mark soil static and exclude
  annual soil values.

### Preservation and reproducibility

- Baseline manifest:
  `baselines/phase2_post_extension/runtime_sha256.csv`, SHA-256
  `67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`
  (unchanged).
- Full SHA-256 verification of 10,584 baseline files: 0 changed, 0 missing,
  0 metadata-only differences.
- New runtime files: 10, all under
  `growers/ia-story-grower/farms/story-east-farm/derived/integrated/`;
  unexpected new files: 0.
- Assignment 3 `ia-r3` runtime dashboards and validation JSON for 2021–2025
  remain present.
- Fresh temporary rebuild produced byte-identical SHA-256 for all 8 tables
  (see hashes below).

### Output hashes

| Output | Rows | Bytes | SHA-256 |
| --- | ---: | ---: | --- |
| `field_master.geojson` | 10 | 47,285 | `5578dc5d0122fbb9af09ac7390955a3597416bbe1c484d4eb541587ff20626a5` |
| `field_master.csv` | 10 | 7,518 | `851e15e8d2e4425b634457cd98a559bab42b08b22b76a839d7445f25894f0b0a` |
| `field_year_master.csv` | 50 | 52,004 | `f8cd95ca0fd6f81b849184ce86f27162d908fcb0da10f549b54c9c733728b35c` |
| `daily_weather.csv` | 18,260 | 4,077,938 | `9fb9cc7527bd39efc308a8aea2c2d3a9ba6b20f203ac095a47b62fe19af14acb` |
| `ndvi_observations.csv` | 863 | 388,297 | `31668264c26ce7f8a600dd76d1cf735ce429545a0dba37c9322c571dc250eaa2` |
| `soil_properties.csv` | 1,838 | 1,000,211 | `6f71d67365d7d34e087247bc17ed7ea8baf478120e3e2bfe6d9accd602a50000` |
| `soil_ssurgo_summary.csv` | 10 | 2,122 | `c1e4c9c6f6fd3c78742092a15c931c9ebe3b3b45405d02b008974bd33f6aa054` |
| `data_coverage_by_field_year.csv` | 50 | 16,775 | `506c5fdbb0b273ead4dabd2f3d3c8adfeb5412e0b919bb8fc272ed59ce3fdec9` |

## Unit tests and repository validation

- Unit tests: 13/13 passed via
  `python -m unittest discover -s my-farm-advisor/row-crop-dashboard/tests -p 'test_*.py' -v`.
- Repository validation: `./scripts/validate.sh` passed with 44 PASS, 0 WARN,
  0 FAIL.

## Limitations and exclusions

- Static soil properties are separate from annual weather/crop/NDVI data; no
  soil value is assigned a year.
- SSURGO and SoilGrids are not merged; SoilGrids is 250 m and lacks AWC.
- SSURGO top-depth scope (<30 cm) and legacy unweighted summary retained.
- Landsat missing months/low-quality scenes are explicit and not interpolated.
- Weather is NASA POWER grid-cell data, not field-measured weather.
- CDL unclassified remainder is explicit and not reassigned.
- No yield estimates, management claims, causal claims, or composite
  soil-health scores are included.
- Phase 3 does not build the Streamlit interface, expand to Illinois/Nebraska,
  or commit/push/merge.
