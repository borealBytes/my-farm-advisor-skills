# Field Season Dashboard

A focused, single-field-year prototype for My Farm Advisor. One Python run reads
the satellite NDVI scenes and the daily weather the pipeline has already written
for a field, derives the seasonal phenology metrics, and renders a six-panel
dashboard plus CSV/JSON data tables. It pairs greenness with the season's water
and heat on one page and stops there.

The reference field-year is `il-1` 2023 (Corn), chosen for clean data coverage:

| Check | Value |
| --- | --- |
| Field | `il-1` (`il-grower` / `il-farm`, Iroquois, IL) |
| Area | 387.2 ha (957 ac) |
| Crop | Corn (CDL-labeled) |
| Scenes | 15 scenes (7 Sentinel-2 + 8 Landsat) |
| Scene span | Mar 1 → Nov 12; every month Mar–Nov has a scene |
| Growing-season window | Mar 1 → Nov 30 (275 days) |
| Weather coverage | 275/275 window days, complete |
| Largest NDVI gap | 48 days (Mar 1 → Apr 18); a 30-day May–Jun gap too; sparse-flagged |

## What It Shows

- **Seasonal NDVI**: both sensors over the season, with season start (SOS), peak, and season end (EOS) marked.
- **Greenness vs heat**: NDVI against cumulative growing degree days.
- **Water supply**: daily precipitation with a cumulative curve.
- **Heat accumulation**: cumulative GDD with the NDVI scene dates marked.
- **Daily temperature**: daily min–max temperature band with the mean (`T2M`) line.
- **Season summary**: crop, area, scene counts, phenology, coverage checks, season water and heat.
- **Notable events**: heavy rain, hot days, cold spells, NDVI dips, and rapid green-up are detected within the growing-season window and called out on the panels (full list in the metrics JSON).
- **Coverage checks**: weather days present/missing over the window and the NDVI scene gaps, with a `sparse` flag when the largest gap is 21+ days. The largest gap is shaded on the Seasonal NDVI panel.
- **Focused four-panel view** (`field_season_four_panel.png`): NDVI, precipitation, temperature/extremes, and cumulative GDD stacked on one shared growing-season x-axis, each numbered (01–04) with a title, axis labels and units, a legend, event callouts, and a short generated caption; a generated figure caption summarizes the run.

## Inputs

Read from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`, never downloaded here:

- `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson`
- `growers/<grower>/farms/<farm>/fields/<field>/satellite/<sensor>/<year>/<scene>/<scene>_ndvi.tif`
- `growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv`
- `growers/<grower>/farms/<farm>/fields/<field>/derived/tables/ndvi_year_crop_join.csv`

The generator records the three required provenance inputs in `manifest.json`:

- **CDL crop** — the `il-1` 2023 label is **Corn**, read from
  `derived/tables/ndvi_year_crop_join.csv` (fallback:
  `derived/summaries/ndvi_yearly_summary.json`); the table path and SHA-256 are
  recorded.
- **Sentinel NDVI files** — the per-raster scene inventory (sensor, date, DOY,
  path), 7 Sentinel-2 + 8 Landsat rasters for the reference field-year.
- **`daily_weather.csv`** — path, SHA-256, day count, and column list
  (`T2M`, `T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`, plus solar/RH/wind).

## Outputs

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-dashboard/output/<run-name>/
```

| Artifact | Kind | Story |
| --- | --- | --- |
| `field_season_dashboard.png` | figure | The six-panel NDVI-plus-weather page with event callouts. |
| `field_season_four_panel.png` | figure | Focused four-panel view (NDVI, precipitation, temperature/extremes, cumulative GDD) on one shared growing-season axis, with generated captions and callouts. |
| `field_season_aligned.csv` | table | Daily weather on the field-year date axis, with scene NDVI where present. |
| `field_season_ndvi.csv` | table | Per-scene NDVI observations for the field-year, by sensor. |
| `field_season_weather.csv` | table | Daily weather with daily and cumulative GDD and precipitation. |
| `field_season_metrics.json` | table | Derived phenology metrics, season water/heat totals, coverage checks, and notable events. |
| `manifest.json` | manifest | Parameters, hashed inputs, scene inventory, artifacts, metrics, coverage, events, caveats. |

All outputs are runtime artifacts and stay out of Git.

## Measured Findings — `il-1` 2023

- **Greenness arc**: peak NDVI 0.868 on Aug 16 (DOY 228); base 0.147; amplitude 0.721.
- **Phenology**: season start Jun 20 (DOY 171), season end Oct 3 (DOY 276), season length 105 days; integrated NDVI 62.4 NDVI·days.
- **Water**: 417 mm April–September precipitation (859 mm annual).
- **Heat**: 1,828 °C-day April–September GDD (1,985 annual), base 10 °C.
- **Coverage**: 15 scenes on a Mar 1–Nov 30 axis; 275/275 weather days present; largest NDVI gap 48 days (Mar 1 → Apr 18) with a 30-day May–Jun gap — flagged sparse rather than smoothed.
- **Notable events (growing-season window)**: heavy rain Aug 5 (51 mm), Mar 3 (37 mm), Oct 13 (27 mm); hot days Jul 27 (37 °C), Jul 28 (36 °C), Jul 26 (35 °C); cold spells Mar 14 (8 d, min −6 °C), Mar 18 (5 d, min −9 °C), Nov 28 (8 d, min −8 °C); NDVI dips May 10 (0.13), Aug 28 (0.53), Oct 2 (0.17); green-up Jun 20 (+0.31 / 11 d, flagged as a sensor change), Jul 23, Sep 1.

## Reusable Workflow

The date-aligning logic lives in the shared helpers
[`data-pipeline/src/scripts/lib/ndvi_season.py`](../../data-pipeline/src/scripts/lib/ndvi_season.py),
not in this generator, so other reporting scripts can reuse it:

| Helper | Role |
| --- | --- |
| `season_axis(year)` | The shared daily growing-season date axis (Mar 1 → Nov 30). |
| `align_ndvi_weather(weather, ndvi)` | Daily weather on one date axis with a `ndvi_scene` column (mean of same-day scenes). |
| `scene_gaps(ndvi)` | Gaps between consecutive NDVI scene dates. |
| `coverage_checks(weather, ndvi, year)` | Basic missing/sparse checks: window days, weather present/missing, NDVI gaps, `ndvi_sparse`. |
| `detect_events(weather, ndvi, year)` | Notable heavy rain, hot days, cold spells, NDVI dips, and rapid green-up. |
| `EVENT_THRESHOLDS` | The shared event thresholds every consumer agrees on. |

The generator is a thin consumer: it calls these helpers, then draws the panels
and writes the tables.

## Usage

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd my-farm-advisor/data-pipeline
./scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  src/scripts/reporting/generate_field_season_dashboard.py \
  --grower il-grower --field il-1 --year 2023 \
  --run-name assignment-3
```

The generator prints a JSON summary with the field, year, crop, scene count,
peak NDVI, and output directory. It fails if any listed artifact is missing.

## Verify

```bash
OUT="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-dashboard/output/assignment-3"
ls -1 "$OUT" | wc -l          # 7 files: 2 PNG + 3 CSV + 1 metrics JSON + manifest.json
python3 -c "import json,sys; m=json.load(open(sys.argv[1])); print(m['info']['scenes'], m['metrics']['phenology']['peak_ndvi'])" "$OUT/manifest.json"
```

A repeated run with identical inputs produces byte-identical artifacts.

## Known Limits

- One field-year only; it is a prototype, not a comparison. Use the sibling EDA subskills for cross-field or cross-year work.
- NDVI is a greenness index, not a biophysical crop variable; it saturates over dense canopies.
- Scenes are sparse and cloud-screened upstream, so season start/end carry multi-day to weekly uncertainty.
- Sentinel-2 and Landsat differ in native resolution and revisit; near-date pairs are close but not identical.
- Crop labels outside the CDL window are reported as `Unknown`.

## See Also

- [SKILL.md](SKILL.md) — routing entrypoint.
- [GUIDE.md](GUIDE.md) — panel definitions, flags, troubleshooting.
- [INDEX.md](INDEX.md) — file-level navigation.
- [PROVENANCE.md](PROVENANCE.md) — sources, licences, and policy.
- [`../../data-pipeline/src/scripts/lib/ndvi_season.py`](../../data-pipeline/src/scripts/lib/ndvi_season.py) — the shared NDVI/weather helpers.
- [../ndvi-phenology-eda/README.md](../ndvi-phenology-eda/README.md) — the multi-field phenology EDA.
