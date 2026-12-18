# Data Pipeline Local Instructions

## Purpose

This folder owns the deterministic data-pipeline subskill. It copies committed baseline `src/` files into live runtime storage, then runs farm data, reporting, and poster scripts from that runtime copy.

## Safe edit scope

Edits should stay in this folder and its children unless the user explicitly asks for a broader skill change. Do not change parent `SKILL.md`, sibling workflows, or root policy from a subskill task unless explicitly requested.

## Read nearby docs first

Read `README.md` first. Review `scripts/install.sh`, `src/scripts/bootstrap_runtime.py`, and `src/scripts/run_farm_pipeline.py` before changing runtime or pipeline behavior. Read `../data-sources/INDEX.md` for related rebuild and reporting workflows.

## Runtime contract

- `DATA_PIPELINE_DATA_ROOT` is required and must be an absolute writable path outside the skill checkout.
- Runtime base is `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`.
- Runtime source is `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src`; run pipeline scripts from that copy, not from the checkout `src/`.
- Runtime venv is `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv` unless `DATA_PIPELINE_VENV_DIR` points to another absolute venv path.
- Generated outputs, downloaded payloads, reports, logs, and manifests belong under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`, not in the skill checkout, and must stay out of Git.
- User-level persistence defaults to `${XDG_CONFIG_HOME:-$HOME/.config}/environment.d/60-my-farm-advisor.conf` with simple `KEY=VALUE` lines. This does not update already-running shells, so also export variables in the current shell before running commands.
- Non-interactive runs fail fast when required environment is missing. They must not fall back to `/data/workspace` or checkout-relative roots.
- Runtime source drift prompts in interactive runs. Non-interactive CI or smoke runs must use `--force-refresh` when replacing a divergent runtime source is intended.

## Command runbook

First-time interactive install with an explicit external data root:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd my-farm-advisor/data-pipeline
./scripts/install.sh
```

First-time install plus shared-data initialization and state-based field seeding:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd my-farm-advisor/data-pipeline
./scripts/install.sh \
  --prepare-shared-data \
  --seed-grower-slug acme-grower \
  --seed-state Illinois \
  --seed-field-count 12 \
  --seed-farm-name "Acme Illinois Farm"
```

Use this pattern when the user asks to initialize the data-pipeline and seed X fields for a grower in a specified state. The seeded farm slug and farm name can be omitted; `farm_dashboard.py create` derives stable defaults from grower and state. Because this path runs the full farm pipeline after seeding boundaries, derived tables, field weather, real DEM terrain, soil outputs, CDL history, satellite/NDVI products, reports, cards, posters, and HTML/Markdown farm reports should generate automatically. The generated farm and field reports do not integrate terrain metrics in this change.

Current-shell export for an existing runtime:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
export DATA_PIPELINE_VENV_DIR="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv"
```

Persist the default data root for future login sessions:

```bash
mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/environment.d"
cat > "${XDG_CONFIG_HOME:-$HOME/.config}/environment.d/60-my-farm-advisor.conf" <<'EOF'
DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
EOF
```

Smoke source-copy install into a temporary external root without writing repo-local `data/`. This intentionally skips dependency and venv creation, so do not invoke `.venv/bin/python` from this no-deps root:

```bash
tmp_root="$(mktemp -d)"
DATA_PIPELINE_DATA_ROOT="$tmp_root" ./scripts/install.sh --non-interactive --force-refresh --no-install-deps
```

Run a structure test from a runtime source copy after the normal installer has created the runtime venv:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/run_farm_pipeline.py --structure-test
```

Run the farm pipeline with default field-location NASA POWER weather and default real DEM terrain. Farm weather samples NASA POWER S3 Zarr at each field centroid, writes the existing farm weather CSV schema, and stages per-field `weather/daily_weather.csv` files. The pipeline invokes `scripts/ingest/download_dem_terrain.py` immediately after field boundary download with live real-source permission, before soil, weather, CDL, satellite, and reporting steps:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/run_farm_pipeline.py \
  --grower-slug il-dekalb-grower \
  --farm-slug dekalb-demo-farm \
  --farm-name "DeKalb Demo Farm" \
  --weather-backend zarr \
  --weather-start-year 2021 \
  --weather-end-year 2025 \
  --weather-time-standard lst
```

Initialize shared geoadmin, maturity, weather, and CDL assets without seeding a farm:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd my-farm-advisor/data-pipeline
./scripts/install.sh --prepare-shared-data
```

The shared maturity initializer writes annual corn RM and soybean MG outputs plus final last-five-year FIPS-average datasets such as `shared/corn_maturity/tables/rm_by_fips_2021_2025_average.parquet` and `shared/soybean_maturity/tables/mg_by_fips_2021_2025_average.parquet`.

Runtime equivalent after install:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/init_shared_data.py \
  --start-year 2021 \
  --end-year 2025 \
  --coverage lower48 \
  --weather-backend zarr \
  --weather-time-standard lst \
  --cdl-scope conus \
  --cdl-latest-year 2025 \
  --cdl-window-years 5
```

The weather step validates any cached farm CSV against the current boundary
field ids and the requested year window, and refetches when either changed (for
example after adding fields), so extending a farm no longer needs an explicit
`--force`. Pass `--force` to refetch unconditionally.

Use the legacy NASA POWER point API only for small debugging pulls:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/run_farm_pipeline.py \
  --grower-slug il-dekalb-grower \
  --farm-slug dekalb-demo-farm \
  --weather-backend api \
  --force
```

Direct DEM terrain CLI runs are still available for focused dry runs, package inspection, or operator-led terrain retries. Normal farm pipeline initialization and add-field runs that invoke `scripts/run_farm_pipeline.py` include real DEM terrain by default. Use `--skip-dem-terrain` only as an explicit operator override when a run must omit DEM terrain. The `scripts/run_farm_pipeline.py --structure-test` path remains no-DEM and no-download. Direct CLI dry-run plans paths and sources without raster writes, downloads, or live services:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/ingest/download_dem_terrain.py \
  --grower il-dekalb-grower \
  --farm dekalb-demo-farm \
  --context-meters 20 \
  --dry-run
```

For a full-package DEM smoke without network access, use offline fixtures only as a direct CLI test-only synthetic path. These outputs are not real grower DEM evidence and must not be cited as farm validation; manifests/source references are marked with `synthetic_fixture=true`, `synthetic://...` source URLs, and warnings. Synthetic fixture mode is unreachable from default orchestration because `run_farm_pipeline.py` does not expose fixture flags. The CLI refuses fixture writes unless `--allow-synthetic-fixtures` is present, and a temporary or disposable runtime root is preferred:

```bash
tmp_root="$(mktemp -d)"
export DATA_PIPELINE_DATA_ROOT="$tmp_root"
cd my-farm-advisor/data-pipeline
./scripts/install.sh --non-interactive --force-refresh
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/ingest/download_dem_terrain.py \
  --grower il-dekalb-grower \
  --farm dekalb-demo-farm \
  --context-meters 20 \
  --offline-fixtures \
  --allow-synthetic-fixtures \
  --limit-fields 1
```

Real grower DEM verification must use cached real source DEM rasters or live provider access. Default farm orchestration already passes `--allow-live-downloads` to `download_dem_terrain.py` after field boundaries. Direct CLI runs require `--allow-live-downloads` when the operator expects provider discovery, network access, and DEM cache writes. Keep `--structure-test` no-DEM, no-download, and DEM-dependency-free. Generated farm and field reports do not integrate terrain metrics in this change.

Force-refresh runtime source for non-interactive CI or smoke tests:

```bash
tmp_root="$(mktemp -d)"
DATA_PIPELINE_DATA_ROOT="$tmp_root" \
  ./scripts/install.sh --non-interactive --force-refresh --no-install-deps
```

Root repository validation after documentation or structure changes:

```bash
cd ../..
./scripts/validate.sh
```

Generate grower-level interactive web maps from existing field boundaries (one
small Leaflet HTML per grower, ESRI World Imagery basemap; see the
[grower-web-map](grower-web-map/SKILL.md) subskill):

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_grower_web_map.py" \
  --all-growers
```

Generate interactive Plotly dashboards for the EDA outputs (self-contained HTML
companions to the static field EDA, field-season, and phenology artifacts; see
the
[plotly-interactive-dashboard](../eda/plotly-interactive-dashboard/SKILL.md)
subskill). Run the static `field-eda` and `ndvi-phenology-eda` generators first
so their CSVs exist; `--share-dir` also copies the pages into the dashboard hub:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_interactive_dashboard.py" \
  --run-name assignment-3 --grower il-grower --field il-1 --year 2023 \
  --share-dir "${DATA_PIPELINE_DATA_ROOT}/dashboard-share/interactive"
```

Generate the farm KPI dashboard — one interactive Plotly **sustainability**
dashboard grouped into five named sections (KPI, Exploratory Visualizations,
Geospatial Analysis, Weather Health, Soil Health) plus a closing Key findings
narrative. KPI leads with the Sustainability Index and its rotation, balance,
climate, and soil levers, plus Conservation Priority and operation context (field
count, acreage, NDVI, rainfall); Soil Health covers metric definitions and a
five-metric scorecard for Soil Health, Sustainability, Crop Stress, Conservation
Priority, and Field Variability; Exploratory covers soil pH distribution, NDVI by
field, environmental correlations, and a field ranking; Weather Health covers
rainfall trends, climate anomalies, temperature/GDD, seasonal variability, and a
weather-to-NDVI outcome panel; and Geospatial Analysis covers two maps
(sustainability/soil; NDVI variability/environmental stress) (see the
[farm-kpi-dashboard](../eda/farm-kpi-dashboard/SKILL.md) subskill).
It reads the same field-EDA and phenology CSVs as the interactive dashboards plus
the per-field SSURGO summaries (and their `ssurgo_full.csv` /
`ssurgo_soil_types.geojson` siblings for Field Variability), daily weather, and
field boundaries, so run those generators first; `--share-dir` also copies the page
into the dashboard hub:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py" \
  --run-name assignment-3 \
  --share-dir "${DATA_PIPELINE_DATA_ROOT}/dashboard-share/interactive"
```

Generate the grower KPI dashboard — the same sustainability dashboard scoped to
one grower across all of its fields, with the same five named sections plus the
closing Key findings narrative (see the
[grower-kpi-dashboard](../eda/grower-kpi-dashboard/SKILL.md) subskill). It reads
the same field-EDA and phenology CSVs plus the per-field SSURGO summaries, daily
weather, and field boundaries, so run those generators first. `--grower` is
required; run it once per grower. It shares the KPI math, figures, page builder,
and sustainability scorecard with the all-growers dashboard:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py" \
  --grower ia-grower \
  --run-name assignment-3 \
  --share-dir "${DATA_PIPELINE_DATA_ROOT}/dashboard-share/interactive"
```

Run the opt-in live farm KPI dashboard app — a local Plotly Dash server with
grower, year, and ranking-metric filters over the same sustainability scorecard
(see the
[farm-kpi-dashboard](../eda/farm-kpi-dashboard/SKILL.md) subskill). It loads the
same field-EDA and phenology CSVs plus the per-field SSURGO summaries, daily
weather, and field boundaries at startup, so run the generators above first. It is
local/dev only: it
binds `127.0.0.1`, has no authentication, and is not a substitute for the static
page. `dash` is listed in `data-pipeline/requirements.txt`; install it with the
normal installer (or `pip install 'dash>=2.17'` into the runtime venv):

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/farm_kpi_dash_app.py" \
  --host 127.0.0.1 --port 8050
```

Expand an existing US (CSB) farm by N fields without re-selecting and
duplicating the fields it already has. The grower/farm directory and
`farm.json` must already exist (scaffold with
`run_farm_pipeline.py --structure-test --grower-slug <g> --farm-slug <f> --farm-name <n>`
first if needed):

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
AG_GROWER_SLUG=il-grower AG_FARM_SLUG=il-farm \
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/ingest/download_csb_fields.py" \
  --bbox 40.5 -87.9 40.95 -87.45 \
  --field-prefix il- --max-fields 6 --field-offset 4 --min-area-ha 40 \
  --country US --state IL --year 2025 \
  --county-name Iroquois --exclude-existing
```

`--exclude-existing` skips CSB ids already recorded in the farm boundary and
`--county-name` keeps added fields inside one county; both are optional and
backwards compatible. `--field-offset 4` continues numbering at `il-5`.

## Local workflow notes

- Keep this skill tiny and operational: copy baseline files from `src/` into live storage, preserve live data across reboot or redeploy, and use auditable `rsync` commands.
- Live data wins unless the user explicitly runs an upgrade or `--force-refresh` workflow.
- Safe data seeding uses `rsync -r --no-times --ignore-existing` and must not overwrite or delete existing files.
- Upgrade data seeding uses `rsync -r --no-times --checksum` and must not delete existing files.
- Keep `src/` shaped like the canonical runtime tree with `growers/`, `shared/`, and `scripts/`.
- Farm weather defaults are `AG_WEATHER_BACKEND=zarr`, `AG_WEATHER_START_YEAR=2021`, `AG_WEATHER_END_YEAR=2025`, and `AG_WEATHER_TIME_STANDARD=lst`. Use CLI arguments first, or set those environment variables for runtime scripts that do not accept CLI arguments directly.
- Do not commit `.env` files for data-pipeline defaults. Persist only `DATA_PIPELINE_DATA_ROOT` through the documented `environment.d` file; weather controls should remain explicit CLI arguments or current-shell exports.

## Local validation

For runtime setup changes, run a temp-root installer smoke command with `--non-interactive --force-refresh --no-install-deps` when dependencies are unavailable, then run `scripts/run_farm_pipeline.py --structure-test` from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src`. Otherwise run `./scripts/validate.sh` from the repository root after structural changes.

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or root files. Do not duplicate root-wide asset, vendor, or validation policy here except this pointer to `../../AGENTS.md`.
