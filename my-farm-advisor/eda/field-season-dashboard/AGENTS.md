# Field Season Dashboard Local Instructions

## Purpose

This folder owns the single field-year season dashboard subskill: one generator
that pairs a field's satellite NDVI with its daily weather on one page and
writes a static PNG dashboard, CSV/JSON tables, and a manifest.

## Safe edit scope

Keep edits inside `eda/field-season-dashboard/`, except for the generator at
`data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py` and the
shared helpers at `data-pipeline/src/scripts/lib/ndvi_season.py`. Do not change
sibling EDA guides, the data-pipeline runtime contract, or root policy from this
folder unless the user explicitly asks.

## Read first

- `README.md` for the reference field-year and outputs.
- `GUIDE.md` for panel definitions and metric definitions.
- `PROVENANCE.md` before changing inputs, sources, or the palette.
- `../ndvi-phenology-eda/GUIDE.md` for the shared phenology definitions.
- `../../data-pipeline/AGENTS.md` for runtime rules.

## Runtime contract

- `DATA_PIPELINE_DATA_ROOT` must be absolute and outside the repository.
- Write outputs only under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-dashboard/output/<run-name>/`.
- Run the generator from the runtime source copy, never from this checkout.
- Refresh the runtime source after editing the generator or `lib/ndvi_season.py`
  with `install.sh --non-interactive --force-refresh --no-install-deps --persist none`.

## Shared-helper rule

Phenology, NDVI-scene, crop-label, weather/GDD, and the reusable date-alignment
workflow (shared axis, alignment, coverage checks, event detection) live in
`data-pipeline/src/scripts/lib/ndvi_season.py`, not in this generator. Change the
metric or threshold definition there so this dashboard and the NDVI phenology EDA
stay in lockstep. A change to a helper must keep both generators' outputs
deterministic.

## Story rule

Every panel and table must show what the data supports. Label sparse sampling and
gaps (the reference field-year's 48-day Mar–Apr gap and 30-day May–Jun gap)
rather than smoothing them over, and let the coverage checks report weather
present/missing days. Call out detected heavy rain, hot days, cold spells, NDVI
dips, and rapid green-up; never present a cross-sensor rapid change as pure
canopy change. Do not describe cross-field or cross-year differences here; this
subskill is single-scope.

## Output policy

- One field, one year. No comparison, no HTML/dashboard framework, no report.
- Read NDVI scenes and the field's daily weather only.
- Keep crop labels outside the CDL window as explicit `Unknown`.
- Do not commit generated artifacts.

## Validation

- `python3 -m py_compile data-pipeline/src/scripts/reporting/generate_field_season_dashboard.py`
- `python3 -m py_compile data-pipeline/src/scripts/lib/ndvi_season.py`
- A runtime run that produces all 7 artifacts (2 PNG figures, aligned CSV, NDVI CSV, weather CSV, metrics JSON, manifest).
- A repeat run compared by SHA-256 for determinism.
- `./scripts/validate.sh` from the repository root after documentation changes.

## Keep it small

This is a prototype meant to be reviewed. Add panels in the same six-panel page,
with one explicit story each, rather than expanding into multiple fields or years.
