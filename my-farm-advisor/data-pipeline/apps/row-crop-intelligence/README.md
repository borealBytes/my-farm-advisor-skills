# Row Crop Intelligence Data Dashboard

Phase 5 of the ELVTR capstone dashboard on the Iowa Demo Farm: a shared
sidebar selection across seven lazily rendered views — Overview, Field Map,
Season Story, Weather, Soil & Sustainability, Rotation & Crops, and Data
Quality.

The app keeps the cached, read-only runtime data layer and adds verified
field-by-dataset Data Quality coverage, provenance, limitations, and
screening considerations over the existing analyses without changing their
calculations or interpretations.

Supplementary project documentation — overview, data provenance, findings,
Soil Resilience Indicator methodology, limitations, AI usage, and local run
details — is in [`DASHBOARD_INFO.md`](DASHBOARD_INFO.md). Production container
and Dokploy deployment notes are in [`DEPLOYMENT.md`](DEPLOYMENT.md).

## Skill invocation

This application is packaged as the reusable `row-crop-intelligence` My Farm
Advisor workflow in [`GUIDE.md`](GUIDE.md), with local agent rules in
[`AGENTS.md`](AGENTS.md). Invoke it with a grower-level request, for example:

> "Create the Row Crop Intelligence dashboard for the configured Iowa grower
> across all 10 fields, then validate all seven views without regenerating
> source data."

The dashboard operates at grower/farm scope across all fields of the
configured grower. The sidebar Field selector is a highlight and drill-down
control, not the dashboard scope. The current application has **one configured
and tested Iowa grower** — grower `ia-grower`, farm `iowa-demo-farm` (Iowa Demo
Farm, Kossuth County, Iowa) — with **10 fields** (`ia-r1` through `ia-r10`).
Multi-grower selection is not implemented or tested; do not claim tested
multi-grower support.

## Scope

- **Farm:** Iowa Demo Farm, Kossuth County, Iowa
- **Fields:** all 10 fields (`ia-r1` through `ia-r10`), default `ia-r3`
- **Growing-season year:** 2021–2025, default 2023; the canonical season is
  April 1–October 31 (214 days)
- **Core coverage:** boundary GeoJSON, 2021–2025 daily weather, 2019–2023 CDL
  composition, and crop rotation for all 10 fields
- **Rich coverage:** SSURGO soil summary, terrain summary, and NDVI yearly
  composites for `ia-r1`, `ia-r2`, and `ia-r3`
- **Detailed NDVI observations:** `ia-r3` only, using Assignment #3 phase-1
  tables

No yield, management, economic, planting-date, fertilizer, or tile-drainage
data is included. Weather is modeled NASA POWER data and NDVI is sparse (a
handful of in-season acquisitions per year).

## Dashboard views

- **View navigation:** a horizontal `Dashboard view` radio switches between
  Overview, Field Map, Season Story, Weather, Soil & Sustainability, Rotation
  & Crops, and Data Quality. Only the active view renders, so the dashboard
  does not load every chart and table at once. The shared sidebar selection
  persists across navigation, and the app defaults to the Overview, `ia-r3`,
  and 2023.
- **Sidebar controls:** Farm, Field, and Growing-season year. All controls
  update one shared `DashboardSelection` in Streamlit session state so every
  view reads the active farm, field, and year.
- **Farm overview:** responsive KPI cards with complete, wrapping values and
  units for total acreage, field count, 2025 Corn and Soybean acreage,
  soil-data coverage, selected-field acreage, and field-specific
  growing-season GDD and precipitation for the selected year.
- **Overview charts:** 2025 crop acreage distribution (donut) and a sorted
  field acreage comparison for all 10 fields. Both charts state units and
  legends, use unclipped title/subtitle typography and readable labels; the
  selected field is fully opaque with a dark outline.
- **Interactive field map:** a taller (680 px) pydeck GeoJSON map of all 10
  actual field boundaries, colored by 2025 crop, with field-ID labels and
  hover tooltips showing crop, acreage, coverage tier, and soil/terrain/NDVI
  availability. Map scope is calculated from the full polygon coordinate
  bounds with padding so no field edge is cropped. Boundaries use dark
  outlines, and the selected field is emphasized with a brighter fill and a
  yellow outline over a dark halo; the sidebar Field selector is the
  authoritative selector.
- **Field detail panel:** compact metadata tiles and status pills for field
  ID, acreage, 2025 crop, coverage tier, and availability of soil, terrain,
  NDVI composite, and NDVI observations.
- **Season Story:** synchronized four-panel Plotly seasonal visualization for
  `ia-r3` using validated Assignment #3 data: discrete Sentinel-2 NDVI
  observations at acquisition dates with p05–p95 field ranges (no interpolation
  between acquisitions), daily precipitation bars, daily min/max temperature,
  and cumulative GDD. Includes acquisition counts, NDVI observation-gap
  warnings (including the 2021 55-day gap and 2023 47-day gap), and
  deterministic summaries/annotations of Assignment #3 events using fixed
  documented rules, plus a concise non-causal agricultural interpretation of
  observed NDVI progression and modeled weather context that notes sparse
  observations and gaps. `ia-r1` and `ia-r2` show yearly NDVI composite metadata
  and scene counts only, with explicit text that no tidy acquisition-level or
  daily observations exist. `ia-r4`–`ia-r10` state that detailed NDVI is
  unavailable while still displaying field-specific weather.
- **Weather:** monthly precipitation compared with the 2021–2025 field mean and
  min–max range, categorical field × year heatmaps for seasonal precipitation
  and GDD across all 10 fields and 2021–2025 with the shared selection outlined,
  cumulative GDD aligned by season day across years, and daily temperature
  patterns with documented frost/heat/hot thresholds. Detailed methodology and
  threshold definitions live in a collapsed `Methodology & Thresholds`
  expander, while the NASA POWER modeled-gridded disclaimer remains visible.
  Includes short, data-supported agricultural interpretations without causal
  claims.
- **NASA POWER labeling:** all weather charts and interpretations identify
  NASA POWER as modeled gridded data, not on-farm station observations.
- **No average substitution:** missing field soil, terrain, NDVI, or weather
  layers are labeled `Not available`. Farm or grower averages are never
  substituted for unavailable field measurements.

### Season window and documented rules

- Season window: April 1–October 31 (214 days), preserved from Assignment #3.
- GDD: capped base 10 °C / 50 °F and cap 30 °C / 86 °F, converted to
  °F-days with ×9/5.
- Frost day: daily Tmin ≤ 32 °F (0 °C).
- Heat day: daily Tmax ≥ 86 °F (30 °C).
- Hot day: daily Tmax ≥ 95 °F (35 °C).
- Event rules: NDVI gap ≥ 45 days between used observations; NDVI change
  |Δ| ≥ 0.20; heavy rain ≥ 1.00 in/day; dry spell ≥ 14 consecutive days below
  0.01 in/day; frost window using Tmin ≤ 32 °F; GDD milestone 2,000 °F-days.
- Events are derived deterministically from the validated Assignment #3 daily
  weather and NDVI tables using those fixed rules; no events are invented and
  no source data are regenerated or overwritten.

### Basemap

The map defaults to the keyless CARTO Voyager style, which renders reliably
without an API token. If `MAPBOX_API_KEY` is set in the environment, the app
switches to Mapbox satellite imagery.

## Runtime data root

The application follows the existing data-pipeline convention:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
```

`DATA_PIPELINE_DATA_ROOT` must point to the **runtime base**, the directory
that contains `data-pipeline/`. The actual datasets live under:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-grower/farms/iowa-demo-farm/
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/assignment-2/tables/
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/assignment-3-phase1/tables/
```

The loaders never write to the runtime tree and never regenerate source data.

## Application structure

```text
row-crop-intelligence/
├── app.py                         # Streamlit entrypoint
├── requirements.txt               # Pinned app-only production dependencies
├── Dockerfile                     # Production Python 3.12 Streamlit image
├── .dockerignore                  # Build-context exclusions
├── DEPLOYMENT.md                  # Dokploy settings, mounting, and staging notes
├── README.md
├── DASHBOARD_INFO.md              # Supplementary project documentation
├── GUIDE.md                       # Reusable My Farm Advisor skill workflow
├── AGENTS.md                      # Local skill/app instructions
├── src/
│   ├── __init__.py
│   ├── config.py                  # Runtime-root resolution, defaults, crop colors
│   ├── data.py                    # Cached read-only loaders
│   ├── metrics.py                 # Coverage registry, overview, field detail, season summary
│   ├── charts.py                  # Chart frames and Altair chart builders
│   ├── mapping.py                 # GeoJSON FeatureCollection and pydeck layer builders
│   ├── season.py                  # Phase 3 season/weather analytics and event rules
│   ├── season_charts.py           # Phase 3 Plotly season and weather figures
│   ├── soil.py                    # Phase 4 SSURGO summaries and resilience screening
│   ├── soil_charts.py             # Phase 4 OM-vs-AWS bubble and component tables
│   ├── rotation.py                # Phase 4 crop history, purity, and distribution analytics
│   ├── rotation_charts.py         # Phase 4 rotation heatmap and distribution charts
│   ├── data_quality.py            # Phase 5 coverage matrix, provenance, limitations, NDVI QC
│   ├── state.py                   # Shared sidebar selection state
│   └── ui.py                      # Phase 5 navigation and dashboard UI views
└── tests/
    ├── __init__.py
    ├── fixture_builder.py         # Small temporary runtime fixtures
    ├── test_data_loaders.py       # Phase 1 loader and helper tests
    ├── test_phase2_dashboard.py   # Phase 2 metrics, charts, map, and AppTest tests
    ├── test_phase3_dashboard.py   # Phase 3 season/weather, AppTest, and runtime tests
    ├── test_phase4_dashboard.py   # Phase 4 soil/rotation analytics, charts, AppTest, and runtime tests
    ├── test_phase5_dashboard.py   # Phase 5 Data Quality coverage/provenance and navigation tests
    └── test_skill_integration.py  # Skill discovery, routing, invocation-doc, and app-compatibility tests
```

## Install dependencies

Create a dedicated application virtual environment outside the repository.
Do not modify the existing data-pipeline runtime environment.

```bash
APP_DIR=/home/coder/workspace/final-project/my-farm-advisor/data-pipeline/apps/row-crop-intelligence
APP_VENV=/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence

/home/coder/my-farm-advisor-runtime/data-pipeline/.venv/bin/python -m venv "${APP_VENV}"
"${APP_VENV}/bin/python" -m pip install -r "${APP_DIR}/requirements.txt"
```

## Run the dashboard

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
cd /home/coder/workspace/final-project/my-farm-advisor/data-pipeline/apps/row-crop-intelligence
/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence/bin/streamlit run app.py
```

For a headless runtime check:

```bash
/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence/bin/streamlit run app.py \
  --server.headless true --server.port 8505
```

## Container deployment

Production deployment files are included in this directory:

- [`Dockerfile`](Dockerfile) — Python 3.12 slim image, non-root user,
  Streamlit on `0.0.0.0:8505`, health check for runtime config and
  `/_stcore/health`.
- [`.dockerignore`](.dockerignore) — excludes caches, virtual environments,
  tests, secrets, documentation, and runtime data from the build context.
- [`DEPLOYMENT.md`](DEPLOYMENT.md) — Dokploy build directory, Dockerfile path,
  internal port, environment variable, read-only runtime mount, resource
  limits, and separate staging instructions for the 75-file ~26.3 MiB
  runtime subset.

The image expects `DATA_PIPELINE_DATA_ROOT=/runtime` with the runtime base
mounted read-only at `/runtime`. Runtime data is not copied into the image or
repository.

## Run tests

```bash
cd /home/coder/workspace/final-project/my-farm-advisor/data-pipeline/apps/row-crop-intelligence
/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence/bin/python \
  -m unittest discover -s tests -v
```

Fixtures are generated in a temporary directory by `tests/fixture_builder.py`;
no runtime datasets are written into the repository. The Phase 2 test module
also validates against the real runtime when it is available, checking farm
totals and the canonical Assignment #3 `ia-r3` 2023 season metrics. The Phase 3
test module validates the four-panel values, NDVI counts and p05–p95 ranges,
gap warnings, event rules, weather comparisons/date alignment, AppTest
selection paths, and real-runtime agreement with Assignment #3 tables and the
committed event audit table. The Phase 4 test module validates soil coverage
and real-runtime values, score weights/bounds/missing-component behavior,
unavailable scoring for `ia-r4`–`ia-r10`, OM-vs-AWS bubble sizing/selection,
2019–2023 CDL versus 2024–2025 label-only provenance, categorical rotation
heatmap axes/highlighting, rich and sparse fields, crop purity/distribution
comparisons, heuristic-scenario wording, and AppTest selection paths. The
Phase 5 test module validates the 10 × 8 coverage matrix, availability
counts/percentages, strict manifest/metadata checks, missing-data handling,
source provenance, known limitations, `ia-r3` NDVI acquisition counts and
largest gaps by year, lazy seven-view navigation with shared-selection
persistence, and real-runtime AppTest agreement. The skill-integration test
module validates skill discovery, routing from the My Farm Advisor indexes and
README, invocation/runtime/launch/validation documentation, the configured
Iowa grower and 10-field scope, and read-only app startup against a temporary
fixture runtime.

## Data coverage registry

| Field group | Boundary / weather / CDL | Soil / terrain / NDVI composite | Tidy NDVI observations |
|---|---|---|---|
| `ia-r1`, `ia-r2` | Available | Available | Not available |
| `ia-r3` | Available | Available | Available |
| `ia-r4`–`ia-r10` | Available | Not available | Not available |

Missing optional rich layers are shown as `Not available` in the field detail
and map tooltip; they do not break the application.

## Phase 4 analysis sections

- **Soil & Sustainability:** field-level SSURGO summaries for `ia-r1`–`ia-r3`
  with available OM, pH, AWS, CEC, texture, drainage class, and the runtime
  erosion-risk screening label. An exploratory Soil Resilience Indicator
  (0–100) uses fixed weights: OM 30%, AWS 25%, pH proximity to 6.0–7.0 15%,
  erosion-risk screening 20%, and drainage class 10%. Normalization,
  category mappings, weights, and limitations are documented in a collapsed
  `Methodology & weights` expander. The indicator is labeled as an exploratory
  screening aid, not validated soil health or a sustainability certification.
  A field with a summary but any missing/unmapped component is shown as
  `Incomplete` with available components and available weight share, and no
  full score is fabricated. `ia-r4`–`ia-r10` explicitly show unavailable
  scoring. Includes an acreage-sized OM-versus-AWS bubble chart colored by
  documented drainage class (hover includes erosion screening), selected-field
  highlight, and a concise comparison across the three soil-covered fields.
  Erosion risk is screening metadata only and terrain proxies are never treated
  as measured erosion.
- **Rotation & Crops:** a categorical field × year crop-rotation heatmap for
  all 10 fields and 2019–2025 with categorical year/field axes, readable cell
  labels, source-aware colors, a selection outline, and an explicit legend.
  2019–2023 composition comes from the CDL tables for every field; 2024–2025
  are label-only observations where supported and are marked with `*`/lighter
  colors and never treated as 2019–2023 CDL composition. 2024 is supported only
  for `ia-r3` via Assignment #3 crop history; all ten fields have a 2025
  boundary crop label. Includes selected-field rotation history, purity
  metrics, selected-field versus area-weighted farm crop distribution
  comparison, and a clearly labeled heuristic next-crop scenario only. The
  interpretation is explicitly non-causal.
- **Shared selection and responsiveness:** the existing sidebar Field and
  Growing-season year selectors control highlights and selected-field content
  across all seven views; KPI rows and rotation detail columns collapse
  responsively on narrow screens.

## Phase 5 Data Quality

- **Coverage matrix:** all ten fields × eight datasets (boundaries, weather,
  CDL composition, rotation, soil, terrain, NDVI composites, discrete
  observations) with `Available`, `Partial`, and `Unavailable` badges. Status
  meanings are defined in the UI: available means complete expected field-level
  coverage with no unresolved caveat; partial means present with incomplete
  coverage, sparsity, or a documented conditioning/screening warning;
  unavailable means absent/not usable and never zero-filled or replaced by a
  farm average.
- **Coverage counts, not accuracy:** per-dataset field counts and percentages
  are clearly labeled coverage, not accuracy or agronomic quality.
- **Verified evidence:** statuses are checked against runtime tables, field
  metadata, and manifests. Metadata-only files or 0-feature soil geometry stubs
  do not count as available soil. NDVI composites require 2021–2025 yearly
  summaries and a Sentinel-2 manifest with all years `coverage_status=full`
  for `Available`; partial months or a missing manifest produce `Partial`.
  Terrain `Partial` reflects the runtime `conditioning_backend_unavailable`
  and advisory hydrology proxy warnings.
- **Provenance and limitations:** documents SSURGO via USDA Soil Data Access,
  NASA POWER modeled gridded weather, USDA NASS CDL, Copernicus Sentinel-2 L2A
  NDVI, USGS TNM 3DEP 1 m terrain (plus field boundary provenance), and known
  limitations: sparse NDVI, the 2021 55-day gap, modeled weather, missing
  soil/terrain/NDVI for `ia-r4`–`ia-r10`, terrain screening warnings, and
  unsupported 2024–2025 crop-year composition.
- **`ia-r3` NDVI acquisition table:** per-year acquisition counts, used-in-panel
  observations, QC exclusions, other not-used scenes, and largest within-season
  gap windows (55, 45, 47, 33, and 43 days for 2021–2025), computed from
  Assignment #3 observations.
- **Executive summary:** concise verified coverage and screening
  considerations with no yield, economic, or causal claims.

## Phase 5 boundaries

Included:

- seven-view horizontal navigation with lazy active-view rendering and shared
  sidebar selection (`Overview` default, `ia-r3`, 2023)
- all Phase 2–4 charts, calculations, heatmaps, interpretations, and missing-data
  handling preserved unchanged
- Data Quality coverage matrix, availability counts, provenance, limitations,
  `ia-r3` NDVI acquisition/gap table, and verified executive summary
- focused Phase 5 tests and updated Phase 2–4 AppTests for view navigation
- cached read-only runtime metadata/manifest loaders; no source dataset changes

Not included:

- actual Dokploy deployment, submission packaging, or DNS changes
- validated soil-health or sustainability certification scoring
- yield, economic, or causal claims
