# Local Instructions

## Purpose

This folder owns the reusable field-comparison EDA workflow: static boundary
maps, CDL crop-history views, and weather comparisons for multi-field,
multi-farm datasets. Assignment 2 is the first profile.

## Safe edit scope

Edits should stay in this folder and its children unless the user explicitly
asks for a broader skill change. Do not change parent `SKILL.md`, sibling EDA
workflows, or root policy from a subskill task unless explicitly requested.

## Read nearby docs first

Read `GUIDE.md` first, then `profiles/assignment2.json` and
`examples/README.md`. If routing context is needed, read `../INDEX.md` and
`../../SKILL.md`.

## Local rules

- Read runtime farm data only. Never write to `growers/` or `shared/`.
- County outlines come from the existing local `shared/geoadmin/l2_counties`
  payload. Do not download or regenerate geoadmin data for this module.
- Write generated figures, tables, and manifests only under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-comparison/<profile>/`.
- Do not read soil artifacts.
- Do not generate dashboards or reports. Stop at PNG, CSV, and JSON.
- Keep weather analysis at the POWER-cell or farm-year level; never treat 30
  fields as 30 independent weather series.
- Implemented surface is A1, A2, A3, B1, B2, B3, C1, C2, C3 plus shared
  contract/load/derive/style. Do not add new analyses without an explicit request.

## Local validation

Run `./scripts/validate.sh` from the repository root after structural changes.
For runnable changes, run the module's `--list` command and a full pass against
the runtime data when available.

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or
root files. Do not duplicate root-wide asset, vendor, or validation policy here
except this pointer to `../../../AGENTS.md`.
