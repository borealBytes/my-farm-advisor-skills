"""Validation checks for the field-season dashboard prototype."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from matplotlib import dates as mdates
from matplotlib import image as mpimg

from .constants import (
    EXTREME_HEAT_C,
    FROST_C,
    GDD_BASE_C,
    GDD_CAP_C,
    GDD_MILESTONES_C_DAY,
    HEAVY_PRECIPITATION_MM,
    HOT_DAY_C,
    NDVI_CHANGE_THRESHOLD,
    growing_season_bounds,
)


class DashboardValidationError(RuntimeError):
    """Raised when one or more prototype validation checks fail."""


def add_check(
    checks: list[dict[str, Any]],
    name: str,
    passed: bool,
    detail: str,
    severity: str = "error",
) -> None:
    checks.append(
        {
            "name": name,
            "passed": bool(passed),
            "severity": severity,
            "detail": detail,
        }
    )


def require_passing(checks: list[dict[str, Any]]) -> None:
    failures = [
        f"{item['name']}: {item['detail']}"
        for item in checks
        if item["severity"] == "error" and not item["passed"]
    ]
    if failures:
        raise DashboardValidationError("; ".join(failures))


def validate_weather_season(
    season: pd.DataFrame, year: int, checks: list[dict[str, Any]]
) -> None:
    start_date, end_date = growing_season_bounds(year)
    expected = pd.date_range(start_date, end_date, freq="D")
    add_check(
        checks,
        "weather_season_complete",
        len(season) == len(expected) and set(season["date"]) == set(expected),
        f"{len(season)} of {len(expected)} growing-season dates present "
        f"({start_date} to {end_date})",
    )
    numeric_cols = ["T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR", "gdd_c_day", "gdd_cumulative_c_day"]
    no_missing = bool(season[numeric_cols].notna().all().all())
    add_check(
        checks,
        "weather_no_missing_values",
        no_missing,
        "No null/non-numeric weather or GDD values in the growing-season slice",
    )
    add_check(
        checks,
        "weather_physical_bounds",
        bool((season["PRECTOTCORR"] >= 0).all() and (season["T2M_MAX"] >= season["T2M_MIN"]).all()),
        "PRECTOTCORR non-negative and T2M_MAX >= T2M_MIN for every day",
    )
    add_check(
        checks,
        "gdd_formula_nonnegative",
        bool((season["gdd_c_day"] >= 0).all()),
        "Daily GDD is non-negative for every growing-season day",
    )
    diffs = season["gdd_cumulative_c_day"].diff().dropna()
    add_check(
        checks,
        "gdd_cumulative_monotonic",
        bool((diffs >= -1e-9).all()),
        "Cumulative GDD is monotonically non-decreasing",
    )
    recomputed = (
        ((season["T2M_MAX"] + season["T2M_MIN"]) / 2.0)
        .clip(upper=GDD_CAP_C)
        .sub(GDD_BASE_C)
        .clip(lower=0.0)
        .cumsum()
    )
    max_diff = float((recomputed - season["gdd_cumulative_c_day"]).abs().max())
    add_check(
        checks,
        "gdd_formula_recompute",
        max_diff <= 1e-9,
        f"Recomputed cumulative GDD matches stored values (max abs diff {max_diff:.2e})",
    )


def validate_ndvi_observations(
    ndvi_df: pd.DataFrame,
    ndvi_summary: dict[str, Any],
    year: int,
    min_valid_fraction: float,
    checks: list[dict[str, Any]],
) -> None:
    start_date, end_date = growing_season_bounds(year)
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    in_season = ndvi_df[ndvi_df["in_growing_season"]].copy()
    add_check(
        checks,
        "sentinel_in_season_scenes_present",
        not in_season.empty,
        f"{len(in_season)} in-season Sentinel scene(s) available",
    )
    add_check(
        checks,
        "sentinel_scene_dates_unique_sorted",
        bool(
            not ndvi_df["date"].duplicated().any()
            and ndvi_df["date"].is_monotonic_increasing
        ),
        f"{len(ndvi_df)} scene date(s) unique and sorted",
    )
    in_bounds = bool(
        ((in_season["date"] >= start) & (in_season["date"] <= end)).all()
    )
    add_check(
        checks,
        "sentinel_dates_within_growing_season",
        in_bounds,
        f"All in-season observations fall within {start_date} to {end_date}",
    )
    min_frac = float(in_season["valid_fraction"].min())
    add_check(
        checks,
        "sentinel_valid_pixel_threshold",
        min_frac >= min_valid_fraction,
        f"Minimum field-masked valid fraction {min_frac:.2%} >= {min_valid_fraction:.0%} threshold",
    )
    add_check(
        checks,
        "sentinel_no_interpolation",
        len(in_season) == len(ndvi_summary["scene_dates"]),
        "Dashboard uses actual in-season observation dates only; no daily interpolation",
    )
    peak_val = float(in_season["mean_ndvi"].max())
    add_check(
        checks,
        "ndvi_peak_matches_maximum",
        abs(peak_val - float(ndvi_summary["peak_mean_ndvi"])) <= 1e-4,
        f"Reported peak {ndvi_summary['peak_mean_ndvi']:.4f} matches observed max {peak_val:.4f}",
    )
    # Recompute consecutive changes for the in-season sequence.
    expected_deltas = in_season["mean_ndvi"].diff().dropna().round(6).tolist()
    actual_deltas = in_season["ndvi_delta"].dropna().round(6).tolist()
    add_check(
        checks,
        "ndvi_changes_recompute",
        expected_deltas == actual_deltas,
        "Consecutive NDVI changes match differences between observed scene means",
    )


def validate_crop_selection(
    crop: dict[str, Any], field_slug: str, year: int, checks: list[dict[str, Any]]
) -> None:
    add_check(
        checks,
        "cdl_dominant_crop_selected",
        bool(crop["crop_name"] and crop["pct"] > 0 and crop["pixel_count"] > 0),
        f"{field_slug} {year}: {crop['crop_name']} ({crop['pct']:.2f}% of {crop['pixel_count']} pixels)",
    )
    add_check(
        checks,
        "cdl_crop_share_majority",
        float(crop["pct"]) >= 50.0,
        f"Dominant crop share {crop['pct']:.2f}% >= 50% majority threshold",
    )


def validate_events(
    events: list[dict[str, Any]],
    season: pd.DataFrame,
    ndvi_df: pd.DataFrame,
    year: int,
    checks: list[dict[str, Any]],
) -> None:
    start_date, end_date = growing_season_bounds(year)
    start_iso, end_iso = start_date.isoformat(), end_date.isoformat()
    bad_dates = [
        item["label"]
        for item in events
        if not (start_iso <= str(item["date"]) <= end_iso)
    ]
    add_check(
        checks,
        "event_dates_within_growing_season",
        not bad_dates,
        f"{len(events)} event(s) checked; {len(bad_dates)} outside growing season",
    )

    weather_by_date = season.set_index(season["date"].dt.strftime("%Y-%m-%d"))
    threshold_errors: list[str] = []
    for item in events:
        etype = item["event_type"]
        date = item["date"]
        if etype == "heavy_precipitation":
            actual = float(weather_by_date.at[date, "PRECTOTCORR"])
            if actual < HEAVY_PRECIPITATION_MM or abs(actual - item["value"]) > 1e-3:
                threshold_errors.append(item["label"])
        elif etype in {"hot_day", "extreme_heat"}:
            actual = float(weather_by_date.at[date, "T2M_MAX"])
            threshold = EXTREME_HEAT_C if etype == "extreme_heat" else HOT_DAY_C
            if actual < threshold or abs(actual - item["value"]) > 1e-3:
                threshold_errors.append(item["label"])
        elif etype == "frost":
            actual = float(weather_by_date.at[date, "T2M_MIN"])
            if actual > FROST_C or abs(actual - item["value"]) > 1e-3:
                threshold_errors.append(item["label"])
        elif etype == "gdd_milestone":
            actual = float(weather_by_date.at[date, "gdd_cumulative_c_day"])
            if actual < float(item["threshold"]) or abs(actual - item["value"]) > 1e-3:
                threshold_errors.append(item["label"])
        elif etype in {"ndvi_increase", "ndvi_decline"}:
            if abs(float(item["value"])) < NDVI_CHANGE_THRESHOLD:
                threshold_errors.append(item["label"])
        elif etype == "ndvi_peak":
            peak = float(ndvi_df.loc[ndvi_df["in_growing_season"], "mean_ndvi"].max())
            if abs(peak - float(item["value"])) > 1e-4:
                threshold_errors.append(item["label"])
    add_check(
        checks,
        "event_thresholds_consistent",
        not threshold_errors,
        "All detected events satisfy their documented thresholds and match source values"
        if not threshold_errors
        else f"Mismatched events: {threshold_errors[:5]}",
    )

    # Milestone event count should equal available milestone crossings.
    expected_milestones = sum(
        1
        for milestone in GDD_MILESTONES_C_DAY
        if (season["gdd_cumulative_c_day"] >= milestone).any()
    )
    actual_milestones = sum(1 for item in events if item["event_type"] == "gdd_milestone")
    add_check(
        checks,
        "gdd_milestone_events_complete",
        expected_milestones == actual_milestones,
        f"{actual_milestones} GDD milestone event(s) for {expected_milestones} crossings",
    )


def validate_caption(
    caption: str,
    field_slug: str,
    year: int,
    crop: dict[str, Any],
    weather_summary: dict[str, Any],
    ndvi_summary: dict[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    expected_tokens = [
        field_slug,
        str(year),
        crop["crop_name"],
        f"{crop['pct']:.1f}%",
        f"{weather_summary['precip_total_mm']:,.1f} mm",
        f"{weather_summary['gdd_total_c_day']:,.1f} °C-day",
        f"{ndvi_summary['in_season_scene_count']} field-masked Sentinel-2",
        "observed peak",
        f"{ndvi_summary['peak_mean_ndvi']:.2f}",
    ]
    missing = [token for token in expected_tokens if token not in caption]
    add_check(
        checks,
        "caption_metrics_match",
        not missing,
        "Caption includes field, year, crop, precipitation, GDD, scene count, and observed NDVI peak"
        if not missing
        else f"Caption missing computed tokens: {missing}",
    )
    decline_count = int(ndvi_summary["ndvi_decline_events"])
    if decline_count == 0:
        decline_phrase = "No observed decline met the ≤−0.05 threshold."
    else:
        decline_phrase = (
            f"{decline_count} observed "
            f"{'decline' if decline_count == 1 else 'declines'} "
            "met the ≤−0.05 threshold."
        )
    add_check(
        checks,
        "caption_decline_status",
        decline_phrase in caption,
        "Caption explicitly reports observed NDVI decline status against the threshold"
        if decline_phrase in caption
        else f"Caption does not explicitly report decline status: expected {decline_phrase!r}",
    )
    causal_terms = ["caused", "because of", "led to", "resulted in", "due to", "yield"]
    found_causal = [term for term in causal_terms if term in caption.lower()]
    add_check(
        checks,
        "caption_no_causal_claims",
        not found_causal,
        "Caption is descriptive and avoids causal/yield claims"
        if not found_causal
        else f"Caption contains unsupported causal terms: {found_causal}",
    )


def validate_shared_axis(
    render_info: dict[str, Any],
    year: int,
    checks: list[dict[str, Any]],
) -> None:
    start_date, end_date = growing_season_bounds(year)
    expected = (
        float(mdates.date2num(pd.Timestamp(start_date).to_pydatetime())),
        float(mdates.date2num(pd.Timestamp(end_date).to_pydatetime())),
    )
    xlims = render_info.get("panel_xlims", [])
    aligned = bool(render_info.get("panels_aligned")) and len(xlims) == 4
    matches = bool(
        aligned
        and all(
            abs(float(lim[0]) - expected[0]) <= 1e-6
            and abs(float(lim[1]) - expected[1]) <= 1e-6
            for lim in xlims
        )
    )
    add_check(
        checks,
        "shared_growing_season_x_axis",
        matches,
        f"All four panels share x-axis {start_date} to {end_date} "
        f"({render_info.get('panel_xlims')})",
    )


def validate_png_output(
    png_path: Path,
    checks: list[dict[str, Any]],
    min_width: int = 1600,
    min_height: int = 2000,
) -> None:
    exists = png_path.exists() and png_path.is_file() and png_path.stat().st_size > 20_000
    add_check(
        checks,
        "dashboard_png_exists",
        exists,
        f"{png_path} ({png_path.stat().st_size if png_path.exists() else 0} bytes)",
    )
    if not exists:
        return
    image = mpimg.imread(png_path)
    height, width = int(image.shape[0]), int(image.shape[1])
    add_check(
        checks,
        "dashboard_png_resolution",
        width >= min_width and height >= min_height,
        f"{width}x{height} pixels (minimum {min_width}x{min_height})",
    )
    finite = bool(np.isfinite(image).all()) if np.issubdtype(image.dtype, np.floating) else True
    add_check(
        checks,
        "dashboard_png_readable",
        finite,
        "PNG decoded successfully with finite pixel values",
    )


def build_validation_report(checks: list[dict[str, Any]]) -> dict[str, Any]:
    failures = [
        item for item in checks if item["severity"] == "error" and not item["passed"]
    ]
    warnings = [
        item for item in checks if item["severity"] == "warning" and not item["passed"]
    ]
    return {
        "passed": not failures,
        "check_count": len(checks),
        "failed_count": len(failures),
        "warning_count": len(warnings),
        "checks": checks,
    }
