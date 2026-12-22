"""Coverage registry, farm-level summary metrics, and dataset inventory."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .config import EXPECTED_FIELDS
from .data import (
    DataNotFoundError,
    DataSchemaError,
    load_a2_cdl_primary_crop,
    load_a2_map_field_index,
    load_a2_weather_seasonal,
    load_a3_ndvi_observations,
    load_a3_year_summary,
    load_boundaries,
    load_cdl_history,
    load_crop_rotation,
    load_ndvi_yearly_summary,
    load_soil_summary,
    load_weather,
)

COVERAGE_COLUMNS = (
    "field_id",
    "acres",
    "crop_2025",
    "boundary",
    "weather",
    "cdl",
    "soil",
    "terrain",
    "ndvi_composite",
    "ndvi_observations",
    "rich_analytics",
    "coverage_label",
    "coverage_note",
)

BOOL_COVERAGE_COLUMNS = (
    "boundary",
    "weather",
    "cdl",
    "soil",
    "terrain",
    "ndvi_composite",
    "ndvi_observations",
    "rich_analytics",
)


SEASON_START_MONTH = 4
SEASON_END_MONTH = 10
MM_PER_INCH = 25.4
GDD_BASE_C = 10.0
GDD_CAP_C = 30.0


@dataclass(frozen=True)
class FarmSummary:
    total_fields: int
    total_acres: float
    crop_mix: dict[str, float]
    rich_fields: int
    soil_fields: int
    weather_years: tuple[int, ...]
    avg_om_pct: float | None
    avg_ph: float | None
    avg_aws_inches: float | None


@dataclass(frozen=True)
class FarmOverview:
    total_fields: int
    total_acres: float
    crop_acres: dict[str, float]
    crop_fields: dict[str, int]
    soil_fields: int
    soil_acres: float
    soil_share_pct: float
    rich_fields: int
    weather_years: tuple[int, ...]


@dataclass(frozen=True)
class FieldDetail:
    field_id: str
    acres: float
    crop_2025: str
    coverage_label: str
    coverage_note: str
    soil_available: bool
    terrain_available: bool
    ndvi_composite_available: bool
    ndvi_observations_available: bool
    rich_analytics: bool
    soil_om_pct: float | None = None
    soil_ph: float | None = None
    soil_aws_inches: float | None = None
    terrain_elevation_min_m: float | None = None
    terrain_elevation_max_m: float | None = None
    terrain_slope_p50_pct: float | None = None


@dataclass(frozen=True)
class SelectedSeasonSummary:
    field_id: str
    year: int
    weather_days: int
    precipitation_in: float | None
    gdd_f: float | None
    mean_temp_f: float | None
    max_temp_f: float | None
    min_temp_f: float | None
    ndvi_composite_available: bool
    ndvi_scene_count: int | None
    ndvi_crop_name: str | None


def _farm_root(runtime_root: Path) -> Path:
    return runtime_root / "growers" / "ia-grower" / "farms" / "iowa-demo-farm"


def _farm_tables(runtime_root: Path) -> Path:
    return _farm_root(runtime_root) / "derived" / "tables"


def _a2_tables(runtime_root: Path) -> Path:
    return runtime_root / "eda" / "assignment-2" / "tables"


def _a3_tables(runtime_root: Path) -> Path:
    return runtime_root / "eda" / "assignment-3-phase1" / "tables"


def build_coverage_registry(runtime_root: Path) -> pd.DataFrame:
    """Build the per-field availability registry used by the landing page.

    Boundary, weather, and CDL are expected for all 10 fields. Soil, terrain,
    and NDVI composites are expected only for ia-r1 through ia-r3. Tidy NDVI
    observations are expected only for ia-r3.
    """

    boundaries = load_boundaries(runtime_root)
    weather = load_weather(runtime_root)
    cdl = load_cdl_history(runtime_root)

    boundary_fields = set(boundaries["field_id"])
    weather_fields = set(weather["field_id"])
    cdl_fields = set(cdl["field_id"])

    soil_fields: set[str] = set()
    soil_path = _farm_tables(runtime_root) / "iowa_ssurgo_summary.csv"
    if soil_path.is_file():
        soil_fields = set(load_soil_summary(runtime_root)["field_id"])

    terrain_fields = {
        field_id
        for field_id in EXPECTED_FIELDS
        if (_farm_root(runtime_root) / "fields" / field_id / "derived" / "tables" / "dem_terrain_summary.csv").is_file()
    }

    ndvi_fields: set[str] = set()
    ndvi_summary = load_ndvi_yearly_summary(runtime_root)
    if not ndvi_summary.empty:
        ndvi_fields = set(ndvi_summary["field_id"])

    observation_fields: set[str] = set()
    observation_path = _a3_tables(runtime_root) / "season_ndvi_observations.csv"
    if observation_path.is_file():
        observation_fields = set(load_a3_ndvi_observations(runtime_root)["field_id"])

    boundary_by_field = boundaries.set_index("field_id").to_dict("index")
    rows: list[dict] = []
    for field_id in EXPECTED_FIELDS:
        boundary = boundary_by_field.get(field_id, {})
        has_boundary = field_id in boundary_fields
        has_weather = field_id in weather_fields
        has_cdl = field_id in cdl_fields
        has_soil = field_id in soil_fields
        has_terrain = field_id in terrain_fields
        has_ndvi = field_id in ndvi_fields
        has_observations = field_id in observation_fields
        rich = has_soil and has_terrain and has_ndvi

        if rich and has_observations:
            label = "Rich + observations"
            note = "Soil, terrain, NDVI composites, and tidy NDVI observations available"
        elif rich:
            label = "Rich"
            note = "Soil, terrain, and NDVI composites available; no tidy NDVI observations"
        elif has_boundary and has_weather and has_cdl:
            label = "Core"
            note = "Boundary, weather, and CDL available; rich soil/terrain/NDVI layers unavailable"
        elif has_boundary or has_weather or has_cdl:
            label = "Partial"
            note = "Only part of the core boundary/weather/CDL data is available"
        else:
            label = "Unavailable"
            note = "No core datasets available"

        rows.append(
            {
                "field_id": field_id,
                "acres": boundary.get("area_acres"),
                "crop_2025": boundary.get("crop"),
                "boundary": has_boundary,
                "weather": has_weather,
                "cdl": has_cdl,
                "soil": has_soil,
                "terrain": has_terrain,
                "ndvi_composite": has_ndvi,
                "ndvi_observations": has_observations,
                "rich_analytics": rich,
                "coverage_label": label,
                "coverage_note": note,
            }
        )

    return pd.DataFrame(rows, columns=list(COVERAGE_COLUMNS))


def build_farm_summary(
    boundaries: pd.DataFrame,
    soil: pd.DataFrame,
    weather: pd.DataFrame,
    coverage: pd.DataFrame,
) -> FarmSummary:
    """Compute the landing-page KPIs from already-loaded frames."""

    acres = pd.Series(dtype="float64")
    if not coverage.empty:
        acres = pd.to_numeric(coverage["acres"], errors="coerce").fillna(0.0)
    crop_mix = {
        str(crop): float(acres_for_crop)
        for crop, acres_for_crop in boundaries.groupby("crop")["area_acres"].sum().items()
    }

    weather_years: tuple[int, ...] = ()
    if "year" in weather.columns and not weather.empty:
        weather_years = tuple(sorted({int(year) for year in weather["year"].dropna()}))

    def _mean(frame: pd.DataFrame, column: str) -> float | None:
        if frame.empty or column not in frame.columns:
            return None
        values = pd.to_numeric(frame[column], errors="coerce").dropna()
        return float(values.mean()) if not values.empty else None

    return FarmSummary(
        total_fields=len(coverage) if not coverage.empty else len(boundaries),
        total_acres=float(acres.sum()),
        crop_mix=crop_mix,
        rich_fields=int(coverage["rich_analytics"].sum()) if not coverage.empty else 0,
        soil_fields=int(coverage["soil"].sum()) if not coverage.empty else 0,
        weather_years=weather_years,
        avg_om_pct=_mean(soil, "avg_om_pct"),
        avg_ph=_mean(soil, "avg_ph"),
        avg_aws_inches=_mean(soil, "total_aws_inches"),
    )


def _as_bool(value: object) -> bool:
    if pd.isna(value):
        return False
    return bool(value)


def build_farm_overview(
    boundaries: pd.DataFrame,
    coverage: pd.DataFrame,
    weather: pd.DataFrame,
) -> FarmOverview:
    """Compute the Phase 2 overview KPIs from loaded runtime frames."""

    total_fields = int(boundaries["field_id"].nunique()) if not boundaries.empty else 0
    boundary_acres = (
        pd.to_numeric(boundaries["area_acres"], errors="coerce").fillna(0.0)
        if "area_acres" in boundaries.columns
        else pd.Series(dtype="float64")
    )
    total_acres = float(boundary_acres.sum()) if not boundaries.empty else 0.0

    crop_acres: dict[str, float] = {}
    crop_fields: dict[str, int] = {}
    if not boundaries.empty and {"crop", "field_id", "area_acres"}.issubset(boundaries.columns):
        crop_frame = boundaries[["field_id", "crop", "area_acres"]].copy()
        crop_frame["crop"] = crop_frame["crop"].fillna("Unknown").astype(str)
        crop_frame["area_acres"] = pd.to_numeric(
            crop_frame["area_acres"], errors="coerce"
        ).fillna(0.0)
        for crop, group in crop_frame.groupby("crop", sort=True):
            crop_acres[str(crop)] = float(group["area_acres"].sum())
            crop_fields[str(crop)] = int(group["field_id"].nunique())

    soil_fields = 0
    soil_acres = 0.0
    rich_fields = 0
    if not coverage.empty:
        soil_mask = coverage["soil"].map(_as_bool)
        soil_fields = int(soil_mask.sum())
        soil_acres = float(
            pd.to_numeric(
                coverage.loc[soil_mask, "acres"], errors="coerce"
            ).fillna(0.0).sum()
        )
        rich_fields = int(coverage["rich_analytics"].map(_as_bool).sum())
    soil_share_pct = (soil_acres / total_acres * 100.0) if total_acres > 0 else 0.0

    weather_years: tuple[int, ...] = ()
    if "year" in weather.columns and not weather.empty:
        year_values = pd.to_numeric(weather["year"], errors="coerce").dropna()
        weather_years = tuple(sorted({int(year) for year in year_values}))

    return FarmOverview(
        total_fields=total_fields,
        total_acres=total_acres,
        crop_acres=crop_acres,
        crop_fields=crop_fields,
        soil_fields=soil_fields,
        soil_acres=soil_acres,
        soil_share_pct=soil_share_pct,
        rich_fields=rich_fields,
        weather_years=weather_years,
    )


def _field_numeric(
    frame: pd.DataFrame | None,
    field_id: str,
    column: str,
) -> float | None:
    if frame is None or frame.empty or "field_id" not in frame.columns:
        return None
    if column not in frame.columns:
        return None
    match = frame.loc[frame["field_id"].astype(str).eq(str(field_id))]
    if match.empty:
        return None
    value = pd.to_numeric(pd.Series([match.iloc[0][column]]), errors="coerce").iloc[0]
    return None if pd.isna(value) else float(value)


def build_field_detail(
    boundaries: pd.DataFrame,
    coverage: pd.DataFrame,
    field_id: str,
    soil: pd.DataFrame | None = None,
    terrain: pd.DataFrame | None = None,
) -> FieldDetail:
    """Return field-specific overview, coverage, and available measurements.

    Soil and terrain values are returned only when the requested field has its
    own row; no farm-level average is substituted for a missing field.
    """

    boundary_match = boundaries.loc[boundaries["field_id"].eq(field_id)]
    coverage_match = coverage.loc[coverage["field_id"].eq(field_id)]
    if boundary_match.empty or coverage_match.empty:
        raise ValueError(f"Unknown field_id: {field_id!r}")

    boundary_row = boundary_match.iloc[0]
    coverage_row = coverage_match.iloc[0]
    soil_available = _as_bool(coverage_row.get("soil", False))
    terrain_available = _as_bool(coverage_row.get("terrain", False))

    return FieldDetail(
        field_id=str(field_id),
        acres=float(boundary_row["area_acres"]),
        crop_2025=str(coverage_row.get("crop_2025", boundary_row.get("crop", "Unknown"))),
        coverage_label=str(coverage_row.get("coverage_label", "Unavailable")),
        coverage_note=str(coverage_row.get("coverage_note", "")),
        soil_available=soil_available,
        terrain_available=terrain_available,
        ndvi_composite_available=_as_bool(coverage_row.get("ndvi_composite", False)),
        ndvi_observations_available=_as_bool(
            coverage_row.get("ndvi_observations", False)
        ),
        rich_analytics=_as_bool(coverage_row.get("rich_analytics", False)),
        soil_om_pct=(
            _field_numeric(soil, field_id, "avg_om_pct") if soil_available else None
        ),
        soil_ph=_field_numeric(soil, field_id, "avg_ph") if soil_available else None,
        soil_aws_inches=(
            _field_numeric(soil, field_id, "total_aws_inches") if soil_available else None
        ),
        terrain_elevation_min_m=(
            _field_numeric(terrain, field_id, "elevation_min_m")
            if terrain_available
            else None
        ),
        terrain_elevation_max_m=(
            _field_numeric(terrain, field_id, "elevation_max_m")
            if terrain_available
            else None
        ),
        terrain_slope_p50_pct=(
            _field_numeric(terrain, field_id, "slope_percent_p50")
            if terrain_available
            else None
        ),
    )


def build_selected_season_summary(
    weather: pd.DataFrame,
    ndvi_yearly: pd.DataFrame,
    field_id: str,
    year: int,
) -> SelectedSeasonSummary:
    """Compute field-and-year environmental metrics without substituting averages."""

    season = pd.DataFrame(columns=weather.columns)
    if not weather.empty and {"field_id", "date"}.issubset(weather.columns):
        dates = pd.to_datetime(weather["date"], errors="coerce")
        mask = (
            weather["field_id"].astype(str).eq(field_id)
            & dates.dt.year.eq(int(year))
            & dates.dt.month.between(SEASON_START_MONTH, SEASON_END_MONTH)
        )
        season = weather.loc[mask].copy()

    weather_days = int(len(season))
    precipitation_in: float | None = None
    gdd_f: float | None = None
    mean_temp_f: float | None = None
    max_temp_f: float | None = None
    min_temp_f: float | None = None

    if weather_days:
        if "PRECTOTCORR" in season.columns:
            precip_mm = pd.to_numeric(season["PRECTOTCORR"], errors="coerce").dropna()
            if not precip_mm.empty:
                precipitation_in = float(precip_mm.sum() / MM_PER_INCH)

        if "T2M" in season.columns:
            temp_c = pd.to_numeric(season["T2M"], errors="coerce").dropna()
            if not temp_c.empty:
                mean_temp_f = float(temp_c.mean() * 9.0 / 5.0 + 32.0)

        if "T2M_MAX" in season.columns:
            tmax = pd.to_numeric(season["T2M_MAX"], errors="coerce")
            valid_max = tmax.dropna()
            if not valid_max.empty:
                max_temp_f = float(valid_max.max() * 9.0 / 5.0 + 32.0)
        else:
            tmax = pd.Series(index=season.index, dtype="float64")

        if "T2M_MIN" in season.columns:
            tmin = pd.to_numeric(season["T2M_MIN"], errors="coerce")
            valid_min = tmin.dropna()
            if not valid_min.empty:
                min_temp_f = float(valid_min.min() * 9.0 / 5.0 + 32.0)
        else:
            tmin = pd.Series(index=season.index, dtype="float64")

        # Capped base-10 degC GDD, matching the Assignment #2/#3 convention.
        tmax_capped = tmax.clip(upper=GDD_CAP_C)
        gdd_c = ((tmax_capped + tmin) / 2.0 - GDD_BASE_C).clip(lower=0.0)
        if gdd_c.notna().any():
            gdd_f = float(gdd_c.dropna().sum() * 9.0 / 5.0)

    ndvi_composite_available = False
    ndvi_scene_count: int | None = None
    ndvi_crop_name: str | None = None
    if (
        not ndvi_yearly.empty
        and {"field_id", "year"}.issubset(ndvi_yearly.columns)
    ):
        ndvi_match = ndvi_yearly.loc[
            ndvi_yearly["field_id"].astype(str).eq(field_id)
            & pd.to_numeric(ndvi_yearly["year"], errors="coerce").eq(int(year))
        ]
        if not ndvi_match.empty:
            ndvi_composite_available = True
            if "scene_count" in ndvi_match.columns:
                scenes = pd.to_numeric(
                    ndvi_match["scene_count"], errors="coerce"
                ).dropna()
                if not scenes.empty:
                    ndvi_scene_count = int(scenes.sum())
            if "crop_name" in ndvi_match.columns:
                crop_value = ndvi_match.iloc[0]["crop_name"]
                if pd.notna(crop_value) and str(crop_value).strip():
                    ndvi_crop_name = str(crop_value)

    return SelectedSeasonSummary(
        field_id=field_id,
        year=int(year),
        weather_days=weather_days,
        precipitation_in=precipitation_in,
        gdd_f=gdd_f,
        mean_temp_f=mean_temp_f,
        max_temp_f=max_temp_f,
        min_temp_f=min_temp_f,
        ndvi_composite_available=ndvi_composite_available,
        ndvi_scene_count=ndvi_scene_count,
        ndvi_crop_name=ndvi_crop_name,
    )


def _format_years(series: pd.Series | None) -> str:
    if series is None:
        return "—"
    values = sorted({int(value) for value in series.dropna()})
    if not values:
        return "—"
    if len(values) == 1:
        return str(values[0])
    if values == list(range(values[0], values[-1] + 1)):
        return f"{values[0]}–{values[-1]}"
    return ", ".join(str(value) for value in values)


def _display_path(path: Path, runtime_root: Path) -> str:
    try:
        return str(path.relative_to(runtime_root))
    except ValueError:
        return str(path)


def _inventory_row(
    *,
    dataset: str,
    path: Path,
    runtime_root: Path,
    loader,
    fields_column: str = "field_id",
    years_column: str | None = "year",
) -> dict:
    try:
        frame = loader()
    except DataNotFoundError:
        return {
            "dataset": dataset,
            "status": "Not available",
            "rows": 0,
            "fields": "—",
            "years": "—",
            "path": _display_path(path, runtime_root),
        }
    except (DataSchemaError, OSError) as exc:
        return {
            "dataset": dataset,
            "status": "Schema error",
            "rows": 0,
            "fields": "—",
            "years": "—",
            "path": _display_path(path, runtime_root),
            "note": str(exc)[:160],
        }

    fields = "—"
    if fields_column in frame.columns:
        fields = int(frame[fields_column].nunique())
    years = _format_years(frame[years_column]) if years_column and years_column in frame.columns else "—"
    return {
        "dataset": dataset,
        "status": "Available" if not frame.empty else "Empty",
        "rows": len(frame),
        "fields": fields,
        "years": years,
        "path": _display_path(path, runtime_root),
    }


def build_dataset_inventory(runtime_root: Path) -> pd.DataFrame:
    """Summarize the datasets that feed the application."""

    farm_root = _farm_root(runtime_root)
    farm_tables = _farm_tables(runtime_root)
    a2_tables = _a2_tables(runtime_root)
    a3_tables = _a3_tables(runtime_root)

    rows = [
        _inventory_row(
            dataset="Field boundaries",
            path=farm_root / "boundary" / "field_boundaries.geojson",
            runtime_root=runtime_root,
            loader=lambda: load_boundaries(runtime_root),
        ),
        _inventory_row(
            dataset="Daily weather (2021–2025)",
            path=farm_tables / "iowa_weather_2021_2025.csv",
            runtime_root=runtime_root,
            loader=lambda: load_weather(runtime_root),
        ),
        _inventory_row(
            dataset="CDL composition (2019–2023)",
            path=farm_tables / "iowa_2019_cdl.csv",
            runtime_root=runtime_root,
            loader=lambda: load_cdl_history(runtime_root),
        ),
        _inventory_row(
            dataset="Crop rotation summary",
            path=farm_tables / "iowa_crop_rotation.csv",
            runtime_root=runtime_root,
            loader=lambda: load_crop_rotation(runtime_root),
            years_column=None,
        ),
        _inventory_row(
            dataset="Soil summary",
            path=farm_tables / "iowa_ssurgo_summary.csv",
            runtime_root=runtime_root,
            loader=lambda: load_soil_summary(runtime_root),
            years_column=None,
        ),
        _inventory_row(
            dataset="NDVI yearly summaries",
            path=farm_root / "fields",
            runtime_root=runtime_root,
            loader=lambda: load_ndvi_yearly_summary(runtime_root),
        ),
        _inventory_row(
            dataset="Assignment #3 NDVI observations",
            path=a3_tables / "season_ndvi_observations.csv",
            runtime_root=runtime_root,
            loader=lambda: load_a3_ndvi_observations(runtime_root),
        ),
        _inventory_row(
            dataset="Assignment #3 season-year summary",
            path=a3_tables / "season_year_summary.csv",
            runtime_root=runtime_root,
            loader=lambda: load_a3_year_summary(runtime_root),
        ),
        _inventory_row(
            dataset="Assignment #2 seasonal weather",
            path=a2_tables / "weather_seasonal_metrics.csv",
            runtime_root=runtime_root,
            loader=lambda: load_a2_weather_seasonal(runtime_root),
        ),
        _inventory_row(
            dataset="Assignment #2 CDL primary crop",
            path=a2_tables / "cdl_primary_crop.csv",
            runtime_root=runtime_root,
            loader=lambda: load_a2_cdl_primary_crop(runtime_root),
        ),
        _inventory_row(
            dataset="Assignment #2 map field index",
            path=a2_tables / "map_field_index.csv",
            runtime_root=runtime_root,
            loader=lambda: load_a2_map_field_index(runtime_root),
            years_column=None,
        ),
    ]

    return pd.DataFrame(rows)
