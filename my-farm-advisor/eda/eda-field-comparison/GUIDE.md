---
name: eda-field-comparison
description: >
  Field-level exploratory analysis for multi-field, multi-farm datasets built from
  field boundaries, CDL crop history, and NASA POWER weather. Produces static
  boundary maps, field-geometry comparisons, crop-sequence heatmaps, and farm-year
  climate-space figures with supporting CSV tables.
version: 0.4.0
author: Boreal Bytes
tags: [eda, fields, boundaries, geometry, cdl, weather, comparison, maps]
---

# Workflow: eda-field-comparison

## Purpose

Use this workflow when a farm dataset has multiple fields across one or more
farms and the question is comparative rather than predictive:

- How do field sizes, shapes, and layouts differ within and across farms?
- What crop did each field grow, and which fields rotate?
- How do growing-season temperature and precipitation differ by farm and year?

The module is reusable. Assignment 2 is the first dataset profile, stored in
[`profiles/assignment2.json`](profiles/assignment2.json). Assignment-specific
paths and years do not live in the plotting code.

## Phase status

| Phase | Scope | Status |
|---|---|---|
| Phase 1 | Shared contract/load/derive layer, A2, B1, C3 | Implemented and reviewed |
| Phase 2 | A1, A3, B2, B3, C1, C2 | Implemented, reviewed, and committed |
| Phase 3 | Read-only synthesis and reproducibility package | Implemented, committed, reviewed |
| A4 addendum | Field-boundary geometry comparison plus output-catalog, synthesis, and validation extension | Implemented, pending review |

All ten figures share the same contract, loaders, style, manifest, and CSV
conventions. Phase 2 adds sample coverage, composition, rotation-transition,
climatology, and distribution views without changing the Phase 1 figure layout
or the weather-unit rule (POWER cell, not field). The A4 addendum extends the
field-boundary category with a projected geometry comparison built only from the
existing validated boundaries; it does not change A1-A3. Phase 3 reads only the
approved field-comparison outputs; it does not regenerate figures or re-read raw
data for new analysis.

## When to use

- The dataset has per-field boundaries, a multi-year crop layer, and daily weather.
- The analysis compares fields, years, or farms descriptively.
- You need static, reproducible figures for review or a later report layer.

## When not to use

- The question needs yield, management, inputs, or soil. Those data are absent here.
- The question needs causal or inferential farm-level claims.
- The question needs 2024/2025 crop history. The tabular CDL window is 2019-2023.
- You need a dashboard, HTML report, or presentation. The module stops at figures, tables, and a short Markdown synthesis.

## Data contract

Inputs are read from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/...`.
The run fails fast if any check fails.

| Layer | Expected |
|---|---|
| Farms | 3, declared in the profile |
| Fields | 10 per farm, 30 total, unique and disjoint |
| Crop mix | 5 Corn + 5 Soybeans per farm |
| Boundary | `boundary/field_boundaries.geojson`, EPSG:4326, source `usda_csb_fiboa`, valid geometry, populated properties |
| County outlines | Local `shared/geoadmin/l2_counties/counties_usa.parquet` or `.geojson`, Census TIGER 2025, one valid outline per farm county |
| CDL | `<prefix>_cdl_2019_2023_full_composition.csv`, years 2019-2023, all 10 fields each year, `crop_source=cdl` |
| Weather | `fields/*/weather/daily_weather.csv`, 1,826 rows per field, 2021-01-01 to 2025-12-31, seven variables, no nulls or duplicates |
| CSB selection diagnostics | `manifests/csb_farm_expansion.json`, read only for eligible-pool counts and size-quintile range metadata |
| Soil | Not read |

County outlines are an optional profile layer. Assignment 2 declares it and reads
the existing local geoadmin payload; the module never downloads it. The contract
checks the source, 2025 vintage, CRS, geometry validity, county name, and that all
field representative points fall inside the matching county.

The CSB selection manifest is used only for A3 coverage metadata: eligible counts
by crop and the min/max area of each size quintile. The module does not read
individual eligible geometries and does not rebuild the eligible pool. The
contract verifies that eligible counts sum to their crop total, ranges are ordered
and non-overlapping, and every sampled field's area falls inside its recorded
quintile.

### Independent units

| Data | Unit | Assignment 2 n |
|---|---|---:|
| Boundaries | field | 30 |
| CDL | field-year | 150 |
| CDL transitions | field transition | 120 |
| Weather | NASA POWER grid cell | 5 (IL 1, IA 2, NE 2) |
| Monthly cell-year | cell-year-month | 300 |
| Farm-year climate | farm-year | 15 |

Weather is not replicated per field. The module groups cells by
`(round(lat/0.5) x 0.5, round(lon/0.625) x 0.625)` and validates that fields in
the same cell share an identical daily series. Any figure that uses weather uses
cell-year or farm-year aggregates, never 30 independent field series.

## Figure catalog

| ID | Output | Question | Comparison level |
|---|---|---|---|
| A1 | `figures/a1_field_size_distribution.png` + `tables/a1_field_size_distribution.csv` | How balanced is the sample by size, crop, and farm? | Across fields within a farm; across farms |
| A2 | `figures/a2_boundary_maps.png` + `tables/a2_field_boundaries.csv` | Where are the fields, how are they clustered or spread, and does layout differ by farm? | Across fields within a farm; across farms |
| A3 | `figures/a3_sample_coverage.png` + `tables/a3_eligible_quintiles.csv` + `tables/a3_selected_fields.csv` | How completely does the 10-field selection cover the eligible CSB size strata? | Selected vs eligible pool by farm and crop |
| A4 | `figures/a4_boundary_geometry.png` + `tables/a4_boundary_geometry.csv` + `tables/a4_boundary_geometry_summary.csv` | How do field size and shape vary within and across farms? | Across fields within a farm; across farms |
| B1 | `figures/b1_crop_sequence.png` + `tables/b1_dominant_crop.csv` + `tables/b1_rotation_summary.csv` | What crop did each field grow each year, and which fields are continuous corn vs rotated? | Within-field temporal; across fields; across farms |
| B2 | `figures/b2_crop_composition.png` + `tables/b2_crop_composition.csv` + `tables/b2_crop_composition_summary.csv` | What is the crop mix and minor-class share each year? | Farm-year; across farms |
| B3 | `figures/b3_rotation_transitions.png` + `tables/b3_rotation_transitions.csv` + `tables/b3_rotation_summary.csv` | How persistent are corn and soybeans across farms? | Field transition; across farms |
| C1 | `figures/c1_seasonal_climatology.png` + `tables/c1_seasonal_climatology.csv` | What are the seasonal temperature and precipitation envelopes? | Farm-month; five-year temporal |
| C2 | `figures/c2_growing_season_distributions.png` + `tables/c2_growing_season_cells.csv` + `tables/c2_growing_season_summary.csv` | How variable are seasons, and do grid cells separate? | POWER cell-year; across farms |
| C3 | `figures/c3_climate_space.png` + `tables/c3_climate_space.csv` | Do the farms occupy distinct precipitation/GDD envelopes, and which years were hot or dry? | Across farms; five-year temporal |

**A1 — field-size distribution.** Purpose: show whether the 10-field sample is
balanced by size, crop, and farm and how much of each farm's selected area sits in
a few large fields. The figure draws one sorted bar panel per farm, colours bars
by boundary crop, marks the within-farm median, and labels each bar with area in
hectares. The CSV adds within-farm rank, share of farm area, cumulative area share,
and each field's ratio to its farm median. This is a description of the selected
fields, not a county size distribution.

**A2** draws one projected panel per farm, overlays the locally cached county
boundary, colours fields by boundary crop, places field IDs around their polygons
with leader lines and collision avoidance, and adds a scale bar and north arrow.
Panel titles report total area, area range, and crop counts; the table adds
projected geometry metrics (area, perimeter, Polsby-Popper compactness, centroid,
bounding box) and the county-outline source/vintage. The crop class reference is
CDL 2023: the displayed value comes from the CSB boundary label, which matches the
CDL 2023 dominant class on all 30 fields. The 2024 CSB ingest year is not an
observation year.

**A4 — field-boundary geometry comparison.** Purpose: add the second
field-boundary statistical visualization and a dedicated shape comparison. The
left panel plots projected field area against Polsby-Popper compactness
(`4πA/P²`, where 1.0 is a circle and a square is about 0.785), colours points by
farm, distinguishes Corn and Soybeans by marker, and annotates per-farm and
pooled descriptive Spearman values. The right panel shows compactness
distributions by farm with medians and sample sizes. Area and perimeter are
computed from each field polygon in its farm's UTM zone (EPSG:32614/32615/32616).
One CSV records the 30 field-level geometry metrics; the summary CSV records the
three farm rows plus an `ALL` row with medians, ranges, crop-specific medians,
and descriptive correlations. A4 reuses only the existing boundary geometries
and adds no new data; it describes the 30 selected fields, not a statewide field
population, and supports no management, productivity, or edge-effect claim.

**A3 — selected vs eligible sample coverage.** Purpose: document how the sampled
fields cover the existing eligible CSB pool by crop and size quintile, without
claiming statistical representativeness. The figure shows each eligible quintile's
area range as a horizontal band, the number of eligible fields, and each selected
field as a filled marker (new field drawn from the pool) or an open marker
(pre-existing field retained outside the pool). One CSV records the eligible counts
and area ranges; the other records each selected field's crop, area, origin, and
assigned quintile. The equal-width quintiles are a design stratum, not population
quantiles.

**B1** draws a fields-by-year categorical heatmap per farm with the existing crop
colour scheme. Rows are sorted into four pattern groups: CC (continuous corn),
CS-ALT (strict annual corn–soybean alternation), CS-MIX (both crops present but at
least one same-crop repeat), and MX (any other class, including fallow). This
separates strict alternation from other corn–soybean sequences. Cells show the
highest-share CDL class for that field-year. The long table has 150 field-year
rows; the summary table has 30 field rows and includes `sequence_pattern` and
`strict_alternation`.

**B2 — farm-year crop composition.** Purpose: show how the area-weighted crop mix
changes across 2019–2023 and how much area is in minor classes or unmapped. The
top row stacks Corn, Soybeans, minor CDL classes, and Unmapped / No Data to 100% of
selected-field area for each farm-year. The lower panels isolate minor-class share
and unmapped share so small values remain visible. Class area is field area times
the CDL pixel share; the long CSV keeps every farm-year-class row and the summary
CSV gives the four headline shares per farm-year.

**B3 — rotation transition comparison.** Purpose: compare same-crop persistence
and corn–soybean switching across farms using observed consecutive-year dominant
crops. The figure shows a row-normalised 2×2 transition matrix per farm plus a bar
panel of same-crop persistence for Corn and Soybeans. Each field contributes four
transitions (2019→2020 through 2022→2023, 120 total). The heatmaps use only
transitions where both years are Corn or Soybeans; other and fallow transitions
remain in the long CSV. Persistence is a descriptive share, not a probability
model.

**C1 — seasonal climatology.** Purpose: show the within-year temperature and
precipitation envelope for each farm and separate the growing season from the rest
of the year. The figure plots monthly mean temperature and monthly precipitation
as farm means across POWER cell-years, with observed min–max bands. The CSV records
farm-month means, minima, maxima, cell counts, year counts, and cell-year counts.
Bands are observed ranges, not confidence intervals.

**C2 — growing-season distributions.** Purpose: show season-to-season variability
in April–September precipitation and growing-season GDD and whether the POWER cells
within a farm separate. Each point is a cell-year; a horizontal bar marks the mean
of the cell's five years; a diamond marks the farm mean across its cells. The CSV
keeps cell-year metrics and per-cell summaries. Points within a cell are years, not
independent field replicates, so no distributional test is applied.

**C3** plots 15 farm-year points (filled, with a two-digit year inside each marker)
over 25 cell-year points (open) in April–September precipitation and
growing-season GDD space, with a light convex hull per farm. The Spearman value in
the annotation is descriptive, not a hypothesis test. The farm-year mean is the
unweighted mean of the distinct POWER cells in that farm-year; each cell counts
once regardless of how many fields it contains.

GDD is defined on the figure and in the table notes:

`GDD = sum over 1 Apr-30 Sep of max(((T2M_MAX + T2M_MIN) / 2) clipped to [10, 30] C - 10, 0)`

## Outputs

Default output root:

`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-comparison/<profile>/`

```text
assignment2/
├── figures/
│   ├── a1_field_size_distribution.png
│   ├── a2_boundary_maps.png
│   ├── a3_sample_coverage.png
│   ├── a4_boundary_geometry.png
│   ├── b1_crop_sequence.png
│   ├── b2_crop_composition.png
│   ├── b3_rotation_transitions.png
│   ├── c1_seasonal_climatology.png
│   ├── c2_growing_season_distributions.png
│   └── c3_climate_space.png
├── tables/
│   ├── a1_field_size_distribution.csv
│   ├── a2_field_boundaries.csv
│   ├── a3_eligible_quintiles.csv
│   ├── a3_selected_fields.csv
│   ├── a4_boundary_geometry.csv
│   ├── a4_boundary_geometry_summary.csv
│   ├── b1_dominant_crop.csv
│   ├── b1_rotation_summary.csv
│   ├── b2_crop_composition.csv
│   ├── b2_crop_composition_summary.csv
│   ├── b3_rotation_transitions.csv
│   ├── b3_rotation_summary.csv
│   ├── c1_seasonal_climatology.csv
│   ├── c2_growing_season_cells.csv
│   ├── c2_growing_season_summary.csv
│   └── c3_climate_space.csv
├── synthesis/
│   ├── key_findings.md
│   ├── key_metrics.csv
│   ├── figure_index.csv
│   ├── validation_summary.json
│   └── README.md
└── run_manifest.json
```

Figures are 300 dpi PNGs. Tables are UTF-8 CSV. `run_manifest.json` records the
profile, input paths, row counts, all validation checks, POWER-cell groups, county
layer source/vintage, and the profile's limitations.

Generated figures, tables, manifests, and synthesis outputs stay outside Git. Do
not commit them.

## Synthesis (Phase 3)

The synthesis layer turns the approved outputs into a review-ready package
without changing any figure, table, or analytical method.

| Output | Purpose |
|---|---|
| `key_findings.md` | Nine plain-language findings with observation level, agricultural context, figure reference, and traceability |
| `key_metrics.csv` | Long-format ledger: every number in the findings with source table and source columns |
| `figure_index.csv` | One row per figure: question, observation level, takeaway, limitation, and paths |
| `validation_summary.json` | Frozen Phase 2 commit, contract result, counts, source/figure/table hashes, and environment |
| `README.md` | Reading and verification guide |

Observation levels are explicit: field, farm group, and weather grid. Crop
history is 2019-2023 and weather is 2021-2025; the overlap is 2021-2023. The
findings state the purposive selection, the 30-field sample, and the five shared
POWER cells up front.

The builder refuses to run if any approved figure or table hash differs from the
frozen approved-output snapshot (Phase 2 plus the A4 geometry addendum). The
verifier is read-only and checks hashes, row counts, composition closure,
transition accounting, A4 geometry consistency, metric traceability, finding
traceability, and Phase 2 commit ancestry.

## Running

From the repository root:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
python my-farm-advisor/eda/eda-field-comparison/scripts/run_field_eda.py --list
python my-farm-advisor/eda/eda-field-comparison/scripts/run_field_eda.py --profile assignment2
```

Useful options:

- `--figures a1,a3,a4,b2,b3,c1,c2` renders a subset; the default renders all ten.
- `--manifest-mode merge` keeps existing artifact entries when rendering a subset.
- `--out /path` overrides the runtime output directory.
- `--data-root /path` overrides `DATA_PIPELINE_DATA_ROOT`.
- `--profile /path/to/profile.json` runs another farm profile.

Build and verify the synthesis without re-rendering figures:

```bash
python my-farm-advisor/eda/eda-field-comparison/scripts/build_synthesis.py --profile assignment2
python my-farm-advisor/eda/eda-field-comparison/scripts/verify_outputs.py --profile assignment2
```

`build_synthesis.py` writes only under `<profile>/synthesis/`. `verify_outputs.py`
runs 21 read-only check groups and exits non-zero on any mismatch.

The module requires `pandas`, `numpy`, `matplotlib`, `geopandas`, `shapely`, and
`pyproj`. The runtime virtual environment already provides them.

## Validation

Run from the repository root:

```bash
./scripts/validate.sh
```

The CLI also runs the dataset contract before plotting. Every check is printed
with `PASS` or `FAIL`; the run stops if any check fails. A successful run prints
96 checks for the Assignment 2 profile, the POWER-cell counts, and the artifact
paths. The contract checks field-area geometry agreement, projected compactness
range, CSB selection consistency, crop-composition closure, transition counts,
physical weather ranges, exact POWER-cell counts, and monthly/cell-year
aggregation counts.

Phase 3 adds a read-only verifier with 21 check groups: approved figure hashes,
approved table hashes, CSV row counts, A1 field invariants, A2 county provenance,
A3 selection invariants, A4 projected geometry and summary consistency, B1
crop-history structure, B2 composition closure, B3 transition accounting,
C1/C2/C3 aggregation structure, synthesis outputs, metric traceability,
figure-index paths, finding traceability, validation-summary consistency,
43 source-input hashes, and Phase 2 commit ancestry. It never regenerates figures
or writes files.

## Interpretive limits

1. The 30 fields are purposively selected (5 Corn + 5 Soybeans per farm, >=40 ha,
   in-county, non-overlapping, >=1 km spacing). They are not a random sample.
2. The fixed crop mix makes crop comparisons balanced by design, not prevalence
   estimates.
3. Three farms in three states confound geography, climate, farm size, and
   management. No farm-level inference is possible.
4. Weather replication is 5 POWER cells, not 30 fields. IL is a single cell.
5. CDL is 2019-2023. Nebraska has no 2024/2025 raster; no farm has tabular CDL
   beyond 2023.
6. Weather is 2021-2025, so the joint crop-weather window is 2021-2023. The
   module does not fit a joint crop-weather model.
7. CDL has 0-5.7% unmapped/No Data pixels and edge/minor classes. It is not
   ground truth. Minor-class share includes edge and rotation crops and is not a
   management or conservation measure.
8. The boundary crop label matches the 2023 CDL dominant class but is not a 2024
   observation.
9. The eligible-pool counts and quintile ranges in A3 come from the existing CSB
   expansion manifest. They describe that pool only; the 30 selected fields are a
   purposive, size-stratified design, not a random sample, so A3 makes no
   representativeness or coverage-probability claim.
10. B3 persistence is the descriptive share of observed consecutive-year
    transitions that keep the same dominant crop. With four transitions per field
    and ten fields per farm it is not a rotation probability, Markov estimate, or
    hypothesis test.
11. C1 and C2 use POWER cell-year aggregates. Observed min–max bands and cell
    spreads are not confidence intervals, and five years are too few for
    distributional or trend inference.
12. No yield, management, input, or soil data exist. No performance or soil claim
    is supported.
13. Rotation outlook fields in the source tables are heuristics and are not
    plotted.
14. A4 compactness and area–compactness Spearman values are computed from the
    selected field polygons in local UTM projections. They describe the 30
    selected fields, not a county, state, or statewide shape distribution, and
    they support no management, productivity, or edge-effect claim.

## Out of scope

- Soil analysis of any kind.
- Yield, management, or input analysis.
- Dashboards, HTML, PDF, slide decks, or presentation-style report generation.
  Phase 3 produces only the short Markdown synthesis described above.
- 2024/2025 crop history.
- Field-level weather inference that treats fields as independent replicates.
- Any write to the runtime grower/farm source tree.

## Review checklist for Phase 2 and A4

- Figures render at 300 dpi and are readable without zooming.
- A1 bars are sorted within each farm, the median line is visible, and bar labels
  do not collide with the legend or x-axis title.
- A2 labels do not collide, every field is visible, and the county outline is
  drawn from the local TIGER 2025 layer at true scale.
- A2 states the CDL 2023 crop-class reference and distinguishes it from the 2024
  CSB ingest label.
- A4 shows area vs compactness with per-farm and pooled descriptive Spearman
  values, and compactness distributions with farm medians and n = 10 per farm.
- A4 states the UTM zones, the compactness definition, and the selected-field
  limit; it makes no statewide, management, productivity, or edge-effect claim.
- A3 distinguishes eligible quintile ranges, new fields drawn from the pool, and
  pre-existing fields; it does not imply random sampling or population inference.
- B1 row order matches the four pattern groups and the key distinguishes CS-ALT
  from CS-MIX.
- B2 stacks close to 100% for every farm-year, labels the major Corn/Soy shares,
  and keeps the minor-class and unmapped panels legible.
- B3 heatmaps are row-normalised, the 120-transition accounting is stated, and the
  persistence bars match the matrix diagonal counts.
- C1 shows farm mean lines, observed min–max bands, the Apr–Sep shaded window, and
  the cell-year sample sizes.
- C2 shows cell-year points, cell means, and farm means; IL has one cell and IA/NE
  have two.
- C3 makes the five POWER cells, the filled/open marker meanings, and the
  equal-weight farm-year averaging visible, with no data hidden by annotations.
- CSV tables match the figure counts (30 fields, 30 geometry rows, 4 geometry
  summary rows, 150 field-years, 120 transitions, 300 monthly cell-year rows,
  25 cell-years, 15 farm-years).
- `run_manifest.json` lists all checks as passed and records the five cells.
- No file under `growers/` changed.

### Phase 3 synthesis

- `key_findings.md` is understandable without technical background and labels
  every finding as field level, farm-group level, or weather-grid level.
- Each finding includes agricultural context, a figure reference, and a
  traceability line whose metric IDs exist in `key_metrics.csv`.
- The findings keep the 2019-2023 crop window separate from the 2021-2025 weather
  window, and they restate the purposive selection, small sample, and five shared
  POWER cells.
- `key_metrics.csv` rows resolve to an existing source table and source columns.
- `figure_index.csv` paths exist, and `validation_summary.json` records the frozen
  Phase 2 commit, 96 contract checks, and matching hashes.
- `verify_outputs.py` passes all 21 check groups without changing any figure,
  table, manifest, or source input.
