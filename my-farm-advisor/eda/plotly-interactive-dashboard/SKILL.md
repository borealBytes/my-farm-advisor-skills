---
name: plotly-interactive-dashboard
description: >
  Interactive Plotly companion to the My Farm Advisor EDA outputs. Use when a
  request needs the Assignment 1-3 dashboards (field EDA, field-season dashboard,
  NDVI phenology) as interactive, self-contained HTML pages rather than static
  PNG/PDF artifacts. Reads the outputs the static subskills already wrote; no
  new downloads and no change to the static deliverables.
license: Apache-2.0
metadata:
  author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  version: "0.1.0"
  skill-author: Clayton Young / Superior Byte Works, LLC (@borealBytes)
  skill-version: "0.1.0"
---

# Plotly Interactive Dashboard

Use this nested EDA subskill to render the My Farm Advisor EDA dashboards as
interactive, self-contained Plotly HTML pages. It is an opt-in companion to the
static subskills: it does not replace their PNG/PDF outputs, it adds interactive
versions beside them and links them from the dashboard hub.

## Start Here

- Read [README.md](README.md) for the overview, inputs, outputs, and the pages produced.
- Read [GUIDE.md](GUIDE.md) for the panel catalogue, Plotly choices, determinism, and troubleshooting.
- Read [INDEX.md](INDEX.md) for file-level navigation.
- Read [PROVENANCE.md](PROVENANCE.md) before changing inputs, sources, or the palette.
- Open [`../../data-pipeline/src/scripts/reporting/generate_interactive_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_interactive_dashboard.py) for the generator.

## When To Use

Use this subskill when a request asks for:

- the Assignment 2 field EDA (boundaries, CDL, weather) as interactive Plotly figures, plus a Plotly centroid map of the same fields;
- the Assignment 3 single field-year season dashboard as one interactive shared-axis figure;
- the Assignment 3 NDVI phenology comparison across field-years as interactive figures;
- a self-contained interactive HTML page that can be served privately, with no CDN and no report/PDF rebuild.

Do not use it for: replacing the static PNG/PDF artifacts; re-downloading or
re-computing data; tiled basemap imagery (use
[`../../data-pipeline/grower-web-map/SKILL.md`](../../data-pipeline/grower-web-map/SKILL.md)
for the Leaflet grower maps); or a live server (use a separate app, not this
subskill).

## What It Renders

| View | Source | Static sibling |
| --- | --- | --- |
| `interactive_field_eda.html` | Assignment 2 CSVs + field centroids | [../field-eda/SKILL.md](../field-eda/SKILL.md) |
| `interactive_field_season.html` | NDVI scenes + daily weather (re-derived) | [../field-season-dashboard/SKILL.md](../field-season-dashboard/SKILL.md) |
| `interactive_phenology.html` | Assignment 3 phenology CSVs | [../ndvi-phenology-eda/SKILL.md](../ndvi-phenology-eda/SKILL.md) |

## Runtime Contract

- `DATA_PIPELINE_DATA_ROOT` is required, absolute, and outside this repository.
- The field-EDA and phenology views read the CSVs the static generators already
  wrote under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-eda/output/<run-name>/` and
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/`.
  Run those generators first (or pass `--field-eda-dir` / `--phenology-dir`).
- The field-season view re-derives its data from the canonical runtime tree, the
  same inputs the static dashboard uses.
- Run the generator from the installed runtime copy, not from this checkout:
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python ${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_interactive_dashboard.py ...`
- Refresh the runtime source after editing the generator:
  `./data-pipeline/scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none`.

## Output

Everything lands under:

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/plotly-interactive-dashboard/output/<run-name>/
```

It writes `interactive_field_eda.html`, `interactive_field_season.html`,
`interactive_phenology.html`, `index.html`, and `manifest.json`. Each HTML page
inlines the Plotly.js bundle, so it is self-contained and works without a CDN.
Pass `--share-dir` to also copy the pages into a dashboard-share folder.

## Command

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  src/scripts/reporting/generate_interactive_dashboard.py \
  --run-name assignment-3 --grower il-grower --field il-1 --year 2023 \
  --share-dir "${DATA_PIPELINE_DATA_ROOT}/dashboard-share/interactive"
```

## Story Contract

The interactive pages must show what the data supports, matching the static
outputs. Keep the shared caveats: sparse, cloud-screened scenes make season
dates uncertain; NDVI is a greenness index; corn and soybean phenology are not
significantly different in this sample; the centroid map is schematic, not a
tiled basemap.

## Related

- [../INDEX.md](../INDEX.md) — EDA subtree index.
- [../field-eda/SKILL.md](../field-eda/SKILL.md) — the boundary/CDL/weather EDA the field view mirrors.
- [../field-season-dashboard/SKILL.md](../field-season-dashboard/SKILL.md) — the static single field-year dashboard.
- [../ndvi-phenology-eda/SKILL.md](../ndvi-phenology-eda/SKILL.md) — the static multi-field phenology EDA.
- [../../data-pipeline/README.md](../../data-pipeline/README.md) — runtime setup and pipeline commands.
