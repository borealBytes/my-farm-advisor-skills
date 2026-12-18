# Farm KPI Dashboard

An interactive, self-contained Plotly **sustainability** dashboard for My Farm
Advisor. One Python run reads data the pipeline already wrote, rolls it up into a
sustainability scorecard with per-grower breakdowns, and writes one HTML page plus
a metrics JSON and a manifest. It downloads nothing and re-computes no upstream
product. (The subskill and file names keep the `kpi` label; the page itself is the
sustainability dashboard.)

## Why this exists

The farm EDA, field EDA, phenology, soil, and weather outputs each answer one
question. This subskill tells one analytical story over them — **how sustainable
is this operation, what drives it, and where should we act?** The Sustainability
Index is a composite of four levers (rotation diversity, rotation balance, climate
balance, and soil health); Conservation Priority flags where intervention earns
the most; and every other panel is evidence for or context around that claim. It is
the dashboard-companion to the per-topic EDA pages, not a replacement for them.

## Sections

Both surfaces group every panel under five named sections, in this order, with the
closing Key findings narrative last:

| # | Section | Panels |
| --- | --- | --- |
| 1 | **KPI** | Six-card sustainability scorecard; Sustainability Index by field; rotation, soil-quality, and water-vs-heat levers; fields, acreage, NDVI, and rainfall by grower; soil health score and sub-scores |
| 2 | **Exploratory Visualizations** | Soil pH distribution; NDVI distribution by field; environmental correlations; field ranking |
| 3 | **Geospatial Analysis** | Field map — data coverage; sustainability & soil; vegetation & environmental stress |
| 4 | **Weather Health** | Rainfall trends; climate anomalies; temperature & GDD; seasonal variability; conditions vs crop outcome |
| 5 | **Soil Health** | Metric definitions; five-metric scorecard; crop-stress breakdown; conservation & variability |
| 6 | **Key findings** | The closing data-derived narrative |

The grouping is presentational — it makes the existing panel families explicit and
does not change any figure or its inputs. The static page renders each section as
`<section class="section">` with an `<h2 class="section-title">`; the Dash app
renders the same sections from its `SECTIONS` list, with the six-card scorecard inside the
KPI section.

## KPIs

The KPI section leads with a six-card **sustainability scorecard**:

| Card | Definition | Coverage |
| --- | --- | --- |
| Sustainability Index | mean of rotation diversity, rotation balance, climate balance, and soil health | all fields (soil lever only where SSURGO soil exists) |
| Soil health score | heuristic composite of SSURGO components (see below) | fields with downloaded soil |
| Rotation diversity | `cdl_rotation_shannon / ln 5 × 100` (Shannon vs ln 5) | all fields |
| Conservation Priority | mean of the soil/erosion/water/diversity deficits (higher = more need) | fields with soil |
| Climate balance | `100 − mean(water_stress, heat_stress)` | all fields |
| Coverage | fields scored / total fields, growers, and soil coverage | — |

The operation-context numbers — field count, acreage, average NDVI, and average
rainfall — still appear as KPI panels rather than cards, so nothing is lost.

The scorecard numbers do not share one population: the index covers every field
while its soil lever covers only the fields with downloaded soil, and NDVI covers
only the fields with scenes. Each card and panel carries its own coverage note, and
`ne-grower` (boundaries and weather only) shows missing rather than being dropped.

## Soil health score

A documented heuristic, 0–100, the mean of five sub-scores:

- **Organic matter** — `min(avg_om_pct / 5, 1) × 100`
- **pH** — `100 − min(|pH − nearest edge of 6.5–7.0| × 40, 100)`
- **CEC** — `min(avg_cec / 30, 1) × 100`
- **Available water** — `min(total_aws_inches / 6, 1) × 100`
- **Erosion risk** — `low=100`, `moderate=60`, `high=30`

`drainage_class` and `ph_constraint` are shown as flags, not scored. This is a
heuristic composite of SSURGO summary components, not a validated agronomic
index.

## Sustainability Index

The headline composite (0–100, higher is better) is the per-field mean of four
levers:

- **Rotation diversity** — `cdl_rotation_shannon / ln 5 × 100`.
- **Rotation balance** — `(1 − |corn_share − 0.5| × 2) × 100`, corn–soy evenness.
- **Climate balance** — `100 − mean(water_stress, heat_stress)`.
- **Soil health** — the SSURGO composite below (skipped where soil is absent).

The index is computable for every field (rotation, balance, and climate need only
field data), so the headline figure covers all 30 fields; the soil lever
contributes for the six with SSURGO soil. **Conservation Priority** (0–100, higher
= more need) is the mean of the soil, erosion, water, and rotation-diversity
deficits, computed only where soil exists, so it points to where intervention earns
the most. Reference scales and the per-field values are in
`farm_kpi_metrics.json`; the top-level `sustainability` block echoes the index mean,
the four lever means, the per-grower index means, and the coverage.

## Soil health section

Four panels explain and compare five composite metrics for the fields with
SSURGO soil, using one shared `soil_metric_table()`:

| Panel | Figure | What it shows |
| --- | --- | --- |
| Metric definitions | Table | How each metric is built, what it represents, its scale and direction, and its coverage. |
| Five-metric scorecard | Heatmap (6 × 5) | Soil Health, Sustainability, Crop Stress, Conservation Priority, and Field Variability on one common sample; colour is a shared concern scale (0 = best), text is the score. |
| Crop-stress breakdown | Stacked bars | Water, heat, erosion, and vegetation contributions to the Crop Stress Indicator. |
| Conservation & variability | Two ranked bars | Conservation Priority (higher = more need) and Field Variability (higher = more heterogeneous). |

The metrics are documented heuristics: Soil Health, Conservation Priority, and
Field Variability cover the six fields with SSURGO soil, while Sustainability and
Crop Stress cover all 30 fields from the components each one has. Field
Variability is within-field soil heterogeneity from SSURGO map units, not NDVI or
yield variability. Scales and per-field values are in `farm_kpi_metrics.json`.

## Exploratory panels

Beyond the six-card scorecard, both surfaces add four exploratory panels:

| Panel | Figure | Reads | What it shows |
| --- | --- | --- | --- |
| Soil pH distribution | Histogram + points | `ssurgo_summary.csv` | Topsoil pH across the soil fields, 6.5–7.0 ideal band shaded, mean marked. |
| NDVI distribution by field | Box + points | `seasonal_series.csv` | Per-scene NDVI for each field with scenes. |
| Environmental correlations | Heatmap | field EDA + soil + phenology | Pearson r among environmental variables; small sample. |
| Field ranking | Bar | field EDA / soil / phenology | Fields ranked by rainfall, NDVI, soil health, or acreage. |

The pH and correlation panels cover only the fields with soil/NDVI data (six
fields here), so they are exploratory, not statistical; the rainfall-ranking panel
covers all fields with weather. The live Dash app adds the field-ranking metric
dropdown.

### Weather analysis

Five multi-year panels (2021–2025) connect environmental conditions to farm
outcomes. They ignore the year selector and respond to the grower filter:

| Panel | Figure | What it shows |
| --- | --- | --- |
| Rainfall trends | Lines per year + record mean | Monthly rainfall by year, Apr–Sep growing season shaded; all fields with weather. |
| Climate anomalies | Two heatmaps | Year × month precipitation (mm) and temperature (°C) anomalies against the 2021–2025 record, with z-scores. |
| Temperature & GDD | Band + cumulative curves | Monthly mean temperature range, and cumulative GDD (mean method, base 10 °C) by year over Apr–Sep. |
| Seasonal variability | Box + all points | Seasonal rainfall and GDD for every field-year (30 fields × 5 years), grouped by year. |
| Conditions vs crop outcome | Scatter + fit | Mean NDVI against seasonal rainfall and GDD for the matched field-years (six fields × five years, n = 30), with `r`. |

Anomalies are relative to the **five-year** monthly record, not a 30-year climate
norm, and the outcome panel is an exploratory association, not a yield model. GDD
matches the field EDA (mean method, base 10 °C, Apr–Sep); the season window and
baseline years are echoed into `farm_kpi_metrics.json` under `weather_context`.

### Geospatial maps

Two schematic maps (real field polygons, no basemap tiles) sit alongside the
panels:

- **Sustainability & soil** — field polygons filled by the Sustainability Index
  (computable for every scored field, so the map fills more than the soil fields);
  hover shows dominant soil, drainage class, texture (derived from clay/sand),
  clay, sand, organic matter, pH, and soil health. Only the six SSURGO fields carry
  the soil detail; the rest show `—`.
- **Vegetation & environmental stress** — polygons filled by a documented,
  relative environmental-stress score (water, heat, erosion, vegetation), with
  NDVI-variability markers (mean, std, range) on the fields with scenes.

The stress scales are echoed into `farm_kpi_metrics.json` under `stress_scales`.

## Key findings

The dashboard's closing **Key findings** panel tells the sustainability story from
the same data as the panels, so it moves with the numbers. Values below are for the
current `assignment-3` run.

**The sustainability headline**

- The mean Sustainability Index is 54/100 (range 5–74 across 30 fields) — the
  composite of the rotation, climate, and soil levers.
- Mean index by grower: `ia-grower` 72, `il-grower` 59, `ne-grower` 31.
- Most sustainable: `ia-4` (74/100); least: `ne-6` (5/100).

**What drives it**

- Lever means (/100): rotation diversity 37, rotation balance 66, climate balance
  54, soil health 80.
- The binding lever is rotation diversity at 37/100 — lifting it raises the
  composite most.
- Rotation diversity spans 0–83/100; the lowest fields carry corn-heavy rotations.

**Where to act**

- Conservation Priority is highest on `il-3` (54/100): target cover crops, rotation
  diversification, and reduced tillage there.
- Top intervention targets: `il-3` (54), `il-2` (40), `il-1` (40).
- Widen rotations first on `il-3` (0) and `ne-2` (0) — the least diverse fields.
- Sample and manage `il-3` (79) and `ia-3` (74) by zone — their within-field
  variability is highest.

**Climate resilience**

- Climate balance averages 54/100 (100 − mean water and heat stress).
- Across 2021–2025 the driest year was **2023** (391 mm seasonal) and the wettest
  **2024** (626 mm); 2023 ran hottest (1,957 GDD).
- Seasonal rainfall and heat move inversely (r = −0.69 over 150 field-years): dry
  years run hot, compounding climate stress.

**Soils underpin sustainability**

- Healthiest soil: `ia-1` (91), `ia-2` (90), `ia-3` (88).
- Weakest soil: `il-3` (soil health 60, conservation priority 54) — the soil lever
  drags its index down.
- Soil health tracks organic matter, pH, CEC, and texture (clay–sand r = −0.96,
  organic matter–pH 0.89, pH–CEC 0.87; n = 6, exploratory).
- Across the fields with soil: organic matter 2.6–9.4%, pH 6.31–6.99, CEC
  15.1–32.8 meq, available water 2.8–11.6 in.

**What we don't know**

- 30 of 30 fields carry a Sustainability Index; the soil lever covers 6 (SSURGO
  extent).
- No soil or NDVI data yet for `ne-grower`, so those fields are unscored on the
  soil lever.
- Season is fixed to the 2021–2025 window; plan drought contingencies around the
  2023 pattern (391 mm seasonal) and watch drainage in the wet years.

## Inputs

Read from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`, never downloaded here:

- `eda/field-eda/output/assignment-2/field_metrics.csv` — field count, acreage,
  precipitation, GDD, rotation columns. Override with `--field-eda-dir`.
- `eda/ndvi-phenology-eda/output/assignment-3/field_phenology_metrics.csv` and
  `seasonal_series.csv` — peak and per-scene NDVI. Override with
  `--phenology-dir`.
- `growers/<grower>/farms/<farm>/fields/<field>/soil/ssurgo_summary.csv` — the
  SSURGO summary components behind the soil health score.
- `growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv` — the
  per-field NASA POWER daily weather behind the rainfall-trend and weather-analysis
  panels (temperature, precipitation, and derived GDD).
- `growers/<grower>/farms/<farm>/fields/<field>/boundary/field_boundary.geojson` —
  the real field polygons behind the two geospatial maps.

Run the static `field-eda` and `ndvi-phenology-eda` generators first so their
CSVs exist.

## Outputs

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/farm-kpi-dashboard/output/<run-name>/
```

| Artifact | Kind | Story |
| --- | --- | --- |
| `farm_kpi_dashboard.html` | page | Sustainability dashboard grouped into five named sections (KPI, Exploratory Visualizations, Geospatial Analysis, Weather Health, Soil Health) plus a closing Key findings narrative. |
| `farm_kpi_metrics.json` | table | Computed KPI values, the sustainability scorecard (index, four lever means, per-grower index means, coverage), the soil-score and soil-metric scales, coverage, per-field values, and weather-analysis context. |
| `manifest.json` | manifest | Parameters, inputs, artifacts, KPI headline, caveats. |

All outputs are runtime artifacts and stay out of Git.

## Usage

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd my-farm-advisor/data-pipeline
./scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py" \
  --run-name assignment-3 \
  --share-dir "${DATA_PIPELINE_DATA_ROOT}/dashboard-share/interactive"
```

The generator prints a JSON summary with the output directory, the share
directory, and the headline KPI values.

## Live Dash app (opt-in)

The same scorecard is also available as a live local Plotly Dash app — one server
with a grower multi-select, a year selector, and a field-ranking metric dropdown
that recompute the six-card scorecard and all twenty-six panels. It is additive and
**local/dev only**: it binds `127.0.0.1`, has no authentication, and the static
self-contained page stays the canonical deliverable.

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/farm_kpi_dash_app.py" \
  --host 127.0.0.1 --port 8050
# then open http://127.0.0.1:8050/
```

- **Year scope**: only the NDVI panels (per-grower NDVI bar, NDVI-by-field box,
  NDVI-variability markers and the vegetation component of the stress map, and
  the map's coverage legend) change with the year; field count, acreage, and
  rainfall are single-epoch and soil has no year, so the app labels that. The
  monthly rainfall trend, the five weather-analysis panels, and the soil-health
  section (pooled all-year NDVI) are multi-year by design and ignore the year
  selector.
- **Missing coverage**: `ne-grower` has no NDVI or soil, so those cards/panels
  render empty with an explicit "—".
- **Shared logic**: both the static page and the app import
  [`../../data-pipeline/src/scripts/lib/farm_kpi.py`](../../data-pipeline/src/scripts/lib/farm_kpi.py),
  so the numbers are identical.
- **Dependency**: `dash>=2.17`, listed in `data-pipeline/requirements.txt`.
- **Not a replacement**: the app serves an ephemeral process and is never
  committed; the HTML page, JSON, and manifest are the deliverables.

## Linking the hub

`dashboard-share/index.html` carries a **Farm KPI dashboard** card linking
`interactive/farm_kpi_dashboard.html`, produced with `--share-dir`. The static
grower maps, farm reports, and the other interactive EDA pages stay where they
are.

## Verify

```bash
OUT="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/farm-kpi-dashboard/output/assignment-3"
ls -1 "$OUT" | wc -l                                       # 3 files
grep -c 'Plotly.newPlot' "$OUT/farm_kpi_dashboard.html"    # figure count
python3 -m json.tool "$OUT/manifest.json" >/dev/null && echo ok

# Shared smoke test: caption helper + full page build (skips without runtime inputs)
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/tests/smoke_kpi_dashboard.py"
```

A repeated run with identical inputs produces byte-identical output.

## Known Limits

- The soil health score is a documented heuristic composite, not a validated agronomic index; erosion risk is `moderate` and pH constraint is `none` for every field with soil here, so those sub-scores do not vary.
- Average NDVI is the mean of cloud-screened scene values — a greenness index, not a biophysical crop variable.
- Average rainfall pools per-field NASA POWER means; fields sharing a weather cell are not independent samples.
- The centroid map is schematic (field centroids on a country outline), not a tiled basemap.
- NDVI and soil cover only the fields with downloaded data; `ne-grower` has neither, so those KPIs are reported as missing.
- The page is a few megabytes because Plotly.js is inlined; serve it, do not email it. Plotly needs JavaScript enabled.

## See Also

- [SKILL.md](SKILL.md) — routing entrypoint.
- [GUIDE.md](GUIDE.md) — KPI definitions, sections, determinism, troubleshooting.
- [INDEX.md](INDEX.md) — file-level navigation.
- [PROVENANCE.md](PROVENANCE.md) — sources, licences, and policy.
- [../plotly-interactive-dashboard/README.md](../plotly-interactive-dashboard/README.md) — the per-dashboard interactive companion.
