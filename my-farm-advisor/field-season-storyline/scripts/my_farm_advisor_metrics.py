"""Pure calculations used by the field-season storyline dashboard."""
from __future__ import annotations

from datetime import date

import numpy as np


def last_spring_frost(dates: list[date], tmin: np.ndarray, threshold_c: float = 0.0, cutoff_month: int = 6) -> date | None:
    candidates = [d for d, value in zip(dates, tmin) if d.month <= cutoff_month and np.isfinite(value) and value <= threshold_c]
    return max(candidates) if candidates else None


def cumulative_gdd_after_frost(dates: list[date], tmax: np.ndarray, tmin: np.ndarray, frost_date: date | None, base_c: float = 10.0) -> np.ndarray:
    gdd = np.maximum(((tmax + tmin) / 2.0) - base_c, 0.0)
    gdd[~(np.isfinite(tmax) & np.isfinite(tmin))] = np.nan
    if frost_date is not None:
        gdd[np.array([d <= frost_date for d in dates])] = 0.0
    return np.nancumsum(gdd)


def max_rolling_window(dates: list[date], values: np.ndarray, window_days: int = 7) -> tuple[float, date | None, date | None]:
    best_total = float("nan")
    best_start = best_end = None
    for end_idx, end_date in enumerate(dates):
        start_date = date.fromordinal(end_date.toordinal() - window_days + 1)
        indexes = [i for i, d in enumerate(dates) if start_date <= d <= end_date]
        if len(indexes) != window_days or any(not np.isfinite(values[i]) for i in indexes):
            continue
        if any((dates[b] - dates[a]).days != 1 for a, b in zip(indexes, indexes[1:])):
            continue
        total = float(np.sum(values[indexes]))
        if not np.isfinite(best_total) or total > best_total:
            best_total, best_start, best_end = total, start_date, end_date
    return best_total, best_start, best_end

