# NDVI Phenology EDA Index

File-level navigation for the satellite NDVI phenology EDA subskill.

## Entry points

- [SKILL.md](SKILL.md) — routing entrypoint: when to use, comparison axes, runtime contract, output policy.
- [README.md](README.md) — overview, artifact table, measured findings, usage, verification.
- [GUIDE.md](GUIDE.md) — metric definitions, figure/table catalogue, flags, determinism, troubleshooting.
- [PROVENANCE.md](PROVENANCE.md) — NDVI, boundary, and crop-label sources, licences, and policy.
- [AGENTS.md](AGENTS.md) — local editing rules for this subskill.

## Code

- [`../../data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py`](../../data-pipeline/src/scripts/reporting/generate_ndvi_phenology_eda.py) — the generator (rasterio, pandas, numpy, matplotlib, scipy, geopandas).

## Runtime outputs

Generated under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/`
and never committed:

- `fig_ndvi_seasonal_curves.png`
- `fig_ndvi_peak_by_grower.png`
- `fig_ndvi_corn_vs_soybean.png`
- `fig_ndvi_sos_by_crop.png`
- `fig_ndvi_eos_by_crop.png`
- `fig_ndvi_season_length.png`
- `fig_ndvi_integrated.png`
- `fig_ndvi_field_small_multiples.png`
- `fig_ndvi_sensor_agreement.png`
- `fig_ndvi_field_year_heatmap.png`
- `seasonal_series.csv`
- `field_phenology_metrics.csv`
- `analysis_crop_comparison.csv`
- `manifest.json`

## Related

- [../INDEX.md](../INDEX.md) — EDA subtree index.
- [../field-eda/INDEX.md](../field-eda/INDEX.md) — the nested-subskill layout this folder follows.
- [../../data-pipeline/README.md](../../data-pipeline/README.md) — runtime setup and pipeline commands.
- [../eda-time-series/GUIDE.md](../eda-time-series/GUIDE.md) — seasonal and longitudinal conventions.
- [../eda-visualize/GUIDE.md](../eda-visualize/GUIDE.md) — chart conventions.
