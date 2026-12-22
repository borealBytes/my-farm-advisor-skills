# Phase 4 Analytical Metrics and Soil Intelligence

Phase 4 derives reusable, configuration-driven analytical tables from the
validated Phase 3 integrated datasets only. All outputs are descriptive; no
yield estimates, fertilizer or management recommendations, causal claims,
agronomic risk classifications, or composite soil-health scores are produced.

Runtime inputs are read-only from
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/integrated/`
and every input SHA-256 is checked against the Phase 3 manifest before the
build. Runtime outputs are written outside Git to:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/analytics/
```

Configuration: [`config/story_east_phase4.json`](../config/story_east_phase4.json)
defines scope, definitions, method identifiers, and limitations.

## Commands

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime

# Build analytical outputs
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/build_analytics.py

# Validate outputs, Phase 3 inputs, preservation, and determinism
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/row-crop-dashboard/scripts/validate_analytics.py \
  --reproducibility --hash-all-baseline
```

## Shared definitions and formulas

### Averaging and transparency

- **Field-count average:** unweighted mean across fields or field-years with
  non-missing, finite values. Valid and missing counts are reported alongside
  every average.
- **Acreage-weighted average:** weighted mean using `geometry_area_acres` (or
  `geometry_area_ha` where noted), excluding rows with missing values or
  non-positive weights; remaining weights are renormalized. Missing values are
  never replaced by zero.
- **Percent departure:** `(value - reference) / |reference| * 100`; blank when
  the reference is missing or zero.
- **Rank:** `1 = highest`, blank for missing values; ties share the same
  competition rank.
- **Historical baseline:** mean of available years for the same field (or
  farm-year across fields), labeled as a 5-year mean for 2021–2025.
- All CSV/JSON outputs use deterministic ordering, rounding, and JSON
  serialization (`NaN`/`Infinity` written as JSON `null`). Rebuilding produces
  byte-identical CSV and deterministic JSON outputs.

### Growing season and weather

- Growing season: inclusive **April 1–September 30** (183 days per year).
- Reused Assignment 2/3 definitions:
  - `GDD_daily = max(0, min((T2M_MAX + T2M_MIN) / 2, 30) - 10)` °C-day;
    cumulative GDD sums daily values within the growing season.
  - GDD milestones: 500 and 1,000 °C-day (first date cumulative GDD reaches
    each milestone; blank if never reached).
  - Heavy precipitation: `PRECTOTCORR >= 25` mm/day.
  - Hot day: `T2M_MAX >= 30` °C.
  - Extreme heat: `T2M_MAX >= 35` °C.
  - Frost: `T2M_MIN <= 0` °C.
- Weather field-year metrics report calendar-year precipitation and mean
  temperature, growing-season GDD totals/milestones, growing-season event
  counts, and hottest/wettest/coldest day dates and values.
- Weather event-day rows are emitted only for growing-season days satisfying
  an event threshold. Outside-season GDD and event values remain blank.
- Farm-year summaries report **field-count means** and **acreage-weighted
  means** separately for every metric, plus min, max, and valid counts.
- Period summaries report both pooled field-year means (field-count and
  acreage-weighted) and means of annual farm means (field-count and
  acreage-weighted), with valid counts and min/max.

### NDVI and vegetation

- Sentinel-2 and Landsat are strictly separate by `sensor` in every table;
  no combined or interpolated NDVI index is computed.
- Eligible observations are in-season scenes with `quality_flag == "ok"` and
  finite `mean_ndvi`. Non-`ok` in-season scenes (`low_valid_fraction`,
  `no_valid_pixels`) and outside-season scenes are excluded from peak, mean,
  trend, and change metrics, but their counts and flags are retained.
- Per field-year-sensor metrics: total scenes, in-season scenes, eligible
  observations, low-valid/no-valid counts, coverage months/missing months, and
  all Phase 3 coverage flags prefixed by sensor.
- Peak NDVI is the maximum eligible in-season mean NDVI with its scene date.
  Missing eligible observations produce blank peak, mean, trend, and change
  values with `data_status = "no_eligible_in_season_observations"` and an
  explicit `missing_peak_reason`; never zero or interpolated.
- Mean/min eligible NDVI, min-to-peak gain, increase/decline event counts,
  baseline count, and largest increase/decline use eligible observations only.
- **NDVI trend:** ordinary least squares slope of eligible mean NDVI against
  days since April 1 of the same year, reported as **NDVI index per 30 days**
  (`slope * 30`), with R² and observation count `n`. Slope/R² are blank when
  `n < 2` or all x-values are identical.
- Consecutive-change rows preserve all 863 Phase 3 observations. `ndvi_delta`
  and `change_type` (±0.05 threshold: `increase`, `decline`, `stable`) compare
  each eligible observation with the previous eligible observation for the
  same field-year-sensor; non-eligible rows retain blank deltas and an explicit
  `missing_change_reason`.
- Field-sensor summaries aggregate across years with valid counts and
  `missing_years`; farm-year sensor summaries report field-count and
  acreage-weighted means with valid/missing field counts and missing field
  lists; historical comparisons compare field values with field 5-year means
  and farm-year field-count/acreage-weighted means.

### Static soil intelligence

Soil properties are static only: no soil table has a year column, and all soil
outputs carry `soil_is_static = true` and
`annual_soil_values_included = false`. SSURGO and SoilGrids are never merged
or averaged across sources; units, depth bases, and aggregation methods stay
explicit.

#### SSURGO

- Scope: horizon rows with top depth `< 30 cm`; horizon bottoms may extend to
  140 cm (Phase 3 approved scope). Eight properties are summarized.
- **Weighted topsoil method**
  `ssurgo_area_component_thickness_weighted_topsoil_top_lt_30cm`:
  - row weight = `map_unit_area_fraction * (comppct_r / 100) * horizon_thickness_cm`
  - field/property weighted mean = `sum(value * weight) / sum(weight)`
  - weights are normalized across available horizon rows per field/property.
- **Unweighted method** `ssurgo_unweighted_horizon_mean_top_lt_30cm`: simple
  mean across horizon rows; this matches the preserved legacy
  `soil_ssurgo_summary.csv` values.
- Depth profiles group SSURGO horizon rows by field/property/depth interval and
  report weighted and unweighted means plus row counts.
- Map-unit composition reports unique map units per field with
  `map_unit_area_fraction`, component `comppct_r`, dominant-component flag
  (highest `comppct_r`), `component_area_fraction_of_field =
  map_unit_area_fraction * comppct_r / 100`, and horizon record counts.
  Unique map-unit fractions sum to 100% per field/farm; component fractions can
  sum below 100% because `comppct_r` may not total 100% per map unit.
- Drainage summaries report both:
  - `map_unit_area_fraction_of_field` / `farm_area_share_map_unit_pct`,
    assigning each map unit to its dominant component so shares sum to 100%;
  - `component_area_fraction_of_field` / `farm_area_share_component_pct`,
    using all tabulated components (can sum below 100%).
  Both are accompanied by `area_share_note`.
- Legacy summary values (`avg_om_pct`, `avg_ph`, `total_aws_inches`, `avg_cec`,
  `avg_clay_pct`, `avg_sand_pct`, `dominant_soil`, `drainage_class`) are
  preserved separately with method `ssurgo_legacy_summary_preserved`; legacy
  placeholder columns `ph_constraint` and `erosion_risk` are excluded.

#### SoilGrids

- 250 m zonal statistics at `0-5cm`, `5-15cm`, and `15-30cm`; nine properties.
- **0–30 cm weighted method**
  `soilgrids_0_30cm_fixed_interval_thickness_weighted` uses fixed interval
  thickness weights `5/30`, `10/30`, `15/30` normalized across available
  depths: `sum(value * thickness_weight) / sum(thickness_weight)`.
- **0–30 cm unweighted method**
  `soilgrids_0_30cm_unweighted_depth_mean`: simple mean across the three
  standard depths.
- Depth-specific values remain in `soilgrids_depth_profile.csv` and
  `soil_farm_summary.csv` (`soilgrids_depth_specific`).
- SoilGrids has **no available-water-capacity band** in the release used; no
  value is imputed. `soil_awc_availability.csv` records this explicitly, and
  missing-data notices repeat the notice.

### Field benchmarking

- `field_benchmark_metrics.csv` contains 30 metrics × 10 fields = 300 rows:
  geometry area, 5-year weather means, separate Sentinel/Landsat 5-year mean
  peak NDVI and trend, 8 SSURGO weighted topsoil properties, and 9 SoilGrids
  0–30 cm properties.
- Every metric row reports the field value, valid/missing counts, farm
  field-count mean, farm acreage-weighted mean, departures and percent
  departures from both baselines, 1=highest rank, source sensor/soil, unit,
  aggregation method, missing-data note, and an
  `average_definition_note` distinguishing field-count from acreage-weighted
  averages.
- `farm_benchmark_averages.csv` contains one row per metric with field-count
  and acreage-weighted means, min/max/range, valid/missing field counts, missing
  field lists, represented area, source labels, units, and definitions.
- Missing values (for example Landsat for `ia-r8`, which has no eligible
  in-season observations) stay blank and are excluded from averages and ranks;
  they are listed in `missing_fields`.

### Descriptive interpretation and missing data

- `insights.csv` / `insights.json` contain 22 descriptive template insights:
  12 farm-level summaries plus 1 per field (`ia-r1`–`ia-r10`). Each insight
  records category, scope, supporting metric JSON, and explicit limitations.
  Templates use verified metrics only and avoid recommendation, prediction,
  causal, risk-classification, and score language; negation markers are
  permitted only for explicit exclusion statements.
- `missing_data_notices.csv` records 119 explicit notices covering NDVI
  coverage gaps, excluded non-`ok` scenes, missing eligible field-year-sensor
  observations, CDL unclassified remainder, SoilGrids AWC unavailability, and
  the static non-year-specific nature of soil data.
- `farm_summary.json` aggregates overview, crop, weather, NDVI, soil,
  benchmarking, coverage, and limitations with explicit flags
  (`static_only`, `sources_merged=false`, `sensor_separation=true`,
  `no_interpolation=true`, `average_definitions_distinguished=true`).

## Output files

All paths are under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/ia-story-grower/farms/story-east-farm/derived/analytics/`.

| File | Rows | Primary key | Purpose |
| --- | ---: | --- | --- |
| `field_overview.csv` | 10 | `field_slug` | Static field overview, acreage, size rank, crop history summary, coverage counts |
| `field_crop_rotation_history.csv` | 10 | `field_slug` | Wide crop-by-year rotation history and transition counts |
| `field_year_crop_rotation.csv` | 50 | `field_slug + year` | Field-year crop rows with previous/next crop and transition type |
| `annual_crop_distribution.csv` | 10 | `year + crop_name` | Annual crop field counts, acreage, and shares |
| `crop_composition_summary.csv` | 2 | `crop_name` | 2021–2025 field-year and summed-area crop composition |
| `weather_field_year_metrics.csv` | 50 | `field_slug + year` | Weather/GDD metrics, event counts, milestones, completeness |
| `weather_historical_comparisons.csv` | 350 | `field_slug + year + metric` | Field value vs field 5-year and farm-year baselines |
| `weather_event_days.csv` | 3,425 | `field_slug + date + event_type` | Growing-season threshold event days |
| `weather_farm_year_summary.csv` | 5 | `year` | Annual farm field-count and acreage-weighted means |
| `weather_farm_period_summary.csv` | 1 | — | 2021–2025 period means (pooled and mean of annual means) |
| `ndvi_field_year_sensor_summary.csv` | 100 | `field_slug + year + sensor` | Per-sensor eligible metrics, quality/coverage flags, missing status |
| `ndvi_consecutive_changes.csv` | 863 | `field_slug + sensor + scene_date + scene_id` | All observations with eligible consecutive changes and reasons |
| `ndvi_field_sensor_summary.csv` | 20 | `field_slug + sensor` | Per-field-sensor multi-year summaries and missing years |
| `ndvi_farm_year_sensor_summary.csv` | 10 | `year + sensor` | Annual farm field-count and acreage-weighted sensor summaries |
| `ndvi_historical_comparisons.csv` | 100 | `field_slug + year + sensor` | Field-year-sensor peak vs field/farm baselines |
| `soil_ssurgo_field_property_summary.csv` | 80 | `field_slug + property` | SSURGO weighted and unweighted field-property means |
| `soil_ssurgo_depth_profile.csv` | 992 | `field_slug + property + depth_label` | SSURGO depth-interval profiles |
| `soil_ssurgo_map_unit_composition.csv` | 100 | `field_slug + mukey + compname` | Unique map-unit/component area composition |
| `soil_ssurgo_drainage_summary.csv` | 46 | `field_slug + drainage_class` | Field drainage map-unit and component area shares |
| `soil_ssurgo_drainage_farm_summary.csv` | 7 | `drainage_class` | Farm drainage area shares with explicit notes |
| `soilgrids_depth_profile.csv` | 270 | `field_slug + property + depth_label` | SoilGrids depth-specific static values |
| `soilgrids_0_30cm_summary.csv` | 90 | `field_slug + property` | SoilGrids 0–30 cm weighted and unweighted summaries |
| `soil_awc_availability.csv` | 2 | `soil_source` | AWC availability by source; SoilGrids explicitly unavailable |
| `soil_farm_summary.csv` | 67 | `soil_source + property + depth_label + aggregation_method` | Farm soil summaries by source/depth/unit/method |
| `field_benchmark_metrics.csv` | 300 | `metric + field_slug` | Field values, ranks, departures, and farm baselines |
| `farm_benchmark_averages.csv` | 30 | `metric` | Farm field-count and acreage-weighted averages by metric |
| `missing_data_notices.csv` | 119 | `notice_id` | Explicit missing-data, coverage, and static-soil notices |
| `insights.csv` | 22 | `insight_id` | Descriptive farm and field insights with supporting metrics |
| `farm_summary.json` | — | — | Structured farm-level analytical summary and flags |
| `insights.json` | — | — | Descriptive insight objects (`items`) |
| `analytics_manifest.json` | — | — | Scope, definitions, input/output hashes, coverage, preservation, validation |
| `validation_report.json` | — | — | Machine-readable Phase 4 validation results |

## Limitations

- Static soil properties are reported separately from annual observations; no
  soil value is assigned a year.
- SSURGO and SoilGrids remain separate by source, property, depth, unit, and
  method; overlapping properties are not merged or averaged across sources.
- SSURGO horizons are scoped to top depth <30 cm (bottoms to 140 cm); both
  weighted and legacy unweighted summaries are reported.
- SSURGO component percentages can sum below 100% per map unit; map-unit and
  component area shares are reported separately with notes.
- SoilGrids 0–30 cm uses fixed thickness weights (`5/30`, `10/30`, `15/30`);
  SoilGrids is 250 m and has no AWC band in this release, with no imputation.
- Landsat has documented missing months for 19 field-years and `ia-r8` has no
  eligible in-season Landsat observations in 2021–2025; missing peaks/trends
  remain blank, never zero or interpolated.
- Sentinel-2 and Landsat NDVI metrics stay separate; no combined NDVI index is
  computed.
- Weather is NASA POWER grid-cell data, not field-measured weather.
- CDL composition retains a small explicit unclassified remainder (0.10–2.11%);
  crop labels are not inferred from NDVI.
- Automated insights are descriptive templates with limitations and
  missing-data notices only; no yield estimates, management recommendations,
  causal claims, agronomic risk classifications, or composite soil-health
  scores are produced.
- Field-count and acreage-weighted averages are reported separately; NDVI
  averages use only valid eligible observations and report counts and missing
  fields.
- The runtime `farm.json` display name is `Default Farm`; the dashboard
  configuration supplies `Story East Farm`.
