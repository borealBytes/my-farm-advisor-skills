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


def field_size_table(
    boundary: pd.DataFrame,
    *,
    farm: str,
    state: str,
    label: str,
) -> pd.DataFrame:
    """Return one row per field with within-farm size ranks and shares."""
    frame = boundary[["field_id", "crop", "area_ha_est", "area_acres"]].copy()
    frame["field_id"] = frame["field_id"].astype(str)
    frame = frame.rename(columns={"area_ha_est": "area_ha"})
    frame = frame.sort_values(["area_ha", "field_id"], ascending=[False, True])
    total = float(frame["area_ha"].sum())
    median = float(frame["area_ha"].median())
    frame["within_farm_rank"] = np.arange(1, len(frame) + 1)
    frame["share_of_farm_area_pct"] = frame["area_ha"] / total * 100.0
    frame["cumulative_area_share_pct"] = (
        frame["area_ha"].cumsum() / total * 100.0
    )
    frame["area_ratio_to_farm_median"] = frame["area_ha"] / median
    frame["farm_total_ha"] = total
    frame["farm_median_ha"] = median
    frame["farm_min_ha"] = float(frame["area_ha"].min())
    frame["farm_max_ha"] = float(frame["area_ha"].max())
    frame["farm"] = farm
    frame["state"] = state
    frame["label"] = label
    return frame[
        [
            "field_id",
            "farm",
            "state",
            "label",
            "crop",
            "area_ha",
            "area_acres",
            "within_farm_rank",
            "share_of_farm_area_pct",
            "cumulative_area_share_pct",
            "area_ratio_to_farm_median",
            "farm_total_ha",
            "farm_median_ha",
            "farm_min_ha",
            "farm_max_ha",
        ]
    ].reset_index(drop=True)


def rotation_transition_table(
    dominant: pd.DataFrame,
    field_ids: list[str],
    years: list[int],
    *,
    farm: str,
    state: str,
    label: str,
) -> pd.DataFrame:
    """Return every consecutive-year dominant-crop transition for every field."""
    wide = dominant.pivot(index="field_id", columns="year", values="crop_name")
    wide = wide.reindex(index=field_ids, columns=years)
    rows: list[dict[str, object]] = []
    for field_id in field_ids:
        for from_year, to_year in zip(years, years[1:]):
            from_crop = wide.loc[field_id, from_year]
            to_crop = wide.loc[field_id, to_year]
            from_crop = "Unknown" if pd.isna(from_crop) else str(from_crop)
            to_crop = "Unknown" if pd.isna(to_crop) else str(to_crop)
            from_group = (
                "Corn"
                if from_crop == "Corn"
                else "Soybeans"
                if from_crop == "Soybeans"
                else "Other"
            )
            to_group = (
                "Corn"
                if to_crop == "Corn"
                else "Soybeans"
                if to_crop == "Soybeans"
                else "Other"
            )
            rows.append(
                {
                    "field_id": field_id,
                    "farm": farm,
                    "state": state,
                    "label": label,
                    "from_year": int(from_year),
                    "to_year": int(to_year),
                    "from_crop": from_crop,
                    "to_crop": to_crop,
                    "from_group": from_group,
                    "to_group": to_group,
                    "same_crop": from_crop == to_crop,
                    "same_group": from_group == to_group,
                    "matrix_eligible": from_group != "Other" and to_group != "Other",
                }
            )
    frame = pd.DataFrame(rows)
    return frame.sort_values(["field_id", "from_year"]).reset_index(drop=True)


def rotation_transition_summary(transitions: pd.DataFrame) -> pd.DataFrame:
    """Summarise corn/soybean persistence by farm and starting crop."""
    eligible = transitions[transitions["matrix_eligible"]].copy()
    grouped = (
        eligible.groupby(
            ["farm", "state", "label", "from_group"], as_index=False
        )
        .agg(
            transitions=("same_crop", "size"),
            same_crop_transitions=("same_crop", "sum"),
        )
        .rename(columns={"from_group": "from_crop"})
    )
    grouped["same_crop_transitions"] = grouped["same_crop_transitions"].astype(int)
    grouped["persistence_pct"] = (
        grouped["same_crop_transitions"] / grouped["transitions"] * 100.0
    )
    return grouped.sort_values(["state", "from_crop"]).reset_index(drop=True)


def monthly_cell_year_metrics(
    weather: pd.DataFrame,
    *,
    farm: str,
    state: str,
    label: str,
) -> pd.DataFrame:
    """Aggregate daily weather to one row per POWER cell-year-month."""
    frame = add_power_cells(weather)
    frame = frame.drop_duplicates(["cell_lat", "cell_lon", "date"]).copy()
    frame["year"] = frame["date"].dt.year
    frame["month"] = frame["date"].dt.month
    table = (
        frame.groupby(["cell_lat", "cell_lon", "year", "month"], as_index=False)
        .agg(
            mean_t2m_c=("T2M", "mean"),
            precip_mm=("PRECTOTCORR", "sum"),
        )
        .sort_values(["year", "month", "cell_lat", "cell_lon"])
        .reset_index(drop=True)
    )
    table["farm"] = farm
    table["state"] = state
    table["label"] = label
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
            "month",
            "mean_t2m_c",
            "precip_mm",
        ]
    ]


def monthly_climatology(cell_month: pd.DataFrame) -> pd.DataFrame:
    """Average monthly cell-year metrics to farm-month envelopes."""
    grouped = (
        cell_month.groupby(["farm", "state", "label", "month"], as_index=False)
        .agg(
            mean_t2m_c=("mean_t2m_c", "mean"),
            min_t2m_c=("mean_t2m_c", "min"),
            max_t2m_c=("mean_t2m_c", "max"),
            mean_precip_mm=("precip_mm", "mean"),
            min_precip_mm=("precip_mm", "min"),
            max_precip_mm=("precip_mm", "max"),
            n_cells=("cell_id", "nunique"),
            n_years=("year", "nunique"),
            n_cell_years=("cell_id", "size"),
        )
        .sort_values(["farm", "month"])
        .reset_index(drop=True)
    )
    return grouped


def eligible_quintile_table(
    selection: dict,
    *,
    farm: str,
    state: str,
    label: str,
) -> pd.DataFrame:
    """Return the eligible CSB pool counts and area ranges by crop and quintile."""
    diagnostics = selection.get("selection", {}).get("diagnostics", {})
    counts = diagnostics.get("eligible_counts", {})
    quintiles = diagnostics.get("quintiles", {})
    rows: list[dict[str, object]] = []
    for crop in ("Corn", "Soybeans"):
        crop_rows = quintiles.get(crop, [])
        total = int(counts.get(crop, 0))
        if len(crop_rows) != 5:
            raise ValueError(f"{farm} {crop}: expected 5 eligible quintiles")
        if sum(int(row["count"]) for row in crop_rows) != total:
            raise ValueError(f"{farm} {crop}: eligible counts do not sum to total")
        for row in crop_rows:
            rows.append(
                {
                    "farm": farm,
                    "state": state,
                    "label": label,
                    "crop": crop,
                    "quintile": int(row["quintile"]),
                    "eligible_count": int(row["count"]),
                    "eligible_share_pct": int(row["count"]) / total * 100.0,
                    "eligible_total": total,
                    "min_area_ha": float(row["min_area_ha"]),
                    "max_area_ha": float(row["max_area_ha"]),
                }
            )
    return pd.DataFrame(rows).sort_values(["crop", "quintile"]).reset_index(drop=True)


def selected_field_table(
    boundary: pd.DataFrame,
    selection: dict,
    *,
    farm: str,
    state: str,
    label: str,
) -> pd.DataFrame:
    """Describe whether each sampled field came from the eligible pool."""
    new_fields = {
        str(row["field_id"]): row for row in selection.get("new_fields", [])
    }
    frame = boundary[["field_id", "crop", "area_ha_est"]].copy()
    frame["field_id"] = frame["field_id"].astype(str)
    frame["selection_origin"] = frame["field_id"].map(
        lambda value: "new" if value in new_fields else "existing"
    )
    frame["assigned_quintile"] = frame["field_id"].map(
        lambda value: int(new_fields[value]["quintile"])
        if value in new_fields
        else np.nan
    )
    frame["farm"] = farm
    frame["state"] = state
    frame["label"] = label
    frame = frame.rename(columns={"area_ha_est": "area_ha"})
    return frame.sort_values(["crop", "selection_origin", "area_ha"]).reset_index(
        drop=True
    )


def crop_composition_table(
    cdl: pd.DataFrame,
    boundary: pd.DataFrame,
    *,
    farm: str,
    state: str,
    label: str,
) -> pd.DataFrame:
    """Convert CDL pixel shares to field-area shares for each farm-year class."""
    frame = cdl.merge(
        boundary[["field_id", "area_ha_est"]], on="field_id", how="left"
    )
    if frame["area_ha_est"].isna().any():
        raise ValueError(f"{farm}: CDL contains field IDs absent from boundary")
    frame["class_area_ha"] = (
        frame["area_ha_est"].astype(float) * frame["pct"].astype(float) / 100.0
    )
    code_lookup = (
        frame.drop_duplicates("crop_name")
        .set_index("crop_name")["crop_code"]
        .to_dict()
    )
    years = sorted(int(year) for year in frame["year"].unique())
    total_field_area = float(boundary["area_ha_est"].sum())
    classes = sorted(frame["crop_name"].astype(str).unique())
    rows: list[dict[str, object]] = []
    for year in years:
        year_frame = frame[frame["year"] == year]
        grouped = year_frame.groupby("crop_name", as_index=False)[
            "class_area_ha"
        ].sum()
        area_by_class = dict(
            zip(grouped["crop_name"].astype(str), grouped["class_area_ha"])
        )
        mapped_area = float(grouped["class_area_ha"].sum())
        for crop in classes:
            area = float(area_by_class.get(crop, 0.0))
            rows.append(
                {
                    "farm": farm,
                    "state": state,
                    "label": label,
                    "year": year,
                    "crop_name": crop,
                    "crop_code": int(code_lookup.get(crop, -1)),
                    "area_ha": area,
                    "share_of_field_area_pct": area / total_field_area * 100.0,
                    "share_of_mapped_area_pct": (
                        area / mapped_area * 100.0 if mapped_area > 0 else 0.0
                    ),
                    "is_minor_crop": crop not in {"Corn", "Soybeans"},
                    "is_unmapped": False,
                    "total_field_area_ha": total_field_area,
                    "mapped_area_ha": mapped_area,
                }
            )
        unmapped = max(total_field_area - mapped_area, 0.0)
        rows.append(
            {
                "farm": farm,
                "state": state,
                "label": label,
                "year": year,
                "crop_name": "Unmapped / No Data",
                "crop_code": -1,
                "area_ha": unmapped,
                "share_of_field_area_pct": unmapped / total_field_area * 100.0,
                "share_of_mapped_area_pct": 0.0,
                "is_minor_crop": False,
                "is_unmapped": True,
                "total_field_area_ha": total_field_area,
                "mapped_area_ha": mapped_area,
            }
        )
    return pd.DataFrame(rows).sort_values(["year", "is_unmapped", "crop_name"]).reset_index(
        drop=True
    )


def crop_composition_summary(composition: pd.DataFrame) -> pd.DataFrame:
    """Return corn, soybean, minor-crop and unmapped shares by farm-year."""
    rows: list[dict[str, object]] = []
    for keys, sub in composition.groupby(
        ["farm", "state", "label", "year"], sort=True
    ):
        farm, state, label, year = keys
        corn = float(
            sub.loc[sub["crop_name"] == "Corn", "share_of_field_area_pct"].sum()
        )
        soy = float(
            sub.loc[sub["crop_name"] == "Soybeans", "share_of_field_area_pct"].sum()
        )
        minor = float(
            sub.loc[
                sub["is_minor_crop"] & ~sub["is_unmapped"],
                "share_of_field_area_pct",
            ].sum()
        )
        unmapped = float(
            sub.loc[sub["is_unmapped"], "share_of_field_area_pct"].sum()
        )
        rows.append(
            {
                "farm": farm,
                "state": state,
                "label": label,
                "year": int(year),
                "corn_share_pct": corn,
                "soybean_share_pct": soy,
                "minor_crop_share_pct": minor,
                "unmapped_share_pct": unmapped,
            }
        )
    return pd.DataFrame(rows).sort_values(["year", "farm"]).reset_index(drop=True)


def growing_season_cell_summary(cell_year: pd.DataFrame) -> pd.DataFrame:
    """Summarise each POWER cell's five growing seasons."""
    grouped = (
        cell_year.groupby(
            ["farm", "state", "label", "cell_id", "cell_lat", "cell_lon"],
            as_index=False,
        )
        .agg(
            n_years=("year", "nunique"),
            mean_apr_sep_precip_mm=("apr_sep_precip_mm", "mean"),
            min_apr_sep_precip_mm=("apr_sep_precip_mm", "min"),
            max_apr_sep_precip_mm=("apr_sep_precip_mm", "max"),
            mean_gdd_base10_cap30=("gdd_base10_cap30", "mean"),
            min_gdd_base10_cap30=("gdd_base10_cap30", "min"),
            max_gdd_base10_cap30=("gdd_base10_cap30", "max"),
        )
        .sort_values(["farm", "cell_id"])
        .reset_index(drop=True)
    )
    return grouped


def boundary_geometry_table(
    boundary,
    *,
    farm_key: str,
    farm_name: str,
    grower: str,
    state: str,
    label: str,
    utm_epsg: int,
) -> pd.DataFrame:
    """Return projected field-shape metrics for one farm.

    Area and perimeter are computed from each field polygon after projecting to
    the farm's local UTM zone.  Polsby-Popper compactness is ``4*pi*A/P**2``:
    a circle is 1.0 and a square is about 0.785.  These are descriptive shape
    metrics for the selected fields, not a statewide shape sample.
    """
    projected = boundary.to_crs(utm_epsg)
    rows: list[dict[str, object]] = []
    for _, row in projected.iterrows():
        geometry = row.geometry
        area_m2 = float(geometry.area)
        perimeter_m = float(geometry.length)
        min_x, min_y, max_x, max_y = geometry.bounds
        width_m = float(max_x - min_x)
        height_m = float(max_y - min_y)
        short_side = min(width_m, height_m)
        area_ha_est = float(row["area_ha_est"])
        area_ha_geom = area_m2 / 10_000.0
        rows.append(
            {
                "field_id": str(row["field_id"]),
                "farm_key": farm_key,
                "farm": farm_name,
                "grower": grower,
                "state": state,
                "label": label,
                "crop": str(row["crop"]),
                "utm_epsg": int(utm_epsg),
                "area_ha_est": area_ha_est,
                "area_acres": float(row["area_acres"]),
                "area_ha_geom": area_ha_geom,
                "area_acres_geom": area_m2 / 4046.8564224,
                "area_agreement_pct": (
                    (area_ha_geom - area_ha_est) / area_ha_est * 100.0
                    if area_ha_est > 0
                    else float("nan")
                ),
                "perimeter_m": perimeter_m,
                "compactness_polsby_popper": (
                    4.0 * np.pi * area_m2 / (perimeter_m**2)
                    if perimeter_m > 0
                    else float("nan")
                ),
                "equivalent_diameter_m": (
                    2.0 * np.sqrt(area_m2 / np.pi) if area_m2 > 0 else float("nan")
                ),
                "bbox_width_m": width_m,
                "bbox_height_m": height_m,
                "bbox_aspect_ratio": (
                    max(width_m, height_m) / short_side
                    if short_side > 0
                    else float("nan")
                ),
            }
        )
    frame = pd.DataFrame(rows)
    return frame.sort_values(["state", "field_id"]).reset_index(drop=True)


def _geometry_summary_row(
    group: pd.DataFrame,
    *,
    farm_key: str,
    farm_name: str,
    grower: str,
    state: str,
    label: str,
    utm_epsg,
) -> dict[str, object]:
    areas = group["area_ha_geom"]
    compactness = group["compactness_polsby_popper"]
    rho, n = safe_spearman(areas, compactness)
    corn = group[group["crop"] == "Corn"]
    soy = group[group["crop"] == "Soybeans"]
    return {
        "farm_key": farm_key,
        "farm": farm_name,
        "grower": grower,
        "state": state,
        "label": label,
        "utm_epsg": "" if utm_epsg is None else int(utm_epsg),
        "fields": int(len(group)),
        "area_ha_total": float(areas.sum()),
        "area_ha_median": float(areas.median()),
        "area_ha_min": float(areas.min()),
        "area_ha_max": float(areas.max()),
        "perimeter_m_median": float(group["perimeter_m"].median()),
        "perimeter_m_min": float(group["perimeter_m"].min()),
        "perimeter_m_max": float(group["perimeter_m"].max()),
        "compactness_median": float(compactness.median()),
        "compactness_q1": float(compactness.quantile(0.25)),
        "compactness_q3": float(compactness.quantile(0.75)),
        "compactness_min": float(compactness.min()),
        "compactness_max": float(compactness.max()),
        "bbox_aspect_median": float(group["bbox_aspect_ratio"].median()),
        "corn_area_ha_median": (
            float(corn["area_ha_geom"].median()) if not corn.empty else float("nan")
        ),
        "soybean_area_ha_median": (
            float(soy["area_ha_geom"].median()) if not soy.empty else float("nan")
        ),
        "corn_compactness_median": (
            float(corn["compactness_polsby_popper"].median())
            if not corn.empty
            else float("nan")
        ),
        "soybean_compactness_median": (
            float(soy["compactness_polsby_popper"].median())
            if not soy.empty
            else float("nan")
        ),
        "spearman_area_compactness": rho,
        "spearman_n": int(n),
    }


def boundary_geometry_summary(
    field_table: pd.DataFrame,
    *,
    farm_specs: list[dict[str, object]],
) -> pd.DataFrame:
    """Return per-farm and pooled descriptive geometry summaries.

    ``farm_specs`` preserves the profile's farm order so the summary does not
    depend on lexicographic sorting.  A final ``ALL`` row pools the 30 selected
    fields for a descriptive overall correlation; it is not a population row.
    """
    rows: list[dict[str, object]] = []
    for spec in farm_specs:
        group = field_table[field_table["farm_key"] == str(spec["key"])]
        if group.empty:
            continue
        rows.append(
            _geometry_summary_row(
                group,
                farm_key=str(spec["key"]),
                farm_name=str(spec["farm"]),
                grower=str(spec["grower"]),
                state=str(spec["state"]),
                label=str(spec["label"]),
                utm_epsg=spec["utm_epsg"],
            )
        )
    rows.append(
        _geometry_summary_row(
            field_table,
            farm_key="ALL",
            farm_name="All selected fields",
            grower="",
            state="ALL",
            label="All selected fields",
            utm_epsg=None,
        )
    )
    return pd.DataFrame(rows)
