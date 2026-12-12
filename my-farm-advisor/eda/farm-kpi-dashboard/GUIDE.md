# Farm KPI Dashboard Guide

KPI definitions, panel catalogue, generator flags, determinism rules, and
troubleshooting for the interactive farm KPI dashboard.

## KPI definitions

| KPI | Definition | Reads | Coverage |
| --- | --- | --- | --- |
| Total field count | distinct fields (one row per field) | `field_metrics.csv` | all fields |
| Total acreage | sum of `area_acres`; `area_ha` shown alongside | `field_metrics.csv` | all fields |
| Average NDVI | mean of all scene `ndvi` values; mean `peak_ndvi` shown alongside | `seasonal_series.csv`, `field_phenology_metrics.csv` | fields with scenes |
| Average rainfall | mean `seasonal_precip_mean_mm` (Apr–Sep); mean `annual_precip_mean_mm` shown alongside | `field_metrics.csv` | all fields |
| Soil health score | heuristic composite of five SSURGO sub-scores | per-field `ssurgo_summary.csv` | fields with soil |
| Sustainability | rotation diversity/balance + soil quality + water-vs-heat | `field_metrics.csv`, `ssurgo_summary.csv` | mixed |

## Soil health composite (0–100)

Each sub-score is 0–100; the field score is their mean. The reference scales are
recorded in `farm_kpi_metrics.json` under `soil_score_scales`, so a reader can
reproduce the arithmetic.

| Sub-score | Formula | Reference scale |
| --- | --- | --- |
| Organic matter | `min(avg_om_pct / 5, 1) × 100` | 5% organic matter scores 100 |
| pH | `100 − min(\|pH − nearest edge of 6.5–7.0\| × 40, 100)` | 6.5–7.0 scores 100 |
| CEC | `min(avg_cec / 30, 1) × 100` | 30 meq/100g scores 100 |
| Available water | `min(total_aws_inches / 6, 1) × 100` | 6 in scores 100 |
| Erosion risk | `low=100`, `moderate=60`, `high=30` | categorical |

`drainage_class` and `ph_constraint` are shown as flags, not scored. In this
sample every soil field is `erosion_risk=moderate` and `ph_constraint=none`, so
those sub-scores do not vary.

## Sustainability scales

| Indicator | Formula | Reference |
| --- | --- | --- |
| Rotation diversity | `cdl_rotation_shannon / ln(5) × 100` | 100 = five equally used crops in the 5-year window |
| Corn–soy balance | `(1 − \|corn_share − 0.5\| × 2) × 100` | 100 = even corn/soy split |
| Organic matter, erosion, pH | the soil sub-scores above | as above |
| Water vs heat | `seasonal_precip_mean_mm` vs `gdd_seasonal_mean` | scatter, no score |

These display scores are context, not targets.

## Panels

`farm_kpi_dashboard.html` has six KPI cards followed by:

| Panel | Figure type | Reads | What it shows |
| --- | --- | --- | --- |
| Fields by grower | Bar | `field_metrics.csv` | Field count per grower. |
| Acreage by grower | Bar | `field_metrics.csv` | Total acreage per grower. |
| Average NDVI by grower | Bar + peak markers | phenology CSVs | Mean scene NDVI (bars) with mean peak NDVI (diamonds); growers without scenes are blank. |
| Average rainfall by grower | Grouped bar | `field_metrics.csv` | Seasonal and annual precipitation per grower. |
| Soil health score by field | Bar | `ssurgo_summary.csv` | Composite score per field, hover for dominant soil. |
| Soil health sub-scores by grower | Radar (`Scatterpolar`) | `ssurgo_summary.csv` | Component sub-scores averaged per grower; growers without soil are omitted. |
| Sustainability — rotation | Grouped bar | `field_metrics.csv` | Rotation diversity and corn–soy balance (/100). |
| Sustainability — soil quality | Grouped bar | `ssurgo_summary.csv` | Organic matter, erosion, and pH health per grower. |
| Sustainability — water vs heat | Scatter | `field_metrics.csv` | Seasonal rainfall against GDD for every field. |
| Field map — data coverage | `Scattergeo`, no basemap tiles | `field_metrics.csv` centroids | Fields colored by grower; hover shows which of soil/NDVI are available. |

## Flags

| Flag | Default | Meaning |
| --- | --- | --- |
| `--run-name` | `default` | Output subdirectory under `eda/farm-kpi-dashboard/output/`. |
| `--field-eda-dir` | `eda/field-eda/output/assignment-2` | Override the field EDA input directory. |
| `--phenology-dir` | `eda/ndvi-phenology-eda/output/assignment-3` | Override the phenology input directory. |
| `--share-dir` | none | If set, copy the HTML page into this directory. |
| `--out-dir` | runtime default | Absolute output override. |
| `--data-root` | `$DATA_PIPELINE_DATA_ROOT` | Runtime root, applied before import. |

## Live Dash app flags

`farm_kpi_dash_app.py` serves the same KPIs with grower and year callbacks.

| Flag | Default | Meaning |
| --- | --- | --- |
| `--run-name` | none | Informational only; the data dirs default to `assignment-2`/`assignment-3`. |
| `--host` | `127.0.0.1` | Bind host (local/dev only). |
| `--port` | `8050` | Bind port. |
| `--debug` | off | Enable Dash debug mode. |
| `--data-root` | `$DATA_PIPELINE_DATA_ROOT` | Runtime root, applied before import. |

Year scope: only the NDVI panel (and the map's NDVI-coverage legend) changes with
the year selector. Field count, acreage, and rainfall are single-epoch field
metrics, and the soil summaries have no year, so those cards and panels stay
constant across years. Selecting `ne-grower` alone leaves the NDVI and soil
panels empty (rendered with "—"), because that grower has no scenes or soil.

## Determinism

The outputs are byte-identical across repeated runs because:

- every figure passes an explicit `div_id`, so no random element id is generated;
- iteration over growers, crops, and fields is sorted;
- the palette is fixed by name, never by rank;
- no timestamps or run metadata are embedded in the page.

Plotly.js is inlined with `plotly.offline.get_plotlyjs()`, which is stable for a
given installed Plotly version. Upgrading Plotly can change the bundle and thus
the file hash; that is expected.

## Troubleshooting

- **`field-eda metrics not found`** — run the static field EDA generator first,
  or pass `--field-eda-dir` to a run that has `field_metrics.csv`.
- **`phenology metrics not found`** — run the static NDVI phenology EDA first, or
  pass `--phenology-dir`.
- **A grower shows blank NDVI or soil** — expected when that grower has no
  downloaded scenes or soil; the card notes the coverage rather than dropping the
  grower.
- **A page opens but is blank** — check that JavaScript is enabled; the page
  renders client-side with Plotly.
- **`ModuleNotFoundError: plotly`** — install the runtime requirements; `plotly`
  is listed in `data-pipeline/requirements.txt`. Re-run the installer without
  `--no-install-deps`, or `pip install 'plotly>=5.20'` into the runtime venv.
- **`ModuleNotFoundError: dash` (Dash app)** — `dash` is listed in
  `data-pipeline/requirements.txt`; re-run the installer without
  `--no-install-deps`, or `pip install 'dash>=2.17'` into the runtime venv.
- **Dash app port already in use** — pick another port with `--port`.
- **Huge file** — expected; the inlined Plotly bundle dominates the size.

## Related

- [../field-eda/GUIDE.md](../field-eda/GUIDE.md) — the static field EDA panels.
- [../ndvi-phenology-eda/GUIDE.md](../ndvi-phenology-eda/GUIDE.md) — the static phenology panels.
- [../plotly-interactive-dashboard/GUIDE.md](../plotly-interactive-dashboard/GUIDE.md) — the per-dashboard interactive companion.
