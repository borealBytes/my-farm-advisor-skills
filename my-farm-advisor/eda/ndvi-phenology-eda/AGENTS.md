# NDVI Phenology EDA Local Instructions

## Purpose

This folder owns the satellite NDVI phenology EDA subskill: one generator that
derives per-field seasonal greenness metrics from downloaded NDVI scenes and
compares them across crops, fields, years, and growers, writing static figures,
CSV tables, and a manifest.

## Safe edit scope

Keep edits inside `eda/ndvi-phenology-eda/`, except for the generator at
`data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py`. Do not
change sibling EDA guides, the data-pipeline runtime contract, or root policy
from this folder unless the user explicitly asks.

## Read first

- `README.md` for outputs and measured findings.
- `GUIDE.md` for metric definitions and the figure catalogue.
- `PROVENANCE.md` before changing inputs, sources, or the crop/sensor palette.
- `../../data-pipeline/AGENTS.md` for runtime rules.

## Runtime contract

- `DATA_PIPELINE_DATA_ROOT` must be absolute and outside the repository.
- Write outputs only under
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/`.
- Run the generator from the runtime source copy, never from this checkout.
- Refresh the runtime source after editing the generator with
  `install.sh --non-interactive --force-refresh --no-install-deps --persist none`.

## Story rule

Every figure and table must have a story that the measured statistics support.
Before changing a title, caption, or manifest story:

1. read the corresponding statistic in `manifest.json`;
2. state the direction, effect size, and p-value where relevant;
3. mark exploratory or underpowered comparisons as such;
4. never describe a group difference that the test does not show.

Current examples: corn and soybean phenology metrics are not significantly
different (every Mann–Whitney p≥0.41) with 11 corn and 7 soybean field-years, so
the seasonal curve difference is descriptive; only six fields have scenes, so
coverage is a data-availability subset.

## Output policy

- No HTML, dashboard, or report here. The report is a separate one-time artifact.
- Read NDVI scenes and the crop join only; no soil, terrain, or weather inputs.
- Keep 2024–2025 `Unknown` crop labels explicit; do not impute CDL years.
- Do not commit generated artifacts.

## Validation

- `python3 -m py_compile data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py`
- A runtime run that produces all 14 artifacts.
- A repeat run compared by SHA-256 for determinism.
- `./scripts/validate.sh` from the repository root after documentation changes.

## Keep it small

This is a first build meant to be reviewed and improved. Add figures in the same
two-category structure, with one explicit story per artifact, rather than
expanding into a dashboard or a full report.
