---
name: row-crop-intelligence
description: "Build and explore a grower-level dashboard integrating field boundaries, crop history, NDVI, weather, and soil intelligence."
license: Apache-2.0
---

# Row Crop Intelligence

Use this skill to assemble a grower's available field data and run an interactive
row-crop intelligence dashboard. It reads canonical data from the external
`DATA_PIPELINE_DATA_ROOT` runtime and writes only derived, compact dashboard
artifacts there.

## Start here

Read `README.md` for setup, source coverage, and launch instructions. Run
`src/build_integrated_dataset.py --grower-slug <slug>` to integrate fields,
then launch `src/row_crop_dashboard.py` with Streamlit. Review `DASHBOARD_INFO.md`
for the narrative, metric definitions, interpretation, limitations, and AI-use
notes. The dashboard labels incomplete source coverage and does not interpret
correlation as causation.
