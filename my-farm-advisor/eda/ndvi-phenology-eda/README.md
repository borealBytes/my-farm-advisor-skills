# NDVI Phenology EDA

A reproducible satellite-NDVI phenology EDA for My Farm Advisor. One Python run
reads the per-scene NDVI rasters and derived crop tables the pipeline has already
written, derives per-field seasonal greenness metrics (season start, peak,
season end, season length, amplitude, integrated NDVI), and writes ten static
figures, three CSV tables, and one manifest. The report is a separate, one-time
artifact assembled later; this subskill deliberately stops at reviewable outputs.

The first build covers the Assignment 3 growers that actually have downloaded
NDVI scenes:

| Grower | Farm | County | Fields with scenes | Fields total | Scene years |
| --- | --- | --- | --- | --- | --- |
| `il-grower` | `il-farm` | Iroquois, IL | `il-1`, `il-2`, `il-3` | 10 | 2021–2025 |
| `ia-grower` | `ia-farm` | Kossuth, IA | `ia-1`, `ia-2`, `ia-3` | 10 | 2021–2025 |

`ne-grower` and IL/IA fields 4–10 have no downloaded NDVI scenes (manifests
only), so they are excluded and recorded as coverage in the manifest. This is a
data-availability boundary of the current runtime, not a modelling choice.

## What It Compares

- **Phenology**: seasonal greenness curves, per-field scene scatter, peak NDVI,
  season start (SOS), season end (EOS), season length, and integrated NDVI
  (greenness area), across corn and soybean years and across growers.
- **Sensors**: same-date Sentinel-2 versus Landsat agreement, as a quality check.

Each category covers within-field over time, across fields within a grower, and
across growers where the data support it.

## Inputs

Read from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`, never downloaded here:

- `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson`
- `growers/<grower>/farms/<farm>/fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif`
- `growers/<grower>/farms/<farm>/fields/<field>/derived/tables/ndvi_year_crop_join.csv`
- `growers/<grower>/farms/<farm>/fields/<field>/derived/summaries/ndvi_yearly_summary.json`

The generator reads the boundary GeoJSON for the field list and the NDVI join
table for the year→crop label; it falls back to the yearly summary JSON. It
hashes the boundary for each farm and records paths, row counts, and SHA-256 in
the manifest.

## Outputs

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/
```

| Artifact | Kind | Story |
| --- | --- | --- |
| `fig_ndvi_seasonal_curves.png` | figure | Mean NDVI by day of year (10-day bins), corn vs soybean panels with an IQR band; corn greens up earlier, both peak near mid-season. |
| `fig_ndvi_peak_by_grower.png` | figure | Peak-NDVI distribution per grower; IL median 0.885, IA median 0.879 — essentially overlapping. |
| `fig_ndvi_corn_vs_soybean.png` | figure | Corn vs soybean peak and integrated NDVI; medians 0.885/0.879 and 64.9/56.8, not significant. |
| `fig_ndvi_sos_by_crop.png` | figure | Season start (day of year) by crop and grower; no significant separation. |
| `fig_ndvi_eos_by_crop.png` | figure | Season end (day of year) by crop and grower; no significant separation. |
| `fig_ndvi_season_length.png` | figure | Season length by crop and grower; medians 105 (corn) vs 84 (soy) days, not significant. |
| `fig_ndvi_integrated.png` | figure | Integrated NDVI (NDVI·days) by crop and grower; greenness area over the season. |
| `fig_ndvi_field_small_multiples.png` | figure | Per-field scene scatter by sensor, labelled by dominant known crop; shows sampling density and gaps. |
| `fig_ndvi_sensor_agreement.png` | scatter | Same-date Sentinel-2 vs Landsat NDVI; Spearman ρ=0.94 (n=18), Landsat reads systematically higher. |
| `fig_ndvi_field_year_heatmap.png` | figure | Field × year peak-NDVI grid, 2021–2025. |
| `seasonal_series.csv` | table | One row per field × sensor × scene observation (442 rows). |
| `field_phenology_metrics.csv` | table | One row per field-year with derived phenology metrics (30 rows). |
| `analysis_crop_comparison.csv` | table | Mann–Whitney corn-vs-soybean results for each metric. |
| `manifest.json` | manifest | Parameters, input hashes, artifact catalogue, statistics, caveats. |

All outputs are runtime artifacts and stay out of Git.

## Measured Findings

These are the numbers the manifest and figures encode, not impressions:

- **Coverage is the binding constraint.** Six fields (IL/IA 1–3) carry scenes;
  30 field-years and 442 scene observations feed the metrics. The other 14
  fields and all of `ne-grower` have none.
- **Peak NDVI is nearly identical across the sample.** Overall range 0.644–0.938;
  IL median 0.885, IA median 0.879. Corn median 0.885 vs soybean 0.879.
- **Corn and soybean phenology do not separate in this sample.** Mann–Whitney
  p=0.66 (peak), p=0.43 (integrated), p=0.41 (SOS), p=1.0 (EOS), p=1.0 (season
  length). With 11 corn and 7 soybean field-years, the test is underpowered.
- **The seasonal shape is the clearest signal.** Corn and soybean both green up
  around DOY 160–175 and peak near DOY 220; the descriptive curves differ in
  green-up timing but the metric tests do not confirm it.
- **Sensors agree strongly but not exactly.** Same-date Sentinel-2 vs Landsat
  Spearman ρ=0.94 (n=18), with Landsat reading systematically higher. Treat any
  absolute NDVI threshold as sensor-dependent.

## Usage

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd my-farm-advisor/data-pipeline
./scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  src/scripts/reporting/generate_ndvi_phenology_eda.py \
  --growers il-grower ia-grower \
  --run-name assignment-3
```

The generator prints a JSON summary with each grower's field coverage, the number
of field-year metrics and observations, the output directory, and warnings. It
fails if any listed artifact is missing.

## Verify

```bash
OUT="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/assignment-3"
ls -1 "$OUT" | wc -l          # 14 files: 10 PNG + 3 CSV + manifest.json
python3 -c "import json,sys; m=json.load(open(sys.argv[1])); print(len(m['artifacts']), m['statistics']['fields'], m['statistics']['observations'])" "$OUT/manifest.json"
```

A repeated run with identical inputs produces byte-identical artifacts.

## Known Limits

- The EDA covers only fields with downloaded NDVI scenes; this is a
  data-availability subset, not a representative sample of the grower.
- NDVI relies on a greenness index, not a biophysical crop variable; it saturates
  over dense canopies.
- Scenes are sparse (roughly monthly) and cloud-screened upstream, so season
  start/end dates carry multi-day to weekly uncertainty.
- Crop labels for 2024–2025 fall outside the CDL 2019–2023 window and are
  reported as `Unknown`; the corn-vs-soybean comparison uses labeled years only.
- Sentinel-2 and Landsat have different native resolutions and revisit cycles;
  agreement is good but the absolute levels differ.
- No report, HTML, dashboard, soil, terrain, or weather is produced.

## See Also

- [SKILL.md](SKILL.md) — routing entrypoint.
- [GUIDE.md](GUIDE.md) — metric definitions, catalogue, flags, troubleshooting.
- [INDEX.md](INDEX.md) — file-level navigation.
- [PROVENANCE.md](PROVENANCE.md) — sources, licences, and policy.
- [`../../data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py`](../../data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py) — the generator.
- [../field-eda/README.md](../field-eda/README.md) — the sibling EDA the layout follows.
