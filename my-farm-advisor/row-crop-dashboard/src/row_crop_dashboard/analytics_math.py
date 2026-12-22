"""Shared analytical math, missing-value, ranking, and boolean helpers."""

from __future__ import annotations

import math
from typing import Any, Iterable

import numpy as np
import pandas as pd


def as_bool(value: Any) -> bool:
    """Parse a CSV/JSON boolean value without treating missing as true."""
    if value is None:
        return False
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if value is pd.NA or value is pd.NaT:
        return False
    if isinstance(value, (int, float, np.integer, np.floating)):
        if isinstance(value, (float, np.floating)) and math.isnan(float(value)):
            return False
        return bool(value)
    text = str(value).strip().lower()
    return text in {"true", "1", "yes"}


def as_bool_series(series: pd.Series) -> pd.Series:
    """Return a plain boolean Series using the explicit as_bool parser."""
    return series.map(as_bool).astype(bool)


def is_missing(value: Any) -> bool:
    """Return True for None, NaN, NA, NaT, or empty numeric-like missing."""
    if value is None:
        return True
    if value is pd.NA or value is pd.NaT:
        return True
    try:
        result = pd.isna(value)
    except (TypeError, ValueError):
        return False
    if isinstance(result, (bool, np.bool_)):
        return bool(result)
    return False


def finite_float(value: Any) -> float | None:
    """Convert to a finite float or return None."""
    if is_missing(value):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def field_count_average(values: Iterable[Any]) -> float:
    """Unweighted mean across non-missing values; NaN when none are valid."""
    numeric = pd.to_numeric(pd.Series(list(values)), errors="coerce")
    numeric = numeric[np.isfinite(numeric.to_numpy(dtype="float64"))]
    if numeric.empty:
        return float("nan")
    return float(numeric.mean())


def acreage_weighted_average(
    values: Iterable[Any],
    weights: Iterable[Any],
) -> float:
    """Weighted mean over rows with finite values and finite positive weights.

    Rows with missing values or non-positive/missing weights are excluded and
    the remaining weights are renormalized. Returns NaN when no row is valid.
    """
    value_series = pd.to_numeric(pd.Series(list(values)), errors="coerce")
    weight_series = pd.to_numeric(pd.Series(list(weights)), errors="coerce")
    if len(value_series) != len(weight_series):
        raise ValueError("values and weights must have the same length")
    valid = (
        np.isfinite(value_series.to_numpy(dtype="float64"))
        & np.isfinite(weight_series.to_numpy(dtype="float64"))
        & (weight_series.to_numpy(dtype="float64") > 0)
    )
    if not valid.any():
        return float("nan")
    values_array = value_series.to_numpy(dtype="float64")[valid]
    weights_array = weight_series.to_numpy(dtype="float64")[valid]
    return float(np.sum(values_array * weights_array) / np.sum(weights_array))


def valid_pair_count(values: Iterable[Any], weights: Iterable[Any] | None = None) -> int:
    """Count rows with finite values (and positive finite weights if supplied)."""
    value_series = pd.to_numeric(pd.Series(list(values)), errors="coerce")
    valid = np.isfinite(value_series.to_numpy(dtype="float64"))
    if weights is not None:
        weight_series = pd.to_numeric(pd.Series(list(weights)), errors="coerce")
        if len(weight_series) != len(value_series):
            raise ValueError("values and weights must have the same length")
        valid &= np.isfinite(weight_series.to_numpy(dtype="float64")) & (
            weight_series.to_numpy(dtype="float64") > 0
        )
    return int(valid.sum())


def percent_departure(value: Any, baseline: Any) -> float:
    """Percent departure from baseline; NaN when missing or baseline <= 0."""
    value_num = finite_float(value)
    baseline_num = finite_float(baseline)
    if value_num is None or baseline_num is None or baseline_num <= 0:
        return float("nan")
    return float((value_num - baseline_num) / baseline_num * 100.0)


def rank_descending(series: pd.Series) -> pd.Series:
    """Rank values with 1 = highest; missing values stay missing (Int64)."""
    numeric = pd.to_numeric(series, errors="coerce")
    ranks = numeric.rank(method="min", ascending=False)
    return ranks.round().astype("Int64")


def linear_trend(
    x_days: Iterable[Any],
    y_values: Iterable[Any],
) -> tuple[float, float, int]:
    """Ordinary least-squares slope (per 30 days), R², and valid count.

    Returns (NaN, NaN, 0) when fewer than two finite pairs or zero x variance.
    """
    x_series = pd.to_numeric(pd.Series(list(x_days)), errors="coerce")
    y_series = pd.to_numeric(pd.Series(list(y_values)), errors="coerce")
    if len(x_series) != len(y_series):
        raise ValueError("x_days and y_values must have the same length")
    mask = np.isfinite(x_series.to_numpy(dtype="float64")) & np.isfinite(
        y_series.to_numpy(dtype="float64")
    )
    count = int(mask.sum())
    if count < 2:
        return float("nan"), float("nan"), count
    x = x_series.to_numpy(dtype="float64")[mask]
    y = y_series.to_numpy(dtype="float64")[mask]
    x_mean = float(x.mean())
    y_mean = float(y.mean())
    centered_x = x - x_mean
    centered_y = y - y_mean
    denominator = float(np.sum(centered_x * centered_x))
    if denominator <= 0:
        return float("nan"), float("nan"), count
    slope = float(np.sum(centered_x * centered_y) / denominator)
    intercept = y_mean - slope * x_mean
    predictions = intercept + slope * x
    ss_res = float(np.sum((y - predictions) ** 2))
    ss_tot = float(np.sum(centered_y**2))
    r_squared = float(1.0 - ss_res / ss_tot) if ss_tot > 0 else float("nan")
    return slope * 30.0, r_squared, count


def round_series(series: pd.Series, digits: int = 6) -> pd.Series:
    """Round numeric values while keeping missing values missing."""
    numeric = pd.to_numeric(series, errors="coerce")
    return numeric.round(digits)


def join_semicolon(values: Iterable[Any]) -> str:
    """Join non-empty string values deterministically with semicolons."""
    items = [str(value) for value in values if not is_missing(value) and str(value) != ""]
    return ";".join(items)
