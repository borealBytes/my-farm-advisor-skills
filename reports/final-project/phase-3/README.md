# Final Project — Phase 3: Integrated Agricultural Data Model

## Scope and status

- **Branch:** `final-project-dashboard` (Phase 3 changes uncommitted and
  unpushed, awaiting approval)
- **Grower / farm:** `ia-story-grower` / `story-east-farm` (Story County,
  Iowa; display label `Story East Farm`)
- **Coverage:** exact **10 fields** (`ia-r1`–`ia-r10`), **5 years**
  (2021–2025), exact **50 unique field-years**
- **Status:** Phase 2 readiness **PASS (10/10 checks)**; Phase 3 build and
  validation **PASS (16/16 checks, 0 failures)**; repository validation PASS
- **Not in this phase:** Streamlit interface, Illinois/Nebraska expansion,
  yield estimates, management/causal claims, composite soil-health scores, or
  Git commit/push/merge

## Phase 2 readiness verification

The readiness audit passed all 10 checks and recorded 9 explicit remaining
coverage gaps. See
[`phase2_readiness_audit.json`](phase2_readiness_audit.json).

Verified:

1. Exact 10 fields and 50 field-years discovered.
2. Boundary, weather, SSURGO map, SoilGrids rasters, satellite manifests, NDVI
   joins, and composite TIFs present for all 10 fields.
3. 50 complete calendar-year daily weather records (18,260 rows).
4. Authoritative CDL composition covers 50 field-years with resolved dominant
   crops (29 Corn, 21 Soybeans; minimum dominant share 88.70%).
5. Legacy r1–r5 NDVI joins remain read-only; 10 historical 2024/2025 `Unknown`
   labels are resolvable from authoritative CDL.
6. SSURGO horizons (196 rows), SSURGO summary (10 rows), and SoilGrids 27
   band-depth stats per field (270 Story East rows) available for all fields.
7. Sentinel (450 scenes) and Landsat (413 scenes) manifests cover all 50
   field-years and every referenced NDVI GeoTIFF exists.
8. Phase 2 baseline records exactly 20 documented changes, zero unexpected
   changes, zero missing files, and changed files match post-extension hashes.
9. Streamlit `AppTest` and Plotly figure construction smoke test passed in the
   runtime environment.
10. Remaining coverage gaps are explicitly documented.

Documented remaining gaps: Landsat missing months (19 field-years; 2021 and
2024 affected), legacy r1–r5 NDVI crop labels for 2024/2025, SoilGrids missing
AWC band, SoilGrids coarse 250 m resolution, SSURGO top-depth scope and legacy
unweighted summary, NASA POWER grid-cell weather, absence of yield/management/
causal data, Assignment 3 rendered dashboards limited to `ia-r3`, and CDL
unclassified remainder (0.10–2.11%).

## Integrated outputs

Runtime location (outside Git):

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/integrated/
```

| File | Rows | Primary key | SHA-256 |
| --- | ---: | --- | --- |
| `field_master.geojson` | 10 | `field_slug` | `5578dc5d0122fbb9af09ac7390955a3597416bbe1c484d4eb541587ff20626a5` |
| `field_master.csv` | 10 | `field_slug` | `851e15e8d2e4425b634457cd98a559bab42b08b22b76a839d7445f25894f0b0a` |
| `field_year_master.csv` | 50 | `field_slug + year` | `f8cd95ca0fd6f81b849184ce86f27162d908fcb0da10f549b54c9c733728b35c` |
| `daily_weather.csv` | 18,260 | `field_slug + date` | `9fb9cc7527bd39efc308a8aea2c2d3a9ba6b20f203ac095a47b62fe19af14acb` |
| `ndvi_observations.csv` | 863 | `field_slug + sensor + scene_date + scene_id` | `31668264c26ce7f8a600dd76d1cf735ce429545a0dba37c9322c571dc250eaa2` |
| `soil_properties.csv` | 1,838 | `soil_record_id` | `6f71d67365d7d34e087247bc17ed7ea8baf478120e3e2bfe6d9accd602a50000` |
| `soil_ssurgo_summary.csv` | 10 | `field_slug` | `c1e4c9c6f6fd3c78742092a15c931c9ebe3b3b45405d02b008974bd33f6aa054` |
| `data_coverage_by_field_year.csv` | 50 | `field_slug + year` | `506c5fdbb0b273ead4dabd2f3d3c8adfeb5412e0b919bb8fc272ed59ce3fdec9` |
| `data_coverage_manifest.json` | — | — | provenance/coverage manifest |
| `validation_report.json` | — | — | validation evidence |

### Integrated dataset summary

- **Fields:** 10 Story County, Iowa fields; EPSG:4326 geometries match farm and
  per-field boundaries; total area 1,286.30 ha; area difference from boundary
  estimates ≤0.027 ha; centroids and weather grid coordinates agree within
  0.000001°.
- **Field-year master:** 50 unique rows, 107 columns. Crop: 29 Corn, 21
  Soybeans; dominant share 88.70–100% (median 97.39%); composition sum
  97.89–99.90%; no `Unknown` labels. All 10 legacy r1–r5 2024/2025 `Unknown`
  labels resolved without rewriting legacy NDVI outputs.
- **Weather:** 18,260 calendar-day rows (50 complete years); 9,150 growing
  season rows (183 days per field-year). GDD formula
  `max(0, min((T2M_MAX + T2M_MIN)/2, 30) - 10)` and all event thresholds
  verified. Outside-season GDD/events are explicit missing values.
- **NDVI observations:** 450 Sentinel-2 + 413 Landsat scenes. Quality flags:
  Sentinel `ok=401`, `low_valid_fraction=46`, `no_valid_pixels=3`; Landsat
  `ok=325`, `low_valid_fraction=83`, `no_valid_pixels=5`. All 5 zero-valid
  Landsat scenes retain blank metrics. Composite scene counts match
  Sentinel + Landsat counts for all 50 field-years.
- **Soil:** 1,838 static property rows: 1,568 SSURGO horizon-property rows
  (196 horizons × 8 properties, top depth <30 cm, bottoms to 140 cm) and 270
  SoilGrids zonal rows (9 bands × 3 depths × 10 fields). SSURGO map-unit
  fractions sum to 1 per field. SSURGO summary has 10 rows and excludes legacy
  placeholder columns `ph_constraint`/`erosion_risk`.
- **Explicit gaps:** 38 of 50 field-years carry explicit gap notes (Landsat
  low-quality scenes and/or missing in-season months: 19 field-years have
  missing Landsat months; 2021 has 10, 2024 has 9). Missing is never treated as
  zero.

## Validation results

Validation passed **16/16 checks**:

| Check | Result |
| --- | --- |
| All 8 integrated tables and manifest exist and are non-empty | PASS |
| Manifest output SHA-256/byte hashes match files | PASS |
| Manifest required sections and explicit weather/soil units | PASS |
| Manifest scope matches configured 10 fields/50 field-years/2021–2025 | PASS |
| Field master geometry, acreage, identifiers, weather coordinates | PASS |
| Exact 50 unique field-years, no duplicates | PASS |
| Crop classification, CDL purity, legacy `Unknown` resolution | PASS |
| Legacy NDVI join integrity and existing composite TIFs | PASS |
| Weather metrics, units, calendar, GDD/event formulas, missing outside season | PASS |
| NDVI dates, sensors, quality flags, delta/change/peak, missing metrics | PASS |
| Soil source/property/depth/unit/coverage consistency, static separation | PASS |
| SSURGO summary matches source and excludes legacy placeholders | PASS |
| Static soil separate from annual observations | PASS |
| Join integrity and explicit missing indicators | PASS |
| Prior assignments preserved, baseline manifest unchanged | PASS |
| Byte-identical reproducibility on fresh rebuild | PASS |

Preservation and reproducibility:

- Phase 2 post-extension baseline manifest SHA-256 unchanged:
  `67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`.
- Full SHA-256 recomputation of all **10,584** baseline runtime files:
  **0 changed, 0 missing**, 0 metadata-only differences.
- **10 new runtime files** under the single expected prefix
  `growers/ia-story-grower/farms/story-east-farm/derived/integrated/`
  (8 tables + manifest + validation report); **0 unexpected new files**.
- Fresh temporary rebuild produced byte-identical SHA-256 for all 8 integrated
  tables.
- Assignment 3 `ia-r3` runtime dashboard artifacts (2021–2025) remain present.
- Phase 2 baseline summary still records the 20 documented baseline changes.

Unit tests: **13/13 passed** (`test_row_crop_dashboard.py`) covering
config/discovery, path-escape rejection, crop composition/dominant selection,
`Unknown` and yearly-table rejection, legacy `Unknown` resolution without
duplicate field-years, explicit gap flags, GDD/NDVI definitions, preservation
comparison, and deterministic serialization.

Repository validation: `./scripts/validate.sh` passed (see final summary).

## Documentation and code locations

- Workflow docs: `my-farm-advisor/row-crop-dashboard/README.md`,
  `GUIDE.md`, `AGENTS.md`
- Data dictionary:
  `my-farm-advisor/row-crop-dashboard/docs/DATA_DICTIONARY.md`
- Schema documentation:
  `my-farm-advisor/row-crop-dashboard/docs/SCHEMAS.md`
- Configuration:
  `my-farm-advisor/row-crop-dashboard/config/story_east_phase3.json`
- Package:
  `my-farm-advisor/row-crop-dashboard/src/row_crop_dashboard/`
  (`config.py`, `dependencies.py`, `loaders.py`, `satellite.py`,
  `integrate.py`, `validation.py`, `readiness.py`, `preservation.py`,
  `provenance.py`)
- CLI scripts:
  `my-farm-advisor/row-crop-dashboard/scripts/audit_phase2_readiness.py`,
  `build_integrated_data.py`, `validate_integrated_data.py`
- Unit tests:
  `my-farm-advisor/row-crop-dashboard/tests/test_row_crop_dashboard.py`
- Validation summary:
  [`validation_summary.json`](validation_summary.json)
- Detailed validation report:
  [`validation_report.md`](validation_report.md)

## Key limitations

- Static soil properties are not year-specific and are kept separate from
  annual observations.
- SSURGO and SoilGrids remain separate by source/property/depth/unit and
  aggregation level; SoilGrids is 250 m and has no AWC band; no value is
  imputed.
- SSURGO horizons are scoped to top depth <30 cm; legacy summary is unweighted.
- Landsat has documented missing months and low/zero valid pixel scenes; all
  are explicit and not interpolated or zero-filled.
- Weather is NASA POWER grid-cell data, not field-measured weather.
- CDL composition has a small explicit unclassified remainder (0.10–2.11%).
- No yield estimates, management claims, causal claims, or composite
  soil-health scores are produced.
- Assignment 3 rendered field-season dashboards exist only for `ia-r3`.

## Next step

Stop after Phase 3 and await approval before Phase 4 (Streamlit dashboard
interface) or any scope expansion. All Phase 3 work remains uncommitted and
unpushed on `final-project-dashboard`.
