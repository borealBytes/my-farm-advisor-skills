# Final Project Readiness Verification

Readiness date: **2026-12-22**

Branch: `final-project-dashboard`

Status: **Approved for final GitHub publication** (PR not merged; reviewer runtime package published as a GitHub Release asset)

## 1. Interactive dashboard verification

Verified against the Phase 6 corrected-mode runtime (`DASHBOARD_DATA_VERSION=phase6`)
and the legacy default via Streamlit `AppTest`, unit tests, and the dashboard
validation suite.

| Interaction | Verified behavior | Evidence |
| --- | --- | --- |
| Field filter | `All fields` and each `ia-r1`–`ia-r10` filter scope overview, weather, NDVI, soil, and coverage views; `ia-r8` / 2024 shows crop Soybeans, Sentinel-2 peak `0.230`, Landsat `Missing` | `tests/test_dashboard.py` AppTests, `dashboard_scope_and_filters`, Phase 6 `streamlit_app_smoke_and_interactions` |
| Year filter | All years and 2021–2025 filter annual views; crop/weather/NDVI update while static soil values remain unchanged | AppTests and `soil_static_source_separation_and_drainage` |
| Map layer selection | All **11** layers (crop, size, Sentinel-2/Landsat NDVI, 4 SSURGO, 3 SoilGrids) select and render with legends, units, static notes, and missing-field warnings | `interactive_map_layers_and_missing_data`, map builder tests |
| Map focus and polygon selection | Focus selector zooms/emphasizes the chosen field (`layout.map.zoom = 12.4`) and shows detail metrics; all 10 boundaries stay visible; Landsat all-fields view warns for `ia-r8`; native Plotly click handler reads `event.selection.points` into the detail card | AppTests (`Focus field on map` = `ia-r8` under 2024 corrected view yields `Selected map value` = `0.230 (peak 2024-06-09)`), `map_figure` tests, validation |
| Sensor switching | Radio options are exactly `Sentinel-2` and `Landsat`; switching shows only the selected sensor metrics/views; `ia-r8` Landsat remains `Missing`; no combined NDVI index exists | Legacy/Phase 6 AppTests, `ndvi_sensor_separation_and_scaling_audit` |
| Soil property selection | SSURGO selector exposes 8 properties (default pH 1:1 water); SoilGrids 0–30 cm selector exposes 9 properties (default clay); selecting `clay` / `soil_organic_carbon` updates charts/tables without errors; SoilGrids AWC is not offered | AppTests, `soil_static_source_separation_and_drainage`, chart tests |
| Corrected-mode data propagation | Only `derived/integrated-v2` and `derived/analytics-v2` are loaded; cache is version-separated; corrected Sentinel-2 values propagate consistently; legacy mode still shows `0.673313` Sentinel-2 | `phase6_versioned_data_paths_cache_and_provenance`, `phase6_corrected_sentinel2_statistics_and_ia_r8_investigation`, unit tests |

## 2. Corrected Phase 6 consistency confirmation

- Phase 6 dashboard reads only `derived/integrated-v2/` (10 files) and
  `derived/analytics-v2/` (32 files); the legacy paths are never mixed into
  Phase 6 mode.
- `sentinel2_correction` provenance is required in the integrated manifest and
  propagated into observations, maps, charts, metrics, tables, summaries,
  benchmarks, insights, and provenance views.
- Corrected Sentinel-2 5-year mean peak is **0.875092** (preserved Phase 3/4:
  **0.673313**); 2021 is unchanged at **0.882534**; 2022–2025 is **0.873231**
  (from **0.621007**); Landsat remains unchanged and separate at **0.901882**.
- `ia-r8` 2024 retains all 9 observations with eligible corrected peak
  **0.229933** on 2024-06-09 versus **0.850611–0.912910** for the other nine
  2024 fields; Landsat remains explicitly missing.
- No runtime input or validated dataset was modified by readiness checks.

## 3. External reviewer reproducibility verification

The runtime tree is outside Git and is the only external dependency. The
current workspace runtime is `/home/coder/my-farm-advisor-runtime`; an external
reviewer must be given read access to an equivalent runtime root and set
`DATA_PIPELINE_DATA_ROOT`.

**Published portable package:**
https://github.com/KwakuAnim123/my-farm-advisor-skills/releases/tag/final-project-runtime-v1
— asset `story-east-farm-phase6-runtime-v2.tar.gz` (1,059,199 bytes,
SHA-256 `e605a41747ba2ec9823a282c2ad290b4b163fbc1f0ab8bc5c797482e1e40a7ac`)
plus `.sha256`. It contains the same 42 v2 runtime files plus `README.md`
(setup/launch instructions), `manifest.json`, and `SHA256SUMS`; the downloaded
archive checksum was re-verified after upload. Contents were scanned and
confirmed free of credentials, tokens, passwords, private keys, email
addresses, and unnecessary raw data. Instructor access steps are in
[`README.md`](README.md#published-reviewer-runtime-package).

**Portable Phase 6 launch bundle verified:** a temporary runtime containing only
the two versioned directories:

```text
data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/integrated-v2/
data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/analytics-v2/
```

(42 files, 7.7 MB) was created under `/tmp/opencode/reviewer-runtime`. Running
the dashboard against that minimal runtime in Phase 6 mode rendered all six tabs
without exceptions or errors and showed `Total acreage: 3,178.5 ac`,
`Sentinel-2 mean peak NDVI: 0.875`, and `Phase 6 validation: Passed`.

The full runtime tree is required only for rebuilding v2 outputs from raw inputs
and for full baseline preservation validation:

- Farm tree: about **654 MB** (raw Sentinel-2/Landsat rasters and manifests,
  weather, soil, crop, boundaries, prior assignment artifacts, legacy and v2
  derived outputs).
- Shared tree: about **8.4 GB** (shared datasets used by the wider pipeline).
- Phase 2 baseline manifest plus preserved files: **10,584 files**, about
  **10.35 GB** in total; baseline manifest SHA-256
  `67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`.
- No credentials or paid accounts are required to launch the prebuilt
  dashboard. Public data-provider network access would be needed only to
  recreate original inputs from scratch, which is outside this submission.
- Exact commands for validation, deterministic rebuild, and snapshot integrity
  are in [`README.md`](README.md) and
  [`phase-6/reproducibility.md`](phase-6/reproducibility.md).

## 4. Git status, changed files, and repository hygiene

- `git status --short`: modified tracked `README.md` (final-project section
  appended); untracked `my-farm-advisor/row-crop-dashboard/` and
  `reports/final-project/`.
- No prior assignment files or validated runtime/baseline files are modified
  in Git.
- Repository deliverables contain no generated runtime data, downloaded
  rasters, `data/` directories, or files over 1 MB; all files are text/code/
  JSON reports. No `__pycache__` or `.pyc` exists under
  `my-farm-advisor/row-crop-dashboard/` or `reports/final-project/`; dashboard
  and report tests run with `PYTHONDONTWRITEBYTECODE=1`.
- Preservation checks confirm prior assignment artifacts (including Assignment
  3 `ia-r3` dashboards) and all 10,584 Phase 2 baseline files remain unchanged.

## 5. Final validation results

| Validation | Result |
| --- | --- |
| Repository validation (`./scripts/validate.sh`) | **PASS** (44 pass, 0 warn, 0 fail) |
| Unit and AppTest suite (`unittest discover`, 68 tests) | **PASS 68/68** |
| Phase 6 dashboard (`validate_dashboard.py --config story_east_phase6.json --hash-all-baseline`) | **PASS 14/14** |
| Legacy dashboard regression (`--hash-all-baseline`, report in `/tmp/opencode`) | **PASS 11/11** |
| Phase 6 integrated v2 (recorded validation report) | **PASS 18/18** |
| Phase 6 analytics v2 (recorded validation report) | **PASS 11/11** |

Phase 6 dashboard validation re-verified all 42 v2 output hashes, all 42
legacy output hashes, 10,584 baseline files (0 changed, 0 missing), 84 approved
new runtime files, 0 unexpected runtime files, AppTest interactions, and
read-only behavior. Permanent report:
[`phase-6/validation_summary.json`](phase-6/validation_summary.json).

## 6. Preview

- Phase 6 preview process is running with `DASHBOARD_DATA_VERSION=phase6` on
  port 8501; local health endpoint returns `ok`.
- Preview URL:
  https://8501--main--elvtr-assignment-1--skoanim.fieldscopelab.com/
