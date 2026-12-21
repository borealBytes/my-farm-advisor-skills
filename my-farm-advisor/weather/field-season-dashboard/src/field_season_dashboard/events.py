"""Deterministic event detection for weather metrics and observed NDVI."""

from __future__ import annotations

from typing import Any

import pandas as pd

from .constants import (
    EXTREME_HEAT_C,
    FROST_C,
    GDD_MILESTONES_C_DAY,
    HEAVY_PRECIPITATION_MM,
    HOT_DAY_C,
    NDVI_CHANGE_THRESHOLD,
)


def _iso(value: Any) -> str:
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def _short_date(value: Any) -> str:
    ts = pd.Timestamp(value)
    return f"{ts:%b} {ts.day}"


def detect_events(
    weather_season: pd.DataFrame,
    ndvi_df: pd.DataFrame,
    gdd_milestones: tuple[float, ...] = GDD_MILESTONES_C_DAY,
) -> list[dict[str, Any]]:
    """Detect documented weather and NDVI events for the growing season."""
    events: list[dict[str, Any]] = []

    for row in weather_season.itertuples():
        date_iso = _iso(row.date)
        date_short = _short_date(row.date)
        if row.PRECTOTCORR >= HEAVY_PRECIPITATION_MM:
            events.append(
                {
                    "event_type": "heavy_precipitation",
                    "panel": "precipitation",
                    "date": date_iso,
                    "from_date": "",
                    "value": round(float(row.PRECTOTCORR), 4),
                    "unit": "mm/day",
                    "threshold": HEAVY_PRECIPITATION_MM,
                    "priority": 1,
                    "label": f"{date_short}: {row.PRECTOTCORR:.1f} mm",
                    "details": "Daily precipitation at or above the heavy-rain threshold",
                }
            )
        if row.T2M_MAX >= EXTREME_HEAT_C:
            events.append(
                {
                    "event_type": "extreme_heat",
                    "panel": "temperature",
                    "date": date_iso,
                    "from_date": "",
                    "value": round(float(row.T2M_MAX), 4),
                    "unit": "°C",
                    "threshold": EXTREME_HEAT_C,
                    "priority": 1,
                    "label": f"{date_short}: Tmax {row.T2M_MAX:.1f}°C",
                    "details": "Daily maximum temperature at or above the extreme-heat threshold",
                }
            )
        elif row.T2M_MAX >= HOT_DAY_C:
            events.append(
                {
                    "event_type": "hot_day",
                    "panel": "temperature",
                    "date": date_iso,
                    "from_date": "",
                    "value": round(float(row.T2M_MAX), 4),
                    "unit": "°C",
                    "threshold": HOT_DAY_C,
                    "priority": 3,
                    "label": f"{date_short}: Tmax {row.T2M_MAX:.1f}°C",
                    "details": "Daily maximum temperature at or above the hot-day threshold",
                }
            )
        if row.T2M_MIN <= FROST_C:
            events.append(
                {
                    "event_type": "frost",
                    "panel": "temperature",
                    "date": date_iso,
                    "from_date": "",
                    "value": round(float(row.T2M_MIN), 4),
                    "unit": "°C",
                    "threshold": FROST_C,
                    "priority": 2,
                    "label": f"{date_short}: Tmin {row.T2M_MIN:.1f}°C",
                    "details": "Daily minimum temperature at or below the frost threshold",
                }
            )

    for milestone in gdd_milestones:
        hits = weather_season[weather_season["gdd_cumulative_c_day"] >= milestone]
        if not hits.empty:
            row = hits.iloc[0]
            events.append(
                {
                    "event_type": "gdd_milestone",
                    "panel": "gdd",
                    "date": _iso(row["date"]),
                    "from_date": "",
                    "value": round(float(row["gdd_cumulative_c_day"]), 4),
                    "unit": "°C-day",
                    "threshold": float(milestone),
                    "priority": 1,
                    "label": f"{milestone:,.0f} °C-day: {_short_date(row['date'])}",
                    "details": "First day cumulative GDD reaches the milestone",
                }
            )

    in_season = (
        ndvi_df[ndvi_df["in_growing_season"]]
        .sort_values("date")
        .reset_index(drop=True)
    )
    for idx, row in in_season.iterrows():
        if idx == 0:
            continue
        change_type = str(row["change_type"])
        if change_type not in {"increase", "decline"}:
            continue
        delta = float(row["ndvi_delta"])
        previous_date = in_season.iloc[idx - 1]["date"]
        arrow = "↑" if delta > 0 else "↓"
        events.append(
            {
                "event_type": f"ndvi_{change_type}",
                "panel": "ndvi",
                "date": _iso(row["date"]),
                "from_date": _iso(previous_date),
                "value": round(delta, 4),
                "unit": "NDVI",
                "threshold": NDVI_CHANGE_THRESHOLD,
                "priority": 1 if abs(delta) >= 0.10 else 2,
                "label": (
                    f"{arrow} {delta:+.2f} NDVI "
                    f"({_short_date(previous_date)}→{_short_date(row['date'])})"
                ),
                "details": "Change between consecutive in-season Sentinel observations",
            }
        )
    peak_rows = in_season[in_season["is_peak"]]
    if not peak_rows.empty:
        peak = peak_rows.iloc[0]
        events.append(
            {
                "event_type": "ndvi_peak",
                "panel": "ndvi",
                "date": _iso(peak["date"]),
                "from_date": "",
                "value": round(float(peak["mean_ndvi"]), 4),
                "unit": "NDVI",
                "threshold": None,
                "priority": 1,
                "label": (
                    f"Observed peak NDVI {peak['mean_ndvi']:.2f}: "
                    f"{_short_date(peak['date'])}"
                ),
                "details": "Maximum observed in-season field-masked mean NDVI",
            }
        )

    panel_order = {"ndvi": 0, "precipitation": 1, "temperature": 2, "gdd": 3}
    events.sort(
        key=lambda item: (
            item["date"],
            panel_order.get(item["panel"], 99),
            item["event_type"],
        )
    )
    return events


EVENT_COLUMNS = [
    "event_type",
    "panel",
    "date",
    "from_date",
    "value",
    "unit",
    "threshold",
    "priority",
    "label",
    "details",
]


def events_to_dataframe(events: list[dict[str, Any]]) -> pd.DataFrame:
    if not events:
        return pd.DataFrame(columns=EVENT_COLUMNS)
    return pd.DataFrame(events, columns=EVENT_COLUMNS)
