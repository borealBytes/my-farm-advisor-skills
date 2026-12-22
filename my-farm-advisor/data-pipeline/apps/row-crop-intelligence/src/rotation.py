"""Rotation & Crops analytics using actual CDL composition and crop labels.

2019-2023 values come from the CDL composition tables (primary crop = largest
reported share for a field-year; purity = that primary share). 2024-2025 are
label-only observations where supported: ia-r3 has Assignment #3 crop-history
labels for both years, and all ten fields have canonical 2025 boundary crop
labels. 2024-2025 labels are never treated as 2019-2023 CDL composition, and
the predicted next crop is a heuristic scenario only.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import EXPECTED_FIELDS

CDL_COMPOSITION_YEARS: tuple[int, ...] = (2019, 2020, 2021, 2022, 2023)
ROTATION_DISPLAY_YEARS: tuple[int, ...] = (2019, 2020, 2021, 2022, 2023, 2024, 2025)
LABEL_ONLY_YEARS: tuple[int, ...] = (2024, 2025)
CROP_DISTRIBUTION_CATEGORIES: tuple[str, ...] = ("Corn", "Soybeans", "Other")

CROP_HISTORY_COLUMNS = (
    "field_id",
    "year",
    "crop_name",
    "purity_pct",
    "pixel_count",
    "source",
    "is_cdl_composition",
    "label_only",
    "crop_available",
    "composition_check",
)


@dataclass(frozen=True)
class RotationHeatmapData:
    """Matrices for the field-by-year categorical crop rotation heatmap."""

    fields: tuple[str, ...]
    years: tuple[int, ...]
    crop_matrix: np.ndarray
    code_matrix: np.ndarray
    text_matrix: np.ndarray
    source_matrix: np.ndarray
    label_only_matrix: np.ndarray
    available_matrix: np.ndarray


@dataclass(frozen=True)
class RotationContext:
    """Validated rotation data for one selected field-year."""

    field_id: str
    year: int
    history: pd.DataFrame
    selected_history: pd.DataFrame
    selected_year_row: dict | None
    selected_year_available: bool
    selected_year_crop: str | None
    selected_year_source: str | None
    selected_year_purity: float | None
    selected_year_is_cdl_composition: bool
    selected_year_label_only: bool
    mean_purity_2019_2023: float | None
    rotation_sequence: str | None
    rotation_patterns: str | None
    rotation_count: int | None
    crop_diversity: int | None
    corn_years: int | None
    soybean_years: int | None
    heuristic_next_crop: str | None
    heuristic_following_crop: str | None
    heuristic_confidence: str | None
    rotation_outlook: str | None
    corn_corn_fields: tuple[str, ...]
    distribution: pd.DataFrame
    farm_mix: pd.DataFrame
    all_rotations: pd.DataFrame


def _ordered_fields(field_ids: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    present = {str(value) for value in field_ids}
    ordered = [field for field in EXPECTED_FIELDS if field in present]
    extras = sorted(present - set(ordered))
    return tuple(ordered + extras)


def _clean_text(value: object) -> str | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "unknown"}:
        return None
    return text


def _to_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(converted):
        return None
    return converted


def _canonical_crop(value: object) -> str | None:
    text = _clean_text(value)
    if text is None:
        return None
    lowered = text.lower()
    if lowered == "corn":
        return "Corn"
    if lowered in {"soybeans", "soybean"}:
        return "Soybeans"
    return text


def _crop_category(value: object) -> str:
    crop = _canonical_crop(value)
    if crop in {"Corn", "Soybeans"}:
        return str(crop)
    return "Other"


def _primary_cdl_row(subset: pd.DataFrame) -> pd.Series | None:
    if subset.empty:
        return None
    frame = subset.copy()
    frame["_pct"] = pd.to_numeric(frame.get("pct"), errors="coerce")
    frame = frame.loc[frame["_pct"].notna() & frame["crop_name"].map(_clean_text).notna()]
    if frame.empty:
        return None
    if "pixel_count" in frame.columns:
        frame["_pixels"] = pd.to_numeric(frame["pixel_count"], errors="coerce").fillna(-1.0)
    else:
        frame["_pixels"] = -1.0
    frame["_crop"] = frame["crop_name"].map(lambda value: _canonical_crop(value) or "")
    frame = frame.sort_values(
        ["_pct", "_pixels", "_crop"], ascending=[False, False, True]
    )
    return frame.iloc[0]


def build_crop_history(
    cdl_history: pd.DataFrame,
    a3_crop_history: pd.DataFrame | None,
    boundaries: pd.DataFrame | None,
    field_ids: tuple[str, ...] = EXPECTED_FIELDS,
) -> pd.DataFrame:
    """Build the 2019-2025 crop-history table with provenance flags.

    Every field receives all seven year rows. Rows that are not supported by a
    field-level source remain unavailable with ``crop_available=False``.
    """

    fields = _ordered_fields(field_ids)
    cdl = cdl_history.copy() if cdl_history is not None else pd.DataFrame()
    if not cdl.empty:
        cdl["field_id"] = cdl["field_id"].astype(str)
        cdl["year"] = pd.to_numeric(cdl["year"], errors="coerce")
        cdl = cdl.loc[cdl["year"].notna()].copy()
        cdl["year"] = cdl["year"].astype(int)

    a3 = a3_crop_history.copy() if a3_crop_history is not None else pd.DataFrame()
    if not a3.empty:
        a3["field_id"] = a3["field_id"].astype(str)
        a3["year"] = pd.to_numeric(a3["year"], errors="coerce")
        a3 = a3.loc[a3["year"].notna()].copy()
        a3["year"] = a3["year"].astype(int)
        a3_lookup = {
            (str(row["field_id"]), int(row["year"])): row
            for _, row in a3.iterrows()
        }
    else:
        a3_lookup = {}

    boundary_crop: dict[str, str] = {}
    if boundaries is not None and not boundaries.empty and "field_id" in boundaries.columns:
        for _, row in boundaries.iterrows():
            crop = _canonical_crop(row.get("crop"))
            if crop is not None:
                boundary_crop[str(row["field_id"])] = crop

    rows: list[dict] = []
    for field_id in fields:
        for year in ROTATION_DISPLAY_YEARS:
            if year in CDL_COMPOSITION_YEARS:
                subset = cdl.loc[
                    cdl["field_id"].eq(field_id) & cdl["year"].eq(year)
                ]
                primary = _primary_cdl_row(subset)
                if primary is None:
                    rows.append(
                        {
                            "field_id": field_id,
                            "year": year,
                            "crop_name": None,
                            "purity_pct": None,
                            "pixel_count": None,
                            "source": f"{year} CDL composition unavailable",
                            "is_cdl_composition": True,
                            "label_only": False,
                            "crop_available": False,
                            "composition_check": "unavailable",
                        }
                    )
                else:
                    purity = _to_float(primary.get("_pct"))
                    pixels = _to_float(primary.get("pixel_count"))
                    rows.append(
                        {
                            "field_id": field_id,
                            "year": year,
                            "crop_name": _canonical_crop(primary.get("crop_name")),
                            "purity_pct": purity,
                            "pixel_count": int(pixels) if pixels is not None else None,
                            "source": f"{year} CDL composition",
                            "is_cdl_composition": True,
                            "label_only": False,
                            "crop_available": True,
                            "composition_check": "cdl_primary",
                        }
                    )
                continue

            if year == 2024:
                a3_row = a3_lookup.get((field_id, year))
                crop = _canonical_crop(a3_row.get("crop_name")) if a3_row is not None else None
                if a3_row is not None and crop is not None:
                    purity = _to_float(a3_row.get("purity_pct"))
                    pixels = _to_float(a3_row.get("pixel_count"))
                    rows.append(
                        {
                            "field_id": field_id,
                            "year": year,
                            "crop_name": crop,
                            "purity_pct": purity,
                            "pixel_count": int(pixels) if pixels is not None else None,
                            "source": (
                                "Assignment #3 crop history "
                                "(2024 label only; composition not covered)"
                            ),
                            "is_cdl_composition": False,
                            "label_only": True,
                            "crop_available": True,
                            "composition_check": str(
                                _clean_text(a3_row.get("composition_check"))
                                or "not_covered"
                            ),
                        }
                    )
                else:
                    rows.append(
                        {
                            "field_id": field_id,
                            "year": year,
                            "crop_name": None,
                            "purity_pct": None,
                            "pixel_count": None,
                            "source": "Not available — no supported 2024 label",
                            "is_cdl_composition": False,
                            "label_only": True,
                            "crop_available": False,
                            "composition_check": "unavailable",
                        }
                    )
                continue

            # 2025: prefer Assignment #3 label/purity where it exists (ia-r3),
            # otherwise use the canonical 2025 boundary crop label.
            a3_row = a3_lookup.get((field_id, year))
            a3_crop = _canonical_crop(a3_row.get("crop_name")) if a3_row is not None else None
            if a3_row is not None and a3_crop is not None:
                purity = _to_float(a3_row.get("purity_pct"))
                pixels = _to_float(a3_row.get("pixel_count"))
                rows.append(
                    {
                        "field_id": field_id,
                        "year": year,
                        "crop_name": a3_crop,
                        "purity_pct": purity,
                        "pixel_count": int(pixels) if pixels is not None else None,
                        "source": (
                            "Assignment #3 crop history "
                            "(2025 label only; composition not covered)"
                        ),
                        "is_cdl_composition": False,
                        "label_only": True,
                        "crop_available": True,
                        "composition_check": str(
                            _clean_text(a3_row.get("composition_check"))
                            or "not_covered"
                        ),
                    }
                )
            elif field_id in boundary_crop:
                rows.append(
                    {
                        "field_id": field_id,
                        "year": year,
                        "crop_name": boundary_crop[field_id],
                        "purity_pct": None,
                        "pixel_count": None,
                        "source": "2025 boundary crop label (not CDL composition)",
                        "is_cdl_composition": False,
                        "label_only": True,
                        "crop_available": True,
                        "composition_check": "not_in_2019_2023_cdl_composition",
                    }
                )
            else:
                rows.append(
                    {
                        "field_id": field_id,
                        "year": year,
                        "crop_name": None,
                        "purity_pct": None,
                        "pixel_count": None,
                        "source": "Not available — no supported 2025 label",
                        "is_cdl_composition": False,
                        "label_only": True,
                        "crop_available": False,
                        "composition_check": "unavailable",
                    }
                )

    frame = pd.DataFrame(rows, columns=list(CROP_HISTORY_COLUMNS))
    frame["year"] = frame["year"].astype(int)
    frame["crop_available"] = frame["crop_available"].astype(bool)
    frame["is_cdl_composition"] = frame["is_cdl_composition"].astype(bool)
    frame["label_only"] = frame["label_only"].astype(bool)
    field_order = {field: index for index, field in enumerate(fields)}
    frame["_field_order"] = frame["field_id"].map(field_order).fillna(len(fields))
    frame = frame.sort_values(["_field_order", "year"]).drop(columns="_field_order")
    return frame.reset_index(drop=True)


def rotation_heatmap_data(
    history: pd.DataFrame,
    field_ids: tuple[str, ...] = EXPECTED_FIELDS,
) -> RotationHeatmapData:
    """Pivot crop history into categorical matrices for the heatmap."""

    if history is None or history.empty:
        return RotationHeatmapData(
            fields=(),
            years=(),
            crop_matrix=np.empty((0, 0), dtype=object),
            code_matrix=np.empty((0, 0), dtype=float),
            text_matrix=np.empty((0, 0), dtype=object),
            source_matrix=np.empty((0, 0), dtype=object),
            label_only_matrix=np.empty((0, 0), dtype=bool),
            available_matrix=np.empty((0, 0), dtype=bool),
        )

    fields = _ordered_fields(
        [field for field in history["field_id"].astype(str).unique() if field in field_ids]
        or [str(value) for value in field_ids]
    )
    years = tuple(sorted(int(value) for value in history["year"].dropna().unique()))
    lookup = {
        (str(row["field_id"]), int(row["year"])): row
        for _, row in history.iterrows()
    }
    crop_matrix = np.empty((len(fields), len(years)), dtype=object)
    code_matrix = np.empty((len(fields), len(years)), dtype=float)
    text_matrix = np.empty((len(fields), len(years)), dtype=object)
    source_matrix = np.empty((len(fields), len(years)), dtype=object)
    label_only_matrix = np.zeros((len(fields), len(years)), dtype=bool)
    available_matrix = np.zeros((len(fields), len(years)), dtype=bool)

    for row_index, field_id in enumerate(fields):
        for column_index, year in enumerate(years):
            row = lookup.get((field_id, year))
            if row is None:
                crop = None
                available = False
                label_only = False
                source = "Not available"
            else:
                available = bool(row.get("crop_available", False))
                label_only = bool(row.get("label_only", False))
                crop = _canonical_crop(row.get("crop_name")) if available else None
                source = str(row.get("source") or "Not available")
            crop_matrix[row_index, column_index] = crop if crop is not None else ""
            available_matrix[row_index, column_index] = available
            label_only_matrix[row_index, column_index] = label_only
            source_matrix[row_index, column_index] = source
            if not available or crop is None:
                code_matrix[row_index, column_index] = 0.0
                text_matrix[row_index, column_index] = "—"
            else:
                if crop == "Corn":
                    code = 4.0 if label_only else 1.0
                elif crop == "Soybeans":
                    code = 5.0 if label_only else 2.0
                else:
                    code = 6.0 if label_only else 3.0
                code_matrix[row_index, column_index] = code
                text_matrix[row_index, column_index] = (
                    crop + ("*" if label_only else "")
                )
    return RotationHeatmapData(
        fields=fields,
        years=years,
        crop_matrix=crop_matrix,
        code_matrix=code_matrix,
        text_matrix=text_matrix,
        source_matrix=source_matrix,
        label_only_matrix=label_only_matrix,
        available_matrix=available_matrix,
    )


def build_crop_distribution(
    cdl_history: pd.DataFrame,
    boundaries: pd.DataFrame | None,
    field_ids: tuple[str, ...] = EXPECTED_FIELDS,
) -> pd.DataFrame:
    """Mean reported 2019-2023 CDL composition by field and crop category."""

    fields = _ordered_fields(field_ids)
    if cdl_history is None or cdl_history.empty:
        return pd.DataFrame(
            columns=[
                "field_id",
                "category",
                "mean_pct",
                "field_acres",
                "years_covered",
            ]
        )
    frame = cdl_history.copy()
    frame["field_id"] = frame["field_id"].astype(str)
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
    frame = frame.loc[frame["year"].isin(CDL_COMPOSITION_YEARS)].copy()
    frame["year"] = frame["year"].astype(int)
    frame["pct"] = pd.to_numeric(frame["pct"], errors="coerce").fillna(0.0)
    frame["category"] = frame["crop_name"].map(_crop_category)
    grouped = (
        frame.groupby(["field_id", "year", "category"], as_index=False)["pct"]
        .sum()
        .reset_index(drop=True)
    )
    acres = pd.Series(dtype="float64")
    if boundaries is not None and not boundaries.empty and "field_id" in boundaries.columns:
        acres = (
            boundaries.assign(field_id=boundaries["field_id"].astype(str))
            .set_index("field_id")["area_acres"]
            .pipe(pd.to_numeric, errors="coerce")
        )

    rows: list[dict] = []
    for field_id in fields:
        field_rows = grouped.loc[grouped["field_id"].eq(field_id)]
        years_covered = int(field_rows["year"].nunique()) if not field_rows.empty else 0
        field_acres = (
            float(acres.get(field_id))
            if field_id in acres.index and pd.notna(acres.get(field_id))
            else None
        )
        for category in CROP_DISTRIBUTION_CATEGORIES:
            if years_covered == 0:
                mean_pct = None
            else:
                pivot = (
                    field_rows.loc[field_rows["category"].eq(category)]
                    .groupby("year")["pct"]
                    .sum()
                    .reindex(range(2019, 2024), fill_value=0.0)
                )
                mean_pct = float(pivot.mean())
            rows.append(
                {
                    "field_id": field_id,
                    "category": category,
                    "mean_pct": mean_pct,
                    "field_acres": field_acres,
                    "years_covered": years_covered,
                }
            )
    return pd.DataFrame(rows)


def build_farm_crop_mix(
    cdl_history: pd.DataFrame,
    boundaries: pd.DataFrame | None,
) -> pd.DataFrame:
    """Area-weighted mean 2019-2023 CDL composition across the farm."""

    if cdl_history is None or cdl_history.empty:
        return pd.DataFrame(columns=["category", "farm_mean_pct", "years_covered"])
    frame = cdl_history.copy()
    frame["field_id"] = frame["field_id"].astype(str)
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
    frame = frame.loc[frame["year"].isin(CDL_COMPOSITION_YEARS)].copy()
    frame["year"] = frame["year"].astype(int)
    frame["pct"] = pd.to_numeric(frame["pct"], errors="coerce").fillna(0.0)
    frame["category"] = frame["crop_name"].map(_crop_category)

    acres_map: dict[str, float] = {}
    if boundaries is not None and not boundaries.empty and "field_id" in boundaries.columns:
        for _, row in boundaries.iterrows():
            value = _to_float(row.get("area_acres"))
            if value is not None:
                acres_map[str(row["field_id"])] = value
    frame["acres"] = frame["field_id"].map(acres_map)
    frame = frame.loc[frame["acres"].notna() & frame["acres"].gt(0)].copy()
    if frame.empty:
        return pd.DataFrame(columns=["category", "farm_mean_pct", "years_covered"])

    grouped = (
        frame.groupby(["year", "field_id", "category"], as_index=False)
        .agg(pct=("pct", "sum"), acres=("acres", "first"))
    )
    years = sorted(grouped["year"].unique())
    annual: list[dict] = []
    for year in years:
        year_rows = grouped.loc[grouped["year"].eq(year)]
        total_acres = float(year_rows.drop_duplicates("field_id")["acres"].sum())
        if total_acres <= 0:
            continue
        for category in CROP_DISTRIBUTION_CATEGORIES:
            category_rows = year_rows.loc[year_rows["category"].eq(category)]
            weighted = float((category_rows["pct"] * category_rows["acres"]).sum())
            annual.append(
                {
                    "year": int(year),
                    "category": category,
                    "farm_pct": weighted / total_acres,
                }
            )
    if not annual:
        return pd.DataFrame(columns=["category", "farm_mean_pct", "years_covered"])
    annual_frame = pd.DataFrame(annual)
    rows = []
    for category in CROP_DISTRIBUTION_CATEGORIES:
        subset = annual_frame.loc[annual_frame["category"].eq(category)]
        rows.append(
            {
                "category": category,
                "farm_mean_pct": float(subset["farm_pct"].mean()),
                "years_covered": int(subset["year"].nunique()),
            }
        )
    return pd.DataFrame(rows)


def build_rotation_context(
    cdl_history: pd.DataFrame,
    crop_rotation: pd.DataFrame,
    a3_crop_history: pd.DataFrame | None,
    boundaries: pd.DataFrame | None,
    field_id: str,
    year: int,
) -> RotationContext:
    """Assemble all selected-field rotation data and provenance."""

    field_id = str(field_id)
    year = int(year)
    history = build_crop_history(cdl_history, a3_crop_history, boundaries)
    selected_history = (
        history.loc[history["field_id"].eq(field_id)]
        .sort_values("year")
        .reset_index(drop=True)
    )
    year_match = selected_history.loc[selected_history["year"].eq(year)]
    selected_row = year_match.iloc[0].to_dict() if not year_match.empty else None
    selected_available = bool(selected_row and selected_row.get("crop_available"))
    selected_crop = (
        _canonical_crop(selected_row.get("crop_name"))
        if selected_available and selected_row is not None
        else None
    )
    selected_source = (
        _clean_text(selected_row.get("source")) if selected_row is not None else None
    )
    selected_purity = (
        _to_float(selected_row.get("purity_pct"))
        if selected_available and selected_row is not None
        else None
    )
    selected_is_cdl = bool(
        selected_row.get("is_cdl_composition", False)
        if selected_row is not None and selected_available
        else False
    )
    selected_label_only = bool(
        selected_row.get("label_only", False)
        if selected_row is not None and selected_available
        else False
    )

    cdl_purity = selected_history.loc[
        selected_history["year"].isin(CDL_COMPOSITION_YEARS), "purity_pct"
    ]
    cdl_purity = pd.to_numeric(cdl_purity, errors="coerce").dropna()
    mean_purity = float(cdl_purity.mean()) if not cdl_purity.empty else None

    rotation_frame = (
        crop_rotation.copy() if crop_rotation is not None else pd.DataFrame()
    )
    if not rotation_frame.empty:
        rotation_frame["field_id"] = rotation_frame["field_id"].astype(str)
        rotation_frame = rotation_frame.sort_values("field_id").reset_index(drop=True)
        rotation_lookup = rotation_frame.set_index("field_id").to_dict("index")
    else:
        rotation_lookup = {}
    rotation_row = rotation_lookup.get(field_id, {})

    def _rotation_value(key: str) -> object:
        value = rotation_row.get(key)
        try:
            if value is None or pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        return value

    def _rotation_text(key: str) -> str | None:
        return _clean_text(_rotation_value(key))

    def _rotation_int(key: str) -> int | None:
        value = _to_float(_rotation_value(key))
        return int(value) if value is not None else None

    corn_corn_fields: list[str] = []
    if not rotation_frame.empty:
        for _, row in rotation_frame.iterrows():
            sequence = str(row.get("rotation_sequence") or "").lower()
            patterns = str(row.get("rotation_patterns") or "").lower()
            if (
                "corn -> corn" in sequence
                or "corn → corn" in sequence
                or "corn -> corn" in patterns
                or "corn → corn" in patterns
            ):
                corn_corn_fields.append(str(row["field_id"]))
    ordered_corn_corn = _ordered_fields(corn_corn_fields)

    return RotationContext(
        field_id=field_id,
        year=year,
        history=history,
        selected_history=selected_history,
        selected_year_row=selected_row,
        selected_year_available=selected_available,
        selected_year_crop=selected_crop,
        selected_year_source=selected_source,
        selected_year_purity=selected_purity,
        selected_year_is_cdl_composition=selected_is_cdl,
        selected_year_label_only=selected_label_only,
        mean_purity_2019_2023=mean_purity,
        rotation_sequence=_rotation_text("rotation_sequence"),
        rotation_patterns=_rotation_text("rotation_patterns"),
        rotation_count=_rotation_int("rotation_count"),
        crop_diversity=_rotation_int("crop_diversity"),
        corn_years=_rotation_int("corn_years"),
        soybean_years=_rotation_int("soybean_years"),
        heuristic_next_crop=_rotation_text("predicted_next_crop"),
        heuristic_following_crop=_rotation_text("predicted_following_crop"),
        heuristic_confidence=_rotation_text("rotation_confidence"),
        rotation_outlook=_rotation_text("rotation_outlook"),
        corn_corn_fields=ordered_corn_corn,
        distribution=build_crop_distribution(cdl_history, boundaries),
        farm_mix=build_farm_crop_mix(cdl_history, boundaries),
        all_rotations=rotation_frame,
    )


def _format_mix(distribution: pd.DataFrame, field_id: str) -> str | None:
    if distribution is None or distribution.empty:
        return None
    rows = distribution.loc[distribution["field_id"].eq(str(field_id))]
    if rows.empty:
        return None
    values = {
        str(row["category"]): float(row["mean_pct"])
        for _, row in rows.iterrows()
        if pd.notna(row.get("mean_pct"))
    }
    if not values:
        return None
    return (
        f"Corn {values.get('Corn', 0.0):.1f}%, "
        f"Soybeans {values.get('Soybeans', 0.0):.1f}%, "
        f"Other {values.get('Other', 0.0):.1f}%"
    )


def _format_farm_mix(farm_mix: pd.DataFrame) -> str | None:
    if farm_mix is None or farm_mix.empty:
        return None
    values = {
        str(row["category"]): float(row["farm_mean_pct"])
        for _, row in farm_mix.iterrows()
        if pd.notna(row.get("farm_mean_pct"))
    }
    if not values:
        return None
    return (
        f"Corn {values.get('Corn', 0.0):.1f}%, "
        f"Soybeans {values.get('Soybeans', 0.0):.1f}%, "
        f"Other {values.get('Other', 0.0):.1f}%"
    )


def build_rotation_interpretation(context: RotationContext) -> str:
    """Build a concise, non-causal interpretation of rotation and crop data."""

    parts: list[str] = []
    if context.rotation_sequence:
        sequence = context.rotation_sequence.replace(" -> ", " → ")
        parts.append(
            f"For {context.field_id}, the 2019–2023 CDL composition sequence is "
            f"{sequence}."
        )
    else:
        parts.append(
            f"No 2019–2023 CDL rotation summary is available for {context.field_id}."
        )

    if context.selected_year_available and context.selected_year_crop:
        crop = context.selected_year_crop
        if context.selected_year_is_cdl_composition:
            sentence = f"In {context.year}, the CDL primary crop is {crop}"
            if context.selected_year_purity is not None:
                sentence += f" at {context.selected_year_purity:.1f}% purity"
            parts.append(sentence + ".")
        else:
            source = context.selected_year_source or "a label-only source"
            sentence = (
                f"The {context.year} label is {crop} from {source}; this is a "
                "label-only observation, not 2019–2023 CDL composition"
            )
            if context.selected_year_purity is not None:
                sentence += (
                    f", with {context.selected_year_purity:.1f}% purity in the "
                    "Assignment #3 crop-history table"
                )
            else:
                sentence += ", and no purity is available for this boundary label"
            parts.append(sentence + ".")
    else:
        parts.append(
            f"No supported {context.year} crop label is available for "
            f"{context.field_id}; no label is inferred from the heuristic outlook."
        )

    if context.mean_purity_2019_2023 is not None:
        parts.append(
            f"Mean 2019–2023 CDL primary-crop purity is "
            f"{context.mean_purity_2019_2023:.1f}%."
        )

    selected_mix = _format_mix(context.distribution, context.field_id)
    farm_mix = _format_farm_mix(context.farm_mix)
    if selected_mix and farm_mix:
        parts.append(
            f"Mean 2019–2023 CDL composition for {context.field_id} is "
            f"{selected_mix} (farm area-weighted mean: {farm_mix})."
        )

    comparison_year = (
        context.year if context.year in CDL_COMPOSITION_YEARS else 2023
    )
    cdl_rows = context.history.loc[
        context.history["year"].eq(comparison_year)
        & context.history["is_cdl_composition"]
        & context.history["crop_available"]
    ]
    if not cdl_rows.empty:
        counts = (
            cdl_rows.groupby("crop_name")["field_id"]
            .nunique()
            .sort_values(ascending=[False])
        )
        count_text = " and ".join(
            f"{int(count)} field(s) {crop}" for crop, count in counts.items()
        )
        parts.append(
            f"Farm-wide {comparison_year} CDL primary-crop counts are {count_text}."
        )

    if context.corn_corn_fields:
        parts.append(
            "Fields with a Corn → Corn transition in the 2019–2023 CDL "
            f"sequence: {', '.join(context.corn_corn_fields)}."
        )
    else:
        parts.append(
            "No Corn → Corn transition appears in the 2019–2023 CDL sequences."
        )

    if context.heuristic_next_crop:
        following = (
            f", then {context.heuristic_following_crop}"
            if context.heuristic_following_crop
            else ""
        )
        confidence = (
            f" (confidence: {context.heuristic_confidence})"
            if context.heuristic_confidence
            else ""
        )
        parts.append(
            f"The heuristic outlook labels {context.heuristic_next_crop} as the "
            f"next-crop scenario{following}{confidence}; this is a heuristic "
            "scenario only, not an observed 2024 CDL label or a forecast."
        )

    parts.append(
        "These are descriptive historical crop-label patterns; they do not "
        "establish cause and effect or predict yield."
    )
    return " ".join(parts)
