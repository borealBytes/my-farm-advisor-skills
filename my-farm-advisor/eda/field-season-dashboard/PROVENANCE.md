# Field Season Dashboard Provenance

This file records the sources, licences, and policy decisions for the single
field-year season dashboard subskill. Generated figures, tables, and manifests
are runtime artifacts and stay outside this repository.

## NDVI scenes

- **Source**: the My Farm Advisor data pipeline's own output at
  `growers/<grower>/farms/<farm>/fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif`.
  Each raster is single-band float32 NDVI in EPSG:4326 with NaN nodata.
- **Upstream**: Sentinel-2 and Landsat surface-reflectance imagery fetched by the
  pipeline's satellite module, cloud-screened and reduced to NDVI upstream.
- **Licence**: Copernicus Sentinel data are free and open under the Copernicus
  data policy; Landsat (USGS) is US Government work, public domain.
- **Policy**: the generator reads the persisted NDVI rasters and never
  re-downloads, re-fetches, or re-computes indices. Only the NDVI band is read.

## Weather

- **Source**: the pipeline's field weather at
  `growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv`.
- **Upstream**: NASA POWER daily data (MERRA-2 / SYN1Deg), sampled at the field
  centroid by the pipeline.
- **Licence**: NASA open data; no key required. Attribution: NASA POWER
  (Prediction Of Worldwide Energy Resources), NASA Langley Research Center.
- **Policy**: the generator reads the cached field CSV and never queries NASA
  POWER. GDD uses a fixed 10 °C base and the mean method.

## Field boundary polygons

- **Source**: the pipeline's farm boundary at
  `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson`.
- **Upstream**: USDA NASS Crop Sequence Boundaries via the FIBOA GeoParquet mirror
  (`source=usda_csb_fiboa`):
  `https://data.source.coop/fiboa/us-usda-cropland/us_usda_cropland.parquet`.
- **Licence**: US Government work, public domain.
- **Policy**: the boundary is read only for the field's identity, area, and
  county/state context; it is never re-downloaded or re-sampled.

## Crop labels

- **Source**: the pipeline's NDVI/crop join at
  `fields/<field>/derived/tables/ndvi_year_crop_join.csv`, with the yearly
  summary JSON as fallback.
- **Upstream**: USDA NASS Cropland Data Layer, via the pipeline's CDL module.
- **Licence**: US Government work, public domain.
- **Policy**: labels come from the join table, not recomputed here; years
  outside the CDL window are reported as `Unknown`.

## Shared helpers

The generator reuses
[`../../data-pipeline/src/scripts/lib/ndvi_season.py`](../../data-pipeline/src/scripts/lib/ndvi_season.py)
for NDVI scene discovery, NDVI means, phenology metrics, crop-label lookup,
daily weather/GDD, and the reusable date-alignment workflow
(`season_axis`, `align_ndvi_weather`, `scene_gaps`, `coverage_checks`,
`detect_events`, `EVENT_THRESHOLDS`). Those helpers were extracted from the NDVI
phenology EDA for Assignment 3 and are the single home for the metric
definitions and the shared growing-season axis.

## Manifest input record

`manifest.json` records the inputs the run actually used, so the field-year is
self-describing:

- **`cdl_crop`** — the CDL label (`Corn` for `il-1` 2023), the
  `ndvi_year_crop_join.csv` path and SHA-256, and the yearly-summary fallback.
- **`ndvi_scenes`** — a per-raster inventory (sensor, date, DOY, path); for
  `il-1` 2023 this is 7 Sentinel-2 and 8 Landsat NDVI rasters.
- **`weather`** — the `daily_weather.csv` path, SHA-256, day count, and column
  list.

## Event detection

Notable events are derived, not downloaded: heavy rain (`PRECTOTCORR` ≥ 20 mm),
hot days (`T2M_MAX` ≥ 35 °C, in-season fallback ≥ 33 °C), cold spells
(≥ 3 days `T2M_MIN` ≤ 0 °C), NDVI dips (pooled local minimum ≥ 0.10 below both
neighbours), and rapid green-up (ΔNDVI ≥ 0.20 within ≤ 14 days). Weather events
are restricted to the Mar 1 – Nov 30 growing-season window so they line up with
the shared axis. Thresholds are recorded in `event_thresholds`. NDVI is pooled by
date so same-day sensors are averaged, and a rapid-change callout that spans a
sensor switch is flagged as `(sensor change)` rather than treated as canopy
change.

## Coverage checks

Basic missing/sparse checks are derived, not downloaded:
`coverage_checks(weather, ndvi, year)` reports the growing-season window days,
weather days present and missing (with the missing dates), the NDVI scene gaps,
the maximum gap, and a `sparse` flag (largest gap 21+ days). The numbers are
written to the metrics JSON and manifest and shown in the season summary; the
largest NDVI gap is shaded on the Seasonal NDVI panel.

## Crop and sensor palette

The shared palette (from `lib/ndvi_season.py`) maps named crops and sensors to
fixed colors (`Corn #E8B33A`, `Soybeans #4E9F3D`, `Unknown #C9C9C9`; `Sentinel-2
#2E7D32`, `Landsat #B07A1E`). Colors are assigned by name, never by rank.

## Policy decisions

- **Static outputs only.** PNG, CSV, and JSON; no HTML or dashboard framework.
- **No new downloads.** Every input is a persisted pipeline output.
- **Single scope.** One field and one year by design; comparisons belong to the
  sibling EDA subskills.
- **Runtime-only outputs.** Artifacts are written under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-dashboard/output/<run-name>/`
  and must not be committed.
- **Determinism.** Sorted iteration, a fixed palette, and no timestamps make
  repeated runs byte-identical.

## Code

[`../../data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py)
was written as the `il-1` 2023 season dashboard prototype. It follows the path
helpers in
[`../../data-pipeline/src/scripts/lib/paths.py`](../../data-pipeline/src/scripts/lib/paths.py)
and the reporting conventions of the sibling
[`generate_ndvi_phenology_eda.py`](../../data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py).
It is not copied from an external skill.
