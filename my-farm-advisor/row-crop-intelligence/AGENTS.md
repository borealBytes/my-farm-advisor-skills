# Row Crop Intelligence Local Instructions

- Require an absolute `DATA_PIPELINE_DATA_ROOT`; do not read runtime data from
  the checkout or create repository-local data directories.
- Keep generated integrated tables, manifests, and dashboard data under the
  external runtime at `growers/<grower>/derived/row-crop-intelligence/`.
- The dashboard is grower-level and must tolerate missing soil, NDVI, or
  terrain inputs without substituting zero for missing observations.
- Keep source and tests in this skill directory. Do not copy raw data into Git.
- Run the repository validator and the skill's integration tests after changes.
