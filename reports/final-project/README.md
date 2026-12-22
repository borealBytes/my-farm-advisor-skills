# Final Project — Row Crop Intelligence Dashboard

## Project purpose

This project builds a reproducible, read-only agricultural data model, a
descriptive analytical layer, and an interactive Streamlit dashboard for a
single Iowa farm. The dashboard brings field boundaries, crop history,
NASA POWER weather, Sentinel-2 and Landsat NDVI, and static SSURGO/SoilGrids
soil properties into one grower/farm/field/year view with explicit provenance,
missing-data notices, sensor separation, and limitations.

The work is intentionally descriptive. It does not estimate yield, recommend
fertilizer or management actions, assert causal explanations, classify
agronomic risk, or compute a composite soil-health score.

## Scope

- **Grower / farm:** `ia-story-grower` / `story-east-farm` (display label
  **Story East Farm**), Story County, Iowa.
- **Fields:** exact **10** fields, `ia-r1`–`ia-r10`.
- **Years:** **2021–2025**, exact **50** unique field-years.
- **Area:** **3,178.5 acres** (**1,286.3 ha**).
- **Branch:** `final-project-dashboard`; submission changes remain uncommitted
  and unpushed pending approval.
- **Excluded:** Illinois/Nebraska expansion, yield estimation, management or
  fertilizer recommendations, causal claims, agronomic risk classifications,
  composite soil-health scores, interpolation or mixing of Sentinel-2/Landsat
  NDVI, and rewriting prior assignment or validated baseline outputs.

## Data sources

All runtime inputs and generated outputs live outside Git under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/` (the approved runtime root is
documented in [Installation requirements](#installation-requirements)).

| Source | Use in the project | Important handling / caveat |
| --- | --- | --- |
| Validated field boundaries and metadata | Field polygons, acreage, centroids, map geometry | Approved runtime GeoJSON in EPSG:4326; 10 fields, boundary differences verified in Phase 3 |
| USDA Cropland Data Layer (CDL) | Authoritative dominant crop and composition, 2021–2025 | `story_east_cdl_2021_2025_full_composition.csv` is authoritative; small explicit unclassified remainder (0.10–2.11%); legacy `Unknown` labels resolved without rewriting joins |
| NASA POWER | Daily precipitation, temperature, GDD, and threshold event days | Grid-cell weather, **not** field-measured; growing season Apr 1–Sep 30 |
| Sentinel-2 L2A | NDVI observations, peaks, and trends | Original manifest raw red/NIR/SCL rasters and verified scene metadata snapshot; Phase 6 applies metadata-verified `BOA_ADD_OFFSET = -1000 DN` once to baseline `>= 04.00` scenes |
| Landsat Collection 2 L2 | Separate NDVI observations, peaks, and trends | Collection 2 scaling `0.0000275` / `-0.2` and `QA_PIXEL` bits 1–5 verified; unchanged and separate from Sentinel-2; `ia-r8` has no eligible in-season Landsat observations |
| SSURGO | Static topsoil properties and drainage classes | Horizons scoped to top depth `<30 cm`; weighted and unweighted methods labeled; map-unit area shares sum to 100% |
| SoilGrids 250 m | Static 0–30 cm properties and depth profiles | Fixed interval weights 5/30, 10/30, 15/30; **AWC unavailable** and not imputed; never merged with SSURGO |
| Phase 2 baseline and prior assignment outputs | Preservation and provenance checks | 10,584 baseline files and 20 documented prior Assignment 2 baseline changes remain unchanged |

## Methodology

1. **Phase 3 — integrated agricultural data model** (`derived/integrated/`):
   configuration-driven discovery of the exact 10 fields and 50 field-years;
   validated field master, daily weather (18,260 rows), sensor-separated NDVI
   observations (863 rows: 450 Sentinel-2 + 413 Landsat), static soil long table
   (1,838 rows), coverage-by-field-year, and provenance manifest.
2. **Phase 4 — descriptive analytics and soil intelligence**
   (`derived/analytics/`): farm/field overview, crop composition and rotation,
   weather metrics and historical comparisons, sensor-separated NDVI summaries
   and trends, static soil summaries/drainage, transparent field benchmarking,
   missing-data notices, and 22 template insights with limitations.
3. **Phase 5 — read-only Streamlit dashboard** (`app.py`): loads validated
   outputs only, writes no runtime files, and exposes six tabs with dynamic
   grower/farm/field/year filters, an interactive map, weather and NDVI charts,
   static soil views, and coverage/provenance.
4. **Phase 6 — metadata-verified Sentinel-2 correction and dashboard
   improvements** (opt-in `config/story_east_phase6.json`):
   - Verified all **62** Sentinel-2 scenes against source metadata (Planetary
     Computer STAC cross-checked with `MTD_MSIL2A.xml`), captured offline in
     `config/sentinel2_scene_metadata.json` (SHA-256
     `c3e66647e78a6d59c678b3ae158e78d59597307281f75b8a35942b800d79de52`).
     Baselines `02.12`/`03.00` (10 scenes) have no offset; baselines
     `04.00`/`05.09`/`05.10`/`05.11` (52 scenes) declare `-1000 DN` for red
     (B04) and NIR (B08); quantification is `10000`.
   - Recomputed Sentinel-2 NDVI from original manifest raw red/NIR/SCL bands.
     Raw rasters are rejected if they carry nonzero scale/offset tags or
     non-integer DN (double-correction guard). SCL is reprojected to the
     red/NIR grid with nearest-neighbor and masked for classes `3, 8, 9, 10, 11`.
     `-1000 DN` is applied once to red/NIR only where the metadata baseline is
     `>= 04.00`; corrected red/NIR must be positive, NDVI finite in `[-1, 1]`,
     and valid-pixel fraction `>= 0.80`.
   - Wrote separately versioned outputs under `derived/integrated-v2/` (10
     files) and `derived/analytics-v2/` (32 files) with full provenance,
     before/after statistics, validation, and preservation records. Legacy
     Phase 3/4 outputs, original rasters, prior assignments, and the Phase 2
     baseline remain byte-for-byte unchanged.
   - Added opt-in dashboard mode (`DASHBOARD_DATA_VERSION=phase6`) that reads
     only the v2 directories, keys its cache by version, requires
     `sentinel2_correction` provenance, and propagates corrected Sentinel-2
     values consistently through metrics, charts, maps, tables, summaries,
     benchmarks, and insights. Landsat remains unchanged and separate.
   - Presentation fixes: chart title/legend/value-label spacing and padded
     axes; dark high-contrast map boundaries (`#173d20`, missing `#556155`);
     distinct multi-year weather colors with selected-year outline; simpler
     soil/drainage labels; readable table headings; validation timestamps
     truncated to `YYYY-MM-DD HH:MM UTC`.

## Dashboard features

- **Sidebar filters:** Grower, Farm, Field (`All fields` + `ia-r1`–`ia-r10`),
  and Year (`All years (2021-2025)` + 2021–2025). Filters propagate across
  tabs; the map keeps all 10 boundaries for context and zooms/emphasizes a
  selected or focused field.
- **Six tabs:**
  1. **Farm Overview** — acreage, field counts, crop summary, field-size and
     crop composition, annual crop distribution, rotation/change summaries, and
     descriptive insights.
  2. **Interactive Field Map** — 11 layers (crop, field size, Sentinel-2 and
     Landsat NDVI, four SSURGO properties, three SoilGrids properties), map
     color and focus controls, click/selection detail card, missing-field
     warning and grey trace, and layer data table.
  3. **Weather & Climate** — NASA POWER summary cards, field-count and
     acreage-weighted context, full-calendar daily precipitation/temperature,
     GDD, extreme-event counts, historical comparisons, and event-day tables.
  4. **NDVI & Vegetation** — strict Sentinel-2 vs Landsat radio separation,
     eligible in-season observations on actual dates, seasonal charts, peaks,
     trends, field/year comparisons, field-year heatmap, and scaling/correction
     audit callout before sensor views.
  5. **Soil Intelligence** — static-only SSURGO and SoilGrids views kept
     separate by source/property/depth/unit/method, selectable property charts,
     depth profiles, drainage chart, AWC availability, and summary tables.
  6. **Coverage & Provenance** — validation status, minute-resolution
     timestamp, baseline preservation, counts, explicit gaps and missing-data
     notices, data-source provenance, uncertainties, and non-claims.
- **Legacy default:** launching without `DASHBOARD_DATA_VERSION` uses the
  preserved Phase 3/4 outputs (`0.673313` Sentinel-2 5-year mean peak,
  documented as biased low in post-2022 scenes).
- **Phase 6 corrected mode:** `DASHBOARD_DATA_VERSION=phase6` uses v2 outputs
  (`0.875092` Sentinel-2 5-year mean peak; Landsat unchanged at `0.901882`).

## Key findings

### Farm, crop, and weather

- Exact **10 fields**, **50 field-years**, **3,178.5 acres**; field sizes range
  from `109.5` acres (`ia-r6`) to `536.9` acres (`ia-r1`).
- **29 Corn** (58.0% of field-years) and **21 Soybeans** (42.0%); 40
  consecutive-year transitions, 33 changed (82.5%), longest same-crop run 4
  years (`ia-r4`). In 2025, 8 fields were Corn and 2 Soybeans.
- 2021–2025 growing-season field-count / acreage-weighted means: precipitation
  **515.7 / 515.8 mm**, mean temperature **19.7 / 19.7 °C**, cumulative GDD
  **1,851.9 / 1,853.3 °C-day**; annual precipitation ranged from 367.1 mm
  (2023) to 712.7 mm (2025).

### Sentinel-2 before/after correction

| Metric | Preserved Phase 3/4 | Phase 6 corrected |
| --- | ---: | ---: |
| Sentinel-2 5-year field-year mean peak NDVI | 0.673313 | **0.875092** |
| Sentinel-2 2021 (pre-04.00) mean peak | 0.882534 | **0.882534** (unchanged) |
| Sentinel-2 2022–2025 mean peak | 0.621007 | **0.873231** |
| Landsat 5-year mean peak NDVI | 0.901882 | **0.901882** (unchanged, separate) |
| Sentinel-2 eligible field-years / observations | 50 / 282 | **50 / 282** |
| Sentinel-2 observation rows / unique scenes | 450 / 62 | **450 / 62** |
| Offset-applied / no-offset scenes | — | **52 / 10** |
| Landsat eligible field-years / observations | 45 / 219 | **45 / 219** (unchanged) |

### `ia-r8` 2024 investigation

All **9** original Sentinel-2 observations for `ia-r8` in 2024 are retained;
none are removed, interpolated, or given a forced explanation:

- Eligible in-season corrected means: **2024-04-15 0.171340**,
  **2024-05-23 0.189130**, **2024-06-09 0.229933** (observed peak; raw values
  `0.109526`, `0.113021`, `0.143390`).
- Retained low-valid scenes (explicitly flagged): **2024-07-27 0.725946**,
  **2024-08-01 0.819600**, **2024-09-30 0.382124**.
- Retained out-of-season scenes: **2024-03-09 0.191986**,
  **2024-10-27 0.210447**, **2024-11-01 0.209174**.
- The corrected 2024 peak remains far below the other nine 2024 fields
  (**0.850611–0.912910**). `ia-r8` Landsat remains explicitly missing in 2024
  and all years.

Machine-readable evidence:
`reports/final-project/phase-6/ia_r8_2024_investigation.json`.

### Static soil intelligence

- SSURGO weighted topsoil means (field-count): pH 1:1 **6.72**, organic matter
  **4.37%**, clay **27.0%**, available water capacity **0.190 cm/cm**.
- SoilGrids 0–30 cm fixed-thickness-weighted means (field-count): clay
  **32.9%**, pH **6.47**, soil organic carbon **19.2 hg/m3**; AWC is explicitly
  unavailable.
- SSURGO and SoilGrids remain separate by source, property, depth, unit, and
  aggregation method; soil values are static and unaffected by the year filter.

## Limitations

- Weather is NASA POWER grid-cell data, not field-measured weather.
- Landsat has documented missing months for 19 field-years and no eligible
  in-season observations for `ia-r8` in any year; missing values stay blank and
  are never zero-filled or interpolated.
- `ia-r8` 2024 Sentinel-2 remains unusually low after correction; observations
  are retained as-is without a forced causal explanation.
- Static soil properties are separate from annual observations; SSURGO and
  SoilGrids are never merged; SoilGrids is coarser (250 m) and lacks AWC.
- CDL composition leaves an explicit 0.10–2.11% unclassified remainder; crop
  labels are not inferred from NDVI.
- Legacy dashboard mode preserves known-low post-2022 Sentinel-2 magnitudes;
  use Phase 6 mode for corrected Sentinel-2 values. Sensors are never combined
  or blended.
- Assignment 3 rendered field-season dashboards exist only for `ia-r3`; other
  fields have NDVI composites/cards/joins but no rendered dashboards.
- The dashboard and reports are descriptive only: no yield estimates,
  fertilizer or management recommendations, causal claims, agronomic risk
  classifications, or composite soil-health scores.

## Installation requirements

- **Repository:** this Git checkout on branch `final-project-dashboard`.
- **Python:** tested with **Python 3.14.4** from the runtime virtualenv at
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python`. The runtime
  environment was built from `my-farm-advisor/data-pipeline/requirements.txt`
  and the prepared dashboard dependencies; key tested versions include
  `pandas 3.1.1`, `numpy 2.5.4`, `geopandas 1.2.0`, `rasterio 1.5.2`,
  `pyproj 3.8.0`, `streamlit 1.68.0`, `plotly 7.2.0`, and `kaleido 1.5.2`.
- **System:** Linux environment with the runtime data root accessible (the
  current workspace uses `/home/coder/my-farm-advisor-runtime`).
- **Network:** not required to launch the dashboard or validate prebuilt
  runtime outputs. Network access to public data providers is required only to
  recreate original source inputs from scratch, which is outside this final
  project submission scope.

### External data dependencies and access requirements

The runtime tree is **outside Git by repository asset policy** and is required
to launch the dashboard. Git alone is not sufficient.

| Requirement | Location / contract | Notes |
| --- | --- | --- |
| Runtime root | `DATA_PIPELINE_DATA_ROOT` pointing to a directory containing `data-pipeline/` | Current workspace value: `/home/coder/my-farm-advisor-runtime` |
| Phase 6 dashboard bundle (minimum to launch) | `data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/integrated-v2/` and `.../derived/analytics-v2/` | **42 files, about 7.7 MB**; read-only; no network or credentials needed |
| Legacy dashboard bundle (optional legacy mode) | `.../derived/integrated/` and `.../derived/analytics/` | **42 files, about 7.5 MB**; preserved unchanged |
| Full rebuild and preservation validation | Full runtime tree including original raw Sentinel-2/Landsat rasters and manifests, farm inputs, shared SoilGrids statistics, prior assignments, and `baselines/phase2_post_extension/runtime_sha256.csv` | Current farm tree is about **654 MB**; shared tree is about **8.4 GB**; baseline covers **10,584 files / about 10.35 GB** |
| Access | External reviewer must be given read access to the runtime tree (same workspace, shared volume, or archive) and must set `DATA_PIPELINE_DATA_ROOT` to its absolute path | No API keys, accounts, or credentials are required for the prebuilt dashboard; original public-source downloads would require network access and are not needed for review |
| Integrity check | `reports/final-project/phase-6/runtime_output_hashes.json`; Phase 2 baseline manifest SHA-256 `67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85` | Dashboard validation verifies all 42 v2 output hashes, legacy snapshots, and 10,584 baseline files |

A reviewer can confirm their runtime matches the validated submission by
running the Phase 6 dashboard validation command below. For a portable
prebuilt review bundle, copying only the two `-v2` directories under the
expected farm path is sufficient to launch the Phase 6 dashboard; the full
runtime tree is needed only to rebuild inputs or run full baseline
preservation checks. Exact commands and evidence are recorded in
[`reproducibility.md`](phase-6/reproducibility.md) and
[`READINESS.md`](READINESS.md).

### Published reviewer runtime package

A portable reviewer runtime package is attached to the fork's GitHub Release
(not committed to Git):

- **Release page:** https://github.com/KwakuAnim123/my-farm-advisor-skills/releases/tag/final-project-runtime-v1
- **Runtime archive:** https://github.com/KwakuAnim123/my-farm-advisor-skills/releases/download/final-project-runtime-v1/story-east-farm-phase6-runtime-v2.tar.gz
  (1,059,199 bytes compressed; **42 validated v2 runtime files**, 7,928,727 bytes / ~7.7 MB uncompressed)
- **Checksum file:** https://github.com/KwakuAnim123/my-farm-advisor-skills/releases/download/final-project-runtime-v1/story-east-farm-phase6-runtime-v2.tar.gz.sha256
- **Archive SHA-256:** `e605a41747ba2ec9823a282c2ad290b4b163fbc1f0ab8bc5c797482e1e40a7ac`
- **Contents:** `derived/integrated-v2/` (10 files), `derived/analytics-v2/` (32 files), `README.md` (setup and launch instructions), `manifest.json`, and `SHA256SUMS`
- **Included/excluded check:** verified to contain no credentials, tokens, passwords, private keys, email addresses, or unnecessary raw data (no raw rasters, farm inputs, shared datasets, baselines, or legacy outputs)
- **Instructor access:** download the archive and `.sha256` from the release page, verify `sha256sum -c story-east-farm-phase6-runtime-v2.tar.gz.sha256`, extract, set `DATA_PIPELINE_DATA_ROOT` to the extracted `story-east-farm-phase6-runtime` directory, and follow the included `README.md`. The submitted repository README and PR description also link directly to the release.

## Reproducible launch instructions

Run from the repository root:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"

# 1. Launch the Phase 6 corrected-Sentinel-2 dashboard (recommended submission view)
DASHBOARD_DATA_VERSION=phase6 \
PYTHONDONTWRITEBYTECODE=1 \
  "$PY" -m streamlit run my-farm-advisor/row-crop-dashboard/app.py

# 2. Optional: launch the preserved legacy Phase 3/4 dashboard
PYTHONDONTWRITEBYTECODE=1 \
  "$PY" -m streamlit run my-farm-advisor/row-crop-dashboard/app.py
```

In the current workspace the preview is reachable at:

**https://8501--main--elvtr-assignment-1--skoanim.fieldscopelab.com/**

The exact hostname is environment-specific; the local health endpoint is
`http://127.0.0.1:8501/_stcore/health`.

### Validation and tests

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
CONFIG=my-farm-advisor/row-crop-dashboard/config/story_east_phase6.json

# Phase 6 dashboard validation (read-only; checks versioned outputs, interactions, presentation, preservation)
PYTHONDONTWRITEBYTECODE=1 \
  "$PY" my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --config "$CONFIG" --hash-all-baseline

# Legacy dashboard regression (report to a temporary path to preserve the Phase 5 report)
PYTHONDONTWRITEBYTECODE=1 \
  "$PY" my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --hash-all-baseline --report-path /tmp/opencode/legacy_dashboard_validation.json

# Unit and AppTest suite
PYTHONDONTWRITEBYTECODE=1 \
  "$PY" -m unittest discover \
  -s my-farm-advisor/row-crop-dashboard/tests -p 'test_*.py' -v

# Repository validation from the repository root
./scripts/validate.sh
```

Deterministic rebuild commands for the versioned outputs are in
[`phase-6/reproducibility.md`](phase-6/reproducibility.md). Rebuilding
writes only `derived/integrated-v2` and `derived/analytics-v2` and is not
required to review the prebuilt dashboard.

## Final validation status

- Phase 6 integrated v2 model: **PASS 18/18**, including deterministic
  reproducibility and preservation.
- Phase 6 analytics v2 layer: **PASS 11/11**, including reproducibility,
  correction consistency, and preservation.
- Phase 6 dashboard: **PASS 14/14**, including versioned paths/cache,
  corrected statistics/`ia-r8`, presentation, AppTest interactions, snapshot,
  and full baseline verification.
- Legacy dashboard regression: **PASS 11/11**.
- Python unit/AppTest suite: **PASS 68/68** (including final interactive
  control checks).
- Repository validation `./scripts/validate.sh`: **PASS**.
- Preservation: **10,584** baseline files unchanged (0 changed, 0 missing);
  **42** legacy Phase 3/4 outputs and **42** Phase 6 v2 outputs match their
  snapshots; **0** unexpected runtime files; **84** approved new runtime files.

## Submission inventory and reports

- [`FINAL_SUMMARY.md`](FINAL_SUMMARY.md) — concise project summary.
- [`SUBMISSION_INVENTORY.md`](SUBMISSION_INVENTORY.md) — file inventory,
  external runtime outputs, validation evidence, and proposed Git details.
- [`READINESS.md`](READINESS.md) — final readiness verification and interactive
  control checks.
- [`phase-3/README.md`](phase-3/README.md) — integrated data model and
  validation.
- [`phase-4/README.md`](phase-4/README.md) — analytical metrics and soil
  intelligence.
- [`phase-5/README.md`](phase-5/README.md) — legacy dashboard and NDVI audit.
- [`phase-6/README.md`](phase-6/README.md) — corrected Sentinel-2 outputs,
  before/after statistics, `ia-r8` findings, and presentation fixes.
- `my-farm-advisor/row-crop-dashboard/` — workflow code, configuration, tests,
  and documentation.
