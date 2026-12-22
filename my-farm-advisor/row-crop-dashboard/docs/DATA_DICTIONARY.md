# Data Dictionary

Definitions, identifiers, units, quality flags, missing-value conventions, and
limitations for the Phase 3 integrated agricultural data model.

## Scope and identifiers

| Term | Definition |
| --- | --- |
| `grower_slug` | Grower identifier from configuration; `ia-story-grower` |
| `farm_slug` | Farm identifier from configuration; `story-east-farm` |
| `field_slug` | Canonical field join key; `ia-r1`–`ia-r10` |
| `field_registry_id` | Field metadata registry identifier from `field.json`; `IA_R1`–`IA_R10` |
| `year` | Calendar year; 2021–2025 |
| `scene_id` | Sensor scene identifier from the satellite manifest |
| `soil_record_id` | Deterministic long soil property row identifier |
| `field_slug + year` | Canonical field-year key (50 unique combinations) |
| `field_slug + sensor + scene_date + scene_id` | NDVI observation key |
| `field_slug + date` | Daily weather key |
| `soil_record_id` | Static soil property key |

Field-year discovery is configuration-driven and enforces exact 10 fields,
5 years, 50 field-years, matching grower/farm/field identifiers, and no
duplicate field-year records.

## Geometry and area

| Column/unit | Definition |
| --- | --- |
| `geometry` | Field boundary polygon in EPSG:4326, validated against both farm and per-field boundary files |
| `geometry_area_ha`, `boundary_area_ha_est` | Area in hectares; `geometry_area_ha` recomputed in EPSG:5070, compared with the boundary estimate |
| `geometry_area_acres`, `boundary_area_acres_est` | Area in acres (1 ha = 2.471053814671653 acres) |
| `centroid_lon`, `centroid_lat` | Boundary centroid in decimal degrees (EPSG:4326) |
| `weather_lat`, `weather_lon` | NASA POWER grid-cell coordinates used by the weather file; validated to be near the field centroid |

`field_master.csv` contains the same attributes as `field_master.geojson`
without the geometry column. Availability flags (`has_boundary`, `has_weather`,
`has_ssurgo_horizons`, `has_ssurgo_summary`, `has_ssurgo_map`, `has_soilgrids`,
`has_sentinel`, `has_landsat`, `has_ndvi_composite`) are explicit booleans.

## Crop classification (CDL)

| Column | Definition |
| --- | --- |
| `crop_code` | CDL numeric crop code from authoritative composition |
| `crop_name` | Dominant crop class name; never `Unknown` in the integrated field-year master |
| `crop_dominant_pct` | Percentage of field pixels assigned to the dominant crop class |
| `crop_dominant_pixel_count` | Pixel count for the dominant crop class |
| `crop_source` | Always `cdl` in Phase 3 |
| `crop_composition_pct_sum` | Sum of all reported CDL class percentages for the field-year |
| `crop_component_count` | Number of reported CDL classes |
| `crop_classes` | Deterministic `Crop:pct` list ordered by descending share, e.g. `Corn:97.39;Soybeans:1.20` |
| `crop_unclassified_pct` | Explicit remainder `100 - crop_composition_pct_sum` (not reassigned) |
| `crop_unknown_flag` | False for all 50 integrated field-years |
| `crop_dominant_majority` | True when dominant share ≥50% |
| `crop_purity_ge_80pct` | True when dominant share ≥80% (all 50 field-years pass; minimum 88.70%) |
| `legacy_ndvi_join_crop_name` | Historical crop label read from the existing NDVI join, retained read-only |
| `crop_label_changed_from_legacy` | True when authoritative crop differs from legacy join label |
| `legacy_crop_unknown_resolved` | True when legacy `Unknown` was resolved from authoritative CDL (10 r1–r5 2024/2025 field-years) |

The authoritative table is
`derived/tables/story_east_cdl_2021_2025_full_composition.csv`; each yearly
`story_east_<year>_cdl.csv` is validated to match its rows exactly. No crop
classification is inferred from NDVI, and legacy NDVI outputs are not rewritten.

## Weather and GDD

Growing season is inclusive **April 1–September 30** (183 days per year).

| Column | Unit | Definition |
| --- | --- | --- |
| `T2M`, `T2M_MAX`, `T2M_MIN` | °C | NASA POWER daily mean, maximum, minimum air temperature |
| `tmean_c` | °C | `(T2M_MAX + T2M_MIN) / 2` |
| `tmean_capped_c` | °C | `min(tmean_c, 30)` |
| `PRECTOTCORR` | mm/day | Corrected daily precipitation |
| `ALLSKY_SFC_SW_DWN` | MJ/m²/day | All-sky surface shortwave downward irradiance |
| `RH2M` | % | Relative humidity at 2 m |
| `WS10M` | m/s | Wind speed at 10 m |
| `gdd_c_day` | °C-day | `max(0, min((T2M_MAX + T2M_MIN)/2, 30) - 10)` |
| `gdd_cumulative_c_day` | °C-day | Running sum of `gdd_c_day` from April 1 through September 30 |
| `heavy_precipitation` | boolean | `PRECTOTCORR >= 25` mm/day |
| `hot_day` | boolean | `T2M_MAX >= 30` °C (includes extreme-heat days, preserving Assignment 2/3 definition) |
| `extreme_heat` | boolean | `T2M_MAX >= 35` °C |
| `frost` | boolean | `T2M_MIN <= 0` °C |
| `weather_source` | text | `nasa_power` (grid-cell data, not field-measured) |

`in_growing_season` is an explicit boolean. All 365/366 calendar days are
retained. Outside the growing season, `gdd_c_day`, `gdd_cumulative_c_day`, and
all four event flags are blank/NA, never zero.

Field-year weather summaries include `season_start`, `season_end`,
`season_days` (183), `precip_total_mm`, `heavy_precip_days`,
`max_daily_precip_mm`, `max_daily_precip_date`, `hot_days_ge_30c`,
`extreme_heat_days_ge_35c`, `hottest_day_max_c`, `hottest_day_date`,
`frost_days_le_0c`, `min_temp_c`, `min_temp_date`, `frost_first_date`,
`frost_last_date`, `mean_temp_c`, `gdd_total_c_day`, base/cap/formula fields,
and first dates/cumulative values for the 500 and 1,000 °C-day milestones
(blank when a milestone is not reached).

## Satellite NDVI observations

Sentinel-2 and Landsat are separate sensor identities in `sensor`; no
interpolation or cross-sensor mixing is performed.

| Column | Unit/values | Definition |
| --- | --- | --- |
| `sensor` | `sentinel`, `landsat` | Source sensor identity |
| `scene_date` | ISO date | Actual acquisition date from the sensor manifest |
| `scene_id` | text | Scene identifier from the manifest |
| `cloud_cover_pct` | % | Manifest scene cloud cover when available |
| `in_growing_season` | boolean | True for April 1–September 30 of `year` |
| `quality_flag` | `ok`, `low_valid_fraction`, `no_valid_pixels` | Explicit scene quality flag |
| `meets_min_valid_fraction` | boolean | True iff `quality_flag == ok` and `valid_pixels > 0` |
| `valid_pixels`, `field_pixels` | count | Field-masked valid pixels and total masked field pixels |
| `valid_fraction` | fraction 0–1 | `valid_pixels / field_pixels` |
| `mean_ndvi`, `std_ndvi`, `min_ndvi`, `max_ndvi` | index | Field-masked NDVI statistics; valid NDVI range `[-1, 1]` |
| `p10_ndvi`, `p50_ndvi`, `p90_ndvi` | index | Field-masked NDVI percentiles |
| `ndvi_delta` | index difference | Change from previous eligible in-season observation; blank for baseline/non-eligible/out-of-season |
| `change_type` | `baseline`, `increase`, `stable`, `decline`, `insufficient_valid_pixels`, `outside_season` | Change classification |
| `is_peak` | boolean | True for the first maximum observed eligible in-season mean NDVI per sensor-field-year |
| `ndvi_tif` | path | Source NDVI GeoTIFF referenced by the manifest |
| `manifest_path` | path | Sensor manifest relative to the runtime base |

Quality rules:

- Valid pixels are finite values in `[-1, 1]`; cloud-masked/NaN pixels are
  excluded.
- Minimum valid fraction is **0.80** (`DEFAULT_MIN_VALID_FRACTION`).
- `no_valid_pixels` scenes retain all NaN NDVI statistics and `valid_fraction`
  of 0; missing is never treated as zero.
- `low_valid_fraction` and `no_valid_pixels` scenes are retained with explicit
  flags but excluded from `ndvi_delta`, `change_type` (`insufficient_valid_pixels`),
  and `is_peak`.
- `ndvi_delta` and `change_type` use only consecutive in-season `ok` scenes.
  Increase threshold `>= +0.05`; decline threshold `<= -0.05`; otherwise stable.
- Out-of-season observations have `change_type = outside_season`, blank delta,
  and `is_peak = false`.

Sensor summaries in `field_year_master.csv` use prefixes `sentinel_` and
`landsat_` (see `docs/SCHEMAS.md`) and record year status, coverage status,
scene counts, in-season eligible/low-quality/no-valid counts, coverage/missing
months, coverage gap flag, minimum valid fractions, peak NDVI/date,
increase/decline/stable/baseline counts, largest increase/decline, and
semicolon-delimited scene dates. Missing months are explicit; no scene or value
is fabricated. Composite TIF scene counts are validated to equal Sentinel +
Landsat scene counts for all 50 field-years.

## Static soil properties

Soil records are static and have no year. `soil_source` keeps sources
distinguishable: `ssurgo` and `soilgrids_250m`. Sources are not merged or
averaged across each other.

Common soil columns:

| Column | Definition |
| --- | --- |
| `soil_source` | `ssurgo` or `soilgrids_250m` |
| `aggregation_level` | `horizon` (SSURGO) or `zonal_stat_250m` (SoilGrids) |
| `property`, `property_label` | Normalized property name and descriptive label |
| `depth_basis` | `ssurgo_horizon_top_lt_30cm` or `soilgrids_standard_interval` |
| `depth_label` | Actual interval label, e.g. `0-15cm` or `0-5cm` |
| `depth_top_cm`, `depth_bottom_cm` | Depth bounds in cm |
| `unit` | Property-specific unit |
| `value` | Property value in `unit` (SSURGO horizon value or SoilGrids zonal mean) |
| `value_min`, `value_max`, `value_stdev` | SoilGrids zonal min/max/stdev; blank for SSURGO |
| `coverage_type`, `coverage_value`, `coverage_unit` | SSURGO: component percent of map unit; SoilGrids: zonal pixel count |
| `coverage_note` | Human-readable coverage detail |
| `map_unit_area_ha`, `map_unit_area_fraction` | SSURGO map-unit area and field-area fraction (EPSG:5070); blank for SoilGrids |
| `mukey`, `compname`, `comppct_r`, `drainagecl` | SSURGO map unit/component attributes; blank for SoilGrids |
| `n_pixels`, `nodata_ratio` | SoilGrids zonal pixel count and nodata ratio; blank for SSURGO |
| `scale_factor`, `source_band` | SoilGrids scale factor and source band; blank for SSURGO |
| `source_url`, `accessed_at`, `gdal_version` | SoilGrids provenance; blank for SSURGO |
| `source_table`, `source_row_index` | Source table path and row index for traceability |
| `note` | Additional source note (SoilGrids includes `nodata_ratio=...`) |

SSURGO properties (horizons with `hzdept_r < 30` cm; horizon bottoms may extend
deeper, up to 140 cm in this dataset):

| `property` | `unit` | Source field |
| --- | --- | --- |
| `organic_matter` | `%` | `om_r` |
| `ph_1to1_water` | `pH (1:1 H2O)` | `ph1to1h2o_r` |
| `available_water_capacity_ratio` | `cm/cm` | `awc_r` |
| `clay` | `%` | `claytotal_r` |
| `sand` | `%` | `sandtotal_r` |
| `silt` | `%` | `silttotal_r` |
| `bulk_density_third_bar` | `g/cm3` | `dbthirdbar_r` |
| `cec_ph7` | `cmol(+)/kg` | `cec7_r` |

SoilGrids properties (250 m, depths `0-5cm`, `5-15cm`, `15-30cm`):

| `source_band` | `property` | `unit` | Scale factor |
| --- | --- | --- | --- |
| `bdod` | `bulk_density` | `Mg/m3` | 0.01 |
| `cec` | `cec` | `cmol(+)/kg` | 0.1 |
| `cfvo` | `coarse_fragments_volume` | `cm3/dm3` | 0.1 |
| `clay` | `clay` | `%` | 0.1 |
| `nitrogen` | `total_nitrogen` | `g/kg` | 0.01 |
| `phh2o` | `ph_h2o_1to2_5` | `pH (H2O)` | 0.1 |
| `sand` | `sand` | `%` | 0.1 |
| `silt` | `silt` | `%` | 0.1 |
| `soc` | `soil_organic_carbon` | `hg/cdm3` | 0.1 |

SoilGrids has no available-water-capacity band; no value is imputed. SSURGO
map-unit area fractions come from each field's `ssurgo_soil_types.geojson`
projected to EPSG:5070 and sum to 1 per field.

`soil_ssurgo_summary.csv` retains the existing legacy summary values
(`n_mukeys`, `n_components`, `n_horizons`, `avg_om_pct`, `avg_ph`,
`total_aws_inches`, `avg_cec`, `avg_clay_pct`, `avg_sand_pct`,
`dominant_soil`, `drainage_class`, `soil_source`) with
`summary_method = legacy_unweighted_horizon_summary`. Legacy placeholder columns
`ph_constraint` and `erosion_risk` are excluded from the integrated output.

## Missing values and explicit indicators

- Missing weather outside-season GDD/events and missing NDVI metrics are blank
  in CSV and `null` in JSON, never zero.
- `has_explicit_gap` and `explicit_gap_notes` flag field-years with documented
  gaps such as Landsat low-quality scenes or missing in-season months.
- `sentinel_in_season_coverage_gap`, `landsat_in_season_coverage_gap`,
  `landsat_missing_months`, and `landsat_in_season_missing_months` make
  coverage gaps explicit.
- `crop_unclassified_pct` records the CDL remainder explicitly.
- `annual_soil_values_included` (false) and `soil_is_static` (true) prevent
  static soil from being interpreted as annual observations.
- Manifest `coverage.gaps` and `coverage.static_gaps` enumerate annual and
  static data limitations.

## Provenance and validation

`data_coverage_manifest.json` records schema/phase/project, config path and
SHA-256, scope, approved definitions, units, source-input file records and
hashes, output table rows/keys/columns/SHA-256, coverage summaries, limitations,
baseline preservation results, and validation status.

`validation_report.json` records 16 checks with pass/fail status and details,
including schema/unit checks, exact row/key checks, crop resolution, geometry
and acreage, weather formulas/calendar, NDVI sensor/date/quality/change logic,
soil source/property/depth/unit/coverage consistency, join integrity, explicit
missing indicators, preservation of all 10,584 Phase 2 baseline files, and
byte-identical rebuild reproducibility.
