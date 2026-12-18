# Farm KPI Dashboard Guide

The sustainability scorecard definitions, the section/panel catalogue, generator
flags, determinism rules, and troubleshooting for the interactive farm KPI
(sustainability) dashboard.

## KPI definitions

The KPI section leads with a six-card **sustainability scorecard**:

| Card | Definition | Reads | Coverage |
| --- | --- | --- | --- |
| Sustainability Index | per-field mean of the four levers below | field EDA + soil + weather | all fields (soil lever 6) |
| Soil health score | heuristic composite of five SSURGO sub-scores | per-field `ssurgo_summary.csv` | fields with soil |
| Rotation diversity | `cdl_rotation_shannon / ln(5) × 100` | `field_metrics.csv` | all fields |
| Conservation Priority | mean of the soil-health/erosion/water/diversity deficits | field EDA + soil + weather | fields with soil |
| Climate balance | `100 − mean(water_stress, heat_stress)` | field EDA + soil + weather | all fields |
| Coverage | fields scored / total fields, growers, and soil coverage | the metric table | — |

Field count, acreage, average NDVI, and average rainfall appear as KPI panels, not
cards.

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

## Sustainability Index and scales

The headline composite is the per-field mean of four levers; the reference scales
are recorded in `farm_kpi_metrics.json` under `sustainability` and
`soil_metric_scales`.

| Lever / indicator | Formula | Reference |
| --- | --- | --- |
| Rotation diversity | `cdl_rotation_shannon / ln(5) × 100` | 100 = five equally used crops in the 5-year window |
| Corn–soy balance (rotation balance) | `(1 − \|corn_share − 0.5\| × 2) × 100` | 100 = even corn/soy split |
| Climate balance | `100 − mean(water_stress, heat_stress)` | 100 = no water or heat stress |
| Soil health | the SSURGO composite above | as above |
| Conservation Priority | mean of soil-health deficit, erosion stress, water stress, and rotation-diversity deficit | 100 = most need; soil fields only |
| Water vs heat | `seasonal_precip_mean_mm` vs `gdd_seasonal_mean` | scatter, no score |

These display scores are context, not targets.

## Sections

`farm_kpi_dashboard.html` and the Dash app group every panel under one of five
named sections, in this order, with the closing Key findings narrative last:

| # | Section | Panels |
| --- | --- | --- |
| 1 | **KPI** | Six-card sustainability scorecard; Sustainability Index by field; Sustainability — rotation; Sustainability — soil quality; Sustainability — water vs heat; Fields by grower; Acreage by grower; Average NDVI by grower; Average rainfall by grower; Soil health score by field; Soil health sub-scores by grower |
| 2 | **Exploratory Visualizations** | Soil pH distribution; NDVI distribution by field; Environmental correlations; Field ranking |
| 3 | **Geospatial Analysis** | Field map — data coverage; Geospatial — sustainability & soil; Geospatial — vegetation & environmental stress |
| 4 | **Weather Health** | Weather — rainfall trends; climate anomalies; temperature & growing degree days; seasonal variability; conditions vs crop outcome |
| 5 | **Soil Health** | Soil health — metric definitions; five-metric scorecard; crop stress breakdown; conservation & variability |
| 6 | **Key findings** | The closing data-derived narrative block |

The grouping is presentational: it makes the existing panel families explicit and
does not change any figure or its inputs. The static page renders each section as
`<section class="section"><h2 class="section-title">…</h2><div class="grid">…</div></section>`;
the Dash app renders the same sections from its `SECTIONS` list, with the KPI
cards inside the KPI section.

### In-chart captions

Five of the most essential figures carry a short italic caption **inside** the
chart — below the axes, in the bottom margin — so the takeaway travels with the
figure on both surfaces: the Sustainability Index by field, Sustainability — water
vs heat, the Geospatial sustainability/soil map, the Soil Health five-metric
scorecard, and Weather — seasonal variability. One shared `_caption()` helper in
`farm_kpi.py` stamps them; they reserve a little bottom margin but are text-only,
so no trace, axis, or data changes and the page stays deterministic.

### KPI

The KPI section opens with the six-card sustainability scorecard, then:

| Panel | Figure type | Reads | What it shows |
| --- | --- | --- | --- |
| Sustainability Index by field | Horizontal bar | the metric table | Per-field Sustainability Index (/100), highest at top, coloured by grower; hover lists the four lever components. Every scored field appears. |
| Sustainability — rotation | Grouped bar | `field_metrics.csv` | Rotation diversity and corn–soy balance (/100) per grower. |
| Sustainability — soil quality | Grouped bar | `ssurgo_summary.csv` | Organic matter, erosion, and pH health per grower. |
| Sustainability — water vs heat | Scatter | `field_metrics.csv` | Seasonal rainfall against GDD for every field — the climate exposure behind climate balance. |
| Fields by grower | Bar | `field_metrics.csv` | Field count per grower. |
| Acreage by grower | Bar | `field_metrics.csv` | Total acreage per grower. |
| Average NDVI by grower | Bar + peak markers | phenology CSVs | Mean scene NDVI (bars) with mean peak NDVI (diamonds); growers without scenes are blank. |
| Average rainfall by grower | Grouped bar | `field_metrics.csv` | Seasonal and annual precipitation per grower. |
| Soil health score by field | Bar | `ssurgo_summary.csv` | Composite score per field, hover for dominant soil — the soil lever. |
| Soil health sub-scores by grower | Radar (`Scatterpolar`) | `ssurgo_summary.csv` | Component sub-scores averaged per grower; growers without soil are omitted. |

### Exploratory Visualizations

Four panels cover the fields with soil/NDVI data (six fields here), so they are
exploratory, not statistical:

| Panel | Figure type | Reads | What it shows |
| --- | --- | --- | --- |
| Soil pH distribution | Histogram + point rug | `ssurgo_summary.csv` | Topsoil pH across the soil fields; the 6.5–7.0 ideal band is shaded and the mean marked. |
| NDVI distribution by field | Box + points | `seasonal_series.csv` | Per-scene NDVI for each field with scenes; the app narrows this to the selected year. |
| Environmental correlations | Heatmap | field EDA + soil + phenology | Pearson r among seasonal/annual rain, GDD, rotation, OM, pH, CEC, AWS, clay, sand, and NDVI; the title reports `n`. |
| Field ranking | Horizontal bar | field EDA / soil / phenology | Fields ranked by seasonal rainfall (default), acreage, mean NDVI, or soil health; largest at top. |

The pH and correlation panels cover only the fields with soil/NDVI data (six
fields here). The rainfall-ranking panel covers all fields with weather.

### Geospatial Analysis

Three schematic maps (real field polygons, no basemap tiles):

| Panel | Figure type | Reads | What it shows |
| --- | --- | --- | --- |
| Field map — data coverage | `Scattergeo`, no basemap tiles | `field_metrics.csv` centroids | Fields colored by grower; hover shows which of soil/NDVI are available. |
| Geospatial — sustainability & soil | Polygon choropleth (`Choropleth` + `Scattergeo`) | `field_boundary.geojson` + the metric table + `ssurgo_summary.csv` | Field polygons filled by the Sustainability Index (every scored field); hover shows dominant soil, drainage class, texture (derived from clay/sand), clay/sand, OM, pH, and soil health. Only the six SSURGO fields carry the soil detail. |
| Geospatial — vegetation & environmental stress | Polygon choropleth + centroid markers | boundaries + field EDA + soil + phenology | Field polygons filled by a documented environmental-stress score (water, heat, erosion, vegetation); NDVI-variability markers (mean, std, range) sit on the fields with scenes. |

The environmental-stress score is a heuristic over the components available for
each field: water (seasonal rain vs 600/420 mm), heat (GDD vs 1600/2200), erosion
(`erosion_risk`), and vegetation (mean NDVI vs 0.5/0.2), averaged with `skipna`, so
fields without soil/NDVI use fewer components. It is relative and exploratory; the
scales are echoed into `farm_kpi_metrics.json` under `stress_scales`.

### Weather Health

Five multi-year panels (2021–2025) ignore the year selector and average or filter
over the selected growers:

| Panel | Figure type | Reads | What it shows |
| --- | --- | --- | --- |
| Weather — rainfall trends | Lines per year + record mean | daily weather | Monthly rainfall by year, Apr–Sep growing season shaded, and the five-year monthly mean. Covers all fields with weather. |
| Weather — climate anomalies | Two heatmaps | daily weather | Year × month precipitation (mm) and temperature (°C) anomalies against the 2021–2025 monthly record, with z-scores in hover. |
| Weather — temperature & growing degree days | Band + line; cumulative curves | daily weather | Monthly mean temperature with the min–max range, and cumulative GDD (mean method, base 10 °C) by year over Apr–Sep with the season mean marked. |
| Weather — seasonal variability | Box + all points | daily weather | Seasonal rainfall and GDD for every field-year (30 fields × 5 years), grouped by year, so within- and across-year spread is visible. |
| Weather — conditions vs crop outcome | Scatter + linear fit | daily weather + `seasonal_series.csv` | Mean NDVI against seasonal rainfall and GDD for the matched field-years (six fields × five years, n = 30), with `r` reported. |

Anomalies are relative to the five-year monthly record here, **not** a 30-year
climate norm, and the outcome panel is an exploratory association, not a yield
model. GDD uses the same convention as the field EDA (mean method, base 10 °C,
Apr–Sep) so the panels reconcile with `gdd_seasonal_mean`; the season window and
baseline years are echoed into `farm_kpi_metrics.json` under `weather_context`.

### Soil Health

Four panels share one `soil_metric_table()` from the shared lib, so the static
page and the app show identical values. The five metrics are documented
heuristics, not validated agronomic indices.

| Panel | Figure type | Reads | What it shows |
| --- | --- | --- | --- |
| Soil health — metric definitions | Table | `ssurgo_summary.csv` + field EDA + phenology | How each of the five metrics is built, what it represents, its scale and direction, and its field coverage. |
| Soil health — five-metric scorecard | Heatmap, 6 fields × 5 metrics | the metric table | One common sample (the six fields with soil). Colour is a common concern scale (0 = best, 100 = most concern) so higher-is-better and higher-is-worse metrics share one ramp; cell text is the metric's own score and hover shows its components. |
| Soil health — crop stress breakdown | Stacked bars + indicator marker | the metric table | The four components of the Crop Stress Indicator for the six soil fields; each contributes a quarter of the mean, so the stack top is the indicator. |
| Soil health — conservation & variability | Two ranked bar panels | the metric table + SSURGO map units | Conservation Priority (higher = more need) and Field Variability (higher = more heterogeneous), with component and map-unit detail in hover. |

The five metrics and their scales:

| Metric | How it is built | Represents | Coverage |
| --- | --- | --- | --- |
| **Soil Health Score** | Mean of OM/5 %, pH inside 6.5–7.0 (100, −40 per unit outside), CEC/30, AWC/6 in, erosion (low 100 / moderate 60 / high 30). | Inherent fertility and physical quality; higher is better. | 6 soil fields |
| **Sustainability Index** | Mean of rotation diversity (Shannon/ln 5), corn–soy balance (`1 − 2 × abs(corn share − 0.5)`), climate balance (`100 − mean water/heat stress`), and soil health where available. | Whether rotation, climate, and soil together support long-term productivity; higher is better. | 30 fields (soil part 6) |
| **Crop Stress Indicator** | Mean of water stress (rain vs 600/420 mm), heat stress (GDD vs 1600/2200), erosion stress, and vegetation stress (mean NDVI vs 0.5/0.2). | Combined environmental pressure; higher is worse. Not pest, disease, or nutrient stress. | 30 fields (erosion/veg 6) |
| **Conservation Priority Score** | Mean of soil-health deficit, erosion stress, water stress, and rotation-diversity deficit. | Where conservation practices would help most; higher = higher priority. A relative prioritisation, not a cost-benefit model. | 6 soil fields |
| **Field Variability Rating** | Mean of map-unit mix (1 − dominant map-unit share), clay CV/0.50, AWC CV/0.20, and pH SD/0.70, area-weighted from the field's SSURGO topsoil map units. | Within-field soil heterogeneity; higher = more heterogeneous. Not NDVI or yield variability. | 6 soil fields |

The scorecard, crop-stress breakdown, and conservation/variability panels cover
the six fields with SSURGO soil, so they are exploratory and labelled with that
coverage. The metrics use the pooled all-year NDVI for the vegetation component,
so they do not change with the year selector. Scales and per-field values are
echoed into `farm_kpi_metrics.json` under `soil_metric_scales`,
`soil_metric_coverage`, `soil_metric_means`, and `soil_metrics`.

### Key findings

The page closes with a wide **Key findings** section: a data-derived narrative (not a
figure) computed by the shared `key_findings()` helper from the same frames the
panels use, so the prose stays truthful. It tells the sustainability story in six
subsections — the sustainability headline, what drives it, where to act, climate
resilience, soils underpin sustainability, and what we don't know — and degrades to
whatever the data supports (for example, it reports `ne-grower`'s missing soil/NDVI
rather than inventing a score). The live app renders the same block and recomputes
it for the current grower/year selection.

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

`farm_kpi_dash_app.py` serves the same sustainability scorecard and panels with
grower, year, and ranking-metric callbacks.

| Flag | Default | Meaning |
| --- | --- | --- |
| `--run-name` | none | Informational only; the data dirs default to `assignment-2`/`assignment-3`. |
| `--host` | `127.0.0.1` | Bind host (local/dev only). |
| `--port` | `8050` | Bind port. |
| `--debug` | off | Enable Dash debug mode. |
| `--data-root` | `$DATA_PIPELINE_DATA_ROOT` | Runtime root, applied before import. |

The app also has three in-page controls: a **grower multi-select**, a **year
selector**, and a **"Rank fields by" dropdown** (seasonal rainfall, acreage, mean
NDVI, or soil health).

Year scope: only the NDVI panels (the per-grower NDVI bar, the NDVI-by-field box,
the NDVI-variability markers and vegetation stress component on the stress map,
and the map's NDVI-coverage legend) change with the year selector. Field count,
acreage, and rainfall are single-epoch field metrics, and the soil summaries have
no year, so those cards and panels stay constant across years. The weather
analysis panels and the monthly rainfall trend are multi-year by design and ignore
the year selector. Selecting `ne-grower` alone leaves the NDVI and soil panels
empty (rendered with "—"), because that grower has no scenes or soil.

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
