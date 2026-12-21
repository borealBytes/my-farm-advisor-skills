# Local Instructions

## Purpose

This folder owns the reusable field-season weather + Sentinel-2 NDVI dashboard
workflow under `my-farm-advisor/weather/`.

## Safe edit scope

Edits should stay in this folder and its children unless the user explicitly
asks for a broader skill change. Do not change parent `SKILL.md`, sibling
weather workflows, or root policy from a subskill task unless explicitly
requested. Do not modify validated Assignment 1/2 datasets or existing CDL
tables.

## Read nearby docs first

Read `README.md` for definitions, thresholds, command usage, and limitations,
then `GUIDE.md` for the routing entrypoint. If routing context is needed, read
`../INDEX.md` and `../../SKILL.md`.

## Approved inputs and outputs

- Read only approved runtime inputs under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`.
- Do not download data or regenerate CDL tables in this workflow. The additive
  2024/2025 farm CDL tables are pre-derived, approved Assignment 3 inputs.
- Runtime sidecars and the canonical PNG belong under the field's
  `derived/dashboards/` directory.
- Repository copies are limited to explicitly requested deliverables such as
  `reports/assignment-3/dashboards/`.

## Local validation

Run the workflow's unit tests and then `./scripts/validate.sh` from the
repository root after structural changes. For Assignment 3 runs, use the CLI
with `PYTHONDONTWRITEBYTECODE=1` and the runtime virtualenv Python.

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or
root files. Do not duplicate root-wide asset, vendor, or validation policy here
except this pointer to `../../../AGENTS.md`.
