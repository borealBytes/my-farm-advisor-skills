# Plotly Interactive Dashboard Guide

Panel definitions, generator flags, determinism rules, and troubleshooting for
the interactive EDA dashboards.

## Panels

### `interactive_field_eda.html`

| Panel | Figure type | Reads | What it shows |
| --- | --- | --- | --- |
| Field locations | `Scattergeo`, no basemap tiles | `field_metrics.csv` centroids | Fields colored by grower, hover for crop and area; schematic, offline. |
| Boundary size by grower | Box plot | `field_metrics.csv` | Field-area distribution per grower. |
| Area vs compactness | Scatter | `field_metrics.csv` | The weak pooled size–shape trend. |
| Weather vs crop | Scatter | `analysis_weather_crop_link.csv` | Seasonal water and heat by crop (2021–2023 overlap). |
| CDL transitions | Heatmap | `analysis_cdl_transitions.csv` | Pooled crop-to-crop transition counts. |

### `interactive_field_season.html`

One four-row `make_subplots` figure on a shared Mar 1 – Nov 30 x-axis:

| Row | Trace | Notes |
| --- | --- | --- |
| 01 NDVI | Scatter per sensor + pooled line | SOS/EOS lines, peak star, largest-gap shading, dip and green-up callouts. |
| 02 Precipitation | Bars + cumulative line (secondary y) | Heaviest in-season rain called out. |
| 03 Temperature | Min–max `fill="tonexty"` band + mean line | Hottest day and first cold spell called out. |
| 04 Cumulative GDD | Line + triangle scene markers | NDVI scene dates marked on the GDD curve. |

### `interactive_phenology.html`

| Panel | Figure type | Reads | What it shows |
| --- | --- | --- | --- |
| Season start vs peak | Scatter | `field_phenology_metrics.csv` | One point per field-year, colored by crop. |
| Season length by crop | Box plot | `field_phenology_metrics.csv` | SOS→EOS length distribution per crop. |
| Seasonal NDVI curves | Lines + markers | `seasonal_series.csv` | Per field-year greenness curves. |

## Shared metric definitions

The field-season view re-derives the same definitions the static dashboard uses,
through the shared helpers in
[`../../data-pipeline/src/scripts/lib/ndvi_season.py`](../../data-pipeline/src/scripts/lib/ndvi_season.py):

- Daily GDD = `max((T2M_MAX + T2M_MIN) / 2 − 10, 0)`, cumulative base 10 °C.
- Growing-season axis Mar 1 → Nov 30; water/heat totals use Apr 1 → Sep 30.
- Date-alignment, coverage checks, and event detection come from
  `align_ndvi_weather`, `coverage_checks`, and `detect_events`.

If a definition changes, change it in the helper, not here, so the static and
interactive dashboards stay in lockstep.

## Flags

| Flag | Default | Meaning |
| --- | --- | --- |
| `--run-name` | `default` | Output subdirectory under `eda/plotly-interactive-dashboard/output/`. |
| `--views` | all three | Subset of `field-eda`, `field-season`, `phenology`. |
| `--grower` / `--field` / `--year` | `il-grower` / `il-1` / `2023` | Field-season seed. |
| `--farm` | auto | Farm slug if the field id is ambiguous. |
| `--field-eda-dir` | `eda/field-eda/output/assignment-2` | Override the field EDA input directory. |
| `--phenology-dir` | `eda/ndvi-phenology-eda/output/assignment-3` | Override the phenology input directory. |
| `--share-dir` | none | If set, copy the HTML pages into this directory. |
| `--out-dir` | runtime default | Absolute output override. |
| `--data-root` | `$DATA_PIPELINE_DATA_ROOT` | Runtime root, applied before import. |

## Determinism

The pages are byte-identical across repeated runs because:

- every figure passes an explicit `div_id`, so no random element id is generated;
- iteration over growers, crops, and fields is sorted;
- the palette is fixed by name, never by rank;
- no timestamps or run metadata are embedded in the HTML.

Plotly.js is inlined with `plotly.offline.get_plotlyjs()`, which is stable for a
given installed Plotly version. Upgrading Plotly can change the bundle and thus
the file hash; that is expected.

## Troubleshooting

- **`field-eda metrics not found`** — run the static field EDA generator first,
  or pass `--field-eda-dir` to a run that has `field_metrics.csv`.
- **`phenology metrics not found`** — run the static NDVI phenology EDA first, or
  pass `--phenology-dir`.
- **`no NDVI scenes for ...`** — the field-season seed needs downloaded scenes
  for that field and year; pick a field-year with scenes.
- **A page opens but is blank** — check that JavaScript is enabled; the pages
  render client-side with Plotly.
- **`ModuleNotFoundError: plotly`** — install the runtime requirements; `plotly`
  is listed in `data-pipeline/requirements.txt`. Re-run the installer without
  `--no-install-deps`, or `pip install 'plotly>=5.20'` into the runtime venv.
- **Huge files** — expected; the inlined Plotly bundle dominates the size. Use
  `--views` to build fewer pages.

## Related

- [../field-eda/GUIDE.md](../field-eda/GUIDE.md) — the static field EDA panels.
- [../ndvi-phenology-eda/GUIDE.md](../ndvi-phenology-eda/GUIDE.md) — the static phenology panels.
- [../field-season-dashboard/GUIDE.md](../field-season-dashboard/GUIDE.md) — the static season dashboard panels.
