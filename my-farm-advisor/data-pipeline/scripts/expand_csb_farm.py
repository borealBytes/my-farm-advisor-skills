#!/usr/bin/env python3
"""Additively expand a US USDA CSB farm from 5 to 10 fields (Assignment 2).

Unlike ``prepare_csb_farm.py``, this helper never rewrites or deletes an
existing field. It:

1. Reads and fingerprints the current farm boundary, inventory, and the
   original per-field boundary files.
2. Selects *new* CSB polygons with the balanced policy: in-county, >= min area,
   Corn/Soybeans only, split into size quintiles per crop, and one pick per
   assigned quintile with no overlap and a minimum centroid spacing.
3. Refuses to run unless the resulting picks exactly match the approved
   Assignment 2 table (``EXPECTED`` below); CSB drift stops the build.
4. Writes only new ``fields/<slug>/boundary/field_boundary.geojson`` files and
   atomically merges the farm boundary and inventory. Existing GeoJSON features
   are appended to, not regenerated, so their geometry and properties are
   preserved byte-for-byte at the shapely/WKB level.
5. Verifies the merged result before and after the atomic replace, and restores
   the original boundary/inventory if a post-write assertion fails.

Runtime data stays under ``DATA_PIPELINE_DATA_ROOT``. The helper never writes
to the skill checkout.

Usage (dry run first):

    export DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime
    "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
      my-farm-advisor/data-pipeline/scripts/expand_csb_farm.py \
      --grower-slug il-dekalb-grower --farm-slug dekalb-north-farm \
      --farm-name "DeKalb North Farm" \
      --county-name DeKalb --state IL --state-fips 17 --county-fips 037 \
      --field-prefix il-r --target-fields 10 \
      --crop-target Corn=5 --crop-target Soybeans=5 \
      --size-plan "Corn:1;Soybeans:2,3,4,5" --dry-run
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Shared county GeoJSON files are multi-megabyte multipolygons; GDAL's default
# object-size guard rejects them unless disabled.
os.environ.setdefault("OGR_GEOJSON_MAX_OBJ_SIZE", "0")

import fsspec  # noqa: E402
import geopandas as gpd  # noqa: E402
import numpy as np  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from pyproj import CRS, Transformer  # noqa: E402
from shapely import wkb  # noqa: E402
from shapely.geometry import mapping, shape  # noqa: E402
from shapely.ops import transform as shapely_transform  # noqa: E402

CSB_SOURCE_URL = "https://data.source.coop/fiboa/us-usda-cropland/us_usda_cropland.parquet"
CSB_SOURCE_LABEL = "FIBOA us-usda-cropland (USDA NASS Crop Sequence Boundaries)"
CSB_LICENSE = "CC-BY-4.0 (FIBOA); USDA public (CSB)"
# Physical leaf columns for the bbox struct, verified against the FIBOA file.
LEAF = {"bbox.xmin": 7, "bbox.ymin": 8, "bbox.xmax": 9, "bbox.ymax": 10}

# Approved Assignment 2 picks. The build aborts if live CSB selection differs.
# Values are (csb_id, area_ha_est rounded to 0.1, crop).
EXPECTED: dict[tuple[str, str], dict[str, tuple[str, float, str]]] = {
    ("il-dekalb-grower", "dekalb-north-farm"): {
        "il-r6": ("171623001198580", 44.0, "Corn"),
        "il-r7": ("171623000257012", 49.7, "Soybeans"),
        "il-r8": ("171623001548252", 61.1, "Soybeans"),
        "il-r9": ("171623002457562", 71.2, "Soybeans"),
        "il-r10": ("171623002455949", 113.5, "Soybeans"),
    },
    ("ia-story-grower", "story-east-farm"): {
        "ia-r6": ("191623003884847", 44.3, "Corn"),
        "ia-r7": ("191623004059959", 53.8, "Soybeans"),
        "ia-r8": ("191623001170676", 60.2, "Corn"),
        "ia-r9": ("191623001170935", 76.6, "Soybeans"),
        "ia-r10": ("191623001171940", 103.2, "Corn"),
    },
    ("ne-hamilton-grower", "hamilton-east-farm"): {
        "ne-r1": ("311623001937909", 45.9, "Corn"),
        "ne-r2": ("311623001127791", 46.4, "Soybeans"),
        "ne-r3": ("311623000685260", 57.0, "Soybeans"),
        "ne-r4": ("311623001938760", 57.7, "Corn"),
        "ne-r5": ("311623001937901", 60.3, "Soybeans"),
        "ne-r6": ("311623000685796", 61.4, "Corn"),
        "ne-r7": ("311623000686942", 63.3, "Soybeans"),
        "ne-r8": ("311623000686362", 64.2, "Corn"),
        "ne-r9": ("311623000759836", 94.9, "Soybeans"),
        "ne-r10": ("311623001128290", 117.3, "Corn"),
    },
}


def _iso_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_geometry(geometry) -> str:
    return hashlib.sha256(bytes(geometry.wkb)).hexdigest()


def _normalize_county_name(value: str) -> str:
    cleaned = str(value).strip().lower()
    if cleaned.endswith(" county"):
        cleaned = cleaned[: -len(" county")]
    return " ".join(cleaned.split())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--grower-slug", required=True)
    parser.add_argument("--farm-slug", required=True)
    parser.add_argument("--farm-name", required=True)
    parser.add_argument("--county-name", required=True)
    parser.add_argument("--state", required=True)
    parser.add_argument("--state-fips", required=True)
    parser.add_argument("--county-fips", required=True)
    parser.add_argument("--field-prefix", required=True)
    parser.add_argument("--target-fields", type=int, required=True)
    parser.add_argument(
        "--crop-target",
        action="append",
        required=True,
        metavar="CROP=COUNT",
        help="Final farm crop counts, repeatable (e.g. Corn=5)",
    )
    parser.add_argument(
        "--size-plan",
        required=True,
        help="New-field quintile allocation, e.g. 'Corn:1;Soybeans:2,3,4,5'",
    )
    parser.add_argument("--min-area-ha", type=float, default=40.0)
    parser.add_argument("--min-spacing-m", type=float, default=1000.0)
    parser.add_argument("--crop-year", type=int, default=2024)
    parser.add_argument("--data-root", default=None)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def _resolve_runtime(data_root: str | None) -> Path:
    raw = data_root or os.environ.get("DATA_PIPELINE_DATA_ROOT", "")
    if not raw:
        raise SystemExit("DATA_PIPELINE_DATA_ROOT or --data-root is required")
    root = Path(raw).expanduser().resolve(strict=False)
    runtime_base = root / "data-pipeline"
    if not (runtime_base / "growers").is_dir():
        raise SystemExit(f"runtime growers tree is missing: {runtime_base / 'growers'}")
    return runtime_base


def _parse_crop_targets(values: list[str]) -> dict[str, int]:
    result: dict[str, int] = {}
    for value in values:
        if "=" not in value:
            raise SystemExit(f"--crop-target must be CROP=COUNT: {value!r}")
        crop, count = value.split("=", 1)
        crop = crop.strip()
        if not crop or crop in result:
            raise SystemExit(f"duplicate or empty crop target: {value!r}")
        try:
            result[crop] = int(count)
        except ValueError as exc:
            raise SystemExit(f"invalid crop count in {value!r}") from exc
    return result


def _parse_size_plan(value: str) -> list[tuple[str, int]]:
    allocation: list[tuple[str, int]] = []
    for part in value.split(";"):
        part = part.strip()
        if not part:
            continue
        if ":" not in part:
            raise SystemExit(f"--size-plan segment must be CROP:Q1,Q2: {part!r}")
        crop, raw = part.split(":", 1)
        for token in raw.split(","):
            token = token.strip()
            if not token:
                continue
            try:
                quintile = int(token)
            except ValueError as exc:
                raise SystemExit(f"invalid quintile {token!r}") from exc
            if quintile < 1 or quintile > 5:
                raise SystemExit(f"quintile must be 1..5: {quintile}")
            allocation.append((crop.strip(), quintile))
    return allocation


def _load_target_county(
    runtime_base: Path, state_fips: str, county_fips: str, county_name: str
):
    parquet_path = runtime_base / "shared" / "geoadmin" / "l2_counties" / "counties_usa.parquet"
    geojson_path = runtime_base / "shared" / "geoadmin" / "l2_counties" / "counties_usa.geojson"
    if parquet_path.exists():
        counties = gpd.read_parquet(parquet_path)
    elif geojson_path.exists():
        counties = gpd.read_file(geojson_path)
    else:
        raise SystemExit(f"shared county layer is missing under {parquet_path.parent}")
    state_series = counties["state_fips"].astype(str).str.zfill(2)
    county_series = counties["county_fips"].astype(str).str.zfill(3)
    match = counties[(state_series == state_fips) & (county_series == county_fips)]
    if match.empty:
        raise SystemExit(f"no county for FIPS {state_fips}{county_fips}")
    row = match.iloc[0]
    actual_name = str(row.get("county_name", ""))
    if _normalize_county_name(actual_name) != _normalize_county_name(county_name):
        raise SystemExit(
            f"county name mismatch: requested {county_name!r}, layer has {actual_name!r}"
        )
    geometry = row.geometry
    if geometry is None or geometry.is_empty:
        raise SystemExit("target county geometry is empty")
    if counties.crs is not None and str(counties.crs).upper() != "EPSG:4326":
        geometry = gpd.GeoSeries([geometry], crs=counties.crs).to_crs("EPSG:4326").iloc[0]
    return geometry, actual_name


def _read_existing_farm(boundary_path: Path, inventory_path: Path) -> tuple[dict, list[dict]]:
    if not boundary_path.exists():
        return {"type": "FeatureCollection", "features": []}, []
    raw = json.loads(boundary_path.read_text(encoding="utf-8"))
    features = raw.get("features") or []
    inventory: list[dict[str, str]] = []
    if inventory_path.exists():
        with inventory_path.open("r", encoding="utf-8", newline="") as handle:
            inventory = list(csv.DictReader(handle))
    return raw, inventory


def _fingerprint_features(features: list[dict]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for feature in features:
        props = feature.get("properties") or {}
        geometry = shape(feature["geometry"])
        records.append(
            {
                "field_id": str(props.get("field_id", "")),
                "csb_id": str(props.get("csb_id", "")),
                "crop": str(props.get("crop", "")),
                "area_ha_est": float(props.get("area_ha_est", 0.0) or 0.0),
                "state": str(props.get("state", "")),
                "county_name": str(props.get("county_name", "")),
                "county_fips": str(props.get("county_fips", "")),
                "geometry_sha256": _sha256_geometry(geometry),
            }
        )
    return records


def _file_crs(pf: pq.ParquetFile) -> CRS:
    metadata = {
        (key.decode() if isinstance(key, bytes) else key): (
            value.decode() if isinstance(value, bytes) else value
        )
        for key, value in pf.metadata.metadata.items()
    }
    geo = json.loads(metadata["geo"])
    return CRS.from_json_dict(geo["columns"]["geometry"]["crs"])


def _query_county_csb(county_geometry, min_area_ha: float) -> tuple[list[dict], dict]:
    handle = fsspec.open(CSB_SOURCE_URL, block_size=2**26).open()
    parquet = pq.ParquetFile(handle)
    file_crs = _file_crs(parquet)
    forward = Transformer.from_crs("EPSG:4326", file_crs, always_xy=True)
    backward = Transformer.from_crs(file_crs, "EPSG:4326", always_xy=True)
    to_5070 = Transformer.from_crs("EPSG:4326", "EPSG:5070", always_xy=True)

    minx, miny, maxx, maxy = county_geometry.bounds
    x0, y0 = forward.transform(minx, miny)
    x1, y1 = forward.transform(maxx, maxy)
    xmin, xmax = sorted((x0, x1))
    ymin, ymax = sorted((y0, y1))

    selected_groups: list[int] = []
    for index in range(parquet.metadata.num_row_groups):
        group = parquet.metadata.row_group(index)
        stats = [group.column(LEAF[name]) for name in LEAF]
        if any(not (column.statistics and column.statistics.has_min_max) for column in stats):
            selected_groups.append(index)
            continue
        x_min_lo, x_max_hi = stats[0].statistics.min, stats[2].statistics.max
        y_min_lo, y_max_hi = stats[1].statistics.min, stats[3].statistics.max
        if x_max_hi > xmin and x_min_lo < xmax and y_max_hi > ymin and y_min_lo < ymax:
            selected_groups.append(index)

    candidates: list[dict[str, Any]] = []
    for index in selected_groups:
        columns = parquet.read_row_group(
            index,
            columns=["id", "crop:name", "administrative_area_level_2", "geometry"],
        ).to_pydict()
        for raw_id, crop, property_county, raw_geometry in zip(
            columns["id"],
            columns["crop:name"],
            columns["administrative_area_level_2"],
            columns["geometry"],
        ):
            if raw_geometry is None:
                continue
            polygon = wkb.loads(raw_geometry)
            bounds = polygon.bounds
            if not (
                bounds[2] > xmin
                and bounds[0] < xmax
                and bounds[3] > ymin
                and bounds[1] < ymax
            ):
                continue
            area_ha = polygon.area / 10000.0
            if area_ha < min_area_ha:
                continue
            polygon_4326 = shapely_transform(backward.transform, polygon)
            if not (
                county_geometry.contains(polygon_4326.representative_point())
                or county_geometry.intersects(polygon_4326)
            ):
                continue
            polygon_5070 = shapely_transform(to_5070.transform, polygon_4326)
            candidates.append(
                {
                    "csb_id": str(raw_id),
                    "crop": str(crop or ""),
                    "property_county": str(property_county or ""),
                    "area_ha": float(area_ha),
                    "geometry": polygon_4326,
                    "geometry_5070": polygon_5070,
                    "centroid_5070": polygon_5070.centroid,
                }
            )

    provenance = {
        "source": CSB_SOURCE_LABEL,
        "url": CSB_SOURCE_URL,
        "license": CSB_LICENSE,
        "file_crs": file_crs.name,
        "row_groups_read": len(selected_groups),
        "total_row_groups": parquet.metadata.num_row_groups,
        "accessed_at": _iso_now(),
        "min_area_ha": min_area_ha,
    }
    return candidates, provenance


def _select_fields(
    candidates: list[dict],
    allocation: list[tuple[str, int]],
    existing_features: list[dict],
    min_spacing_m: float,
) -> tuple[list[dict], dict[str, Any]]:
    existing_geometries = [
        shapely_transform(
            Transformer.from_crs("EPSG:4326", "EPSG:5070", always_xy=True).transform,
            shape(feature["geometry"]),
        )
        for feature in existing_features
    ]
    existing_centroids = [geometry.centroid for geometry in existing_geometries]
    existing_csb_ids = {
        str((feature.get("properties") or {}).get("csb_id", "")) for feature in existing_features
    }
    eligible = [
        candidate
        for candidate in candidates
        if candidate["crop"] in {crop for crop, _ in allocation}
        and candidate["csb_id"] not in existing_csb_ids
    ]

    diagnostics: dict[str, Any] = {"eligible_counts": {}, "quintiles": {}}
    for crop in sorted({crop for crop, _ in allocation}):
        pool = sorted(
            [candidate for candidate in eligible if candidate["crop"] == crop],
            key=lambda candidate: (candidate["area_ha"], candidate["csb_id"]),
        )
        diagnostics["eligible_counts"][crop] = len(pool)
        if not pool:
            raise SystemExit(f"no eligible {crop} candidates in county")
        parts = np.array_split(np.array(pool, dtype=object), 5)
        diagnostics["quintiles"][crop] = [
            {
                "quintile": index + 1,
                "count": len(part),
                "min_area_ha": round(min(item["area_ha"] for item in part), 1),
                "max_area_ha": round(max(item["area_ha"] for item in part), 1),
            }
            for index, part in enumerate(parts)
        ]

    chosen: list[dict] = []
    for position, (crop, quintile) in enumerate(allocation, start=1):
        pool = sorted(
            [candidate for candidate in eligible if candidate["crop"] == crop],
            key=lambda candidate: (candidate["area_ha"], candidate["csb_id"]),
        )
        parts = np.array_split(np.array(pool, dtype=object), 5)
        group = list(parts[quintile - 1])
        if not group:
            raise SystemExit(f"empty quintile {quintile} for {crop}")
        median_area = float(np.median([item["area_ha"] for item in group]))
        ranked = sorted(
            group,
            key=lambda item: (abs(item["area_ha"] - median_area), item["csb_id"]),
        )
        pick = None
        for candidate in ranked:
            if any(
                candidate["geometry_5070"].intersects(geometry)
                for geometry in existing_geometries
            ):
                continue
            if any(
                candidate["geometry_5070"].intersects(item["geometry_5070"])
                for item in chosen
            ):
                continue
            centroid = candidate["centroid_5070"]
            if any(
                centroid.distance(existing) < min_spacing_m
                for existing in existing_centroids
            ):
                continue
            if any(
                centroid.distance(item["centroid_5070"]) < min_spacing_m
                for item in chosen
            ):
                continue
            pick = candidate
            break
        if pick is None:
            raise SystemExit(
                f"no {crop} candidate in quintile {quintile} passes overlap/spacing checks"
            )
        pick = dict(pick)
        pick["allocation_position"] = position
        pick["crop_target"] = crop
        pick["quintile"] = quintile
        chosen.append(pick)

    return chosen, diagnostics


def _next_slug(field_prefix: str, existing_ids: set[str]) -> int:
    pattern = re.compile(rf"^{re.escape(field_prefix)}(\d+)$")
    suffixes = [
        int(match.group(1))
        for field_id in existing_ids
        if (match := pattern.match(field_id))
    ]
    return max(suffixes, default=0) + 1


def _build_new_features(
    chosen: list[dict], field_prefix: str, start_index: int, args: argparse.Namespace,
    state_fips: str, county_fips: str, actual_county_name: str,
) -> list[tuple[str, dict, dict]]:
    ordered = sorted(chosen, key=lambda item: (item["area_ha"], item["csb_id"]))
    results = []
    for offset, candidate in enumerate(ordered):
        field_id = f"{field_prefix}{start_index + offset}"
        properties = {
            "field_id": field_id,
            "country": "US",
            "state": args.state,
            "state_fips": state_fips,
            "county_fips": county_fips,
            "county_name": actual_county_name,
            "year": str(args.crop_year),
            "area_ha_est": round(candidate["area_ha"], 1),
            "crop": candidate["crop"],
            "area_acres": round(candidate["area_ha"] * 2.47105, 1),
            "source": "usda_csb_fiboa",
            "csb_id": candidate["csb_id"],
            "county": candidate["property_county"],
        }
        feature = {
            "type": "Feature",
            "properties": properties,
            "geometry": mapping(candidate["geometry"]),
        }
        results.append((field_id, feature, candidate))
    return results


def _verify_expected(
    grower: str, farm: str, new_features: list[tuple[str, dict, dict]]
) -> None:
    expected = EXPECTED.get((grower, farm))
    if expected is None:
        raise SystemExit(f"no approved Assignment 2 picks recorded for {grower}/{farm}")
    actual = {
        field_id: (
            str(feature["properties"]["csb_id"]),
            float(feature["properties"]["area_ha_est"]),
            str(feature["properties"]["crop"]),
        )
        for field_id, feature, _candidate in new_features
    }
    if set(actual) != set(expected):
        raise SystemExit(
            f"field id mismatch for {grower}/{farm}: expected {sorted(expected)}, "
            f"got {sorted(actual)}"
        )
    mismatches: list[str] = []
    for field_id, (csb_id, area_ha, crop) in expected.items():
        actual_csb_id, actual_area, actual_crop = actual[field_id]
        if (
            actual_csb_id != csb_id
            or abs(actual_area - area_ha) > 0.05
            or actual_crop != crop
        ):
            mismatches.append(
                f"{field_id}: expected csb={csb_id} area={area_ha} crop={crop}; "
                f"got csb={actual_csb_id} area={actual_area} crop={actual_crop}"
            )
    if mismatches:
        raise SystemExit(
            "CSB selection drifted from the approved Assignment 2 table; "
            "refusing to write. " + "; ".join(mismatches)
        )


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


def _verify_merged(
    merged_features: list[dict],
    preflight_records: list[dict],
    county_geometry,
    target_fields: int,
) -> dict[str, Any]:
    if len(merged_features) != target_fields:
        raise SystemExit(f"merged boundary has {len(merged_features)} fields, expected {target_fields}")
    by_id: dict[str, dict] = {}
    for feature in merged_features:
        field_id = str(feature["properties"]["field_id"])
        if field_id in by_id:
            raise SystemExit(f"duplicate field_id in merged boundary: {field_id}")
        by_id[field_id] = feature

    for record in preflight_records:
        feature = by_id.get(record["field_id"])
        if feature is None:
            raise SystemExit(f"existing field disappeared: {record['field_id']}")
        properties = feature["properties"]
        if str(properties.get("csb_id")) != record["csb_id"]:
            raise SystemExit(f"csb_id changed for {record['field_id']}")
        if abs(float(properties.get("area_ha_est", 0.0)) - record["area_ha_est"]) > 0.05:
            raise SystemExit(f"area changed for {record['field_id']}")
        if str(properties.get("crop")) != record["crop"]:
            raise SystemExit(f"crop changed for {record['field_id']}")
        if _sha256_geometry(shape(feature["geometry"])) != record["geometry_sha256"]:
            raise SystemExit(f"geometry changed for {record['field_id']}")

    geometries = [
        shapely_transform(
            Transformer.from_crs("EPSG:4326", "EPSG:5070", always_xy=True).transform,
            shape(feature["geometry"]),
        )
        for feature in merged_features
    ]
    for index, geometry in enumerate(geometries):
        if abs(geometry.area / 10000.0) < 40.0:
            raise SystemExit(
                f"field {merged_features[index]['properties']['field_id']} is below 40 ha"
            )
        point = shape(merged_features[index]["geometry"]).representative_point()
        if not (
            county_geometry.contains(point)
            or county_geometry.intersects(shape(merged_features[index]["geometry"]))
        ):
            raise SystemExit(
                f"field {merged_features[index]['properties']['field_id']} is outside the county"
            )
    for left in range(len(geometries)):
        for right in range(left + 1, len(geometries)):
            if geometries[left].intersects(geometries[right]):
                raise SystemExit(
                    "overlap between "
                    f"{merged_features[left]['properties']['field_id']} and "
                    f"{merged_features[right]['properties']['field_id']}"
                )
    return {"field_count": len(merged_features), "overlap_free": True, "within_county": True}


def main() -> int:
    args = parse_args()
    state_fips = str(args.state_fips).zfill(2)
    county_fips = str(args.county_fips).zfill(3)
    if len(state_fips) != 2 or not state_fips.isdigit():
        raise SystemExit("--state-fips must be two digits")
    if len(county_fips) != 3 or not county_fips.isdigit():
        raise SystemExit("--county-fips must be three digits")
    if len(args.state) != 2 or not args.state.isalpha():
        raise SystemExit("--state must be a two-letter code")

    crop_targets = _parse_crop_targets(args.crop_target)
    allocation = _parse_size_plan(args.size_plan)
    if len(allocation) != len(set(allocation)):
        raise SystemExit("--size-plan contains duplicate crop/quintile pairs")

    runtime_base = _resolve_runtime(args.data_root)
    farm_dir = runtime_base / "growers" / args.grower_slug / "farms" / args.farm_slug
    if not farm_dir.is_dir():
        raise SystemExit(f"farm shell is missing: {farm_dir}")
    boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
    inventory_path = farm_dir / "manifests" / "field-inventory.csv"

    boundary_raw, inventory_rows = _read_existing_farm(boundary_path, inventory_path)
    existing_features = list(boundary_raw.get("features") or [])
    preflight_records = _fingerprint_features(existing_features)
    existing_ids = {record["field_id"] for record in preflight_records}
    if len(existing_ids) != len(preflight_records):
        raise SystemExit("existing boundary contains duplicate field_id values")
    if len(inventory_rows) != len(existing_features):
        raise SystemExit(
            f"inventory has {len(inventory_rows)} rows but boundary has "
            f"{len(existing_features)} features"
        )

    if len(existing_features) == args.target_fields:
        print(f"already expanded: {args.grower_slug}/{args.farm_slug} has {args.target_fields} fields")
        return 0
    if len(existing_features) not in (0, 5):
        raise SystemExit(
            f"expected an empty or 5-field farm, found {len(existing_features)} fields; "
            "refusing to guess"
        )

    existing_crop_counts: dict[str, int] = {}
    for record in preflight_records:
        existing_crop_counts[record["crop"]] = existing_crop_counts.get(record["crop"], 0) + 1
    required_new = args.target_fields - len(existing_features)
    if required_new != len(allocation):
        raise SystemExit(
            f"--size-plan allocates {len(allocation)} new fields but {required_new} are needed"
        )
    for crop, target in crop_targets.items():
        new_count = sum(1 for allocation_crop, _ in allocation if allocation_crop == crop)
        if existing_crop_counts.get(crop, 0) + new_count != target:
            raise SystemExit(
                f"crop target {crop}={target} does not match "
                f"existing {existing_crop_counts.get(crop, 0)} + new {new_count}"
            )

    county_geometry, actual_county_name = _load_target_county(
        runtime_base, state_fips, county_fips, args.county_name
    )
    candidates, provenance = _query_county_csb(county_geometry, args.min_area_ha)
    chosen, diagnostics = _select_fields(
        candidates, allocation, existing_features, args.min_spacing_m
    )
    next_index = _next_slug(args.field_prefix, existing_ids)
    new_features = _build_new_features(
        chosen, args.field_prefix, next_index, args, state_fips, county_fips,
        actual_county_name,
    )
    _verify_expected(args.grower_slug, args.farm_slug, new_features)

    merged_features = existing_features + [feature for _field_id, feature, _candidate in new_features]
    merged_verification = _verify_merged(
        merged_features, preflight_records, county_geometry, args.target_fields
    )

    plan = {
        "grower_slug": args.grower_slug,
        "farm_slug": args.farm_slug,
        "farm_name": args.farm_name,
        "county": {
            "name": actual_county_name,
            "state": args.state,
            "state_fips": state_fips,
            "county_fips": county_fips,
            "fips": f"{state_fips}{county_fips}",
        },
        "existing_fields": preflight_records,
        "existing_crop_counts": existing_crop_counts,
        "crop_targets": crop_targets,
        "selection": {
            "rule": (
                "in-county; area >= min; Corn/Soybeans; not already on farm; no overlap; "
                "centroid spacing >= min; one pick per assigned size quintile, closest "
                "to quintile median"
            ),
            "min_area_ha": args.min_area_ha,
            "min_spacing_m": args.min_spacing_m,
            "allocation": [
                {"crop": crop, "quintile": quintile, "position": index + 1}
                for index, (crop, quintile) in enumerate(allocation)
            ],
            "diagnostics": diagnostics,
        },
        "new_fields": [
            {
                "field_id": field_id,
                "csb_id": feature["properties"]["csb_id"],
                "crop": feature["properties"]["crop"],
                "area_ha_est": feature["properties"]["area_ha_est"],
                "quintile": candidate["quintile"],
                "property_county": candidate["property_county"],
                "geometry_sha256": _sha256_geometry(candidate["geometry"]),
            }
            for field_id, feature, candidate in new_features
        ],
        "provenance": provenance,
        "verification": merged_verification,
    }

    print(json.dumps(plan, indent=2))

    if args.dry_run:
        print("\nDRY RUN: no runtime files were written.")
        return 0

    preflight_path = farm_dir / "manifests" / "assignment2_preflight.json"
    expansion_path = farm_dir / "manifests" / "csb_farm_expansion.json"
    for target in [preflight_path, expansion_path]:
        if target.exists():
            raise SystemExit(f"refusing to overwrite existing manifest: {target}")

    original_boundary_text = boundary_path.read_text(encoding="utf-8") if boundary_path.exists() else ""
    original_inventory_text = inventory_path.read_text(encoding="utf-8") if inventory_path.exists() else ""
    created_field_dirs: list[Path] = []
    try:
        for field_id, feature, _candidate in new_features:
            target = farm_dir / "fields" / field_id / "boundary" / "field_boundary.geojson"
            if target.exists():
                raise SystemExit(f"refusing to overwrite existing field boundary: {target}")
            _atomic_write_text(
                target,
                json.dumps({"type": "FeatureCollection", "features": [feature]}, indent=2)
                + "\n",
            )
            created_field_dirs.append(farm_dir / "fields" / field_id)

        merged = {
            key: value for key, value in boundary_raw.items() if key != "features"
        }
        merged["type"] = "FeatureCollection"
        merged["features"] = merged_features
        _atomic_write_text(boundary_path, json.dumps(merged, indent=2) + "\n")

        fieldnames = ["field_id", "field_slug"]
        if inventory_rows:
            fieldnames = list(inventory_rows[0].keys())
        inventory_text_lines: list[str] = []
        # csv.writer handles quoting; build via a small helper for atomicity.
        import io

        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in inventory_rows:
            writer.writerow(row)
        for field_id, _feature, _candidate in new_features:
            writer.writerow({"field_id": field_id, "field_slug": field_id})
        inventory_text_lines.append(buffer.getvalue())
        _atomic_write_text(inventory_path, "".join(inventory_text_lines))

        rewritten = json.loads(boundary_path.read_text(encoding="utf-8"))
        post_verification = _verify_merged(
            list(rewritten.get("features") or []),
            preflight_records,
            county_geometry,
            args.target_fields,
        )
        post_inventory = list(csv.DictReader(inventory_path.open("r", encoding="utf-8", newline="")))
        if {row["field_id"] for row in post_inventory} != {
            feature["properties"]["field_id"] for feature in rewritten["features"]
        }:
            raise SystemExit("post-write inventory ids do not match boundary ids")

        plan["verification"] = post_verification
        plan["outputs"] = {
            "farm_boundary": str(boundary_path.relative_to(runtime_base)),
            "farm_boundary_sha256": _sha256_file(boundary_path),
            "inventory": str(inventory_path.relative_to(runtime_base)),
            "inventory_sha256": _sha256_file(inventory_path),
            "new_field_boundaries": [
                str(
                    (farm_dir / "fields" / field_id / "boundary" / "field_boundary.geojson")
                    .relative_to(runtime_base)
                )
                for field_id, _feature, _candidate in new_features
            ],
        }
        _atomic_write_text(
            preflight_path,
            json.dumps(
                {
                    "generated_at": _iso_now(),
                    "grower_slug": args.grower_slug,
                    "farm_slug": args.farm_slug,
                    "boundary_sha256": _sha256_text(original_boundary_text),
                    "inventory_sha256": _sha256_text(original_inventory_text),
                    "existing_field_count": len(existing_features),
                    "existing_fields": preflight_records,
                },
                indent=2,
            )
            + "\n",
        )
        _atomic_write_text(expansion_path, json.dumps(plan, indent=2) + "\n")

        journal_path = runtime_base / "shared" / "osm" / "manifests" / "sha256_journal.json"
        journal = json.loads(journal_path.read_text(encoding="utf-8")) if journal_path.exists() else {}
        journal[f"{args.grower_slug}/{args.farm_slug}/{args.field_prefix}-assignment2"] = provenance
        _atomic_write_text(journal_path, json.dumps(journal, indent=2, default=str) + "\n")
    except Exception:
        if original_boundary_text:
            _atomic_write_text(boundary_path, original_boundary_text)
        elif boundary_path.exists():
            boundary_path.unlink()
        if original_inventory_text:
            _atomic_write_text(inventory_path, original_inventory_text)
        elif inventory_path.exists():
            inventory_path.unlink()
        for field_dir in created_field_dirs:
            if field_dir.exists():
                import shutil

                shutil.rmtree(field_dir)
        raise

    print(f"\n✓ expanded {args.grower_slug}/{args.farm_slug} to {args.target_fields} fields")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
