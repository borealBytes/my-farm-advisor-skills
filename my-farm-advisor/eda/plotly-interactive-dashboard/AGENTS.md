# Plotly Interactive Dashboard Local Instructions

## Purpose

This folder owns the interactive Plotly companion subskill: one generator that
renders the Assignment 1-3 EDA dashboards as self-contained interactive HTML
pages and links them from the grower dashboard hub.

## Safe edit scope

Keep edits inside `eda/plotly-interactive-dashboard/`, except for the generator
at `data-pipeline/src/scripts/reporting/generate_interactive_dashboard.py` and
the additive `plotly` line in `data-pipeline/requirements.txt`. Do not change
sibling EDA guides, the static generators, the data-pipeline runtime contract,
or root policy from this folder unless the user explicitly asks.

## Read first

- `README.md` for the pages and how the hub links them.
- `GUIDE.md` for the panel catalogue, flags, and determinism.
- `PROVENANCE.md` before changing inputs, sources, or the palette.
- `../field-season-dashboard/README.md` for the static sibling and shared metrics.
- `../../data-pipeline/AGENTS.md` for runtime rules.

## Runtime contract

- `DATA_PIPELINE_DATA_ROOT` must be absolute and outside the repository.
- Write outputs only under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/plotly-interactive-dashboard/output/<run-name>/`.
- Run the generator from the runtime source copy, never from this checkout.
- Refresh the runtime source after editing the generator with
  `install.sh --non-interactive --force-refresh --no-install-deps --persist none`.

## Additive rule

This subskill is opt-in and additive. Do not modify, replace, or delete the
static PNG/PDF/CSV artifacts or their generators. Read the static generators'
CSVs; do not duplicate their analysis logic. Keep the static caveats with the
interactive pages.

## Plotly rule

- Keep pages self-contained: inline Plotly.js, no CDN, no Plotly Cloud or any
  chart-hosting service (grower data is private).
- Keep runs deterministic: explicit `div_id`s, sorted iteration, a fixed palette,
  no timestamps.
- Keep the file count small; `--views` selects which pages to build.

## Output policy

- No report or PDF; HTML pages and a manifest only.
- No new data downloads; read persisted pipeline outputs.
- Do not commit generated artifacts.

## Validation

- `python3 -m py_compile data-pipeline/src/scripts/reporting/generate_interactive_dashboard.py`
- A runtime run that produces all four HTML pages and `manifest.json`.
- A repeat run compared by SHA-256 for determinism.
- `./scripts/validate.sh` from the repository root after documentation changes.

## Keep it small

This is a companion meant to be reviewed. Add panels to the existing pages, one
explicit story each, rather than expanding into a live server or a fourth
framework.
