# Examples and review guide

This folder contains no generated data. Phase 2 figures and tables, the A4
geometry addendum, and the Phase 3 synthesis are written to the runtime directory
so they stay outside Git.

## Prerequisites

- `DATA_PIPELINE_DATA_ROOT` points at the runtime root, for example
  `/home/coder/my-farm-advisor-runtime`.
- The Assignment 2 farms exist under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/`.
- The local Census TIGER county layer exists at
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/shared/geoadmin/l2_counties/`.
- The runtime virtual environment is available at
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python`.

## Run the EDA

From the repository root:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  my-farm-advisor/eda/eda-field-comparison/scripts/run_field_eda.py \
  --profile assignment2
```

Render one figure at a time while reviewing:

```bash
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  my-farm-advisor/eda/eda-field-comparison/scripts/run_field_eda.py \
  --figures a3
```

The default run renders all ten figures. Use a comma-separated subset such as
`--figures a1,a3,a4,b2,b3,c1,c2` to regenerate only selected additions. When
rendering a subset over an existing catalog, add `--manifest-mode merge` so the
manifest keeps the artifact entries that were not re-rendered.

## Build Phase 3 synthesis

Phase 3 reads only the approved Phase 2 CSVs, the A4 geometry addendum CSVs, and
`run_manifest.json`. It never re-renders a figure and never re-reads raw grower
data for new analysis.

```bash
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  my-farm-advisor/eda/eda-field-comparison/scripts/build_synthesis.py \
  --profile assignment2

"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  my-farm-advisor/eda/eda-field-comparison/scripts/verify_outputs.py \
  --profile assignment2
```

The builder refuses to run if any approved figure or table hash differs from the
frozen approved-output snapshot (Phase 2 plus A4). The verifier is read-only and
exits non-zero on any mismatch.

## Expected outputs

Under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-comparison/assignment2/`:

| Path | Expected content |
|---|---|
| `figures/a1_field_size_distribution.png` | Three sorted field-area bar panels, crop colours, within-farm median lines, area labels |
| `tables/a1_field_size_distribution.csv` | 30 rows with area, crop, within-farm rank, area share, cumulative share, and ratio to farm median |
| `figures/a2_boundary_maps.png` | Three projected farm panels, county outlines, fields coloured by crop, field-ID labels with leader lines, scale bars, north arrows |
| `tables/a2_field_boundaries.csv` | 30 rows, one per field, with area, perimeter, compactness, centroid, bounding box, CSB id, county-outline source/vintage |
| `figures/a3_sample_coverage.png` | Six panels (3 farms × 2 crops) with eligible quintile ranges, sampled fields, and pre-existing fields |
| `tables/a3_eligible_quintiles.csv` | 30 rows (3 farms × 2 crops × 5 quintiles) with eligible count, share, and min/max area |
| `tables/a3_selected_fields.csv` | 30 rows with crop, area, selection origin, and assigned quintile |
| `figures/a4_boundary_geometry.png` | Area-vs-compactness scatter with per-farm and pooled descriptive Spearman values, plus compactness distributions by farm |
| `tables/a4_boundary_geometry.csv` | 30 rows with projected area, perimeter, compactness, equivalent diameter, bounding-box dimensions, and area agreement |
| `tables/a4_boundary_geometry_summary.csv` | 3 farm rows plus an ALL row with medians, ranges, crop-specific medians, and descriptive area–compactness Spearman values |
| `figures/b1_crop_sequence.png` | Three fields-by-year heatmaps, 2019-2023, sorted into CC / CS-ALT / CS-MIX / MX groups |
| `tables/b1_dominant_crop.csv` | 150 rows, one per field-year, with dominant class, share, and sequence pattern |
| `tables/b1_rotation_summary.csv` | 30 rows, one per field, with sequence, rotation class, pattern, strict-alternation flag, diversity, corn/soy year counts |
| `figures/b2_crop_composition.png` | Three stacked farm-year composition panels plus minor-class and unmapped-share panels |
| `tables/b2_crop_composition.csv` | One row per farm-year-crop class with area, field-area share, mapped-area share, and minor/unmapped flags |
| `tables/b2_crop_composition_summary.csv` | 15 rows (3 farms × 5 years) with corn, soybean, minor, and unmapped shares |
| `figures/b3_rotation_transitions.png` | Three row-normalised corn/soybean transition matrices plus same-crop persistence bars |
| `tables/b3_rotation_transitions.csv` | 120 rows, one per field transition, with from/to crop, groups, and same-crop flags |
| `tables/b3_rotation_summary.csv` | 6 rows (3 farms × 2 starting crops) with transition counts and persistence share |
| `figures/c1_seasonal_climatology.png` | Monthly farm-mean temperature and precipitation lines with observed min–max bands and Apr–Sep shading |
| `tables/c1_seasonal_climatology.csv` | 36 rows (3 farms × 12 months) with means, minima, maxima, cell counts, and year counts |
| `figures/c2_growing_season_distributions.png` | Cell-year points, cell means, and farm means for Apr–Sep precipitation and growing-season GDD |
| `tables/c2_growing_season_cells.csv` | 25 cell-year rows with season precipitation, mean temperature, GDD, and annual precipitation |
| `tables/c2_growing_season_summary.csv` | 5 POWER-cell rows with five-year means and ranges |
| `figures/c3_climate_space.png` | 15 filled farm-year markers with 2-digit years over 25 open cell-year markers, light convex hulls, descriptive Spearman annotation |
| `tables/c3_climate_space.csv` | 25 cell-year rows plus 15 farm-year rows, with precipitation, temperature, GDD, and cell counts |
| `run_manifest.json` | Profile, input paths, row counts, validation checks, POWER cells, county layer, and caveats (the profile limitations) |
| `synthesis/key_findings.md` | Nine plain-language findings with observation level, agricultural context, figure reference, and traceability |
| `synthesis/key_metrics.csv` | Long-format ledger of every number in the findings, with source table and source columns |
| `synthesis/figure_index.csv` | One row per figure with question, observation level, key takeaway, limitation, and paths |
| `synthesis/validation_summary.json` | Frozen Phase 2 commit, contract result, counts, source/figure/table hashes, and environment |
| `synthesis/README.md` | Reading and verification guide for the synthesis |

## Review checklist

1. Open A1 and check that bars are sorted within each farm, median lines are
   visible, and the legend and axis title do not collide.
2. Open A2 and check that all 10 fields are visible in each panel, labels are
   readable without covering polygons, the county outline is plausible, and the
   scale bar is plausible for the panel width.
3. Open A4 and confirm the area-vs-compactness panel shows per-farm and pooled
   descriptive Spearman values, Corn and Soybeans use distinct markers, and the
   compactness panel shows farm medians and n = 10 per farm. Confirm the footer
   states the UTM zones and the selected-field limit.
4. Open A3 and confirm eligible quintile bands, filled new-field markers, and open
   pre-existing markers are distinct. The figure should describe coverage of the
   existing pool, not claim a random sample.
5. Open B1 and check that CC / CS-ALT / CS-MIX / MX row groups match the fields.
   Confirm the key explains both the colour classes and the four patterns.
6. Open B2 and confirm each stacked bar closes to 100%, major Corn/Soy labels are
   readable, and the minor/unmapped panels are not clipped.
7. Open B3 and confirm each matrix row sums to 100%, diagonal counts match the
   persistence bars, and the legend does not cover data.
8. Open C1 and confirm farm mean lines, observed min–max bands, the Apr–Sep
   window, and cell-year sample sizes are clear.
9. Open C2 and confirm IL has one cell, IA and NE have two, and cell-year points,
   cell means, and farm means are visually distinct.
10. Open C3 and confirm IL has one cluster, IA and NE each have two cell clusters,
    the filled farm-year markers sit inside their cell clouds, and every filled
    marker shows its two-digit year.
11. Spot-check the CSV row counts: 30 fields, 30 geometry rows, 4 geometry
    summary rows, 150 field-years, 120 transitions, 300 monthly cell-year rows,
    25 cell-years, 15 farm-years.
12. Read `run_manifest.json` and confirm every check says `passed: true`, the
    POWER cells are IL=1, IA=2, NE=2, the county layer is TIGER 2025, and the
    limitations are present.
13. Confirm no file under `growers/` changed. The module only writes under the
    `eda/field-comparison` output directory.
14. Read `synthesis/key_findings.md` and confirm each finding names its
    observation level (field, farm group, or weather grid), gives agricultural
    context without causal or management claims, and distinguishes the 2019-2023
    crop window from the 2021-2025 weather window.
15. Confirm every number in the findings appears in `synthesis/key_metrics.csv`
    with a source table and source columns, and that the figure index paths exist.
16. Run `verify_outputs.py`. Confirm all 21 check groups pass, including the ten
    approved figure hashes, 16 table hashes, 43 source inputs, composition
    closure, A4 geometry consistency, transition accounting, and Phase 2 commit
    ancestry.

## Regeneration

The figures are deterministic for a fixed profile and runtime dataset. Re-running
the command overwrites the rendered outputs in place. `run_manifest.json` records
a new `generated_at` timestamp and the same input paths. Use
`--manifest-mode merge` with a subset to preserve the other artifact entries.

The synthesis is rebuilt from the approved CSVs only. Re-running
`build_synthesis.py` overwrites the five files under `synthesis/` and leaves the
figures, tables, manifest, and source inputs untouched.

## Known simplifications

- A1 uses the CSB `area_ha_est` attribute, which matches projected geometry within
  0.2% on all 30 fields.
- A2 uses the field polygons and a local county outline as context; there is no
  basemap, imagery, or neighbouring-county mosaic.
- A4 uses only the existing validated field polygons. Area and perimeter come from
  each farm's UTM projection; compactness and area–compactness Spearman values are
  descriptive and describe the 30 selected fields only.
- A3 reads only eligible counts and quintile ranges from the existing CSB
  manifest; individual eligible geometries are not read or rebuilt.
- B1 shows dominant classes only; B2 supplies the area-weighted class composition.
- B3 treats observed transitions as descriptive shares, not a probability model.
- C1 and C2 use POWER cell-year aggregates, never 30 independent field series.
- C3 uses farm-year means and cell-year points; it does not fit a trend or test.
- Phase 3 synthesizes approved outputs only. It adds no dataset, model, dashboard,
  or presentation deliverable.
