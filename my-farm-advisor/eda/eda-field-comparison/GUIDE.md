---
name: eda-field-comparison
description: >
  Field-level exploratory analysis for multi-field, multi-farm datasets built from
  field boundaries, CDL crop history, and NASA POWER weather. Produces static
  boundary maps, crop-sequence heatmaps, and farm-year climate-space figures with
  supporting CSV tables.
version: 0.1.0
author: Boreal Bytes
tags: [eda, fields, boundaries, cdl, weather, comparison, maps]
---

# Workflow: eda-field-comparison

## Purpose

Use this workflow when a farm dataset has multiple fields across one or more
farms and the question is comparative rather than predictive:

- How do field sizes and layouts differ within and across farms?
- What crop did each field grow, and which fields rotate?
- How do growing-season temperature and precipitation differ by farm and year?

The module is reusable. Assignment 2 is the first dataset profile, stored in
[`profiles/assignment2.json`](profiles/assignment2.json). Assignment-specific
paths and years do not live in the plotting code.

## Phase status

| Phase | Scope | Status |
|---|---|---|
| Phase 1 | Shared contract/load/derive layer, A2, B1, C3 | Implemented |
| Phase 2 | A1, A3, B2, B3, C1, C2 | Planned, not implemented |

Phase 1 is intentionally small: one map, one crop-history heatmap, and one
farm-year climate comparison. Review it before the remaining six figures are
added.

## When to use

- The dataset has per-field boundaries, a multi-year crop layer, and daily weather.
- The analysis compares fields, years, or farms descriptively.
- You need static, reproducible figures for review or a later report layer.

## When not to use

- The question needs yield, management, inputs, or soil. Those data are absent here.
- The question needs causal or inferential farm-level claims.
- The question needs 2024/2025 crop history. The tabular CDL window is 2019-2023.
- You need a dashboard, HTML report, or narrative. This module stops at figures and tables.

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
| Soil | Not read |

County outlines are an optional profile layer. Assignment 2 declares it and reads
the existing local geoadmin payload; the module never downloads it. The contract
checks the source, 2025 vintage, CRS, geometry validity, county name, and that all
field representative points fall inside the matching county.

### Independent units

| Data | Unit | Assignment 2 n |
|---|---|---:|
| Boundaries | field | 30 |
| CDL | field-year | 150 |
| CDL transitions | field transition | 120 |
| Weather | NASA POWER grid cell | 5 (IL 1, IA 2, NE 2) |
| Farm-year climate | farm-year | 15 |

Weather is not replicated per field. The module groups cells by
`(round(lat/0.5) x 0.5, round(lon/0.625) x 0.625)` and validates that fields in
the same cell share an identical daily series. Any figure that uses weather uses
cell-year or farm-year aggregates, never 30 independent field series.

## Figure catalog

### Implemented in Phase 1

| ID | Output | Question | Comparison level |
|---|---|---|---|
| A2 | `figures/a2_boundary_maps.png` + `tables/a2_field_boundaries.csv` | Where are the fields, how are they clustered or spread, and does layout differ by farm? | Across fields within a farm; across farms |
| B1 | `figures/b1_crop_sequence.png` + `tables/b1_dominant_crop.csv` + `tables/b1_rotation_summary.csv` | What crop did each field grow each year, and which fields are continuous corn vs rotated? | Within-field temporal; across fields; across farms |
| C3 | `figures/c3_climate_space.png` + `tables/c3_climate_space.csv` | Do the farms occupy distinct precipitation/GDD envelopes, and which years were hot or dry? | Across farms; five-year temporal |

**A2** draws one projected panel per farm, overlays the locally cached county
boundary, colours fields by boundary crop, places field IDs around their polygons
with leader lines and collision avoidance, and adds a scale bar and north arrow.
Panel titles report total area, area range, and crop counts; the table adds
projected geometry metrics (area, perimeter, Polsby-Popper compactness, centroid,
bounding box) and the county-outline source/vintage. The crop class reference is
CDL 2023: the displayed value comes from the CSB boundary label, which matches the
CDL 2023 dominant class on all 30 fields. The 2024 CSB ingest year is not an
observation year.

**B1** draws a fields-by-year categorical heatmap per farm with the existing crop
colour scheme. Rows are sorted into four pattern groups: CC (continuous corn),
CS-ALT (strict annual corn–soybean alternation), CS-MIX (both crops present but at
least one same-crop repeat), and MX (any other class, including fallow). This
separates strict alternation from other corn–soybean sequences. Cells show the
highest-share CDL class for that field-year. The long table has 150 field-year
rows; the summary table has 30 field rows and includes `sequence_pattern` and
`strict_alternation`.

**C3** plots 15 farm-year points (filled, with a two-digit year inside each marker)
over 25 cell-year points (open) in April–September precipitation and
growing-season GDD space, with a light convex hull per farm. The Spearman value in
the annotation is descriptive, not a hypothesis test. The farm-year mean is the
unweighted mean of the distinct POWER cells in that farm-year; each cell counts
once regardless of how many fields it contains.

GDD is defined on the figure and in the table notes:

`GDD = sum over 1 Apr-30 Sep of max(((T2M_MAX + T2M_MIN) / 2) clipped to [10, 30] C - 10, 0)`

### Planned for Phase 2

| ID | Output | Question |
|---|---|---|
| A1 | Field-size distribution | How balanced is the sample by size, crop, and farm? |
| A3 | Selected vs eligible sample coverage | Is the 10-field selection representative of the eligible CSB pool? |
| B2 | Farm-year crop composition | What is the crop mix and minor-class share each year? |
| B3 | Rotation transition comparison | How persistent are corn and soybeans across farms? |
| C1 | Seasonal climatology | What are the seasonal temperature and precipitation envelopes? |
| C2 | Growing-season distributions | How variable are seasons, and do grid cells separate? |

## Outputs

Default output root:

`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-comparison/<profile>/`

```text
assignment2/
├── figures/
│   ├── a2_boundary_maps.png
│   ├── b1_crop_sequence.png
│   └── c3_climate_space.png
├── tables/
│   ├── a2_field_boundaries.csv
│   ├── b1_dominant_crop.csv
│   ├── b1_rotation_summary.csv
│   └── c3_climate_space.csv
└── run_manifest.json
```

Figures are 300 dpi PNGs. Tables are UTF-8 CSV. `run_manifest.json` records the
profile, input paths, row counts, all validation checks, POWER-cell groups, county
layer source/vintage, and the profile's limitations.

Generated figures, tables, and manifests stay outside Git. Do not commit them.

## Running

From the repository root:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
python my-farm-advisor/eda/eda-field-comparison/scripts/run_field_eda.py --list
python my-farm-advisor/eda/eda-field-comparison/scripts/run_field_eda.py --profile assignment2
```

Useful options:

- `--figures a2,b1,c3` renders a subset.
- `--out /path` overrides the runtime output directory.
- `--data-root /path` overrides `DATA_PIPELINE_DATA_ROOT`.
- `--profile /path/to/profile.json` runs another farm profile.

The module requires `pandas`, `numpy`, `matplotlib`, `geopandas`, `shapely`, and
`pyproj`. The runtime virtual environment already provides them.

## Validation

Run from the repository root:

```bash
./scripts/validate.sh
```

The CLI also runs the dataset contract before plotting. Every check is printed
with `PASS` or `FAIL`; the run stops if any check fails. A successful Phase 1 run
prints 72 checks for the Assignment 2 profile, the POWER-cell counts, and the
artifact paths.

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
6. Weather is 2021-2025, so the joint crop-weather window is 2021-2023. Phase 1
   does not fit a joint crop-weather model.
7. CDL has 0-5.7% unmapped/No Data pixels and edge/minor classes. It is not
   ground truth.
8. The boundary crop label matches the 2023 CDL dominant class but is not a 2024
   observation.
9. No yield, management, input, or soil data exist. No performance or soil claim
   is supported.
10. Rotation outlook fields in the source tables are heuristics and are not
    plotted.

## Out of scope

- Soil analysis of any kind.
- Yield, management, or input analysis.
- Dashboards, HTML, Markdown, PDF, or narrative report generation.
- 2024/2025 crop history.
- Field-level weather inference that treats fields as independent replicates.
- Any write to the runtime grower/farm source tree.

## Review checklist for Phase 1

- Figures render at 300 dpi and are readable without zooming.
- A2 labels do not collide, every field is visible, and the county outline is
  drawn from the local TIGER 2025 layer at true scale.
- A2 states the CDL 2023 crop-class reference and distinguishes it from the 2024
  CSB ingest label.
- B1 row order matches the four pattern groups and the key distinguishes CS-ALT
  from CS-MIX.
- C3 makes the five POWER cells, the filled/open marker meanings, and the
  equal-weight farm-year averaging visible, with no data hidden by annotations.
- CSV tables match the figure counts (30 fields, 150 field-years, 25 cell-years,
  15 farm-years).
- `run_manifest.json` lists all checks as passed and records the five cells.
- No file under `growers/` changed.
