# Row Crop Intelligence

Grower-level dashboard for exploring field crop health, soil, weather, crop
history, and spatial variation together. It integrates existing My Farm Advisor
runtime outputs; no large data files are added to this repository.

## The analytical story

Use the dashboard to compare measured field conditions, see where data exists,
and select fields for closer review. It joins field boundaries and acres with
SSURGO summaries, CDL crop rotation, NASA POWER weather, and dated NDVI scenes
where available. Dashboard NDVI and daily weather use the same fixed seasonal
window (April 1–October 31) for the selected year. It is intentionally coverage-aware: missing data is
shown as missing, not as zero or as evidence of poor field condition.
The **Water balance** tab adds a per-field screening simulation for supported
corn and soybean fields where daily weather and SSURGO available-water storage
are available; it is not an irrigation recommendation.

## Previous assignment outputs

- **Assignment 1:** the grower map contributes field boundary, crop, area, map,
  and selection concepts. This dashboard adds metric-driven map styling and
  cross-layer field context.
- **Assignment 2:** the EDA tables contribute inventory, CDL crop history,
  rotation, and seasonal weather. Static comparisons are extended here with
  field/farm/year controls and soil/NDVI context.
- **Assignment 3:** the field-season storyline contributes the aligned
  NDVI/weather/GDD framing. Here, seasonal NDVI and weather are integrated into
  the grower-level comparison using a shared fixed analysis window and explicit
  coverage caveats.

Some earlier outputs are static or prototype-specific and are not directly
embedded. This skill reads canonical source tables and available field assets
instead of bundling assignment images or raw data.

## Requirements

Python 3.10+ and the listed packages are needed for the dashboard. The existing
pipeline runtime already supplies the integration script's pandas/numpy and
rasterio dependencies in the tested environment. Install dashboard packages in
the active runtime virtual environment:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
export DATA_PIPELINE_VENV_DIR="$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv"
"$DATA_PIPELINE_VENV_DIR/bin/pip" install \
  -r my-farm-advisor/row-crop-intelligence/requirements.txt
```

The dashboard uses Streamlit and Plotly; the integration step uses pandas,
NumPy, and Rasterio (Rasterio is optional only when no NDVI rasters need to be
summarized). It does not need a database or API key. The map uses online
OpenStreetMap tiles, so a network connection is needed for basemap tiles.

## Build the integrated dataset

Set an absolute external runtime root. Do not point the command at a checkout
directory:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-intelligence/src/build_integrated_dataset.py \
  --grower-slug illinois-grower
```

Use another available grower slug (for example `iowa-grower` or
`nebraska-grower`) to build its field-level dataset. The script integrates all
farms found under the selected grower and writes compact outputs under:

```text
$DATA_PIPELINE_DATA_ROOT/data-pipeline/growers/<grower>/derived/row-crop-intelligence/
├── field_summary.csv
├── field_year.csv
├── weather_monthly.csv
├── field_boundaries.geojson
└── manifest.json
```

Source rasters and other inputs remain at their canonical runtime locations.
`field_year.csv` includes valid-pixel seasonal mean/minimum/maximum, scene and
pixel counts, and a source/window label. These are computed from dated,
field-masked NDVI rasters in the fixed April 1–October 31 window. Annual
composite NDVI columns remain for compatibility, but are not the dashboard's
primary NDVI values. The manifest records input checksums and data coverage
counts.

## Run the dashboard

Hosted dashboard: [Row Crop Intelligence](https://farm-ai-dashboard.com/).
The hosted site is served through Cloudflare Access; use an authorized email
and one-time PIN to sign in. The local command below is for development or a
separate deployment, not a replacement for the hosted URL.
The app also runs locally using the command below:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
bash my-farm-advisor/row-crop-intelligence/scripts/run_dashboard.sh \
  --grower-slug illinois-grower
```

The launcher binds to `0.0.0.0:8502` by default for access through a forwarded
container/VPS port. Open `http://localhost:8502` when using a local port forward.
Set `STREAMLIT_SERVER_ADDRESS=127.0.0.1` to restrict the listener to loopback,
and `STREAMLIT_SERVER_PORT` to choose another port. Do not expose the dashboard
to an untrusted public network without adding access controls. The app also
lets you switch growers from its sidebar. Choose farm, field, year, and map
layer to explore. Integrated data for each selected grower must be built first.
Generated runtime data stays outside Git.

## Dashboard sections

- **Summary KPIs:** field count, acreage, seasonal mean NDVI, seasonal precipitation,
  soil pH, and available soil score.
- **Map and field ranking:** boundaries colored by soil index, field-level
  seasonal NDVI, pH, organic matter, or area; an additional seasonal NDVI grid
  shows spatial variation within selected fields. Field ranking uses measured
  values only.
- **Soil and sustainability:** soil-property comparison and a documented,
  coverage-aware soil screening index.
- **Weather and climate:** monthly rainfall and temperature from daily weather.
- **Water balance:** daily per-field screening estimates of soil-water storage,
  precipitation, reference ET₀, crop ETc, and unmet ET, with assumptions visible
  beside the results. ET₀ uses FAO-56 Penman–Monteith with daily temperature,
  humidity, wind, and solar-radiation inputs; fields with missing required inputs
  remain unavailable.
- **Crop health and rotation:** seasonal NDVI pixel distributions and acquisition-date
  NDVI time series, plus CDL-derived rotation history. Seasonal NDVI uses valid,
  field-masked satellite pixels acquired April 1–October 31.
- **Field register:** joined field metrics and conservative review cues.

## Interpretation and limitations

Current runtime coverage: the latest direct SDA audit recovered SSURGO summaries
for all 10 fields in each of Illinois, Iowa, and Nebraska. The checked runtime
integration has SSURGO soil-score coverage and 2023 seasonal NDVI for all 10
fields in each grower; SoilGrids topsoil estimates and annual NDVI composites are
also present for all 10. Dated imagery coverage varies by field and year.
Seasonal `field_year.csv` columns are already populated in the current runtime;
rebuild after source data changes to refresh the integration.
Per-field SDA results and retry provenance are
stored outside Git under each farm's `manifests/ssurgo_sda_field_coverage_audit.csv`.
Coverage can change as upstream products are refreshed. The app remains a
comparison of available evidence, not a census of measured crop health, and
preserves missing observations instead of assigning artificial low values.

The soil index is a heuristic screening score using available organic matter,
pH, total available water storage, CEC, and drainage. It is not a certified soil
health metric or agronomic recommendation. NDVI is a vegetation greenness proxy;
weather is NASA POWER grid/centroid data; CDL crop history is not a planting
record. Neither cross-field associations nor map patterns establish causation.
Use lower screening scores or flags to select fields for record review or
scouting, then verify the source information with an agronomist.

More detailed metric definitions, dataset descriptions, interpretation, and
project overview are in [`DASHBOARD_INFO.md`](DASHBOARD_INFO.md). AI use is
disclosed in [`AI_USAGE.md`](AI_USAGE.md); source lineage is documented in
[`PROVENANCE.md`](PROVENANCE.md).

## Tests and validation

```bash
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" -m unittest discover \
  -s my-farm-advisor/row-crop-intelligence/tests -v
./scripts/validate.sh
```

To check the Streamlit app after dependency installation, use the launch
command above and verify that the map, tabs, selectors, and missing-data notes
render for Illinois and a partially covered grower such as Nebraska.
