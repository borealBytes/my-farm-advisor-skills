"""Farm, field, crop composition, annual crop distribution, and rotation analytics."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .analytics_math import as_bool_series, rank_descending, round_series
from .config import natural_sort_key


def _sort_fields(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    result = frame.copy()
    result["_field_order"] = result["field_slug"].astype(str).map(
        {value: idx for idx, value in enumerate(sorted(result["field_slug"].astype(str).unique(), key=natural_sort_key))}
    )
    result = result.sort_values(["_field_order"] + [c for c in columns if c != "field_slug"])
    return result.drop(columns=["_field_order"]).reset_index(drop=True)


def _crop_sequence_details(crops: list[str]) -> dict[str, Any]:
    changes = sum(1 for prev, curr in zip(crops, crops[1:]) if prev != curr)
    same = sum(1 for prev, curr in zip(crops, crops[1:]) if prev == curr)
    longest = 0
    current = 0
    previous: str | None = None
    for crop in crops:
        if crop == previous:
            current += 1
        else:
            current = 1
            previous = crop
        longest = max(longest, current)
    counts: dict[str, int] = {}
    for crop in crops:
        counts[crop] = counts.get(crop, 0) + 1
    if counts:
        most_frequent_crop = sorted(
            counts.items(), key=lambda item: (-item[1], item[0])
        )[0][0]
        most_frequent_crop_years = counts[most_frequent_crop]
    else:
        most_frequent_crop = ""
        most_frequent_crop_years = 0
    return {
        "crop_changes_count": int(changes),
        "same_crop_transitions": int(same),
        "longest_same_crop_run": int(longest),
        "corn_years": int(counts.get("Corn", 0)),
        "soybean_years": int(counts.get("Soybeans", 0)),
        "other_crop_years": int(
            sum(count for crop, count in counts.items() if crop not in {"Corn", "Soybeans"})
        ),
        "most_frequent_crop": most_frequent_crop,
        "most_frequent_crop_years": int(most_frequent_crop_years),
    }


def build_field_overview(
    field_master: pd.DataFrame,
    field_year_master: pd.DataFrame,
) -> pd.DataFrame:
    """Build one static overview row per field with crop-rotation and size stats."""
    master = field_master.copy()
    master["field_slug"] = master["field_slug"].astype(str)
    total_area_ha = float(
        pd.to_numeric(master["geometry_area_ha"], errors="coerce").sum()
    )
    master["size_rank_largest"] = rank_descending(
        pd.to_numeric(master["geometry_area_ha"], errors="coerce")
    )
    master["area_share_of_farm_pct"] = round_series(
        pd.to_numeric(master["geometry_area_ha"], errors="coerce")
        / total_area_ha
        * 100.0,
        4,
    )

    years = sorted(int(year) for year in field_year_master["year"].unique())
    by_field: dict[str, pd.DataFrame] = {
        str(field): group.sort_values("year")
        for field, group in field_year_master.groupby("field_slug", sort=False)
    }
    derived_rows: list[dict[str, Any]] = []
    for row in master.itertuples(index=False):
        field_slug = str(row.field_slug)
        group = by_field.get(field_slug, pd.DataFrame())
        if group.empty:
            raise ValueError(f"Field {field_slug} has no field-year rows")
        crops = [str(value) for value in group["crop_name"].tolist()]
        crop_years = [int(value) for value in group["year"].tolist()]
        details = _crop_sequence_details(crops)
        derived_rows.append(
            {
                "field_slug": field_slug,
                "field_registry_id": str(row.field_registry_id),
                "display_name": str(getattr(row, "display_name", field_slug)),
                "county_name": str(getattr(row, "county_name", "")),
                "state": str(getattr(row, "state", "")),
                "centroid_lon": getattr(row, "centroid_lon", np.nan),
                "centroid_lat": getattr(row, "centroid_lat", np.nan),
                "geometry_area_ha": float(row.geometry_area_ha),
                "geometry_area_acres": float(row.geometry_area_acres),
                "area_share_of_farm_pct": float(
                    master.loc[master["field_slug"] == field_slug, "area_share_of_farm_pct"].iloc[0]
                ),
                "size_rank_largest": int(
                    master.loc[master["field_slug"] == field_slug, "size_rank_largest"].iloc[0]
                ),
                "years_covered": ";".join(str(year) for year in sorted(crop_years)),
                "field_years_observed": int(len(group)),
                "crops_planted": ";".join(sorted(set(crops))),
                "crop_sequence": "->".join(crops),
                "crop_by_year": ";".join(
                    f"{year}:{crop}" for year, crop in zip(crop_years, crops)
                ),
                **details,
                "mean_crop_dominant_pct": round(
                    float(pd.to_numeric(group["crop_dominant_pct"]).mean()), 4
                ),
                "min_crop_dominant_pct": round(
                    float(pd.to_numeric(group["crop_dominant_pct"]).min()), 4
                ),
                "mean_crop_unclassified_pct": round(
                    float(pd.to_numeric(group["crop_unclassified_pct"]).mean()), 4
                ),
                "coverage_gap_field_years": int(
                    as_bool_series(group["has_explicit_gap"]).sum()
                ),
                "missing_sentinel_peak_years": int(
                    pd.to_numeric(group["sentinel_peak_ndvi"], errors="coerce").isna().sum()
                ),
                "missing_landsat_peak_years": int(
                    pd.to_numeric(group["landsat_peak_ndvi"], errors="coerce").isna().sum()
                ),
                "has_boundary": bool(getattr(row, "has_boundary", True)),
                "has_weather": bool(getattr(row, "has_weather", True)),
                "has_ssurgo_horizons": bool(getattr(row, "has_ssurgo_horizons", True)),
                "has_ssurgo_summary": bool(getattr(row, "has_ssurgo_summary", True)),
                "has_ssurgo_map": bool(getattr(row, "has_ssurgo_map", True)),
                "has_soilgrids": bool(getattr(row, "has_soilgrids", True)),
                "has_sentinel": bool(getattr(row, "has_sentinel", True)),
                "has_landsat": bool(getattr(row, "has_landsat", True)),
                "has_ndvi_composite": bool(getattr(row, "has_ndvi_composite", True)),
                "soil_is_static": True,
                "annual_soil_values_included": False,
            }
        )
    return _sort_fields(pd.DataFrame(derived_rows), ["field_slug"])


def build_field_crop_rotation_history(
    field_master: pd.DataFrame,
    field_year_master: pd.DataFrame,
) -> pd.DataFrame:
    """Build one crop-rotation history row per field with crop_<year> columns."""
    years = sorted(int(year) for year in field_year_master["year"].unique())
    area = field_master.set_index(field_master["field_slug"].astype(str))
    records: list[dict[str, Any]] = []
    for field_slug in sorted(area.index.tolist(), key=natural_sort_key):
        group = field_year_master[
            field_year_master["field_slug"].astype(str) == field_slug
        ].sort_values("year")
        if len(group) != len(years):
            raise ValueError(f"Field {field_slug} has incomplete crop years")
        crops = [str(value) for value in group["crop_name"].tolist()]
        details = _crop_sequence_details(crops)
        record: dict[str, Any] = {
            "field_slug": field_slug,
            "field_registry_id": str(area.loc[field_slug, "field_registry_id"]),
            "geometry_area_ha": float(area.loc[field_slug, "geometry_area_ha"]),
            "geometry_area_acres": float(area.loc[field_slug, "geometry_area_acres"]),
        }
        for year, crop in zip(years, crops):
            record[f"crop_{year}"] = crop
        record.update(
            {
                "crop_sequence": "->".join(crops),
                **details,
                "mean_crop_dominant_pct": round(
                    float(pd.to_numeric(group["crop_dominant_pct"]).mean()), 4
                ),
                "min_crop_dominant_pct": round(
                    float(pd.to_numeric(group["crop_dominant_pct"]).min()), 4
                ),
                "mean_crop_unclassified_pct": round(
                    float(pd.to_numeric(group["crop_unclassified_pct"]).mean()), 4
                ),
                "coverage_gap_field_years": int(
                    as_bool_series(group["has_explicit_gap"]).sum()
                ),
            }
        )
        records.append(record)
    frame = pd.DataFrame(records)
    order = sorted(frame["field_slug"].astype(str), key=natural_sort_key)
    frame["_order"] = frame["field_slug"].astype(str).map(
        {value: idx for idx, value in enumerate(order)}
    )
    return frame.sort_values("_order").drop(columns=["_order"]).reset_index(drop=True)


def build_field_year_crop_rotation(
    field_master: pd.DataFrame,
    field_year_master: pd.DataFrame,
) -> pd.DataFrame:
    """Build one crop-rotation row per field-year with explicit previous/next crop."""
    areas = field_master.set_index(field_master["field_slug"].astype(str))[
        ["geometry_area_ha", "geometry_area_acres"]
    ]
    rows: list[dict[str, Any]] = []
    for field_slug in sorted(areas.index.tolist(), key=natural_sort_key):
        group = field_year_master[
            field_year_master["field_slug"].astype(str) == field_slug
        ].sort_values("year")
        years = [int(value) for value in group["year"].tolist()]
        crops = [str(value) for value in group["crop_name"].tolist()]
        for position, (year, crop) in enumerate(zip(years, crops), start=1):
            previous_year = years[position - 2] if position > 1 else np.nan
            previous_crop = crops[position - 2] if position > 1 else ""
            next_year = years[position] if position < len(years) else np.nan
            next_crop = crops[position] if position < len(years) else ""
            if position == 1:
                transition_type = "first_observed_year"
                changed: Any = pd.NA
            else:
                transition_type = f"{previous_crop}->{crop}"
                changed = bool(previous_crop != crop)
            rows.append(
                {
                    "field_slug": field_slug,
                    "year": int(year),
                    "crop_code": int(
                        pd.to_numeric(
                            group.loc[group["year"] == year, "crop_code"].iloc[0]
                        )
                    ),
                    "crop_name": crop,
                    "crop_dominant_pct": float(
                        group.loc[group["year"] == year, "crop_dominant_pct"].iloc[0]
                    ),
                    "crop_unclassified_pct": float(
                        group.loc[group["year"] == year, "crop_unclassified_pct"].iloc[0]
                    ),
                    "geometry_area_ha": float(areas.loc[field_slug, "geometry_area_ha"]),
                    "geometry_area_acres": float(
                        areas.loc[field_slug, "geometry_area_acres"]
                    ),
                    "crop_sequence_position": int(position),
                    "previous_year": previous_year,
                    "previous_crop": previous_crop,
                    "crop_changed_from_previous": changed,
                    "transition_type": transition_type,
                    "next_year": next_year,
                    "next_crop": next_crop,
                }
            )
    frame = pd.DataFrame(rows)
    frame["_field_order"] = frame["field_slug"].astype(str).map(
        {value: idx for idx, value in enumerate(sorted(areas.index, key=natural_sort_key))}
    )
    frame["crop_changed_from_previous"] = frame["crop_changed_from_previous"].astype(
        "boolean"
    )
    frame["previous_year"] = pd.to_numeric(frame["previous_year"], errors="coerce").astype(
        "Int64"
    )
    frame["next_year"] = pd.to_numeric(frame["next_year"], errors="coerce").astype(
        "Int64"
    )
    frame = (
        frame.sort_values(["_field_order", "year"])
        .drop(columns=["_field_order"])
        .reset_index(drop=True)
    )
    return frame


def build_annual_crop_distribution(
    field_master: pd.DataFrame,
    field_year_master: pd.DataFrame,
) -> pd.DataFrame:
    """Build annual crop distribution with field-count and acreage shares."""
    area = field_master.set_index(field_master["field_slug"].astype(str))[
        ["geometry_area_ha", "geometry_area_acres"]
    ]
    merged = field_year_master.copy()
    merged["field_slug"] = merged["field_slug"].astype(str)
    merged["year"] = pd.to_numeric(merged["year"], errors="coerce").astype(int)
    merged["geometry_area_ha"] = merged["field_slug"].map(area["geometry_area_ha"])
    merged["geometry_area_acres"] = merged["field_slug"].map(
        area["geometry_area_acres"]
    )
    years = sorted(merged["year"].unique().tolist())
    crops = sorted(merged["crop_name"].astype(str).unique().tolist())
    rows: list[dict[str, Any]] = []
    for year in years:
        year_frame = merged[merged["year"] == year]
        total_fields = int(len(year_frame))
        total_area_ha = float(year_frame["geometry_area_ha"].sum())
        total_area_acres = float(year_frame["geometry_area_acres"].sum())
        for crop in crops:
            subset = year_frame[year_frame["crop_name"].astype(str) == crop]
            count = int(len(subset))
            area_ha = float(subset["geometry_area_ha"].sum())
            area_acres = float(subset["geometry_area_acres"].sum())
            rows.append(
                {
                    "year": int(year),
                    "crop_name": crop,
                    "field_count": count,
                    "field_count_share_pct": round(
                        count / total_fields * 100.0 if total_fields else float("nan"), 4
                    ),
                    "geometry_area_ha": round(area_ha, 6),
                    "geometry_area_acres": round(area_acres, 6),
                    "area_share_pct": round(
                        area_ha / total_area_ha * 100.0
                        if total_area_ha > 0
                        else float("nan"),
                        4,
                    ),
                    "total_fields_in_year": total_fields,
                    "total_area_ha_in_year": round(total_area_ha, 6),
                    "total_area_acres_in_year": round(total_area_acres, 6),
                    "mean_crop_dominant_pct": (
                        round(float(pd.to_numeric(subset["crop_dominant_pct"]).mean()), 4)
                        if count
                        else float("nan")
                    ),
                    "min_crop_dominant_pct": (
                        round(float(pd.to_numeric(subset["crop_dominant_pct"]).min()), 4)
                        if count
                        else float("nan")
                    ),
                    "mean_crop_unclassified_pct": (
                        round(float(pd.to_numeric(subset["crop_unclassified_pct"]).mean()), 4)
                        if count
                        else float("nan")
                    ),
                }
            )
    return pd.DataFrame(rows).sort_values(["year", "crop_name"]).reset_index(drop=True)


def build_crop_composition_summary(
    field_master: pd.DataFrame,
    field_year_master: pd.DataFrame,
) -> pd.DataFrame:
    """Summarize crop composition across all field-years."""
    area = field_master.set_index(field_master["field_slug"].astype(str))[
        ["geometry_area_ha", "geometry_area_acres"]
    ]
    merged = field_year_master.copy()
    merged["field_slug"] = merged["field_slug"].astype(str)
    merged["geometry_area_ha"] = merged["field_slug"].map(area["geometry_area_ha"])
    merged["geometry_area_acres"] = merged["field_slug"].map(
        area["geometry_area_acres"]
    )
    total_field_years = int(len(merged))
    total_area_ha = float(merged["geometry_area_ha"].sum())
    rows: list[dict[str, Any]] = []
    for crop, group in merged.groupby(merged["crop_name"].astype(str), sort=True):
        count = int(len(group))
        area_ha = float(group["geometry_area_ha"].sum())
        area_acres = float(group["geometry_area_acres"].sum())
        rows.append(
            {
                "crop_name": str(crop),
                "field_year_count": count,
                "field_year_share_pct": round(
                    count / total_field_years * 100.0 if total_field_years else float("nan"),
                    4,
                ),
                "geometry_area_ha_field_years_sum": round(area_ha, 6),
                "geometry_area_acres_field_years_sum": round(area_acres, 6),
                "area_share_pct": round(
                    area_ha / total_area_ha * 100.0 if total_area_ha > 0 else float("nan"),
                    4,
                ),
                "unique_fields": int(group["field_slug"].nunique()),
                "mean_crop_dominant_pct": round(
                    float(pd.to_numeric(group["crop_dominant_pct"]).mean()), 4
                ),
                "min_crop_dominant_pct": round(
                    float(pd.to_numeric(group["crop_dominant_pct"]).min()), 4
                ),
                "max_crop_dominant_pct": round(
                    float(pd.to_numeric(group["crop_dominant_pct"]).max()), 4
                ),
                "mean_crop_unclassified_pct": round(
                    float(pd.to_numeric(group["crop_unclassified_pct"]).mean()), 4
                ),
            }
        )
    frame = pd.DataFrame(rows)
    frame = frame.sort_values(
        ["field_year_count", "crop_name"], ascending=[False, True]
    ).reset_index(drop=True)
    return frame
