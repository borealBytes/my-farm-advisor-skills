# Local Instructions

## Purpose

This folder owns the reusable field-season storyline workflow: five four-panel
dashboards that pair discrete Sentinel-2 NDVI observations with modeled daily
weather and cumulative GDD for one field.

## Safe edit scope

Edits should stay in this folder and its children unless the user explicitly
asks for a broader skill change. The runnable renderer lives in
`../../data-pipeline/src/scripts/reporting/render_season_storylines.py` and the
shared event/weather helpers live in
`../../data-pipeline/src/scripts/lib/season_storylines.py`; edit them only when
the task is this workflow. Do not change parent `SKILL.md`, sibling EDA
workflows, or root policy from a subskill task unless explicitly requested.

## Read nearby docs first

Read `GUIDE.md` first. If routing context is needed, read `../INDEX.md` and
`../../SKILL.md`. Read `../field-level-eda/GUIDE.md` when the task is
cross-grower comparison rather than one-field storylines.

## Output rules

- Phase 1 tables are read-only inputs under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/assignment-3-phase1/tables/`.
- Assignment #3 PNGs are committed deliverables under
  `../../data-pipeline/reports/assignment-3-season-storylines/figures/`.
  Other runs should default to the runtime tree.
- Never interpolate NDVI or present a connector as daily data.
- Label NASA POWER weather as modeled data.
- Do not attribute NDVI changes to weather without evidence.
- Every figure callout must exist in `tables/event_summary.csv` with a source
  table and column reference.

## Local validation

Run the renderer's validation mode, then the report-level wrapper:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/tests/check_season_storylines.py \
  --report-dir /absolute/path/to/repo/my-farm-advisor/data-pipeline/reports/assignment-3-season-storylines
```

Also run `./scripts/validate.sh` from the repository root after structural
changes, and visually inspect all five PNGs for clipping or overlap.

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or
root files. Do not duplicate root-wide asset, vendor, or validation policy here
except this pointer to `../../../AGENTS.md`.
