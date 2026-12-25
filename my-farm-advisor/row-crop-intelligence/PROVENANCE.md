# Provenance

- **Skill:** `row-crop-intelligence`, a new My Farm Advisor grower-level
  integration and dashboard workflow.
- **Inputs:** canonical farm boundary GeoJSON, farm SSURGO summary tables,
  dated field-level Sentinel/Landsat NDVI scene rasters (seasonal calculations)
  and annual composite/crop-year join tables (retained compatibility inputs),
  EDA seasonal weather tables, daily NASA POWER weather records, CDL
  crop-rotation summaries, and
  shared SoilGrids 250 m zonal statistics.
- **Input locations:** `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/`
  (farm-specific boundary, tables, field assets, and optional grower EDA tables).
- **Data handling:** raw data and raster assets remain outside Git. The skill
  writes its integrated CSV, GeoJSON, and manifest to
  `growers/<grower>/derived/row-crop-intelligence/` in the external runtime.
- **Public upstream sources represented by the existing pipeline:** USDA
  Cropland Data Layer and SSURGO, NASA POWER, and Sentinel-2 vegetation
  products, plus ISRIC SoilGrids. SoilGrids topsoil estimates are retained in
  their own columns and are not combined with SSURGO summaries or the SSURGO-based
  screening score. Individual runtime manifests and source records are
  authoritative for specific asset lineage and should be consulted when available.
- **Scoring:** heuristic indicators are authored for this dashboard. They are
  not official USDA measures, calibrated crop models, or certified agronomic
  recommendations.
