# My Farm Advisor

My Farm Advisor is the farm-specific skill umbrella for this repository. It turns any upstream agent runtime into an evidence-first agricultural system that can rebuild farm data, analyze field conditions, generate operator-ready reports, and route day-to-day questions into the right agronomic workflow.

Use this skill when the request is fundamentally about fields, crops, weather, soil, terrain, imagery, reporting, or strategy. It is the top-level router for the farm domain in this repo.

## What This Skill Does

- Routes farm questions into the right operational subtree instead of dumping everything into one giant prompt.
- Connects field operations, data rebuilds, imagery, soil, weather, and strategy work into one coherent system.
- Preserves a field-level source of truth so summaries and recommendations stay traceable.
- Provides both quick guidance docs and scoped agent instructions for repeatable farm workflows.
- Anchors the farm-specific skill layer that sits on top of an upstream agent runtime (OpenClaw, Hermes, or any harness that reads SKILL.md/AGENTS.md).

## Global data coverage (any country, zero accounts)

The pipeline now gives non-US fields the same source lineage as US fields,
with **no API keys, logins, or paid services anywhere in the default path**:

| Capability | US | Canada | Australia | Any other country |
|---|---|---|---|---|
| Field boundaries | USDA CSB GeoParquet + OSM | OSM/Overpass farm rules | OSM/Overpass farm rules | OSM/Overpass ([playbook](data-pipeline/references/field-boundary-sources.md)) |
| Soil (profile) | SSURGO / gNATSGO flags | Ontario detailed DSS + AAFC | ASF via Gaia-DAP (ANSIS) | SoilGrids 250 m global fallback, scale-table verified |
| Crop rotation history | USDA CDL 2008→ | AAFC ACI 2017→ | WorldCereal models, per-year | WorldCereal models, per-year ([routing](data-pipeline/references/crop-rotation-sources.md)) |
| Terrain | USGS 3DEP via The National Map — up to **1 m LiDAR** where mapped; ILHMP (Illinois) | NRCan CanElevation HRDEM 10 m (OGL-Canada) next; today Copernicus GLO-30 | ELVIS/Vicmap state LiDAR next; today GA-tier floor | Copernicus DEM GLO-30, NASADEM 1″, ALOS AW3D30 — resolution-ranked auto-select |
| Weather | NASA POWER public S3 Zarr at field centroid | ← | ← | ← |
| Imagery | Sentinel-2 L2A (10 m, ~5 d) + Landsat C2 L2 (30 m; archive 1982→, pipeline default L8+L9 for the 8-day window) — keyless PC STAC | ← | ← | ←; Sentinel-1 SAR (VV/VH) wired into WorldCereal — real radar via free optional CDSE backend, NODATA in keyless default |
| Admin boundaries / choropleth | geoadmin L1/L2 + combined FIPS | GADM L1/L2 (PRUID-enriched) | `--gadm-iso AUS` (live-verified: 568 LGA units) | `--gadm-iso <ISO3>` — any country; L0 worldwide already |
| Corn RM / Soybean MG (**derived**) | Heuristic FIPS models computed in-house from our own POWER weather — annual `rm_by_fips_YYYY` + 5-year averages | provincial analog | season calendar | season calendar |

Maturity maps are **models, not licensed data**. No open authoritative
source exists for corn RM or soybean MG — each seed company publishes its own
proprietary version — so we generate ours from literature-based heat-unit and
photoperiod models fed by the pipeline's own weather, which means the windows
and assumptions are ours to choose and every year is re-runnable. The same
machinery generalizes: expansion to additional crops and regions (more
calendars, more phenology models) is the planned direction.

Per-year crop-type classification for any field/year runs the open
**WorldCereal default models** (`data-pipeline/src/scripts/ingest/apply_worldcereal.py`)
on Sentinel-2 monthly composites fetched keyless from Microsoft Planetary
Computer — the same anonymous access the NDVI products already use. Season
windows come from the toolbox crop calendar (Southern-Hemisphere cross-year
correct) and every output carries provenance + honest accuracy caveats
(region-dependent; un-fine-tuned regions like Australia may mislabel crops).
Verification figures: `data-pipeline/src/scripts/render_worldcereal.py`.
Soil provider selection: [`soil/soil-routing.md`](soil/soil-routing.md);
new-country checklist: [`data-pipeline/references/field-boundary-sources.md`](data-pipeline/references/field-boundary-sources.md).

## Canonical Farm Data Structure

This skill is built around one deterministic storage model. The hierarchy is:

- `grower` - the customer or operating entity
- `farm` - a named operating unit inside a grower
- `field` - the atomic agronomic unit
- `asset` - the artifacts attached to a farm or field, such as boundaries, soil, satellite, weather, manifests, summaries, reports, and logs

```mermaid
flowchart TD
    accTitle: Farm Data Hierarchy
    accDescr: Canonical farm data hierarchy showing growers containing farms, farms containing fields, and fields or farms containing the operational assets used by the deterministic pipeline.

    grower([🌾 Grower]) --> farm([🚜 Farm])
    farm --> field([📍 Field])

    subgraph farm_assets ["📦 Farm-level assets"]
        direction TB
        farm_boundary[Boundary]
        farm_tables[Tables]
        farm_reports[Reports]
        farm_logs[Logs]
    end

    subgraph field_assets ["🧰 Field-level assets"]
        direction TB
        boundary_asset[Boundary]
        soil_asset[Soil]
        satellite_asset[Satellite]
        weather_asset[Weather]
        manifests_asset[Manifests]
        derived_asset[Derived features and reports]
    end

    farm --> farm_assets
    field --> field_assets

    classDef primary fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a5f
    classDef support fill:#ecfccb,stroke:#65a30d,stroke-width:2px,color:#365314

    class grower,farm,field primary
    class farm_boundary,farm_tables,farm_reports,farm_logs,boundary_asset,soil_asset,satellite_asset,weather_asset,manifests_asset,derived_asset support
```

The canonical on-disk shape is generated under the runtime base `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`. `DATA_PIPELINE_DATA_ROOT` is required and must be an absolute writable path outside this repository.

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/
├── growers/
│   └── <grower_slug>/
│       ├── grower.json
│       ├── logs/
│       └── farms/
│           └── <farm_slug>/
│               ├── farm.json
│               ├── boundary/
│               ├── manifests/
│               ├── logs/
│               ├── derived/
│               │   ├── reports/
│               │   ├── summaries/
│               │   ├── dashboards/
│               │   └── tables/
│               └── fields/
│                   └── <field_slug>/
│                       ├── boundary/
│                       ├── soil/
│                       ├── weather/
│                       ├── satellite/
│                       ├── manifests/
│                       ├── derived/
│                       └── logs/
└── shared/
```

Representative metadata files are generated into the runtime data tree when the pipeline runs:

- grower metadata: `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower_slug>/grower.json`
- farm metadata: `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower_slug>/farms/<farm_slug>/farm.json`

## Deterministic Pipeline Entry Points

The farm skill is not just a loose set of guides. It also ships deterministic pipeline scripts that can rebuild or extend the canonical tree in a repeatable way.

```mermaid
flowchart LR
    accTitle: Deterministic Farm Pipeline Flow
    accDescr: Deterministic farm pipeline showing seed sources and ingest scripts feeding canonical grower, farm, field, and shared outputs before reporting and dashboard generation.

    seed_source([🧱 Seed source files]) --> ingest[📥 Ingest and normalize]
    ingest --> canonical[🌾 Canonical grower, farm, field tree]
    canonical --> reporting[📊 Reports and dashboards]
    canonical --> shared[🗂️ Shared resources]

    classDef primary fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a5f
    classDef support fill:#fef3c7,stroke:#d97706,stroke-width:2px,color:#78350f
    classDef outcome fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d

    class seed_source,canonical primary
    class ingest,reporting support
    class shared outcome
```

High-value pipeline and bootstrap entrypoints include:

- full farm pipeline runner: [`data-pipeline/src/scripts/run_farm_pipeline.py`](data-pipeline/src/scripts/run_farm_pipeline.py)
- runtime bootstrap: [`data-pipeline/src/scripts/bootstrap_runtime.py`](data-pipeline/src/scripts/bootstrap_runtime.py)
- county bootstrap: [`data-pipeline/src/scripts/ingest/bootstrap_farm_from_county.py`](data-pipeline/src/scripts/ingest/bootstrap_farm_from_county.py)
- field download: [`data-pipeline/src/scripts/ingest/download_fields.py`](data-pipeline/src/scripts/ingest/download_fields.py)
- weather download: [`data-pipeline/src/scripts/ingest/download_weather.py`](data-pipeline/src/scripts/ingest/download_weather.py)
- soil download: [`data-pipeline/src/scripts/ingest/download_soil.py`](data-pipeline/src/scripts/ingest/download_soil.py)
- satellite download: [`data-pipeline/src/scripts/ingest/download_satellite_imagery.py`](data-pipeline/src/scripts/ingest/download_satellite_imagery.py)
- reporting bootstrap: [`data-pipeline/src/scripts/reporting_bootstrap.py`](data-pipeline/src/scripts/reporting_bootstrap.py)
- farm markdown/html outputs: [`data-pipeline/src/scripts/reporting/generate_farm_markdown.py`](data-pipeline/src/scripts/reporting/generate_farm_markdown.py), [`data-pipeline/src/scripts/reporting/generate_farm_html.py`](data-pipeline/src/scripts/reporting/generate_farm_html.py)
- field posters: [`data-pipeline/src/scripts/reporting/generate_field_posters.py`](data-pipeline/src/scripts/reporting/generate_field_posters.py)
- soil texture triangles + horizon tables (any survey or grid): [`data-pipeline/src/scripts/reporting/generate_soil_texture_triangles.py`](data-pipeline/src/scripts/reporting/generate_soil_texture_triangles.py)
- standalone weather charts: [`data-pipeline/src/scripts/reporting/generate_weather_charts.py`](data-pipeline/src/scripts/reporting/generate_weather_charts.py)

The most important high-level orchestration docs are:

- deterministic rebuild contract: [`data-sources/farm-data-rebuild/AGENTS.md`](data-sources/farm-data-rebuild/AGENTS.md)
- farm reporting pipeline: [`data-sources/farm-intelligence-reporting/AGENTS.md`](data-sources/farm-intelligence-reporting/AGENTS.md)
- runtime data-pipeline bootstrap behavior: [`data-pipeline/AGENTS.md`](data-pipeline/AGENTS.md)

## Shared Resources

The farm tree includes a `shared/` layer for reusable datasets that are not specific to one field or one farm.

Committed metadata examples already included in the skill tree:

- geoadmin layers under [`data-pipeline/src/shared/geoadmin/`](data-pipeline/src/shared/geoadmin)
- corn maturity baselines under [`data-pipeline/src/shared/corn_maturity/`](data-pipeline/src/shared/corn_maturity)
- soybean maturity baselines under [`data-pipeline/src/shared/soybean_maturity/`](data-pipeline/src/shared/soybean_maturity)
- shared manifest examples under [`data-pipeline/src/shared/manifests/`](data-pipeline/src/shared/manifests)

These shared resources support deterministic rebuilds and reporting without forcing every grower or farm to duplicate the same baseline datasets.

The committed `data-pipeline/src/shared/...` files are metadata, source records, or tiny manifests only. Generated shared payloads are rebuilt under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/shared/...`; do not treat checkout-local `src/shared` paths as generated data destinations.

Geoadmin payloads are handled a little differently from most small reference files: the committed items under `data-pipeline/src/shared/geoadmin/` are metadata records plus downloader code, while the generated GeoJSON/Parquet payloads are rebuilt at runtime under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/shared/geoadmin/{l0_countries,l1_states,l2_counties}/`. See [`docs/GEODATA.md`](docs/GEODATA.md) for the metadata locations, source URL conventions, runtime destinations, and downloader commands.

## Storage Modes

The same farm data model can run against any explicit external runtime root.

```mermaid
flowchart LR
    accTitle: Farm Storage Modes
    accDescr: Storage options for the farm data tree, showing the same canonical structure running under an explicit absolute runtime root on local disk, mounted volume, or object-storage-backed mounts.

    canonical([🌾 Canonical farm tree]) --> local[💻 External local root]
    canonical --> volume[📦 Mounted volume root]
    canonical --> object_store[☁️ S3 or R2]

    classDef primary fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a5f
    classDef support fill:#ecfccb,stroke:#65a30d,stroke-width:2px,color:#365314

    class canonical primary
    class local,volume,object_store support
```

The shipped pipeline/runtime docs require:

- `DATA_PIPELINE_DATA_ROOT` set to an absolute writable path outside the checkout.
- runtime base `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`.
- runtime source copy `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src`; pipeline commands run from this copy, not from checkout `src/`.
- default runtime venv `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv`, unless `DATA_PIPELINE_VENV_DIR` points to another absolute venv path.
- generated outputs under runtime-base children such as `growers/`, `shared/`, reports, logs, and manifests.

The installer in [`data-pipeline/README.md`](data-pipeline/README.md) does not choose a fallback root. A safe first run looks like this:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd my-farm-advisor/data-pipeline
./scripts/install.sh
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/run_farm_pipeline.py --structure-test
```

User-level persistence uses `${XDG_CONFIG_HOME:-$HOME/.config}/environment.d/60-my-farm-advisor.conf` for future sessions only. It does not change the current shell, so command examples still export `DATA_PIPELINE_DATA_ROOT` before running the installer or runtime scripts.

## How It Runs

```mermaid
flowchart TD
    accTitle: Farm Skill Routing Overview
    accDescr: Overview of how the My Farm Advisor umbrella skill routes a farm request into the right operational area and then into guides or AGENTS instructions that produce field-ready outputs.

    request([🌾 Farm request]) --> router[🧭 Umbrella skill router]

    subgraph routing_areas ["📚 Farm workflow areas"]
        direction TB
        admin[Admin]
        data_sources[Data sources]
        eda[EDA]
        field_management[Field management]
        imagery[Imagery]
        soil[Soil]
        terrain[Terrain]
        strategy[Strategy]
        weather[Weather]
    end

    router --> routing_areas
    routing_areas --> guides[[🗂️ Guide or AGENTS instructions]]
    guides --> outputs([✅ Field actions, reports, maps, and rebuild steps])

    classDef primary fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a5f
    classDef support fill:#ecfccb,stroke:#65a30d,stroke-width:2px,color:#365314
    classDef outcome fill:#f3e8ff,stroke:#9333ea,stroke-width:2px,color:#581c87

    class request,router primary
    class guides support
    class outputs outcome
```

The umbrella entrypoint is [`SKILL.md`](SKILL.md). From there, the skill routes into one of the subtree indexes, and then into the actual guide or AGENTS file that does the work.

## Core Capability Areas

| Area             | What it covers                                                         | Start here                                               |
| ---------------- | ---------------------------------------------------------------------- | -------------------------------------------------------- |
| Admin            | Geospatial administration and interactive map workflows                | [`admin/INDEX.md`](admin/INDEX.md)                       |
| Data Sources     | Canonical rebuilds, data pipelines, and farm intelligence reporting    | [`data-sources/INDEX.md`](data-sources/INDEX.md)         |
| EDA              | Exploratory analysis, comparisons, correlations, and time-series views | [`eda/INDEX.md`](eda/INDEX.md)                           |
| Field Management | Boundaries, field sampling, and headlands workflows                    | [`field-management/INDEX.md`](field-management/INDEX.md) |
| Imagery          | Landsat and Sentinel-2 workflows for vegetation and scene analysis     | [`imagery/INDEX.md`](imagery/INDEX.md)                   |
| Soil             | SSURGO, poster-card outputs, and CDL-based soil/crop context           | [`soil/INDEX.md`](soil/INDEX.md)                         |
| Terrain          | DEM source policy, elevation provenance, and terrain derivatives       | [`terrain/INDEX.md`](terrain/INDEX.md)                   |
| Strategy         | Crop strategy and maturity planning workflows                          | [`strategy/INDEX.md`](strategy/INDEX.md)                 |
| Weather          | NASA POWER weather ingestion and downstream weather analysis           | [`weather/INDEX.md`](weather/INDEX.md)                   |

## Typical Workflow

```mermaid
flowchart LR
    accTitle: Farm Workflow Progression
    accDescr: Typical progression from a farm question through area selection, guide selection, execution, and delivery of a field-level output.

    intake([🌱 Start with the question]) --> choose_area{Choose the right farm area}
    choose_area --> open_index[📂 Open subtree index]
    open_index --> select_guide[🗂️ Use guide or AGENTS file]
    select_guide --> run_workflow[⚙️ Run analysis or rebuild]
    run_workflow --> produce_output[📦 Produce field-level output]
    produce_output --> share_result([📣 Share recommendation or artifact])

    classDef primary fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a5f
    classDef process fill:#fef3c7,stroke:#d97706,stroke-width:2px,color:#78350f
    classDef outcome fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d

    class intake,choose_area primary
    class open_index,select_guide,run_workflow,produce_output process
    class share_result outcome
```

Examples:

- "Rebuild the farm from source systems" -> [`data-sources/farm-data-rebuild/AGENTS.md`](data-sources/farm-data-rebuild/AGENTS.md)
- "Generate field boundaries or map views" -> [`field-management/field-boundaries/GUIDE.md`](field-management/field-boundaries/GUIDE.md)
- "Check weather and maturity planning" -> [`weather/INDEX.md`](weather/INDEX.md) and [`strategy/INDEX.md`](strategy/INDEX.md)
- "Prepare a farm intelligence report" -> [`data-sources/farm-intelligence-reporting/AGENTS.md`](data-sources/farm-intelligence-reporting/AGENTS.md)

## Why It Matters In This Repo

```mermaid
flowchart TD
    accTitle: Farm Skill Value In The Repo
    accDescr: Diagram showing how the upstream agent runtime connects to the My Farm Advisor skill layer and how that layer produces operational farm outputs, lineage, reporting, and strategy support.

    upstream([⚙️ Upstream agent runtime]) --> farm_skill[🌾 My Farm Advisor skill layer]

    farm_skill --> field_outputs[🚜 Field operations outputs]
    farm_skill --> lineage[🧬 Traceable data lineage]
    farm_skill --> reporting[📊 Farm reports and dashboards]
    farm_skill --> strategy_outputs[📈 Crop and maturity strategy]

    classDef primary fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a5f
    classDef outcome fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d

    class upstream,farm_skill primary
    class field_outputs,lineage,reporting,strategy_outputs outcome
```

This skill is the main farm-specific intelligence layer. The rest of the repository gives you runtime, channels, gateway behavior, and deployment. This skill tells the system how to think and work like a farm advisor.

## Important Entry Points

- Umbrella router: [`SKILL.md`](SKILL.md)
- Top-level navigation: [`INDEX.md`](INDEX.md)
- Farm data rebuild: [`data-sources/farm-data-rebuild/AGENTS.md`](data-sources/farm-data-rebuild/AGENTS.md)
- Farm reporting: [`data-sources/farm-intelligence-reporting/AGENTS.md`](data-sources/farm-intelligence-reporting/AGENTS.md)
- Field boundaries: [`field-management/field-boundaries/GUIDE.md`](field-management/field-boundaries/GUIDE.md)
- SSURGO workflows: [`soil/ssurgo-soil/GUIDE.md`](soil/ssurgo-soil/GUIDE.md)
- DEM terrain workflows: [`terrain/dem-terrain/SKILL.md`](terrain/dem-terrain/SKILL.md)
- Sentinel-2 workflows: [`imagery/sentinel2-imagery/GUIDE.md`](imagery/sentinel2-imagery/GUIDE.md)
- Weather workflows: [`weather/nasa-power-weather/GUIDE.md`](weather/nasa-power-weather/GUIDE.md)

## Run the KPI dashboards

The EDA subtree ships two interactive Plotly sustainability dashboards: an
all-growers roll-up and a grower-scoped companion. Both tell the same story — the
Sustainability Index and its rotation, balance, climate, and soil levers, plus
Conservation Priority — from the field EDA, NDVI phenology, SSURGO soil,
daily-weather, and field-boundary outputs the pipeline already wrote. They
download nothing and re-run no upstream product.

Prerequisites:

- `DATA_PIPELINE_DATA_ROOT` set to an absolute runtime root outside this checkout.
- The runtime installed and refreshed: `cd data-pipeline && ./scripts/install.sh`.
- Dependencies installed from [`data-pipeline/requirements.txt`](data-pipeline/requirements.txt)
  (`plotly>=5.20` for both pages; `dash>=2.17` for the optional live app). The
  installer creates the runtime venv and installs these by default; pass
  `--no-install-deps` only when the venv already has them.
- The static `field-eda` and `ndvi-phenology-eda` generators run first, so their
  `field_metrics.csv`, `seasonal_series.csv`, and `field_phenology_metrics.csv`
  exist under the runtime `eda/` tree.

All-growers dashboard:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_farm_kpi_dashboard.py" \
  --run-name assignment-3 \
  --share-dir "${DATA_PIPELINE_DATA_ROOT}/dashboard-share/interactive"
```

Grower dashboard (one page per grower; `--grower` is required):

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/generate_grower_kpi_dashboard.py" \
  --grower ia-grower --run-name assignment-3 \
  --share-dir "${DATA_PIPELINE_DATA_ROOT}/dashboard-share/interactive"
```

Outputs (runtime artifacts; never committed):

- All-growers: `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/farm-kpi-dashboard/output/<run-name>/`
- Grower: `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/grower-kpi-dashboard/output/<grower>/<run-name>/`

Optional live app (local/dev only; binds `127.0.0.1`, no auth):

```bash
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/reporting/farm_kpi_dash_app.py" \
  --host 127.0.0.1 --port 8050
```

See [`eda/farm-kpi-dashboard/README.md`](eda/farm-kpi-dashboard/README.md) and
[`eda/grower-kpi-dashboard/README.md`](eda/grower-kpi-dashboard/README.md) for the
full flags, scorecard definitions, and verification steps.

## Data and Runtime Notes

- This skill suite ships large supporting examples and shared data assets.
- The deterministic scripts and data-tree helpers are part of the skill, not just external repo utilities.
- Canonical path helpers live in [`data-pipeline/src/scripts/lib/paths.py`](data-pipeline/src/scripts/lib/paths.py).
- Some workflows assume pulled large files or generated artifacts are available under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`.
- The nested subtree documents are the real operating surface; this README is the map, not the full manual.

## Quick Start

1. Start with [`SKILL.md`](SKILL.md).
2. Open the matching area in [`INDEX.md`](INDEX.md).
3. Follow the linked `GUIDE.md` or `AGENTS.md`.
4. Keep outputs tied back to fields, source data, and reproducible methods.
