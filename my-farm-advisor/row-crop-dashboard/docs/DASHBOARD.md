# Row Crop Intelligence Dashboard (Phase 5 + Phase 6 corrected Sentinel-2 mode)

Phase 5 is a read-only Streamlit application over the validated Phase 3
integrated datasets and Phase 4 analytical outputs for **Story East Farm**
(`ia-story-grower` / `story-east-farm`), Story County, Iowa, all **10 fields**
(`ia-r1`–`ia-r10`), **2021–2025**. Phase 6 adds an **opt-in corrected
Sentinel-2 mode** over separately versioned `derived/integrated-v2` and
`derived/analytics-v2` outputs; legacy mode remains the default and preserves
the original Phase 3/4 behavior. Both modes are descriptive only: no yield
estimates, fertilizer or management recommendations, causal claims, agronomic
risk classifications, or composite soil-health scores are produced.

## Launch and validation

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime

# Launch the legacy dashboard (Phase 3/4 preserved outputs; default)
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m streamlit run my-farm-advisor/row-crop-dashboard/app.py

# Launch the Phase 6 corrected-Sentinel-2 dashboard (versioned v2 outputs)
DASHBOARD_DATA_VERSION=phase6 \
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m streamlit run my-farm-advisor/row-crop-dashboard/app.py

# Validate legacy dashboard behavior, data invariants, and preservation
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --hash-all-baseline

# Validate Phase 6 corrected dashboard behavior, investigation, and preservation
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --config my-farm-advisor/row-crop-dashboard/config/story_east_phase6.json \
  --hash-all-baseline

# Unit and AppTest smoke tests
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m unittest discover -s my-farm-advisor/row-crop-dashboard/tests -p 'test_*.py' -v
```

Runtime inputs are read-only from:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/integrated/
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/analytics/
```

Phase 6 mode reads only:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/integrated-v2/
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/analytics-v2/
```

The dashboard does not write runtime files, repository files, caches, or
derived outputs. It preserves all 42 Phase 3/4 runtime files, all 42 Phase 6
corrected outputs, and the Phase 2 baseline unchanged. `data_version` may be
selected by argument or `DASHBOARD_DATA_VERSION` (`legacy` is default; aliases
`phase3`/`phase4`/`phase5` map to legacy, `phase6`/`phase-6`/`corrected`/`v2`
map to Phase 6). The data cache key includes the version so legacy and Phase 6
objects never mix.

## Phase 6 corrected-Sentinel-2 mode

- Recomputes Sentinel-2 NDVI from original manifest raw red/NIR/SCL rasters
  with the source-metadata-verified `BOA_ADD_OFFSET = -1000 DN` applied once to
  baseline `>= 04.00` scenes (52 scenes); 10 pre-`04.00` scenes are unchanged.
  Full provenance and before/after statistics are in
  [`NDVI_AUDIT.md`](NDVI_AUDIT.md), `reports/final-project/phase-6/`, and both
  v2 manifests; the metadata snapshot is `config/sentinel2_scene_metadata.json`.
- Corrected 5-year Sentinel-2 field-year mean peak NDVI is **0.875092** (from
  **0.673313**); 2021 remains **0.882534**, 2022+ is **0.873231** (from
  **0.621007**), and Landsat remains unchanged and separate at **0.901882**.
- `ia-r8` 2024 retains all 9 observations with eligible corrected peak
  **0.229933** on 2024-06-09, remaining far below the other 2024 fields
  (0.8506–0.9129); no observations are removed or interpolated and no
  explanation is forced. Its Landsat view remains explicitly `Missing`.
- Phase 6 requires `sentinel2_correction` provenance in the integrated
  manifest, surfaces a Phase 6 correction callout/caveat before the sensor
  view, and selects `PHASE6_NDVI_AUDIT` instead of the legacy
  `NDVI_SCALING_AUDIT`. Legacy validation expectations remain unchanged.

### Presentation and readability fixes

- Chart titles, legends, and value labels no longer overlap: increased
  top/right margins, padded bar/soil axes for outside labels, and data-driven
  single-year NDVI peak range with room for the peak annotation.
- Map field boundaries use dark high-contrast outlines (`#173d20` present,
  `#556155` missing), with matching legend/missing handling.
- Multi-year weather comparisons use distinct colors with a highlighted
  selected year; weather event subplot spacing is improved.
- Simpler titles/labels for SSURGO and SoilGrids charts, clearer table column
  headings via `friendly_table`/`pretty_column_name`, and validation
  timestamps truncated to **minute resolution UTC**
  (`YYYY-MM-DD HH:MM UTC`) instead of raw long ISO fractions.
- Phase 6 validation adds versioned paths/cache separation, correction
  provenance, corrected statistics, `ia-r8` investigation residuals, and
  presentation checks while preserving all legacy checks.

## Architecture

| File | Role |
| --- | --- |
| `app.py` | Streamlit UI: sidebar filters, hero, six tabs, map controls, audit callouts, tables, footer |
| `src/row_crop_dashboard/dashboard_data.py` | Read-only cached loaders, filter/scope helpers, map metric builder, NDVI audit metadata, coverage helpers |
| `src/row_crop_dashboard/dashboard_charts.py` | Plotly figure builders with consistent styling, units, missing-data handling, and actual observation dates |
| `src/row_crop_dashboard/dashboard_validation.py` | Phase 5 validation checks (runtime preservation, scope, metrics, map, NDVI audit, soil, coverage, AppTest smoke) |
| `scripts/validate_dashboard.py` | Validation CLI writing `reports/final-project/phase-5/validation_summary.json` |
| `tests/test_dashboard.py` | Helper, chart, runtime integration, read-only, static-invariant, and AppTest smoke tests |

The data-access layer validates required Phase 3/4 artifacts and filters, uses
natural field ordering (`ia-r1`, `ia-r2`, …, `ia-r10`), and raises
`InputValidationError` for unknown grower/farm/field/year or sensor values.

## Filters and scope

The sidebar provides functional, dynamic filters:

- **Grower** and **Farm** — scoped to `ia-story-grower` / `story-east-farm`
  from runtime metadata.
- **Field** — `All fields` (default) or a single field `ia-r1`–`ia-r10`.
- **Year** — `All years (2021-2025)` (default) or a single year 2021–2025.

Filters propagate to every tab. When a single field is selected, the map keeps
all 10 validated boundaries for spatial context and zooms/emphasizes the
selected field. Static soil properties are unaffected by the year filter and
are labeled as static.

## Dashboard sections

### Farm Overview

- Total acreage, field count, field-year count, selected-year crop summary,
  field size comparison, crop composition, annual crop distribution, and
  rotation/change summaries.
- Descriptive farm insights from `insights.csv`/`insights.json` with explicit
  limitations; no recommendations or predictions.

### Interactive Field Map

- Uses the validated `field_master.geojson` boundaries (10 fields, EPSG:4326).
- Map color layers (11): crop, field size, Sentinel-2 NDVI, Landsat NDVI,
  SSURGO pH, organic matter, AWC, clay, and SoilGrids 0–30 cm clay, pH, SOC.
- Crop maps use the selected year or the latest year (2025) when all years is
  selected. NDVI maps use observed peak NDVI for a selected year or 5-year mean
  observed peak NDVI for all years. Soil layers are static and note that they
  have no year dimension.
- Hover/click details show field, value, units, crop/area, period, and data
  source. A focus selector zooms to a field.
- Fields without data for the selected layer are drawn with a grey
  `Missing data` trace and an explicit warning (for example, `ia-r8` for
  Landsat NDVI). NDVI map layers carry the scaling-audit caveat.
- A collapsible data table shows the selected layer values, units, and missing
  fields.

### Weather & Climate

- Weather is **NASA POWER grid-cell data**, not field-measured weather; this is
  stated in the tab and on chart titles.
- Summary cards and historical comparisons use the approved Phase 4
  **April 1–September 30** growing-season field-year metrics, reporting both
  field-count and acreage-weighted means where applicable.
- Daily precipitation and temperature charts show the full calendar year(s)
  from the Phase 3 daily weather table; temperature uses `T2M` mean to match
  the Phase 4 `mean_temp_c` definition.
- Cumulative growing degree days (`GDD_daily = max(0, min((T2M_MAX + T2M_MIN)/2, 30) - 10)`),
  extreme event counts (heavy precipitation ≥25 mm, hot day ≥30°C, extreme heat
  ≥35°C, frost ≤0°C), and historical comparisons.

### NDVI & Vegetation

- A sensor view radio keeps **Sentinel-2** and **Landsat** strictly separate;
  no combined or interpolated index exists.
- Charts use eligible in-season observations only (`in_growing_season == true`
  and `quality_flag == "ok"`) on actual scene dates; low-valid/no-valid and
  out-of-season scenes are never interpolated or zero-filled.
- Seasonal NDVI lines, observed peak NDVI and peak dates, field/year
  comparisons, and a field-year heatmap that marks missing cells explicitly.
- An NDVI scaling-audit callout appears **before** the sensor view and before
  displaying Landsat: it documents that Landsat scaling/masking/seasonal
  filtering is verified, while preserved post-2022 Sentinel-2 magnitudes are
  biased low because `BOA_ADD_OFFSET` (`-1000` DN) was not applied in Phase 3.
- `ia-r8` has no eligible in-season Landsat observations in 2021–2025 and is
  reported as `Missing` rather than zero.
- The all-fields seasonal chart plots the peak of the mean curve; the metric
  card reports the mean of field-year peaks. Both are labeled.
- Full evidence: [`NDVI_AUDIT.md`](NDVI_AUDIT.md).

### Soil Intelligence

- Soil values are static only; the year filter does not alter them and no soil
  value is assigned a year.
- **SSURGO** and **SoilGrids 250 m** are kept separate by source, property,
  depth, unit, and aggregation method; sources are never merged or averaged
  across each other.
- SSURGO topsoil (<30 cm top depth) weighted means for 8 properties, depth
  profiles, map-unit/component composition, and drainage.
- SoilGrids 0–30 cm fixed-thickness-weighted summaries for 9 properties across
  `0-5cm`, `5-15cm`, `15-30cm`; **AWC is explicitly unavailable** for
  SoilGrids and is not imputed.
- Drainage chart: each unique SSURGO map unit is assigned once to its dominant
  component directly from the validated Phase 4 map-unit composition table,
  then acreage-weighted across selected fields. This read-only derivation keeps
  field and farm views consistent with the Phase 4 farm drainage summary
  (map-unit shares sum to 100%) without modifying approved outputs. Component
  area shares remain reported separately in Phase 4 tables.
- No composite soil-health score or agronomic risk classification.

### Coverage & Provenance

- Validation status (legacy Phase 4 10/10 checks or Phase 6 analytics 11/11
  checks with 0 failures), field/field-year counts, observation counts, sensor
  separation, static-soil flag, correction provenance in Phase 6 mode, and
  preservation status.
- Field-year coverage and explicit gaps: 38 field-years with explicit gaps, 19
  Landsat in-season coverage gaps, 0 Sentinel-2 in-season gaps.
- Missing-data notice details (119 notices; 32 in 2024; 24 for `ia-r8`) scoped
  to the selected field/year.
- Data-source provenance, documented limitations, NDVI scaling-audit details,
  and a footer restating scope and non-claims.

## Design and safeguards

- Clean agricultural analytics style: restrained green/gold palette, consistent
  typography, clear metric cards, readable Plotly charts, explicit units, and
  missing-data notices.
- Read-only by construction: dashboard modules contain no write calls; the app
  reads cached CSV/JSON/GeoJSON only.
- Validation checks all 42 Phase 3/4 runtime hashes against the Phase 5
  snapshot and manifests, verifies the Phase 2 baseline manifest hash
  `67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85` and
  10,584 baseline files, confirms 0 unexpected runtime files, and checks that
  no unsupported yield/recommendation/causal/risk/score language exists outside
  explicit negations.
- Streamlit `AppTest` smoke checks cover default rendering, all six tabs,
  filters, sensor switching, `ia-r8` 2024 Landsat missing handling, and the
  Landsat map warning.

## Limitations

- Weather is NASA POWER grid-cell data, not field-measured observations.
- Static soil properties are separate from annual observations; SSURGO and
  SoilGrids are never merged; SoilGrids lacks AWC.
- Legacy mode preserves Sentinel-2 post-2022 NDVI magnitudes as validated but
  known biased low; Phase 6 mode uses metadata-verified corrected versioned
  outputs. In both modes Landsat is unchanged and verified, and sensors are
  never combined.
- `ia-r8` 2024 Sentinel-2 remains unusually low after correction (eligible
  peak 0.229933); observations are retained without forcing an explanation,
  removal, or interpolation.
- `ia-r8` has no eligible in-season Landsat observations (all years); Landsat
  has documented missing months for 19 field-years.
- CDL has a small explicit unclassified remainder (0.10–2.11%).
- The dashboard is descriptive only: no yield estimates, fertilizer or
  management recommendations, causal claims, agronomic risk classifications,
  or composite soil-health scores.
