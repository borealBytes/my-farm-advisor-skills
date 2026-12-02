# Examples and review guide

This folder contains no generated data. Phase 1 figures and tables are written
to the runtime directory so they stay outside Git.

## Prerequisites

- `DATA_PIPELINE_DATA_ROOT` points at the runtime root, for example
  `/home/coder/my-farm-advisor-runtime`.
- The Assignment 2 farms exist under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/`.
- The local Census TIGER county layer exists at
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/shared/geoadmin/l2_counties/`.
- The runtime virtual environment is available at
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python`.

## Run Phase 1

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
  --figures a2
```

## Expected outputs

Under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-comparison/assignment2/`:

| Path | Expected content |
|---|---|
| `figures/a2_boundary_maps.png` | Three projected farm panels, county outlines, fields coloured by crop, field-ID labels with leader lines, scale bars, north arrows |
| `tables/a2_field_boundaries.csv` | 30 rows, one per field, with area, perimeter, compactness, centroid, bounding box, CSB id, county-outline source/vintage |
| `figures/b1_crop_sequence.png` | Three fields-by-year heatmaps, 2019-2023, sorted into CC / CS-ALT / CS-MIX / MX groups |
| `tables/b1_dominant_crop.csv` | 150 rows, one per field-year, with dominant class, share, and sequence pattern |
| `tables/b1_rotation_summary.csv` | 30 rows, one per field, with sequence, rotation class, pattern, strict-alternation flag, diversity, corn/soy year counts |
| `figures/c3_climate_space.png` | 15 filled farm-year markers with 2-digit years over 25 open cell-year markers, light convex hulls, descriptive Spearman annotation |
| `tables/c3_climate_space.csv` | 25 cell-year rows plus 15 farm-year rows, with precipitation, temperature, GDD, and cell counts |
| `run_manifest.json` | Profile, input paths, row counts, validation checks, POWER cells, county layer, limitations |

## Review checklist

1. Open A2 and check that all 10 fields are visible in each panel, labels are
   readable without covering polygons, the county outline is plausible, and the
   scale bar is plausible for the panel width.
2. Open B1 and check that CC / CS-ALT / CS-MIX / MX row groups match the fields.
   Confirm the key explains both the colour classes and the four patterns.
3. Open C3 and confirm IL has one cluster, IA and NE each have two cell clusters,
   the filled farm-year markers sit inside their cell clouds, and every filled
   marker shows its two-digit year.
4. Spot-check the CSV row counts: 30 fields, 150 field-years, 25 cell-years,
   15 farm-years.
5. Read `run_manifest.json` and confirm every check says `passed: true`, the
   POWER cells are IL=1, IA=2, NE=2, the county layer is TIGER 2025, and the
   limitations are present.
6. Confirm no file under `growers/` changed. The module only writes under the
   `eda/field-comparison` output directory.

## Regeneration

The figures are deterministic for a fixed profile and runtime dataset. Re-running
the command overwrites the Phase 1 outputs in place. `run_manifest.json` records
a new `generated_at` timestamp and the same input paths.

## Known Phase 1 simplifications

- A2 uses the field polygons and a local county outline as context; there is no
  basemap, imagery, or neighbouring-county mosaic.
- B2 (minor-class composition) is planned for Phase 2, so B1 shows dominant
  classes only.
- C3 uses farm-year means and cell-year points; it does not fit a trend or test.
- No report, dashboard, or narrative is produced.
