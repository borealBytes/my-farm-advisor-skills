# Assignment 3 — Field-Season Dashboards (`ia-r3`, 2021–2025)

Validated field-season dashboards for field **`ia-r3`** in Story County, Iowa
(`ia-story-grower` / `story-east-farm`). All five years — **2021, 2022, 2023,
2024, and 2025** — passed input validation and dashboard validation, so no year
was excluded.

The reusable workflow lives in
[`my-farm-advisor/weather/field-season-dashboard/`](../../my-farm-advisor/weather/field-season-dashboard/README.md).

## Validated dashboards

- [2021 dashboard](dashboards/ia-r3_2021_field_season_dashboard.png)
- [2022 dashboard](dashboards/ia-r3_2022_field_season_dashboard.png)
- [2023 dashboard](dashboards/ia-r3_2023_field_season_dashboard.png)
- [2024 dashboard](dashboards/ia-r3_2024_field_season_dashboard.png)
- [2025 dashboard](dashboards/ia-r3_2025_field_season_dashboard.png)

Each PNG is 2400 × 3200 pixels with four panels aligned on the same April 1–September 30 axis:

1. Field-masked Sentinel-2 NDVI scene means (actual observation dates only; no daily interpolation).
2. Daily NASA POWER precipitation with heavy-rain annotations (≥25 mm/day).
3. Daily temperature extremes (`T2M_MAX`, `T2M_MIN`) with hottest-day and frost-period annotations.
4. Cumulative GDD with 500 and 1,000 °C-day milestones.

## Inputs

All inputs are read from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`:

| Input | Runtime path |
| --- | --- |
| Field boundary | `growers/ia-story-grower/farms/story-east-farm/fields/ia-r3/boundary/field_boundary.geojson` |
| Daily weather | `growers/ia-story-grower/farms/story-east-farm/fields/ia-r3/weather/daily_weather.csv` |
| Sentinel manifest and scenes | `growers/ia-story-grower/farms/story-east-farm/fields/ia-r3/satellite/sentinel/manifest.json` and the referenced `*_ndvi.tif` scenes |
| CDL crop-year tables | `growers/ia-story-grower/farms/story-east-farm/derived/tables/story_east_<year>_cdl.csv` for 2021–2025 (2019–2023 existing validated; 2024–2025 additive) |
| Farm field boundaries (CDL extraction) | `growers/ia-story-grower/farms/story-east-farm/boundary/field_boundaries.geojson` |
| Cached CDL rasters (2024–2025 extraction) | `shared/cdl/rasters/CDL_2024_19.tif`, `shared/cdl/rasters/CDL_2025_19.tif` |
| Additive CDL provenance | `growers/ia-story-grower/farms/story-east-farm/manifests/assignment3_cdl_2024_2025_provenance.json` |

## Consolidated summary

All weather values cover the full April 1–September 30 analytical window.
Weather coverage is shown as `season days / full-year days`. Hot/extreme heat
days are shown as `hot days (30–35°C) / extreme heat days (≥35°C)`; the total
number of days at or above 30°C is their sum.

| Year | Dominant crop (CDL code) | CDL purity | Weather coverage | Valid Sentinel observations | Min valid-pixel % | Total precip (mm) | Heavy rainfall days | Hot / extreme heat days | Frost days | Cumulative GDD (°C-day) | Observed peak NDVI (date) | Validation |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | Soybeans (5) | 97.03% (2,028 / 2,080 px) | 183/183 (365/365) | 6 | 99.17% | 381.0 | 0 | 64 / 9 (73 total ≥30°C) | 7 | 1,978.8 | 0.90 (2021-08-14) | PASS — 36 checks, 0 failed, 0 warnings |
| 2022 | Corn (1) | 96.75% (2,022 / 2,081 px) | 183/183 (365/365) | 6 | 99.47% | 480.9 | 3 | 56 / 8 (64 total ≥30°C) | 14 | 1,858.5 | 0.62 (2022-08-04) | PASS — 36 checks, 0 failed, 0 warnings |
| 2023 | Soybeans (5) | 97.42% (2,036 / 2,084 px) | 183/183 (365/365) | 6 | 99.47% | 385.8 | 2 | 43 / 13 (56 total ≥30°C) | 8 | 1,942.6 | 0.64 (2023-08-22) | PASS — 36 checks, 0 failed, 0 warnings |
| 2024 | Soybeans (5) | 97.51% (2,038 / 2,067 px) | 183/183 (366/366) | 6 | 99.47% | 624.9 | 4 | 41 / 2 (43 total ≥30°C) | 4 | 1,863.9 | 0.60 (2024-08-01) | PASS — 36 checks, 0 failed, 0 warnings |
| 2025 | Corn (1) | 97.27% (2,033 / 2,055 px) | 183/183 (365/365) | 6 | 99.47% | 711.5 | 7 | 28 / 0 (28 total ≥30°C) | 7 | 1,753.9 | 0.63 (2025-07-14) | PASS — 36 checks, 0 failed, 0 warnings |

Additional weather detail:

| Year | Max daily precipitation | Hottest day (max temp) | Minimum temperature (frost period) | GDD milestones |
| --- | --- | --- | --- | --- |
| 2021 | 21.7 mm (2021-08-21) | 40.2°C (2021-06-17) | -6.2°C (2021-04-01; Apr 1–Apr 22) | 500 on Jun 16; 1,000 on Jul 21 |
| 2022 | 42.4 mm (2022-08-27) | 39.3°C (2022-08-06) | -5.0°C (2022-04-19; Apr 1–Apr 26) | 500 on Jun 22; 1,000 on Jul 25 |
| 2023 | 32.6 mm (2023-07-12) | 39.5°C (2023-08-23) | -5.4°C (2023-04-06; Apr 1–Apr 24) | 500 on Jun 16; 1,000 on Jul 24 |
| 2024 | 44.8 mm (2024-05-21) | 39.2°C (2024-08-26) | -2.1°C (2024-04-21; Apr 4–Apr 21) | 500 on Jun 17; 1,000 on Jul 25 |
| 2025 | 46.8 mm (2025-05-19) | 34.5°C (2025-06-21) | -5.1°C (2025-04-08; Apr 1–Apr 8) | 500 on Jun 22; 1,000 on Jul 26 |

## Methodology

- **Window:** inclusive April 1–September 30 for each calendar year, shared by all four panels.
- **Sentinel-2 NDVI:** each `*_ndvi.tif` is clipped to the field boundary in the raster CRS; valid pixels are finite values in `[-1, 1]` with cloud-masked `NaN` pixels excluded. Plotted points are actual acquisition dates only; the dashed line is a visual connection, not daily NDVI. Scenes require at least 80% valid field pixels.
- **Weather:** NASA POWER daily grid-cell values from `daily_weather.csv` (`PRECTOTCORR`, `T2M_MAX`, `T2M_MIN`, `T2M`), not field-measured weather.
- **GDD:** `max(0, min((T2M_MAX + T2M_MIN) / 2, 30°C) − 10°C)`, summed cumulatively from April 1 through September 30, in °C-day.
- **Thresholds:** heavy precipitation `≥25 mm/day`; hot day `≥30°C` and `<35°C`; extreme heat `≥35°C`; frost `T2M_MIN ≤0°C`; GDD milestones at 500 and 1,000 °C-day; NDVI change threshold `±0.05` between consecutive observations; observed NDVI peak = maximum observed in-season field-masked mean.
- **Shared display scales:** all five dashboards use common panel scales so years are directly comparable without clipping observations — NDVI `0.0–1.0`, precipitation `0–100 mm/day`, temperature `-12–55°C`, cumulative GDD `0–2,400 °C-day`. The renderer expands a bound only if a year's observations would otherwise be clipped.
- **Captions and annotations:** generated deterministically from computed values; descriptive only, with no causal, yield, or management claims. Dry-spell detection is not part of the approved scope and is not computed.

## CDL validation and additive 2024/2025 tables

The 2019–2023 farm CDL tables are existing validated inputs. The additive 2024
and 2025 tables (`story_east_2024_cdl.csv`, `story_east_2025_cdl.csv`) were
derived over all 10 `story-east-farm` fields using the existing approved
`extract_crop_composition(fields, cdl_path, year)` function in
`my-farm-advisor/soil/cdl-cropland/src/cdl_reporting.py`, with
`crop_source="cdl"` as in `download_cdl.py`. No crop classification was inferred
from NDVI, and no rotation was forced.

| Year | Raster | CRS / resolution / shape | Raster SHA-256 | `ia-r3` coverage | Dominant crop | Purity |
| --- | --- | --- | --- | --- | --- | --- |
| 2024 | `CDL_2024_19.tif` | EPSG:5070, 30 m, `11671 × 17795`, uint8 | `7c547aa8b34f74d97b914341ae8a195b027c3fb0a26f671ebaf0251e221f7bb6` | Fully within raster bounds; 2,090 masked pixels; 100% nonzero | Soybeans (code 5), 2,038 / 2,067 px | 97.51% |
| 2025 | `CDL_2025_19.tif` | EPSG:5070, 30 m, `11671 × 17795`, uint8 | `dcc75a35c705446f4c05a9c6eeafed965fb7e7da4eb8cb74a49eb1abc5ad93f6` | Fully within raster bounds; 2,090 masked pixels; 100% nonzero | Corn (code 1), 2,033 / 2,055 px | 97.27% |

Source URL pattern: `https://nassgeodata.gmu.edu/nass_data_cache/byfips/CDL_{year}_19.tif`.

Runtime provenance record:
`$DATA_PIPELINE_DATA_ROOT/data-pipeline/growers/ia-story-grower/farms/story-east-farm/manifests/assignment3_cdl_2024_2025_provenance.json`.

## Preservation and reproducibility

Before deriving the additive tables, a baseline SHA-256 manifest was recorded
for all 6,828 existing files under `$DATA_PIPELINE_DATA_ROOT/data-pipeline/growers`
and both cached 2024/2025 CDL rasters. After all runs, every baseline grower
file was unchanged except the three re-rendered 2023 runtime dashboard outputs
(PNG, manifest, validation report) needed to apply the shared cross-year axis
scales. The 2023 metrics, caption, events, seasonal weather, and NDVI
observation CSVs are byte-identical to the approved 2023 run. Both cached
rasters remained unchanged. No Assignment 1/2 dataset was modified.

Existing and new CDL table SHA-256 values (existing files matched before/after):

| File | SHA-256 |
| --- | --- |
| `story_east_2019_cdl.csv` | `18925f241297ab2a44098140d56f9a5ca120c2c58e3d51556d9f00cbf86f1526` |
| `story_east_2020_cdl.csv` | `fdf24951ae2fe8b3ce707fa2805133c6ef260dffa9c554798b59a0d9edc00ef8` |
| `story_east_2021_cdl.csv` | `13442255e9f4b7228f27292bec813d9c6e4230f9dfa43f23745202bc4f1089c9` |
| `story_east_2022_cdl.csv` | `e135aa715d0268b129b60d3881c9ba19300dc7ed19b4af1062e74d25f42cb760` |
| `story_east_2023_cdl.csv` | `a7d5044856379b3fcc4126b72c559b468882b31b1055f92f29ebfa2446da5a2b` |
| `story_east_cdl_2019_2023_full_composition.csv` | `6b6a9714b5c969a4a5ae2d535db1d9a6b88c4753861b8234306c821155178707` |
| `story_east_crop_rotation.csv` | `e64315fa8d64946e12cc699d6dd49a18d967bd83781d4dcfb67372262e5bb34d` |
| `story_east_2024_cdl.csv` (new additive) | `3a0ca3a7a3306ebd855241568d7739b66ac6077b75ad87b32038ac1775522fd0` |
| `story_east_2025_cdl.csv` (new additive) | `355790b3f88a8df4fd710ac2bf9acdc6fc009ad0659108fa2a1676a3c34e17c8` |

Final repository dashboard PNG SHA-256 values:

| Year | SHA-256 |
| --- | --- |
| 2021 | `30921c5b70936e42f1f56b0c1e05b053fa14e6bf92df363cf574c01e04009f36` |
| 2022 | `835c2e3b74add80c9327b7da03ec92d54aa6cea7d1dd467bec1d38d610ae6a31` |
| 2023 | `16ee598d7f0a7cfbf786a5eea73c67caa05482e7d0f5cc73b4ee6c5368300057` |
| 2024 | `4a296210f99d969e86fa42e1941efcc839738f8ad7c87ca72a73ea250b125f9f` |
| 2025 | `4f7bfb6c86c47573786036e25d9b62011944d9aced9787f6889be557177110ac` |

## Runtime and repository paths

Repository dashboard PNGs:

```text
reports/assignment-3/dashboards/ia-r3_2021_field_season_dashboard.png
reports/assignment-3/dashboards/ia-r3_2022_field_season_dashboard.png
reports/assignment-3/dashboards/ia-r3_2023_field_season_dashboard.png
reports/assignment-3/dashboards/ia-r3_2024_field_season_dashboard.png
reports/assignment-3/dashboards/ia-r3_2025_field_season_dashboard.png
```

Runtime canonical PNGs and sidecars for each year (`manifest.json`,
`validation.json`, `seasonal_weather.csv`, `ndvi_observations.csv`, `events.csv`,
`caption.txt`) are written under:

```text
$DATA_PIPELINE_DATA_ROOT/data-pipeline/growers/ia-story-grower/farms/story-east-farm/fields/ia-r3/derived/dashboards/
```

`--repo-output` copies the identical validated runtime PNG to the repository path.

## Rerun commands

Run from the repository root with the runtime virtualenv Python:

```bash
export DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime

for year in 2021 2022 2023 2024 2025; do
  PYTHONDONTWRITEBYTECODE=1 \
  $DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python \
    my-farm-advisor/weather/field-season-dashboard/scripts/run_field_season_dashboard.py \
    --field ia-r3 --year "$year" \
    --grower ia-story-grower --farm story-east-farm \
    --repo-output "reports/assignment-3/dashboards/ia-r3_${year}_field_season_dashboard.png"
done

# Workflow unit tests
PYTHONDONTWRITEBYTECODE=1 \
$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python \
  -m unittest discover \
  -s my-farm-advisor/weather/field-season-dashboard/tests \
  -p 'test_*.py' -v

# Repository validation
./scripts/validate.sh
```

## Validation

- Workflow validation: all five dashboards pass 36 checks each (0 failed, 0 warnings).
- Unit tests: 7 tests passed.
- Repository validation: `./scripts/validate.sh` passes 44 checks.
- Determinism: rerunning the CLI reproduces identical outputs.

## Limitations

- Sentinel-2 in-season coverage is sparse and irregular (six in-season scenes per year); the NDVI line connects observations and does not interpolate daily values.
- Weather is NASA POWER grid-cell data, not field-measured weather.
- CDL classifications are 30 m raster products; the 2024–2025 tables were derived from cached Iowa state rasters with the approved extraction methodology.
- Captions are descriptive only. There is no yield, management, or input data and no causal or prescriptive claim is made.
- Dry-spell detection is outside the approved assignment scope and is not computed.
- These deliverables cover `ia-r3` for 2021–2025 only; expanding to other fields/years or deriving additional CDL tables requires separate approval.
