# Plotly Interactive Dashboard Provenance

This file records the sources, licences, and policy decisions for the
interactive Plotly dashboard subskill. Generated HTML pages and manifests are
runtime artifacts and stay outside this repository.

## Relationship to the static subskills

This subskill is an **opt-in companion**, not a replacement. It reads data the
static subskills already produced and renders interactive Plotly versions beside
them. It does not change, re-run, or supersede the static PNG/PDF/cSV outputs,
and it does not introduce a new data source:

- **Assignment 1** — grower web maps stay Leaflet
  ([`../../data-pipeline/grower-web-map/SKILL.md`](../../data-pipeline/grower-web-map/SKILL.md));
  this subskill adds a schematic Plotly centroid map of the same fields.
- **Assignment 2** — the field EDA figures and two-page PDF stay canonical
  ([`../field-eda/SKILL.md`](../field-eda/SKILL.md)); this subskill reads its CSVs.
- **Assignment 3** — the field-season dashboard and NDVI phenology figures stay
  canonical ([`../field-season-dashboard/SKILL.md`](../field-season-dashboard/SKILL.md),
  [`../ndvi-phenology-eda/SKILL.md`](../ndvi-phenology-eda/SKILL.md)); this
  subskill reads their CSVs and re-derives the field-season series.

## Data sources

All upstream data arrives through the same pipeline outputs the static subskills
use; no new downloads happen here:

- **NDVI scenes** — pipeline NDVI rasters under
  `growers/<grower>/farms/<farm>/fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif`
  (Sentinel-2 Copernicus data, Landsat USGS public domain).
- **Weather** — pipeline `fields/<field>/weather/daily_weather.csv` (NASA POWER
  daily data, open, attribution required).
- **Boundaries** — pipeline `boundary/field_boundaries.geojson` (USDA NASS Crop
  Sequence Boundaries via the FIBOA GeoParquet mirror, public domain).
- **Crop labels** — pipeline `derived/tables/ndvi_year_crop_join.csv` (USDA NASS
  Cropland Data Layer, public domain).

See [`../field-eda/PROVENANCE.md`](../field-eda/PROVENANCE.md),
[`../field-season-dashboard/PROVENANCE.md`](../field-season-dashboard/PROVENANCE.md),
and [`../ndvi-phenology-eda/PROVENANCE.md`](../ndvi-phenology-eda/PROVENANCE.md)
for the full upstream records.

## Plotly

- **Library**: Plotly.py (`plotly>=5.20`), MIT licensed, added to
  `data-pipeline/requirements.txt`.
- **Delivery**: Plotly.js is inlined per page with `plotly.offline.get_plotlyjs()`,
  so the pages are self-contained and need no CDN. That is why each page is a few
  megabytes.
- **No external services**: the pages do not call Plotly Cloud, Chart Studio, or
  any chart-hosting service. Grower data stays private.

## Shared helpers

The generator reuses
[`../../data-pipeline/src/scripts/lib/ndvi_season.py`](../../data-pipeline/src/scripts/lib/ndvi_season.py)
for NDVI scene discovery, NDVI means, phenology metrics, crop-label lookup, daily
weather/GDD, and the date-alignment workflow. The metric definitions have one
home, so the static and interactive dashboards stay in lockstep.

## Manifest input record

`manifest.json` records what each run used:

- `field_eda` — the input directory and the CSV files read.
- `phenology` — the input directory and the CSV files read.
- `field_season` — grower, farm, field, year, the boundary path, and the
  `daily_weather.csv` path with its SHA-256.

## Policy decisions

- **Opt-in and additive.** Static outputs remain canonical; this only adds pages.
- **No new downloads.** Every input is a persisted pipeline output.
- **Privacy.** Self-contained pages only, no chart-hosting services; the hub
  links to them the same way it links the private static dashboards.
- **Runtime-only outputs.** Artifacts are written under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/plotly-interactive-dashboard/output/<run-name>/`
  and must not be committed.
- **Determinism.** Explicit `div_id`s, sorted iteration, a fixed palette, and no
  embedded timestamps make repeated runs byte-identical for a given Plotly version.

## Code

[`../../data-pipeline/src/scripts/reporting/generate_interactive_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_interactive_dashboard.py)
was written for this subskill. It follows the path helpers in
[`../../data-pipeline/src/scripts/lib/paths.py`](../../data-pipeline/src/scripts/lib/paths.py)
and the reporting conventions of the sibling
[`generate_field_season_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py).
It is not copied from an external skill.
