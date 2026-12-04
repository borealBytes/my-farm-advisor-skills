# NDVI Phenology EDA Guide

This guide documents the workflow, metric definitions, artifact catalogue, flags,
determinism, and troubleshooting for the satellite NDVI phenology EDA subskill.

## Workflow

1. The data pipeline has already downloaded NDVI scenes for at least some fields
   and written each field's `ndvi_year_crop_join.csv` and
   `ndvi_yearly_summary.json`. See
   [`../../data-pipeline/README.md`](../../data-pipeline/README.md).
2. Copy the generator into the runtime source (if it changed) with
   `./scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none`.
3. Run [`../../data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py`](../../data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py)
   from the runtime copy with `DATA_PIPELINE_DATA_ROOT` exported.
4. The generator discovers farms, lists fields from the boundary, reads every
   scene NDVI mean per field/sensor/year, derives per-field-year metrics, writes
   three CSVs, renders ten PNGs, and writes `manifest.json`.
5. Read the manifest first: it records what was read, what was produced, the
   coverage, the statistics behind each story, and the caveats.

There is no report, HTML, or dashboard step by design. A separate, one-time
report can be assembled from these artifacts later.

## Flags

| Flag | Meaning |
| --- | --- |
| `--growers <slug> ...` | Growers to include, in display order. Default is every grower found under the runtime tree. |
| `--years <start> <end>` | Scene years to include. Default `2021 2025`. |
| `--sensors <name> ...` | Sensors to read; a subset of `sentinel landsat`. Default is both. |
| `--run-name <name>` | Output subdirectory under `eda/ndvi-phenology-eda/output/`. Default `default`. |
| `--out-dir <abs>` | Absolute output directory; overrides the runtime default. |
| `--dpi <int>` | PNG resolution. Default `200`. |
| `--data-root <abs>` | Runtime data root; defaults to `$DATA_PIPELINE_DATA_ROOT`. Applied before path helpers import. |

## Input Contract

For each discovered farm the generator reads the boundary GeoJSON to list
fields. For each field it reads the satellite scene tree and the crop join:

```
growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson
growers/<grower>/farms/<farm>/fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif
growers/<grower>/farms/<farm>/fields/<field>/derived/tables/ndvi_year_crop_join.csv
growers/<grower>/farms/<farm>/fields/<field>/derived/summaries/ndvi_yearly_summary.json
```

A farm or field missing scenes is skipped with a coverage note instead of failing
the run. The run stops only if no field anywhere yielded at least one NDVI
observation.

Only downloaded NDVI is read. Water/red/QA bands and the per-field multi-year
`derived/features/*_composite.tif` rasters are not used; the scene NDVI rasters
are the authoritative source for the seasonal series.

## Metric Definitions

Each field-year is built from a pooled series of every Sentinel-2 and Landsat
scene from `--years`, sorted by date. A field-year is scored only if it has at
least `--min-observations` (4) scenes and a large enough amplitude.

- **`n_obs`** — number of scene observations pooled for the field-year.
- **`base_ndvi`** — 10th percentile of the field-year NDVI values; the dormant
  baseline that thresholds are measured from.
- **`peak_ndvi`** — maximum observed NDVI.
- **`peak_doy`** — day of year of the peak.
- **`amplitude`** — `peak_ndvi − base_ndvi`. A field-year needs at least `0.10`
  (set by `MIN_AMPLITUDE`) or it is dropped as too flat.
- **`sos_doy`** — season start: the first date at or before the peak whose NDVI
  reaches `base + 0.20 × amplitude` (`GREENUP_FRACTION`).
- **`eos_doy`** — season end: the last date at or after the peak that still
  reaches the same threshold.
- **`season_length_days`** — `eos_doy − sos_doy` in calendar days.
- **`integrated_ndvi`** — trapezoidal integral of NDVI over `[sos, eos]`, in
  NDVI·days. This is the greenness area of the season, robust to single-scene
  noise.

Constants: `GREENUP_FRACTION = 0.20`, `MIN_AMPLITUDE = 0.10`,
`MIN_OBSERVATIONS = 4`.

## Figure Catalogue

**`fig_ndvi_seasonal_curves.png`** — mean NDVI by day of year (10-day bins),
one panel per crop, with an IQR band across fields/years.

- Story: corn greens up earlier than soybean; both peak near DOY 220.
- Read it as: a descriptive pooled shape, not a test. Binning keeps the sparse
  monthly scenes from drawing a spiky line.

**`fig_ndvi_peak_by_grower.png`** — box plus strip plot of peak NDVI per grower.

- Story: IL median 0.885, IA median 0.879; distributions overlap almost
  completely (overall range 0.644–0.938).
- Read it as: no grower-level peak difference in this sample.

**`fig_ndvi_corn_vs_soybean.png`** — corn vs soybean peak NDVI and integrated
NDVI, with strip plots.

- Story: peak medians 0.885 (corn) vs 0.879 (soy); integrated medians 64.9 vs
  56.8. Neither is significant (p=0.66, p=0.43).
- Read it as: a two-crop descriptive comparison over labeled years only.

**`fig_ndvi_sos_by_crop.png`** / **`fig_ndvi_eos_by_crop.png`** — per-grower
season-start and season-end distributions by crop.

- Story: SOS medians 171 (corn) vs 167 (soy), p=0.41; EOS medians 276 vs 271,
  p=1.0.
- Read it as: no significant timing separation; sparse scenes limit resolution.

**`fig_ndvi_season_length.png`** — per-grower season length by crop.

- Story: corn median 105 days vs soybean 84 days, p=1.0. Grower medians IL 113,
  IA 96.
- Read it as: descriptive; single-scene placement of SOS/EOS dominates the value.

**`fig_ndvi_integrated.png`** — per-grower integrated NDVI by crop.

- Story: corn median 64.9 vs soybean 56.8 NDVI·days, p=0.43.
- Read it as: seasonal greenness area, the least noise-sensitive timing metric.

**`fig_ndvi_field_small_multiples.png`** — per-field scene scatter, sensors
colored, titled by dominant known crop.

- Story: sampling density and gaps per field; IL/IA 1–3 each carry roughly
  13–18 observations per year.
- Read it as: data quality per field, not an inter-field comparison.

**`fig_ndvi_sensor_agreement.png`** — same-date Sentinel-2 vs Landsat NDVI
scatter with the 1:1 line.

- Story: Spearman ρ=0.94 (n=18); Landsat reads systematically higher than
  Sentinel-2.
- Read it as: good rank agreement, sensor-dependent absolute level. Do not mix
  sensors when applying an absolute NDVI threshold.

**`fig_ndvi_field_year_heatmap.png`** — field × year grid of peak NDVI,
2021–2025.

- Story: peak NDVI stays high across fields and years; low cells mark a sparse or
  late-detected year rather than a failed field.
- Read it as: within-field-over-time and across-field view at once.

## Table Schemas

**`seasonal_series.csv`** — one row per field × sensor × scene observation
(442 rows). Columns: `grower`, `farm`, `field_id`, `crop`, `year`, `date`,
`sensor`, `ndvi`.

**`field_phenology_metrics.csv`** — one row per field-year with sufficient
scenes (30 rows). Columns: `grower`, `farm`, `field_id`, `crop`, `year`,
`n_obs`, `base_ndvi`, `peak_ndvi`, `peak_doy`, `sos_doy`, `eos_doy`,
`season_length_days`, `amplitude`, `integrated_ndvi`.

**`analysis_crop_comparison.csv`** — one row per metric with the corn-vs-soybean
Mann–Whitney result: `metric`, `n_corn`, `n_soybean`, `median_corn`,
`median_soybean`, `test`, `statistic`, `p_value`.

## Manifest

`manifest.json` contains:

- `action`, `params` — growers, years, sensors, DPI, and the phenology constants;
- `inputs` — per farm, the boundary path, SHA-256, and field count;
- `growers` — per grower: `fields_with_scenes`, `fields_total`, `fields_measured`;
- `artifacts` — file, category, axis, absolute path;
- `statistics` — fields, field-year metrics, observations, and the crop
  comparison rows;
- `caveats`, `warnings`.

## Determinism

- Fields, scenes, and artifact order are sorted deterministically.
- Crop colors come from a fixed semantic palette, never from a rank-based map.
- `np.random.seed(0)` is set before jittered strip plots.
- The generator has no timestamps; PNGs carry no clock metadata.
- A repeated run with identical inputs produces byte-identical artifacts.

Grower display order follows `--growers`; the default path uses directory order.
The Assignment 3 run uses `il-grower ia-grower`.

## Caveats

- Only fields with downloaded NDVI scenes are included; this is a
  data-availability subset, not a random sample.
- NDVI is a greenness index and saturates over dense canopies.
- Scenes are sparse and cloud-screened upstream, so SOS/EOS and season length
  carry multi-day to weekly uncertainty.
- 2024–2025 crop labels are `Unknown`; the crop comparison uses labeled years.
- Sentinel-2 and Landsat differ in resolution and revisit; absolute levels
  differ even at ρ=0.94.

## Troubleshooting

- **`DATA_PIPELINE_DATA_ROOT is required`** — export it or pass `--data-root`.
- **`no farms found under the runtime growers tree`** — check the path and that
  grower directories contain `farms/` and a boundary GeoJSON.
- **`no NDVI scenes found for the selected growers/years`** — the selected
  growers have no scene NDVI in the year window; widen `--years` or check the
  satellite tree.
- **`no field-year had enough scenes to derive phenology metrics`** — raise
  coverage or lower `MIN_OBSERVATIONS`; sparse years are dropped by design.
- **Missing artifact after a run** — the generator raises with the missing file
  names; check the run log for a render error.
- **A figure looks unchanged after an edit** — the runtime source was not
  refreshed; run `install.sh --force-refresh` and rerun.

## Extending

- **Add a grower**: download NDVI scenes for it upstream, then add its slug to
  `--growers`. Growers without scenes are simply covered as zero in the manifest.
- **Change years or sensors**: pass `--years` / `--sensors`.
- **Change the phenology definition**: adjust `GREENUP_FRACTION`,
  `MIN_AMPLITUDE`, or `MIN_OBSERVATIONS`; the manifest records their values so a
  run is reproducible.
- **Add a figure**: add it to `ARTIFACTS` and render it in `main`; the artifact
  existence check and manifest pick it up automatically.
- **Keep the first build reviewable**: add figures in the same two-category
  structure and give each one a measured story in `ARTIFACTS`.

## See Also

- [README.md](README.md) — overview and findings.
- [INDEX.md](INDEX.md) — file-level navigation.
- [PROVENANCE.md](PROVENANCE.md) — sources and licences.
- [../field-eda/GUIDE.md](../field-eda/GUIDE.md) — the sibling EDA guide style.
