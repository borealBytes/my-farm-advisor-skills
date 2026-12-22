"""Build and write the Phase 4 analytical metrics and soil intelligence layer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from .analytics_benchmarking import (
    build_farm_benchmark_averages,
    build_field_benchmark_metrics,
)
from .analytics_config import AnalyticsConfig
from .analytics_inputs import load_integrated_inputs
from .analytics_interpretation import (
    build_farm_summary,
    build_insights,
    build_missing_data_notices,
    insights_to_frame,
)
from .analytics_math import as_bool_series
from .analytics_ndvi import (
    build_ndvi_consecutive_changes,
    build_ndvi_field_sensor_summary,
    build_ndvi_field_year_sensor_summary,
    build_ndvi_farm_year_sensor_summary,
    build_ndvi_historical_comparisons,
)
from .analytics_overview import (
    build_annual_crop_distribution,
    build_crop_composition_summary,
    build_field_crop_rotation_history,
    build_field_overview,
    build_field_year_crop_rotation,
)
from .analytics_soil import (
    build_soil_awc_availability,
    build_soil_farm_summary,
    build_soil_ssurgo_depth_profile,
    build_soil_ssurgo_drainage_summary,
    build_soil_ssurgo_field_property_summary,
    build_soil_ssurgo_map_unit_composition,
    build_soilgrids_0_30cm_summary,
    build_soilgrids_depth_profile,
)
from .analytics_weather import (
    build_weather_event_days,
    build_weather_farm_period_summary,
    build_weather_farm_year_summary,
    build_weather_field_year_metrics,
    build_weather_historical_comparisons,
)
from .config import natural_sort_key
from .preservation import compare_runtime_to_baseline
from .provenance import (
    file_record,
    relative_to_runtime,
    to_json_safe,
    utc_now_iso,
    write_csv,
    write_json,
)

OUTPUT_SPECS: dict[str, tuple[str, str, str]] = {
    "field_overview_csv": (
        "field_overview.csv",
        "field_slug",
        "Static field overview with acreage, field size rank, crop sequence, and coverage counts",
    ),
    "field_crop_rotation_history_csv": (
        "field_crop_rotation_history.csv",
        "field_slug",
        "Crop-rotation history per field with crop_<year> columns and transition counts",
    ),
    "field_year_crop_rotation_csv": (
        "field_year_crop_rotation.csv",
        "field_slug+year",
        "Field-year crop rotation rows with explicit previous/next crop and transition type",
    ),
    "annual_crop_distribution_csv": (
        "annual_crop_distribution.csv",
        "year+crop_name",
        "Annual crop distribution by field count and acreage share",
    ),
    "crop_composition_summary_csv": (
        "crop_composition_summary.csv",
        "crop_name",
        "Crop composition summary across all field-years",
    ),
    "weather_field_year_metrics_csv": (
        "weather_field_year_metrics.csv",
        "field_slug+year",
        "Growing-season weather metrics, event days, and field 5-year comparisons",
    ),
    "weather_historical_comparisons_csv": (
        "weather_historical_comparisons.csv",
        "field_slug+year+metric",
        "Long-format weather comparisons against field and farm baselines",
    ),
    "weather_event_days_csv": (
        "weather_event_days.csv",
        "field_slug+date+event_type",
        "Every in-season heavy-rain, hot, extreme-heat, and frost field-day",
    ),
    "weather_farm_year_summary_csv": (
        "weather_farm_year_summary.csv",
        "year",
        "Farm annual weather summary with field-count and acreage-weighted averages",
    ),
    "weather_farm_period_summary_csv": (
        "weather_farm_period_summary.csv",
        "one_row",
        "Farm 2021-2025 weather period summary distinguishing average methods",
    ),
    "ndvi_field_year_sensor_summary_csv": (
        "ndvi_field_year_sensor_summary.csv",
        "field_slug+year+sensor",
        "Field-year-sensor NDVI summary with peaks, trends, changes, and all coverage flags",
    ),
    "ndvi_consecutive_changes_csv": (
        "ndvi_consecutive_changes.csv",
        "field_slug+sensor+scene_id",
        "All NDVI observations with explicit change-detection eligibility and sensor identity",
    ),
    "ndvi_field_sensor_summary_csv": (
        "ndvi_field_sensor_summary.csv",
        "field_slug+sensor",
        "Per-field NDVI summary across years, kept separate by sensor",
    ),
    "ndvi_farm_year_sensor_summary_csv": (
        "ndvi_farm_year_sensor_summary.csv",
        "year+sensor",
        "Farm annual NDVI summary per sensor with field-count and acreage-weighted means",
    ),
    "ndvi_historical_comparisons_csv": (
        "ndvi_historical_comparisons.csv",
        "field_slug+year+sensor",
        "Field-year-sensor NDVI comparisons against field and farm baselines",
    ),
    "soil_ssurgo_field_property_summary_csv": (
        "soil_ssurgo_field_property_summary.csv",
        "field_slug+property",
        "SSURGO topsoil field-property summary with weighted and unweighted methods",
    ),
    "soil_ssurgo_depth_profile_csv": (
        "soil_ssurgo_depth_profile.csv",
        "field_slug+property+depth_label",
        "SSURGO horizon depth profile per field/property",
    ),
    "soil_ssurgo_map_unit_composition_csv": (
        "soil_ssurgo_map_unit_composition.csv",
        "field_slug+mukey+compname+comppct_r",
        "SSURGO map-unit and component composition per field",
    ),
    "soil_ssurgo_drainage_summary_csv": (
        "soil_ssurgo_drainage_summary.csv",
        "field_slug+drainage_class",
        "Field SSURGO drainage-class composition (static)",
    ),
    "soil_ssurgo_drainage_farm_summary_csv": (
        "soil_ssurgo_drainage_farm_summary.csv",
        "drainage_class",
        "Farm SSURGO drainage-class composition (static)",
    ),
    "soilgrids_depth_profile_csv": (
        "soilgrids_depth_profile.csv",
        "field_slug+property+depth_label",
        "Preserved SoilGrids depth-specific zonal statistics per field/property",
    ),
    "soilgrids_0_30cm_summary_csv": (
        "soilgrids_0_30cm_summary.csv",
        "field_slug+property",
        "SoilGrids 0-30 cm depth-weighted and unweighted summaries per field/property",
    ),
    "soil_awc_availability_csv": (
        "soil_awc_availability.csv",
        "soil_source+property",
        "AWC availability by soil source with explicit SoilGrids gap notice",
    ),
    "soil_farm_summary_csv": (
        "soil_farm_summary.csv",
        "soil_source+property+aggregation_method+depth_label",
        "Farm static soil summary with field-count and acreage-weighted means",
    ),
    "field_benchmark_metrics_csv": (
        "field_benchmark_metrics.csv",
        "metric+field_slug",
        "Field benchmark metrics with transparent farm field-count and acreage-weighted baselines",
    ),
    "farm_benchmark_averages_csv": (
        "farm_benchmark_averages.csv",
        "metric",
        "Farm benchmark averages per metric distinguishing average definitions",
    ),
    "insights_csv": (
        "insights.csv",
        "insight_id",
        "Farmer-friendly descriptive insights with supporting metrics and limitations",
    ),
    "missing_data_notices_csv": (
        "missing_data_notices.csv",
        "notice_id",
        "Explicit missing-data, exclusion, and unsupported-property notices",
    ),
}

JSON_OUTPUT_FILES: dict[str, str] = {
    "farm_summary_json": "farm_summary.json",
    "insights_json": "insights.json",
}


def _output_frames(result: dict[str, Any]) -> dict[str, pd.DataFrame]:
    return {
        "field_overview_csv": result["field_overview"],
        "field_crop_rotation_history_csv": result["field_crop_rotation_history"],
        "field_year_crop_rotation_csv": result["field_year_crop_rotation"],
        "annual_crop_distribution_csv": result["annual_crop_distribution"],
        "crop_composition_summary_csv": result["crop_composition_summary"],
        "weather_field_year_metrics_csv": result["weather_field_year_metrics"],
        "weather_historical_comparisons_csv": result["weather_historical_comparisons"],
        "weather_event_days_csv": result["weather_event_days"],
        "weather_farm_year_summary_csv": result["weather_farm_year_summary"],
        "weather_farm_period_summary_csv": result["weather_farm_period_summary"],
        "ndvi_field_year_sensor_summary_csv": result[
            "ndvi_field_year_sensor_summary"
        ],
        "ndvi_consecutive_changes_csv": result["ndvi_consecutive_changes"],
        "ndvi_field_sensor_summary_csv": result["ndvi_field_sensor_summary"],
        "ndvi_farm_year_sensor_summary_csv": result[
            "ndvi_farm_year_sensor_summary"
        ],
        "ndvi_historical_comparisons_csv": result["ndvi_historical_comparisons"],
        "soil_ssurgo_field_property_summary_csv": result[
            "soil_ssurgo_field_property_summary"
        ],
        "soil_ssurgo_depth_profile_csv": result["soil_ssurgo_depth_profile"],
        "soil_ssurgo_map_unit_composition_csv": result[
            "soil_ssurgo_map_unit_composition"
        ],
        "soil_ssurgo_drainage_summary_csv": result["soil_ssurgo_drainage_summary"],
        "soil_ssurgo_drainage_farm_summary_csv": result[
            "soil_ssurgo_drainage_farm_summary"
        ],
        "soilgrids_depth_profile_csv": result["soilgrids_depth_profile"],
        "soilgrids_0_30cm_summary_csv": result["soilgrids_0_30cm_summary"],
        "soil_awc_availability_csv": result["soil_awc_availability"],
        "soil_farm_summary_csv": result["soil_farm_summary"],
        "field_benchmark_metrics_csv": result["field_benchmark_metrics"],
        "farm_benchmark_averages_csv": result["farm_benchmark_averages"],
        "insights_csv": result["insights_frame"],
        "missing_data_notices_csv": result["missing_data_notices"],
    }


def compute_analytics_tables(
    config: AnalyticsConfig,
) -> dict[str, Any]:
    """Compute all analytical tables in memory without writing outputs."""
    inputs = load_integrated_inputs(config)
    definitions = config.definitions
    change_threshold = float(definitions.get("ndvi_change_threshold", 0.05))
    config_meta = {
        "phase": config.raw.get("phase"),
        "project": config.raw.get("project"),
        "grower_slug": config.grower_slug,
        "farm_slug": config.farm_slug,
        "farm_display_name": config.farm_display_name,
        "runtime_farm_display_name": inputs.phase3_manifest.get("scope", {}).get(
            "runtime_farm_display_name"
        ),
        "years": list(config.years),
        "definitions": definitions,
        "limitations": config.limitations,
    }

    field_overview = build_field_overview(inputs.field_master, inputs.field_year_master)
    field_crop_rotation_history = build_field_crop_rotation_history(
        inputs.field_master, inputs.field_year_master
    )
    field_year_crop_rotation = build_field_year_crop_rotation(
        inputs.field_master, inputs.field_year_master
    )
    annual_crop_distribution = build_annual_crop_distribution(
        inputs.field_master, inputs.field_year_master
    )
    crop_composition_summary = build_crop_composition_summary(
        inputs.field_master, inputs.field_year_master
    )

    weather_field_year_metrics = build_weather_field_year_metrics(
        inputs.field_master, inputs.field_year_master, inputs.daily_weather
    )
    weather_historical_comparisons = build_weather_historical_comparisons(
        weather_field_year_metrics
    )
    weather_event_days = build_weather_event_days(
        inputs.daily_weather, inputs.field_master
    )
    weather_farm_year_summary = build_weather_farm_year_summary(
        weather_field_year_metrics
    )
    weather_farm_period_summary = build_weather_farm_period_summary(
        weather_field_year_metrics, weather_farm_year_summary
    )

    ndvi_field_year_sensor = build_ndvi_field_year_sensor_summary(
        inputs.field_master,
        inputs.field_year_master,
        inputs.ndvi_observations,
        change_threshold=change_threshold,
    )
    ndvi_consecutive_changes = build_ndvi_consecutive_changes(
        inputs.ndvi_observations, change_threshold=change_threshold
    )
    ndvi_field_sensor = build_ndvi_field_sensor_summary(ndvi_field_year_sensor)
    ndvi_farm_year_sensor = build_ndvi_farm_year_sensor_summary(
        ndvi_field_year_sensor
    )
    ndvi_historical_comparisons = build_ndvi_historical_comparisons(
        ndvi_field_year_sensor
    )

    soil_ssurgo_field_property = build_soil_ssurgo_field_property_summary(
        inputs.field_master, inputs.soil_properties
    )
    soil_ssurgo_depth_profile = build_soil_ssurgo_depth_profile(
        inputs.field_master, inputs.soil_properties
    )
    soil_ssurgo_map_unit_composition = build_soil_ssurgo_map_unit_composition(
        inputs.field_master, inputs.soil_properties
    )
    (
        soil_ssurgo_drainage_summary,
        soil_ssurgo_drainage_farm_summary,
    ) = build_soil_ssurgo_drainage_summary(
        inputs.field_master, soil_ssurgo_map_unit_composition
    )
    soilgrids_depth_profile = build_soilgrids_depth_profile(
        inputs.field_master, inputs.soil_properties
    )
    soilgrids_0_30_summary = build_soilgrids_0_30cm_summary(
        inputs.field_master, soilgrids_depth_profile
    )
    soil_awc_availability = build_soil_awc_availability(inputs.soil_properties)
    soil_farm_summary = build_soil_farm_summary(
        inputs.field_master,
        soil_ssurgo_field_property,
        inputs.soil_ssurgo_summary,
        soilgrids_0_30_summary,
        soilgrids_depth_profile,
    )

    field_benchmark_metrics = build_field_benchmark_metrics(
        inputs.field_master,
        inputs.field_year_master,
        weather_field_year_metrics,
        ndvi_field_year_sensor,
        soil_ssurgo_field_property,
        soilgrids_0_30_summary,
    )
    farm_benchmark_averages = build_farm_benchmark_averages(field_benchmark_metrics)

    missing_data_notices = build_missing_data_notices(
        config_meta,
        inputs.field_year_master,
        ndvi_field_year_sensor,
        soil_awc_availability,
        soil_farm_summary,
        inputs.field_master,
    )
    if not missing_data_notices.empty:
        missing_data_notices.insert(
            0,
            "notice_id",
            [f"notice-{idx:04d}" for idx in range(1, len(missing_data_notices) + 1)],
        )

    insights = build_insights(
        config_meta,
        field_overview,
        field_crop_rotation_history,
        annual_crop_distribution,
        crop_composition_summary,
        field_year_crop_rotation,
        weather_field_year_metrics,
        weather_farm_year_summary,
        weather_farm_period_summary,
        ndvi_field_year_sensor,
        ndvi_field_sensor,
        ndvi_farm_year_sensor,
        soil_ssurgo_field_property,
        soil_ssurgo_drainage_farm_summary,
        soilgrids_0_30_summary,
        soil_awc_availability,
        soil_farm_summary,
        missing_data_notices,
    )
    insights_frame = insights_to_frame(insights)
    farm_summary = build_farm_summary(
        config_meta,
        field_overview,
        field_crop_rotation_history,
        annual_crop_distribution,
        crop_composition_summary,
        field_year_crop_rotation,
        weather_field_year_metrics,
        weather_farm_year_summary,
        weather_farm_period_summary,
        ndvi_field_year_sensor,
        ndvi_field_sensor,
        ndvi_farm_year_sensor,
        soil_ssurgo_field_property,
        soil_ssurgo_drainage_farm_summary,
        soilgrids_0_30_summary,
        soil_awc_availability,
        soil_farm_summary,
        missing_data_notices,
        farm_benchmark_averages,
    )
    return {
        "inputs": inputs,
        "config_meta": config_meta,
        "field_overview": field_overview,
        "field_crop_rotation_history": field_crop_rotation_history,
        "field_year_crop_rotation": field_year_crop_rotation,
        "annual_crop_distribution": annual_crop_distribution,
        "crop_composition_summary": crop_composition_summary,
        "weather_field_year_metrics": weather_field_year_metrics,
        "weather_historical_comparisons": weather_historical_comparisons,
        "weather_event_days": weather_event_days,
        "weather_farm_year_summary": weather_farm_year_summary,
        "weather_farm_period_summary": weather_farm_period_summary,
        "ndvi_field_year_sensor_summary": ndvi_field_year_sensor,
        "ndvi_consecutive_changes": ndvi_consecutive_changes,
        "ndvi_field_sensor_summary": ndvi_field_sensor,
        "ndvi_farm_year_sensor_summary": ndvi_farm_year_sensor,
        "ndvi_historical_comparisons": ndvi_historical_comparisons,
        "soil_ssurgo_field_property_summary": soil_ssurgo_field_property,
        "soil_ssurgo_depth_profile": soil_ssurgo_depth_profile,
        "soil_ssurgo_map_unit_composition": soil_ssurgo_map_unit_composition,
        "soil_ssurgo_drainage_summary": soil_ssurgo_drainage_summary,
        "soil_ssurgo_drainage_farm_summary": soil_ssurgo_drainage_farm_summary,
        "soilgrids_depth_profile": soilgrids_depth_profile,
        "soilgrids_0_30cm_summary": soilgrids_0_30_summary,
        "soil_awc_availability": soil_awc_availability,
        "soil_farm_summary": soil_farm_summary,
        "field_benchmark_metrics": field_benchmark_metrics,
        "farm_benchmark_averages": farm_benchmark_averages,
        "missing_data_notices": missing_data_notices,
        "insights": insights,
        "insights_frame": insights_frame,
        "farm_summary": farm_summary,
    }


def _write_analytics_outputs(
    config: AnalyticsConfig,
    result: dict[str, Any],
    target_dir: Path,
) -> dict[str, Path]:
    target_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    frames = _output_frames(result)
    for key, (filename, _primary_key, _description) in OUTPUT_SPECS.items():
        path = target_dir / filename
        write_csv(frames[key], path)
        paths[key] = path
    for key, filename in JSON_OUTPUT_FILES.items():
        path = target_dir / filename
        payload = (
            result["farm_summary"]
            if key == "farm_summary_json"
            else result["insights"]
        )
        write_json(path, {"items": payload} if key == "insights_json" else payload)
        paths[key] = path
    return paths


def build_analytics_dataset(
    config: AnalyticsConfig,
    output_dir: str | Path | None = None,
    check_preservation: bool = True,
    hash_all_baseline: bool = False,
) -> dict[str, Any]:
    """Compute, write, and manifest all Phase 4 analytical outputs."""
    target_dir = (
        Path(output_dir).expanduser().resolve()
        if output_dir
        else config.analytics_dir
    )
    result = compute_analytics_tables(config)
    paths = _write_analytics_outputs(config, result, target_dir)

    frames = _output_frames(result)
    outputs: dict[str, Any] = {}
    for key, (filename, primary_key, description) in OUTPUT_SPECS.items():
        path = paths[key]
        record = file_record(path, config.runtime_base)
        record.update(
            {
                "rows": int(len(frames[key])),
                "primary_key": primary_key,
                "columns": [str(column) for column in frames[key].columns],
                "description": description,
            }
        )
        outputs[key] = record
    outputs["farm_summary_json"] = {
        **file_record(paths["farm_summary_json"], config.runtime_base),
        "description": "Structured farm-level analytical summary JSON",
    }
    outputs["insights_json"] = {
        **file_record(paths["insights_json"], config.runtime_base),
        "description": "List of farmer-friendly descriptive insights with limitations",
    }

    preservation = None
    if check_preservation:
        if config.base.approved_new_output_prefixes:
            expected_prefixes = list(config.base.approved_runtime_prefixes)
        else:
            try:
                integrated_relative = config.integrated_dir.resolve().relative_to(
                    config.runtime_base.resolve()
                ).as_posix()
                expected_prefixes = [integrated_relative]
            except ValueError:
                expected_prefixes = []
            try:
                analytics_relative = target_dir.resolve().relative_to(
                    config.runtime_base.resolve()
                ).as_posix()
                expected_prefixes.append(analytics_relative)
            except ValueError:
                pass
        preservation = compare_runtime_to_baseline(
            config.runtime_base,
            config.baseline_manifest,
            expected_new_prefixes=expected_prefixes,
            hash_all=hash_all_baseline,
        )

    inputs = result["inputs"]
    config_meta = result["config_meta"]
    field_overview = result["field_overview"]
    ndvi_field_year_sensor = result["ndvi_field_year_sensor_summary"]
    missing_notices = result["missing_data_notices"]
    correction_enabled = bool(config.base.sentinel2_correction_enabled)
    manifest = {
        "schema_version": "2.0" if correction_enabled else "1.0",
        "phase": config.raw.get("phase"),
        "project": config.raw.get("project"),
        "generated_at_utc": utc_now_iso(),
        "config": {
            "path": str(config.config_path),
            "sha256": config.config_sha256,
            "config_version": config.raw.get("config_version"),
        },
        "scope": {
            "grower_slug": config.grower_slug,
            "farm_slug": config.farm_slug,
            "farm_display_name": config.farm_display_name,
            "runtime_farm_display_name": config_meta.get(
                "runtime_farm_display_name"
            ),
            "years": list(config.years),
            "fields": sorted(
                field_overview["field_slug"].astype(str).tolist(),
                key=natural_sort_key,
            ),
            "field_count": int(len(field_overview)),
            "field_year_count": int(len(result["field_year_crop_rotation"])),
            "output_dir": relative_to_runtime(target_dir, config.runtime_base),
            "input_integrated_dir": relative_to_runtime(
                config.integrated_dir, config.runtime_base
            ),
        },
        "definitions": config.definitions,
        "units": {
            "geometry": {"geometry_area_ha": "ha", "geometry_area_acres": "acres"},
            "weather": {
                "precip_total_mm": "mm",
                "mean_temp_c": "degC",
                "gdd_total_c_day": "degC-day",
                "heavy_precip_days": "days",
                "hot_days_ge_30c": "days",
                "extreme_heat_days_ge_35c": "days",
                "frost_days_le_0c": "days",
            },
            "ndvi": {
                "mean_ndvi": "NDVI index (-1 to 1)",
                "peak_ndvi": "NDVI index (-1 to 1)",
                "ndvi_trend_per_30d": "NDVI index per 30 days",
            },
            "soil": {
                "ssurgo_available_water_capacity_ratio": "cm/cm",
                "ssurgo_organic_matter": "%",
                "ssurgo_ph_1to1_water": "pH (1:1 H2O)",
                "ssurgo_clay_sand_silt": "%",
                "ssurgo_bulk_density_third_bar": "g/cm3",
                "ssurgo_cec_ph7": "cmol(+)/kg",
                "soilgrids_bulk_density": "Mg/m3",
                "soilgrids_cec": "cmol(+)/kg",
                "soilgrids_coarse_fragments_volume": "cm3/dm3",
                "soilgrids_clay_sand_silt": "%",
                "soilgrids_total_nitrogen": "g/kg",
                "soilgrids_ph_h2o_1to2_5": "pH (H2O)",
                "soilgrids_soil_organic_carbon": "hg/cdm3",
                "soilgrids_awc": "not available in release",
            },
        },
        "source_inputs": inputs.input_records,
        "outputs": outputs,
        "coverage": {
            "field_count": int(len(field_overview)),
            "field_year_count": int(len(result["field_year_crop_rotation"])),
            "weather_field_year_rows": int(len(result["weather_field_year_metrics"])),
            "weather_event_day_rows": int(len(result["weather_event_days"])),
            "ndvi_field_year_sensor_rows": int(len(ndvi_field_year_sensor)),
            "ndvi_observation_rows_preserved": int(
                len(result["ndvi_consecutive_changes"])
            ),
            "ndvi_missing_eligible_field_year_sensor_rows": int(
                (ndvi_field_year_sensor["data_status"] != "observed").sum()
            ),
            "soil_ssurgo_horizon_property_rows": int(
                len(result["soil_ssurgo_depth_profile"])
            ),
            "soil_ssurgo_map_unit_component_rows": int(
                len(result["soil_ssurgo_map_unit_composition"])
            ),
            "soilgrids_depth_rows": int(len(result["soilgrids_depth_profile"])),
            "soil_static_only": True,
            "ndvi_sensors_separate": True,
            "missing_data_notice_rows": int(len(missing_notices)),
        },
        "limitations": config.limitations,
        "preservation": preservation,
        "validation": {
            "status": "not_yet_run",
            "report_path": "validation_report.json",
        },
    }
    if correction_enabled and inputs.phase3_manifest.get("sentinel2_correction"):
        manifest["sentinel2_correction"] = inputs.phase3_manifest["sentinel2_correction"]
    manifest = to_json_safe(manifest)
    manifest_path = target_dir / "analytics_manifest.json"
    write_json(manifest_path, manifest)
    return {
        "result": result,
        "frames": frames,
        "output_paths": paths,
        "manifest_path": manifest_path,
        "manifest": manifest,
    }
