"""Weather loading, validation, GDD calculation, and seasonal summaries."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from .constants import (
    EXTREME_HEAT_C,
    FROST_C,
    GDD_BASE_C,
    GDD_CAP_C,
    GDD_MILESTONES_C_DAY,
    HEAVY_PRECIPITATION_MM,
    HOT_DAY_C,
    SENTINEL_MISSING_VALUE,
    WEATHER_REQUIRED_COLUMNS,
    growing_season_bounds,
)
from .inputs import InputValidationError


def load_daily_weather(path: Path, year: int) -> pd.DataFrame:
    """Load and validate the full calendar year of daily weather.

    The approved ``daily_weather.csv`` is a multi-year field record. This
    function filters to *year* and requires a complete calendar-year series
    with no missing dates, duplicate dates, nulls, or NASA POWER sentinel
    values (``<= -900``).
    """
    if not path.exists():
        raise InputValidationError(f"Daily weather file not found: {path}")
    df = pd.read_csv(path)
    missing = [c for c in WEATHER_REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise InputValidationError(f"Weather file {path} is missing columns: {missing}")
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.normalize()
    if df["date"].isna().any():
        raise InputValidationError(f"Weather file {path} has invalid dates")
    df = df[df["date"].dt.year == int(year)].copy()
    if df.empty:
        raise InputValidationError(f"Weather file {path} has no rows for {year}")

    duplicates = df[df["date"].duplicated(keep=False)]["date"].dt.strftime("%Y-%m-%d").tolist()
    if duplicates:
        raise InputValidationError(
            f"Weather file {path} has duplicate dates for {year}: {sorted(set(duplicates))[:5]}"
        )

    expected = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    present = set(df["date"])
    missing_dates = [d.strftime("%Y-%m-%d") for d in expected if d not in present]
    if missing_dates:
        raise InputValidationError(
            f"Weather file {path} is missing {len(missing_dates)} date(s) in {year}: "
            f"{missing_dates[:5]}"
        )

    numeric_cols = ["T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
        if df[col].isna().any():
            raise InputValidationError(f"Weather file {path} has null/non-numeric {col} values")
        if (df[col] <= SENTINEL_MISSING_VALUE).any():
            raise InputValidationError(
                f"Weather file {path} has sentinel/missing {col} values <= {SENTINEL_MISSING_VALUE}"
            )
    if (df["PRECTOTCORR"] < 0).any():
        raise InputValidationError(f"Weather file {path} has negative PRECTOTCORR values")
    if (df["T2M_MAX"] < df["T2M_MIN"]).any():
        raise InputValidationError(f"Weather file {path} has T2M_MAX below T2M_MIN")

    return df.sort_values("date").reset_index(drop=True)


def compute_seasonal_weather(weather_full_year: pd.DataFrame, year: int) -> pd.DataFrame:
    """Slice the analytical growing season and compute daily GDD.

    GDD formula::

        GDD_daily = max(0, min((T2M_MAX + T2M_MIN) / 2, 30) - 10)

    Units are °C-day; cumulative GDD is the inclusive running sum from
    April 1 through September 30.
    """
    start_date, end_date = growing_season_bounds(year)
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    season = weather_full_year[
        (weather_full_year["date"] >= start) & (weather_full_year["date"] <= end)
    ].copy()
    expected_days = pd.date_range(start, end, freq="D")
    if len(season) != len(expected_days) or set(season["date"]) != set(expected_days):
        raise InputValidationError(
            f"Growing season {start_date} to {end_date} is incomplete in the weather record"
        )
    season["tmean_c"] = (season["T2M_MAX"] + season["T2M_MIN"]) / 2.0
    season["tmean_capped_c"] = season["tmean_c"].clip(upper=GDD_CAP_C)
    season["gdd_c_day"] = (season["tmean_capped_c"] - GDD_BASE_C).clip(lower=0.0)
    season["gdd_cumulative_c_day"] = season["gdd_c_day"].cumsum()
    season["heavy_precipitation"] = season["PRECTOTCORR"] >= HEAVY_PRECIPITATION_MM
    season["hot_day"] = season["T2M_MAX"] >= HOT_DAY_C
    season["extreme_heat"] = season["T2M_MAX"] >= EXTREME_HEAT_C
    season["frost"] = season["T2M_MIN"] <= FROST_C
    return season.sort_values("date").reset_index(drop=True)


def _iso(ts: Any) -> str | None:
    if pd.isna(ts):
        return None
    return pd.Timestamp(ts).strftime("%Y-%m-%d")


def _round(value: Any, digits: int = 4) -> float:
    return round(float(value), digits)


def summarize_weather(season: pd.DataFrame, year: int) -> dict[str, Any]:
    """Return JSON-serializable seasonal weather metrics."""
    start_date, end_date = growing_season_bounds(year)
    heaviest_idx = season["PRECTOTCORR"].idxmax()
    hottest_idx = season["T2M_MAX"].idxmax()
    coldest_idx = season["T2M_MIN"].idxmin()
    frost_dates = season.loc[season["frost"], "date"].sort_values()
    summary: dict[str, Any] = {
        "season_start": start_date.isoformat(),
        "season_end": end_date.isoformat(),
        "season_days": int(len(season)),
        "precip_total_mm": _round(season["PRECTOTCORR"].sum()),
        "heavy_precip_days": int(season["heavy_precipitation"].sum()),
        "max_daily_precip_mm": _round(season.loc[heaviest_idx, "PRECTOTCORR"]),
        "max_daily_precip_date": _iso(season.loc[heaviest_idx, "date"]),
        "hot_days_ge_30c": int(season["hot_day"].sum()),
        "extreme_heat_days_ge_35c": int(season["extreme_heat"].sum()),
        "hottest_day_max_c": _round(season.loc[hottest_idx, "T2M_MAX"]),
        "hottest_day_date": _iso(season.loc[hottest_idx, "date"]),
        "frost_days_le_0c": int(season["frost"].sum()),
        "min_temp_c": _round(season.loc[coldest_idx, "T2M_MIN"]),
        "min_temp_date": _iso(season.loc[coldest_idx, "date"]),
        "frost_first_date": _iso(frost_dates.iloc[0]) if not frost_dates.empty else None,
        "frost_last_date": _iso(frost_dates.iloc[-1]) if not frost_dates.empty else None,
        "mean_temp_c": _round(season["T2M"].mean()),
        "gdd_total_c_day": _round(season["gdd_c_day"].sum()),
        "gdd_base_c": GDD_BASE_C,
        "gdd_cap_c": GDD_CAP_C,
        "gdd_formula": "max(0, min((T2M_MAX + T2M_MIN) / 2, 30) - 10)",
        "gdd_milestones": [],
    }
    for milestone in GDD_MILESTONES_C_DAY:
        hits = season[season["gdd_cumulative_c_day"] >= milestone]
        if not hits.empty:
            row = hits.iloc[0]
            summary["gdd_milestones"].append(
                {
                    "threshold_c_day": float(milestone),
                    "date": _iso(row["date"]),
                    "cumulative_c_day": _round(row["gdd_cumulative_c_day"]),
                }
            )
    return summary


def validate_gdd_series(season: pd.DataFrame) -> list[str]:
    """Return validation error messages for the computed GDD series."""
    errors: list[str] = []
    if (season["gdd_c_day"] < 0).any():
        errors.append("Daily GDD contains negative values")
    diffs = season["gdd_cumulative_c_day"].diff().dropna()
    if (diffs < -1e-9).any():
        errors.append("Cumulative GDD is not monotonically non-decreasing")
    recomputed = (
        ((season["T2M_MAX"] + season["T2M_MIN"]) / 2.0)
        .clip(upper=GDD_CAP_C)
        .sub(GDD_BASE_C)
        .clip(lower=0.0)
        .cumsum()
    )
    if not (recomputed - season["gdd_cumulative_c_day"]).abs().max() <= 1e-9:
        errors.append("Cumulative GDD does not match the documented formula")
    return errors


def season_date_range(year: int) -> tuple[date, date]:
    return growing_season_bounds(year)
