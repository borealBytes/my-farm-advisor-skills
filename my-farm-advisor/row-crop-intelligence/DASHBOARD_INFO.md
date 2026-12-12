# Row Crop Intelligence Dashboard — Supplementary Information

## Project overview

This grower-level dashboard brings field boundaries, crop history, vegetation,
weather, and available soil summaries into one exploratory experience. The
analytical story is **integrated field intelligence**: compare fields, inspect
spatial patterns, and identify where a closer review may be useful. It is a
screening and communication tool, not a prescription engine.

The deployed application is available at
<https://farm-ai-dashboard.com/>. The hosted deployment is protected by
Cloudflare Access; an authorized user must complete the email one-time-PIN
login before the Streamlit interface is displayed. The current Streamlit
listener uses port `8502`; the Cloudflare Tunnel origin should point to
`http://127.0.0.1:8502` when the connector runs on the same host.

## Dataset description

The skill integrates data already created by My Farm Advisor's pipeline:

| Data | Runtime source | Dashboard use |
| --- | --- | --- |
| Field polygons, area, crop, county | `farms/<farm>/boundary/field_boundaries.geojson` | Map, acres, crop labels |
| Soil properties | `farms/<farm>/derived/tables/*_ssurgo_summary.csv` or field `soil/ssurgo_summary.csv` | SSURGO survey summaries, drainage, and source-specific soil index |
| SoilGrids | `shared/soilgrids/tables/soilgrids_field_stats.parquet` | Separate 0–5 cm modeled pH, organic carbon, nitrogen, CEC, clay, and sand layers |
| CDL rotation | `farms/<farm>/derived/tables/*_crop_rotation.csv` | Historical sequence and heuristic outlook |
| Seasonal weather | `derived/eda-story/tables/field_weather_seasonal.csv`, with farm weather-table fallback | Seasonal precipitation, GDD, temperature and stress indicators |
| Daily weather | `farms/<farm>/fields/<field>/weather/daily_weather.csv` | Monthly weather charts, growing-degree-day and water-balance estimates |
| Seasonal NDVI | `farms/<farm>/fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif` | April 1–October 31 field-masked seasonal mean, distributions, acquisition time series, and 250 m grid |
| Annual NDVI | `farms/<farm>/fields/<field>/derived/features/ndvi_year_<year>_composite.tif` and `derived/tables/ndvi_year_crop_join.csv` | Retained compatibility/source summaries; not the dashboard's primary seasonal NDVI |

All inputs and generated outputs remain in the external runtime. The integrated
outputs are `field_summary.csv`, `field_year.csv`, `weather_monthly.csv`,
`field_boundaries.geojson`, and `manifest.json` under
`growers/<grower>/derived/row-crop-intelligence/`.

## Dashboard explanation

- **KPIs:** acreage and field count summarize the selected grower/farm/field
  scope; seasonal mean NDVI and precipitation use the selected year and fixed
  April 1–October 31 window where source values exist; soil KPIs aggregate
  available soil rows only.
- **Map:** field polygons can be colored by the selected soil index, seasonal
  mean NDVI, pH, organic matter, or area. The separate **Seasonal NDVI grid**
  layer displays observed 250 m cells, colored by valid-pixel mean across
  in-window scenes, with field outlines and per-cell observation counts. Hover
  details include field and source metrics.
- **Field ranking:** compares seasonal mean NDVI for the selected year, or uses
  the soil index where seasonal NDVI is absent.
- **Soil and sustainability:** compares SSURGO survey summaries, a separate
  SoilGrids modeled topsoil layer, and the transparent SSURGO-only screening
  index. SoilGrids values are never substituted into the SSURGO score.
- **Weather and climate:** shows monthly NASA POWER precipitation and mean
  temperature from field/grid daily records, aggregated for the selected view.
- **Water balance:** simulates a daily, per-field root-zone bucket for supported
  corn and soybean fields with complete daily weather and positive SSURGO
  available-water storage. The dashboard shows estimated available-water
  trajectories, precipitation versus crop ET, seasonal unmet ET, low-storage
  days, and end-of-season storage. It is a screening estimate, not measured soil
  moisture or irrigation guidance.
- **Crop health and rotation:** shows seasonal field-masked NDVI pixel
  distributions and available satellite-acquisition time series, and provides
  CDL-derived rotation sequences and heuristic outlooks.
- **Field register:** brings together source metrics and conservative review
  cues. The cues identify combinations worth inspecting, not diagnosed stress.

## Metric definitions

### Soil intelligence score (0–100)

The score is an available-component weighted mean. Organic matter (30%) is
scaled linearly from 0 to 5%; pH (25%) declines by 35 points per pH unit away
from 6.5; total available water storage (20%) is scaled from 0 to 6 inches; CEC
(15%) is scaled from 0 to 30; and drainage class (10%) is assigned an ordinal
screening value (generally well/moderately well drained 90, intermediate 70,
poor or excessive 45). Components that are unavailable are omitted and
remaining weights are rescaled. The score is not calibrated to a crop, soil
series, yield outcome, nutrient sufficiency, or field management plan.
The integrated table records the count of available score components so
comparisons can be interpreted with coverage in view.

SoilGrids is shown as a distinct source at 250 m resolution. The dashboard uses
the 0–5 cm band for its separate modeled layers and retains source units: pH,
organic carbon (`hg/cdm³`), nitrogen (`g/kg`), CEC (`cmol(+)/kg`), and texture
fractions (%). These estimates are not equivalent to SSURGO map-unit survey
summaries and do not enter the SSURGO-based screening score.

### NDVI

The integration builder calculates seasonal mean, minimum, and maximum NDVI from
valid pixels in dated, field-masked satellite scenes acquired during the fixed
April 1–October 31 window for each year. It records scene and pixel counts and a
source/window label in `field_year.csv`; the dashboard map, KPI, ranking, and
field register use these integrated seasonal values. The map and summary compare
pixel-weighted means across available scenes. The separate **Seasonal NDVI grid**
layer bins valid field pixels into consistent 250 m cells in EPSG:6933 and shows
each cell's pixel-weighted seasonal mean, valid pixel-observation count, and
contributing scene count. Cells without valid observations are omitted, not set
to zero.
the within-field distribution uses a capped, deterministic sample of valid
in-window pixels per scene. The time series shows one field-masked summary per
acquisition date; it is not interpolated into daily NDVI. Coverage and scene
counts vary by field and year. Actual planting and harvest dates are unavailable,
so this shared fixed window is an estimate, not a field-specific growing season.
Annual composite statistics remain in the integrated output for compatibility,
but are not used as the dashboard's primary NDVI. Older integrated outputs
without seasonal fields fall back to the same direct-raster calculation until
they are rebuilt. NDVI values are constrained to the conventional interval
[-1, 1], and NDVI is a spectral greenness proxy that does not directly measure
yield, crop stress, or cause.

### Weather

Daily distribution and time-series plots use the same fixed April 1–October 31
window as seasonal NDVI. Precipitation monthly totals are sums of daily
`PRECTOTCORR`; temperatures are monthly means of daily `T2M`. NASA POWER values
are grid/centroid estimates, not field sensors; fields sharing a grid are not
independent microclimate observations. Actual planting and harvest dates are
unavailable.

### Water balance screening estimate

The water-balance tab requires a complete April 1–October 31 daily series for
the selected year. It estimates grass-reference ET (`ET0`) with the FAO-56
Penman–Monteith daily equation using NASA POWER daily mean, maximum, and minimum
temperature, mean relative humidity, 10 m wind speed, and all-sky shortwave
radiation. Wind speed is adjusted from 10 m to the FAO 2 m reference height.
Extraterrestrial radiation is calculated from day of year and field latitude;
clear-sky radiation assumes zero elevation, and the psychrometric constant uses
standard sea-level pressure because field elevation is unavailable. Actual vapor
pressure is estimated from mean relative humidity and saturation vapor pressure
at mean temperature. These gridded-weather estimates are not local station
measurements. ET₀ is unavailable on days with missing or invalid required inputs;
the bucket state becomes unknown on that day and stays unknown for the rest of
the season rather than carrying storage across the gap. There is no
temperature-only fallback.
Estimated crop ET (`ETc`) is `ET0 × Kc`; supported crop labels are Corn and
Soybeans, using generic date-based rise/peak/decline curves rather than planting
dates or observed growth stages.

The single root-zone bucket uses field `total_aws_inches` as capacity, starts at
50% of capacity, treats 80% of precipitation as effective, and reports water
above capacity as drainage. Unmet ET after storage is exhausted is reported as
deficit; storage below 20% of capacity counts as a low-storage screening day.
These are visible assumptions, not calibrated field parameters; in particular,
50% starting storage can overstate early-season deficit after a wet spring, and
the 20% threshold does not confirm crop stress. The daily comparison plot
distinguishes estimated reference ET₀ from crop ETc (`ET0 × Kc`).
The model does not include irrigation, runoff, snowmelt, calibrated rooting
depth, crop-stage observations, or field-calibrated coefficients. Its outputs
are comparative screening estimates, not measured soil moisture, predicted
yield, diagnosed crop stress, or irrigation prescriptions. Seasonal summary
metrics are withheld unless all 214 days and required weather variables are
valid. Fields with missing/non-positive soil storage, incomplete required
weather, or unsupported crop labels remain unavailable.

## Analytical interpretation

The runtime currently supports ten fields each in Illinois, Iowa, and Nebraska.
Illinois and Iowa have the strongest combination of soil, weather, crop-history,
and selected NDVI outputs. Annual composites are available across fields, while
dated in-season scene coverage varies by field and year. Fields without valid
seasonal pixels are omitted from rankings and remain unavailable on the map
rather than being ranked as poor vegetation. Nebraska's coverage differs by
source and year; consult the selected year's coverage counts.

The intended reading is comparative and coverage-aware: use map and ranking
views to locate measured differences, inspect soil components and weather
context, and verify any candidate field with source records before acting. The
dashboard does not claim that rainfall or soil properties caused a particular
NDVI value. No yield or management logs are integrated, so farm performance or
causal claims are out of scope.

### Runtime baseline findings (the currently available dataset)

- Illinois, Iowa, and Nebraska each contain 10 mapped fields. Illinois and Iowa
  have about 6,730 and 4,764 total acres, respectively. The latest direct SDA
  audit recovered SSURGO summaries for all 10 fields in each grower. Annual
  NDVI composites cover all 10 fields per grower for 2021–2025, and SoilGrids
  modeled topsoil is available for all 10 fields in all three growers. Per-field
  SDA query/recovery statuses are recorded in each runtime farm's
  `manifests/ssurgo_sda_field_coverage_audit.csv`.
- Across those 10 fields per year, Illinois annual mean NDVI was 0.443 in 2021,
  0.396 in 2022, 0.401 in 2023, 0.423 in 2024, and 0.320 in 2025. Iowa was
  0.420, 0.373, 0.380, 0.351, and 0.362; Nebraska was 0.437, 0.365, 0.389,
  0.397, and 0.383. These are descriptive composites, not crop-adjusted or
  phenology-aligned yield comparisons.
- In the latest runtime integration, available SSURGO screening means were
  70.9/100 in Illinois (10 fields), 79.6/100 in Iowa (10 fields), and 64.8/100
  in Nebraska (10 fields). The scoring rubric is illustrative and means should not
  be read as state or farm soil-quality rankings.
- Seasonal precipitation in the existing 2023 weather summaries averaged
  approximately 411.5 mm for the Illinois fields, 384.5 mm for Iowa, and
  339.7 mm for Nebraska. These are NASA POWER-derived seasonal summaries, and
  shared weather grids limit the independence of field-level comparisons.
- Nebraska has 10 mapped fields, weather/crop history, and in the currently
  checked runtime SSURGO soil summaries and soil-index values for all 10 fields.
  Coverage may change with upstream refreshes; missing soil metrics are surfaced
  as unavailable rather than used to rank fields below those with observed data.

The dashboard regenerates short field-level interpretation based on the active
filters and always states the count of available NDVI/soil records. These
baseline figures come from the runtime outputs at project build time; rebuild
the integrated tables after updating the pipeline sources.

## Limitations and decision support

- A field with missing source data receives no invented value and may not
  receive a score.
- Soil index thresholds and drainage categories are illustrative.
- CDL-derived crop/rotation is remote classification, not a grower planting
  record; forecast-like next-crop fields are heuristics.
- NDVI and weather have varying coverage, dates, and spatial support.
- A lower score or display cue can motivate scouting or source-data review, but
  should not trigger treatment without agronomic verification.

## AI usage

AI tools supported repository/data discovery, coding and test suggestions,
dashboard layout, labels, and documentation. Generated code and interpretations
are checked against source paths and values, exercised with tests, and reviewed
for missing-data handling. See `AI_USAGE.md` for the short disclosure.
