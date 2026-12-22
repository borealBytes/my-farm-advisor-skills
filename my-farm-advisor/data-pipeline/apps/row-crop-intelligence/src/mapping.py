"""GeoJSON and interactive pydeck map helpers for the dashboard.

The map renders all field boundaries from the canonical runtime GeoJSON. Crop
colors match the overview charts, and the sidebar-selected field is emphasized
with a brighter fill and an outline; the sidebar remains the authoritative
field selector.
"""

from __future__ import annotations

import math
import os
from collections.abc import Iterable

import pandas as pd
import pydeck as pdk

from .config import CROP_COLOR_RGB, DEFAULT_CROP_COLOR_RGB


def _clean_properties(record: dict) -> dict:
    properties: dict = {}
    for key, value in record.items():
        if key == "geometry" or value is None:
            continue
        if isinstance(value, float) and math.isnan(value):
            continue
        properties[key] = value
    return properties


def _iter_ring_coordinates(geometry: dict) -> Iterable[tuple[float, float]]:
    geometry_type = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if geometry_type == "Polygon":
        rings = [coordinates[0]] if coordinates else []
    elif geometry_type == "MultiPolygon":
        rings = [polygon[0] for polygon in coordinates if polygon]
    else:
        raise ValueError(f"Unsupported geometry type: {geometry_type!r}")

    for ring in rings:
        for coordinate in ring:
            if len(coordinate) >= 2:
                yield float(coordinate[0]), float(coordinate[1])


def boundary_feature_collection(boundaries: pd.DataFrame) -> dict:
    """Build a GeoJSON FeatureCollection from the loaded boundary frame."""

    if "geometry" not in boundaries.columns:
        raise ValueError("boundaries is missing the geometry column")

    features: list[dict] = []
    for record in boundaries.to_dict("records"):
        geometry = record.get("geometry")
        if not isinstance(geometry, dict):
            raise ValueError(f"Invalid geometry for field {record.get('field_id')!r}")
        features.append(
            {
                "type": "Feature",
                "properties": _clean_properties(record),
                "geometry": geometry,
            }
        )
    return {"type": "FeatureCollection", "features": features}


def field_centroids(boundaries: pd.DataFrame) -> pd.DataFrame:
    """Return a simple lon/lat centroid for each field polygon.

    This is a display helper, not a survey-grade centroid. It is sufficient for
    centering a map and placing labels.
    """

    rows: list[dict] = []
    for record in boundaries.to_dict("records"):
        geometry = record.get("geometry")
        if not isinstance(geometry, dict):
            raise ValueError(f"Invalid geometry for field {record.get('field_id')!r}")
        coordinates = list(_iter_ring_coordinates(geometry))
        if not coordinates:
            raise ValueError(f"No coordinates for field {record.get('field_id')!r}")
        longitude = sum(point[0] for point in coordinates) / len(coordinates)
        latitude = sum(point[1] for point in coordinates) / len(coordinates)
        rows.append(
            {
                "field_id": str(record.get("field_id")),
                "longitude": longitude,
                "latitude": latitude,
            }
        )
    return pd.DataFrame(rows).sort_values("field_id").reset_index(drop=True)


def _geometry_bounds(boundaries: pd.DataFrame) -> tuple[float, float, float, float]:
    """Return the actual lon/lat extent of every field boundary geometry."""

    min_longitude = math.inf
    max_longitude = -math.inf
    min_latitude = math.inf
    max_latitude = -math.inf
    for record in boundaries.to_dict("records"):
        geometry = record.get("geometry")
        if not isinstance(geometry, dict):
            raise ValueError(f"Invalid geometry for field {record.get('field_id')!r}")
        coordinates = list(_iter_ring_coordinates(geometry))
        if not coordinates:
            raise ValueError(f"No coordinates for field {record.get('field_id')!r}")
        for longitude, latitude in coordinates:
            min_longitude = min(min_longitude, longitude)
            max_longitude = max(max_longitude, longitude)
            min_latitude = min(min_latitude, latitude)
            max_latitude = max(max_latitude, latitude)
    if not all(
        math.isfinite(value)
        for value in (min_longitude, max_longitude, min_latitude, max_latitude)
    ):
        raise ValueError("Boundaries contain no finite coordinates")
    return min_longitude, max_longitude, min_latitude, max_latitude


def map_scope(boundaries: pd.DataFrame) -> dict:
    """Return center, actual boundary bounds, and field count for the map view."""

    min_longitude, max_longitude, min_latitude, max_latitude = _geometry_bounds(
        boundaries
    )
    return {
        "field_count": len(boundaries),
        "center_latitude": (min_latitude + max_latitude) / 2.0,
        "center_longitude": (min_longitude + max_longitude) / 2.0,
        "min_latitude": min_latitude,
        "max_latitude": max_latitude,
        "min_longitude": min_longitude,
        "max_longitude": max_longitude,
    }


def _truthy(value: object) -> bool:
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    return bool(value)


def _number(value: object) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _status(available: bool) -> str:
    return "Available" if available else "Not available"


def build_field_map_features(
    boundaries: pd.DataFrame,
    coverage: pd.DataFrame | None = None,
    selected_field_id: str | None = None,
) -> dict:
    """Return an enriched FeatureCollection ready for the pydeck map layer.

    Every source feature geometry is preserved. Properties add crop display
    fields, per-field availability, map colors, and selection emphasis.
    """

    collection = boundary_feature_collection(boundaries)
    coverage_by_field: dict[str, dict] = {}
    if coverage is not None and not coverage.empty and "field_id" in coverage.columns:
        for row in coverage.to_dict("records"):
            coverage_by_field[str(row["field_id"])] = row

    selected = str(selected_field_id) if selected_field_id is not None else None
    features: list[dict] = []
    for feature in collection["features"]:
        properties = dict(feature.get("properties", {}))
        field_id = str(properties.get("field_id", ""))
        coverage_row = coverage_by_field.get(field_id, {})

        crop_2025 = str(
            coverage_row.get("crop_2025")
            or properties.get("crop")
            or "Unknown"
        )
        acres = _number(properties.get("area_acres"))
        if acres is None:
            acres = _number(coverage_row.get("acres"))
        if acres is None:
            acres = 0.0

        crop_rgb = CROP_COLOR_RGB.get(crop_2025, DEFAULT_CROP_COLOR_RGB)
        is_selected = selected is not None and field_id == selected
        fill_alpha = 245 if is_selected else 190
        line_alpha = 255 if is_selected else 235
        line_width = 3.0 if is_selected else 1.6

        soil_available = _truthy(coverage_row.get("soil", False))
        terrain_available = _truthy(coverage_row.get("terrain", False))
        ndvi_composite_available = _truthy(
            coverage_row.get("ndvi_composite", False)
        )
        ndvi_observations_available = _truthy(
            coverage_row.get("ndvi_observations", False)
        )

        properties.update(
            {
                "field_id": field_id,
                "crop_2025": crop_2025,
                "area_acres": acres,
                "area_acres_display": f"{acres:,.1f}",
                "coverage_label": str(
                    coverage_row.get("coverage_label") or "Unavailable"
                ),
                "coverage_note": str(coverage_row.get("coverage_note") or ""),
                "soil_status": _status(soil_available),
                "terrain_status": _status(terrain_available),
                "ndvi_composite_status": _status(ndvi_composite_available),
                "ndvi_observations_status": _status(ndvi_observations_available),
                "is_selected": is_selected,
                "selection_label": "Selected field" if is_selected else "",
                "fill_color": [*crop_rgb, fill_alpha],
                "line_color": [15, 23, 42, line_alpha],
                "line_width": line_width,
            }
        )
        features.append(
            {
                "type": "Feature",
                "properties": properties,
                "geometry": feature["geometry"],
            }
        )

    return {"type": "FeatureCollection", "features": features}


def _label_records(
    boundaries: pd.DataFrame,
    selected_field_id: str | None = None,
) -> tuple[list[dict], list[dict]]:
    centroids = field_centroids(boundaries)
    selected = str(selected_field_id) if selected_field_id is not None else None
    other_rows: list[dict] = []
    selected_rows: list[dict] = []
    for record in centroids.to_dict("records"):
        field_id = str(record["field_id"])
        row = {
            "field_id": field_id,
            "longitude": float(record["longitude"]),
            "latitude": float(record["latitude"]),
        }
        if selected is not None and field_id == selected:
            selected_rows.append(row)
        else:
            other_rows.append(row)
    return other_rows, selected_rows


def recommended_map_zoom(
    scope: dict,
    width_px: float = 820.0,
    height_px: float = 680.0,
    padding_factor: float = 1.08,
) -> float:
    """Estimate a zoom that fits all actual field boundaries in the viewport."""

    center_lat = float(scope.get("center_latitude", 43.2))
    lon_span = float(scope.get("max_longitude", 0.0)) - float(
        scope.get("min_longitude", 0.0)
    )
    lat_span = float(scope.get("max_latitude", 0.0)) - float(
        scope.get("min_latitude", 0.0)
    )
    lon_span = max(abs(lon_span), 0.01) * padding_factor
    lat_span = max(abs(lat_span), 0.01) * padding_factor
    cos_lat = max(math.cos(math.radians(center_lat)), 0.2)
    x_fraction = lon_span / 360.0
    y_fraction = lat_span / (360.0 * cos_lat)
    world_px_at_zoom_zero = 512.0
    viewport_fill = 0.94
    fit_x = math.log2(
        (width_px * viewport_fill)
        / max(x_fraction * world_px_at_zoom_zero, 1e-9)
    )
    fit_y = math.log2(
        (height_px * viewport_fill)
        / max(y_fraction * world_px_at_zoom_zero, 1e-9)
    )
    return round(max(8.0, min(12.5, min(fit_x, fit_y))), 2)


def _basemap_config() -> tuple[str, str]:
    """Select satellite imagery when a Mapbox key exists, else keyless CARTO."""

    if os.environ.get("MAPBOX_API_KEY") or os.environ.get("MapboxAccessToken"):
        return "mapbox", pdk.map_styles.SATELLITE
    return "carto", pdk.map_styles.ROAD


FIELD_MAP_TOOLTIP = {
    "html": (
        "<div style='font-family: system-ui, -apple-system, sans-serif; "
        "font-size: 13px; line-height: 1.45;'>"
        "<b>{field_id}</b>"
        "<br/>2025 crop: <b>{crop_2025}</b>"
        "<br/>Acreage: {area_acres_display} ac"
        "<br/>Coverage tier: {coverage_label}"
        "<br/>Soil: {soil_status}"
        "<br/>Terrain: {terrain_status}"
        "<br/>NDVI composite: {ndvi_composite_status}"
        "<br/>NDVI observations: {ndvi_observations_status}"
        "</div>"
    ),
    "style": {
        "backgroundColor": "#0f172a",
        "color": "#f8fafc",
        "fontSize": "13px",
    },
}


def build_field_map_deck(
    boundaries: pd.DataFrame,
    coverage: pd.DataFrame | None = None,
    selected_field_id: str | None = None,
    *,
    map_provider: str | None = None,
    map_style: str | None = None,
) -> pdk.Deck:
    """Build the interactive pydeck map for all farm field boundaries."""

    collection = build_field_map_features(boundaries, coverage, selected_field_id)
    scope = map_scope(boundaries)
    provider, style = (
        (map_provider, map_style)
        if map_provider is not None and map_style is not None
        else _basemap_config()
    )

    layers: list[pdk.Layer] = [
        pdk.Layer(
            "GeoJsonLayer",
            id="field-boundaries",
            data=collection,
            filled=True,
            stroked=True,
            pickable=True,
            auto_highlight=True,
            highlightColor=[255, 255, 255, 90],
            get_fill_color="properties.fill_color",
            get_line_color="properties.line_color",
            get_line_width="properties.line_width",
            line_width_units='"pixels"',
            line_width_min_pixels=1,
        )
    ]

    selected_features = [
        feature
        for feature in collection["features"]
        if feature["properties"].get("is_selected")
    ]
    if selected_features:
        selected_collection = {
            "type": "FeatureCollection",
            "features": selected_features,
        }
        layers.extend(
            [
                pdk.Layer(
                    "GeoJsonLayer",
                    id="selected-field-halo",
                    data=selected_collection,
                    filled=False,
                    stroked=True,
                    pickable=False,
                    get_line_color=[15, 23, 42, 235],
                    get_line_width=12,
                    line_width_units='"pixels"',
                    line_width_min_pixels=10,
                ),
                pdk.Layer(
                    "GeoJsonLayer",
                    id="selected-field-outline",
                    data=selected_collection,
                    filled=False,
                    stroked=True,
                    pickable=False,
                    get_line_color=[253, 224, 71, 255],
                    get_line_width=5,
                    line_width_units='"pixels"',
                    line_width_min_pixels=4,
                ),
            ]
        )

    other_labels, selected_labels = _label_records(boundaries, selected_field_id)
    if other_labels:
        layers.append(
            pdk.Layer(
                "TextLayer",
                id="field-labels",
                data=other_labels,
                get_position="[longitude, latitude]",
                get_text="field_id",
                get_size=13.5,
                get_color=[255, 255, 255, 255],
                get_text_anchor='"middle"',
                get_alignment_baseline='"center"',
                billboard=True,
                size_units='"pixels"',
                outline_color=[15, 23, 42, 255],
                outline_width=4,
                font_weight=700,
                pickable=False,
            )
        )
    if selected_labels:
        layers.append(
            pdk.Layer(
                "TextLayer",
                id="selected-field-label",
                data=selected_labels,
                get_position="[longitude, latitude]",
                get_text="field_id",
                get_size=16,
                get_color=[253, 224, 71, 255],
                get_text_anchor='"middle"',
                get_alignment_baseline='"center"',
                billboard=True,
                size_units='"pixels"',
                outline_color=[15, 23, 42, 255],
                outline_width=5,
                font_weight=800,
                pickable=False,
            )
        )

    view_state = pdk.ViewState(
        latitude=scope["center_latitude"],
        longitude=scope["center_longitude"],
        zoom=recommended_map_zoom(scope),
        pitch=0,
        bearing=0,
    )
    return pdk.Deck(
        layers=layers,
        initial_view_state=view_state,
        map_provider=provider,
        map_style=style,
        tooltip=FIELD_MAP_TOOLTIP,
    )
