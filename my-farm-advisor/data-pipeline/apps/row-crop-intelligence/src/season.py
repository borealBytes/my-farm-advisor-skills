"""Phase 3 season-story and weather analytics.

These helpers are read-only transformations of the existing runtime tables:

* ``iowa_weather_2021_2025.csv`` for field-specific modeled daily weather
* Assignment #3 phase-1 NDVI, daily-weather, year-summary, and crop tables
* NDVI yearly composite summaries for rich fields

No dataset is regenerated or written. All calculations follow the validated
Assignment #3 conventions (April 1-October 31 season, capped base-10 degC GDD,
fixed frost/heat/hot thresholds, and fixed event-detection rules).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
import pandas as pd

SEASON_START_MONTH = 4
SEASON_END_MONTH = 10
SEASON_DAYS = 214
MM_PER_INCH = 25.4

GDD_BASE_C = 10.0
GDD_CAP_C = 30.0
GDD_BASE_F = 50.0
GDD_CAP_F = 86.0

FROST_C = 0.0
FROST_F = 32.0
HEAT_DAY_C = 30.0
HEAT_DAY_F = 86.0
HOT_DAY_C = 35.0
HOT_DAY_F = 95.0

HEAVY_RAIN_IN = 1.0
DRY_DAY_IN = 0.01
DRY_SPELL_MIN_DAYS = 14
NDVI_GAP_WARN_DAYS = 45
NDVI_CHANGE_THRESHOLD = 0.20
GDD_MILESTONE_F = 2000.0

MONTH_LABELS = {
    4: "Apr",
    5: "May",
    6: "Jun",
    7: "Jul",
    8: "Aug",
    9: "Sep",
    10: "Oct",
}

EVENT_COLUMNS = (
    "event_id",
    "year",
    "crop_name",
    "category",
    "label",
    "date_start",
    "date_end",
    "value",
    "unit",
    "caption",
    "short_caption",
    "evidence",
    "priority",
)

WEATHER_EVENT_CATEGORIES = (
    "heavy_rain",
    "heat_extreme",
    "dry_spell",
    "frost_transition",
    "gdd_milestone",
)
NDVI_EVENT_CATEGORIES = ("ndvi_gap", "ndvi_peak", "ndvi_change")

THRESHOLD_DOCUMENTATION = {
    "season": "April 1-October 31 (214 days)",
    "gdd": (
        "Capped base 10 degC / 50 degF and cap 30 degC / 86 degF: "
        "max(0, (min(Tmax, 86 degF) + Tmin) / 2 - 50 degF)"
    ),
    "frost_day": "Daily Tmin <= 32 degF (0 degC)",
    "heat_day": "Daily Tmax >= 86 degF (30 degC)",
    "hot_day": "Daily Tmax >= 95 degF (35 degC)",
    "heavy_rain": "Daily precipitation >= 1.00 in",
    "dry_spell": ">= 14 consecutive days below 0.01 in/day",
    "ndvi_gap": "Consecutive used NDVI observations >= 45 days apart",
    "ndvi_change": "Absolute NDVI change between consecutive observations >= 0.20",
}


@dataclass(frozen=True)
class NdviAvailability:
    field_id: str
    year: int
    status: str  # observations | composite_only | unavailable
    composite_available: bool
    scene_count: int | None
    crop_name: str | None
    observation_count: int
    message: str

    @property
    def has_observations(self) -> bool:
        return self.status == "observations"


@dataclass(frozen=True)
class SeasonStoryContext:
    field_id: str
    year: int
    crop_name: str | None
    availability: NdviAvailability
    daily: pd.DataFrame
    observations: pd.DataFrame
    events: pd.DataFrame
    headline_events: tuple[dict[str, Any], ...]
    year_summary: dict[str, Any]
    gap_warnings: tuple[dict[str, Any], ...]
    max_gap_days: int | None
    max_gap_start: pd.Timestamp | None
    max_gap_end: pd.Timestamp | None
    source_note: str
    ndvi_peak: dict[str, Any] | None
    composite_yearly: pd.DataFrame


@dataclass(frozen=True)
class WeatherContext:
    field_id: str
    year: int
    daily: pd.DataFrame
    selected_metrics: dict[str, Any] | None
    metrics: pd.DataFrame
    monthly_selected: pd.DataFrame
    monthly_climatology: pd.DataFrame
    interpretations: tuple[str, ...]


def _as_bool(value: Any) -> bool:
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    if isinstance(value, (int, float, np.integer, np.floating)):
        return bool(value)
    return str(value).strip().lower() in {"true", "1", "yes", "y"}


def _truthy_series(series: pd.Series) -> pd.Series:
    return series.map(_as_bool).astype(bool)


def _fmt_event_date(value: Any) -> str:
    return pd.Timestamp(value).strftime("%b %d")


def _fmt_short_date(value: Any) -> str:
    if value is None:
        return "—"
    try:
        timestamp = pd.Timestamp(value)
    except (TypeError, ValueError):
        return "—"
    if pd.isna(timestamp):
        return "—"
    return timestamp.strftime("%b %d")


def _numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def prepare_daily_weather(weather: pd.DataFrame) -> pd.DataFrame:
    """Return Apr-Oct daily weather with validated derived columns."""

    required = ("field_id", "date", "T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR")
    missing = sorted(set(required) - set(weather.columns))
    if missing:
        raise ValueError(f"weather is missing columns: {', '.join(missing)}")
    frame = weather.copy()
    frame["field_id"] = frame["field_id"].astype(str)
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.loc[frame["date"].notna()].copy()
    if frame.empty:
        return frame
    frame["year"] = frame["date"].dt.year.astype(int)
    frame["month"] = frame["date"].dt.month.astype(int)
    frame = frame.loc[
        frame["month"].between(SEASON_START_MONTH, SEASON_END_MONTH)
    ].copy()
    if frame.empty:
        return frame

    frame["T2M"] = _numeric(frame["T2M"])
    frame["T2M_MAX"] = _numeric(frame["T2M_MAX"])
    frame["T2M_MIN"] = _numeric(frame["T2M_MIN"])
    frame["PRECTOTCORR"] = _numeric(frame["PRECTOTCORR"])

    frame["temp_mean_f"] = frame["T2M"] * 9.0 / 5.0 + 32.0
    frame["temp_max_f"] = frame["T2M_MAX"] * 9.0 / 5.0 + 32.0
    frame["temp_min_f"] = frame["T2M_MIN"] * 9.0 / 5.0 + 32.0
    frame["precip_in"] = frame["PRECTOTCORR"] / MM_PER_INCH

    tmax_capped = frame["T2M_MAX"].clip(upper=GDD_CAP_C)
    frame["gdd_c_daily"] = ((tmax_capped + frame["T2M_MIN"]) / 2.0 - GDD_BASE_C).clip(
        lower=0.0
    )
    frame["gdd_f_daily"] = frame["gdd_c_daily"] * 9.0 / 5.0
    frame["frost_day"] = frame["T2M_MIN"] <= FROST_C
    frame["heat_day"] = frame["T2M_MAX"] >= HEAT_DAY_C
    frame["hot_day"] = frame["T2M_MAX"] >= HOT_DAY_C

    frame = frame.sort_values(["field_id", "date"]).reset_index(drop=True)
    frame["gdd_f_cumulative"] = frame.groupby(["field_id", "year"], sort=False)[
        "gdd_f_daily"
    ].cumsum()
    frame["precip_in_cumulative"] = frame.groupby(["field_id", "year"], sort=False)[
        "precip_in"
    ].cumsum()
    season_start = pd.to_datetime(
        dict(year=frame["year"], month=SEASON_START_MONTH, day=1)
    )
    frame["season_day"] = (frame["date"] - season_start).dt.days + 1
    return frame.reset_index(drop=True)


def _normalize_a3_daily(a3_daily: pd.DataFrame) -> pd.DataFrame | None:
    if a3_daily is None or a3_daily.empty:
        return None
    required = (
        "date",
        "year",
        "temp_max_f",
        "temp_min_f",
        "precip_in",
        "gdd_f_cumulative",
    )
    if not set(required).issubset(a3_daily.columns):
        return None
    frame = a3_daily.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.loc[frame["date"].notna()].copy()
    if frame.empty:
        return None
    frame["year"] = _numeric(frame["year"]).astype("Int64")
    frame = frame.loc[frame["year"].notna()].copy()
    frame["year"] = frame["year"].astype(int)
    frame["month"] = frame["date"].dt.month.astype(int)
    frame = frame.loc[
        frame["month"].between(SEASON_START_MONTH, SEASON_END_MONTH)
    ].copy()
    if frame.empty:
        return None
    for column in (
        "temp_mean_f",
        "temp_max_f",
        "temp_min_f",
        "precip_in",
        "gdd_f_daily",
        "gdd_f_cumulative",
    ):
        if column in frame.columns:
            frame[column] = _numeric(frame[column])
    if "temp_mean_f" not in frame.columns:
        frame["temp_mean_f"] = (frame["temp_max_f"] + frame["temp_min_f"]) / 2.0
    frame["frost_day"] = frame["temp_min_f"] <= FROST_F
    frame["heat_day"] = frame["temp_max_f"] >= HEAT_DAY_F
    frame["hot_day"] = frame["temp_max_f"] >= HOT_DAY_F
    frame = frame.sort_values("date").reset_index(drop=True)
    if "gdd_f_daily" not in frame.columns:
        frame["gdd_f_daily"] = frame["gdd_f_cumulative"].diff().fillna(
            frame["gdd_f_cumulative"]
        )
    frame["precip_in_cumulative"] = frame["precip_in"].cumsum()
    season_start = pd.to_datetime(
        dict(year=frame["year"], month=SEASON_START_MONTH, day=1)
    )
    frame["season_day"] = (frame["date"] - season_start).dt.days + 1
    return frame.reset_index(drop=True)


def build_field_year_daily(
    weather: pd.DataFrame,
    field_id: str,
    year: int,
) -> pd.DataFrame:
    """Return one field-year's prepared Apr-Oct daily weather."""

    prepared = prepare_daily_weather(weather)
    if prepared.empty:
        return prepared
    return (
        prepared.loc[
            prepared["field_id"].eq(str(field_id))
            & prepared["year"].eq(int(year))
        ]
        .sort_values("date")
        .reset_index(drop=True)
    )


def _longest_dry_spell(
    dates: Sequence[Any],
    precip: Sequence[float],
    dry_day_in: float = DRY_DAY_IN,
) -> tuple[pd.Timestamp, pd.Timestamp, int] | None:
    dry = np.asarray(precip, dtype="float64") < dry_day_in
    best: tuple[pd.Timestamp, pd.Timestamp, int] | None = None
    start: int | None = None
    for index, is_dry in enumerate(dry):
        if is_dry and start is None:
            start = index
        is_last = index == len(dry) - 1
        if start is not None and (not is_dry or is_last):
            end = index if is_dry and is_last else index - 1
            days = end - start + 1
            candidate = (
                pd.Timestamp(dates[start]),
                pd.Timestamp(dates[end]),
                int(days),
            )
            if best is None or candidate[2] > best[2]:
                best = candidate
            start = None
    return best


def _summary_from_daily(daily: pd.DataFrame) -> dict[str, Any]:
    if daily is None or daily.empty:
        return {}
    ordered = daily.sort_values("date").reset_index(drop=True)
    tmax = _numeric(ordered["temp_max_f"])
    tmin = _numeric(ordered["temp_min_f"])
    tmean = _numeric(ordered["temp_mean_f"])
    precip = _numeric(ordered["precip_in"])
    gdd = _numeric(ordered["gdd_f_cumulative"])

    frost = ordered.loc[tmin <= FROST_F]
    spring = frost.loc[frost["date"].dt.month <= 6]
    autumn = frost.loc[frost["date"].dt.month >= 7]
    dry = _longest_dry_spell(ordered["date"], precip)
    wettest_idx = precip.idxmax() if precip.notna().any() else None
    hottest_idx = tmax.idxmax() if tmax.notna().any() else None
    coldest_idx = tmin.idxmin() if tmin.notna().any() else None

    return {
        "weather_days": int(len(ordered)),
        "precip_in_total": float(precip.sum()) if precip.notna().any() else None,
        "gdd_f_season_total": float(gdd.iloc[-1]) if gdd.notna().any() else None,
        "temp_mean_f_season": (
            float(tmean.mean()) if tmean.notna().any() else None
        ),
        "temp_max_f": float(tmax.max()) if tmax.notna().any() else None,
        "temp_min_f": float(tmin.min()) if tmin.notna().any() else None,
        "frost_days": int((tmin <= FROST_F).sum()),
        "heat_days": int((tmax >= HEAT_DAY_F).sum()),
        "hot_days": int((tmax >= HOT_DAY_F).sum()),
        "last_spring_frost": (
            spring["date"].max() if not spring.empty else pd.NaT
        ),
        "first_fall_frost": (
            autumn["date"].min() if not autumn.empty else pd.NaT
        ),
        "wettest_day_precip_in": (
            float(precip.loc[wettest_idx]) if wettest_idx is not None else None
        ),
        "wettest_day_date": (
            ordered.loc[wettest_idx, "date"] if wettest_idx is not None else pd.NaT
        ),
        "hottest_day_temp_f": (
            float(tmax.loc[hottest_idx]) if hottest_idx is not None else None
        ),
        "hottest_day_date": (
            ordered.loc[hottest_idx, "date"] if hottest_idx is not None else pd.NaT
        ),
        "coldest_day_temp_f": (
            float(tmin.loc[coldest_idx]) if coldest_idx is not None else None
        ),
        "coldest_day_date": (
            ordered.loc[coldest_idx, "date"] if coldest_idx is not None else pd.NaT
        ),
        "longest_dry_spell_days": int(dry[2]) if dry is not None else None,
        "longest_dry_spell_start": dry[0] if dry is not None else pd.NaT,
        "longest_dry_spell_end": dry[1] if dry is not None else pd.NaT,
    }


def build_field_year_metrics(weather: pd.DataFrame) -> pd.DataFrame:
    """Compute Apr-Oct seasonal metrics for every available field-year."""

    prepared = prepare_daily_weather(weather)
    columns = [
        "field_id",
        "year",
        "weather_days",
        "precip_in",
        "gdd_f",
        "mean_temp_f",
        "max_temp_f",
        "min_temp_f",
        "frost_days",
        "heat_days",
        "hot_days",
        "wettest_day_precip_in",
        "wettest_day_date",
        "hottest_day_temp_f",
        "hottest_day_date",
        "coldest_day_temp_f",
        "coldest_day_date",
        "longest_dry_spell_days",
        "longest_dry_spell_start",
        "longest_dry_spell_end",
        "last_spring_frost",
        "first_fall_frost",
    ]
    if prepared.empty:
        return pd.DataFrame(columns=columns)

    rows: list[dict[str, Any]] = []
    for (field_id, year), group in prepared.groupby(["field_id", "year"], sort=True):
        summary = _summary_from_daily(group)
        rows.append(
            {
                "field_id": str(field_id),
                "year": int(year),
                "weather_days": summary["weather_days"],
                "precip_in": summary["precip_in_total"],
                "gdd_f": summary["gdd_f_season_total"],
                "mean_temp_f": summary["temp_mean_f_season"],
                "max_temp_f": summary["temp_max_f"],
                "min_temp_f": summary["temp_min_f"],
                "frost_days": summary["frost_days"],
                "heat_days": summary["heat_days"],
                "hot_days": summary["hot_days"],
                "wettest_day_precip_in": summary["wettest_day_precip_in"],
                "wettest_day_date": summary["wettest_day_date"],
                "hottest_day_temp_f": summary["hottest_day_temp_f"],
                "hottest_day_date": summary["hottest_day_date"],
                "coldest_day_temp_f": summary["coldest_day_temp_f"],
                "coldest_day_date": summary["coldest_day_date"],
                "longest_dry_spell_days": summary["longest_dry_spell_days"],
                "longest_dry_spell_start": summary["longest_dry_spell_start"],
                "longest_dry_spell_end": summary["longest_dry_spell_end"],
                "last_spring_frost": summary["last_spring_frost"],
                "first_fall_frost": summary["first_fall_frost"],
            }
        )
    return pd.DataFrame(rows, columns=columns).sort_values(
        ["field_id", "year"]
    ).reset_index(drop=True)


def build_monthly_precipitation(weather: pd.DataFrame) -> pd.DataFrame:
    """Return monthly Apr-Oct precipitation totals by field and year."""

    prepared = prepare_daily_weather(weather)
    if prepared.empty:
        return pd.DataFrame(
            columns=["field_id", "year", "month", "month_label", "precip_in"]
        )
    grouped = (
        prepared.groupby(["field_id", "year", "month"], as_index=False)["precip_in"]
        .sum()
        .sort_values(["field_id", "year", "month"])
    )
    grouped["month_label"] = grouped["month"].map(MONTH_LABELS)
    return grouped.reset_index(drop=True)


def build_ndvi_composite_yearly(
    ndvi_yearly: pd.DataFrame,
    field_id: str,
) -> pd.DataFrame:
    """Return yearly NDVI composite metadata for one field."""

    columns = ["field_id", "year", "crop_name", "scene_count", "composite_tif"]
    if ndvi_yearly is None or ndvi_yearly.empty or "field_id" not in ndvi_yearly.columns:
        return pd.DataFrame(columns=columns)
    frame = ndvi_yearly.loc[ndvi_yearly["field_id"].astype(str).eq(str(field_id))].copy()
    if frame.empty:
        return pd.DataFrame(columns=columns)
    frame["year"] = _numeric(frame["year"])
    frame = frame.loc[frame["year"].notna()].copy()
    frame["year"] = frame["year"].astype(int)
    if "scene_count" in frame.columns:
        frame["scene_count"] = _numeric(frame["scene_count"])
    else:
        frame["scene_count"] = np.nan
    if "crop_name" not in frame.columns:
        frame["crop_name"] = None
    if "composite_tif" not in frame.columns:
        frame["composite_tif"] = None
    return (
        frame[columns]
        .sort_values("year")
        .reset_index(drop=True)
    )


def build_ndvi_availability(
    ndvi_yearly: pd.DataFrame,
    a3_observations: pd.DataFrame,
    field_id: str,
    year: int,
) -> NdviAvailability:
    """Describe what NDVI information exists for a field-year."""

    composite_yearly = build_ndvi_composite_yearly(ndvi_yearly, field_id)
    composite_match = composite_yearly.loc[composite_yearly["year"].eq(int(year))]
    composite_available = not composite_match.empty
    scene_count: int | None = None
    crop_name: str | None = None
    if composite_available:
        row = composite_match.iloc[0]
        scenes = pd.to_numeric(pd.Series([row.get("scene_count")]), errors="coerce").iloc[0]
        if pd.notna(scenes):
            scene_count = int(scenes)
        crop_value = row.get("crop_name")
        if pd.notna(crop_value) and str(crop_value).strip():
            crop_name = str(crop_value)

    observation_count = 0
    if (
        a3_observations is not None
        and not a3_observations.empty
        and {"field_id", "year", "used_in_panel"}.issubset(a3_observations.columns)
    ):
        obs = a3_observations.copy()
        obs["field_id"] = obs["field_id"].astype(str)
        obs["year"] = _numeric(obs["year"])
        used = _truthy_series(obs["used_in_panel"])
        observation_count = int(
            (
                obs["field_id"].eq(str(field_id))
                & obs["year"].eq(int(year))
                & used
            ).sum()
        )

    if observation_count > 0:
        status = "observations"
        message = (
            f"{observation_count} tidy Assignment #3 NDVI observation(s) are "
            f"available for {field_id} in {year}, with acquisition dates and "
            "p05-p95 field ranges."
        )
    elif composite_available:
        status = "composite_only"
        scene_text = (
            f"{scene_count} composite scenes" if scene_count is not None else "composite metadata"
        )
        crop_text = f"; crop label {crop_name}" if crop_name else ""
        message = (
            f"Yearly NDVI composite metadata is available for {field_id} in "
            f"{year} ({scene_text}{crop_text}). Only yearly composite metadata "
            "exists for this field; no tidy acquisition-level or daily NDVI "
            "observations are available, and no observation timeline is plotted."
        )
    else:
        status = "unavailable"
        if not composite_yearly.empty:
            message = (
                f"Yearly NDVI composite exists for {field_id} in other years, "
                f"but not for {year}; no tidy acquisition-level NDVI "
                "observations are available for this field-year, and no farm "
                "average is substituted."
            )
        else:
            message = (
                f"Detailed NDVI is unavailable for {field_id}. No NDVI composite "
                "or tidy acquisition-level observations exist for this field; "
                "no farm average is substituted. Field-specific weather remains "
                "available below."
            )

    return NdviAvailability(
        field_id=str(field_id),
        year=int(year),
        status=status,
        composite_available=composite_available,
        scene_count=scene_count,
        crop_name=crop_name,
        observation_count=observation_count,
        message=message,
    )


def _normalize_observations(
    a3_observations: pd.DataFrame,
    field_id: str,
    year: int,
) -> pd.DataFrame:
    columns = [
        "field_id",
        "scene_date",
        "year",
        "ndvi_mean",
        "ndvi_p05",
        "ndvi_p95",
        "used_in_panel",
    ]
    if a3_observations is None or a3_observations.empty:
        return pd.DataFrame(columns=columns)
    frame = a3_observations.copy()
    if "field_id" not in frame.columns:
        frame["field_id"] = "ia-r3"
    frame["field_id"] = frame["field_id"].fillna("ia-r3").astype(str)
    frame["scene_date"] = pd.to_datetime(frame.get("scene_date"), errors="coerce")
    frame["year"] = _numeric(frame.get("year"))
    frame = frame.loc[
        frame["field_id"].eq(str(field_id))
        & frame["year"].eq(int(year))
        & _truthy_series(frame.get("used_in_panel", False))
    ].copy()
    if frame.empty:
        return pd.DataFrame(columns=columns)
    for column in ("ndvi_mean", "ndvi_p05", "ndvi_p95"):
        if column in frame.columns:
            frame[column] = _numeric(frame[column])
        else:
            frame[column] = np.nan
    frame["month"] = frame["scene_date"].dt.month
    frame = frame.loc[
        frame["scene_date"].notna()
        & frame["month"].between(SEASON_START_MONTH, SEASON_END_MONTH)
    ].copy()
    return (
        frame[columns]
        .sort_values("scene_date")
        .reset_index(drop=True)
    )


def detect_season_events(
    weather_season: pd.DataFrame,
    ndvi_observations: pd.DataFrame,
    crop_history: pd.DataFrame | None = None,
    *,
    heavy_rain_in: float = HEAVY_RAIN_IN,
    dry_day_in: float = DRY_DAY_IN,
    dry_spell_min_days: int = DRY_SPELL_MIN_DAYS,
    hot_day_f: float = HOT_DAY_F,
    frost_f: float = FROST_F,
    ndvi_change_threshold: float = NDVI_CHANGE_THRESHOLD,
    ndvi_gap_warn_days: int = NDVI_GAP_WARN_DAYS,
    gdd_milestone_f: float = GDD_MILESTONE_F,
) -> pd.DataFrame:
    """Detect Assignment #3 events using the same fixed, documented rules."""

    required_weather = {
        "year",
        "date",
        "precip_in",
        "temp_max_f",
        "temp_min_f",
        "gdd_f_cumulative",
    }
    if weather_season is None or weather_season.empty:
        return pd.DataFrame(columns=list(EVENT_COLUMNS))
    missing_weather = required_weather.difference(weather_season.columns)
    if missing_weather:
        return pd.DataFrame(columns=list(EVENT_COLUMNS))
    if ndvi_observations is None:
        ndvi_observations = pd.DataFrame(
            columns=["scene_date", "year", "ndvi_mean", "ndvi_p05", "ndvi_p95", "used_in_panel"]
        )
    if "used_in_panel" not in ndvi_observations.columns:
        return pd.DataFrame(columns=list(EVENT_COLUMNS))

    crops: dict[int, str] = {}
    if crop_history is not None and not crop_history.empty:
        if "year" in crop_history.columns and "crop_name" in crop_history.columns:
            for _, row in crop_history.iterrows():
                year_value = pd.to_numeric(pd.Series([row.get("year")]), errors="coerce").iloc[0]
                if pd.notna(year_value):
                    crops[int(year_value)] = str(row.get("crop_name"))

    weather_all = weather_season.copy()
    weather_all["date"] = pd.to_datetime(weather_all["date"], errors="coerce")
    weather_all["year"] = _numeric(weather_all["year"])
    weather_all = weather_all.loc[
        weather_all["date"].notna() & weather_all["year"].notna()
    ].copy()
    weather_all["year"] = weather_all["year"].astype(int)
    for column in ("precip_in", "temp_max_f", "temp_min_f", "gdd_f_cumulative"):
        weather_all[column] = _numeric(weather_all[column])

    used = ndvi_observations.copy()
    if "field_id" in used.columns:
        used = used.loc[used["field_id"].astype(str).eq("ia-r3")].copy()
    if "scene_date" not in used.columns:
        used["scene_date"] = pd.NaT
    used = used.rename(columns={"scene_date": "date"})
    used["date"] = pd.to_datetime(used["date"], errors="coerce")
    used["year"] = _numeric(used.get("year"))
    used = used.loc[
        used["date"].notna()
        & used["year"].notna()
        & _truthy_series(used.get("used_in_panel", False))
    ].copy()
    used["year"] = used["year"].astype(int)
    used["date"] = used["date"].dt.normalize()
    for column in ("ndvi_mean", "ndvi_p05", "ndvi_p95"):
        if column in used.columns:
            used[column] = _numeric(used[column])

    rows: list[dict[str, Any]] = []
    for year in sorted(weather_all["year"].unique()):
        weather = weather_all.loc[weather_all["year"].eq(int(year))].sort_values("date")
        weather = weather.reset_index(drop=True)
        if weather.empty:
            continue
        crop_name = crops.get(int(year), "Unknown")
        observations = used.loc[used["year"].eq(int(year))].sort_values("date")
        observations = observations.reset_index(drop=True)
        dates = observations["date"].reset_index(drop=True)

        def add(
            category: str,
            label: str,
            date_start: Any,
            date_end: Any,
            value: float,
            unit: str,
            caption: str,
            short_caption: str,
            evidence: str,
            priority: int,
        ) -> None:
            rows.append(
                {
                    "year": int(year),
                    "crop_name": crop_name,
                    "category": category,
                    "label": label,
                    "date_start": pd.Timestamp(date_start).strftime("%Y-%m-%d"),
                    "date_end": pd.Timestamp(date_end).strftime("%Y-%m-%d"),
                    "value": float(value),
                    "unit": unit,
                    "caption": caption,
                    "short_caption": short_caption,
                    "evidence": evidence,
                    "priority": int(priority),
                }
            )

        if len(dates) > 1:
            gaps = dates.diff().dt.days.fillna(0).astype(int)
            for position in range(1, len(dates)):
                days = int(gaps.iloc[position])
                if days < ndvi_gap_warn_days:
                    continue
                previous = dates.iloc[position - 1]
                current = dates.iloc[position]
                early = previous.month <= 5
                if early:
                    label = "Early-season NDVI gap"
                    caption = (
                        "NDVI coverage gap: no clear Sentinel-2 observation for "
                        f"{days} days ({_fmt_event_date(previous)}-{_fmt_event_date(current)})."
                    )
                    priority = 5
                else:
                    label = "NDVI observation gap"
                    caption = (
                        f"NDVI observation gap of {days} days "
                        f"({_fmt_event_date(previous)}-{_fmt_event_date(current)})."
                    )
                    priority = 10
                add(
                    "ndvi_gap",
                    label,
                    previous,
                    current,
                    days,
                    "days",
                    caption,
                    (
                        f"{'Early-season: ' if early else ''}{days}-day NDVI gap: "
                        f"{_fmt_event_date(previous)}-{_fmt_event_date(current)}"
                    ),
                    "season_ndvi_observations.csv [used_in_panel, scene_date]",
                    priority,
                )

        if observations.empty:
            continue

        peak = observations.loc[observations["ndvi_mean"].idxmax()]
        add(
            "ndvi_peak",
            "NDVI peak",
            peak["date"],
            peak["date"],
            float(peak["ndvi_mean"]),
            "NDVI",
            (
                f"NDVI peak {peak['ndvi_mean']:.3f} on {_fmt_event_date(peak['date'])} "
                f"(p05-p95 {peak['ndvi_p05']:.3f}-{peak['ndvi_p95']:.3f})."
            ),
            f"NDVI peak {peak['ndvi_mean']:.3f} on {_fmt_event_date(peak['date'])}",
            "season_ndvi_panel.csv [ndvi_mean, ndvi_p05, ndvi_p95, date]",
            20,
        )

        changes: list[tuple[int, float, pd.Series, pd.Series]] = []
        for position in range(1, len(observations)):
            previous = observations.iloc[position - 1]
            current = observations.iloc[position]
            delta = float(current["ndvi_mean"] - previous["ndvi_mean"])
            if abs(delta) >= ndvi_change_threshold:
                changes.append((position, delta, previous, current))
        changes.sort(key=lambda item: abs(item[1]), reverse=True)
        for rank, (_position, delta, previous, current) in enumerate(changes):
            direction = "rise" if delta > 0 else "decline"
            add(
                "ndvi_change",
                f"NDVI {direction} {abs(delta):.2f}",
                previous["date"],
                current["date"],
                delta,
                "NDVI",
                (
                    f"NDVI {delta:+.2f} between {_fmt_event_date(previous['date'])} "
                    f"({previous['ndvi_mean']:.3f}) and {_fmt_event_date(current['date'])} "
                    f"({current['ndvi_mean']:.3f})."
                ),
                (
                    f"NDVI {delta:+.2f}: {_fmt_event_date(previous['date'])} "
                    f"to {_fmt_event_date(current['date'])}"
                ),
                "season_ndvi_panel.csv [ndvi_mean, date]",
                30 + rank,
            )

        rain_index = weather["precip_in"].idxmax()
        rain_max = float(weather.loc[rain_index, "precip_in"])
        rain_total = float(weather["precip_in"].sum())
        if rain_max >= heavy_rain_in:
            add(
                "heavy_rain",
                "Heaviest rain day",
                weather.loc[rain_index, "date"],
                weather.loc[rain_index, "date"],
                rain_max,
                "inches",
                (
                    f"Heaviest rain {rain_max:.2f} in on "
                    f"{_fmt_event_date(weather.loc[rain_index, 'date'])}; "
                    f"season total {rain_total:.2f} in."
                ),
                (
                    f"{rain_max:.2f} in rain on "
                    f"{_fmt_event_date(weather.loc[rain_index, 'date'])}; "
                    f"season {rain_total:.2f} in"
                ),
                "season_daily_weather.csv [PRECTOTCORR, date]",
                40,
            )

        heat_index = weather["temp_max_f"].idxmax()
        heat_max = float(weather.loc[heat_index, "temp_max_f"])
        hot_days = int((weather["temp_max_f"] >= hot_day_f).sum())
        if heat_max >= hot_day_f:
            add(
                "heat_extreme",
                "Hottest day",
                weather.loc[heat_index, "date"],
                weather.loc[heat_index, "date"],
                heat_max,
                "degF",
                (
                    f"Hottest day {heat_max:.1f} degF on "
                    f"{_fmt_event_date(weather.loc[heat_index, 'date'])}; "
                    f"{hot_days} day(s) at or above {hot_day_f:.0f} degF."
                ),
                (
                    f"{heat_max:.1f} °F on "
                    f"{_fmt_event_date(weather.loc[heat_index, 'date'])}; "
                    f"{hot_days} day(s) ≥ {hot_day_f:.0f} °F"
                ),
                "season_daily_weather.csv [T2M_MAX, date]",
                45,
            )

        dry = _longest_dry_spell(weather["date"], weather["precip_in"], dry_day_in)
        if dry is not None and dry[2] >= dry_spell_min_days:
            add(
                "dry_spell",
                "Longest dry spell",
                dry[0],
                dry[1],
                dry[2],
                "days",
                (
                    f"Longest dry spell {dry[2]} days "
                    f"({_fmt_event_date(dry[0])}-{_fmt_event_date(dry[1])}) "
                    f"with less than {dry_day_in:.2f} in/day."
                ),
                (
                    f"{dry[2]}-day dry spell: "
                    f"{_fmt_event_date(dry[0])}-{_fmt_event_date(dry[1])}"
                ),
                "season_daily_weather.csv [PRECTOTCORR, date]",
                50,
            )

        frost = weather.loc[weather["temp_min_f"] <= frost_f]
        spring = frost.loc[frost["date"].dt.month <= 6]
        autumn = frost.loc[frost["date"].dt.month >= 7]
        last_spring = spring["date"].max() if len(spring) else None
        first_fall = autumn["date"].min() if len(autumn) else None
        parts: list[str] = []
        if last_spring is not None:
            parts.append(f"last spring frost {_fmt_event_date(last_spring)}")
        if first_fall is not None:
            parts.append(f"first fall frost {_fmt_event_date(first_fall)}")
        else:
            parts.append("no fall frost at or below 32 degF through Oct 31")
        if last_spring is not None or first_fall is not None:
            if last_spring is not None and first_fall is not None:
                frost_short = (
                    f"Frosts: {_fmt_event_date(last_spring)} to "
                    f"{_fmt_event_date(first_fall)}"
                )
            elif last_spring is not None:
                frost_short = (
                    f"Last spring frost {_fmt_event_date(last_spring)}; "
                    "no fall frost by Oct 31"
                )
            else:
                frost_short = f"First fall frost {_fmt_event_date(first_fall)}"
            add(
                "frost_transition",
                "Frost window",
                last_spring if last_spring is not None else first_fall,
                first_fall if first_fall is not None else last_spring,
                0.0,
                "degF",
                "Frost window: " + "; ".join(parts) + " (daily Tmin).",
                frost_short,
                "season_daily_weather.csv [T2M_MIN, date]",
                55,
            )

        total_gdd = float(weather["gdd_f_cumulative"].iloc[-1])
        milestone = weather.loc[weather["gdd_f_cumulative"] >= gdd_milestone_f]
        if not milestone.empty:
            reached = milestone.iloc[0]
            add(
                "gdd_milestone",
                f"GDD {gdd_milestone_f:,.0f}",
                reached["date"],
                reached["date"],
                gdd_milestone_f,
                "degF-days",
                (
                    f"Cumulative GDD reached {gdd_milestone_f:,.0f} degF-days on "
                    f"{_fmt_event_date(reached['date'])}; season total {total_gdd:,.0f} degF-days."
                ),
                f"{gdd_milestone_f:,.0f} °F-days by {_fmt_event_date(reached['date'])}",
                "season_daily_weather.csv [gdd_f_cumulative, date]",
                60,
            )

    events = pd.DataFrame(rows, columns=list(EVENT_COLUMNS))
    if events.empty:
        return events
    events = events.sort_values(
        ["year", "priority", "date_start", "category"], kind="stable"
    ).reset_index(drop=True)
    events["event_id"] = (
        events["year"].astype(str)
        + "-"
        + events["category"]
        + "-"
        + (events.groupby(["year", "category"]).cumcount() + 1).astype(str)
    )
    return events


def select_headline_events(
    events: pd.DataFrame,
    year: int,
    max_items: int = 6,
) -> list[dict[str, Any]]:
    """Select a balanced set of headline events for one season."""

    if events is None or events.empty:
        return []
    year_events = events.loc[events["year"].eq(int(year))].sort_values(
        ["priority", "date_start"], kind="stable"
    )
    picks: list[dict[str, Any]] = []

    def first(category: str) -> dict[str, Any] | None:
        matches = year_events.loc[year_events["category"].eq(category)]
        return matches.iloc[0].to_dict() if not matches.empty else None

    for category in ("ndvi_gap", "ndvi_peak", "ndvi_change", "heavy_rain"):
        item = first(category)
        if item is not None:
            picks.append(item)

    extra_weather = 0
    for category in ("heat_extreme", "dry_spell", "frost_transition"):
        item = first(category)
        if item is not None and extra_weather < 2:
            picks.append(item)
            extra_weather += 1

    if len(picks) < max_items:
        item = first("gdd_milestone")
        if item is not None:
            picks.append(item)
    return picks[:max_items]


def _gap_warnings(
    observations: pd.DataFrame,
    year_summary: dict[str, Any],
) -> tuple[list[dict[str, Any]], int | None, pd.Timestamp | None, pd.Timestamp | None]:
    warnings: list[dict[str, Any]] = []
    if observations is not None and len(observations) > 1:
        dates = observations["scene_date"].reset_index(drop=True)
        gaps = dates.diff().dt.days
        for position in range(1, len(dates)):
            days = gaps.iloc[position]
            if pd.isna(days):
                continue
            days_int = int(days)
            if days_int >= NDVI_GAP_WARN_DAYS:
                start = pd.Timestamp(dates.iloc[position - 1])
                end = pd.Timestamp(dates.iloc[position])
                warnings.append(
                    {
                        "days": days_int,
                        "start": start,
                        "end": end,
                        "early_season": start.month <= 5,
                        "caption": (
                            f"{days_int}-day NDVI observation gap between "
                            f"{_fmt_short_date(start)} and {_fmt_short_date(end)}"
                            + (" (early-season)" if start.month <= 5 else "")
                        ),
                    }
                )
    max_gap_days: int | None = None
    max_start: pd.Timestamp | None = None
    max_end: pd.Timestamp | None = None
    summary_gap = year_summary.get("ndvi_max_gap_days")
    if summary_gap is not None:
        try:
            value = pd.to_numeric(pd.Series([summary_gap]), errors="coerce").iloc[0]
            if pd.notna(value):
                max_gap_days = int(value)
        except (TypeError, ValueError):
            pass
    for key, target in (("ndvi_gap_start", "start"), ("ndvi_gap_end", "end")):
        raw = year_summary.get(key)
        if raw is not None and not (isinstance(raw, float) and np.isnan(raw)):
            try:
                parsed = pd.Timestamp(raw)
                if not pd.isna(parsed):
                    if target == "start":
                        max_start = parsed
                    else:
                        max_end = parsed
            except (TypeError, ValueError):
                pass
    if observations is not None and len(observations) > 1 and max_gap_days is None:
        dates = observations["scene_date"].reset_index(drop=True)
        gaps = dates.diff().dt.days
        if gaps.notna().any():
            idx = gaps.idxmax()
            max_gap_days = int(gaps.loc[idx])
            max_start = pd.Timestamp(dates.iloc[idx - 1])
            max_end = pd.Timestamp(dates.iloc[idx])
    return warnings, max_gap_days, max_start, max_end


def _summary_row(
    a3_year_summary: pd.DataFrame,
    field_id: str,
    year: int,
) -> dict[str, Any]:
    if a3_year_summary is None or a3_year_summary.empty:
        return {}
    frame = a3_year_summary.copy()
    if "field_id" not in frame.columns:
        frame["field_id"] = "ia-r3"
    frame["field_id"] = frame["field_id"].fillna("ia-r3").astype(str)
    frame["year"] = _numeric(frame["year"])
    match = frame.loc[
        frame["field_id"].eq(str(field_id)) & frame["year"].eq(int(year))
    ]
    return match.iloc[0].to_dict() if not match.empty else {}


def build_season_story_context(
    weather: pd.DataFrame,
    a3_daily_weather: pd.DataFrame,
    a3_observations: pd.DataFrame,
    a3_year_summary: pd.DataFrame,
    ndvi_yearly: pd.DataFrame,
    crop_history: pd.DataFrame,
    field_id: str,
    year: int,
) -> SeasonStoryContext:
    """Assemble the validated Season Story data for one field-year."""

    field_id = str(field_id)
    year = int(year)
    availability = build_ndvi_availability(
        ndvi_yearly, a3_observations, field_id, year
    )
    composite_yearly = build_ndvi_composite_yearly(ndvi_yearly, field_id)
    observations = _normalize_observations(a3_observations, field_id, year)
    year_summary = _summary_row(a3_year_summary, field_id, year)

    prepared_farm = prepare_daily_weather(weather)
    farm_daily = pd.DataFrame()
    if not prepared_farm.empty:
        farm_daily = (
            prepared_farm.loc[
                prepared_farm["field_id"].eq(field_id)
                & prepared_farm["year"].eq(year)
            ]
            .sort_values("date")
            .reset_index(drop=True)
        )

    daily = pd.DataFrame()
    source_note = (
        "NASA POWER modeled gridded daily weather from the farm weather table; "
        "not on-farm station observations."
    )
    if field_id == "ia-r3":
        a3_year_daily = None
        if a3_daily_weather is not None and not a3_daily_weather.empty:
            frame = a3_daily_weather.copy()
            if "field_id" not in frame.columns:
                frame["field_id"] = "ia-r3"
            frame["field_id"] = frame["field_id"].fillna("ia-r3").astype(str)
            frame["year"] = _numeric(frame.get("year"))
            frame = frame.loc[
                frame["field_id"].eq("ia-r3") & frame["year"].eq(year)
            ].copy()
            a3_year_daily = _normalize_a3_daily(frame)
        if a3_year_daily is not None and not a3_year_daily.empty:
            daily = a3_year_daily
            source_note = (
                "Assignment #3 validated daily weather table "
                "(season_daily_weather.csv), derived from NASA POWER modeled "
                "gridded data; not on-farm station observations."
            )
        else:
            daily = farm_daily
            if not daily.empty:
                source_note = (
                    "Assignment #3 daily weather was unavailable for this "
                    "field-year; showing field-specific NASA POWER modeled "
                    "gridded weather from the farm weather table (not on-farm "
                    "station observations)."
                )

    if daily.empty and not farm_daily.empty:
        daily = farm_daily

    crop_name: str | None = None
    if year_summary:
        raw_crop = year_summary.get("crop_name")
        if raw_crop is not None and pd.notna(raw_crop) and str(raw_crop).strip():
            crop_name = str(raw_crop)
    if crop_name is None and availability.crop_name:
        crop_name = availability.crop_name
    if crop_name is None and crop_history is not None and not crop_history.empty:
        history = crop_history.copy()
        if "year" in history.columns and "crop_name" in history.columns:
            history["year"] = _numeric(history["year"])
            match = history.loc[history["year"].eq(year)]
            if not match.empty and pd.notna(match.iloc[0]["crop_name"]):
                crop_name = str(match.iloc[0]["crop_name"])

    computed_summary = _summary_from_daily(daily)
    if not year_summary and computed_summary:
        year_summary = {
            "year": year,
            "crop_name": crop_name,
            "weather_days": computed_summary.get("weather_days"),
            "precip_in_total": computed_summary.get("precip_in_total"),
            "gdd_f_season_total": computed_summary.get("gdd_f_season_total"),
            "temp_mean_f_season": computed_summary.get("temp_mean_f_season"),
            "temp_max_f": computed_summary.get("temp_max_f"),
            "temp_min_f": computed_summary.get("temp_min_f"),
            "frost_days": computed_summary.get("frost_days"),
            "heat_days": computed_summary.get("heat_days"),
            "hot_days": computed_summary.get("hot_days"),
            "last_spring_frost": computed_summary.get("last_spring_frost"),
            "first_fall_frost": computed_summary.get("first_fall_frost"),
        }

    events = detect_season_events(daily, observations, crop_history)
    if not events.empty:
        events = events.loc[events["year"].eq(year)].reset_index(drop=True)
    headline = tuple(select_headline_events(events, year))

    gaps, max_gap_days, max_start, max_end = _gap_warnings(
        observations, year_summary
    )

    ndvi_peak: dict[str, Any] | None = None
    if not observations.empty and observations["ndvi_mean"].notna().any():
        peak_row = observations.loc[observations["ndvi_mean"].idxmax()]
        ndvi_peak = {
            "date": pd.Timestamp(peak_row["scene_date"]),
            "ndvi_mean": float(peak_row["ndvi_mean"]),
            "ndvi_p05": (
                float(peak_row["ndvi_p05"])
                if pd.notna(peak_row.get("ndvi_p05"))
                else None
            ),
            "ndvi_p95": (
                float(peak_row["ndvi_p95"])
                if pd.notna(peak_row.get("ndvi_p95"))
                else None
            ),
        }
    elif year_summary.get("ndvi_peak_mean") is not None:
        try:
            peak_mean = pd.to_numeric(
                pd.Series([year_summary.get("ndvi_peak_mean")]), errors="coerce"
            ).iloc[0]
            if pd.notna(peak_mean):
                peak_date = year_summary.get("ndvi_peak_date")
                ndvi_peak = {
                    "date": (
                        pd.Timestamp(peak_date)
                        if peak_date is not None and pd.notna(peak_date)
                        else pd.NaT
                    ),
                    "ndvi_mean": float(peak_mean),
                    "ndvi_p05": None,
                    "ndvi_p95": None,
                }
        except (TypeError, ValueError):
            pass

    return SeasonStoryContext(
        field_id=field_id,
        year=year,
        crop_name=crop_name,
        availability=availability,
        daily=daily,
        observations=observations,
        events=events,
        headline_events=headline,
        year_summary=year_summary,
        gap_warnings=tuple(gaps),
        max_gap_days=max_gap_days,
        max_gap_start=max_start,
        max_gap_end=max_end,
        source_note=source_note,
        ndvi_peak=ndvi_peak,
        composite_yearly=composite_yearly,
    )


def build_season_story_interpretation(context: SeasonStoryContext) -> str:
    """Build a concise, non-causal interpretation for the four-panel season."""

    observations = context.observations
    if observations is None or observations.empty:
        return (
            f"No tidy acquisition-level NDVI observations are available for "
            f"{context.field_id} in {context.year}; no NDVI progression is "
            "interpreted."
        )

    ordered = observations.sort_values("scene_date").reset_index(drop=True)
    first = ordered.iloc[0]
    last = ordered.iloc[-1]
    count = int(len(ordered))
    first_date = _fmt_short_date(first["scene_date"])
    last_date = _fmt_short_date(last["scene_date"])
    first_value = float(first["ndvi_mean"])
    last_value = float(last["ndvi_mean"])
    sentences: list[str] = []

    progression = (
        f"In {context.year}, {context.field_id} has {count} discrete "
        f"used_in_panel NDVI observation(s) from {first_date} "
        f"({first_value:.3f}) to {last_date} ({last_value:.3f})"
    )
    if context.ndvi_peak is not None:
        peak_value = context.ndvi_peak.get("ndvi_mean")
        peak_date = context.ndvi_peak.get("date")
        if (
            peak_value is not None
            and pd.notna(peak_value)
            and peak_date is not None
            and pd.notna(peak_date)
        ):
            progression += (
                f", with a peak of {float(peak_value):.3f} on "
                f"{_fmt_short_date(peak_date)}"
            )
    progression += "."
    sentences.append(progression)

    gap_parts: list[str] = []
    if context.gap_warnings:
        largest = max(context.gap_warnings, key=lambda item: item["days"])
        gap_parts.append(
            f"the largest gap between consecutive acquisitions was "
            f"{largest['days']} days "
            f"({_fmt_short_date(largest['start'])}-"
            f"{_fmt_short_date(largest['end'])})"
        )
        if len(context.gap_warnings) > 1:
            gap_parts.append(
                f"and {len(context.gap_warnings)} gaps reached the 45-day "
                "warning threshold"
            )
    elif context.max_gap_days is not None:
        gap_text = (
            f"the largest gap between consecutive acquisitions was "
            f"{int(context.max_gap_days)} days"
        )
        if context.max_gap_start is not None and context.max_gap_end is not None:
            gap_text += (
                f" ({_fmt_short_date(context.max_gap_start)}-"
                f"{_fmt_short_date(context.max_gap_end)})"
            )
        gap_parts.append(gap_text + ", below the 45-day warning threshold")
    if gap_parts:
        sentences.append(
            "Sparse observations limit daily resolution: "
            + " ".join(gap_parts)
            + "; the points describe observed dates only and do not resolve "
            "daily canopy change."
        )
    else:
        sentences.append(
            f"Only {count} discrete acquisition(s) are available; daily canopy "
            "change is not resolved."
        )

    daily = context.daily
    if daily is not None and not daily.empty:
        precip = float(_numeric(daily["precip_in"]).sum()) if "precip_in" in daily else None
        gdd = (
            float(_numeric(daily["gdd_f_cumulative"]).dropna().iloc[-1])
            if "gdd_f_cumulative" in daily
            and _numeric(daily["gdd_f_cumulative"]).notna().any()
            else None
        )
        frost_days = (
            int((_numeric(daily["temp_min_f"]) <= FROST_F).sum())
            if "temp_min_f" in daily
            else None
        )
        heat_days = (
            int((_numeric(daily["temp_max_f"]) >= HEAT_DAY_F).sum())
            if "temp_max_f" in daily
            else None
        )
        hot_days = (
            int((_numeric(daily["temp_max_f"]) >= HOT_DAY_F).sum())
            if "temp_max_f" in daily
            else None
        )
        weather_parts: list[str] = []
        if precip is not None and pd.notna(precip):
            weather_parts.append(f"{precip:.2f} in precipitation")
        if gdd is not None and pd.notna(gdd):
            weather_parts.append(f"{gdd:,.0f} °F-days cumulative GDD")
        if (
            frost_days is not None
            and heat_days is not None
            and hot_days is not None
        ):
            weather_parts.append(
                f"{frost_days} frost day(s) at or below 32 °F, "
                f"{heat_days} heat day(s) at or above 86 °F, and "
                f"{hot_days} hot day(s) at or above 95 °F"
            )
        if weather_parts:
            sentences.append(
                "Modeled NASA POWER weather context for April 1-October 31: "
                + ", ".join(weather_parts)
                + "."
            )

    sentences.append(
        "This is a descriptive comparison of observed NDVI timing and modeled "
        "weather; sparse sampling and co-occurrence do not establish cause "
        "and effect."
    )
    return " ".join(sentences)


def build_weather_interpretations(
    metrics: pd.DataFrame,
    selected: dict[str, Any] | None,
    monthly_selected: pd.DataFrame,
    field_id: str,
    year: int,
) -> tuple[str, ...]:
    """Build short, data-supported, non-causal interpretation bullets."""

    notes: list[str] = []
    if selected is None:
        return (
            f"No 2021-2025 daily weather record is available for {field_id} in "
            f"{year}; field-specific weather values are labeled Not available.",
        )

    field_rows = (
        metrics.loc[metrics["field_id"].astype(str).eq(str(field_id))]
        .sort_values("year")
        if metrics is not None and not metrics.empty
        else pd.DataFrame()
    )
    available_years = sorted(
        int(value) for value in field_rows.get("year", pd.Series(dtype="int")).dropna()
    )
    year_span = (
        f"{available_years[0]}-{available_years[-1]}"
        if available_years
        else "available"
    )

    precip = selected.get("precip_in")
    if precip is not None and pd.notna(precip):
        precip = float(precip)
        if len(field_rows) >= 2:
            values = _numeric(field_rows["precip_in"]).dropna()
            mean_value = float(values.mean())
            min_value = float(values.min())
            max_value = float(values.max())
            diff = precip - mean_value
            if abs(diff) < 0.005:
                comparison = f"equal to the {year_span} field mean of {mean_value:.2f} in"
            else:
                comparison = (
                    f"{abs(diff):.2f} in {'above' if diff > 0 else 'below'} the "
                    f"{year_span} field mean of {mean_value:.2f} in"
                )
            notes.append(
                f"In {year}, April 1-October 31 precipitation for {field_id} "
                f"totaled {precip:.2f} in, {comparison} "
                f"(range {min_value:.2f}-{max_value:.2f} in)."
            )
        else:
            notes.append(
                f"In {year}, April 1-October 31 precipitation for {field_id} "
                f"totaled {precip:.2f} in."
            )
        if monthly_selected is not None and not monthly_selected.empty:
            valid = monthly_selected.loc[monthly_selected["precip_in"].notna()]
            if not valid.empty:
                wettest = valid.loc[valid["precip_in"].idxmax()]
                notes.append(
                    f"Wettest month in {year}: {wettest['month_label']} "
                    f"({float(wettest['precip_in']):.2f} in)."
                )

    gdd = selected.get("gdd_f")
    if gdd is not None and pd.notna(gdd):
        gdd = float(gdd)
        if len(field_rows) >= 2:
            values = _numeric(field_rows["gdd_f"]).dropna()
            mean_value = float(values.mean())
            min_value = float(values.min())
            max_value = float(values.max())
            diff = gdd - mean_value
            if abs(diff) < 0.5:
                comparison = f"close to the {year_span} field mean of {mean_value:,.0f} °F-days"
            else:
                comparison = (
                    f"{abs(diff):,.0f} °F-days {'above' if diff > 0 else 'below'} "
                    f"the {year_span} field mean of {mean_value:,.0f} °F-days"
                )
            notes.append(
                f"Cumulative GDD for {field_id} in {year} was {gdd:,.0f} "
                f"°F-days, {comparison} (range {min_value:,.0f}-{max_value:,.0f} °F-days)."
            )
        else:
            notes.append(
                f"Cumulative GDD for {field_id} in {year} was {gdd:,.0f} °F-days."
            )

    frost_days = selected.get("frost_days")
    heat_days = selected.get("heat_days")
    hot_days = selected.get("hot_days")
    max_temp = selected.get("max_temp_f")
    min_temp = selected.get("min_temp_f")
    hottest_date = _fmt_short_date(selected.get("hottest_day_date"))
    coldest_date = _fmt_short_date(selected.get("coldest_day_date"))
    if frost_days is not None and heat_days is not None and hot_days is not None:
        sentence = (
            f"Fixed-threshold counts in {year}: {int(frost_days)} frost day(s) "
            "with Tmin <= 32 °F, "
            f"{int(heat_days)} heat day(s) with Tmax >= 86 °F, and "
            f"{int(hot_days)} hot day(s) with Tmax >= 95 °F."
        )
        if max_temp is not None and pd.notna(max_temp):
            sentence += f" Hottest day: {float(max_temp):.1f} °F on {hottest_date}."
        if min_temp is not None and pd.notna(min_temp):
            sentence += f" Coldest day: {float(min_temp):.1f} °F on {coldest_date}."
        notes.append(sentence)

    last_spring = selected.get("last_spring_frost")
    first_fall = selected.get("first_fall_frost")
    frost_parts: list[str] = []
    if last_spring is not None and pd.notna(last_spring):
        frost_parts.append(f"last spring frost {_fmt_short_date(last_spring)}")
    if first_fall is not None and pd.notna(first_fall):
        frost_parts.append(f"first fall frost {_fmt_short_date(first_fall)}")
    if last_spring is not None and pd.notna(last_spring) and (
        first_fall is None or pd.isna(first_fall)
    ):
        frost_parts.append("no fall frost at or below 32 °F through Oct 31")
    if frost_parts:
        notes.append("Frost window (daily Tmin): " + "; ".join(frost_parts) + ".")

    notes.append(
        "Descriptive comparison only: NASA POWER is modeled gridded data, not "
        "on-farm station observations, and shared timing does not establish cause and effect."
    )
    return tuple(notes)


def build_weather_context(
    weather: pd.DataFrame,
    field_id: str,
    year: int,
) -> WeatherContext:
    """Assemble Weather-section data for the shared field/year selection."""

    field_id = str(field_id)
    year = int(year)
    prepared = prepare_daily_weather(weather)
    daily = pd.DataFrame()
    if not prepared.empty:
        daily = (
            prepared.loc[
                prepared["field_id"].eq(field_id)
                & prepared["year"].eq(year)
            ]
            .sort_values("date")
            .reset_index(drop=True)
        )

    metrics = build_field_year_metrics(weather)
    selected_metrics: dict[str, Any] | None = None
    if not metrics.empty:
        match = metrics.loc[
            metrics["field_id"].astype(str).eq(field_id)
            & metrics["year"].eq(year)
        ]
        if not match.empty:
            selected_metrics = match.iloc[0].to_dict()

    monthly_all = build_monthly_precipitation(weather)
    monthly_selected = pd.DataFrame(
        columns=["month", "month_label", "precip_in"]
    )
    monthly_climatology = pd.DataFrame(
        columns=["month", "month_label", "mean_in", "min_in", "max_in"]
    )
    if not monthly_all.empty:
        field_monthly = monthly_all.loc[
            monthly_all["field_id"].astype(str).eq(field_id)
        ].copy()
        if not field_monthly.empty:
            selected_rows = field_monthly.loc[
                field_monthly["year"].eq(year)
            ].copy()
            if not selected_rows.empty:
                selected_rows = selected_rows.set_index("month").reindex(
                    list(MONTH_LABELS.keys())
                )
                selected_rows["month_label"] = [
                    MONTH_LABELS[month] for month in MONTH_LABELS
                ]
                selected_rows["precip_in"] = _numeric(
                    selected_rows["precip_in"]
                ).fillna(0.0)
                monthly_selected = (
                    selected_rows[["month_label", "precip_in"]]
                    .rename_axis("month")
                    .reset_index()
                    .loc[:, ["month", "month_label", "precip_in"]]
                    .reset_index(drop=True)
                )
            grouped = (
                field_monthly.groupby("month", as_index=False)["precip_in"]
                .agg(["mean", "min", "max"])
                .reset_index()
            )
            grouped = grouped.rename(
                columns={"mean": "mean_in", "min": "min_in", "max": "max_in"}
            )
            grouped["month_label"] = grouped["month"].map(MONTH_LABELS)
            monthly_climatology = grouped.loc[
                :, ["month", "month_label", "mean_in", "min_in", "max_in"]
            ].sort_values("month").reset_index(drop=True)

    interpretations = build_weather_interpretations(
        metrics,
        selected_metrics,
        monthly_selected,
        field_id,
        year,
    )
    return WeatherContext(
        field_id=field_id,
        year=year,
        daily=daily,
        selected_metrics=selected_metrics,
        metrics=metrics,
        monthly_selected=monthly_selected,
        monthly_climatology=monthly_climatology,
        interpretations=interpretations,
    )
