# Grower KPI Dashboard Guide

How the grower-scoped sustainability dashboard is built, how it differs from the
all-growers dashboard, its flags, determinism rules, and troubleshooting.

The KPI definitions, the sustainability index, the soil-score scales, and the full
section/panel catalogue are shared with the all-growers dashboard and documented in
[`../farm-kpi-dashboard/GUIDE.md`](../farm-kpi-dashboard/GUIDE.md). This guide
covers only what is specific to the grower page: the filter, the output layout, the
flags, and the checks.

## What is shared vs grower-specific

| Concern | Where it lives |
| --- | --- |
| KPI math (`compute_kpis`) | `lib/farm_kpi.py` (shared) |
| All figures and the soil-metric table | `lib/farm_kpi.py` (shared) |
| Grower filter (`filter_frames_to_grower`) | `lib/farm_kpi.py` (shared helper) |
| Section list, sustainability scorecard, page shell | `lib/farm_kpi_page.py` (shared) |
| Metrics JSON + manifest writer (`write_outputs`) | `lib/farm_kpi_page.py` (shared) |
| `--grower` argument, output path, page title/heading | `generate_grower_kpi_dashboard.py` (this subskill) |

Because the figures and the section list are shared, the grower page renders the
same 26 figures under the same six sections as the all-growers page; only the data
is scoped to one grower.

## How the filter works

`filter_frames_to_grower(frames, grower)` takes the dict of loaded frames and
returns a new dict with every frame scoped to the grower:

- `fields` — kept where `grower_slug == grower`;
- `soil` — kept where `grower_slug == grower`;
- `pheno` and `series` — kept where `grower == grower`;
- `weather` — kept where `grower_slug == grower`;
- `boundaries` — kept where the boundary record's `grower == grower`.

The input frames are not modified. The generator loads every grower once, checks
that `--grower` is one of the available slugs (and fails with the list if not),
then filters and renders. Because the KPI math and figures only see the filtered
frames, the scorecard, the panels, and the Key findings narrative all describe the
one grower.

## Sections

The page groups every panel under the same five named sections, in this order,
with the closing Key findings narrative last:

| # | Section | Panels |
| --- | --- | --- |
| 1 | **KPI** | Six-card sustainability scorecard; Sustainability Index by field; Sustainability — rotation; Sustainability — soil quality; Sustainability — water vs heat; Fields; Acreage; Average NDVI; Average rainfall; Soil health score by field; Soil health sub-scores |
| 2 | **Exploratory Visualizations** | Soil pH distribution; NDVI distribution by field; Environmental correlations; Field ranking |
| 3 | **Geospatial Analysis** | Field map — data coverage; sustainability & soil; vegetation & environmental stress |
| 4 | **Weather Health** | Rainfall trends; climate anomalies; temperature & growing degree days; seasonal variability; conditions vs crop outcome |
| 5 | **Soil Health** | Metric definitions; five-metric scorecard; crop stress breakdown; conservation & variability |
| 6 | **Key findings** | The closing data-derived narrative block |

See [`../farm-kpi-dashboard/GUIDE.md`](../farm-kpi-dashboard/GUIDE.md) for what each
panel shows, the five soil-health metric definitions, the sustainability index
and scales, and the five in-chart captions (index, water vs heat, the
sustainability/soil map, the soil scorecard, and seasonal variability) that the
shared `_caption()` helper stamps onto both pages.

## Flags

| Flag | Default | Meaning |
| --- | --- | --- |
| `--grower` | **required** | Grower slug to scope the dashboard to (e.g. `ia-grower`). |
| `--run-name` | `default` | Output subdirectory under `eda/grower-kpi-dashboard/output/<grower>/`. |
| `--field-eda-dir` | `eda/field-eda/output/assignment-2` | Override the field EDA input directory. |
| `--phenology-dir` | `eda/ndvi-phenology-eda/output/assignment-3` | Override the phenology input directory. |
| `--share-dir` | none | If set, copy the HTML page into this directory. |
| `--out-dir` | runtime default | Absolute output override. |
| `--data-root` | `$DATA_PIPELINE_DATA_ROOT` | Runtime root, applied before import. |

## Output layout

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/grower-kpi-dashboard/output/<grower>/<run-name>/
  grower_kpi_dashboard.html
  grower_kpi_metrics.json
  manifest.json
```

The `manifest.json` records `params: {grower, run_name}` and
`action: "grower_kpi_dashboard"`, so a run is traceable to the grower it scoped.
The metrics JSON has the same shape as the all-growers one, but `overall` and
`per_grower` describe the single grower.

## Determinism

The outputs are byte-identical across repeated runs because:

- every figure passes an explicit `div_id`, so no random element id is generated;
- iteration over fields is sorted;
- the palette is fixed by name, never by rank;
- no timestamps or run metadata are embedded in the page.

Plotly.js is inlined with `plotly.offline.get_plotlyjs()`, which is stable for a
given installed Plotly version. Upgrading Plotly can change the bundle and thus
the file hash; that is expected.

## Troubleshooting

- **`grower not found: '...'`** — the slug is not among the growers in
  `field_metrics.csv`; the error lists the available slugs.
- **`grower '...' has no fields`** — the slug exists but has no rows in the field
  EDA output; check `--field-eda-dir`.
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
- **Huge file** — expected; the inlined Plotly bundle dominates the size.

## Related

- [../farm-kpi-dashboard/GUIDE.md](../farm-kpi-dashboard/GUIDE.md) — the shared KPI definitions, soil-score scales, and panel catalogue.
- [../field-eda/GUIDE.md](../field-eda/GUIDE.md) — the static field EDA panels.
- [../ndvi-phenology-eda/GUIDE.md](../ndvi-phenology-eda/GUIDE.md) — the static phenology panels.
