"""Evidence-based caption generation from computed seasonal metrics."""

from __future__ import annotations

from typing import Any


def _short_date(iso_date: str | None) -> str:
    if not iso_date:
        return "n/a"
    year, month, day = (int(part) for part in iso_date.split("-"))
    month_names = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]
    return f"{month_names[month - 1]} {day}"


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    return singular if count == 1 else (plural or f"{singular}s")


def build_caption(
    field_slug: str,
    year: int,
    crop: dict[str, Any],
    weather_summary: dict[str, Any],
    ndvi_summary: dict[str, Any],
) -> str:
    """Build a concise, deterministic caption from computed metrics.

    Sentences are kept short for readability. The caption describes only
    values present in the approved inputs and computed metrics. It does not
    infer causes or management recommendations.
    """
    sentences: list[str] = []

    sentences.append(
        f"{field_slug} was classified as {crop['crop_name']} in {year} "
        f"({crop['pct']:.1f}% of field pixels in the existing CDL table)."
    )

    sentences.append(
        "The Apr 1–Sep 30 growing season had "
        f"{weather_summary['precip_total_mm']:,.1f} mm of NASA POWER precipitation."
    )

    heavy_days = int(weather_summary["heavy_precip_days"])
    if heavy_days:
        sentences.append(
            f"There were {heavy_days} {_plural(heavy_days, 'heavy-rain day')} ≥25 mm. "
            f"The maximum was {weather_summary['max_daily_precip_mm']:.1f} mm on "
            f"{_short_date(weather_summary['max_daily_precip_date'])}."
        )
    else:
        sentences.append("No day reached ≥25 mm precipitation.")

    hot_days = int(weather_summary["hot_days_ge_30c"])
    extreme_days = int(weather_summary["extreme_heat_days_ge_35c"])
    sentences.append(
        f"Daily maximum temperature reached ≥30°C on {hot_days} days, "
        f"including {extreme_days} days ≥35°C."
    )
    sentences.append(
        f"The hottest day was {weather_summary['hottest_day_max_c']:.1f}°C on "
        f"{_short_date(weather_summary['hottest_day_date'])}."
    )

    frost_days = int(weather_summary["frost_days_le_0c"])
    if frost_days:
        sentences.append(
            f"There were {frost_days} {_plural(frost_days, 'frost day')}, with a "
            f"minimum of {weather_summary['min_temp_c']:.1f}°C on "
            f"{_short_date(weather_summary['min_temp_date'])} "
            f"({_short_date(weather_summary['frost_first_date'])}–"
            f"{_short_date(weather_summary['frost_last_date'])})."
        )
    else:
        sentences.append("There were no frost days.")

    sentences.append(
        f"Cumulative GDD was {weather_summary['gdd_total_c_day']:,.1f} °C-day "
        "(base 10°C, 30°C mean cap)."
    )

    milestones = weather_summary.get("gdd_milestones", [])
    if milestones:
        milestone_parts = [
            f"{item['threshold_c_day']:,.0f} °C-day on {_short_date(item['date'])}"
            for item in milestones
        ]
        sentences.append(f"GDD milestones were {', '.join(milestone_parts)}.")
    else:
        sentences.append("No GDD milestone was reached.")

    scene_count = int(ndvi_summary["in_season_scene_count"])
    sentences.append(
        f"{scene_count} field-masked Sentinel-2 {_plural(scene_count, 'scene')} "
        f"(minimum {ndvi_summary['min_valid_fraction']:.1%} valid field pixels) "
        f"showed mean NDVI of {ndvi_summary['first_mean_ndvi']:.2f} on "
        f"{_short_date(ndvi_summary['first_date'])}."
    )
    sentences.append(
        f"The observed peak of {ndvi_summary['peak_mean_ndvi']:.2f} occurred on "
        f"{_short_date(ndvi_summary['peak_date'])}."
    )
    sentences.append(
        f"The final observation was {ndvi_summary['last_mean_ndvi']:.2f} on "
        f"{_short_date(ndvi_summary['last_date'])}."
    )

    increase_count = int(ndvi_summary["ndvi_increase_events"])
    decline_count = int(ndvi_summary["ndvi_decline_events"])
    if increase_count:
        sentences.append(
            f"{increase_count} observed {_plural(increase_count, 'increase')} "
            "met the ≥+0.05 threshold."
        )
    else:
        sentences.append("No observed increase met the ≥+0.05 threshold.")
    if decline_count:
        sentences.append(
            f"{decline_count} observed {_plural(decline_count, 'decline')} "
            "met the ≤−0.05 threshold."
        )
    else:
        sentences.append("No observed decline met the ≤−0.05 threshold.")

    return " ".join(sentences)
