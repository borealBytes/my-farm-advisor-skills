# Assignment #3 — Field-season weather & NDVI storylines

Five publication-quality dashboards for Iowa field `ia-r3`, 2021–2025. Each
dashboard pairs field-masked Sentinel-2 NDVI observations with NASA POWER
modeled daily weather on a shared April 1 – October 31 calendar.

## What is here

```
assignment-3-season-storylines/
├── README.md                  # this report
├── manifest.json              # inputs, hashes, parameters, thresholds, validation
├── figures/
│   ├── fig_ia-r3_2021_season_storyline.png
│   ├── fig_ia-r3_2022_season_storyline.png
│   ├── fig_ia-r3_2023_season_storyline.png
│   ├── fig_ia-r3_2024_season_storyline.png
│   └── fig_ia-r3_2025_season_storyline.png
└── tables/
    ├── event_summary.csv      # audit trail for every callout (46 rows)
    └── event_summary.json     # compact per-year event list
```

| Year | Dashboard |
|---|---|
| 2021 | [fig_ia-r3_2021_season_storyline.png](figures/fig_ia-r3_2021_season_storyline.png) |
| 2022 | [fig_ia-r3_2022_season_storyline.png](figures/fig_ia-r3_2022_season_storyline.png) |
| 2023 | [fig_ia-r3_2023_season_storyline.png](figures/fig_ia-r3_2023_season_storyline.png) |
| 2024 | [fig_ia-r3_2024_season_storyline.png](figures/fig_ia-r3_2024_season_storyline.png) |
| 2025 | [fig_ia-r3_2025_season_storyline.png](figures/fig_ia-r3_2025_season_storyline.png) |

Each PNG is 2800 x 4200 px at 200 dpi (14 x 21 in). All five are under 1 MB,
so they do not require Git LFS.

## Field and crop context

| Year | CDL crop | Field purity | In-season NDVI obs | Season precip (in) | Season GDD (°F-days) | NDVI peak |
|---|---|---|---:|---:|---:|---|
| 2021 | Soybeans | 98.6% | 7 | 22.03 | 3,347 | 0.887 (Aug 22) |
| 2022 | Corn | 98.4% | 7 | 17.93 | 3,218 | 0.634 (Aug 4) |
| 2023 | Soybeans | 98.4% | 7 | 19.70 | 3,413 | 0.642 (Aug 22) |
| 2024 | Corn | 97.6% | 7 | 29.45 | 3,256 | 0.589 (Aug 3) |
| 2025 | Soybeans | 90.4% | 7 | 29.88 | 3,174 | 0.685 (Aug 26) |

Context from the same CDL series: 2019 Soybeans (98.5% purity), 2020 Corn
(99.1%). The field alternates corn and soybeans through 2025.

## Inputs

Phase 1 tables (read-only for this phase):

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/assignment-3-phase1/tables/
├── season_daily_weather.csv
├── season_ndvi_observations.csv
├── season_ndvi_qc.csv
├── season_ndvi_panel.csv
├── season_panel_daily.csv
├── season_crop_history.csv
└── season_year_summary.csv
```

Upstream sources: the `ia-r3` field boundary, Sentinel-2 L2A NDVI rasters and
manifest, NASA POWER daily weather, and USDA CDL state rasters 2019–2025. The
Phase 1 run recorded input hashes, scene QC, and unit conversions. This report's
`manifest.json` records hashes for the five Phase 1 tables it consumes.

## Method

- **NDVI.** Field-masked statistics per acquisition date: mean, 5th and 95th
  percentiles, and valid-pixel fraction. A scene is rejected when the valid
  field-pixel fraction is below 0.50. Only observed dates are plotted; a dashed
  line is a visual connector, never daily NDVI.
- **Weather.** Daily NASA POWER values for Apr 1 – Oct 31. This is gridded
  model output (0.5° x 0.625°), not an on-farm gauge.
- **GDD.** `max(0, (min(T2M_MAX, 30 °C) + T2M_MIN) / 2 − 10 °C)` accumulated
  daily, then converted with `°F-day = °C-day × 9/5`. Base 50 °F, cap 86 °F.
- **Units.** `°F = °C × 9/5 + 32`; `in = mm / 25.4`. Metric source columns stay
  in the Phase 1 tables.
- **Events.** Fixed thresholds keep years comparable. Every callout is stored
  in `tables/event_summary.csv` with its source table and columns.

| Event | Rule |
|---|---|
| NDVI gap | Consecutive used observations ≥ 45 days apart |
| NDVI peak | Maximum field-masked mean observation |
| NDVI change | Absolute change between consecutive observations ≥ 0.20 |
| Heavy rain | Daily precipitation ≥ 1.00 in |
| Hot day | Daily maximum temperature ≥ 95 °F |
| Dry spell | ≥ 14 consecutive days below 0.01 in/day |
| Frost window | Last spring and first autumn day with minimum temperature ≤ 32 °F |
| GDD milestone | First day cumulative GDD reaches 2,000 °F-days |

## Detected events (as annotated)

| Year | Headline events |
|---|---|
| 2021 | Early-season 55-day NDVI gap Apr 1–May 26; peak 0.887 Aug 22; NDVI −0.67 Sep 1–Oct 26; 1.37 in rain Aug 27; 101.3 °F Jun 17 (8 days ≥ 95 °F); 15-day dry spell Apr 10–24 |
| 2022 | 45-day NDVI gap Sep 8–Oct 23; peak 0.634 Aug 4; NDVI −0.48 Sep 8–Oct 23; 1.36 in rain Aug 6; 101.9 °F Aug 2 (9 days ≥ 95 °F); frosts Apr 27 and Oct 8 |
| 2023 | Early-season 47-day NDVI gap May 4–Jun 20; peak 0.642 Aug 22; NDVI −0.46 Sep 8–Oct 21; 1.50 in rain Oct 12; 104.3 °F Aug 23 (12 days ≥ 95 °F); 15-day dry spell Aug 26–Sep 9 |
| 2024 | Peak 0.589 Aug 3; NDVI −0.34 Sep 2–Oct 5; 2.28 in rain May 21; 96.9 °F Aug 26 (1 day ≥ 95 °F); 29-day dry spell Sep 25–Oct 23; 2,000 °F-days Aug 13 |
| 2025 | Peak 0.685 Aug 26; NDVI −0.49 Aug 26–Sep 27; 1.86 in rain Jul 5; 96.4 °F Jun 21 (1 day ≥ 95 °F); 14-day dry spell May 2–15; 2,000 °F-days Aug 9 |

`tables/event_summary.csv` contains all 46 detected events, including every
≥ 0.20 NDVI change, not only the headline callouts.

## Reading rules and limitations

- **Coverage is sparse.** Seven in-season acquisitions per year cannot resolve
  daily canopy change. The 2021 season has a 55-day early-season gap
  (Apr 1–May 26) and is visibly under-sampled; that warning is preserved on the
  2021 dashboard.
- **No causal claims.** Shared-calendar co-movement is descriptive. The figures
  do not attribute NDVI changes to rain, heat, or dry spells.
- **Weather is modeled.** NASA POWER is gridded model output; it is not a field
  gauge or a field-level sensor.
- **CDL is annual and coarse.** It is a 30 m primary-class map. Double crops and
  cover crops are not resolved. The 2025 field purity (90.4%) is lower than the
  97.6–98.6% seen in 2021–2024.
- **Thresholds are fixed.** Events are defined for cross-year comparability,
  not tuned to this field.
- **Single field, five seasons.** No statistical inference, yield, management,
  irrigation, or economic data are included. The 2025 season has no fall frost
  at or below 32 °F through Oct 31 in the modeled record.

## Validation

- Renderer validation: **14/14 checks pass**.
- `event_summary.csv` recomputes exactly from the Phase 1 tables.
- All 46 annotated event values were audited independently against the raw
  Phase 1 weather and NDVI rows.
- All five PNGs exist, open, and pass dimension and non-blank checks.
- Year summaries match recomputed precipitation totals, GDD totals, and NDVI
  observation counts.
- `./scripts/validate.sh` passes from the repository root.
- Figures were visually inspected for clipping, overlapping annotations, and
  incorrect axes.

## Rerun

Refresh the runtime source if the renderer is not already installed:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
cd my-farm-advisor/data-pipeline
./scripts/install.sh --non-interactive --force-refresh
```

Rebuild Phase 1 tables only when the underlying inputs changed:

```bash
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
"$PY" scripts/eda/season_storylines_data.py \
  --grower ia-grower --farm iowa-demo-farm --field ia-r3 \
  --start-year 2021 --end-year 2025
```

Render and validate the dashboards:

```bash
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
REPORT=/home/coder/workspace/assignment-3/my-farm-advisor/data-pipeline/reports/assignment-3-season-storylines

"$PY" scripts/reporting/render_season_storylines.py \
  --field ia-r3 --out "$REPORT"

"$PY" scripts/tests/check_season_storylines.py --report-dir "$REPORT"
```

## Repository status

This folder is a reviewable snapshot. It is not committed or pushed.
Generated runtime tables remain under `${DATA_PIPELINE_DATA_ROOT}` per
repository policy. The five PNGs are intentionally placed in this report folder
so they are included in Git, as requested for Assignment #3.

Reusable workflow: [../../../eda/season-storylines/GUIDE.md](../../../eda/season-storylines/GUIDE.md).
Data-pipeline overview: [../../README.md](../../README.md).
