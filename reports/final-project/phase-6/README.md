# Final Project — Phase 6: Metadata-Verified Sentinel-2 Correction and Dashboard Improvements

## Scope and status

- **Branch:** `final-project-dashboard` (Phase 6 work uncommitted and unpushed,
  awaiting visual review and approval)
- **Grower / farm:** `ia-story-grower` / `story-east-farm` (Story County,
  Iowa; display label `Story East Farm`)
- **Coverage:** exact **10 fields** (`ia-r1`–`ia-r10`), **5 years**
  (2021–2025), exact **50 unique field-years**
- **Goal:** recompute Sentinel-2 `BOA_ADD_OFFSET` NDVI from original raw bands
  into separately versioned outputs, investigate the low `ia-r8` 2024 Sentinel
  trajectory, propagate corrected values consistently through analytics and
  dashboard, and apply dashboard presentation/readability fixes
- **Status:** Phase 6 outputs written to `derived/integrated-v2` and
  `derived/analytics-v2`; integrated validation **18/18 PASS** with
  reproducibility and preservation; analytics validation **11/11 PASS** with
  reproducibility, correction consistency, and preservation; dashboard
  validation and repository validation results are recorded in
  [`validation_report.md`](validation_report.md)
- **Not in this phase:** no commit, push, merge, or PR; no changes to original
  rasters, Phase 2 baseline, prior assignment outputs, or validated Phase 3/4
  runtime outputs; no yield/management/causal/risk/soil-score claims

## What changed

### Corrected Sentinel-2 outputs (separate versioned directories)

- **Opt-in Phase 6 configuration:** `config/story_east_phase6.json` with
  `sentinel2_correction.enabled = true`, metadata snapshot
  `config/sentinel2_scene_metadata.json` (62 scenes, SHA-256
  `c3e66647e78a6d59c678b3ae158e78d59597307281f75b8a35942b800d79de52`), and
  output directories `derived/integrated-v2` / `derived/analytics-v2`.
  `scope.approved_new_output_prefixes` covers all four approved prefixes
  (`derived/integrated`, `derived/analytics`, `derived/integrated-v2`,
  `derived/analytics-v2`). Legacy Phase 3/4 configs, defaults, paths, tests,
  and validation behavior remain intact.
- **Metadata verification before correction:** all 62 unique Sentinel-2 scenes
  were verified against source scene metadata (Planetary Computer STAC
  cross-checked with `MTD_MSIL2A.xml`). Baselines `02.12` (5 scenes) and
  `03.00` (5) have no offset; baselines `04.00` (10), `05.09` (11), `05.10`
  (10), and `05.11` (21) declare `BOA_ADD_OFFSET = -1000 DN` for B04 red and
  B08 NIR. Quantification is `10000` for all scenes.
- **Correction path:** original manifest raw red/NIR/SCL rasters are read
  read-only. Red/NIR share CRS, shape, and transform; coarser SCL is
  reprojected to the red/NIR grid with nearest-neighbor and masked for SCL
  classes `3, 8, 9, 10, 11`. Raw rasters are rejected if they carry nonzero
  scale/offset tags or non-integer DN (double-correction guard). `-1000 DN` is
  applied once to red/NIR only for metadata baseline `>= 04.00`. Corrected
  red/NIR must be positive, NDVI finite in `[-1, 1]`, valid-pixel fraction
  `>= 0.80`; peaks/trends use eligible Apr 1–Sep 30 observations with actual
  scene dates. No interpolation or zero filling.
- **Provenance:** Phase 6 NDVI observations record processing baseline, BOA
  quantification, red/NIR offsets, offset-applied flag, correction method,
  uncorrected mean NDVI, and source red/NIR/SCL paths. Both v2 manifests
  (schema `2.0`) carry the complete `sentinel2_correction` provenance block,
  statistics, preservation, and validation records.

### Before/after Sentinel-2 NDVI statistics

| Metric | Preserved Phase 3/4 raw | Phase 6 corrected |
| --- | ---: | ---: |
| Sentinel-2 5-year field-year mean peak NDVI | 0.673313 | **0.875092** |
| Sentinel-2 2021 (pre-04.00) mean peak | 0.882534 | **0.882534** (unchanged) |
| Sentinel-2 2022–2025 mean peak | 0.621007 | **0.873231** |
| Landsat 5-year mean peak NDVI | 0.901882 | **0.901882** (unchanged, separate) |
| Sentinel-2 eligible field-years / observations | 50 / 282 | **50 / 282** |
| Sentinel-2 total observation rows / scenes | 450 / 62 | **450 / 62** |
| Offset-applied / no-offset scenes | — | **52 / 10** |
| Landsat eligible field-years / observations | 45 / 219 | **45 / 219** (unchanged) |

### `ia-r8` 2024 investigation

All **9** original Sentinel-2 observations for `ia-r8` in 2024 are retained;
no observations are removed or interpolated and no explanation is forced:

- Eligible in-season corrected means: **2024-04-15 0.171340**,
  **2024-05-23 0.189130**, and **2024-06-09 0.229933** (observed peak; raw
  values 0.109526, 0.113021, 0.143390).
- Retained low-valid in-season scenes (explicitly flagged): 2024-07-27
  **0.725946**, 2024-08-01 **0.819600**, 2024-09-30 **0.382124**.
- Retained out-of-season scenes (excluded from peaks/trends): 2024-03-09
  **0.191986**, 2024-10-27 **0.210447**, 2024-11-01 **0.209174**.
- The corrected 2024 peak remains far below the other nine 2024 fields
  (**0.850611–0.912910**). `ia-r8` Landsat remains explicitly `Missing` for
  2024 and all years.

Machine-readable evidence:
[`ia_r8_2024_investigation.json`](ia_r8_2024_investigation.json).

### Dashboard propagation and presentation fixes

- Phase 6 dashboard mode is opt-in via `data_version` argument or
  `DASHBOARD_DATA_VERSION=phase6` (legacy default unchanged); it loads only
  `derived/integrated-v2` / `derived/analytics-v2`, keys its cache by version,
  requires `sentinel2_correction` provenance, selects `PHASE6_NDVI_AUDIT`, and
  propagates corrected Sentinel-2 values consistently through all metrics,
  charts, maps, tables, summaries, benchmarks, and insights. Landsat remains
  unchanged and strictly separate.
- Presentation fixes: chart title/legend/value-label spacing and padded axes;
  dark high-contrast map boundaries (`#173d20` present, `#556155` missing);
  distinct multi-year weather colors with selected-year outline; simpler
  soil/drainage titles and labels; readable table headings via
  `friendly_table`; validation timestamps truncated to minute-resolution UTC.

## Validation results

- **Integrated v2 pipeline:** PASS **18/18 checks**, 0 failures, with
  deterministic reproducibility and preservation (Phase 2 baseline unchanged;
  baseline file count 10,584; no unexpected files).
- **Analytics v2 pipeline:** PASS **11/11 checks**, 0 failures, with
  deterministic reproducibility, `sentinel2_correction_provenance_consistent`,
  and preservation.
- **Dashboard Phase 6 validation:** PASS **14/14 checks**, 0 failures, with
  versioned-path/cache, correction-provenance, corrected-statistics/`ia-r8`,
  presentation, AppTest, snapshot, and full-baseline preservation checks
  (`--write-snapshot --hash-all-baseline`). Details:
  [`validation_report.md`](validation_report.md) and
  [`validation_summary.json`](validation_summary.json).
- **Legacy regression / unit / repository validation:** legacy dashboard
  **11/11 PASS**, Python unit/AppTest suite **68/68 PASS**, and repository
  `./scripts/validate.sh` **PASS**.
- **Runtime snapshot:** [`runtime_output_hashes.json`](runtime_output_hashes.json)
  records SHA-256 and byte sizes for all **42** Phase 6 outputs (10 integrated
  v2 + 32 analytics v2).
- **Full verification details and commands:**
  [`reproducibility.md`](reproducibility.md).

## Limitations and exclusions

- The `ia-r8` 2024 Sentinel-2 low trajectory persists after correction and is
  retained as an unexplained unusual observation; no causal claim, removal,
  interpolation, or forced explanation is applied.
- Weather is NASA POWER grid-cell data, not field-measured weather.
- Static soil properties are separate from annual observations; SSURGO and
  SoilGrids are never merged; SoilGrids lacks AWC.
- The dashboard is descriptive only: no yield estimates, fertilizer or
  management recommendations, causal claims, agronomic risk classifications,
  or composite soil-health scores.
- No commit, push, merge, or PR was performed; Phase 6 awaits visual review and
  explicit approval.
