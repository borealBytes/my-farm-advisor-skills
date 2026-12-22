"""Soil & Sustainability exploratory screening analytics.

The Soil Resilience Indicator in this module is a transparent, fixed-weight
screening aid built only from the field-level SSURGO summary table already in
the runtime tree. It is not a validated soil-health index, sustainability
certification, or yield prediction, and it never imputes missing components or
uses terrain erosion proxies as measured erosion.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .config import EXPECTED_FIELDS

SOIL_RESILIENCE_WEIGHTS: dict[str, float] = {
    "organic_matter": 0.30,
    "available_water_storage": 0.25,
    "ph_proximity": 0.15,
    "erosion_screening": 0.20,
    "drainage": 0.10,
}

SOIL_COMPONENT_LABELS: dict[str, str] = {
    "organic_matter": "OM",
    "available_water_storage": "AWS",
    "ph_proximity": "pH",
    "erosion_screening": "Erosion screening",
    "drainage": "Drainage",
}

OM_REFERENCE_MAX_PCT = 10.0
AWS_REFERENCE_MAX_INCHES = 12.0
PH_OPTIMAL_MIN = 6.0
PH_OPTIMAL_MAX = 7.0
PH_PENALTY_PER_UNIT = 50.0

EROSION_RISK_SCORES: dict[str, float] = {
    "low": 100.0,
    "moderate": 60.0,
    "high": 20.0,
}

DRAINAGE_CLASS_SCORES: dict[str, float] = {
    "well drained": 100.0,
    "moderately well drained": 85.0,
    "somewhat excessively drained": 70.0,
    "somewhat poorly drained": 60.0,
    "excessively drained": 50.0,
    "poorly drained": 35.0,
    "very poorly drained": 15.0,
}

DRAINAGE_DISPLAY_NAMES: dict[str, str] = {
    "well drained": "Well drained",
    "moderately well drained": "Moderately well drained",
    "somewhat excessively drained": "Somewhat excessively drained",
    "somewhat poorly drained": "Somewhat poorly drained",
    "excessively drained": "Excessively drained",
    "poorly drained": "Poorly drained",
    "very poorly drained": "Very poorly drained",
}

SOIL_RESILIENCE_COLUMNS = (
    "field_id",
    "soil_available",
    "dominant_soil",
    "drainage_class",
    "erosion_risk",
    "soil_source",
    "ph_constraint",
    "avg_om_pct",
    "avg_ph",
    "total_aws_inches",
    "avg_cec",
    "avg_clay_pct",
    "avg_silt_pct",
    "avg_sand_pct",
    "om_score",
    "aws_score",
    "ph_score",
    "erosion_score",
    "drainage_score",
    "resilience_score",
    "score_status",
    "status_label",
    "available_components",
    "missing_components",
    "available_weight_pct",
)


@dataclass(frozen=True)
class SoilComparison:
    """Concise, data-supported comparison across soil-covered fields."""

    text: str
    covered_fields: tuple[str, ...]
    unavailable_fields: tuple[str, ...]


def _to_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(converted) or not pd.notna(converted):
        return None
    return converted


def _category_key(value: object) -> str | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text = " ".join(str(value).strip().lower().split())
    return text or None


def _clip_score(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def score_organic_matter(value: object) -> float | None:
    """Normalize OM percent linearly on 0-10% and clip to 0-100."""

    om = _to_float(value)
    if om is None:
        return None
    return _clip_score(om / OM_REFERENCE_MAX_PCT * 100.0)


def score_available_water_storage(value: object) -> float | None:
    """Normalize AWS inches linearly on 0-12 in and clip to 0-100."""

    aws = _to_float(value)
    if aws is None:
        return None
    return _clip_score(aws / AWS_REFERENCE_MAX_INCHES * 100.0)


def score_ph_proximity(value: object) -> float | None:
    """Score 100 inside pH 6.0-7.0, then fall off 50 points per pH unit."""

    ph = _to_float(value)
    if ph is None:
        return None
    if PH_OPTIMAL_MIN <= ph <= PH_OPTIMAL_MAX:
        return 100.0
    distance = (
        PH_OPTIMAL_MIN - ph if ph < PH_OPTIMAL_MIN else ph - PH_OPTIMAL_MAX
    )
    return _clip_score(100.0 - PH_PENALTY_PER_UNIT * distance)


def score_erosion_screening(value: object) -> float | None:
    """Map the runtime categorical erosion-risk screening label to a score."""

    key = _category_key(value)
    if key is None:
        return None
    return EROSION_RISK_SCORES.get(key)


def score_drainage_class(value: object) -> float | None:
    """Map the runtime SSURGO drainage class to a 0-100 score."""

    key = _category_key(value)
    if key is None:
        return None
    return DRAINAGE_CLASS_SCORES.get(key)


def _status_label(status: str, missing: list[str]) -> str:
    if status == "complete":
        return "Complete"
    if status == "incomplete":
        missing_text = ", ".join(missing) if missing else "required components"
        return f"Incomplete — missing {missing_text}"
    return "Unavailable — no SSURGO summary"


def build_soil_resilience(
    soil_summary: pd.DataFrame | None,
    field_ids: tuple[str, ...] = EXPECTED_FIELDS,
) -> pd.DataFrame:
    """Build per-field soil summaries and the exploratory resilience indicator.

    All expected fields receive a row. Fields without a field-level SSURGO
    summary are marked ``unavailable``. Fields with a summary row but one or
    more missing required components are marked ``incomplete`` and receive no
    full score; present component scores and raw values remain visible.
    """

    summary = soil_summary.copy() if soil_summary is not None else pd.DataFrame()
    if not summary.empty and "field_id" in summary.columns:
        summary["field_id"] = summary["field_id"].astype(str)
        summary = summary.drop_duplicates("field_id", keep="first")
        by_field = summary.set_index("field_id").to_dict("index")
    else:
        by_field = {}

    rows: list[dict] = []
    for field_id in field_ids:
        raw = by_field.get(str(field_id))
        if raw is None:
            raw_values = {
                "avg_om_pct": None,
                "avg_ph": None,
                "total_aws_inches": None,
                "avg_cec": None,
                "avg_clay_pct": None,
                "avg_sand_pct": None,
            }
            component_scores: dict[str, float | None] = {
                key: None for key in SOIL_RESILIENCE_WEIGHTS
            }
            missing = [
                SOIL_COMPONENT_LABELS[key] for key in SOIL_RESILIENCE_WEIGHTS
            ]
            available_weight = 0.0
            status = "unavailable"
            score = None
            drainage_display = None
            erosion_display = None
            dominant_soil = None
            soil_source = None
            ph_constraint = None
            silt = None
            soil_available = False
        else:
            om = _to_float(raw.get("avg_om_pct"))
            ph = _to_float(raw.get("avg_ph"))
            aws = _to_float(raw.get("total_aws_inches"))
            cec = _to_float(raw.get("avg_cec"))
            clay = _to_float(raw.get("avg_clay_pct"))
            sand = _to_float(raw.get("avg_sand_pct"))
            silt = (
                _clip_score(100.0 - clay - sand)
                if clay is not None and sand is not None
                else None
            )
            drainage_raw = raw.get("drainage_class")
            erosion_raw = raw.get("erosion_risk")
            drainage_key = _category_key(drainage_raw)
            erosion_key = _category_key(erosion_raw)
            drainage_display = (
                DRAINAGE_DISPLAY_NAMES.get(drainage_key, str(drainage_raw))
                if drainage_key is not None
                else None
            )
            erosion_display = (
                erosion_key.capitalize() if erosion_key is not None else None
            )
            dominant_soil = (
                str(raw.get("dominant_soil"))
                if raw.get("dominant_soil") is not None
                and not pd.isna(raw.get("dominant_soil"))
                else None
            )
            soil_source = (
                str(raw.get("soil_source"))
                if raw.get("soil_source") is not None
                and not pd.isna(raw.get("soil_source"))
                else None
            )
            ph_constraint = (
                str(raw.get("ph_constraint"))
                if raw.get("ph_constraint") is not None
                and not pd.isna(raw.get("ph_constraint"))
                else None
            )
            raw_values = {
                "avg_om_pct": om,
                "avg_ph": ph,
                "total_aws_inches": aws,
                "avg_cec": cec,
                "avg_clay_pct": clay,
                "avg_sand_pct": sand,
            }
            component_scores = {
                "organic_matter": score_organic_matter(om),
                "available_water_storage": score_available_water_storage(aws),
                "ph_proximity": score_ph_proximity(ph),
                "erosion_screening": score_erosion_screening(erosion_raw),
                "drainage": score_drainage_class(drainage_raw),
            }
            missing = [
                SOIL_COMPONENT_LABELS[key]
                for key, value in component_scores.items()
                if value is None
            ]
            available_weight = sum(
                weight
                for key, weight in SOIL_RESILIENCE_WEIGHTS.items()
                if component_scores[key] is not None
            )
            if not missing:
                status = "complete"
                score = round(
                    sum(
                        SOIL_RESILIENCE_WEIGHTS[key] * float(value)
                        for key, value in component_scores.items()
                        if value is not None
                    ),
                    2,
                )
            else:
                status = "incomplete"
                score = None
            soil_available = True

        available_components = [
            SOIL_COMPONENT_LABELS[key]
            for key in SOIL_RESILIENCE_WEIGHTS
            if component_scores[key] is not None
        ]
        rows.append(
            {
                "field_id": str(field_id),
                "soil_available": soil_available,
                "dominant_soil": dominant_soil,
                "drainage_class": drainage_display,
                "erosion_risk": erosion_display,
                "soil_source": soil_source,
                "ph_constraint": ph_constraint,
                "avg_om_pct": raw_values["avg_om_pct"],
                "avg_ph": raw_values["avg_ph"],
                "total_aws_inches": raw_values["total_aws_inches"],
                "avg_cec": raw_values["avg_cec"],
                "avg_clay_pct": raw_values["avg_clay_pct"],
                "avg_silt_pct": silt,
                "avg_sand_pct": raw_values["avg_sand_pct"],
                "om_score": component_scores["organic_matter"],
                "aws_score": component_scores["available_water_storage"],
                "ph_score": component_scores["ph_proximity"],
                "erosion_score": component_scores["erosion_screening"],
                "drainage_score": component_scores["drainage"],
                "resilience_score": score,
                "score_status": status,
                "status_label": _status_label(status, missing),
                "available_components": "; ".join(available_components),
                "missing_components": "; ".join(missing),
                "available_weight_pct": round(available_weight * 100.0, 1),
            }
        )

    frame = pd.DataFrame(rows)
    return frame.reindex(columns=list(SOIL_RESILIENCE_COLUMNS))


def _range_sentence(
    frame: pd.DataFrame,
    column: str,
    label: str,
    pattern: str,
    suffix: str = "",
) -> str | None:
    values = frame[["field_id", column]].dropna()
    if values.empty:
        return None
    low = values.sort_values([column, "field_id"], ascending=[True, True]).iloc[0]
    high = values.sort_values([column, "field_id"], ascending=[False, True]).iloc[0]
    low_text = f"{float(low[column]):{pattern}}{suffix} ({low['field_id']})"
    high_text = f"{float(high[column]):{pattern}}{suffix} ({high['field_id']})"
    if low["field_id"] == high["field_id"] or abs(
        float(low[column]) - float(high[column])
    ) < 1e-12:
        return f"{label} is {low_text}"
    return f"{label} ranges from {low_text} to {high_text}"


def build_soil_comparison(resilience: pd.DataFrame) -> SoilComparison:
    """Describe the soil-covered fields using only values in the data frame."""

    covered = resilience.loc[resilience["soil_available"].astype(bool)].copy()
    covered_fields = tuple(covered["field_id"].astype(str).tolist())
    unavailable_fields = tuple(
        resilience.loc[~resilience["soil_available"].astype(bool), "field_id"]
        .astype(str)
        .tolist()
    )
    if covered.empty:
        return SoilComparison(
            text=(
                "No field-level SSURGO soil summaries are available; no soil "
                "comparison or resilience score is calculated."
            ),
            covered_fields=covered_fields,
            unavailable_fields=unavailable_fields,
        )

    parts: list[str] = []
    field_phrase = (
        "the three soil-covered fields"
        if len(covered_fields) == 3
        else f"{len(covered_fields)} soil-covered field(s)"
    )
    field_list = ", ".join(covered_fields)
    parts.append(f"Across {field_phrase} ({field_list}),")

    om = _range_sentence(covered, "avg_om_pct", "OM", ".1f", "%")
    aws = _range_sentence(covered, "total_aws_inches", "AWS", ".2f", " in")
    if om and aws:
        parts.append(f"{om}, while {aws}.")
    elif om:
        parts.append(f"{om}.")
    elif aws:
        parts.append(f"{aws}.")

    ph = _range_sentence(covered, "avg_ph", "pH", ".2f")
    cec = _range_sentence(covered, "avg_cec", "CEC", ".1f")
    if ph and cec:
        parts.append(f"{ph}, and {cec}.")
    elif ph:
        parts.append(f"{ph}.")
    elif cec:
        parts.append(f"{cec}.")

    drainage_values = sorted(
        {
            str(value)
            for value in covered["drainage_class"].dropna()
            if str(value).strip()
        }
    )
    erosion_values = sorted(
        {
            str(value)
            for value in covered["erosion_risk"].dropna()
            if str(value).strip()
        }
    )
    dominant_values = sorted(
        {
            str(value)
            for value in covered["dominant_soil"].dropna()
            if str(value).strip()
        }
    )
    if drainage_values or erosion_values or dominant_values:
        detail_bits: list[str] = []
        if dominant_values:
            detail_bits.append(
                "dominant soil "
                + ("/".join(dominant_values) if len(dominant_values) > 1 else dominant_values[0])
            )
        if drainage_values:
            detail_bits.append(
                "drainage "
                + (
                    ", ".join(drainage_values)
                    if len(drainage_values) > 1
                    else drainage_values[0]
                )
            )
        if erosion_values:
            detail_bits.append(
                "erosion screening "
                + (
                    ", ".join(erosion_values)
                    if len(erosion_values) > 1
                    else erosion_values[0]
                )
            )
        parts.append("All summarized fields report " + ", ".join(detail_bits) + ".")

    complete = covered.loc[covered["score_status"].eq("complete")].copy()
    incomplete = covered.loc[covered["score_status"].eq("incomplete")]
    if not complete.empty:
        complete = complete.sort_values("field_id")
        score_bits = [
            f"{row.field_id} {float(row.resilience_score):.1f}"
            for row in complete.itertuples(index=False)
        ]
        parts.append(
            "The exploratory Soil Resilience Indicator scores are "
            + ", ".join(score_bits)
            + " (0–100 screening scale)."
        )
    if not incomplete.empty:
        parts.append(
            "Incomplete component coverage prevents a full score for "
            + ", ".join(incomplete["field_id"].astype(str))
            + "."
        )
    parts.append(
        "This is an exploratory screening indicator only, not validated soil "
        "health or a sustainability certification."
    )
    return SoilComparison(
        text=" ".join(parts),
        covered_fields=covered_fields,
        unavailable_fields=unavailable_fields,
    )



def _display_number(value: object, pattern: str, suffix: str = "") -> str:
    """Format a numeric value for display, returning an em dash if missing."""

    number = _to_float(value)
    if number is None:
        return "—"
    return f"{number:{pattern}}{suffix}"


def _display_text(value: object) -> str:
    if value is None:
        return "—"
    try:
        if pd.isna(value):
            return "—"
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    return text if text else "—"


def build_soil_summary_display_table(resilience: pd.DataFrame) -> pd.DataFrame:
    """Return a presentation-only formatted copy of the soil summary table.

    The underlying ``resilience`` frame keeps raw numeric values and missing
    markers untouched. This function only controls user-facing precision and
    replaces None/NaN cells with an em dash or a clear unavailable label.
    """

    columns = [
        "Field",
        "SSURGO summary",
        "OM (%)",
        "pH",
        "AWS (in)",
        "CEC",
        "Clay (%)",
        "Silt (%)",
        "Sand (%)",
        "Drainage class",
        "Erosion screening",
        "Resilience score (0–100)",
        "Score status",
    ]
    if resilience is None or resilience.empty:
        return pd.DataFrame(columns=columns)

    rows: list[dict] = []
    for _, row in resilience.iterrows():
        rows.append(
            {
                "Field": str(row["field_id"]),
                "SSURGO summary": (
                    "Available" if bool(row.get("soil_available")) else "Unavailable"
                ),
                "OM (%)": _display_number(row.get("avg_om_pct"), ".1f"),
                "pH": _display_number(row.get("avg_ph"), ".2f"),
                "AWS (in)": _display_number(row.get("total_aws_inches"), ".2f"),
                "CEC": _display_number(row.get("avg_cec"), ".1f"),
                "Clay (%)": _display_number(row.get("avg_clay_pct"), ".1f"),
                "Silt (%)": _display_number(row.get("avg_silt_pct"), ".1f"),
                "Sand (%)": _display_number(row.get("avg_sand_pct"), ".1f"),
                "Drainage class": _display_text(row.get("drainage_class")),
                "Erosion screening": _display_text(row.get("erosion_risk")),
                "Resilience score (0–100)": _display_number(
                    row.get("resilience_score"), ".1f"
                ),
                "Score status": _display_text(row.get("status_label")),
            }
        )
    return pd.DataFrame(rows, columns=columns)


def build_soil_interpretation(
    resilience: pd.DataFrame,
    field_count: int | None = None,
) -> str:
    """Describe coverage-aware contrasts without implying validated soil health."""

    if resilience is None or resilience.empty:
        return (
            "No soil-covered fields are available, so no soil interpretation "
            "is calculated."
        )
    covered = resilience.loc[resilience["soil_available"].astype(bool)].copy()
    if covered.empty:
        return (
            "No field-level SSURGO summaries are available, so organic matter, "
            "available water storage, drainage, and erosion screening cannot "
            "be compared."
        )

    count = len(covered)
    count_phrase = (
        "the three soil-covered fields"
        if count == 3
        else f"the {count} soil-covered fields"
    )
    om_values = pd.to_numeric(covered.get("avg_om_pct"), errors="coerce").dropna()
    aws_values = pd.to_numeric(
        covered.get("total_aws_inches"), errors="coerce"
    ).dropna()
    parts: list[str] = []
    if not om_values.empty and not aws_values.empty:
        parts.append(
            f"Across {count_phrase}, organic matter and available water storage "
            f"differ (OM {om_values.min():.1f}%–{om_values.max():.1f}%; "
            f"AWS {aws_values.min():.2f}–{aws_values.max():.2f} in)"
        )
    elif not om_values.empty:
        parts.append(
            f"Across {count_phrase}, organic matter differs "
            f"({om_values.min():.1f}%–{om_values.max():.1f}%)"
        )
    elif not aws_values.empty:
        parts.append(
            f"Across {count_phrase}, available water storage differs "
            f"({aws_values.min():.2f}–{aws_values.max():.2f} in)"
        )
    else:
        parts.append(
            f"Across {count_phrase}, organic matter and available water storage "
            "are not both available for comparison"
        )

    drainage_values = sorted(
        {
            str(value)
            for value in covered.get("drainage_class", pd.Series(dtype=object)).dropna()
            if str(value).strip()
        }
    )
    erosion_values = sorted(
        {
            str(value)
            for value in covered.get("erosion_risk", pd.Series(dtype=object)).dropna()
            if str(value).strip()
        }
    )
    if len(drainage_values) == 1 and len(erosion_values) == 1:
        parts.append(
            ", even though all summarized fields share the same documented "
            f"drainage class ({drainage_values[0]}) and erosion-risk screening "
            f"category ({erosion_values[0]})."
        )
    else:
        parts.append(
            "; documented drainage classes and erosion-risk screening "
            "categories are shown in the table."
        )

    parts.append(
        " These are descriptive contrasts only: small differences of a few "
        "points in the custom Soil Resilience Indicator should not be "
        "interpreted as validated differences in soil health."
    )
    return "".join(parts)
