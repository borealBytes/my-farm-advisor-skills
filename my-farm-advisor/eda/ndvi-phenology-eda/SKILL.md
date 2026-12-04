---
name: ndvi-phenology-eda
description: >
  Satellite NDVI phenology EDA subskill for My Farm Advisor. Use when a request
  needs a reproducible comparison of per-field satellite greenness — season
  start, peak, season end, season length, and integrated NDVI — across crops,
  fields, years, and growers, delivered as static PNG figures, CSV tables, and
  one manifest. No dashboard and no assembled report.
license: Apache-2.0
metadata:
  author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  version: "0.1.0"
  skill-author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  skill-version: "0.1.0"
---

# NDVI Phenology EDA

Use this nested EDA subskill to compare satellite NDVI phenology across several
growers with one deterministic Python run. It reads the NDVI scenes and derived
tables the pipeline has already written under the canonical runtime tree, derives
per-field seasonal greenness metrics, writes ten static figures, three CSV
tables, and one manifest, and stops there.

## Start Here

- Read [README.md](README.md) for the overview, inputs, outputs, and measured findings.
- Read [GUIDE.md](GUIDE.md) for metric definitions, the figure/table catalogue, flags, and troubleshooting.
- Read [INDEX.md](INDEX.md) for file-level navigation.
- Read [PROVENANCE.md](PROVENANCE.md) before changing inputs, sources, or the crop palette.
- Open [`../../data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py`](../../data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py) for the generator.

## When To Use

Use this subskill when a request asks for:

- a per-field description of the satellite growing season (green-up, peak, senescence);
- a corn-versus-soybean phenology comparison within fields and across growers;
- within-field change over time, across fields within a grower, and across growers;
- a cross-check of Sentinel-2 and Landsat greenness on shared dates;
- a small, reviewable set of static EDA artifacts before a report is written.

Do not use it for: live dashboards; report or HTML assembly; weather, soil, or
terrain analysis; or anything that needs a new data download. The report is a
separate, one-time artifact assembled from these outputs.

## Comparison Axes

Every category covers three axes where the data support it:

| Axis | Phenology | Sensors |
| --- | --- | --- |
| Within a field over time | seasonal curves, small multiples, peak heatmap | — |
| Across fields within a grower | peak, SOS, EOS, season length, integrated NDVI | same-date agreement |
| Across growers | peak and metric distributions | pooled agreement |

## Runtime Contract

- `DATA_PIPELINE_DATA_ROOT` is required, absolute, and outside this repository.
- Inputs are read from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/`:
  - `boundary/field_boundaries.geojson`
  - `fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif`
  - `fields/<field>/derived/tables/ndvi_year_crop_join.csv`
  - `fields/<field>/derived/summaries/ndvi_yearly_summary.json`
- Run the generator from the installed runtime copy, not from this checkout:
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python ${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py ...`
- Refresh the runtime source after editing the generator:
  `./data-pipeline/scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none`.

## Output

Everything lands under:

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/
```

The default run name is `default`; the Assignment 3 run uses `--run-name assignment-3`.
Outputs are runtime artifacts and must not be committed. There is no HTML,
dashboard, or report here by design.

## Command

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  src/scripts/reporting/generate_ndvi_phenology_eda.py \
  --growers il-grower ia-grower \
  --run-name assignment-3
```

`--growers` also sets display order. Without it, every grower is attempted in
directory order; growers and fields without downloaded NDVI scenes are skipped
and recorded as coverage, not as errors.

## Story Contract

Each figure and table must carry an explicit, measured story in `manifest.json`.
Do not describe a difference that the statistics do not support. The current
build deliberately records that:

- corn and soybean peak NDVI, season start/end, season length, and integrated
  NDVI are **not** significantly different in this sample (every Mann–Whitney
  p≥0.41); the visible corn-earlier-green-up pattern is descriptive only;
- only fields with downloaded NDVI scenes are covered, so the six measured
  fields are a data-availability subset, not a representative sample.

## Related

- [../INDEX.md](../INDEX.md) — EDA subtree index.
- [../field-eda/SKILL.md](../field-eda/SKILL.md) — the boundary/CDL/weather sibling EDA the layout follows.
- [../eda-time-series/GUIDE.md](../eda-time-series/GUIDE.md) — seasonal and longitudinal conventions.
- [../../data-pipeline/README.md](../../data-pipeline/README.md) — runtime setup and pipeline commands.
