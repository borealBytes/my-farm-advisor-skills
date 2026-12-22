# Output and Source Schemas

Exact column schemas for the Phase 3 integrated tables. All runtime outputs are
written under
`growers/ia-story-grower/farms/story-east-farm/derived/integrated/` and stay
outside Git. Column order below matches the written files.

## `field_master.geojson` (10 rows, EPSG:4326)

Primary key: `field_slug`. Geometry column: `geometry` (Polygon/MultiPolygon,
EPSG:4326, valid, identical to farm and per-field boundaries).

```text
grower_slug, farm_slug, field_slug, field_registry_id, display_name,
farm_display_name, country, state, state_fips, county_name, county_fips,
boundary_year, boundary_crop_label, boundary_area_ha_est,
boundary_area_acres_est, geometry_area_ha, geometry_area_acres,
area_ha_abs_diff, geometry_valid, geometry_type, centroid_lon, centroid_lat,
weather_lat, weather_lon, crs, boundary_source, csb_id, boundary_path,
field_json_path, weather_path, ssurgo_map_path, has_boundary, has_weather,
has_ssurgo_horizons, has_ssurgo_summary, has_ssurgo_map, has_soilgrids,
has_sentinel, has_landsat, has_ndvi_composite, years_covered,
soil_static_only_note, annual_soil_values_included
```

Notes:

- `field_registry_id` is the `field.json` `field_id` (`IA_R1`–`IA_R10`);
  `field_slug` is the canonical join key (`ia-r1`–`ia-r10`).
- Path columns are relative to the runtime data-pipeline base.
- `geometry_valid = true`, `annual_soil_values_included = false`, and
  `soil_static_only_note = "Static soil properties; not year-specific"`.

## `field_master.csv` (10 rows)

Primary key: `field_slug`. Contains the same 43 attributes as
`field_master.geojson` without `geometry`:

```text
grower_slug, farm_slug, field_slug, field_registry_id, display_name,
farm_display_name, country, state, state_fips, county_name, county_fips,
boundary_year, boundary_crop_label, boundary_area_ha_est,
boundary_area_acres_est, geometry_area_ha, geometry_area_acres,
area_ha_abs_diff, geometry_valid, geometry_type, centroid_lon, centroid_lat,
weather_lat, weather_lon, crs, boundary_source, csb_id, boundary_path,
field_json_path, weather_path, ssurgo_map_path, has_boundary, has_weather,
has_ssurgo_horizons, has_ssurgo_summary, has_ssurgo_map, has_soilgrids,
has_sentinel, has_landsat, has_ndvi_composite, years_covered,
soil_static_only_note, annual_soil_values_included
```

## `field_year_master.csv` (50 rows)

Primary key: `field_slug + year` (exact 10 fields × 5 years, unique).

```text
grower_slug, farm_slug, field_slug, year, crop_code, crop_name,
crop_dominant_pct, crop_dominant_pixel_count, crop_source,
crop_composition_pct_sum, crop_component_count, crop_classes,
crop_unclassified_pct, crop_unknown_flag, crop_dominant_majority,
crop_purity_ge_80pct, legacy_ndvi_join_crop_name,
crop_label_changed_from_legacy, legacy_crop_unknown_resolved,
legacy_ndvi_composite_scene_count, ndvi_composite_scene_count_matches_sensors,
ndvi_composite_sensor_mix, legacy_ndvi_composite_tif,
legacy_ndvi_composite_exists, season_start, season_end, season_days,
precip_total_mm, heavy_precip_days, max_daily_precip_mm,
max_daily_precip_date, hot_days_ge_30c, extreme_heat_days_ge_35c,
hottest_day_max_c, hottest_day_date, frost_days_le_0c, min_temp_c,
min_temp_date, frost_first_date, frost_last_date, mean_temp_c,
gdd_total_c_day, gdd_base_c, gdd_cap_c, gdd_formula,
gdd_milestone_500_date, gdd_milestone_500_cumulative_c_day,
gdd_milestone_1000_date, gdd_milestone_1000_cumulative_c_day,
weather_rows_full_year, weather_complete_calendar_year, weather_missing_days,
weather_source, sentinel_year_status, sentinel_coverage_status,
sentinel_scene_count, sentinel_in_season_scene_count,
sentinel_in_season_eligible_scene_count,
sentinel_in_season_low_quality_scene_count,
sentinel_in_season_no_valid_scene_count, sentinel_coverage_months,
sentinel_missing_months, sentinel_in_season_missing_months,
sentinel_in_season_coverage_gap, sentinel_min_valid_fraction_threshold,
sentinel_min_valid_fraction_eligible,
sentinel_min_valid_fraction_all_in_season, sentinel_peak_ndvi,
sentinel_peak_date, sentinel_increase_events, sentinel_decline_events,
sentinel_stable_events, sentinel_baseline_observations,
sentinel_largest_increase, sentinel_largest_decline, sentinel_scene_dates,
landsat_year_status, landsat_coverage_status, landsat_scene_count,
landsat_in_season_scene_count, landsat_in_season_eligible_scene_count,
landsat_in_season_low_quality_scene_count,
landsat_in_season_no_valid_scene_count, landsat_coverage_months,
landsat_missing_months, landsat_in_season_missing_months,
landsat_in_season_coverage_gap, landsat_min_valid_fraction_threshold,
landsat_min_valid_fraction_eligible, landsat_min_valid_fraction_all_in_season,
landsat_peak_ndvi, landsat_peak_date, landsat_increase_events,
landsat_decline_events, landsat_stable_events, landsat_baseline_observations,
landsat_largest_increase, landsat_largest_decline, landsat_scene_dates,
has_crop, has_weather, has_sentinel_ndvi, has_landsat_ndvi,
annual_soil_values_included, soil_is_static, explicit_gap_notes,
has_explicit_gap
```

Grouped meanings:

- Crop and legacy resolution: `crop_*`, `legacy_ndvi_join_crop_name`,
  `crop_label_changed_from_legacy`, `legacy_crop_unknown_resolved`. The
  authoritative crop is never `Unknown`; the legacy join label is preserved.
- Weather summary: `season_*`, precipitation/temperature/event counts, GDD
  total/base/cap/formula/milestones, calendar completeness, and source.
- Sensor summaries: columns prefixed `sentinel_` and `landsat_` have identical
  meanings per sensor. `*_coverage_months`, `*_missing_months`,
  `*_in_season_missing_months`, and `*_scene_dates` are semicolon-delimited
  strings. Blank peak/change fields indicate no eligible observation or no
  qualifying event, not zero.
- `ndvi_composite_sensor_mix = "sentinel+landsat"` describes the existing
  composite provenance; sensor observations themselves remain separate.
- `annual_soil_values_included = false`, `soil_is_static = true`.
- `has_explicit_gap` / `explicit_gap_notes` summarize documented gaps for the
  field-year.

## `daily_weather.csv` (18,260 rows)

Primary key: `field_slug + date`. 1,826 calendar days per field (2021–2025),
50 complete field-years.

```text
grower_slug, farm_slug, field_slug, year, date, in_growing_season, lat, lon,
T2M, T2M_MAX, T2M_MIN, PRECTOTCORR, ALLSKY_SFC_SW_DWN, RH2M, WS10M, tmean_c,
tmean_capped_c, gdd_c_day, gdd_cumulative_c_day, heavy_precipitation, hot_day,
extreme_heat, frost, weather_source
```

Units: temperatures °C, precipitation mm/day, solar radiation MJ/m²/day,
relative humidity %, wind speed m/s, GDD °C-day, coordinates decimal degrees.
Outside April 1–September 30, `gdd_c_day`, `gdd_cumulative_c_day`, and the four
boolean event fields are blank/NA (explicit missing, not zero). In-season rows
(9,150 total) contain complete computed values.

## `ndvi_observations.csv` (863 rows)

Primary key: `field_slug + sensor + scene_date + scene_id`. Contains 450
Sentinel-2 and 413 Landsat observations across 50 field-years.

```text
grower_slug, farm_slug, field_slug, year, sensor, scene_date, scene_id,
cloud_cover_pct, in_growing_season, quality_flag, meets_min_valid_fraction,
mean_ndvi, std_ndvi, min_ndvi, max_ndvi, p10_ndvi, p50_ndvi, p90_ndvi,
valid_pixels, field_pixels, valid_fraction, ndvi_delta, change_type, is_peak,
ndvi_tif, manifest_path
```

Notes:

- `sensor` is `sentinel` or `landsat`; no interpolation.
- `quality_flag`: `ok`, `low_valid_fraction` (<0.80 valid fraction with >0
  valid pixels), or `no_valid_pixels`.
- `no_valid_pixels` rows have blank/NaN NDVI statistics and `valid_fraction = 0`.
- `change_type`: `baseline`, `increase`, `stable`, `decline` for in-season `ok`
  scenes; `insufficient_valid_pixels` for in-season non-ok scenes;
  `outside_season` for out-of-season scenes. `ndvi_delta` and `is_peak` are
  blank/false except for eligible in-season `ok` scenes.
- `ndvi_tif` is the manifest-referenced source GeoTIFF path; `manifest_path` is
  the sensor manifest path relative to the runtime base.

## `soil_properties.csv` (1,838 rows)

Primary key: `soil_record_id`. Static long table with no `year` column:
1,568 SSURGO horizon property rows (196 horizons × 8 properties) and 270
SoilGrids zonal property rows (10 fields × 9 bands × 3 depths).

```text
soil_record_id, grower_slug, farm_slug, field_slug, soil_source,
aggregation_level, property, property_label, depth_basis, depth_label,
depth_top_cm, depth_bottom_cm, unit, value, value_min, value_max,
value_stdev, coverage_type, coverage_value, coverage_unit, coverage_note,
map_unit_area_ha, map_unit_area_fraction, mukey, compname, comppct_r,
drainagecl, n_pixels, nodata_ratio, scale_factor, source_band, source_url,
accessed_at, gdal_version, source_table, source_row_index, note
```

Source-specific conventions:

| Column/field | SSURGO (`ssurgo`) | SoilGrids (`soilgrids_250m`) |
| --- | --- | --- |
| `aggregation_level` | `horizon` | `zonal_stat_250m` |
| `depth_basis` | `ssurgo_horizon_top_lt_30cm` | `soilgrids_standard_interval` |
| `depth_label` | Actual `<top>-<bottom>cm` | `0-5cm`, `5-15cm`, `15-30cm` |
| `value` | Horizon property value | Zonal mean |
| `value_min/max/stdev` | blank | Zonal min/max/stdev |
| `coverage_type` | `map_unit_component` | `soilgrids_zonal_pixels` |
| `coverage_value/unit` | `comppct_r` / `percent_of_map_unit` | `n_pixels` / `pixels` |
| `map_unit_area_ha/fraction` | From field soil map (EPSG:5070) | blank |
| `mukey/compname/comppct_r/drainagecl` | Populated | blank |
| `n_pixels/nodata_ratio` | blank | Populated |
| `scale_factor/source_band` | blank | SoilGrids band/scale |
| `source_url/accessed_at/gdal_version` | blank | Populated provenance |
| `source_table/source_row_index` | Source horizon table + row index | Source stats table + row index |

Properties/units: see
[`DATA_DICTIONARY.md`](DATA_DICTIONARY.md#static-soil-properties). SSURGO
properties are `organic_matter` (%), `ph_1to1_water` (pH 1:1 H2O),
`available_water_capacity_ratio` (cm/cm), `clay`/`sand`/`silt` (%),
`bulk_density_third_bar` (g/cm3), and `cec_ph7` (cmol(+)/kg). SoilGrids
properties are `bulk_density` (Mg/m3), `cec` (cmol(+)/kg),
`coarse_fragments_volume` (cm3/dm3), `clay`/`sand`/`silt` (%),
`total_nitrogen` (g/kg), `ph_h2o_1to2_5` (pH H2O), and `soil_organic_carbon`
(hg/cdm3). SoilGrids has no AWC band; no value is imputed.

## `soil_ssurgo_summary.csv` (10 rows)

Primary key: `field_slug`. Legacy unweighted horizon summary; legacy
placeholder `ph_constraint` and `erosion_risk` columns are excluded.

```text
grower_slug, farm_slug, field_slug, n_mukeys, n_components, n_horizons,
avg_om_pct, avg_ph, total_aws_inches, avg_cec, avg_clay_pct, avg_sand_pct,
dominant_soil, drainage_class, soil_source, summary_method
```

`summary_method = legacy_unweighted_horizon_summary`; `soil_source = ssurgo`.

## `data_coverage_by_field_year.csv` (50 rows)

Primary key: `field_slug + year`. Compact coverage/gap view derived from
`field_year_master.csv`.

```text
grower_slug, farm_slug, field_slug, year, crop_name, crop_dominant_pct,
crop_composition_pct_sum, crop_unclassified_pct,
crop_label_changed_from_legacy, legacy_crop_unknown_resolved,
weather_complete_calendar_year, weather_missing_days, sentinel_year_status,
sentinel_scene_count, sentinel_in_season_scene_count,
sentinel_in_season_low_quality_scene_count, sentinel_in_season_missing_months,
sentinel_in_season_coverage_gap, landsat_year_status, landsat_scene_count,
landsat_in_season_scene_count, landsat_in_season_eligible_scene_count,
landsat_in_season_low_quality_scene_count,
landsat_in_season_no_valid_scene_count, landsat_missing_months,
landsat_in_season_missing_months, landsat_in_season_coverage_gap,
ndvi_composite_scene_count_matches_sensors,
legacy_ndvi_composite_scene_count, legacy_ndvi_composite_tif,
legacy_ndvi_composite_exists, explicit_gap_notes, has_explicit_gap
```

## `data_coverage_manifest.json`

Top-level keys:

```text
schema_version, phase, project, generated_at_utc, config, scope, definitions,
units, source_inputs, outputs, coverage, limitations, preservation, validation
```

- `config`: path, SHA-256, config version.
- `scope`: grower/farm/display names, state/country, years, exact field list,
  field/field-year counts, output directory.
- `definitions`: approved growing season, GDD, thresholds, NDVI thresholds,
  sensors, no-interpolation flag.
- `units`: explicit weather, NDVI, geometry, crop, and soil units/scale factors.
- `source_inputs`: SHA-256/bytes/existence records for primary source tables,
  Phase 2 provenance, and per-field metadata/boundary/weather/SSURGO maps,
  sensor manifests, NDVI TIFs/composites, and SoilGrids rasters.
- `outputs`: per-table relative path, bytes, SHA-256, rows, primary key,
  columns, CRS.
- `coverage`: crop, weather, per-sensor NDVI, soil source summaries, annual
  `gaps` list, and `static_gaps` list.
- `preservation`: Phase 2 baseline comparison results.
- `validation`: status, report path, timestamp, check/failed counts, and flags
  for preservation/reproducibility checks.

## `validation_report.json`

Top-level keys: `validation`, `generated_at_utc`, `passed`, `check_count`,
`failed_count`, `failed_check_ids`, `checks`, `summary`, `definitions`,
`limitations`. Each check has `id`, `description`, `passed`, `details`.
`summary` contains crop/weather/NDVI/soil/join/preservation/reproducibility
results, including output hashes from the reproducibility rebuild.

## Source input schemas validated

| Source | Validated schema/contract |
| --- | --- |
| Farm boundaries | `field_id`, `country`, `state`, `county_name`, `county_fips`, `state_fips`, `year`, `area_ha_est`, `area_acres`, `source`, `csb_id`, geometry; EPSG:4326; 10 valid polygons matching per-field boundaries |
| Field metadata | `grower_slug`, `farm_slug`, `field_slug`, `field_id`, relative boundary/soil/weather/satellite paths confined to field directory |
| Weather CSV | `date`, `T2M`, `T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`, `lat`, `lon`, `ALLSKY_SFC_SW_DWN`, `RH2M`, `WS10M`; complete calendar year |
| CDL composition | `field_id`, `year`, `crop_code`, `crop_name`, `pixel_count`, `pct`, `crop_source`; no `Unknown`, all 50 field-years, yearly tables identical |
| Satellite manifests | `dataset_name`, `field_id`, `field_slug`, `grower_slug`, `farm_slug`, `years` with `year`, `status`, `scene_count`, `coverage_months`, `missing_months`, `coverage_status`, `scenes` (`scene_id`, `scene_date`, `cloud_cover`, `ndvi_tif`); referenced GeoTIFFs exist |
| SSURGO horizons | `field_id`, `mukey`, `compname`, `comppct_r`, `drainagecl`, `hzdept_r`, `hzdepb_r`, `om_r`, `ph1to1h2o_r`, `awc_r`, `claytotal_r`, `sandtotal_r`, `silttotal_r`, `dbthirdbar_r`, `cec7_r`, `soil_source`; 196 rows |
| SSURGO summary | `field_id`, `n_mukeys`, `n_components`, `n_horizons`, `avg_om_pct`, `avg_ph`, `total_aws_inches`, `avg_cec`, `avg_clay_pct`, `avg_sand_pct`, `dominant_soil`, `drainage_class`, `soil_source`, plus excluded legacy placeholders; 10 rows |
| SSURGO soil maps | `mukey`, geometry; EPSG CRS; valid polygons; mukeys match horizon table; area fractions computed in EPSG:5070 |
| SoilGrids stats | `field_id`, `field_slug`, `band`, `depth`, `unit`, `scale`, `mean`, `min`, `max`, `stdev`, `n_pixels`, `source_url`, `accessed_at`, `gdal_version`, `note`; 270 Story East rows (9 bands × 3 depths × 10 fields) |
| Legacy NDVI join | `field_id`, `field_slug`, `year`, `crop_name`, `scene_count`, `composite_tif`; 5 rows per field; composite TIFs exist; read-only |
