# NDVI Phenology EDA Provenance

This file records the sources, licences, and policy decisions for the satellite
NDVI phenology EDA subskill. Generated figures, tables, and manifests are runtime
artifacts and stay outside this repository.

## NDVI scenes

- **Source**: the My Farm Advisor data pipeline's own output at
  `growers/<grower>/farms/<farm>/fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif`.
  Each raster is single-band float32 NDVI in EPSG:4326 with NaN nodata.
- **Upstream**: Sentinel-2 and Landsat surface-reflectance imagery fetched by the
  pipeline's satellite module (Sentinel-2 via the Copernicus/STAC path, Landsat
  via USGS/STAC), cloud-screened and reduced to NDVI upstream.
- **Licence**: Copernicus Sentinel data are free and open under the Copernicus
  data policy; Landsat (USGS) is US Government work, public domain.
- **Policy**: this subskill reads the persisted NDVI rasters and never
  re-downloads, re-fetches, or re-computes indices. Only the NDVI band is read;
  the red, NIR, water, and QA bands are ignored.

## Field boundary polygons

- **Source**: the pipeline's farm boundary at
  `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson`.
- **Upstream**: USDA NASS Crop Sequence Boundaries via the FIBOA GeoParquet
  mirror (`source=usda_csb_fiboa`):
  `https://data.source.coop/fiboa/us-usda-cropland/us_usda_cropland.parquet`.
  Country routing is documented in
  [`../../data-pipeline/references/field-boundary-sources.md`](../../data-pipeline/references/field-boundary-sources.md).
- **Licence**: US Government work, public domain.
- **Policy**: this subskill reads the persisted polygons only to enumerate
  fields; it never re-downloads or re-samples boundaries.

## Crop labels

- **Source**: the pipeline's NDVI/crop join at
  `fields/<field>/derived/tables/ndvi_year_crop_join.csv`, with the yearly
  summary JSON as fallback.
- **Upstream**: USDA NASS Cropland Data Layer, via the pipeline's CDL module.
- **Licence**: US Government work, public domain.
- **Policy**: labels come from the join table, not recomputed here. The CDL
  window ends at 2023, so 2024–2025 label as `Unknown` and the corn-vs-soybean
  comparison uses labeled years only.

## Crop palette

The generator defines a fixed semantic palette in `CROP_COLORS`:

| Crop | Color |
| --- | --- |
| Corn | `#E8B33A` |
| Soybeans | `#4E9F3D` |
| Winter Wheat | `#D8B26A` |
| Alfalfa | `#8E6BBE` |
| Grass/Pasture | `#A3C585` |
| Other | `#9E9E9E` |
| Unknown | `#C9C9C9` |

Sensor colors are `#2E7D32` (Sentinel-2) and `#B07A1E` (Landsat). Colors are
assigned by name, never by rank, so a crop or sensor keeps the same color across
figures and a later report.

## Policy decisions

- **Static outputs only.** The generator writes PNG, CSV, and JSON. It produces
  no HTML, dashboard, or assembled report. A one-time report is a separate
  artifact assembled later.
- **No new downloads.** Every input is a persisted pipeline output. The run has
  no network dependency at plot time.
- **NDVI only.** The subskill reads the NDVI band and the crop join. It does not
  touch soil, terrain, or weather.
- **Coverage is explicit.** Growers and fields without scenes are recorded as
  coverage in the manifest rather than silently dropped.
- **Runtime-only outputs.** Artifacts are written under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/`
  and must not be committed.
- **Determinism.** Sorted iteration, a fixed palette, a fixed random seed, and no
  timestamps make repeated runs byte-identical.

## Code

[`../../data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py`](../../data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py)
was written for Assignment 3. It follows the path helpers in
[`../../data-pipeline/src/scripts/lib/paths.py`](../../data-pipeline/src/scripts/lib/paths.py)
and the reporting conventions of the sibling
[`generate_field_eda.py`](../../data-pipeline/src/scripts/reporting/generate_field_eda.py).
It is not copied from an external skill.
