"""Transparent, bounded indicators for row-crop field comparison."""

from __future__ import annotations

import math
from typing import Any


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def component_scores(soil: dict[str, Any]) -> dict[str, float | None]:
    """Return 0–100 screening component scores; unavailable inputs stay null.

    Thresholds are deliberately simple dashboard heuristics, not calibrated
    crop-specific recommendations or a certified soil-health assessment.
    """
    om = _number(soil.get("avg_om_pct"))
    ph = _number(soil.get("avg_ph"))
    awc = _number(soil.get("total_aws_inches"))
    cec = _number(soil.get("avg_cec"))
    drainage = str(soil.get("drainage_class") or "").strip().lower()

    def scale(value: float | None, low: float, high: float) -> float | None:
        return None if value is None else max(0.0, min(100.0, 100.0 * (value - low) / (high - low)))

    ph_score = None if ph is None else max(0.0, 100.0 - abs(ph - 6.5) * 35.0)
    drainage_score = None
    if drainage:
        if "moderately well" in drainage or "well drained" in drainage:
            drainage_score = 90.0
        elif "somewhat poorly" in drainage or "moderate" in drainage:
            drainage_score = 70.0
        elif "poor" in drainage or "excessively" in drainage or "very poorly" in drainage:
            drainage_score = 45.0
        else:
            drainage_score = 60.0

    return {
        "organic_matter": scale(om, 0.0, 5.0),
        "ph": ph_score,
        # SSURGO total AWS in this project's summary table is inches.
        "available_water_capacity": scale(awc, 0.0, 6.0),
        "cec": scale(cec, 0.0, 30.0),
        "drainage": drainage_score,
    }


def soil_health_score(soil: dict[str, Any]) -> float | None:
    """Weighted available-component mean, with coverage-aware null handling."""
    weights = {
        "organic_matter": 0.30,
        "ph": 0.25,
        "available_water_capacity": 0.20,
        "cec": 0.15,
        "drainage": 0.10,
    }
    scores = component_scores(soil)
    available = [(scores[key], weight) for key, weight in weights.items() if scores[key] is not None]
    if not available:
        return None
    return sum(value * weight for value, weight in available) / sum(weight for _, weight in available)
