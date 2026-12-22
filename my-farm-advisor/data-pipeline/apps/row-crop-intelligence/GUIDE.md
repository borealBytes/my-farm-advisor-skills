---
name: row-crop-intelligence
description: Create and run the reusable grower-level Row Crop Intelligence Streamlit dashboard across all fields for the configured grower, reusing validated read-only loaders and seven dashboard views. Use for grower-level row-crop dashboard creation, field-level overview/map, season story, weather, soil and sustainability, rotation and crops, data quality, launch, and validation. The current app is configured and tested for one Iowa grower (ia-grower / iowa-demo-farm, 10 fields).
version: 1.0.0
author: Boreal Bytes
tags: [dashboard, streamlit, grower, row-crop, visualization, skill]
---

# Workflow: row-crop-intelligence

## Description

Create and run the Row Crop Intelligence data dashboard as a reusable My Farm
Advisor skill at **grower/farm scope** — all fields for the selected grower.
This skill wraps the already implemented and validated Streamlit application in
this folder (`app.py`, `src/`, `tests/`). It reuses the existing cached,
read-only runtime loaders and validated dashboard components; it does not
recalculate metrics in parallel, duplicate chart logic, regenerate datasets, or
modify source data.

## When to Use This Workflow

- A request asks for a grower-level row-crop dashboard or the Row Crop
  Intelligence dashboard across all fields.
- You need the shared seven-view dashboard: Overview, Field Map, Season Story,
  Weather, Soil & Sustainability, Rotation & Crops, and Data Quality.
- You need a repeatable launch and validation workflow for the existing
  validated app without writing runtime data.

Do not use this workflow for:

- A single static field-season storyline PNG — use
  [`../../../eda/season-storylines/GUIDE.md`](../../../eda/season-storylines/GUIDE.md).
- Static cross-grower field-level EDA — use
  [`../../../eda/field-level-eda/GUIDE.md`](../../../eda/field-level-eda/GUIDE.md).
- Standalone Leaflet field maps — use
  [`../../grower-web-map/GUIDE.md`](../../grower-web-map/GUIDE.md) or
  [`../../../admin/interactive-web-map/GUIDE.md`](../../../admin/interactive-web-map/GUIDE.md).

## Grower Scope and Current Limitation

- **Grower-level scope:** the dashboard loads all fields for the configured
  grower/farm. Overview, Field Map, Weather, Rotation & Crops, and Data Quality
  operate across all fields; the sidebar **Field** selector only chooses the
  highlighted/drill-down field for field-specific detail and Season Story. A
  selected field is not the dashboard scope.
- **Current tested scope:** the application has **one configured Iowa grower**
  — grower slug `ia-grower`, farm slug `iowa-demo-farm` (Iowa Demo Farm,
  Kossuth County, Iowa) — with **10 fields** (`ia-r1` through `ia-r10`). The
  default selected field `ia-r3` is only the initial drill-down selection.
- **No fabricated multi-grower support:** arbitrary grower selection is not
  implemented or tested. The current app reads the canonical Iowa runtime path
  in `src/config.py`, `src/data.py`, `src/metrics.py`, and
  `src/data_quality.py`. Do not claim tested multi-grower support or invent
  other growers/farms. If another grower must be supported later, extend the
  app's configuration and read-only loaders explicitly and add tests before
  documenting it as supported.

## Invocation

Invoke the `row-crop-intelligence` skill with a grower-level request, for
example:

> "Create the Row Crop Intelligence dashboard for the configured Iowa grower
> across all 10 fields, then validate all seven views without regenerating
> source data."

The agent should:

1. Read [`README.md`](README.md) and this guide.
2. Confirm `DATA_PIPELINE_DATA_ROOT` points to the runtime base containing
   `data-pipeline/`.
3. Launch or reuse the existing validated app (see Launch below).
4. Validate with the app tests, repository validator, and health check.

Do not describe the invocation as "a dashboard for `ia-r3` only" when
grower-level scope is requested; the app always loads all fields for the
configured grower.

## Inputs and Runtime Paths

All inputs are read from the external runtime tree, never from this checkout:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-grower/farms/iowa-demo-farm/
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/assignment-2/tables/
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/assignment-3-phase1/tables/
```

`DATA_PIPELINE_DATA_ROOT` must be an absolute path to the runtime base (the
parent of `data-pipeline/`). The app's `src/config.py` validates the runtime
root and required files at startup. The loaders in `src/data.py` are read-only
and cached; they never write runtime data, overwrite source files, or create
duplicate datasets. Keep generated/runtime assets outside Git per repository
policy.

## Dependencies

Use the app-only dependency list in [`requirements.txt`](requirements.txt) in a
dedicated virtual environment outside the repository. Do not modify the shared
data-pipeline runtime virtualenv.

```bash
APP_DIR=/home/coder/workspace/final-project/my-farm-advisor/data-pipeline/apps/row-crop-intelligence
APP_VENV=/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence

/home/coder/my-farm-advisor-runtime/data-pipeline/.venv/bin/python -m venv "${APP_VENV}"
"${APP_VENV}/bin/python" -m pip install -r "${APP_DIR}/requirements.txt"
```

Dependencies: Streamlit, pandas, Altair, pydeck, and Plotly.

## Launch

The workflow is repeatable and idempotent: reuse a healthy running process
instead of starting a duplicate, never copy the app into a new location, and
never write or regenerate runtime datasets.

1. Check for an existing healthy process first:

```bash
curl -fsS http://127.0.0.1:8505/_stcore/health
```

If it returns `ok`, reuse that running dashboard instead of launching another
instance on the same port.

2. Otherwise start the existing canonical app:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
cd /home/coder/workspace/final-project/my-farm-advisor/data-pipeline/apps/row-crop-intelligence
/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence/bin/streamlit run app.py
```

Headless start:

```bash
/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence/bin/streamlit run app.py \
  --server.headless true --server.address 0.0.0.0 --server.port 8505
```

The application only reads runtime data; restarting it does not overwrite
source data or create duplicate outputs.

## Reused Validated Components

Do not duplicate calculations or create a second dashboard implementation.
Reuse these components in this folder:

- `app.py` — Streamlit entrypoint and configuration guard.
- `src/config.py` — runtime-root resolution and configured grower/farm scope.
- `src/data.py` — cached read-only loaders, including runtime metadata/manifests.
- `src/state.py` — shared sidebar selection across all seven views.
- `src/ui.py` — shared radio navigation and the seven lazy-rendered views.
- `src/metrics.py`, `src/charts.py`, `src/mapping.py` — overview, coverage,
  charts, and pydeck field map across the farm's fields.
- `src/season.py`, `src/season_charts.py` — Season Story and weather analytics.
- `src/soil.py`, `src/soil_charts.py` — soil summaries and exploratory Soil
  Resilience Indicator.
- `src/rotation.py`, `src/rotation_charts.py` — crop rotation and distribution.
- `src/data_quality.py` — field-by-dataset coverage, provenance, limitations,
  NDVI acquisition/gap table, and verified executive summary.

## Validation

Run from the app directory:

```bash
cd /home/coder/workspace/final-project/my-farm-advisor/data-pipeline/apps/row-crop-intelligence
/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence/bin/python \
  -m unittest discover -s tests -v
```

Run the repository validator from the repository root:

```bash
cd /home/coder/workspace/final-project
./scripts/validate.sh
```

Check the running dashboard health endpoint:

```bash
curl -fsS http://127.0.0.1:8505/_stcore/health
```

Tests use temporary fixture runtimes and must not write runtime datasets into
the repository. Re-running tests and the validator is safe and idempotent.

## Related

- App overview, runtime, install, launch, and test commands:
  [`README.md`](README.md)
- Supplementary project documentation, findings, methodology, AI usage, and
  limitations: [`DASHBOARD_INFO.md`](DASHBOARD_INFO.md)
- Production container and Dokploy deployment notes:
  [`DEPLOYMENT.md`](DEPLOYMENT.md)
- Local edit rules: [`AGENTS.md`](AGENTS.md)
- Cross-grower static EDA: [`../../../eda/field-level-eda/GUIDE.md`](../../../eda/field-level-eda/GUIDE.md)
- One-field season storylines: [`../../../eda/season-storylines/GUIDE.md`](../../../eda/season-storylines/GUIDE.md)
- Interactive grower web map: [`../../grower-web-map/GUIDE.md`](../../grower-web-map/GUIDE.md)
