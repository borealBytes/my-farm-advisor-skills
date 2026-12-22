# Row Crop Intelligence Dashboard — Integrated Data Model, Analytics, and Streamlit App

Reusable, configuration-driven `my-farm-advisor` workflow for building a
read-only, grower/farm-level integrated agricultural data model (Phase 3),
the derived analytical metrics and soil intelligence layer (Phase 4), the
interactive Streamlit Row Crop Intelligence Dashboard (Phase 5), and the
opt-in metadata-verified Sentinel-2 `BOA_ADD_OFFSET` correction with separately
versioned outputs and dashboard presentation fixes (Phase 6). The workflow
integrates approved weather, crop, Sentinel-2/Landsat NDVI, SSURGO, SoilGrids,
boundary, and provenance inputs for **Story County, Iowa**, all **10 fields**
(`ia-r1`–`ia-r10`), **2021–2025**.

Phase 3 produces the integrated data model and validation evidence under
`derived/integrated/`. Phase 4 reads those validated integrated tables read-only
and produces descriptive farm/field overview, weather/climate, sensor-separated
NDVI, static soil intelligence, transparent field benchmarking, missing-data
notices, and limitations under `derived/analytics/`. Phase 5 is a read-only
Streamlit dashboard over the validated Phase 3/4 runtime outputs with grower/
farm/field/year filters, an interactive field map, weather/climate charts,
sensor-separated NDVI views (with a documented Sentinel-2/Landsat scaling
audit), static soil intelligence, and coverage/provenance views. Phase 6
recomputes Sentinel-2 NDVI from original manifest raw red/NIR/SCL bands using
metadata-verified processing baselines (`-1000 DN` applied once to baseline
`>= 04.00` scenes; 52 offset-applied / 10 unchanged), writes corrected outputs
separately to `derived/integrated-v2/` and `derived/analytics-v2/`, and adds
an opt-in corrected dashboard mode (`DASHBOARD_DATA_VERSION=phase6`). Legacy
Phase 3/4 outputs, original rasters, prior assignments, and the Phase 2
baseline are preserved byte-for-byte.

The workflow does not expand scope to Illinois or Nebraska, estimate yield,
make causal or management claims, classify agronomic risk, or compute a
composite soil-health score. The dashboard writes no runtime files.

**Final project overview, external data dependencies, and reviewer launch
instructions:** [`reports/final-project/README.md`](../../reports/final-project/README.md).

## Quick start

Use the runtime virtualenv Python and set the runtime root:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime

# 1. Verify Phase 2 readiness
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/audit_phase2_readiness.py \
  --output reports/final-project/phase-3/phase2_readiness_audit.json

# 2. Build integrated tables and provenance manifest
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/build_integrated_data.py

# 3. Validate tables, preservation, and reproducibility
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_integrated_data.py \
  --reproducibility --hash-all-baseline

# Unit tests
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m unittest discover -s my-farm-advisor/row-crop-dashboard/tests -p 'test_*.py' -v
```

### Phase 4 analytical layer

```bash
# 1. Build analytical metrics and soil intelligence from validated Phase 3 tables
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/build_analytics.py

# 2. Validate metrics, Phase 3 input preservation, baseline preservation, determinism
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_analytics.py \
  --reproducibility --hash-all-baseline
```

Phase 4 outputs are written outside Git under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/analytics/`.
See [`docs/ANALYTICS.md`](docs/ANALYTICS.md) for Phase 4 metric definitions,
formulas, output paths, and limitations.

### Phase 5/6 interactive dashboard

```bash
# Launch the legacy read-only dashboard (preserved Phase 3/4 outputs; default)
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m streamlit run my-farm-advisor/row-crop-dashboard/app.py

# Launch the Phase 6 corrected-Sentinel-2 dashboard (versioned v2 outputs)
DASHBOARD_DATA_VERSION=phase6 \
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m streamlit run my-farm-advisor/row-crop-dashboard/app.py

# Validate legacy dashboard behavior, data invariants, and preservation
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --hash-all-baseline

# Validate Phase 6 corrected dashboard behavior, investigation, and preservation
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_dashboard.py \
  --config my-farm-advisor/row-crop-dashboard/config/story_east_phase6.json \
  --hash-all-baseline
```

### Phase 6 corrected Sentinel-2 outputs

```bash
CONFIG=my-farm-advisor/row-crop-dashboard/config/story_east_phase6.json

# Build and validate separately versioned corrected integrated/analytics outputs
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/build_integrated_data.py --config "$CONFIG"
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_integrated_data.py \
  --config "$CONFIG" --reproducibility
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/build_analytics.py --config "$CONFIG"
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_analytics.py \
  --config "$CONFIG" --reproducibility --hash-all-baseline
```

The dashboard reads validated runtime outputs read-only and writes no runtime
files. See [`docs/DASHBOARD.md`](docs/DASHBOARD.md) for the application
architecture, sections, filters, legacy/Phase 6 modes, and safeguards, and
[`docs/NDVI_AUDIT.md`](docs/NDVI_AUDIT.md) for the verified Sentinel-2 vs
Landsat NDVI scaling audit and Phase 6 correction provenance.

Repository validation from the repository root:

```bash
./scripts/validate.sh
```

## Scope and configuration

The single source of truth for scope and paths is
[`config/story_east_phase3.json`](config/story_east_phase3.json):

- Grower: `ia-story-grower`
- Farm: `story-east-farm` (display label `Story East Farm`; runtime
  `farm.json` retains `Default Farm`)
- Location: Story County, Iowa (`IA`, `US`)
- Fields: exact 10 (`ia-r1`–`ia-r10`), all discovered read-only from the
  configured runtime farm root
- Years: exact 5 (`2021`–`2025`), giving exact 50 unique field-years
- Authoritative crop table:
  `derived/tables/story_east_cdl_2021_2025_full_composition.csv`
- Runtime output directory: `derived/integrated/`

Discovery and loading reject missing/extra fields, identifier mismatches, path
escapes, malformed schemas, and out-of-scope years. All inputs are read-only;
no runtime input, prior assignment output, or legacy NDVI join is rewritten.

## Inputs (approved runtime data-pipeline)

| Input | Runtime path pattern |
| --- | --- |
| Farm/field metadata | `growers/<grower>/farms/<farm>/farm.json`, `fields/<field>/field.json` |
| Boundaries | farm `boundary/field_boundaries.geojson`; field `boundary/field_boundary.geojson` |
| Daily weather | `fields/<field>/weather/daily_weather.csv` |
| SSURGO horizons | `derived/tables/story_east_full_ssurgo.csv` |
| SSURGO summary | `derived/tables/story_east_ssurgo_summary.csv` |
| SSURGO map-unit polygons | `fields/<field>/soil/ssurgo_soil_types.geojson` |
| SoilGrids zonal stats | `shared/soilgrids/tables/soilgrids_field_stats.parquet` (filtered to Story East fields) |
| SoilGrids clipped rasters | `shared/soilgrids/<field>/*.tif` |
| Sentinel-2 manifest/scenes | `fields/<field>/satellite/sentinel/manifest.json`, manifest `raw_tiffs` red/NIR/SCL bands, and preserved `*_ndvi.tif` |
| Sentinel-2 scene metadata snapshot | `config/sentinel2_scene_metadata.json` (62 verified scenes; checked for baseline/offset) |
| Landsat manifest/scenes | `fields/<field>/satellite/landsat/manifest.json` and `*_ndvi.tif` |
| Legacy NDVI joins/composites | `fields/<field>/derived/tables/ndvi_year_crop_join.csv` and `derived/features/ndvi_year_*_composite.tif` |
| Authoritative CDL composition | `derived/tables/story_east_cdl_2021_2025_full_composition.csv` |
| Yearly CDL tables | `derived/tables/story_east_<year>_cdl.csv` |
| Phase 2 baseline | `baselines/phase2_post_extension/runtime_sha256.csv`, `summary.json` |

## Outputs

Written under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/integrated/`
and kept outside Git:

| File | Rows | Primary key | Purpose |
| --- | ---: | --- | --- |
| `field_master.geojson` | 10 | `field_slug` | Field geometry (EPSG:4326), identifiers, areas, centroids, availability flags |
| `field_master.csv` | 10 | `field_slug` | Attribute-only field master (same attributes as GeoJSON) |
| `field_year_master.csv` | 50 | `field_slug + year` | Crop, weather, and per-sensor NDVI summaries with explicit gaps |
| `daily_weather.csv` | 18,260 | `field_slug + date` | Full calendar daily weather, in-season GDD/events, explicit outside-season missing values |
| `ndvi_observations.csv` | 863 | `field_slug + sensor + scene_date + scene_id` | Separate Sentinel-2/Landsat observation dates, metrics, quality flags, change/peak |
| `soil_properties.csv` | 1,838 | `soil_record_id` | Static SSURGO horizon and SoilGrids zonal long property table (source/property/depth/unit/coverage) |
| `soil_ssurgo_summary.csv` | 10 | `field_slug` | Existing SSURGO field summary without legacy placeholder columns |
| `data_coverage_by_field_year.csv` | 50 | `field_slug + year` | Compact coverage and explicit gap view per field-year |
| `data_coverage_manifest.json` | — | — | Scope, definitions, units, source/output hashes, coverage, limitations, preservation, validation |
| `validation_report.json` | — | — | Machine-readable validation results (written by validation CLI) |

Phase 6 writes the same 10-file integrated model and 32-file analytical layer
under separate versioned directories
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/integrated-v2/`
and `.../derived/analytics-v2/`. The Phase 6 integrated `ndvi_observations.csv`
adds correction provenance columns, and both v2 manifests include a
`sentinel2_correction` block. The versioned outputs stay outside Git; see
[`reports/final-project/phase-6/README.md`](../../reports/final-project/phase-6/README.md).

See [`docs/SCHEMAS.md`](docs/SCHEMAS.md) for full column schemas and
[`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md) for definitions, units,
keys, quality flags, and limitations.

## Integrated model rules

### Field and field-year keys

- Canonical join key: `field_slug` (`ia-r1`…`ia-r10`), with
  `field_registry_id` carrying `field.json`'s `IA_R1`-style identifier.
- Exact 10 unique fields and 50 unique `(field_slug, year)` combinations.
- No duplicate field-year rows are created when resolving crop labels.

### Crop classification and legacy resolution

- `story_east_cdl_2021_2025_full_composition.csv` is authoritative; yearly CDL
  tables are validated to match it exactly.
- Dominant crop is the highest-`pct` class per field-year; all 50 field-years
  meet ≥80% dominant share (minimum 88.70%), composition sums are 97.89–99.90%,
  and the remainder is explicit `crop_unclassified_pct` rather than reassigned.
- Existing r1–r5 NDVI joins retain historical 2024/2025 `Unknown` labels
  read-only. The integrated field-year master records the legacy label in
  `legacy_ndvi_join_crop_name` and resolves the authoritative crop with
  `legacy_crop_unknown_resolved` / `crop_label_changed_from_legacy`.

### Weather and GDD

- Growing season: inclusive **April 1–September 30**.
- Reuses the validated Assignment 2/3 definitions: GDD base 10°C, mean cap
  30°C, `GDD_daily = max(0, min((T2M_MAX + T2M_MIN)/2, 30) - 10)` °C-day;
  milestones 500 and 1,000 °C-day; heavy precipitation ≥25 mm/day; hot day
  ≥30°C; extreme heat ≥35°C; frost ≤0°C.
- All calendar days are retained with `in_growing_season`. Outside the growing
  season, GDD and event fields are explicit missing values (blank), never zero.

### NDVI observations

- Sentinel-2 and Landsat remain separate by `sensor`; observations are actual
  scene dates only, with no interpolation or sensor mixing.
- Field-masked valid pixels are finite values in `[-1, 1]`; the minimum valid
  field-pixel fraction is 0.80.
- Each observation carries an explicit `quality_flag` (`ok`,
  `low_valid_fraction`, `no_valid_pixels`) and
  `meets_min_valid_fraction`. Scenes with no valid pixels retain NaN metrics;
  missing is never treated as zero.
- `ndvi_delta`, `change_type` (±0.05 threshold), and `is_peak` are computed only
  from consecutive in-season `ok` scenes. Low/zero-valid in-season scenes get
  `insufficient_valid_pixels`; out-of-season scenes get `outside_season`.
- Composite scene counts are validated to equal Sentinel + Landsat scene counts
  for all 50 field-years; existing composite TIFs are not rewritten.

### Soil properties

- Soil is static only: no soil record has a year, and annual tables explicitly
  record `annual_soil_values_included = false` / `soil_is_static = true`.
- `soil_properties.csv` is long by source/property/depth/unit/coverage:
  - SSURGO: 196 horizon rows × 8 properties = 1,568 rows; horizons with top
    depth <30 cm (bottoms extend to 140 cm); map-unit area fraction computed
    from each field's `ssurgo_soil_types.geojson` in EPSG:5070.
  - SoilGrids: 10 fields × 9 bands × 3 depths = 270 rows at 250 m; depths
    `0-5cm`, `5-15cm`, `15-30cm`.
- Sources are never merged or averaged across each other; overlapping
  properties keep distinct units/depth bases. SoilGrids has no
  available-water-capacity band and no value is imputed.
- `soil_ssurgo_summary.csv` preserves the existing unweighted SSURGO summary
  values and excludes legacy placeholder columns `ph_constraint` and
  `erosion_risk`.

## Validation and results

Final Phase 6 validation passed:

- Phase 6 integrated v2 model: **18/18 checks**, including deterministic
  reproducibility, metadata-verified correction provenance, and preservation.
- Phase 6 analytics v2 outputs: **11/11 checks**, including reproducibility,
  correction-provenance consistency, and preservation.
- Phase 6 dashboard: **14/14 checks**, including versioned paths/cache,
  corrected statistics/`ia-r8` investigation, presentation fixes, AppTest
  interactions, runtime snapshots, and full-baseline verification
  (`--write-snapshot --hash-all-baseline`).
- Legacy dashboard regression: **11/11 checks** with default Phase 3/4 mode.
- Python unit and AppTest suite: **68/68 tests passed**.
- Repository validation (`./scripts/validate.sh`): **PASS**.

Preservation: Phase 2 baseline manifest SHA-256 is unchanged
(`67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`), all
10,584 baseline files are unchanged (0 changed, 0 missing), all 42 legacy
Phase 3/4 runtime files match their snapshot, all 42 Phase 6 v2 files match
their snapshot, and no unexpected runtime files exist.

Phase 3 validation passed **16/16 checks**, Phase 4 passed **10/10 checks**,
and Phase 5 passed **11/11 checks**; all prior evidence remains preserved.

Full reports: [`reports/final-project/README.md`](../../reports/final-project/README.md),
[`reports/final-project/phase-6/validation_report.md`](../../reports/final-project/phase-6/validation_report.md),
and the phase-3/phase-4/phase-5 report folders.

## Limitations

- Static soil properties are separate from annual observations; no soil value
  is assigned a year.
- SSURGO and SoilGrids are kept separate by source/property/depth/unit and
  aggregation level; SoilGrids is coarser (250 m) and lacks an AWC band.
- SSURGO horizons are scoped to top depth <30 cm, and the legacy summary is
  unweighted by horizon thickness/component share.
- Landsat has documented missing months for 19 field-years and low/zero valid
  pixel scenes; all are explicit and never interpolated or zero-filled.
- Weather is NASA POWER grid-cell data, not field-measured weather.
- CDL composition leaves a small explicit unclassified remainder (0.10–2.11%).
- No yield estimates, management claims, causal claims, or composite
  soil-health scores are produced.
- The dashboard is read-only; it adds no runtime files and preserves validated
  Phase 3/4 outputs, Phase 6 v2 outputs, and the Phase 2 baseline byte-for-byte.
- Legacy dashboard mode preserves Phase 3/4 Sentinel-2 post-2022 magnitudes as
  validated but known biased low because `BOA_ADD_OFFSET` (`-1000` DN) was not
  applied in those outputs. Phase 6 mode uses metadata-verified corrected
  Sentinel-2 outputs (`0.875092` 5-year mean peak vs `0.673313` legacy);
  Landsat is unchanged (`0.901882`) and scaling is verified. Sensors are never
  combined (see `docs/NDVI_AUDIT.md`).
- `ia-r8` 2024 Sentinel-2 remains unusually low after correction (eligible
  peak `0.229933` versus `0.850611–0.912910` for the other nine 2024 fields).
  All 9 observations are retained without removal, interpolation, or forced
  explanation; `ia-r8` Landsat remains explicitly missing.
- Assignment 3 rendered field-season dashboards exist only for `ia-r3`; other
  fields have NDVI composites/cards/joins but no rendered dashboards.
- Runtime data live outside Git under `${DATA_PIPELINE_DATA_ROOT}`; external
  reviewers must be given read access to the runtime tree. Launching the
  prebuilt dashboard requires only the versioned `integrated-v2`/`analytics-v2`
  outputs, while full rebuild/validation also requires original runtime inputs
  and the Phase 2 baseline. See
  [`reports/final-project/README.md`](../../reports/final-project/README.md).

## Local docs

- [`GUIDE.md`](GUIDE.md) — routing entrypoint for the workflow
- [`AGENTS.md`](AGENTS.md) — local edit and validation rules
- [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md) — metric, unit, key, and flag definitions
- [`docs/SCHEMAS.md`](docs/SCHEMAS.md) — output and source table schemas
- [`docs/ANALYTICS.md`](docs/ANALYTICS.md) — Phase 4 analytical metric definitions, formulas, outputs, and limitations
- [`docs/DASHBOARD.md`](docs/DASHBOARD.md) — Phase 5/6 Streamlit dashboard architecture, modes, sections, filters, and safeguards
- [`docs/NDVI_AUDIT.md`](docs/NDVI_AUDIT.md) — verified Sentinel-2 vs Landsat NDVI scaling audit and Phase 6 correction provenance
- [`reports/final-project/README.md`](../../reports/final-project/README.md) — final project purpose, methodology, dashboard, findings, limitations, installation, and reproducible reviewer launch
