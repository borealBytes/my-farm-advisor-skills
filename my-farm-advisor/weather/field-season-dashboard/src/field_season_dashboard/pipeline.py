"""Orchestration for the reusable field-season dashboard workflow."""

from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

from .captions import build_caption
from .constants import (
    DEFAULT_MIN_VALID_FRACTION,
    EXTREME_HEAT_C,
    FROST_C,
    GDD_BASE_C,
    GDD_CAP_C,
    GDD_MILESTONES_C_DAY,
    HEAVY_PRECIPITATION_MM,
    HOT_DAY_C,
    NDVI_CHANGE_THRESHOLD,
    growing_season_bounds,
    growing_season_label,
)
from .events import detect_events, events_to_dataframe
from .inputs import (
    InputValidationError,
    load_crop_selection,
    load_field_metadata,
    relative_to_runtime,
    resolve_field_paths,
    resolve_runtime_base,
    sha256_file,
)
from .ndvi import extract_sentinel_ndvi, load_field_boundary
from .render import render_dashboard
from .validation import (
    DashboardValidationError,
    add_check,
    build_validation_report,
    require_passing,
    validate_caption,
    validate_crop_selection,
    validate_events,
    validate_ndvi_observations,
    validate_png_output,
    validate_shared_axis,
    validate_weather_season,
)
from .weather import (
    compute_seasonal_weather,
    load_daily_weather,
    summarize_weather,
)


def _describe_location(boundary) -> str:
    props = boundary.iloc[0].to_dict()
    county = props.get("county_name") or props.get("county") or props.get("NAME")
    state = props.get("state") or props.get("STATE") or props.get("state_abbr")
    if county:
        county_text = str(county).strip()
        if not county_text.lower().endswith("county"):
            county_text = f"{county_text} County"
        if state:
            return f"{county_text}, {state}"
        return county_text
    if state:
        return str(state)
    return ""


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _write_csv(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)


def _input_record(
    role: str, path: Path, runtime_base: Path, **extra: Any
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "role": role,
        "path": relative_to_runtime(path, runtime_base),
        "absolute_path": str(path.resolve()),
        "sha256": sha256_file(path),
    }
    record.update(extra)
    return record


def run_field_season_dashboard(
    field_slug: str,
    year: int,
    grower_slug: str | None = None,
    farm_slug: str | None = None,
    data_root: str | Path | None = None,
    repo_output: str | Path | None = None,
    runtime_output_dir: str | Path | None = None,
    min_valid_fraction: float = DEFAULT_MIN_VALID_FRACTION,
    dpi: int = 200,
) -> dict[str, Any]:
    """Generate and validate one field-season dashboard for one year.

    Only existing approved runtime inputs are read: field boundary, Sentinel-2
    manifest and NDVI GeoTIFFs, field ``daily_weather.csv``, and the existing
    farm CDL crop-year table. The function writes the PNG plus deterministic
    sidecar tables, manifest, caption, and validation report.
    """
    runtime_base = resolve_runtime_base(data_root)
    paths = resolve_field_paths(
        runtime_base, field_slug, int(year), grower_slug, farm_slug
    )
    runtime_out = (
        Path(runtime_output_dir).expanduser().resolve(strict=False)
        if runtime_output_dir is not None
        else paths.runtime_dashboard_dir
    )
    runtime_out.mkdir(parents=True, exist_ok=True)
    checks: list[dict[str, Any]] = []

    # Step 1: input existence / preflight gate.
    input_paths = [
        ("field_boundary_exists", paths.boundary_path),
        ("daily_weather_exists", paths.weather_path),
        ("sentinel_manifest_exists", paths.sentinel_manifest_path),
        ("cdl_crop_year_table_exists", paths.cdl_table_path),
    ]
    for check_name, path in input_paths:
        add_check(
            checks,
            check_name,
            path.exists(),
            f"{relative_to_runtime(path, runtime_base)} "
            f"({'present' if path.exists() else 'MISSING'})",
        )
    require_passing(checks)

    boundary = load_field_boundary(paths.boundary_path, field_slug)
    add_check(
        checks,
        "field_boundary_valid",
        True,
        f"Valid boundary geometry for {field_slug} "
        f"({len(boundary)} feature(s), {relative_to_runtime(paths.boundary_path, runtime_base)})",
    )
    location_label = _describe_location(boundary)

    # Step 2: existing CDL table crop confirmation.
    crop = load_crop_selection(paths.cdl_table_path, field_slug, int(year))
    validate_crop_selection(crop, field_slug, int(year), checks)

    # Step 3/4: weather metrics and Sentinel NDVI observations.
    weather_full = load_daily_weather(paths.weather_path, int(year))
    expected_year_days = len(pd.date_range(f"{int(year)}-01-01", f"{int(year)}-12-31", freq="D"))
    add_check(
        checks,
        "weather_full_year_complete",
        len(weather_full) == expected_year_days,
        f"{len(weather_full)} of {expected_year_days} calendar-year dates present in {year}",
    )
    season = compute_seasonal_weather(weather_full, int(year))
    validate_weather_season(season, int(year), checks)
    weather_summary = summarize_weather(season, int(year))

    ndvi_df, ndvi_summary = extract_sentinel_ndvi(
        runtime_base=runtime_base,
        manifest_path=paths.sentinel_manifest_path,
        boundary=boundary,
        field_slug=field_slug,
        year=int(year),
        min_valid_fraction=min_valid_fraction,
    )
    add_check(
        checks,
        "sentinel_all_year_scenes_extracted",
        len(ndvi_df) == int(ndvi_summary["manifest_scene_count"]),
        f"{len(ndvi_df)} scene(s) extracted; manifest scene_count="
        f"{ndvi_summary['manifest_scene_count']}",
    )
    validate_ndvi_observations(
        ndvi_df, ndvi_summary, int(year), min_valid_fraction, checks
    )

    # Step 5: automated event detection and deterministic caption.
    events = detect_events(season, ndvi_df)
    validate_events(events, season, ndvi_df, int(year), checks)
    caption = build_caption(
        field_slug, int(year), crop, weather_summary, ndvi_summary
    )
    validate_caption(
        caption,
        field_slug,
        int(year),
        crop,
        weather_summary,
        ndvi_summary,
        checks,
    )
    require_passing(checks)

    # Provenance hashes (read-only).
    input_records: list[dict[str, Any]] = [
        _input_record("field_boundary", paths.boundary_path, runtime_base),
        _input_record("daily_weather", paths.weather_path, runtime_base),
        _input_record("sentinel_manifest", paths.sentinel_manifest_path, runtime_base),
        _input_record("cdl_crop_year_table", paths.cdl_table_path, runtime_base),
    ]
    if paths.field_json_path.exists():
        input_records.append(
            _input_record("field_metadata", paths.field_json_path, runtime_base)
        )
    for row in ndvi_df.itertuples():
        raw_path = Path(str(row.ndvi_tif))
        tif_path = raw_path if raw_path.is_absolute() else runtime_base / raw_path
        input_records.append(
            _input_record(
                "sentinel_ndvi_tif",
                tif_path,
                runtime_base,
                scene_date=row.date.strftime("%Y-%m-%d"),
                in_growing_season=bool(row.in_growing_season),
            )
        )

    # Step 6: render the four-panel prototype dashboard.
    png_name = f"{field_slug}_{int(year)}_field_season_dashboard.png"
    runtime_png = runtime_out / png_name
    render_info = render_dashboard(
        field_slug=field_slug,
        year=int(year),
        crop=crop,
        weather_season=season,
        weather_summary=weather_summary,
        ndvi_df=ndvi_df,
        ndvi_summary=ndvi_summary,
        events=events,
        caption=caption,
        output_path=runtime_png,
        location_label=location_label,
        dpi=dpi,
    )
    validate_shared_axis(render_info, int(year), checks)
    validate_png_output(runtime_png, checks)

    repo_png: Path | None = None
    if repo_output is not None:
        repo_png = Path(repo_output).expanduser()
        if not repo_png.is_absolute():
            repo_png = (Path.cwd() / repo_png).resolve(strict=False)
        repo_png.parent.mkdir(parents=True, exist_ok=True)
        if repo_png.resolve() != runtime_png.resolve():
            shutil.copyfile(runtime_png, repo_png)
        validate_png_output(repo_png, checks)
        add_check(
            checks,
            "repository_png_matches_runtime_png",
            sha256_file(repo_png) == sha256_file(runtime_png),
            f"Repository PNG matches runtime PNG ({repo_png})",
        )

    # Deterministic sidecar outputs in the runtime dashboard directory.
    weather_export = season.copy()
    weather_export["date"] = weather_export["date"].dt.strftime("%Y-%m-%d")
    weather_columns = [
        "date",
        "T2M",
        "T2M_MAX",
        "T2M_MIN",
        "PRECTOTCORR",
        "tmean_c",
        "tmean_capped_c",
        "gdd_c_day",
        "gdd_cumulative_c_day",
        "heavy_precipitation",
        "hot_day",
        "extreme_heat",
        "frost",
    ]
    for col in (
        "T2M",
        "T2M_MAX",
        "T2M_MIN",
        "PRECTOTCORR",
        "tmean_c",
        "tmean_capped_c",
        "gdd_c_day",
        "gdd_cumulative_c_day",
    ):
        weather_export[col] = weather_export[col].round(6)
    weather_csv = runtime_out / f"{field_slug}_{int(year)}_seasonal_weather.csv"
    _write_csv(weather_csv, weather_export[weather_columns])

    ndvi_export = ndvi_df.copy()
    ndvi_export["date"] = ndvi_export["date"].dt.strftime("%Y-%m-%d")
    for col in (
        "cloud_cover_pct",
        "mean_ndvi",
        "std_ndvi",
        "min_ndvi",
        "max_ndvi",
        "p10_ndvi",
        "p50_ndvi",
        "p90_ndvi",
        "valid_fraction",
        "ndvi_delta",
    ):
        ndvi_export[col] = pd.to_numeric(ndvi_export[col], errors="coerce").round(6)
    ndvi_columns = [
        "date",
        "scene_id",
        "cloud_cover_pct",
        "in_growing_season",
        "mean_ndvi",
        "std_ndvi",
        "min_ndvi",
        "max_ndvi",
        "p10_ndvi",
        "p50_ndvi",
        "p90_ndvi",
        "valid_pixels",
        "field_pixels",
        "valid_fraction",
        "ndvi_delta",
        "change_type",
        "is_peak",
        "ndvi_tif",
    ]
    ndvi_csv = runtime_out / f"{field_slug}_{int(year)}_ndvi_observations.csv"
    _write_csv(ndvi_csv, ndvi_export[ndvi_columns])

    events_csv = runtime_out / f"{field_slug}_{int(year)}_events.csv"
    _write_csv(events_csv, events_to_dataframe(events))

    caption_txt = runtime_out / f"{field_slug}_{int(year)}_caption.txt"
    caption_txt.write_text(caption + "\n", encoding="utf-8")

    event_counts = dict(sorted(Counter(item["event_type"] for item in events).items()))
    validation_report = build_validation_report(checks)
    validation_path = runtime_out / f"{field_slug}_{int(year)}_validation.json"
    _write_json(validation_path, validation_report)
    manifest_path = runtime_out / f"{field_slug}_{int(year)}_manifest.json"

    manifest = {
        "schema_version": "1.0",
        "workflow": "field-season-dashboard",
        "field": {
            "slug": field_slug,
            "display_name": load_field_metadata(paths.field_json_path).get(
                "display_name", field_slug
            ),
            "grower_slug": paths.grower_slug,
            "farm_slug": paths.farm_slug,
            "location_label": location_label,
            "year": int(year),
            "crop": crop,
        },
        "parameters": {
            "growing_season": {
                "start": growing_season_bounds(int(year))[0].isoformat(),
                "end": growing_season_bounds(int(year))[1].isoformat(),
                "label": growing_season_label(),
            },
            "gdd": {
                "formula": "max(0, min((T2M_MAX + T2M_MIN) / 2, 30) - 10)",
                "base_temp_c": GDD_BASE_C,
                "mean_cap_c": GDD_CAP_C,
                "unit": "°C-day",
                "milestones_c_day": list(GDD_MILESTONES_C_DAY),
            },
            "event_thresholds": {
                "heavy_precipitation_mm": HEAVY_PRECIPITATION_MM,
                "hot_day_tmax_c": HOT_DAY_C,
                "extreme_heat_tmax_c": EXTREME_HEAT_C,
                "frost_tmin_c": FROST_C,
                "ndvi_change_threshold": NDVI_CHANGE_THRESHOLD,
                "gdd_milestones_c_day": list(GDD_MILESTONES_C_DAY),
            },
            "min_valid_pixel_fraction": float(min_valid_fraction),
            "ndvi_interpolation": "none (actual observation dates only)",
            "dpi": int(dpi),
        },
        "inputs": input_records,
        "coverage": {
            "sentinel_year_scenes": int(ndvi_summary["total_year_scenes"]),
            "sentinel_in_season_scenes": int(ndvi_summary["in_season_scene_count"]),
            "sentinel_out_of_season_scenes": int(ndvi_summary["out_of_season_scene_count"]),
            "weather_season_days": int(weather_summary["season_days"]),
            "weather_full_year_days": int(len(weather_full)),
            "cdl_crop_rows_for_field": len(crop["field_rows"]),
        },
        "metrics": {
            "crop": crop,
            "weather": weather_summary,
            "ndvi": ndvi_summary,
        },
        "events": events,
        "event_counts": event_counts,
        "caption": caption,
        "outputs": {
            "runtime_png": str(runtime_png.resolve()),
            "repository_png": str(repo_png) if repo_png is not None else None,
            "runtime_sidecars": {
                "manifest": str(manifest_path.resolve()),
                "validation": str(validation_path.resolve()),
                "weather_csv": str(weather_csv.resolve()),
                "ndvi_csv": str(ndvi_csv.resolve()),
                "events_csv": str(events_csv.resolve()),
                "caption_txt": str(caption_txt.resolve()),
            },
        },
        "validation": validation_report,
    }
    _write_json(manifest_path, manifest)

    if not validation_report["passed"]:
        failures = [
            f"{item['name']}: {item['detail']}"
            for item in checks
            if item["severity"] == "error" and not item["passed"]
        ]
        raise DashboardValidationError("; ".join(failures))

    return {
        "field": field_slug,
        "year": int(year),
        "grower_slug": paths.grower_slug,
        "farm_slug": paths.farm_slug,
        "location_label": location_label,
        "crop": crop,
        "weather_summary": weather_summary,
        "ndvi_summary": ndvi_summary,
        "events": events,
        "event_counts": event_counts,
        "caption": caption,
        "validation": validation_report,
        "render_info": render_info,
        "outputs": manifest["outputs"],
    }
