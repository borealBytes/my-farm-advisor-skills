# Field Season Dashboard Guide

This guide documents the workflow, panel definitions, flags, determinism, and
troubleshooting for the single field-year season dashboard subskill.

## Workflow

1. The data pipeline has already downloaded NDVI scenes and written daily
   weather for at least one field-year. See
   [`../../data-pipeline/README.md`](../../data-pipeline/README.md).
2. Copy the generator and the shared helpers into the runtime source (if they
   changed) with
   `./scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none`.
3. Run [`../../data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py`](../../data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py)
   from the runtime copy with `DATA_PIPELINE_DATA_ROOT` exported.
4. The generator finds the farm that owns the field, reads every scene NDVI mean
   and the daily weather, aligns both on the shared growing-season date axis,
   derives the phenology metrics, checks date coverage, detects notable events,
   renders the dashboard, and writes the CSVs, metrics JSON, and manifest.
5. Read `field_season_metrics.json` and the manifest first.

There is no HTML, dashboard framework, or report step by design.

## Shared Time Axis and Coverage

The generator aligns the daily weather and the sparse NDVI scenes on one axis
before plotting, using the shared helpers:

- `season_axis(year)` — the shared growing-season axis, **Mar 1 → Nov 30**
  (`GROWING_SEASON_START_DOY = 60`, `GROWING_SEASON_END_DOY = 334`). The four
  time-series panels (Seasonal NDVI, Water supply, Heat accumulation, Daily
  temperature) all share this x-axis so they can be read together.
- Water and heat season totals keep the tighter **April–September** window
  (`SEASON_START_DOY = 91`, `SEASON_END_DOY = 273`) so the cited values are
  unchanged.
- `align_ndvi_weather(weather, ndvi)` — daily weather with an added `ndvi_scene`
  column (mean of any same-day scenes).
- `coverage_checks(weather, ndvi, year)` — basic missing/sparse checks: window
  days, weather days present/missing and the missing dates, the NDVI scene gaps,
  `ndvi_max_gap_days`, and `ndvi_sparse` (true when the largest gap is 21+ days).
  The largest gap is shaded on the Seasonal NDVI panel and the coverage numbers
  are shown in the season summary, metrics JSON, and manifest.

## Flags

| Flag | Meaning |
| --- | --- |
| `--grower <slug>` | Grower slug. Default `il-grower`. |
| `--field <id>` | Field id. Default `il-1`. |
| `--year <int>` | Season year. Default `2023`. |
| `--farm <slug>` | Farm slug; auto-discovered from the boundary when omitted. |
| `--sensors <name> ...` | Sensors to read; a subset of `sentinel landsat`. Default is both. |
| `--run-name <name>` | Output subdirectory under `eda/field-season-dashboard/output/`. Default `default`. |
| `--out-dir <abs>` | Absolute output directory; overrides the runtime default. |
| `--dpi <int>` | PNG resolution. Default `200`. |
| `--data-root <abs>` | Runtime data root; defaults to `$DATA_PIPELINE_DATA_ROOT`. Applied before path helpers import. |

## Input Contract

```
growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson
growers/<grower>/farms/<farm>/fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif
growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv
growers/<grower>/farms/<farm>/fields/<field>/derived/tables/ndvi_year_crop_join.csv
growers/<grower>/farms/<farm>/fields/<field>/derived/summaries/ndvi_yearly_summary.json
```

The run stops if the field has no scene NDVI or no weather for the year. The
farm is auto-discovered by scanning the grower's farms for the field id unless
`--farm` is given.

## Metric Definitions

Phenology metrics reuse the shared helpers in
[`../../data-pipeline/src/scripts/lib/ndvi_season.py`](../../data-pipeline/src/scripts/lib/ndvi_season.py)
so they match the NDVI phenology EDA exactly:

- **`peak_ndvi` / `peak_doy`** — the maximum observed NDVI and its day of year.
- **`base_ndvi`** — 10th percentile of the season's NDVI.
- **`amplitude`** — `peak_ndvi − base_ndvi`.
- **`sos_doy`** — season start: first scene before the peak at or above `base + 0.20 × amplitude`.
- **`eos_doy`** — season end: last scene after the peak at or above the same threshold.
- **`season_length_days`** — `eos_doy − sos_doy`.
- **`integrated_ndvi`** — trapezoidal integral of NDVI over `[sos, eos]`, in NDVI·days.

Weather summaries use a fixed base of 10 °C and an April–September season window
(DOY 91–273):

- **Daily GDD** — `max((T2M_MAX + T2M_MIN) / 2 − 10, 0)`.
- **`season_precip_mm` / `annual_precip_mm`** — sum of `PRECTOTCORR`.
- **`season_gdd` / `annual_gdd`** — sum of daily GDD.

## Panel Catalogue

**Seasonal NDVI** — per-scene NDVI by sensor and date, the pooled series, and
markers for season start, peak, and season end. NDVI dips and the strongest
green-up are called out.

- Reference: peak 0.868 on Aug 16; season start Jun 20; season end Oct 3.

**Greenness vs heat** — NDVI against cumulative GDD (base 10 °C, from Jan 1).

- Read it as: greenness rises with accumulated heat, then falls as the canopy senesces.

**Water supply** — daily precipitation bars with a cumulative line; the heaviest
rain events are called out.

- Reference: 417 mm April–September (859 mm annual).

**Heat accumulation** — cumulative GDD with the NDVI scene dates marked along the axis.

- Read it as: how the season's heat lined up with when scenes were captured.

**Daily temperature** — the daily `T2M_MIN`–`T2M_MAX` band with the mean (`T2M`)
line, showing the season's temperature envelope alongside the heat totals. The
hottest day and the longest cold spell are called out.

- Read it as: the spread between nightly lows and daytime highs through the season.

**Season summary** — a text panel with field, county, area, the CDL crop label
and its source table, the NDVI source pattern, scene counts, phenology, weather
coverage, the largest NDVI gap, and season water/heat.

### Focused four-panel figure

`field_season_four_panel.png` is a second figure with the four core panels
stacked on **one shared growing-season x-axis** (Mar 1 – Nov 30), top to bottom:

| # | Panel | Y-axis / units | Legend | Callouts |
| --- | --- | --- | --- | --- |
| 01 | NDVI greenness | Mean NDVI (0–1) | Sentinel-2, Landsat, Peak | SOS/peak/EOS, dips, green-up, largest-gap shading |
| 02 | Precipitation | Daily precip (mm) + Cumulative (mm) | Daily precip, Cumulative | heaviest in-season rain |
| 03 | Temperature and extremes | Temperature (°C) | min–max range, mean (T2M) | hottest day, cold spell |
| 04 | Cumulative GDD | Cumulative GDD (°C-day, base 10) | Cumulative GDD, NDVI scene | NDVI scene dates |

Each panel carries a numbered title and a short generated subtitle; the figure
carries a generated caption built from the run's own values. Month ticks appear
on the bottom panel only, so the four share the axis.

## Notable Events

After aligning NDVI and weather on the shared daily axis, the generator detects
and annotates notable events. **Weather events are limited to the Mar 1 – Nov 30
growing-season window** so callouts line up with the shared axis; NDVI events use
the scene series. Full lists (up to 3 per category) go into the metrics JSON and
manifest; the figure shows a readable subset.

| Category | Rule | Reference hits |
| --- | --- | --- |
| Heavy rain | daily `PRECTOTCORR` ≥ 20 mm, in season | Aug 5 (51 mm), Mar 3 (37 mm), Oct 13 (27 mm) |
| Hot day | `T2M_MAX` ≥ 35 °C; falls back to in-season ≥ 33 °C when fewer than 3 exceed the high bar | Jul 27 (37 °C), Jul 28 (36 °C), Jul 26 (35 °C) |
| Cold spell | ≥ 3 consecutive in-season days with `T2M_MIN` ≤ 0 °C | Mar 14 (8 d, min −6 °C), Mar 18 (5 d, min −9 °C), Nov 28 (8 d, min −8 °C) |
| NDVI dip | pooled-by-date local minimum ≥ 0.10 below both neighbours | May 10, Aug 28, Oct 2 |
| Rapid green-up | consecutive pooled dates ≤ 14 days apart with ΔNDVI ≥ 0.20 | Jun 20, Jul 23, Sep 1 |

Because the window starts Mar 1, an out-of-season winter cold spell or rain event
(for example the reference field-year's late-February rain) is not annotated; the
shared axis deliberately covers the growing season only.

NDVI is pooled by date (same-day sensors averaged). A rapid-change callout that
spans a sensor switch carries a `(sensor change)` note, because Sentinel-2 and
Landsat absolute levels differ; it is not presented as pure canopy change.

## Table Schemas

**`field_season_aligned.csv`** — `date`, `T2M`, `T2M_MAX`, `T2M_MIN`,
`PRECTOTCORR`, `gdd`, `gdd_cum`, `precip_cum`, `ndvi_scene` (the mean of any
same-day scenes; empty on days without a scene). One row per day of the year.

**`field_season_ndvi.csv`** — `grower`, `farm`, `field_id`, `year`, `date`,
`doy`, `sensor`, `ndvi`.

**`field_season_weather.csv`** — `field_id`, `date`, `T2M`, `T2M_MAX`,
`T2M_MIN`, `PRECTOTCORR`, `gdd`, `gdd_cum`, `precip_cum`.

**`field_season_metrics.json`** — identity and context (`grower`, `farm`,
`field_id`, `year`, `crop`, `county`, `state`, `area_ha`), `crop_source`
(CDL join table and fallback summary paths with SHA-256), `scene_counts`,
`ndvi_scenes` (per-raster sensor/date/path inventory), `phenology`, `events`
(rain/hot/cool/dip/rise), `event_thresholds`, `coverage` (window days, weather
present/missing, NDVI gaps, `ndvi_max_gap_days`, `ndvi_sparse`), `weather`,
`weather_source` (`daily_weather.csv` path), `weather_columns`, `gdd_base_c`,
`season_window_doy` (Apr–Sep totals), `growing_season_window_doy` (Mar–Nov axis).

## Manifest

`manifest.json` contains `action`, `params`, and `inputs`:

- `boundary` — farm boundary GeoJSON with SHA-256.
- `weather` — the field's `daily_weather.csv` with SHA-256, day count, and column list.
- `cdl_crop` — the CDL crop label (`Corn` for the reference field-year), the
  `ndvi_year_crop_join.csv` table with SHA-256, and the yearly-summary fallback.
- `ndvi_scenes` — the full per-raster inventory (sensor, date, DOY, path).

It also carries `artifacts`, `info`, `metrics`, `coverage`, `events`,
`event_thresholds`, and `caveats`.

## Determinism

- Field discovery, scene iteration, and artifact order are sorted.
- Colors come from the shared semantic palette, never from a rank-based map.
- The generator has no timestamps; PNGs carry no clock metadata.
- A repeated run with identical inputs produces byte-identical artifacts.

## Caveats

- Single field-year by design; use the sibling EDA subskills for comparisons.
- Sparse, cloud-screened scenes make SOS/EOS multi-day to weekly uncertain.
- NDVI saturates over dense canopies.
- Sentinel-2 and Landsat absolute levels differ.
- 2024–2025 crop labels are `Unknown`.

## Troubleshooting

- **`DATA_PIPELINE_DATA_ROOT is required`** — export it or pass `--data-root`.
- **`grower not found or has no farms`** — check the grower slug and the runtime tree.
- **`field <id> not found under grower <g>`** — check the field id, or pass `--farm`.
- **`no NDVI scenes for ... in <year>`** — the field-year has no downloaded scenes; pick a year with scenes.
- **`no weather for ...`** — the field is missing `weather/daily_weather.csv`.
- **A figure looks unchanged after an edit** — the runtime source was not refreshed; run `install.sh --force-refresh` and rerun.

## Extending

- **Another field-year**: change `--grower`, `--field`, and `--year`.
- **Change the totals season window**: adjust `SEASON_START_DOY` / `SEASON_END_DOY` (Apr–Sep).
- **Change the shared plotting axis**: adjust `GROWING_SEASON_START_DOY` / `GROWING_SEASON_END_DOY` (Mar–Nov) in the shared helpers.
- **Change the phenology definition or event thresholds**: edit the shared helpers in `lib/ndvi_season.py`; both this subskill and the phenology EDA pick it up.
- **Add a panel**: add it inside `_build_dashboard` and give it a measured story.

## See Also

- [README.md](README.md) — overview and the reference field-year.
- [INDEX.md](INDEX.md) — file-level navigation.
- [PROVENANCE.md](PROVENANCE.md) — sources and licences.
- [../ndvi-phenology-eda/GUIDE.md](../ndvi-phenology-eda/GUIDE.md) — the shared metric definitions.
