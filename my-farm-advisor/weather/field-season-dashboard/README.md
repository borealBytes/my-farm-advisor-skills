# Field-Season Dashboard Workflow

Reusable `my-farm-advisor` workflow for a single-field, single-year weather and
Sentinel-2 NDVI storyline. It produces one four-panel PNG with a shared
growing-season date axis, automated event annotations, a deterministic
evidence-based caption, and machine-readable validation sidecars.

The current Assignment 3 deliverable covers **`ia-r3`** in Story County, Iowa
for **2021, 2022, 2023, 2024, and 2025**. All five years passed input and
dashboard validation, so no year was excluded. The workflow accepts other
field/year inputs for reuse.

## Quick start

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime

python my-farm-advisor/weather/field-season-dashboard/scripts/run_field_season_dashboard.py \
  --field ia-r3 --year 2023 \
  --grower ia-story-grower --farm story-east-farm \
  --repo-output reports/assignment-3/dashboards/ia-r3_2023_field_season_dashboard.png
```

`--grower` and `--farm` may be omitted when the field slug is unique across the
runtime. `--data-root` can supply the runtime root instead of the environment
variable. Use the runtime virtualenv Python when running in the installed
runtime environment:

```bash
PYTHONDONTWRITEBYTECODE=1 \
DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime \
/path/to/my-farm-advisor-runtime/data-pipeline/.venv/bin/python \
  my-farm-advisor/weather/field-season-dashboard/scripts/run_field_season_dashboard.py \
  --field ia-r3 --year 2023 \
  --repo-output reports/assignment-3/dashboards/ia-r3_2023_field_season_dashboard.png
```

To generate all validated Assignment 3 years:

```bash
for year in 2021 2022 2023 2024 2025; do
  PYTHONDONTWRITEBYTECODE=1 \
  DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime \
  /path/to/my-farm-advisor-runtime/data-pipeline/.venv/bin/python \
    my-farm-advisor/weather/field-season-dashboard/scripts/run_field_season_dashboard.py \
    --field ia-r3 --year "$year" \
    --grower ia-story-grower --farm story-east-farm \
    --repo-output "reports/assignment-3/dashboards/ia-r3_${year}_field_season_dashboard.png"
done
```

## Inputs (approved data-pipeline only)

| Input | Runtime path pattern |
| --- | --- |
| Field boundary | `growers/<grower>/farms/<farm>/fields/<field>/boundary/field_boundary.geojson` |
| Daily weather | `growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv` |
| Sentinel manifest | `growers/<grower>/farms/<farm>/fields/<field>/satellite/sentinel/manifest.json` |
| Sentinel NDVI scenes | paths in the manifest (`*_ndvi.tif`) |
| CDL crop-year table | `growers/<grower>/farms/<farm>/derived/tables/<farm_prefix>_<year>_cdl.csv` |

The 2019–2023 farm CDL tables are existing validated inputs. The additive 2024
and 2025 `story_east_<year>_cdl.csv` tables were derived separately under the
approved Assignment 3 expansion using the existing approved extraction function
`extract_crop_composition` in
`my-farm-advisor/soil/cdl-cropland/src/cdl_reporting.py` over the cached
`CDL_2024_19.tif` and `CDL_2025_19.tif` state rasters. No crop classification
is inferred from NDVI, and no classification is forced to match an expected
rotation.

The dashboard workflow itself downloads no data and modifies no CDL tables;
existing Assignment 1/2 runtime datasets are read-only.

## Analytical definitions

### Growing-season window

- Inclusive **April 1–September 30** for the selected calendar year.
- All four panels share this exact x-axis. Sentinel scenes outside this window
  remain in the manifest/provenance but are not plotted or used in seasonal
  metrics.

### Shared display scales

All five Assignment 3 dashboards use common panel scales so years are directly
comparable without clipping observations:

- NDVI: `0.0–1.0`
- Daily precipitation: `0–100 mm/day`
- Temperature: `-12–55°C`
- Cumulative GDD: `0–2,400 °C-day`

The renderer uses these shared bounds across years and expands a bound only if
a year's observations would otherwise be clipped.

### Sentinel-2 NDVI

- Each per-scene `*_ndvi.tif` is clipped to the field boundary in the raster CRS
  using a field-boundary mask.
- Valid pixels are finite values in `[-1, 1]`; cloud-masked `NaN` pixels are
  excluded.
- The plotted value is the field-masked mean NDVI for each actual acquisition
  date. A scene must have at least **80%** valid field pixels
  (`DEFAULT_MIN_VALID_FRACTION = 0.80`) to pass validation.
- Points are **actual observation dates only**. The dashed line connects
  observations and does not interpolate daily NDVI.

### Daily weather and GDD

Weather variables are NASA POWER daily grid-cell values from
`daily_weather.csv`:

- `PRECTOTCORR`: precipitation, mm/day
- `T2M_MAX`, `T2M_MIN`, `T2M`: temperature, °C

Daily GDD uses the Assignment 2–consistent formula:

```text
GDD_daily = max(0, min((T2M_MAX + T2M_MIN) / 2, 30°C) − 10°C)
```

Cumulative GDD is the running sum from April 1 through September 30, in
°C-day. Base = 10°C, upper mean cap = 30°C. This is the approved Assignment 3
GDD definition and matches the Assignment 2 EDA base-10/cap-30 definition.
The assignment scope does not require dry-spell detection, so no dry-spell or
drought-index method is computed.

### Event thresholds

| Event | Rule |
| --- | --- |
| Heavy precipitation | `PRECTOTCORR >= 25 mm/day` |
| Hot day | `T2M_MAX >= 30°C` and `< 35°C` |
| Extreme heat | `T2M_MAX >= 35°C` |
| Frost | `T2M_MIN <= 0°C` |
| GDD milestone | First day cumulative GDD reaches `500` or `1,000 °C-day` |
| NDVI increase | Consecutive in-season observations with `delta >= +0.05` |
| NDVI decline | Consecutive in-season observations with `delta <= -0.05` |
| Observed NDVI peak | Maximum observed in-season field-masked mean NDVI |

All qualifying events are written to `<field>_<year>_events.csv`. The dashboard
labels the most important events (heavy-rain days, hottest day, frost period,
GDD milestones, observed NDVI peak, and largest observed increase) and avoids
claiming causation. The caption is generated deterministically from computed
values using short descriptive sentences, and explicitly reports whether
observed NDVI increases and declines met the ±0.05 threshold.

### CDL crop selection

The farm CDL table for the selected year is read unchanged. The dominant crop
is the row with the largest `pct` for the field. Validated `ia-r3`
classifications:

| Year | Dominant crop | Code | Dominant / total pixels | Purity | Table source |
| --- | --- | --- | --- | --- | --- |
| 2021 | Soybeans | 5 | 2,028 / 2,080 | 97.03% | Existing validated table |
| 2022 | Corn | 1 | 2,022 / 2,081 | 96.75% | Existing validated table |
| 2023 | Soybeans | 5 | 2,036 / 2,084 | 97.42% | Existing validated table |
| 2024 | Soybeans | 5 | 2,038 / 2,067 | 97.51% | Additive table from `CDL_2024_19.tif` |
| 2025 | Corn | 1 | 2,033 / 2,055 | 97.27% | Additive table from `CDL_2025_19.tif` |

Additive CDL provenance:

- 2024: `CDL_2024_19.tif`, EPSG:5070, 30 m, shape `11671 × 17795`, source URL
  `https://nassgeodata.gmu.edu/nass_data_cache/byfips/CDL_2024_19.tif`,
  raster SHA-256
  `7c547aa8b34f74d97b914341ae8a195b027c3fb0a26f671ebaf0251e221f7bb6`,
  `ia-r3` fully within raster bounds with 100% nonzero masked pixels.
- 2025: `CDL_2025_19.tif`, EPSG:5070, 30 m, shape `11671 × 17795`, source URL
  `https://nassgeodata.gmu.edu/nass_data_cache/byfips/CDL_2025_19.tif`,
  raster SHA-256
  `dcc75a35c705446f4c05a9c6eeafed965fb7e7da4eb8cb74a49eb1abc5ad93f6`,
  `ia-r3` fully within raster bounds with 100% nonzero masked pixels.
- Runtime provenance record:
  `growers/ia-story-grower/farms/story-east-farm/manifests/assignment3_cdl_2024_2025_provenance.json`.

## Outputs and paths

Runtime sidecars and canonical PNGs are written to:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/derived/dashboards/
  <field>_<year>_field_season_dashboard.png
  <field>_<year>_manifest.json
  <field>_<year>_validation.json
  <field>_<year>_seasonal_weather.csv
  <field>_<year>_ndvi_observations.csv
  <field>_<year>_events.csv
  <field>_<year>_caption.txt
```

Validated Assignment 3 repository PNGs:

- [`reports/assignment-3/dashboards/ia-r3_2021_field_season_dashboard.png`](../../../reports/assignment-3/dashboards/ia-r3_2021_field_season_dashboard.png)
- [`reports/assignment-3/dashboards/ia-r3_2022_field_season_dashboard.png`](../../../reports/assignment-3/dashboards/ia-r3_2022_field_season_dashboard.png)
- [`reports/assignment-3/dashboards/ia-r3_2023_field_season_dashboard.png`](../../../reports/assignment-3/dashboards/ia-r3_2023_field_season_dashboard.png)
- [`reports/assignment-3/dashboards/ia-r3_2024_field_season_dashboard.png`](../../../reports/assignment-3/dashboards/ia-r3_2024_field_season_dashboard.png)
- [`reports/assignment-3/dashboards/ia-r3_2025_field_season_dashboard.png`](../../../reports/assignment-3/dashboards/ia-r3_2025_field_season_dashboard.png)

`--repo-output` copies the identical runtime PNG to the requested repository
path. The manifest records SHA-256 hashes of the boundary, weather, manifest,
CDL table, and every Sentinel NDVI scene, plus output paths and validation
results.

## Validation and tests

The CLI runs preflight and output validation before returning success:

- input existence and valid field boundary;
- existing CDL table crop confirmation and majority share;
- complete calendar-year and growing-season weather with no missing/sentinel
  values;
- field-masked Sentinel scenes, unique sorted dates, in-season dates, and
  minimum valid-pixel fraction;
- GDD non-negativity, monotonicity, and formula recomputation;
- event threshold consistency, milestone completeness, and explicit NDVI
  decline status reporting;
- caption metrics matching computed values and absence of unsupported causal
  terms;
- shared x-axis limits across all four panels;
- readable PNG output and repository/runtime PNG hash equality.

All five Assignment 3 dashboards pass 36 checks each (0 failed, 0 warnings).

Run unit tests with the runtime virtualenv:

```bash
PYTHONDONTWRITEBYTECODE=1 \
/path/to/my-farm-advisor-runtime/data-pipeline/.venv/bin/python \
  -m unittest discover \
  -s my-farm-advisor/weather/field-season-dashboard/tests \
  -p 'test_*.py' -v
```

Run repository validation from the repository root:

```bash
./scripts/validate.sh
```

## Data limitations

- Sentinel-2 scenes are sparse and irregular (six in-season scenes per year for
  `ia-r3`, 2021–2025); the dashed NDVI line is only a visual connection between
  observations, not daily NDVI.
- Cloud/SCL masking and field masking can remove pixels; the minimum valid
  fraction and per-scene valid fractions are recorded. All five years pass the
  80% threshold; the lowest in-season valid fraction is 99.17% (2021).
- Weather is NASA POWER grid-cell data, not field-measured weather. Fields in
  the same grid cell share the same weather record.
- CDL classifications are 30 m raster products. The 2021–2023 tables are the
  existing validated tables; the additive 2024–2025 tables were extracted from
  the cached Iowa state rasters with the approved methodology.
- Captions are descriptive only. There is no yield, management, or input data
  and no causal or prescriptive claim is made.
- Dry-spell detection is not part of the approved assignment scope and is not
  computed.
- The Assignment 3 deliverables cover `ia-r3` for 2021–2025. Expanding to other
  fields/years or deriving additional CDL tables requires separate approval.
