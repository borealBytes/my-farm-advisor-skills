#!/usr/bin/env python3
"""Read-only validation for the Assignment 2 runtime dataset.

Checks 3 growers / 3 farms / 30 fields, preserves the original IL/IA field
fingerprints, validates the NE Hamilton fields, verifies weather and CDL
coverage, and confirms no soil analysis was produced for the new farm.

Usage:
    export DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime
    "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
      my-farm-advisor/data-pipeline/scripts/verify_assignment2.py \
      --backup "$DATA_PIPELINE_DATA_ROOT/data-pipeline/_backups/assignment-2-preflight-<ts>"

The helper never writes runtime data unless --json-out is supplied.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("OGR_GEOJSON_MAX_OBJ_SIZE", "0")

import geopandas as gpd  # noqa: E402
import pandas as pd  # noqa: E402
from pyproj import Transformer  # noqa: E402
from shapely import wkb  # noqa: E402
from shapely.geometry import shape  # noqa: E402
from shapely.ops import transform as shapely_transform  # noqa: E402

FARMS = [
    ("il-dekalb-grower", "dekalb-north-farm", "IL", "17", "037", "DeKalb", "dekalb_north"),
    ("ia-story-grower", "story-east-farm", "IA", "19", "169", "Story", "story_east"),
    ("ne-hamilton-grower", "hamilton-east-farm", "NE", "31", "081", "Hamilton", "hamilton_east"),
]
WEATHER_START, WEATHER_END = "2021-01-01", "2025-12-31"
WEATHER_DAYS = 1826
CDL_YEARS = [2019, 2020, 2021, 2022, 2023]


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_geometry(geometry) -> str:
    return hashlib.sha256(bytes(geometry.wkb)).hexdigest()


def _load_boundary(path: Path) -> list[dict]:
    return list(json.loads(path.read_text(encoding="utf-8"))["features"])


def _to_5070(geometry):
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:5070", always_xy=True)
    return shapely_transform(transformer.transform, geometry)


def _load_county(runtime_base: Path, state_fips: str, county_fips: str):
    parquet_path = runtime_base / "shared" / "geoadmin" / "l2_counties" / "counties_usa.parquet"
    geojson_path = runtime_base / "shared" / "geoadmin" / "l2_counties" / "counties_usa.geojson"
    counties = (
        gpd.read_parquet(parquet_path)
        if parquet_path.exists()
        else gpd.read_file(geojson_path)
    )
    match = counties[
        (counties["state_fips"].astype(str).str.zfill(2) == state_fips)
        & (counties["county_fips"].astype(str).str.zfill(3) == county_fips)
    ]
    if match.empty:
        raise SystemExit(f"county layer missing FIPS {state_fips}{county_fips}")
    geometry = match.iloc[0].geometry
    if counties.crs is not None and str(counties.crs).upper() != "EPSG:4326":
        geometry = gpd.GeoSeries([geometry], crs=counties.crs).to_crs("EPSG:4326").iloc[0]
    return geometry


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=None)
    parser.add_argument("--backup", default=None, help="Optional preflight backup directory")
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()
    raw_root = args.data_root or os.environ.get("DATA_PIPELINE_DATA_ROOT", "")
    if not raw_root:
        raise SystemExit("DATA_PIPELINE_DATA_ROOT or --data-root is required")
    runtime_base = Path(raw_root).expanduser().resolve() / "data-pipeline"
    growers = runtime_base / "growers"
    backup_root = Path(args.backup).expanduser().resolve() if args.backup else None

    checks: list[dict] = []

    def record(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

    # Grower / farm / field directory counts.
    grower_dirs = sorted(path for path in growers.iterdir() if path.is_dir())
    record(
        "grower_count",
        len(grower_dirs) == 3,
        f"{len(grower_dirs)} grower roots: {[path.name for path in grower_dirs]}",
    )
    total_fields = 0
    for grower, farm, _state, _sf, _cf, _county, _prefix in FARMS:
        fields_dir = growers / grower / "farms" / farm / "fields"
        count = len([path for path in fields_dir.iterdir() if path.is_dir()])
        total_fields += count
        record(f"field_dir_count_{grower}", count == 10, f"{count} field directories")
    record("total_field_dirs", total_fields == 30, f"{total_fields} field directories across 3 farms")

    for grower, farm, state, state_fips, county_fips, county_name, prefix in FARMS:
        farm_dir = growers / grower / "farms" / farm
        boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
        inventory_path = farm_dir / "manifests" / "field-inventory.csv"
        features = _load_boundary(boundary_path)
        properties = [feature["properties"] for feature in features]
        field_ids = [str(item["field_id"]) for item in properties]
        record(
            f"boundary_features_{grower}",
            len(features) == 10 and len(set(field_ids)) == 10,
            f"{len(features)} features, {len(set(field_ids))} unique field ids",
        )
        inventory_ids = [
            row["field_id"] for row in csv.DictReader(inventory_path.open(encoding="utf-8"))
        ]
        record(
            f"inventory_{grower}",
            len(inventory_ids) == 10 and set(inventory_ids) == set(field_ids),
            f"{len(inventory_ids)} rows; ids match boundary={set(inventory_ids) == set(field_ids)}",
        )
        farm_json = json.loads((farm_dir / "farm.json").read_text(encoding="utf-8"))
        record(f"farm_state_{grower}", farm_json.get("state") == state, f"state={farm_json.get('state')}")

        county_geometry = _load_county(runtime_base, state_fips, county_fips)
        geometries = [_to_5070(shape(feature["geometry"])) for feature in features]
        overlaps = [
            f"{field_ids[left]}/{field_ids[right]}"
            for left in range(len(geometries))
            for right in range(left + 1, len(geometries))
            if geometries[left].intersects(geometries[right])
        ]
        record(f"no_overlap_{grower}", not overlaps, f"overlaps={overlaps or 'none'}")
        min_area = min(float(item["area_ha_est"]) for item in properties)
        record(f"min_area_{grower}", min_area >= 40.0, f"smallest field {min_area:.1f} ha")
        outside = []
        for feature in features:
            geometry = shape(feature["geometry"])
            if not (
                county_geometry.contains(geometry.representative_point())
                or county_geometry.intersects(geometry)
            ):
                outside.append(feature["properties"]["field_id"])
        record(f"within_county_{grower}", not outside, f"outside={outside or 'none'}")

        crops: dict[str, int] = {}
        for item in properties:
            crops[str(item["crop"])] = crops.get(str(item["crop"]), 0) + 1
        record(
            f"crop_mix_{grower}",
            crops == {"Corn": 5, "Soybeans": 5},
            f"crop counts={crops}",
        )

        # Preserve original five fields where applicable.
        preflight_path = farm_dir / "manifests" / "assignment2_preflight.json"
        if preflight_path.exists():
            preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
            current = {str(item["field_id"]): item for item in properties}
            changed = []
            for original in preflight["existing_fields"]:
                field_id = original["field_id"]
                item = current.get(field_id)
                if item is None:
                    changed.append(f"{field_id}:missing")
                    continue
                geometry = shape(
                    next(
                        feature["geometry"]
                        for feature in features
                        if str(feature["properties"]["field_id"]) == field_id
                    )
                )
                if (
                    str(item.get("csb_id")) != original["csb_id"]
                    or abs(float(item.get("area_ha_est", 0.0)) - original["area_ha_est"]) > 0.05
                    or str(item.get("crop")) != original["crop"]
                    or _sha256_geometry(geometry) != original["geometry_sha256"]
                ):
                    changed.append(field_id)
            expected_existing = 0 if state == "NE" else 5
            record(
                f"original_fingerprints_{grower}",
                not changed and len(preflight["existing_fields"]) == expected_existing,
                f"{len(preflight['existing_fields'])} original fields; changed={changed or 'none'}",
            )

        if state == "NE":
            non_hamilton = [
                item["field_id"]
                for item in properties
                if str(item.get("state_fips")) != "31"
                or str(item.get("county_fips")) != "081"
                or str(item.get("source")) != "usda_csb_fiboa"
            ]
            record(
                "ne_all_hamilton_csb",
                not non_hamilton,
                f"fields with wrong FIPS/source={non_hamilton or 'none'}",
            )

        # Weather.
        per_field = sorted((farm_dir / "fields").glob("*/weather/daily_weather.csv"))
        record(f"weather_files_{grower}", len(per_field) == 10, f"{len(per_field)} per-field CSVs")
        bad_weather = []
        for path in per_field:
            frame = pd.read_csv(path)
            dates = pd.to_datetime(frame["date"])
            expected_dates = pd.date_range(WEATHER_START, WEATHER_END, freq="D")
            if (
                len(frame) != WEATHER_DAYS
                or dates.duplicated().any()
                or set(dates) != set(expected_dates)
            ):
                bad_weather.append(f"{path.parent.parent.name}:rows={len(frame)}")
        record(
            f"weather_rows_{grower}",
            not bad_weather,
            f"all 10 files have {WEATHER_DAYS} complete daily rows and no duplicates"
            if not bad_weather
            else f"bad files={bad_weather}",
        )
        centroid_drift = []
        for feature in features:
            field_id = str(feature["properties"]["field_id"])
            geometry = shape(feature["geometry"])
            centroid_5070 = _to_5070(geometry).centroid
            back = Transformer.from_crs("EPSG:5070", "EPSG:4326", always_xy=True)
            lon, lat = back.transform(centroid_5070.x, centroid_5070.y)
            weather = pd.read_csv(
                farm_dir / "fields" / field_id / "weather" / "daily_weather.csv", nrows=1
            ).iloc[0]
            if abs(float(weather["lat"]) - lat) > 1e-6 or abs(float(weather["lon"]) - lon) > 1e-6:
                centroid_drift.append(field_id)
        record(
            f"weather_coordinates_{grower}",
            not centroid_drift,
            f"lat/lon match field centroids; drifted={centroid_drift or 'none'}",
        )
        farm_weather = farm_dir / "derived" / "tables" / f"{prefix}_weather_2021_2025.csv"
        weather_frame = pd.read_csv(farm_weather)
        record(
            f"weather_farm_table_{grower}",
            len(weather_frame) == 18260 and weather_frame["field_id"].nunique() == 10,
            f"{len(weather_frame)} rows, {weather_frame['field_id'].nunique()} field ids",
        )

        # CDL.
        cdl_ok = True
        cdl_details = []
        for year in CDL_YEARS:
            table = farm_dir / "derived" / "tables" / f"{prefix}_{year}_cdl.csv"
            frame = pd.read_csv(table)
            ids = set(frame["field_id"].astype(str))
            cdl_ok = cdl_ok and ids == set(field_ids)
            cdl_details.append(f"{year}:{len(ids)}ids/{len(frame)}rows")
        record(f"cdl_year_tables_{grower}", cdl_ok, "; ".join(cdl_details))
        rotation = pd.read_csv(farm_dir / "derived" / "tables" / f"{prefix}_crop_rotation.csv")
        record(
            f"cdl_rotation_{grower}",
            len(rotation) == 10 and set(rotation["field_id"].astype(str)) == set(field_ids),
            f"{len(rotation)} rows, {rotation['field_id'].nunique()} field ids",
        )
        composition = pd.read_csv(
            farm_dir / "derived" / "tables" / f"{prefix}_cdl_2019_2023_full_composition.csv"
        )
        comp_years = sorted(composition["year"].unique().tolist())
        field_year_pairs = set(
            zip(
                composition["field_id"].astype(str),
                composition["year"].astype(int),
            )
        )
        expected_pairs = {(field_id, year) for field_id in field_ids for year in CDL_YEARS}
        record(
            f"cdl_composition_{grower}",
            field_year_pairs == expected_pairs and comp_years == CDL_YEARS,
            f"{len(composition)} composition rows; {len(field_year_pairs)} field-year pairs; years={comp_years}",
        )

    # NE shared CDL rasters.
    raster_dir = runtime_base / "shared" / "cdl" / "rasters"
    missing = [year for year in CDL_YEARS if not (raster_dir / f"CDL_{year}_31.tif").exists()]
    record("ne_cdl_rasters", not missing, f"missing={missing or 'none'}")
    if not missing:
        try:
            import rasterio

            raster_ok = True
            raster_detail = []
            for year in CDL_YEARS:
                path = raster_dir / f"CDL_{year}_31.tif"
                with rasterio.open(path) as dataset:
                    sample = dataset.read(1, out_shape=(256, 512))
                    non_zero = int((sample > 0).sum())
                    raster_ok = raster_ok and non_zero > 0
                    raster_detail.append(f"{year}:{path.stat().st_size // (1024 * 1024)}MB/{non_zero}px")
            record("ne_cdl_raster_content", raster_ok, "; ".join(raster_detail))
        except Exception as exc:  # pragma: no cover - diagnostic path
            record("ne_cdl_raster_content", False, f"could not read rasters: {exc}")

    # No soil analysis for NE.
    ne_farm = growers / "ne-hamilton-grower" / "farms" / "hamilton-east-farm"
    forbidden = [
        path.name
        for path in (ne_farm / "derived" / "tables").glob("*")
        if any(
            token in path.name
            for token in ("_fields_soil.csv", "_ssurgo_summary.csv", "_full_ssurgo.csv", "_dem_summary.csv")
        )
    ]
    populated_soil = []
    for path in (ne_farm / "fields").glob("*/soil/*"):
        if path.name in {"metadata.json", "ssurgo_soil_types.geojson"}:
            if path.name.endswith(".geojson"):
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                    if payload.get("features"):
                        populated_soil.append(str(path))
                except Exception:
                    populated_soil.append(str(path))
            continue
        populated_soil.append(str(path))
    record(
        "no_ne_soil_analysis",
        not forbidden and not populated_soil,
        f"farm soil tables={forbidden or 'none'}; populated field soil files={populated_soil or 'none'}",
    )

    # Optional byte/value comparison against the preflight backup.
    if backup_root is not None:
        backup_growers = backup_root / "growers"
        original_specs = [
            ("il-dekalb-grower", "dekalb-north-farm", "dekalb_north", [f"il-r{i}" for i in range(1, 6)]),
            ("ia-story-grower", "story-east-farm", "story_east", [f"ia-r{i}" for i in range(1, 6)]),
        ]
        boundary_changes = []
        weather_changes = []
        for grower, farm, prefix, ids in original_specs:
            for field_id in ids:
                current_boundary = (
                    growers / grower / "farms" / farm / "fields" / field_id / "boundary" / "field_boundary.geojson"
                )
                backup_boundary = (
                    backup_growers / grower / "farms" / farm / "fields" / field_id / "boundary" / "field_boundary.geojson"
                )
                if _sha256_file(current_boundary) != _sha256_file(backup_boundary):
                    boundary_changes.append(f"{grower}/{field_id}")
                current_weather = (
                    growers / grower / "farms" / farm / "fields" / field_id / "weather" / "daily_weather.csv"
                )
                backup_weather = (
                    backup_growers / grower / "farms" / farm / "fields" / field_id / "weather" / "daily_weather.csv"
                )
                if _sha256_file(current_weather) != _sha256_file(backup_weather):
                    weather_changes.append(f"{grower}/{field_id}")
        record(
            "backup_original_boundaries",
            not boundary_changes,
            f"byte-identical per-field boundaries; changed={boundary_changes or 'none'}",
        )
        record(
            "backup_original_weather",
            not weather_changes,
            f"byte-identical weather CSVs; changed={weather_changes or 'none'}",
        )

        cdl_changes = []
        for grower, farm, prefix, ids in original_specs:
            for suffix in [
                *[f"{year}_cdl.csv" for year in CDL_YEARS],
                "crop_rotation.csv",
                "cdl_2019_2023_full_composition.csv",
            ]:
                relative = Path(grower) / "farms" / farm / "derived" / "tables" / f"{prefix}_{suffix}"
                current = pd.read_csv(growers / relative)
                backup = pd.read_csv(backup_growers / relative)
                columns = [column for column in backup.columns if column in current.columns]
                current_rows = current[current["field_id"].astype(str).isin(ids)][columns]
                backup_rows = backup[backup["field_id"].astype(str).isin(ids)][columns]
                current_rows = current_rows.sort_values(by=columns).reset_index(drop=True)
                backup_rows = backup_rows.sort_values(by=columns).reset_index(drop=True)
                if not current_rows.equals(backup_rows):
                    cdl_changes.append(f"{grower}/{suffix}")
        record(
            "backup_original_cdl_rows",
            not cdl_changes,
            f"original-field CDL rows unchanged; changed={cdl_changes or 'none'}",
        )

    failures = [check for check in checks if check["status"] == "FAIL"]
    print()
    print(f"Summary: {len(checks) - len(failures)} passed, {len(failures)} failed")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps({"checks": checks, "failures": len(failures)}, indent=2) + "\n",
            encoding="utf-8",
        )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
