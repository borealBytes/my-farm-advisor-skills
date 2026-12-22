# Local Instructions

## Purpose

This folder owns the reusable `row-crop-intelligence` My Farm Advisor skill and
the validated grower-level Row Crop Intelligence Streamlit dashboard. The
dashboard loads all fields for the configured grower/farm and provides seven
lazy-rendered views with a shared sidebar selection.

## Safe edit scope

Edits should stay in this folder and its children unless the user explicitly
asks for a broader skill or routing change. Do not change parent `SKILL.md`,
sibling workflows, or root policy from this subskill task unless explicitly
requested. Do not modify runtime source data or prior assignment analyses.

## Read nearby docs first

Read [`GUIDE.md`](GUIDE.md) and [`README.md`](README.md) first. For runtime
behavior, read [`../../AGENTS.md`](../../AGENTS.md) and
[`../../README.md`](../../README.md). For the parent skill map, read
[`../../../SKILL.md`](../../../SKILL.md).

## Local rules

- Keep the skill grower-level: the dashboard operates across all fields for
  the configured grower/farm. The sidebar Field selector is only a highlight
  and drill-down control, not the dashboard scope.
- Be honest about the current configuration: one configured Iowa grower
  (`ia-grower`) and farm (`iowa-demo-farm`) with 10 fields
  (`ia-r1` through `ia-r10`). Do not claim or fabricate tested multi-grower
  support; extend configuration/loaders and tests explicitly if that changes.
- Reuse the existing cached read-only loaders in `src/data.py` and validated
  components in `src/`; do not duplicate calculations, chart builders, or
  dataset generation.
- Read runtime data only from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/...`.
  Never overwrite source data, regenerate datasets, or write runtime assets
  into the repository.
- Keep launch and validation workflows repeatable and idempotent: check the
  health endpoint before starting another Streamlit process, use the canonical
  app directory, and use temporary fixtures for tests.
- Preserve the seven-view navigation, shared sidebar selection, missing-data
  `Not available` behavior, and non-causal agricultural interpretations.

## Local validation

Run the dashboard test suite from this folder:

```bash
/home/coder/my-farm-advisor-runtime/data-pipeline/.venv-row-crop-intelligence/bin/python \
  -m unittest discover -s tests -v
```

Then run `./scripts/validate.sh` from the repository root and verify the
dashboard health check at `http://127.0.0.1:8505/_stcore/health`.

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or
root files. Do not duplicate root-wide asset, vendor, or validation policy here
except this pointer to `../../../../AGENTS.md`.
