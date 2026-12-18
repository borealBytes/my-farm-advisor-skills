# Grower KPI Dashboard

An interactive, self-contained Plotly **sustainability** dashboard for **one
grower** in My Farm Advisor. One Python run reads data the pipeline already wrote,
keeps only the fields that belong to `--grower`, rolls them up into the
sustainability scorecard, and writes one HTML page plus a metrics JSON and a
manifest. It downloads nothing and re-computes no upstream product. (The subskill
and file names keep the `kpi` label; the page itself is the grower sustainability
dashboard.)

## Why this exists

The [farm KPI dashboard](../farm-kpi-dashboard/README.md) answers the
whole-operation sustainability question. This subskill answers the same question
for a single grower — "how sustainable is this grower's operation, what drives it,
and where should they act?" — across all of that grower's fields, in one page. It
is the grower-scoped companion to the all-growers dashboard, not a replacement for
it or for the per-topic EDA pages.

Both generators share one implementation: the KPI math and figures live in
`lib/farm_kpi.py` and the static page builder in `lib/farm_kpi_page.py`, so the
grower page and the all-growers page render the same panels from the same code and
can never drift apart. This subskill ships a **static page only**; the all-growers
subskill's opt-in local Dash app already filters by grower interactively.

## Sections

The page groups every panel under the same five named sections as the all-growers
dashboard, in this order, with the closing Key findings narrative last:

| # | Section | Panels |
| --- | --- | --- |
| 1 | **KPI** | Six-card sustainability scorecard; Sustainability Index by field; rotation, soil-quality, and water-vs-heat levers; fields, acreage, NDVI, and rainfall; soil health score and sub-scores |
| 2 | **Exploratory Visualizations** | Soil pH distribution; NDVI distribution by field; environmental correlations; field ranking |
| 3 | **Geospatial Analysis** | Field map — data coverage; sustainability & soil; vegetation & environmental stress |
| 4 | **Weather Health** | Rainfall trends; climate anomalies; temperature & GDD; seasonal variability; conditions vs crop outcome |
| 5 | **Soil Health** | Metric definitions; five-metric scorecard; crop-stress breakdown; conservation & variability |
| 6 | **Key findings** | The closing data-derived narrative |

The grouping is presentational and shared with the all-growers page; the only
difference is that every panel is scoped to the grower's fields. The page renders
each section as `<section class="section">` with an `<h2 class="section-title">`.

## KPIs

The KPI section leads with a six-card **sustainability scorecard**:

| Card | Definition | Coverage |
| --- | --- | --- |
| Sustainability Index | mean of rotation diversity, rotation balance, climate balance, and soil health | all the grower's fields (soil lever only where SSURGO soil exists) |
| Soil health score | heuristic composite of SSURGO components (see below) | the grower's fields with downloaded soil |
| Rotation diversity | `cdl_rotation_shannon / ln 5 × 100` (Shannon vs ln 5) | the grower's fields |
| Conservation Priority | mean of the soil/erosion/water/diversity deficits (higher = more need) | the grower's fields with soil |
| Climate balance | `100 − mean(water_stress, heat_stress)` | the grower's fields |
| Coverage | fields scored / total fields, growers, and soil coverage | — |

Field count, acreage, average NDVI, and average rainfall appear as KPI panels, not
cards. The scorecard numbers do not share one population: the index covers every
field while its soil lever covers only the fields with downloaded soil, and NDVI
covers only the fields with scenes. Each card and panel carries its own coverage
note, and a grower with no downloaded NDVI or soil (for example `ne-grower`) shows
missing rather than being dropped.

## Soil health score

A documented heuristic, 0–100, the mean of five sub-scores:

- **Organic matter** — `min(avg_om_pct / 5, 1) × 100`
- **pH** — `100 − min(|pH − nearest edge of 6.5–7.0| × 40, 100)`
- **CEC** — `min(avg_cec / 30, 1) × 100`
- **Available water** — `min(total_aws_inches / 6, 1) × 100`
- **Erosion risk** — `low=100`, `moderate=60`, `high=30`

`drainage_class` and `ph_constraint` are shown as flags, not scored. This is a
heuristic composite of SSURGO summary components, not a validated agronomic
index. The full definitions, scales, and the five-metric soil-health section are
documented in [GUIDE.md](GUIDE.md) and in the
[all-growers README](../farm-kpi-dashboard/README.md).

## Current run (assignment-3)

The three growers each have ten fields. The values below are for the current
`assignment-3` run and come straight from each grower's `grower_kpi_metrics.json`:

| Grower | Fields | Acres | Avg NDVI | Seasonal rain | Sust. index | Soil health | Rotation (Shannon) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `ia-grower` | 10 | 5,585 | 0.378 | 578 mm | 72/100 | 90/100 | 0.74 |
| `il-grower` | 10 | 6,400 | 0.396 | 536 mm | 59/100 | 69/100 | 0.61 |
| `ne-grower` | 10 | 5,020 | — | 446 mm | 31/100 | — | 0.44 |

`ne-grower` has boundaries and weather but no downloaded NDVI or soil, so its NDVI
and soil KPIs are reported as missing (its Sustainability Index still computes from
rotation and climate). Each grower has three fields with SSURGO soil and three with
downloaded scenes (none for `ne-grower`).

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
  the real field polygons behind the geospatial maps.

Run the static `field-eda` and `ndvi-phenology-eda` generators first so their
CSVs exist. The generator loads every grower once, then keeps only the requested
grower's fields.

## Outputs

```
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/grower-kpi-dashboard/output/<grower>/<run-name>/
```

| Artifact | Kind | Story |
| --- | --- | --- |
| `grower_kpi_dashboard.html` | page | Sustainability dashboard for one grower, grouped into five named sections plus a closing Key findings narrative. |
| `grower_kpi_metrics.json` | table | Computed KPI values for the grower, the sustainability scorecard (index, four lever means, coverage), the soil-score and soil-metric scales, coverage, per-field values, and weather-analysis context. |
| `manifest.json` | manifest | Parameters (including the grower), inputs, artifacts, KPI headline, caveats. |

All outputs are runtime artifacts and stay out of Git.

## Usage

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd my-farm-advisor/data-pipeline
./scripts/install.sh --non-interactive --force-refresh --no-install-deps --persist none
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py" \
  --grower ia-grower --run-name assignment-3 \
  --share-dir "${DATA_PIPELINE_DATA_ROOT}/dashboard-share/interactive"
```

`--grower` is required. Run it once per grower (`ia-grower`, `il-grower`,
`ne-grower`) to produce one page each. The generator prints a JSON summary with
the output directory, the share directory, and the headline KPI values.

### Flags

| Flag | Default | Meaning |
| --- | --- | --- |
| `--grower` | required | Grower slug to scope the dashboard to (e.g. `ia-grower`). |
| `--run-name` | `default` | Output subdirectory under `eda/grower-kpi-dashboard/output/<grower>/`. |
| `--field-eda-dir` | `eda/field-eda/output/assignment-2` | Override the field EDA input directory. |
| `--phenology-dir` | `eda/ndvi-phenology-eda/output/assignment-3` | Override the phenology input directory. |
| `--share-dir` | none | If set, copy the HTML page into this directory. |
| `--out-dir` | runtime default | Absolute output override. |
| `--data-root` | `$DATA_PIPELINE_DATA_ROOT` | Runtime root, applied before import. |

## Verify

```bash
OUT="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/grower-kpi-dashboard/output/ia-grower/assignment-3"
ls -1 "$OUT" | wc -l                                        # 3 files
grep -c 'Plotly.newPlot' "$OUT/grower_kpi_dashboard.html"   # figure count
python3 -m json.tool "$OUT/manifest.json" >/dev/null && echo ok
```

A repeated run with identical inputs produces byte-identical output.

## Known Limits

- The soil health score is a documented heuristic composite, not a validated agronomic index.
- Average NDVI is the mean of cloud-screened scene values — a greenness index, not a biophysical crop variable.
- Average rainfall pools per-field NASA POWER means; fields sharing a weather cell are not independent samples.
- The maps are schematic (real field polygons, no basemap tiles), not tiled basemaps.
- NDVI and soil cover only the grower's fields with downloaded data; `ne-grower` has neither, so those KPIs are reported as missing.
- The page is a few megabytes because Plotly.js is inlined; serve it, do not email it. Plotly needs JavaScript enabled.

## See Also

- [SKILL.md](SKILL.md) — routing entrypoint.
- [GUIDE.md](GUIDE.md) — KPI definitions, sections, flags, determinism, troubleshooting.
- [INDEX.md](INDEX.md) — file-level navigation.
- [PROVENANCE.md](PROVENANCE.md) — sources, licences, and policy.
- [../farm-kpi-dashboard/README.md](../farm-kpi-dashboard/README.md) — the all-growers roll-up.
