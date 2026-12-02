"""Deterministic derived metrics for the field-comparison EDA module.

The functions here turn the three raw frames into analysis-ready tables.  They
do not plot, and they do not write files.  The weather functions deliberately
collapse duplicate field rows to one row per POWER cell before aggregating, so
field count never masquerades as independent weather replication.
"""

from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd

GROWING_MONTHS = (4, 5, 6, 7, 8, 9)
WARM_MONTHS = (5, 6, 7, 8, 9)
GDD_BASE_C = 10.0
GDD_CAP_C = 30.0


def add_power_cells(weather: pd.DataFrame) -> pd.DataFrame:
    """Attach the NASA POWER grid-cell coordinates used for sampling."""
    frame = weather.copy()
    frame["cell_lat"] = (frame["lat"].astype(float) / 0.5).round() * 0.5
    frame["cell_lon"] = (frame["lon"].astype(float) / 0.625).round() * 0.625
    return frame


def dominant_crop_table(cdl: pd.DataFrame) -> pd.DataFrame:
    """Return the highest-share CDL class for each field-year."""
    index = cdl.groupby(["field_id", "year"])["pct"].idxmax()
    table = cdl.loc[
        index, ["field_id", "year", "crop_code", "crop_name", "pct"]
    ].copy()
    return table.rename(columns={"pct": "dominant_pct"}).sort_values(
        ["field_id", "year"]
    ).reset_index(drop=True)


def rotation_class(sequence: Iterable[str]) -> str:
    """Classify a five-year dominant-crop sequence into a rotation family."""
    crops = list(sequence)
    if not crops:
        return "Other / mixed"
    if all(crop == "Corn" for crop in crops):
        return "Continuous corn"
    if set(crops) <= {"Corn", "Soybeans"} and len(set(crops)) == 2:
        return "Corn–soybean"
    return "Other / mixed"


def sequence_pattern(sequence: Iterable[str]) -> str:
    """Split corn/soybean sequences into strict alternation and mixed cases.

    ``Strict alternation`` means every consecutive year changes crop, e.g.
    C-S-C-S-C.  ``Corn–soybean mix`` means both crops occur but at least one
    consecutive pair repeats, e.g. C-C-S-C-S.
    """
    crops = list(sequence)
    if not crops:
        return "Other / mixed"
    if all(crop == "Corn" for crop in crops):
        return "Continuous corn"
    if set(crops) <= {"Corn", "Soybeans"} and len(set(crops)) == 2:
        strict = all(left != right for left, right in zip(crops, crops[1:]))
        return "Strict alternation" if strict else "Corn–soybean mix"
    return "Other / mixed"


def crop_sequence_table(
    dominant: pd.DataFrame, field_ids: list[str], years: list[int]
) -> pd.DataFrame:
    """Pivot dominant crops to a field-by-year sequence with rotation metadata."""
    wide = dominant.pivot(index="field_id", columns="year", values="crop_name")
    wide = wide.reindex(index=field_ids, columns=years)
    share = dominant.pivot(index="field_id", columns="year", values="dominant_pct")
    share = share.reindex(index=field_ids, columns=years)

    rows: list[dict[str, object]] = []
    for field_id in field_ids:
        sequence = [wide.loc[field_id, year] for year in years]
        sequence = ["Unknown" if pd.isna(crop) else str(crop) for crop in sequence]
        shares = share.loc[field_id].astype(float)
        pattern = sequence_pattern(sequence)
        rows.append(
            {
                "field_id": field_id,
                "rotation_sequence": " -> ".join(sequence),
                "rotation_class": rotation_class(sequence),
                "sequence_pattern": pattern,
                "strict_alternation": pattern == "Strict alternation",
                "crop_diversity": len(set(sequence)),
                "corn_years": sum(crop == "Corn" for crop in sequence),
                "soybean_years": sum(crop == "Soybeans" for crop in sequence),
                "mean_dominant_pct": float(shares.mean()),
                "min_dominant_pct": float(shares.min()),
                **{f"crop_{year}": sequence[index] for index, year in enumerate(years)},
            }
        )
    return pd.DataFrame(rows)


def growing_season_metrics(
    weather: pd.DataFrame,
    *,
    farm: str,
    state: str,
    label: str,
) -> pd.DataFrame:
    """Compute cell-year growing-season metrics from daily weather.

    Duplicate field rows inside a POWER cell are collapsed first.  The result
    therefore has one row per cell-year, not one row per field-year.
    """
    frame = add_power_cells(weather)
    key_columns = ["cell_lat", "cell_lon", "date"]
    frame = frame.drop_duplicates(key_columns).copy()
    frame["year"] = frame["date"].dt.year
    frame["month"] = frame["date"].dt.month

    daily_mean = (frame["T2M_MAX"] + frame["T2M_MIN"]) / 2.0
    frame["gdd_daily"] = (daily_mean.clip(GDD_BASE_C, GDD_CAP_C) - GDD_BASE_C).clip(
        lower=0.0
    )

    growing = frame[frame["month"].isin(GROWING_MONTHS)]
    warm = frame[frame["month"].isin(WARM_MONTHS)]
    group = ["cell_lat", "cell_lon", "year"]

    precip = (
        growing.groupby(group)["PRECTOTCORR"].sum().rename("apr_sep_precip_mm")
    )
    gdd = growing.groupby(group)["gdd_daily"].sum().rename("gdd_base10_cap30")
    temperature = warm.groupby(group)["T2M"].mean().rename("may_sep_t2m_c")
    annual = frame.groupby(group)["PRECTOTCORR"].sum().rename("annual_precip_mm")

    table = pd.concat([precip, gdd, temperature, annual], axis=1).reset_index()
    table["farm"] = farm
    table["state"] = state
    table["label"] = label
    # A POWER cell is a (lat, lon) pair; neither coordinate alone is unique
    # (IA cells share a latitude, NE cells share a longitude).
    table["cell_id"] = (
        table["cell_lat"].map(lambda value: f"{value:.3f}")
        + ","
        + table["cell_lon"].map(lambda value: f"{value:.3f}")
    )
    return table[
        [
            "farm",
            "state",
            "label",
            "cell_id",
            "cell_lat",
            "cell_lon",
            "year",
            "apr_sep_precip_mm",
            "may_sep_t2m_c",
            "gdd_base10_cap30",
            "annual_precip_mm",
        ]
    ].sort_values(["year", "cell_lat", "cell_lon"]).reset_index(drop=True)


def farm_year_climate(cell_year: pd.DataFrame) -> pd.DataFrame:
    """Average cell-year metrics to one row per farm-year (cells weighted equally)."""
    grouped = (
        cell_year.groupby(["farm", "state", "label", "year"], as_index=False)
        .agg(
            apr_sep_precip_mm=("apr_sep_precip_mm", "mean"),
            may_sep_t2m_c=("may_sep_t2m_c", "mean"),
            gdd_base10_cap30=("gdd_base10_cap30", "mean"),
            annual_precip_mm=("annual_precip_mm", "mean"),
            n_cells=("cell_id", "nunique"),
        )
        .sort_values(["year", "farm"])
        .reset_index(drop=True)
    )
    return grouped


def gdd_definition() -> str:
    """Human-readable definition used in figure captions and outputs."""
    return (
        "GDD = sum over 1 Apr-30 Sep of max(((T2M_MAX + T2M_MIN) / 2) "
        f"clipped to [{GDD_BASE_C:.0f}, {GDD_CAP_C:.0f}] C - {GDD_BASE_C:.0f} C, 0)"
    )


def safe_spearman(x: pd.Series, y: pd.Series) -> tuple[float, int]:
    """Spearman correlation for descriptive annotation; never a p-value."""
    frame = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(frame) < 3 or frame["x"].nunique() < 2 or frame["y"].nunique() < 2:
        return float("nan"), len(frame)
    return float(frame["x"].corr(frame["y"], method="spearman")), len(frame)


def convex_hull_points(x: pd.Series, y: pd.Series) -> np.ndarray | None:
    """Return hull vertices for a small point set, or None when degenerate."""
    from shapely.geometry import MultiPoint

    frame = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(frame) < 3:
        return None
    hull = MultiPoint(list(zip(frame["x"], frame["y"]))).convex_hull
    if hull.geom_type != "Polygon":
        return None
    return np.asarray(hull.exterior.coords)
