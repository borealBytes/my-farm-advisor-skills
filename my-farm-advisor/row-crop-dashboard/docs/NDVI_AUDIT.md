# NDVI Scaling Audit — Sentinel-2 vs Landsat Peak NDVI

## Purpose and status

Phase 4 reported a large difference between the 5-year mean observed peak NDVI
from Sentinel-2 (**0.6733**) and Landsat (**0.9019**). Before displaying Landsat
NDVI in the Phase 5 dashboard, this audit investigated scaling, masking,
valid-pixel calculations, and seasonal filtering across all **863** Phase 3
NDVI observations (450 Sentinel-2 + 413 Landsat).

**Audit status:** `verified_scaling_artifact_in_sentinel_2`

**Conclusion:** Landsat scaling, QA masking, valid-pixel filtering, and
seasonal filtering are correct. Sentinel-2 L2A scenes from processing baseline
**04.00** (effective **2022-01-25**) carry a **`BOA_ADD_OFFSET = -1000` DN**
offset that was not applied when the preserved Phase 3 Sentinel NDVI rasters
were generated. Applying the `-1000` DN offset raises the Sentinel-2 5-year
mean peak NDVI from **0.6733** to **0.8751**, close to Landsat's **0.9019**.
No Phase 3 or Phase 4 runtime output was modified; the dashboard surfaces this
explicit caveat and keeps Sentinel-2 and Landsat strictly separate.

## Evidence

### Observation-level recomputation

Every Phase 3 NDVI observation was recomputed from the field-masked Sentinel-2
and Landsat GeoTIFFs and compared with `ndvi_observations.csv`:

- Sentinel-2: 450 observations; maximum absolute difference between recomputed
  raw mean NDVI and integrated `mean_ndvi` = **5.0e-7**.
- Landsat: 413 observations; maximum absolute difference = **5.1e-7**.
- Recompute therefore reproduces the validated Phase 3/4 values; the sensor
  difference is not a join, aggregation, or rounding error.

### 5-year field-year peak NDVI

Peaks use eligible in-season observations only (`in_growing_season == true`
and `quality_flag == "ok"`, actual scene dates **Apr 1–Sep 30**).

| Series | Field-years | Mean peak NDVI |
| --- | ---: | ---: |
| Sentinel-2 reported (preserved Phase 3/4) | 50 | **0.6733** |
| Sentinel-2 with `-1000` DN offset applied (audit only) | 50 | **0.8751** |
| Landsat reported (verified) | 45 (9 fields; `ia-r8` missing) | **0.9019** |

Sentinel-2 by year (field-year mean peak NDVI):

| Year | Reported raw | Offset-corrected | Note |
| ---: | ---: | ---: | --- |
| 2021 | **0.8825** | **0.8825** | Pre-baseline 04.00; unaffected |
| 2022 | 0.6448 | 0.8988 | Post-2022-01-25 bias |
| 2023 | 0.6141 | 0.8668 | Post-2022-01-25 bias |
| 2024 | 0.5761 | 0.8186 | Post-2022-01-25 bias |
| 2025 | 0.6490 | 0.9087 | Post-2022-01-25 bias |

Aggregate 2022–2025 Sentinel-2 mean peak: **0.6210** reported vs **0.8732**
offset-corrected.

### Same-date Sentinel-2 vs Landsat overlap

Eligible in-season observations on the same field and date:

| Year | Same-date rows | Landsat − Sentinel reported | Landsat − Sentinel offset-corrected |
| ---: | ---: | ---: | ---: |
| 2021 | 26 | 0.0247 | 0.0247 |
| 2023 | 13 | 0.1468 | 0.0250 |
| 2024 | 7 | 0.1141 | 0.0402 |

In 2021 (before baseline 04.00) the sensors already agree closely. In 2023 and
2024 the reported gap is large and collapses toward the 2021 level once the
`-1000` DN offset is applied. This is direct same-date evidence that the
difference is a Sentinel-2 scaling artifact, not a vegetation or sensor-mix
difference.

### Valid-pixel, cloud, and seasonal checks

Eligible in-season observations only:

| Check | Sentinel-2 | Landsat |
| --- | ---: | ---: |
| Eligible observations / field-years | 282 / 50 | 219 / 45 |
| Minimum valid-pixel fraction | 0.8174 | 0.8228 |
| Mean valid-pixel fraction | 0.9923 | 0.9165 |
| Mean cloud fraction | 0.0032 | 0.0826 |
| Maximum scaled negative-red fraction | 0.0000 | 0.0039 |

All eligible observations meet the minimum **0.80** valid-pixel fraction
(valid pixels finite in `[-1, 1]`) and fall on actual scene dates between
Apr 1 and Sep 30. Non-`ok` scenes (`low_valid_fraction`, `no_valid_pixels`) and
outside-season scenes are retained as explicit flags and excluded from peaks
and trends; they are never zero-filled or interpolated. `ia-r8` has no
eligible in-season Landsat observations in any year (2021–2025) and remains
explicitly missing.

## Root cause

Sentinel-2 L2A processing baseline **04.00** (effective **2022-01-25**) adds
+1000 DN to bottom-of-atmosphere reflectance bands and publishes
`BOA_ADD_OFFSET = -1000`. Correct Sentinel-2 reflectance scaling subtracts the
offset before dividing by 10,000. The preserved Phase 3
`compute_sentinel_ndvi` path uses raw red/NIR DN without applying `-1000`, which
inflates both red and NIR relative to true reflectance and depresses NDVI for
post-2022 scenes. 2021 scenes predate baseline 04.00 and are unaffected.

Landsat Collection 2 scaling uses the approved scale factor **0.0000275** and
offset **-0.2**, with `QA_PIXEL` masking bits 1–5; the audit confirmed these
are applied correctly and that Landsat magnitudes are trustworthy.

## Preservation decision and dashboard treatment

- **No Phase 3 integrated or Phase 4 analytical runtime output was modified**;
  all 42 approved runtime files remain byte-identical. No Phase 3 pipeline
  code was changed in this phase, and existing outputs are not modified.
- **No Phase 3 runtime output or prior assignment artifact is rewritten**, and
  no Phase 3 runtime output is modified. Sentinel-2 values are displayed
  exactly as validated, with an explicit "scaling audit" caveat stating that
  2022–2025 Sentinel-2 magnitudes are biased low.
- **Landsat results are displayed after this audit is documented**, with the
  verified scaling/masking/seasonal checks stated in the UI and
  `docs/DASHBOARD.md`.
- Sentinel-2 and Landsat remain strictly separate in charts, tables, map
  layers, summaries, and benchmarks. No combined or interpolated NDVI index is
  produced. Users must not interpret the raw sensor peak difference as a
  vegetation difference or compare Sentinel-2 magnitudes directly with
  Landsat.

## Phase 6 metadata-verified correction (versioned outputs)

Phase 6 implements the correction approved from this audit without modifying any
original raster, Phase 2 baseline file, prior assignment output, or validated
Phase 3/4 runtime output. Corrected outputs are written separately to
`derived/integrated-v2` and `derived/analytics-v2`.

- **Metadata verification:** source scene metadata for all **62** unique
  Sentinel-2 scenes was cross-checked (Planetary Computer STAC and
  `MTD_MSIL2A.xml`) and captured offline in
  `config/sentinel2_scene_metadata.json` (SHA-256
  `c3e66647e78a6d59c678b3ae158e78d59597307281f75b8a35942b800d79de52`).
  Baselines `02.12` (5 scenes) and `03.00` (5) are pre-offset; baselines
  `04.00` (10), `05.09` (11), `05.10` (10), and `05.11` (21) declare
  `BOA_ADD_OFFSET = -1000 DN` for B04 red and B08 NIR. Quantification is
  `10000` for every scene.
- **Correction rule:** raw red/NIR/SCL rasters from the manifests are read;
  raw rasters are rejected if they carry nonzero scale/offset tags or
  non-integer DN (double-correction guard). Red and NIR must share CRS, shape,
  and transform; SCL is the documented coarser grid, reprojected to the red/NIR
  grid with nearest-neighbor and masked for SCL classes `3, 8, 9, 10, 11`.
  `-1000 DN` is applied once to red and NIR only where metadata baseline is
  `>= 04.00`; corrected red/NIR must be positive and NDVI finite in `[-1, 1]`
  with minimum valid-pixel fraction `0.80`.
- **Before/after 5-year field-year mean peak Sentinel-2 NDVI:** **0.6733**
  preserved Phase 3/4 reported to **0.875092** corrected Phase 6. By period:
  2021 (pre-04.00) is unchanged at **0.882534**; 2022–2025 rises from
  **0.621007** to **0.873231**. Eligible Sentinel-2 observations remain
  **282** across **50** field-years and **450** total rows (62 scenes: 52
  offset-applied, 10 no-offset); Landsat remains unchanged at **0.901882**
  (413 total rows, 219 eligible, 45 field-years, `ia-r8` missing all years).
- **Provenance:** every Phase 6 NDVI observation row records processing
  baseline, BOA quantification, red/NIR `BOA_ADD_OFFSET`, offset-applied flag,
  correction method, uncorrected mean NDVI, and source red/NIR/SCL paths. Both
  `derived/integrated-v2/data_coverage_manifest.json` (schema `2.0`, validation
  `18/18`) and `derived/analytics-v2/analytics_manifest.json` (schema `2.0`,
  validation `11/11`) carry the `sentinel2_correction` provenance block; the
  integrated and analytics validation reports each record deterministic
  reproducibility and preservation checks.

### `ia-r8` 2024 residual investigation

After verified offset correction, all **9** original Sentinel-2 observations
for `ia-r8` in 2024 are retained with no removals or interpolation:

- Eligible in-season (`quality_flag = ok`, Apr 1–Sep 30): **2024-04-15
  0.171340**, **2024-05-23 0.189130**, and **2024-06-09 0.229933** (observed
  peak; raw values were 0.109526, 0.113021, and 0.143390).
- Low-valid in-season scenes are retained with explicit flags: 2024-07-27
  **0.725946**, 2024-08-01 **0.819600**, and 2024-09-30 **0.382124**.
- Out-of-season scenes are retained and excluded from peaks/trends:
  2024-03-09 **0.191986**, 2024-10-27 **0.210447**, and 2024-11-01
  **0.209174**.
- The corrected `ia-r8` 2024 peak (**0.2299**) remains far below the other nine
  2024 fields (**0.850611–0.912910**). The data do not support forcing an
  explanation, dropping valid unusual observations, or treating corrected
  NDVI as a yield/management/causal/risk signal. `ia-r8` Landsat remains
  explicitly missing in all years.

Full evidence: `reports/final-project/phase-6/ia_r8_2024_investigation.json`
and `reports/final-project/phase-6/reproducibility.md`.

## Implementation references

- Audit metadata surfaced by the app:
  `src/row_crop_dashboard/dashboard_data.py` (`NDVI_SCALING_AUDIT`; Phase 6
  mode selects `PHASE6_NDVI_AUDIT` via `ndvi_audit_for_data`)
- Phase 6 corrected pipeline: `src/row_crop_dashboard/satellite.py`,
  `integrate.py`, `config.py`, `loaders.py`, `analytics_build.py`,
  `analytics_validation.py`, `validation.py`; configuration:
  `config/story_east_phase6.json` and
  `config/sentinel2_scene_metadata.json`
- UI callout and sensor-separated views: `app.py` (NDVI & Vegetation tab)
- Validation checks: `src/row_crop_dashboard/dashboard_validation.py`
  (`ndvi_sensor_separation_and_scaling_audit`)
- Unit tests: `tests/test_dashboard.py`
- Phase 3/4 definitions: `docs/DATA_DICTIONARY.md`, `docs/ANALYTICS.md`
