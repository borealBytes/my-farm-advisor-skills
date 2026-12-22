# Row Crop Intelligence Data Dashboard — Supplementary Documentation

Supplementary project documentation for the **ELVTR Final Project: Row Crop
Intelligence Data Dashboard** in the My Farm Advisor repository.

- **Project:** Row Crop Intelligence Data Dashboard (Phase 5, Iowa Demo Farm)
- **Repository:** `my-farm-advisor/data-pipeline/apps/row-crop-intelligence/`
- **Branch:** `final-project`
- **Dashboard entrypoint:** [`app.py`](app.py)
- **Reusable skill workflow:** [`GUIDE.md`](GUIDE.md)
- **Local agent rules:** [`AGENTS.md`](AGENTS.md)

## 1. Project Overview

The Row Crop Intelligence Data Dashboard is a read-only Streamlit application
that brings field-level farm overview, field map, season story, modeled weather,
soil screening, crop-rotation history, and dataset quality into one
grower-level workspace. It uses seven lazily rendered views controlled by a
shared sidebar selection so that only the active view is computed and drawn.

The dashboard reuses the cached, read-only runtime loaders and the validated
analytics from the existing My Farm Advisor data pipeline. It does not
regenerate source data, modify runtime datasets, or duplicate calculations.

### Audience

- Course instructors and project reviewers evaluating the capstone dashboard.
- Agricultural analysts, agronomists, and farm advisors reviewing the Iowa Demo
  Farm demonstration data.
- Maintainers of the My Farm Advisor `row-crop-intelligence` skill.

### Purpose

- Demonstrate a reproducible, grower-level row-crop dashboard built from real
  public geospatial, weather, soil, and crop-classification sources.
- Make dataset coverage, provenance, limitations, and missing-data behavior
  visible alongside the charts.
- Package the dashboard as a reusable My Farm Advisor skill with documented
  launch, validation, and read-only behavior.

### Iowa Demo Farm Scope

| Item | Configured value |
|---|---|
| Grower / farm | `ia-grower` / `iowa-demo-farm` (Iowa Demo Farm) |
| Location | Kossuth County, Iowa, USA |
| Fields | 10 fields: `ia-r1` through `ia-r10` |
| Total boundary acreage | 6,409.2 acres |
| 2025 boundary crop mix | Corn: 1,959.0 ac (3 fields); Soybeans: 4,450.2 ac (7 fields) |
| Default selection | Overview view, field `ia-r3`, year 2023 |
| Growing seasons | 2021–2025 (April 1–October 31, 214 days) |
| CDL composition window | 2019–2023 |
| Rich soil / terrain / NDVI composite coverage | `ia-r1`, `ia-r2`, `ia-r3` (2,266.2 ac; 35.4% of farm acreage) |
| Acquisition-level NDVI observations | `ia-r3` only |

The application is currently configured and tested for **one Iowa grower and
farm**. Multi-grower selection is not implemented or tested.

## 2. Data Sources, Provenance, Coverage, and Limitations

| Dataset | Provenance and access | Time and field coverage | Key limitations |
|---|---|---|---|
| Field boundaries and 2025 crop labels | USDA NASS Crop Sequence Boundaries (CSB) via FIBOA (`us-usda-cropland`); CC-BY-4.0 (FIBOA) / USDA public. Runtime evidence: `boundary/field_boundaries.geojson`, `manifests/csb_fields_provenance.json`. | 10 field polygons in Kossuth County, Iowa; 2025 crop labels for all 10 fields; manifest accessed `2026-11-19`. | Demonstration field extraction from the larger CSB dataset (largest fields ≥ 40 ha selected from a Kossuth County bounding box); boundaries are not a survey or ownership record. |
| NRCS / SSURGO soil | USDA NRCS Soil Survey Geographic Database (SSURGO) queried through USDA Soil Data Access (`sdmdataaccess.sc.egov.usda.gov`); field metadata source `usda-sda`. Runtime evidence: `fields/ia-r1–ia-r3/soil/metadata.json`, `ssurgo_summary.csv`, `iowa_ssurgo_summary.csv`. | Field-level soil types and summary properties for `ia-r1`, `ia-r2`, `ia-r3` only; no soil summary for `ia-r4`–`ia-r10`. | SSURGO map-unit/component summaries, not on-field laboratory sampling; categorical erosion risk is screening metadata only; missing fields are never zero-filled or assigned a farm average; metadata-only or empty geometry stubs do not count as available soil. |
| NASA POWER weather | NASA POWER / MERRA-2 modeled gridded daily weather (`power.larc.nasa.gov`), 0.5° × 0.625° grid; metadata source `nasa-power`. Runtime evidence: `fields/*/weather/metadata.json`, `daily_weather.csv`, `iowa_weather_2021_2025.csv`. | 2021–2025 daily weather for all 10 fields; 214 April–October days per season. The 10 field centroids resolve to three distinct modeled weather series, so several fields share identical values. | Modeled gridded data, not on-farm station observations; regional modeled context only; fields sharing a grid cell are not independent weather samples; no causal attribution. |
| USDA CDL crop composition | USDA NASS Cropland Data Layer (CDL), 30 m annual primary class, sourced from the NASS Geospatial Data cache (`nassgeodata.gmu.edu`). Runtime evidence: `iowa_2019_cdl.csv`–`iowa_2023_cdl.csv`, `iowa_crop_rotation.csv`, Assignment #3 crop history. | 2019–2023 CDL composition and rotation summaries for all 10 fields. 2024–2025 CDL composition is not covered: 2024 has a label-only record for `ia-r3` (Assignment #3 crop history), and 2025 has boundary crop labels for all 10 fields. | Annual 30 m primary-class map; double crops and cover crops are not resolved; label-only 2024–2025 observations are kept separate from CDL composition; no yield, management, planting-date, or economic data. |
| Sentinel-2 NDVI | Copernicus Sentinel-2 Level-2A (ESA), modified Copernicus Sentinel data; NDVI computed from red/NIR/SCL bands. Runtime evidence: `fields/ia-r1–ia-r3/satellite/sentinel/manifest.json`, `derived/summaries/ndvi_yearly_summary.json`, Assignment #3 observation tables. | Field-masked yearly NDVI composites for `ia-r1`–`ia-r3`, 2021–2025. Manifest coverage is full for `ia-r3` (9 scenes/year) and partial for `ia-r1` and `ia-r2` (missing spring months, with some summer gaps). Acquisition-level observations exist only for `ia-r3`: 9 acquisition records per year, 7 `used_in_panel` observations per year (1 QC-excluded record in 2025). | Sparse seasonal sampling with no daily interpolation; `ia-r3` 2021 has a 55-day gap (Apr 1–May 26) and 2023 has a 47-day gap (May 4–Jun 20); largest gaps by year are 55, 45, 47, 33, and 43 days for 2021–2025; composites with missing months are not acquisition-level series; 2024–2025 composite crop names are recorded as `Unknown`. |
| USGS terrain | USGS TNM 3DEP 1 m Digital Elevation Model, public domain; source acquisition `2022-12-18`, publication `2022-12-09`. Runtime evidence: `fields/ia-r1–ia-r3/terrain/dem/dem_clipped.tif`, `manifests/dem_terrain_manifest.json`. | 1 m DEM-derived terrain summaries (elevation, slope, ponding/erosion proxies) for `ia-r1`–`ia-r3` only. | Marked `Partial` in Data Quality because all three fields record `conditioning_backend_unavailable` (unconditioned DEM values) and `advisory_hydrology_proxy`. Slope, ponding, and erosion proxies are screening aids only, not engineered drainage design or measured erosion; no terrain summary for `ia-r4`–`ia-r10`. |

### Cross-cutting Boundaries and Gaps

- **No yield, economic, or causal claims:** the datasets describe boundaries,
  weather, crop labels, NDVI, soil properties, and terrain proxies. They do not
  support yield, profitability, management-effect, or causal claims.
- **Coverage is not accuracy:** Data Quality counts what is present and usable,
  not measurement accuracy or agronomic quality.
- **Read-only runtime:** all datasets are read from
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/`; the app never writes runtime
  data or regenerates source datasets.
- **Single-grower limitation:** only the configured `ia-grower` /
  `iowa-demo-farm` farm is loaded and tested.

## 3. Seven Dashboard Views and Shared Selections

The sidebar contains **Farm**, **Field**, and **Growing-season year**
selectors. All selections are stored in one shared session-state object, and
every view reads from it. Farm and year control the active scope; the Field
selector highlights or drills into one field and does **not** change the
dashboard from grower-level scope to single-field scope. Only the active view
renders at a time. Missing field data is labeled `Not available` and is never
replaced with zero or a farm average.

| View | Purpose | Main content |
|---|---|---|
| **Overview** | Farm-level snapshot plus selected-field context | KPI cards for total acreage, field count, 2025 Corn/Soybean acreage, soil coverage, selected-field acreage, growing-season GDD and precipitation; two exploratory charts; selected-field environmental summary. |
| **Field Map** | Spatial view of all 10 fields | Interactive pydeck map of real field boundaries colored by 2025 crop, with labels, hover details, and selected-field highlight; field detail/status panel. Default keyless CARTO Voyager basemap, optional Mapbox satellite if `MAPBOX_API_KEY` is set. |
| **Season Story** | Field-season weather and NDVI timing | Synchronized four-panel Plotly view for `ia-r3` with discrete Sentinel-2 NDVI observations (p05–p95 field range, no interpolation), daily precipitation, daily Tmin/Tmax, and cumulative GDD; gap warnings and fixed-rule event annotations. `ia-r1`/`ia-r2` show composite metadata and weather only; `ia-r4`–`ia-r10` show weather and an explicit NDVI-unavailable notice. |
| **Weather** | Modeled season weather comparisons | Monthly precipitation versus the 2021–2025 field mean/min–max, field × year precipitation and GDD heatmaps across all 10 fields, cumulative GDD aligned by season day, daily temperature chart with frost/heat/hot thresholds, and descriptive interpretations. |
| **Soil & Sustainability** | Soil screening for covered fields | SSURGO summary table, exploratory **Soil Resilience Indicator**, component scores, OM-versus-AWS bubble chart sized by acreage, and comparison text for `ia-r1`–`ia-r3`; explicit unavailable state for `ia-r4`–`ia-r10`. |
| **Rotation & Crops** | Crop history and rotation patterns | Field × year rotation heatmap for 2019–2025, selected-field history and purity metrics, selected-field versus area-weighted farm crop distribution, and a clearly labeled heuristic next-crop scenario only. |
| **Data Quality** | Coverage, provenance, and screening guidance | 10 × 8 field-by-dataset coverage matrix with `Available`/`Partial`/`Unavailable` badges, per-dataset counts, verified evidence notes, provenance, known limitations, `ia-r3` NDVI acquisition/gap table, and executive screening considerations. |

### Required Visual Elements

- **Two exploratory charts:** the **2025 crop-acreage distribution donut** and
  the **sorted 10-field acreage comparison** on the **Overview** view. Both show
  units and legends, and the selected field is highlighted in the acreage chart.
- **Map:** the interactive **Field Map** view showing all 10 actual boundary
  polygons, 2025 crop colors, field labels, hover details, and the selected-field
  highlight.
- **Weather chart:** the **Weather** view's monthly precipitation chart comparing
  the selected field-year with the 2021–2025 field mean and min–max range, with
  companion precipitation/GDD heatmaps, cumulative GDD, and daily temperature
  charts.
- **Soil Resilience Indicator:** the 0–100 weighted screening indicator in the
  **Soil & Sustainability** view, supported by the component score table and
  OM-versus-AWS bubble chart.

## 4. Consolidated Key Agricultural Findings

Figures below were cross-checked against the current runtime tables and
dashboard calculations. **Observations** are direct descriptions of the data;
**interpretations** are cautious, non-causal readings with limitations stated.

| Topic | Verified observation | Interpretation and caution |
|---|---|---|
| Farm size and 2025 crop mix | 10 fields totaling 6,409.2 ac. 2025 boundary labels show Corn on 3 fields (1,959.0 ac; 30.6%) and Soybeans on 7 fields (4,450.2 ac; 69.4%). | The 2025 farm is soybean-majority by both field count and acreage. This is one annual boundary crop mix, not a trend or yield statement. |
| Crop rotation history | All 10 fields have 2019–2023 CDL primary-crop sequences with 2 crop categories. Nine of 10 fields alternate Corn and Soybeans; `ia-r4` has a Corn→Corn transition (2020–2021) in its sequence. Mean 2019–2023 CDL primary-crop purity is high across fields; `ia-r3` is 98.6% (98.4% in 2023). | The dominant pattern is a simple corn–soybean rotation; `ia-r4` is the visible exception in this 5-year window. The heuristic next-crop labels are scenarios only, not forecasts or 2024 CDL composition. |
| Modeled weather — default `ia-r3`, 2023 | April–October 2023: 19.70 in precipitation (5-year `ia-r3` mean 23.80 in; range 17.93–29.88 in), 3,413 °F-days GDD (5-year mean 3,282), 54 heat days ≥ 86°F, 12 hot days ≥ 95°F, heaviest day 1.50 in on Oct 12, hottest day 104.3°F on Aug 23, and a 15-day dry spell Aug 26–Sep 9. | 2023 was warmer and moderately drier than the field's 5-year modeled average, with a late-season hot/dry period. These are modeled regional values from NASA POWER, not on-farm gauge readings; timing does not establish cause and effect. |
| NDVI season story — `ia-r3`, 2023 | 7 used Sentinel-2 observations from Apr 6 (NDVI 0.103) to Oct 21 (0.097), peaking at 0.642 on Aug 22 (p05–p95 0.568–0.677). Largest within-season gap: 47 days (May 4–Jun 20). | The observed points trace a summer green-up and late-season decline consistent with the soybean crop label, but seven observations cannot resolve daily canopy change. Sparse sampling and co-occurrence with modeled weather do not establish causal relationships. |
| Soil comparisons — `ia-r1`–`ia-r3` | All three covered fields report dominant soil Webster, Poorly drained, and Moderate erosion screening. OM ranges 5.9%–9.4%; AWS ranges 5.51–11.65 in; pH 6.87–6.99; CEC 24.5–32.8. Resilience scores: `ia-r1` 70.8, `ia-r2` 70.3, `ia-r3` 72.5. | OM and AWS trade off across the three fields (highest OM `ia-r2`; highest AWS `ia-r3`), while categorical drainage and erosion-screening scores are identical. The 2.3-point score spread is small and should not be read as validated soil-health ranking; the indicator is exploratory only. |
| Coverage boundary | Core layers (boundaries, weather, CDL composition, rotation) are available for 10/10 fields. Soil is available for 3/10, terrain is partial for 3/10, NDVI composites are available for 1/10 and partial for 2/10, and discrete NDVI observations are partial for 1/10 (`ia-r3`) and unavailable for 9/10. | Farm-wide overview, weather, rotation, and data-quality views are supported across all fields, but soil, terrain, and NDVI conclusions apply only to `ia-r1`–`ia-r3` (and acquisition-level NDVI to `ia-r3`). `ia-r4`–`ia-r10` are coverage gaps, not zeros. |

## 5. Soil Resilience Indicator

The Soil Resilience Indicator is a transparent, fixed-weight exploratory
screening score on a 0–100 scale, calculated only from the existing
field-level SSURGO summary table. It is **not** a validated soil-health index,
sustainability certification, or yield prediction.

### Components and Weights

| Component | Weight | Normalization / scoring |
|---|---:|---|
| Organic matter (OM) | 30% | Linear: `OM% / 10.0 × 100`, clipped to 0–100. |
| Available water storage (AWS) | 25% | Linear: `AWS inches / 12.0 × 100`, clipped to 0–100. |
| pH proximity | 15% | 100 inside pH 6.0–7.0; outside that range, subtract 50 points per pH unit and clip to 0–100. |
| Erosion screening | 20% | Category mapping: low = 100, moderate = 60, high = 20. |
| Drainage class | 10% | Category mapping: well drained = 100, moderately well drained = 85, somewhat excessively drained = 70, somewhat poorly drained = 60, excessively drained = 50, poorly drained = 35, very poorly drained = 15. |

### Scoring and Incomplete-Data Behavior

- A field receives a full score only when all five components are present and
  mappable. The score is the weighted sum
  `Σ(weight × component_score)`, rounded to two decimals internally and shown
  to one decimal.
- If a SSURGO summary exists but any required component is missing or
  unmappable, the field is labeled **Incomplete**, no full score is fabricated,
  and the available component scores, raw values, and available weight share
  remain visible.
- Fields with no field-level SSURGO summary are labeled **Unavailable** and
  receive no score. Missing values are never imputed or replaced with farm
  averages.
- In the current runtime, `ia-r1`, `ia-r2`, and `ia-r3` are complete
  (100% of weight available), with scores 70.76, 70.26, and 72.52
  respectively. All three share pH score 100, erosion-screening score 60, and
  drainage score 35; differences come from OM and AWS.

### Screening Limitations

- Fixed weights and reference ranges are transparent analytic choices, not
  validated pedological standards.
- SSURGO summaries carry map-unit and component uncertainty; they are not
  field measurements.
- Erosion risk is a categorical screening label; terrain proxies are not
  measured erosion.
- Only three fields have soil summaries, and the dataset is a single snapshot
  with no temporal soil-change information.
- Small score differences (a few points) should not be interpreted as
  validated differences in soil health or used for management prescriptions.

## 6. Known Limitations and Cautions

- **NDVI sparsity:** only `ia-r3` has acquisition-level observations (about
  seven used observations per season). There is no daily interpolation, and
  the 2021 season has a 55-day early-season gap (Apr 1–May 26). The largest
  annual gaps are 55, 45, 47, 33, and 43 days for 2021–2025. Other covered
  fields have yearly composites at most, and `ia-r1`/`ia-r2` composite
  manifests are partial.
- **Modeled weather:** NASA POWER is modeled gridded meteorology on a
  0.5° × 0.625° grid, not on-farm station data. The 10 field centroids resolve
  to three distinct modeled weather series in this runtime, so multiple fields
  share identical weather values and should not be treated as independent
  weather samples.
- **Missing years and labels:** CDL composition covers 2019–2023 only.
  2024–2025 composition is unsupported; 2024 has a label-only record for
  `ia-r3`, and 2025 has boundary crop labels for all 10 fields. NDVI composite
  metadata for 2024–2025 records crop name as `Unknown`. No yield,
  management, planting-date, fertilizer, irrigation, tile-drainage, or
  economic data are included.
- **Partial soil, terrain, and NDVI coverage:** field-level soil summaries
  exist only for `ia-r1`–`ia-r3`; terrain summaries exist only for
  `ia-r1`–`ia-r3` and are marked partial due to
  `conditioning_backend_unavailable` and `advisory_hydrology_proxy` warnings;
  NDVI composites exist for `ia-r1`–`ia-r3` (full manifest coverage only for
  `ia-r3`). `ia-r4`–`ia-r10` have no soil, terrain, or NDVI layers and are not
  zero-filled or assigned farm averages.
- **Single-grower scope:** the dashboard is configured for one grower/farm
  (`ia-grower` / `iowa-demo-farm`, 10 fields). Arbitrary grower or farm
  selection is not implemented or tested.
- **No causal or economic claims:** the dashboard provides descriptive,
  screening-level information only and does not establish cause, effect, yield
  outcomes, or profitability.

## 7. AI Usage and Verification

### AI Assistance

This project was developed with **OpenCode AI coding-agent assistance** under
human direction. AI was used for:

- **Coding:** implementing and maintaining the Streamlit application, data
  loading and quality modules, configuration, and state handling.
- **Debugging:** diagnosing test failures, schema/runtime mismatches, and
  missing-data behavior.
- **Visualization:** building and styling the Altair, Plotly, and pydeck
  charts and map, including labels, legends, thresholds, and selection
  highlights.
- **Tests:** writing and updating unit tests, fixture builders, and AppTest
  coverage for navigation, shared selection, and real-runtime agreement.
- **Documentation:** drafting and revising the README, skill `GUIDE.md`,
  `AGENTS.md`, routing docs, and this supplementary document.

The human project owner supplied the requirements, scope constraints, and
iterative direction. **No independent human code review, peer review, or
instructor approval is recorded in this workspace; AI-assisted output should
not be represented as human-reviewed.** AI was not used to modify or
regenerate source datasets.

### Verification Actually Performed

- **Dashboard test suite:** **71 tests passed** (`Ran 71 tests ... OK`) via
  `python -m unittest discover -s tests -v`, covering loader tests, Phase 2–5
  dashboard/AppTest tests, real-runtime checks, and skill integration tests.
- **Repository validation:** `./scripts/validate.sh` —
  **44 pass, 0 warn, 0 fail; RESULT: PASS**.
- **Runtime health check:** `http://127.0.0.1:8505/_stcore/health` returned
  `ok` for the existing dashboard process during development.
- **Documentation checks:** 29 Markdown link targets checked with 0 broken
  links; secret-pattern scan of the documentation produced 0 hits.
- **Read-only check:** AppTest startup/navigation against a temporary fixture
  confirmed runtime files were unchanged.

## 8. Local Run, Dependencies, Data Root, and Tests

### Runtime Data Root

The application reads from an external runtime tree and never writes to it.
`DATA_PIPELINE_DATA_ROOT` must be an **absolute path to the runtime base** (the
parent of `data-pipeline/`):

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
```

Expected runtime locations:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-grower/farms/iowa-demo-farm/
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/assignment-2/tables/
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/assignment-3-phase1/tables/
```

### Dependencies

App-only dependencies are listed in [`requirements.txt`](requirements.txt):
Streamlit, pandas, Altair, pydeck, and Plotly. Install them in a dedicated
virtual environment outside the repository; do not modify the shared
data-pipeline runtime virtualenv.

```bash
APP_DIR=/home/coder/workspace/final-project/my-farm-advisor/data-pipeline/apps/row-crop-intelligence
APP_VENV=/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence

/home/coder/my-farm-advisor-runtime/data-pipeline/.venv/bin/python -m venv "${APP_VENV}"
"${APP_VENV}/bin/python" -m pip install -r "${APP_DIR}/requirements.txt"
```

### Run Locally

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
cd /home/coder/workspace/final-project/my-farm-advisor/data-pipeline/apps/row-crop-intelligence
/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence/bin/streamlit run app.py
```

Headless example on port 8505:

```bash
/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence/bin/streamlit run app.py \
  --server.headless true --server.port 8505
```

Health check when running:

```bash
curl -fsS http://127.0.0.1:8505/_stcore/health
```

### Tests and Validation

```bash
cd /home/coder/workspace/final-project/my-farm-advisor/data-pipeline/apps/row-crop-intelligence
/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence/bin/python \
  -m unittest discover -s tests -v

cd /home/coder/workspace/final-project
./scripts/validate.sh
```

Tests use temporary fixture runtimes and do not write runtime datasets into the
repository.

### Access Warning

The authenticated Coder workspace URL used during development is a private,
session-authenticated environment and is **not inherently accessible to
instructors or external reviewers**. Do not treat that URL as a public
deliverable or the only access path. Reviewers should run the app locally with
the documented runtime root and dependencies, or use exported screenshots and
artifacts. No public deployment was created for this project.

## 9. Related Documentation

- [`README.md`](README.md) — application overview, structure, and commands
- [`DEPLOYMENT.md`](DEPLOYMENT.md) — production container, Dokploy settings, and runtime staging notes
- [`GUIDE.md`](GUIDE.md) — reusable `row-crop-intelligence` skill workflow
- [`AGENTS.md`](AGENTS.md) — local skill and safe-edit rules
- [`../../README.md`](../../README.md) — data-pipeline documentation
- [`../../../../README.md`](../../../../README.md) — repository catalog
