"""Read-only, cached data loaders for the Row Crop Intelligence dashboard.

All loaders accept the resolved ``data-pipeline`` runtime root (the directory
containing ``growers/``, ``eda/``, and ``shared/``). They never write to the
runtime tree and they never regenerate source datasets.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import pandas as pd

from .config import CDL_YEARS, EXPECTED_FIELDS, RICH_FIELDS


class DataNotFoundError(FileNotFoundError):
    """Raised when a required runtime dataset is absent."""


class DataSchemaError(ValueError):
    """Raised when a runtime dataset does not match the expected schema."""


def _farm_root(runtime_root: Path) -> Path:
    return runtime_root / "growers" / "ia-grower" / "farms" / "iowa-demo-farm"


def _farm_tables(runtime_root: Path) -> Path:
    return _farm_root(runtime_root) / "derived" / "tables"


def _a2_tables(runtime_root: Path) -> Path:
    return runtime_root / "eda" / "assignment-2" / "tables"


def _a3_tables(runtime_root: Path) -> Path:
    return runtime_root / "eda" / "assignment-3-phase1" / "tables"


def _require_file(path: Path) -> Path:
    if not path.is_file():
        raise DataNotFoundError(f"Required dataset not found: {path}")
    return path


def _validate_columns(frame: pd.DataFrame, required: tuple[str, ...], path: Path) -> None:
    missing = sorted(set(required) - set(frame.columns))
    if missing:
        raise DataSchemaError(
            f"Dataset {path} is missing required columns: {', '.join(missing)}"
        )


def _read_csv(path: Path, required: tuple[str, ...]) -> pd.DataFrame:
    _require_file(path)
    try:
        frame = pd.read_csv(path)
    except pd.errors.EmptyDataError as exc:
        raise DataSchemaError(f"Dataset is empty: {path}") from exc

    _validate_columns(frame, required, path)
    return frame


def _empty_frame(columns: tuple[str, ...]) -> pd.DataFrame:
    return pd.DataFrame(columns=list(columns))


def _safe_table_path(root: Path, filename: str) -> Path:
    if not filename or Path(filename).name != filename or not filename.endswith(".csv"):
        raise ValueError(f"Unsafe table filename: {filename!r}")
    return _require_file(root / filename)


@lru_cache(maxsize=None)
def load_json_metadata(path: Path) -> dict | None:
    """Read an optional read-only JSON metadata/manifest file.

    Missing, unreadable, malformed, or non-object files return ``None`` so
    data-quality checks can degrade gracefully rather than break the app.
    """

    path = Path(path)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


@lru_cache(maxsize=None)
def load_farm_metadata(runtime_root: Path) -> dict:
    """Load ``farm.json`` and validate the identity fields."""

    path = _require_file(_farm_root(runtime_root) / "farm.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise DataSchemaError(f"Farm metadata must be a JSON object: {path}")

    required = ("grower_slug", "farm_slug", "display_name", "state", "country")
    missing = [key for key in required if not payload.get(key)]
    if missing:
        raise DataSchemaError(
            f"Farm metadata {path} is missing fields: {', '.join(missing)}"
        )
    return payload


@lru_cache(maxsize=None)
def load_boundaries(runtime_root: Path) -> pd.DataFrame:
    """Load the canonical 10-field boundary GeoJSON as a flat DataFrame.

    The original ``geometry`` object is retained in a ``geometry`` column so a
    later map phase can build a FeatureCollection without re-reading the file.
    """

    path = _require_file(_farm_root(runtime_root) / "boundary" / "field_boundaries.geojson")
    payload = json.loads(path.read_text(encoding="utf-8"))
    features = payload.get("features") if isinstance(payload, dict) else None
    if not isinstance(features, list) or not features:
        raise DataSchemaError(f"Boundary file has no features: {path}")

    rows: list[dict] = []
    for feature in features:
        if not isinstance(feature, dict):
            raise DataSchemaError(f"Boundary feature is not an object: {path}")
        properties = feature.get("properties")
        geometry = feature.get("geometry")
        if not isinstance(properties, dict) or not isinstance(geometry, dict):
            raise DataSchemaError(f"Boundary feature is missing properties/geometry: {path}")
        row = dict(properties)
        row["geometry"] = geometry
        rows.append(row)

    frame = pd.DataFrame(rows)
    required = ("field_id", "crop", "area_acres", "county", "state", "year")
    _validate_columns(frame, required, path)

    frame["field_id"] = frame["field_id"].astype(str)
    frame["area_acres"] = pd.to_numeric(frame["area_acres"], errors="coerce")
    if frame["field_id"].duplicated().any():
        duplicates = sorted(frame.loc[frame["field_id"].duplicated(), "field_id"].unique())
        raise DataSchemaError(f"Duplicate field IDs in {path}: {', '.join(duplicates)}")
    if frame["area_acres"].isna().any():
        raise DataSchemaError(f"Boundary file contains invalid area_acres values: {path}")

    return frame.sort_values("field_id").reset_index(drop=True)


@lru_cache(maxsize=None)
def load_weather(runtime_root: Path) -> pd.DataFrame:
    """Load the 10-field, 2021-2025 daily NASA POWER weather table."""

    path = _farm_tables(runtime_root) / "iowa_weather_2021_2025.csv"
    required = (
        "field_id",
        "date",
        "T2M",
        "T2M_MAX",
        "T2M_MIN",
        "PRECTOTCORR",
        "ALLSKY_SFC_SW_DWN",
        "RH2M",
        "WS10M",
    )
    frame = _read_csv(path, required)

    frame["field_id"] = frame["field_id"].astype(str)
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    if frame["date"].isna().any():
        raise DataSchemaError(f"Weather table contains invalid dates: {path}")
    if frame.duplicated(["field_id", "date"]).any():
        raise DataSchemaError(f"Weather table contains duplicate field/date rows: {path}")

    frame["year"] = frame["date"].dt.year
    return frame.sort_values(["field_id", "date"]).reset_index(drop=True)


@lru_cache(maxsize=None)
def load_field_weather(runtime_root: Path, field_id: str) -> pd.DataFrame:
    """Return one field's daily weather from the cached farm table."""

    frame = load_weather(runtime_root)
    return frame.loc[frame["field_id"].eq(field_id)].reset_index(drop=True)


@lru_cache(maxsize=None)
def load_cdl_history(runtime_root: Path) -> pd.DataFrame:
    """Combine the 2019-2023 CDL composition tables for all 10 fields."""

    table_dir = _farm_tables(runtime_root)
    paths = sorted(table_dir.glob("iowa_*_cdl.csv"))
    if not paths:
        raise DataNotFoundError(f"No CDL composition tables found in: {table_dir}")

    required = ("field_id", "year", "crop_code", "crop_name", "pixel_count", "pct")
    frames: list[pd.DataFrame] = []
    for path in paths:
        frame = _read_csv(path, required)
        frame["source_file"] = path.name
        frames.append(frame)

    combined = pd.concat(frames, ignore_index=True)
    combined["field_id"] = combined["field_id"].astype(str)
    combined["year"] = pd.to_numeric(combined["year"], errors="coerce")
    if combined["year"].isna().any():
        raise DataSchemaError(f"CDL tables contain invalid years in: {table_dir}")
    combined["year"] = combined["year"].astype(int)

    unexpected_years = sorted(set(combined["year"]) - set(CDL_YEARS))
    if unexpected_years:
        raise DataSchemaError(
            f"Unexpected CDL years in {table_dir}: {unexpected_years}"
        )

    return combined.sort_values(["field_id", "year", "pct"], ascending=[True, True, False]).reset_index(drop=True)


@lru_cache(maxsize=None)
def load_crop_rotation(runtime_root: Path) -> pd.DataFrame:
    """Load the 2019-2023 rotation summary and heuristic next-crop outlook."""

    path = _farm_tables(runtime_root) / "iowa_crop_rotation.csv"
    required = (
        "field_id",
        "rotation_sequence",
        "predicted_next_crop",
        "rotation_confidence",
    )
    frame = _read_csv(path, required)
    frame["field_id"] = frame["field_id"].astype(str)
    return frame.sort_values("field_id").reset_index(drop=True)


@lru_cache(maxsize=None)
def load_soil_summary(runtime_root: Path) -> pd.DataFrame:
    """Load the SSURGO summary for the three richly characterized fields."""

    path = _farm_tables(runtime_root) / "iowa_ssurgo_summary.csv"
    required = (
        "field_id",
        "avg_om_pct",
        "avg_ph",
        "total_aws_inches",
        "avg_cec",
        "avg_clay_pct",
        "avg_sand_pct",
        "dominant_soil",
        "drainage_class",
        "erosion_risk",
    )
    frame = _read_csv(path, required)
    frame["field_id"] = frame["field_id"].astype(str)
    if frame["field_id"].duplicated().any():
        raise DataSchemaError(f"Soil summary contains duplicate field IDs: {path}")
    return frame.sort_values("field_id").reset_index(drop=True)


@lru_cache(maxsize=None)
def load_soil_horizons(runtime_root: Path) -> pd.DataFrame:
    """Load the full SSURGO horizon table used for soil diagnostics."""

    path = _farm_tables(runtime_root) / "iowa_full_ssurgo.csv"
    required = (
        "field_id",
        "mukey",
        "compname",
        "comppct_r",
        "drainagecl",
        "hzdept_r",
        "hzdepb_r",
        "om_r",
        "ph1to1h2o_r",
        "awc_r",
        "claytotal_r",
        "sandtotal_r",
        "silttotal_r",
        "cec7_r",
    )
    frame = _read_csv(path, required)
    frame["field_id"] = frame["field_id"].astype(str)
    return frame.sort_values(["field_id", "mukey", "hzdept_r"]).reset_index(drop=True)


@lru_cache(maxsize=None)
def load_terrain_summary(runtime_root: Path) -> pd.DataFrame:
    """Load per-field DEM terrain summaries for fields that have them.

    Missing field terrain summaries are skipped so the dashboard can make the
    gap explicit rather than failing. Optional slope percentile columns are
    retained when present.
    """

    columns = (
        "field_id",
        "elevation_min_m",
        "elevation_max_m",
        "slope_percent_p05",
        "slope_percent_p50",
        "slope_percent_p95",
    )
    farm_root = _farm_root(runtime_root)
    required = ("elevation_min_m", "elevation_max_m", "slope_percent_p50")
    rows: list[dict] = []

    for field_id in EXPECTED_FIELDS:
        path = (
            farm_root
            / "fields"
            / field_id
            / "derived"
            / "tables"
            / "dem_terrain_summary.csv"
        )
        if not path.is_file():
            continue
        try:
            frame = pd.read_csv(path)
        except pd.errors.EmptyDataError as exc:
            raise DataSchemaError(f"Dataset is empty: {path}") from exc
        _validate_columns(frame, required, path)
        if frame.empty:
            continue
        record = frame.iloc[0].to_dict()
        row = {"field_id": field_id}
        for column in columns[1:]:
            raw = record.get(column)
            value = pd.to_numeric(pd.Series([raw]), errors="coerce").iloc[0]
            row[column] = float(value) if pd.notna(value) else float("nan")
        rows.append(row)

    if not rows:
        # Fall back to the compact farm-level terrain file if present.
        farm_path = _farm_tables(runtime_root) / "iowa_dem_summary.csv"
        if farm_path.is_file():
            frame = _read_csv(
                farm_path,
                ("field_id", "elevation_min_m", "elevation_max_m", "slope_percent_p50"),
            )
            frame["field_id"] = frame["field_id"].astype(str)
            for column in columns[1:]:
                if column in frame.columns:
                    frame[column] = pd.to_numeric(frame[column], errors="coerce")
                else:
                    frame[column] = float("nan")
            return (
                frame.loc[:, list(columns)]
                .sort_values("field_id")
                .reset_index(drop=True)
            )
        return _empty_frame(columns)

    return pd.DataFrame(rows, columns=list(columns)).sort_values("field_id").reset_index(drop=True)


@lru_cache(maxsize=None)
def load_ndvi_yearly_summary(runtime_root: Path) -> pd.DataFrame:
    """Load per-field NDVI yearly summaries for fields that have them.

    Missing field summaries are treated as unavailable rather than fatal so the
    coverage registry can show which fields lack rich NDVI data.
    """

    columns = (
        "field_id",
        "field_slug",
        "year",
        "crop_name",
        "scene_count",
        "composite_tif",
        "source_file",
    )
    rows: list[dict] = []
    farm_root = _farm_root(runtime_root)
    for field_id in EXPECTED_FIELDS:
        path = farm_root / "fields" / field_id / "derived" / "summaries" / "ndvi_yearly_summary.json"
        if not path.is_file():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        years = payload.get("years") if isinstance(payload, dict) else None
        if not isinstance(years, list):
            raise DataSchemaError(f"NDVI yearly summary has no 'years' list: {path}")
        for item in years:
            if not isinstance(item, dict):
                raise DataSchemaError(f"NDVI yearly summary item is not an object: {path}")
            row = dict(item)
            row.setdefault("field_id", field_id)
            row.setdefault("field_slug", field_id)
            row["source_file"] = str(path)
            rows.append(row)

    if not rows:
        return _empty_frame(columns)

    frame = pd.DataFrame(rows)
    _validate_columns(frame, ("field_id", "year", "crop_name", "scene_count", "composite_tif"), Path("NDVI summaries"))
    frame["field_id"] = frame["field_id"].astype(str)
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
    if frame["year"].isna().any():
        raise DataSchemaError("NDVI yearly summaries contain invalid years")
    frame["year"] = frame["year"].astype(int)
    return frame.sort_values(["field_id", "year"]).reset_index(drop=True)


@lru_cache(maxsize=None)
def load_a3_ndvi_observations(runtime_root: Path) -> pd.DataFrame:
    """Load the tidy ia-r3 NDVI observation table from Assignment #3."""

    path = _a3_tables(runtime_root) / "season_ndvi_observations.csv"
    required = (
        "scene_date",
        "year",
        "ndvi_mean",
        "valid_pixel_fraction",
        "used_in_panel",
    )
    frame = _read_csv(path, required)
    frame["scene_date"] = pd.to_datetime(frame["scene_date"], errors="coerce")
    if frame["scene_date"].isna().any():
        raise DataSchemaError(f"NDVI observations contain invalid scene dates: {path}")
    if "field_id" not in frame.columns:
        frame.insert(0, "field_id", "ia-r3")
    else:
        frame["field_id"] = frame["field_id"].fillna("ia-r3").astype(str)
    return frame.sort_values(["field_id", "scene_date"]).reset_index(drop=True)


@lru_cache(maxsize=None)
def load_a3_year_summary(runtime_root: Path) -> pd.DataFrame:
    """Load the ia-r3 season-year summary from Assignment #3."""

    path = _a3_tables(runtime_root) / "season_year_summary.csv"
    required = (
        "year",
        "crop_name",
        "precip_in_total",
        "gdd_f_season_total",
        "ndvi_observations",
        "ndvi_peak_mean",
        "ndvi_season_mean",
        "ndvi_max_gap_days",
    )
    frame = _read_csv(path, required)
    if "field_id" not in frame.columns:
        frame.insert(0, "field_id", "ia-r3")
    else:
        frame["field_id"] = frame["field_id"].fillna("ia-r3").astype(str)
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
    if frame["year"].isna().any():
        raise DataSchemaError(f"Season-year summary contains invalid years: {path}")
    frame["year"] = frame["year"].astype(int)
    return frame.sort_values(["field_id", "year"]).reset_index(drop=True)


@lru_cache(maxsize=None)
def load_a3_crop_history(runtime_root: Path) -> pd.DataFrame:
    """Load the ia-r3 2019-2025 crop history from Assignment #3."""

    path = _a3_tables(runtime_root) / "season_crop_history.csv"
    required = ("field_slug", "year", "crop_name", "purity_pct", "composition_check")
    frame = _read_csv(path, required)
    frame["field_id"] = frame["field_slug"].astype(str)
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
    if frame["year"].isna().any():
        raise DataSchemaError(f"Crop history contains invalid years: {path}")
    frame["year"] = frame["year"].astype(int)
    return frame.sort_values(["field_id", "year"]).reset_index(drop=True)


@lru_cache(maxsize=None)
def load_a3_daily_weather(runtime_root: Path) -> pd.DataFrame:
    """Load the ia-r3 Apr-Oct daily weather table from Assignment #3."""

    path = _a3_tables(runtime_root) / "season_daily_weather.csv"
    required = ("field_id", "date", "year", "precip_in", "gdd_f_daily")
    frame = _read_csv(path, required)
    frame["field_id"] = frame["field_id"].astype(str)
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    if frame["date"].isna().any():
        raise DataSchemaError(f"Season daily weather contains invalid dates: {path}")
    return frame.sort_values(["field_id", "date"]).reset_index(drop=True)


@lru_cache(maxsize=None)
def load_a2_weather_seasonal(runtime_root: Path) -> pd.DataFrame:
    """Load the Assignment #2 seasonal weather metrics for 30 fields."""

    path = _a2_tables(runtime_root) / "weather_seasonal_metrics.csv"
    required = ("field_id", "grower", "year", "precip_in", "gdd_f")
    frame = _read_csv(path, required)
    frame["field_id"] = frame["field_id"].astype(str)
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
    if frame["year"].isna().any():
        raise DataSchemaError(f"Seasonal weather metrics contain invalid years: {path}")
    frame["year"] = frame["year"].astype(int)
    return frame.sort_values(["field_id", "year"]).reset_index(drop=True)


@lru_cache(maxsize=None)
def load_a2_cdl_primary_crop(runtime_root: Path) -> pd.DataFrame:
    """Load the Assignment #2 CDL primary-crop and purity table."""

    path = _a2_tables(runtime_root) / "cdl_primary_crop.csv"
    required = ("grower", "field_id", "year", "primary_crop", "purity")
    frame = _read_csv(path, required)
    frame["field_id"] = frame["field_id"].astype(str)
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
    if frame["year"].isna().any():
        raise DataSchemaError(f"CDL primary-crop table contains invalid years: {path}")
    frame["year"] = frame["year"].astype(int)
    return frame.sort_values(["field_id", "year"]).reset_index(drop=True)


@lru_cache(maxsize=None)
def load_a2_map_field_index(runtime_root: Path) -> pd.DataFrame:
    """Load the Assignment #2 map field index for cross-grower context."""

    path = _a2_tables(runtime_root) / "map_field_index.csv"
    required = ("field_id", "grower", "county", "area_ac")
    frame = _read_csv(path, required)
    frame["field_id"] = frame["field_id"].astype(str)
    return frame.sort_values(["grower", "field_id"]).reset_index(drop=True)


@lru_cache(maxsize=None)
def load_a2_table(runtime_root: Path, filename: str) -> pd.DataFrame:
    """Load a named Assignment #2 table with path-traversal protection."""

    path = _safe_table_path(_a2_tables(runtime_root), filename)
    return pd.read_csv(path)


@lru_cache(maxsize=None)
def load_a3_table(runtime_root: Path, filename: str) -> pd.DataFrame:
    """Load a named Assignment #3 phase-1 table with traversal protection."""

    path = _safe_table_path(_a3_tables(runtime_root), filename)
    return pd.read_csv(path)


def clear_caches() -> None:
    """Clear loader caches (used by tests and after runtime data changes)."""

    for loader in (
        load_json_metadata,
        load_farm_metadata,
        load_boundaries,
        load_weather,
        load_field_weather,
        load_cdl_history,
        load_crop_rotation,
        load_soil_summary,
        load_soil_horizons,
        load_terrain_summary,
        load_ndvi_yearly_summary,
        load_a3_ndvi_observations,
        load_a3_year_summary,
        load_a3_crop_history,
        load_a3_daily_weather,
        load_a2_weather_seasonal,
        load_a2_cdl_primary_crop,
        load_a2_map_field_index,
        load_a2_table,
        load_a3_table,
    ):
        loader.cache_clear()
