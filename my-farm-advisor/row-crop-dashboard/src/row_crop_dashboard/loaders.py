"""Read-only loaders and source validation for the integrated data model."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd

from .config import DashboardConfig, natural_sort_key
from .dependencies import (
    BAND_SPECS,
    DEFAULT_BANDS,
    DEFAULT_DEPTH_INTERVALS,
    InputValidationError,
    load_field_boundary,
)
from .provenance import relative_to_runtime


@dataclass(frozen=True)
class FieldPaths:
    field_slug: str
    field_dir: Path
    field_json: Path
    boundary: Path
    weather: Path
    ssurgo_geojson: Path
    sentinel_manifest: Path
    landsat_manifest: Path
    ndvi_join: Path
    ndvi_yearly_summary: Path
    ndvi_card_summary: Path
    ndvi_composite_dir: Path


def load_farm_metadata(config: DashboardConfig) -> dict[str, Any]:
    if not config.farm_json_path.is_file():
        raise InputValidationError(f"Farm metadata not found: {config.farm_json_path}")
    try:
        meta = json.loads(config.farm_json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputValidationError(f"Invalid farm metadata JSON: {config.farm_json_path}") from exc
    if meta.get("grower_slug") != config.grower_slug:
        raise InputValidationError(
            f"farm.json grower_slug {meta.get('grower_slug')!r} does not match {config.grower_slug!r}"
        )
    if meta.get("farm_slug") != config.farm_slug:
        raise InputValidationError(
            f"farm.json farm_slug {meta.get('farm_slug')!r} does not match {config.farm_slug!r}"
        )
    return meta


def load_field_metadata(config: DashboardConfig, field_slug: str) -> dict[str, Any]:
    path = config.fields_root / field_slug / "field.json"
    if not path.is_file():
        raise InputValidationError(f"Field metadata not found: {path}")
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputValidationError(f"Invalid field metadata JSON: {path}") from exc
    expected = {
        "grower_slug": config.grower_slug,
        "farm_slug": config.farm_slug,
        "field_slug": field_slug,
    }
    for key, value in expected.items():
        if meta.get(key) != value:
            raise InputValidationError(
                f"Field metadata {path} has {key}={meta.get(key)!r}, expected {value!r}"
            )
    if not str(meta.get("field_id", "")).strip():
        raise InputValidationError(f"Field metadata {path} has no field_id")
    return meta


def _resolve_field_relative(field_dir: Path, relative: str, label: str) -> Path:
    candidate = (field_dir / relative).resolve(strict=False)
    try:
        candidate.relative_to(field_dir.resolve(strict=False))
    except ValueError as exc:
        raise InputValidationError(
            f"{label} resolves outside field directory {field_dir}: {relative!r}"
        ) from exc
    return candidate


def resolve_field_paths(
    config: DashboardConfig,
    field_slug: str,
    meta: dict[str, Any] | None = None,
) -> FieldPaths:
    meta = meta or load_field_metadata(config, field_slug)
    field_dir = config.fields_root / field_slug
    boundary = _resolve_field_relative(
        field_dir, str(meta.get("boundary_file", "boundary/field_boundary.geojson")), "boundary_file"
    )
    weather = _resolve_field_relative(
        field_dir, str(meta.get("weather_file", "weather/daily_weather.csv")), "weather_file"
    )
    ssurgo_geojson = _resolve_field_relative(
        field_dir, str(meta.get("soil_file", "soil/ssurgo_soil_types.geojson")), "soil_file"
    )
    satellite_dir = _resolve_field_relative(
        field_dir, str(meta.get("satellite_dir", "satellite/")), "satellite_dir"
    )
    paths = FieldPaths(
        field_slug=field_slug,
        field_dir=field_dir,
        field_json=field_dir / "field.json",
        boundary=boundary,
        weather=weather,
        ssurgo_geojson=ssurgo_geojson,
        sentinel_manifest=satellite_dir / "sentinel" / "manifest.json",
        landsat_manifest=satellite_dir / "landsat" / "manifest.json",
        ndvi_join=field_dir / "derived" / "tables" / "ndvi_year_crop_join.csv",
        ndvi_yearly_summary=field_dir / "derived" / "summaries" / "ndvi_yearly_summary.json",
        ndvi_card_summary=field_dir / "derived" / "summaries" / "ndvi_card_summary.json",
        ndvi_composite_dir=field_dir / "derived" / "features",
    )
    required = {
        "boundary": paths.boundary,
        "weather": paths.weather,
        "ssurgo_geojson": paths.ssurgo_geojson,
        "sentinel_manifest": paths.sentinel_manifest,
        "landsat_manifest": paths.landsat_manifest,
        "ndvi_join": paths.ndvi_join,
    }
    missing = [f"{label}={path}" for label, path in required.items() if not path.is_file()]
    if missing:
        raise InputValidationError(
            f"Field {field_slug} is missing required inputs: {missing}"
        )
    return paths


def load_boundaries(
    config: DashboardConfig,
    fields: list[str],
) -> tuple[gpd.GeoDataFrame, dict[str, dict[str, Any]]]:
    """Load and validate farm and per-field boundaries with pyogrio."""
    farm_boundary_path = config.farm_root / "boundary" / "field_boundaries.geojson"
    if not farm_boundary_path.is_file():
        raise InputValidationError(f"Farm boundary file not found: {farm_boundary_path}")
    farm = gpd.read_file(farm_boundary_path, engine="pyogrio")
    if farm.empty:
        raise InputValidationError(f"Farm boundary file is empty: {farm_boundary_path}")
    if farm.crs is None or farm.crs.to_epsg() != 4326:
        raise InputValidationError(
            f"Farm boundary CRS must be EPSG:4326, got {farm.crs}"
        )
    required_cols = {
        "field_id",
        "country",
        "state",
        "county_name",
        "county_fips",
        "state_fips",
        "year",
        "area_ha_est",
        "area_acres",
        "source",
        "csb_id",
        "geometry",
    }
    missing_cols = required_cols - set(farm.columns)
    if missing_cols:
        raise InputValidationError(
            f"Farm boundary file missing columns: {sorted(missing_cols)}"
        )
    farm["field_id"] = farm["field_id"].astype(str)
    if len(farm) != len(fields) or farm["field_id"].duplicated().any():
        raise InputValidationError(
            f"Farm boundary must contain {len(fields)} unique fields, found {len(farm)} rows"
        )
    if set(farm["field_id"]) != set(fields):
        raise InputValidationError(
            "Farm boundary field_ids do not match discovered fields: "
            f"{sorted(farm['field_id'].tolist())} vs {sorted(fields)}"
        )
    if not bool(farm.geometry.is_valid.all()):
        raise InputValidationError("Farm boundary contains invalid geometries")
    if bool(farm.geometry.is_empty.any()) or bool(farm.geometry.isna().any()):
        raise InputValidationError("Farm boundary contains empty or missing geometries")
    invalid_types = set(farm.geometry.geom_type) - {"Polygon", "MultiPolygon"}
    if invalid_types:
        raise InputValidationError(
            f"Farm boundary contains unsupported geometry types: {sorted(invalid_types)}"
        )

    boundary_meta: dict[str, dict[str, Any]] = {}
    farm = farm.set_index("field_id", drop=False)
    for field_slug in sorted(fields, key=natural_sort_key):
        paths = resolve_field_paths(config, field_slug)
        per_field = load_field_boundary(paths.boundary, field_slug)
        if len(per_field) != 1:
            raise InputValidationError(
                f"Per-field boundary {paths.boundary} must have exactly 1 feature, got {len(per_field)}"
            )
        if per_field.crs is None or per_field.crs.to_epsg() != 4326:
            raise InputValidationError(
                f"Per-field boundary CRS must be EPSG:4326: {paths.boundary}"
            )
        if not bool(per_field.geometry.iloc[0].equals(farm.loc[field_slug].geometry)):
            raise InputValidationError(
                f"Per-field boundary geometry differs from farm boundary for {field_slug}"
            )
        boundary_meta[field_slug] = {
            "farm_boundary_path": relative_to_runtime(farm_boundary_path, config.runtime_base),
            "field_boundary_path": relative_to_runtime(paths.boundary, config.runtime_base),
        }
    return farm.reset_index(drop=True), boundary_meta


def load_sensor_manifest(
    config: DashboardConfig,
    field_slug: str,
    sensor: str,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    if sensor not in {"sentinel", "landsat"}:
        raise InputValidationError(f"Unsupported sensor: {sensor}")
    paths = resolve_field_paths(config, field_slug)
    path = manifest_path or (
        paths.sentinel_manifest if sensor == "sentinel" else paths.landsat_manifest
    )
    if not path.is_file():
        raise InputValidationError(f"{sensor} manifest not found: {path}")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputValidationError(f"Invalid {sensor} manifest JSON: {path}") from exc
    expected = {
        "dataset_name": sensor,
        "field_id": field_slug,
        "field_slug": field_slug,
        "grower_slug": config.grower_slug,
        "farm_slug": config.farm_slug,
    }
    for key, value in expected.items():
        if manifest.get(key) != value:
            raise InputValidationError(
                f"{sensor} manifest {path} has {key}={manifest.get(key)!r}, expected {value!r}"
            )
    years = manifest.get("years")
    if not isinstance(years, list):
        raise InputValidationError(f"{sensor} manifest {path} has no years list")
    by_year = {int(item.get("year")): item for item in years if item.get("year") is not None}
    if set(by_year) != set(config.years) or len(by_year) != len(years):
        raise InputValidationError(
            f"{sensor} manifest {path} years {sorted(by_year)} do not match configured {list(config.years)}"
        )
    for year in config.years:
        entry = by_year[year]
        scenes = entry.get("scenes") or []
        if not scenes:
            raise InputValidationError(
                f"{sensor} manifest {path} has no scenes for {year}"
            )
        if int(entry.get("scene_count", -1)) != len(scenes):
            raise InputValidationError(
                f"{sensor} manifest {path} year {year} scene_count does not match scenes"
            )
        dates = [str(scene.get("scene_date")) for scene in scenes]
        if len(set(dates)) != len(dates):
            raise InputValidationError(
                f"{sensor} manifest {path} year {year} has duplicate scene dates"
            )
        for date_str in dates:
            try:
                pd.Timestamp(date_str)
            except (TypeError, ValueError) as exc:
                raise InputValidationError(
                    f"{sensor} manifest {path} has invalid scene date {date_str!r}"
                ) from exc
        months = sorted({pd.Timestamp(date_str).month for date_str in dates})
        coverage_months = sorted(int(month) for month in entry.get("coverage_months", []))
        if coverage_months != months:
            raise InputValidationError(
                f"{sensor} manifest {path} year {year} coverage_months {coverage_months} "
                f"do not match scene months {months}"
            )
        missing_months = sorted(int(month) for month in entry.get("missing_months", []))
        if set(coverage_months) & set(missing_months):
            raise InputValidationError(
                f"{sensor} manifest {path} year {year} has months both present and missing"
            )
        for scene in scenes:
            if not scene.get("ndvi_tif"):
                raise InputValidationError(
                    f"{sensor} manifest {path} year {year} scene missing ndvi_tif"
                )
            tif = Path(str(scene["ndvi_tif"]))
            tif_path = tif if tif.is_absolute() else config.runtime_base / tif
            if not tif_path.is_file():
                raise InputValidationError(
                    f"{sensor} NDVI GeoTIFF not found for {field_slug} {year}: {tif_path}"
                )
            if sensor == "sentinel" and config.sentinel2_correction_enabled:
                raw_tiffs = scene.get("raw_tiffs")
                if not isinstance(raw_tiffs, dict):
                    raise InputValidationError(
                        f"{sensor} manifest {path} year {year} scene missing raw_tiffs"
                    )
                for band in ["red", "nir", "scl"]:
                    raw_value = raw_tiffs.get(band)
                    if not raw_value:
                        raise InputValidationError(
                            f"{sensor} manifest {path} year {year} scene missing raw_tiffs.{band}"
                        )
                    raw_path = Path(str(raw_value))
                    resolved_raw = (
                        raw_path
                        if raw_path.is_absolute()
                        else config.runtime_base / raw_path
                    )
                    if not resolved_raw.is_file():
                        raise InputValidationError(
                            f"{sensor} raw {band} GeoTIFF not found for {field_slug} {year}: {resolved_raw}"
                        )
    manifest["_by_year"] = by_year
    manifest["_path"] = str(path)
    return manifest


def load_crop_composition(
    config: DashboardConfig,
    fields: list[str],
) -> dict[str, Any]:
    path = config.authoritative_crop_table
    if not path.is_file():
        raise InputValidationError(f"Authoritative crop table not found: {path}")
    df = pd.read_csv(path)
    required = {"field_id", "year", "crop_code", "crop_name", "pixel_count", "pct", "crop_source"}
    missing = required - set(df.columns)
    if missing:
        raise InputValidationError(
            f"Authoritative crop table {path} missing columns: {sorted(missing)}"
        )
    df = df.copy()
    df["field_id"] = df["field_id"].astype(str)
    df["year"] = pd.to_numeric(df["year"], errors="coerce")
    df["crop_code"] = pd.to_numeric(df["crop_code"], errors="coerce")
    df["pixel_count"] = pd.to_numeric(df["pixel_count"], errors="coerce")
    df["pct"] = pd.to_numeric(df["pct"], errors="coerce")
    if df[["year", "crop_code", "pixel_count", "pct"]].isna().any().any():
        raise InputValidationError(f"Authoritative crop table {path} has non-numeric values")
    df["year"] = df["year"].astype(int)
    df["crop_code"] = df["crop_code"].astype(int)
    df["pixel_count"] = df["pixel_count"].astype(int)
    if set(df["field_id"]) != set(fields):
        raise InputValidationError(
            f"Authoritative crop table fields {sorted(df['field_id'].unique())} do not match {sorted(fields)}"
        )
    if set(df["year"].unique()) != set(config.years):
        raise InputValidationError(
            f"Authoritative crop table years {sorted(df['year'].unique())} do not match {list(config.years)}"
        )
    expected_pairs = {(field, year) for field in fields for year in config.years}
    actual_pairs = set(zip(df["field_id"], df["year"]))
    if actual_pairs != expected_pairs:
        raise InputValidationError(
            f"Authoritative crop table field-year coverage mismatch: missing={sorted(expected_pairs - actual_pairs)}"
        )
    if df.duplicated(subset=["field_id", "year", "crop_code"]).any():
        raise InputValidationError(f"Authoritative crop table {path} has duplicate crop rows")
    if (df["crop_source"].astype(str) != "cdl").any():
        raise InputValidationError(f"Authoritative crop table {path} has non-cdl crop_source")
    if (df["pct"] < 0).any() or (df["pct"] > 100).any():
        raise InputValidationError(f"Authoritative crop table {path} has pct outside 0-100")
    if (df["pixel_count"] <= 0).any():
        raise InputValidationError(f"Authoritative crop table {path} has non-positive pixel_count")
    if (df["crop_name"].astype(str).str.strip().str.lower() == "unknown").any():
        raise InputValidationError(f"Authoritative crop table {path} contains Unknown crop labels")

    sums = df.groupby(["field_id", "year"], as_index=False).agg(
        crop_composition_pct_sum=("pct", "sum"),
        crop_component_count=("crop_name", "nunique"),
    )
    if (sums["crop_composition_pct_sum"] > 100.0 + 1e-6).any():
        raise InputValidationError(
            f"Authoritative crop table {path} has field-year pct sums above 100"
        )
    df = df.merge(sums, on=["field_id", "year"], how="left")
    class_labels: dict[tuple[str, int], str] = {}
    for (field_id, year), group in df.groupby(["field_id", "year"], sort=False):
        ordered = group.sort_values(["pct", "pixel_count", "crop_code"], ascending=[False, False, True])
        class_labels[(str(field_id), int(year))] = ";".join(
            f"{row.crop_name}:{row.pct:.2f}" for row in ordered.itertuples(index=False)
        )
    df["crop_classes"] = [
        class_labels[(str(field_id), int(year))]
        for field_id, year in zip(df["field_id"], df["year"])
    ]
    dominant = (
        df.sort_values(
            ["field_id", "year", "pct", "pixel_count", "crop_code"],
            ascending=[True, True, False, False, True],
        )
        .drop_duplicates(subset=["field_id", "year"], keep="first")
        .copy()
    )
    dominant = dominant.rename(
        columns={
            "field_id": "field_slug",
            "crop_name": "crop_name",
            "crop_code": "crop_code",
            "pct": "crop_dominant_pct",
            "pixel_count": "crop_dominant_pixel_count",
        }
    )
    dominant["crop_unclassified_pct"] = (100.0 - dominant["crop_composition_pct_sum"]).clip(lower=0.0)
    dominant["crop_unknown_flag"] = False
    dominant["crop_dominant_majority"] = dominant["crop_dominant_pct"] >= 50.0
    dominant["crop_purity_ge_80pct"] = dominant["crop_dominant_pct"] >= 80.0
    dominant = dominant[
        [
            "field_slug",
            "year",
            "crop_code",
            "crop_name",
            "crop_dominant_pct",
            "crop_dominant_pixel_count",
            "crop_source",
            "crop_composition_pct_sum",
            "crop_component_count",
            "crop_classes",
            "crop_unclassified_pct",
            "crop_unknown_flag",
            "crop_dominant_majority",
            "crop_purity_ge_80pct",
        ]
    ].sort_values(["field_slug", "year"], key=lambda col: col.map(natural_sort_key) if col.name == "field_slug" else col)

    yearly: dict[int, pd.DataFrame] = {}
    for year in config.years:
        year_path = config.authoritative_crop_table.parent / (
            f"{config.farm_slug.replace('-', '_').removesuffix('_farm')}_{year}_cdl.csv"
        )
        if not year_path.is_file():
            raise InputValidationError(f"Yearly CDL table not found: {year_path}")
        year_df = pd.read_csv(year_path)
        year_required = {"field_id", "year", "crop_code", "crop_name", "pixel_count", "pct"}
        missing_year = year_required - set(year_df.columns)
        if missing_year:
            raise InputValidationError(
                f"Yearly CDL table {year_path} missing columns: {sorted(missing_year)}"
            )
        year_df["field_id"] = year_df["field_id"].astype(str)
        year_df["year"] = pd.to_numeric(year_df["year"], errors="coerce").astype(int)
        year_df["crop_code"] = pd.to_numeric(year_df["crop_code"], errors="coerce").astype(int)
        year_df["pixel_count"] = pd.to_numeric(year_df["pixel_count"], errors="coerce").astype(int)
        year_df["pct"] = pd.to_numeric(year_df["pct"], errors="coerce")
        source_year = df[df["year"] == year][
            ["field_id", "year", "crop_code", "crop_name", "pixel_count", "pct"]
        ]
        merged = source_year.merge(
            year_df[["field_id", "year", "crop_code", "crop_name", "pixel_count", "pct"]],
            on=["field_id", "year", "crop_code", "crop_name"],
            how="outer",
            suffixes=("_composition", "_yearly"),
            indicator=True,
        )
        if not (merged["_merge"] == "both").all():
            raise InputValidationError(
                f"Yearly CDL table {year_path} does not match authoritative composition rows"
            )
        if not (
            (merged["pixel_count_composition"] == merged["pixel_count_yearly"]).all()
            and ((merged["pct_composition"] - merged["pct_yearly"]).abs() <= 1e-9).all()
        ):
            raise InputValidationError(
                f"Yearly CDL table {year_path} numeric values differ from authoritative composition"
            )
        yearly[year] = year_df
    return {
        "path": path,
        "rows": df,
        "dominant": dominant,
        "yearly": yearly,
    }


def load_legacy_ndvi_joins(
    config: DashboardConfig,
    fields: list[str],
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for field_slug in sorted(fields, key=natural_sort_key):
        paths = resolve_field_paths(config, field_slug)
        df = pd.read_csv(paths.ndvi_join)
        required = {"field_id", "field_slug", "year", "crop_name", "scene_count", "composite_tif"}
        missing = required - set(df.columns)
        if missing:
            raise InputValidationError(
                f"Legacy NDVI join {paths.ndvi_join} missing columns: {sorted(missing)}"
            )
        if len(df) != len(config.years):
            raise InputValidationError(
                f"Legacy NDVI join {paths.ndvi_join} must have {len(config.years)} rows, got {len(df)}"
            )
        df["year"] = pd.to_numeric(df["year"], errors="coerce").astype(int)
        if set(df["year"]) != set(config.years) or df["year"].duplicated().any():
            raise InputValidationError(
                f"Legacy NDVI join {paths.ndvi_join} years do not match configured years"
            )
        if set(df["field_slug"].astype(str)) != {field_slug} or set(df["field_id"].astype(str)) != {field_slug}:
            raise InputValidationError(
                f"Legacy NDVI join {paths.ndvi_join} field identifiers do not match {field_slug}"
            )
        for row in df.itertuples(index=False):
            composite = Path(str(row.composite_tif))
            composite_path = composite if composite.is_absolute() else config.runtime_base / composite
            if not composite_path.is_file():
                raise InputValidationError(
                    f"Legacy NDVI composite not found for {field_slug} {row.year}: {composite_path}"
                )
            rows.append(
                {
                    "field_slug": field_slug,
                    "year": int(row.year),
                    "legacy_ndvi_join_crop_name": str(row.crop_name),
                    "legacy_ndvi_composite_scene_count": int(row.scene_count),
                    "legacy_ndvi_composite_tif": str(row.composite_tif),
                    "legacy_ndvi_composite_exists": True,
                    "legacy_ndvi_join_path": relative_to_runtime(paths.ndvi_join, config.runtime_base),
                }
            )
    result = pd.DataFrame(rows)
    if len(result) != len(fields) * len(config.years):
        raise InputValidationError("Legacy NDVI join row count mismatch")
    if result.duplicated(subset=["field_slug", "year"]).any():
        raise InputValidationError("Legacy NDVI join contains duplicate field-year rows")
    return result.sort_values(
        ["field_slug", "year"], key=lambda col: col.map(natural_sort_key) if col.name == "field_slug" else col
    ).reset_index(drop=True)


def load_ssurgo_tables(
    config: DashboardConfig,
    fields: list[str],
) -> dict[str, pd.DataFrame]:
    horizons_path = config.ssurgo_horizons_table
    summary_path = config.ssurgo_summary_table
    for path, label in [(horizons_path, "SSURGO horizons"), (summary_path, "SSURGO summary")]:
        if not path.is_file():
            raise InputValidationError(f"{label} table not found: {path}")
    horizons = pd.read_csv(horizons_path)
    horizons["source_row_index"] = np.arange(1, len(horizons) + 1)
    required_h = {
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
        "dbthirdbar_r",
        "cec7_r",
        "soil_source",
    }
    missing_h = required_h - set(horizons.columns)
    if missing_h:
        raise InputValidationError(
            f"SSURGO horizons table {horizons_path} missing columns: {sorted(missing_h)}"
        )
    horizons["field_id"] = horizons["field_id"].astype(str)
    if set(horizons["field_id"]) != set(fields):
        raise InputValidationError(
            f"SSURGO horizons fields do not match configured fields: {sorted(horizons['field_id'].unique())}"
        )
    if horizons.isna().any().any():
        raise InputValidationError(f"SSURGO horizons table {horizons_path} contains nulls")
    if (horizons["soil_source"].astype(str) != "ssurgo").any():
        raise InputValidationError(f"SSURGO horizons table {horizons_path} has non-ssurgo source")
    if not (horizons["hzdept_r"] < 30).all():
        raise InputValidationError(
            f"SSURGO horizons table {horizons_path} contains rows with hzdept_r >= 30"
        )
    if not (horizons["hzdepb_r"] > horizons["hzdept_r"]).all():
        raise InputValidationError(
            f"SSURGO horizons table {horizons_path} contains invalid horizon depths"
        )
    if not ((horizons["comppct_r"] > 0) & (horizons["comppct_r"] <= 100)).all():
        raise InputValidationError(f"SSURGO horizons table {horizons_path} has invalid comppct_r")
    if not horizons["drainagecl"].astype(str).str.strip().ne("").all():
        raise InputValidationError(f"SSURGO horizons table {horizons_path} has blank drainagecl")
    if not horizons["compname"].astype(str).str.strip().ne("").all():
        raise InputValidationError(f"SSURGO horizons table {horizons_path} has blank compname")

    summary = pd.read_csv(summary_path)
    summary["source_row_index"] = np.arange(1, len(summary) + 1)
    required_s = {
        "field_id",
        "n_mukeys",
        "n_components",
        "n_horizons",
        "avg_om_pct",
        "avg_ph",
        "total_aws_inches",
        "avg_cec",
        "avg_clay_pct",
        "avg_sand_pct",
        "dominant_soil",
        "drainage_class",
        "soil_source",
    }
    missing_s = required_s - set(summary.columns)
    if missing_s:
        raise InputValidationError(
            f"SSURGO summary table {summary_path} missing columns: {sorted(missing_s)}"
        )
    summary["field_id"] = summary["field_id"].astype(str)
    if len(summary) != len(fields) or set(summary["field_id"]) != set(fields):
        raise InputValidationError(
            f"SSURGO summary table {summary_path} must contain exactly one row per field"
        )
    if summary["field_id"].duplicated().any():
        raise InputValidationError(f"SSURGO summary table {summary_path} has duplicate fields")
    if summary.isna().any().any():
        raise InputValidationError(f"SSURGO summary table {summary_path} contains nulls")
    return {"horizons": horizons, "summary": summary}


def load_soilgrids_stats(
    config: DashboardConfig,
    fields: list[str],
) -> pd.DataFrame:
    path = config.soilgrids_stats_table
    if not path.is_file():
        raise InputValidationError(f"SoilGrids stats table not found: {path}")
    raw = pd.read_parquet(path)
    required = {
        "field_id",
        "field_slug",
        "band",
        "depth",
        "unit",
        "scale",
        "mean",
        "min",
        "max",
        "stdev",
        "n_pixels",
        "source_url",
        "accessed_at",
        "gdal_version",
        "note",
    }
    missing = required - set(raw.columns)
    if missing:
        raise InputValidationError(
            f"SoilGrids stats table {path} missing columns: {sorted(missing)}"
        )
    raw = raw.copy()
    raw["source_row_index"] = np.arange(1, len(raw) + 1)
    raw["field_id"] = raw["field_id"].astype(str)
    raw["field_slug"] = raw["field_slug"].astype(str)
    if not (raw["field_id"] == raw["field_slug"]).all():
        raise InputValidationError(f"SoilGrids stats table {path} has mismatched field_id/field_slug")
    filtered = raw[raw["field_id"].isin(fields)].copy()
    if set(filtered["field_id"]) != set(fields):
        raise InputValidationError(
            f"SoilGrids stats table {path} fields do not cover configured fields"
        )
    expected_per_field = len(DEFAULT_BANDS) * len(DEFAULT_DEPTH_INTERVALS)
    counts = filtered.groupby("field_id").size()
    if not (counts == expected_per_field).all():
        raise InputValidationError(
            f"SoilGrids stats table {path} must have {expected_per_field} rows per field; got {counts.to_dict()}"
        )
    if filtered.duplicated(subset=["field_id", "band", "depth"]).any():
        raise InputValidationError(f"SoilGrids stats table {path} has duplicate field/band/depth rows")
    if set(filtered["band"].astype(str)) != set(DEFAULT_BANDS):
        raise InputValidationError(
            f"SoilGrids stats table {path} bands {sorted(filtered['band'].astype(str).unique())} "
            f"do not match {sorted(DEFAULT_BANDS)}"
        )
    if set(filtered["depth"].astype(str)) != set(DEFAULT_DEPTH_INTERVALS):
        raise InputValidationError(
            f"SoilGrids stats table {path} depths {sorted(filtered['depth'].astype(str).unique())} "
            f"do not match {sorted(DEFAULT_DEPTH_INTERVALS)}"
        )
    for row in filtered.itertuples(index=False):
        spec = BAND_SPECS[str(row.band)]
        if str(row.unit) != spec["unit"]:
            raise InputValidationError(
                f"SoilGrids unit mismatch for {row.field_id} {row.band}: {row.unit!r} != {spec['unit']!r}"
            )
        if abs(float(row.scale) - float(spec["scale"])) > 1e-12:
            raise InputValidationError(
                f"SoilGrids scale mismatch for {row.field_id} {row.band}: {row.scale!r} != {spec['scale']!r}"
            )
    numeric = ["mean", "min", "max", "stdev", "n_pixels", "scale"]
    for column in numeric:
        filtered[column] = pd.to_numeric(filtered[column], errors="coerce")
        if filtered[column].isna().any():
            raise InputValidationError(
                f"SoilGrids stats table {path} has non-numeric values in {column}"
            )
    if not (filtered["n_pixels"] > 0).all():
        raise InputValidationError(f"SoilGrids stats table {path} has non-positive n_pixels")
    if not (
        (filtered["mean"] >= filtered["min"] - 1e-9)
        & (filtered["mean"] <= filtered["max"] + 1e-9)
    ).all():
        raise InputValidationError(f"SoilGrids stats table {path} has mean outside [min, max]")
    if (filtered["stdev"] < 0).any():
        raise InputValidationError(f"SoilGrids stats table {path} has negative stdev")
    return filtered.reset_index(drop=True)


def load_ssurgo_map_unit_fractions(
    config: DashboardConfig,
    field_slug: str,
    expected_mukeys: set[int],
) -> dict[int, dict[str, Any]]:
    """Compute field-area fraction for each SSURGO map unit from the field GeoJSON."""
    paths = resolve_field_paths(config, field_slug)
    gdf = gpd.read_file(paths.ssurgo_geojson, engine="pyogrio")
    if gdf.empty:
        raise InputValidationError(f"SSURGO soil map is empty: {paths.ssurgo_geojson}")
    if gdf.crs is None:
        raise InputValidationError(f"SSURGO soil map has no CRS: {paths.ssurgo_geojson}")
    if "mukey" not in gdf.columns:
        raise InputValidationError(f"SSURGO soil map has no mukey column: {paths.ssurgo_geojson}")
    if not bool(gdf.geometry.is_valid.all()):
        raise InputValidationError(f"SSURGO soil map has invalid geometries: {paths.ssurgo_geojson}")
    projected = gdf.to_crs(5070).copy()
    projected["_area_ha"] = projected.geometry.area / 10_000.0
    total_area = float(projected["_area_ha"].sum())
    if total_area <= 0:
        raise InputValidationError(f"SSURGO soil map has zero area: {paths.ssurgo_geojson}")
    projected["mukey_int"] = pd.to_numeric(projected["mukey"], errors="coerce")
    if projected["mukey_int"].isna().any():
        raise InputValidationError(f"SSURGO soil map has non-numeric mukey: {paths.ssurgo_geojson}")
    projected["mukey_int"] = projected["mukey_int"].astype(int)
    map_unit_mukeys = set(projected["mukey_int"].unique())
    if map_unit_mukeys != expected_mukeys:
        raise InputValidationError(
            f"SSURGO map unit keys for {field_slug} differ between table and GeoJSON: "
            f"table_only={sorted(expected_mukeys - map_unit_mukeys)}, "
            f"geojson_only={sorted(map_unit_mukeys - expected_mukeys)}"
        )
    grouped = projected.groupby("mukey_int")["_area_ha"].sum()
    return {
        int(mukey): {
            "map_unit_area_ha": float(area),
            "map_unit_area_fraction": float(area / total_area),
            "soil_map_total_area_ha": total_area,
        }
        for mukey, area in grouped.items()
    }
