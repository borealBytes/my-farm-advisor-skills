# Plotly Interactive Dashboard

An opt-in, interactive companion to the My Farm Advisor EDA outputs. One Python
run reads data the static subskills already wrote, renders three dashboards as
self-contained Plotly HTML pages, and links them from the grower dashboard hub.
It does not replace the static PNG/PDF artifacts; those stay the canonical
deliverables.

## Why this exists

The Assignment 1-3 dashboards are static by design: the grower maps are Leaflet
HTML, and the field EDA, field-season, and phenology outputs are matplotlib PNGs
(and a reportlab PDF). This subskill adds interactive, hoverable versions beside
them without changing those contracts. Plotly is a poor fit for tiled web maps,
so the Assignment 1 grower maps stay Leaflet and this skill adds a Plotly
centroid map of the same fields instead.

## Pages

| Page | View | Static sibling |
| --- | --- | --- |
| `interactive_field_eda.html` | Field EDA (boundaries, CDL, weather) + centroid map | [../field-eda/README.md](../field-eda/README.md) |
| `interactive_field_season.html` | One field-year NDVI + weather, shared axis | [../field-season-dashboard/README.md](../field-season-dashboard/README.md) |
| `interactive_phenology.html` | NDVI phenology across field-years | [../ndvi-phenology-eda/README.md](../ndvi-phenology-eda/README.md) |
| `index.html` | Landing page linking the three interactive views | — |

Every page inlines the Plotly.js bundle (~4.8 MB), so each HTML file is a few
megabytes but also self-contained: it needs no CDN and can be served privately.

## Inputs

Read from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`, never downloaded here:

- `eda/field-eda/output/<run-name>/` — `field_metrics.csv`,
  `analysis_weather_crop_link.csv`, `analysis_cdl_transitions.csv` (the static
  field EDA outputs). Override with `--field-eda-dir`.
- `eda/ndvi-phenology-eda/output/<run-name>/` — `field_phenology_metrics.csv`,
  `seasonal_series.csv` (the static phenology outputs). Override with
  `--phenology-dir`.
- `growers/<grower>/farms/<farm>/` — the boundary, NDVI scenes, daily weather,
  and CDL join the static field-season dashboard uses. The seed uses
  `il-grower` / `il-1` / 2023.

Run the static `field-eda` and `ndvi-phenology-eda` generators first so their
CSVs exist. The field-season view re-derives from the canonical tree and needs
no prior run.

## Outputs

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/plotly-interactive-dashboard/output/<run-name>/
```

| Artifact | Kind | Story |
| --- | --- | --- |
| `interactive_field_eda.html` | page | Field EDA comparison plus a Plotly centroid map of the same fields. |
| `interactive_field_season.html` | page | One field-year NDVI + weather on one shared Mar 1 – Nov 30 axis. |
| `interactive_phenology.html` | page | Phenology across field-years (scatter, boxes, seasonal curves). |
| `index.html` | page | Landing page linking the three interactive views. |
| `manifest.json` | manifest | Parameters, inputs, artifacts, caveats. |

All outputs are runtime artifacts and stay out of Git.

## Usage

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd my-farm-advisor/data-pipeline
./scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  src/scripts/reporting/generate_interactive_dashboard.py \
  --run-name assignment-3 --grower il-grower --field il-1 --year 2023 \
  --share-dir "${DATA_PIPELINE_DATA_ROOT}/dashboard-share/interactive"
```

`--views` selects which pages to build (`field-eda`, `field-season`,
`phenology`; default all). `--share-dir` copies the four HTML pages into the
given directory — for the grower hub, that is
`dashboard-share/interactive/`, which `dashboard-share/index.html` links to.

The generator prints a JSON summary with the output directory, the share
directory, and the files written.

## Linking the hub

`dashboard-share/index.html` carries an **Interactive dashboards (Plotly)**
section linking the three interactive pages and their index. The shared pages
live under `dashboard-share/interactive/`; the hub links to
`interactive/interactive_field_season.html`,
`interactive/interactive_field_eda.html`,
`interactive/interactive_phenology.html`, and `interactive/index.html`. The
static grower maps and farm reports stay where they are.

## Verify

```bash
OUT="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/plotly-interactive-dashboard/output/assignment-3"
ls -1 "$OUT" | wc -l          # 5 files: 4 HTML + manifest.json
grep -c 'Plotly.newPlot' "$OUT/interactive_field_season.html"   # 1 figure
python3 -m json.tool "$OUT/manifest.json" >/dev/null && echo ok
```

A repeated run with identical inputs produces byte-identical HTML.

## Known Limits

- Static-output replacement is out of scope; the PNG/PDF artifacts remain canonical.
- The pages are several megabytes each because Plotly.js is inlined; serve them, do not email them.
- The centroid map is schematic (field centroids on a country outline), not a tiled basemap.
- Field EDA and phenology statistics keep their static caveats — small samples, pooled weather cells, and non-significant corn/soybean differences.
- Plotly requires a browser with JavaScript enabled.

## See Also

- [SKILL.md](SKILL.md) — routing entrypoint.
- [GUIDE.md](GUIDE.md) — panel catalogue, Plotly choices, determinism, troubleshooting.
- [INDEX.md](INDEX.md) — file-level navigation.
- [PROVENANCE.md](PROVENANCE.md) — sources, licences, and policy.
- [`../../data-pipeline/src/scripts/lib/ndvi_season.py`](../../data-pipeline/src/scripts/lib/ndvi_season.py) — the shared NDVI/weather helpers.
