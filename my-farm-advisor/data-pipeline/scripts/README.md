# Data-pipeline operational scripts

This directory holds installer and helper scripts that are run from the skill
checkout. They are **not** copied into the runtime source tree by
`install.sh`; runtime execution uses the copy under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts`.

## `prepare_csb_farm.py`

Prepare one US farm with real USDA CSB field boundaries. See the script's
`--help` for the full usage. It writes only runtime data under
`DATA_PIPELINE_DATA_ROOT` and never modifies the skill checkout.

### Assignment 1 fixed targets

| Grower | Farm | County | FIPS | Field prefix | Fields |
|---|---|---|---|---|---|
| `il-dekalb-grower` | `dekalb-north-farm` | DeKalb County, IL | 17037 | `il-r` | 5 |
| `ia-story-grower` | `story-east-farm` | Story County, IA | 19169 | `ia-r` | 5 |

### Boundary source and provenance

- Source: `https://data.source.coop/fiboa/us-usda-cropland/us_usda_cropland.parquet`
- License: CC-BY-4.0 (FIBOA); USDA public (CSB).
- Selection: candidates with `area_ha_est >= 40` in the county window, sorted
  by area descending then `field_id`, keeping the first five that intersect the
  county polygon.
- Original CSB `field_id` and `csb_id` values are preserved and recorded in
  `manifests/csb_farm_prep.json` together with the county bbox, candidate
  count, dropped candidates, polygon geometry sha256 values, and the shared
  CSB provenance record.
- `state_fips` and `county_fips` are added because the CDL routing step reads
  `state_fips` from the boundary.
- Shared county data must exist first; run `scripts/init_shared_data.py` before
  this helper.

## `expand_csb_farm.py` (Assignment 2)

Additively expand an existing US CSB farm from 5 to 10 fields without
rewriting or deleting the original five. The helper fingerprints the current
farm boundary/inventory, selects new CSB polygons with the balanced
size-quintile policy, refuses to write if live CSB data drifts from the
approved Assignment 2 table, and atomically appends new features to the farm
boundary and inventory. It writes only new per-field boundary files and never
touches existing per-field directories.

### Assignment 2 fixed targets

| Grower | Farm | County | FIPS | Field prefix | Fields | New fields |
|---|---|---|---|---|---|---|
| `il-dekalb-grower` | `dekalb-north-farm` | DeKalb County, IL | 17037 | `il-r` | 10 | `il-r6`..`il-r10` |
| `ia-story-grower` | `story-east-farm` | Story County, IA | 19169 | `ia-r` | 10 | `ia-r6`..`ia-r10` |
| `ne-hamilton-grower` | `hamilton-east-farm` | Hamilton County, NE | 31081 | `ne-r` | 10 | `ne-r1`..`ne-r10` |

Expansion policy:

- Eligible pool: spatially inside the target county, `area_ha_est >= 40`,
  crop `Corn` or `Soybeans`, `csb_id` not already on the farm, no overlap with
  existing fields.
- Each crop's eligible pool is split into five equal-count size quintiles. The
  helper takes one field per assigned `crop:quintile` from the `--size-plan`,
  choosing the field closest to that quintile's median area, with no overlap
  and at least `--min-spacing-m` between field centroids.
- Final farm composition is 5 corn + 5 soybeans per farm. The existing
  Illinois/Iowa fields keep their original `field_id`, `csb_id`, geometry,
  properties, and per-field files; new slugs continue after the highest
  existing suffix.

Example dry run:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  my-farm-advisor/data-pipeline/scripts/expand_csb_farm.py \
  --grower-slug il-dekalb-grower --farm-slug dekalb-north-farm \
  --farm-name "DeKalb North Farm" \
  --county-name DeKalb --state IL --state-fips 17 --county-fips 037 \
  --field-prefix il-r --target-fields 10 \
  --crop-target Corn=5 --crop-target Soybeans=5 \
  --size-plan "Corn:1;Soybeans:2,3,4,5" --dry-run
```

Selection and preflight evidence are written to
`manifests/assignment2_preflight.json` and `manifests/csb_farm_expansion.json`.
The helper never writes weather, CDL, soil, DEM, satellite, or report data.

## `verify_assignment2.py`

Read-only validator for the expanded dataset. It checks 3 growers / 3 farms /
30 fields, boundary and inventory consistency, original IL/IA field
fingerprints, NE Hamilton FIPS/source, no overlaps, 40 ha minimum, 5+5 crop
mix, complete 2021–2025 weather (1,826 rows per field), CDL 2019–2023 coverage
for all 10 fields per farm, NE CDL rasters, and the absence of soil analysis on
the new farm. Pass `--backup <preflight-dir>` to compare the original five
fields' boundaries, weather CSVs, and CDL rows byte-for-byte/value-for-value
against the preflight backup. Pass `--json-out <path>` to save the check
results.

Runtime data, backups, rasters, weather CSVs, CDL tables, and generated
manifests stay under `DATA_PIPELINE_DATA_ROOT` and out of Git.

