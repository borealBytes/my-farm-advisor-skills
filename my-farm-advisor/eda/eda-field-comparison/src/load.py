"""Read-only loaders for the Assignment 2 field-comparison EDA module.

The loaders never write to the runtime farm tree.  They resolve paths relative
to ``DATA_PIPELINE_DATA_ROOT`` and materialise three frames per farm plus an
optional county-context layer:

* boundary  - farm-level GeoJSON with ten field polygons
* cdl       - 2019-2023 full crop-composition table
* weather   - concatenated per-field daily weather CSVs
* selection - existing CSB expansion diagnostics (eligible pool counts/ranges)
* county    - local Census TIGER outlines under ``shared/geoadmin`` (read-only)

Validation lives in :mod:`src.contract`; this module only reads and normalises.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd

WEATHER_VARS = [
    "T2M",
    "T2M_MAX",
    "T2M_MIN",
    "PRECTOTCORR",
    "ALLSKY_SFC_SW_DWN",
    "RH2M",
    "WS10M",
]

REQUIRED_BOUNDARY_PROPERTIES = [
    "field_id",
    "csb_id",
    "crop",
    "area_ha_est",
    "area_acres",
    "year",
    "state",
    "state_fips",
    "county",
    "county_fips",
    "county_name",
    "country",
    "source",
]


class DataError(RuntimeError):
    """Raised when a required runtime input is missing or malformed."""


@dataclass
class CountyData:
    """Locally cached Census TIGER county outlines for A2 context."""

    frame: gpd.GeoDataFrame
    path: str
    source_name: str
    vintage: str


@dataclass
class FarmData:
    """All inputs for one farm."""

    key: str
    grower: str
    farm: str
    table_prefix: str
    label: str
    state: str
    county: str
    county_fips: str
    utm_epsg: int
    color: str
    boundary: gpd.GeoDataFrame
    inventory: pd.DataFrame
    cdl: pd.DataFrame
    weather: pd.DataFrame
    selection: dict[str, Any] = field(default_factory=dict)
    paths: dict[str, Any] = field(default_factory=dict)

    @property
    def field_ids(self) -> list[str]:
        return sorted(self.boundary["field_id"].astype(str).tolist())


def resolve_data_root(explicit: str | None = None) -> Path:
    """Resolve the runtime root that contains the ``data-pipeline`` folder."""
    raw = explicit or os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not raw:
        raise DataError(
            "DATA_PIPELINE_DATA_ROOT is not set. Pass --data-root or export the "
            "runtime root (for example /home/coder/my-farm-advisor-runtime)."
        )
    root = Path(raw).expanduser().resolve()
    if not (root / "data-pipeline").is_dir():
        raise DataError(f"Runtime root has no data-pipeline directory: {root}")
    return root


def load_profile(path: Path) -> dict[str, Any]:
    """Load and minimally shape a dataset profile JSON."""
    path = Path(path)
    if not path.is_file():
        raise DataError(f"Profile not found: {path}")
    profile = json.loads(path.read_text(encoding="utf-8"))
    for key in ("profile", "farms", "expected"):
        if key not in profile:
            raise DataError(f"Profile {path} is missing required key: {key}")
    if not profile["farms"]:
        raise DataError(f"Profile {path} contains no farms")
    return profile


def _farm_dir(data_root: Path, spec: dict[str, Any]) -> Path:
    return (
        data_root
        / "data-pipeline"
        / "growers"
        / spec["grower"]
        / "farms"
        / spec["farm"]
    )


def load_farm(spec: dict[str, Any], data_root: Path) -> FarmData:
    """Read one farm's boundary, inventory, CDL and weather inputs."""
    farm_dir = _farm_dir(data_root, spec)
    if not farm_dir.is_dir():
        raise DataError(f"Farm directory not found: {farm_dir}")

    boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
    inventory_path = farm_dir / "manifests" / "field-inventory.csv"
    cdl_path = (
        farm_dir
        / "derived"
        / "tables"
        / f"{spec['table_prefix']}_cdl_2019_2023_full_composition.csv"
    )
    weather_paths = sorted(farm_dir.glob("fields/*/weather/daily_weather.csv"))
    selection_path = farm_dir / "manifests" / "csb_farm_expansion.json"

    for label, path in (
        ("boundary", boundary_path),
        ("field inventory", inventory_path),
        ("CDL composition", cdl_path),
        ("CSB selection diagnostics", selection_path),
    ):
        if not path.is_file():
            raise DataError(f"{spec['key']}: {label} not found at {path}")
    if not weather_paths:
        raise DataError(f"{spec['key']}: no per-field daily_weather.csv files")

    boundary = gpd.read_file(boundary_path)
    boundary["field_id"] = boundary["field_id"].astype(str)
    boundary = boundary.sort_values("field_id").reset_index(drop=True)

    inventory = pd.read_csv(inventory_path)
    inventory["field_id"] = inventory["field_id"].astype(str)

    cdl = pd.read_csv(cdl_path)
    cdl["field_id"] = cdl["field_id"].astype(str)
    cdl["year"] = cdl["year"].astype(int)
    cdl = cdl.sort_values(["field_id", "year", "pct"], ascending=[True, True, False])

    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    if not isinstance(selection, dict):
        raise DataError(f"{spec['key']}: CSB selection diagnostics are not an object")

    weather_frames = []
    for path in weather_paths:
        frame = pd.read_csv(path, parse_dates=["date"])
        frame["field_id"] = frame["field_id"].astype(str)
        weather_frames.append(frame)
    weather = pd.concat(weather_frames, ignore_index=True)
    weather = weather.sort_values(["field_id", "date"]).reset_index(drop=True)

    return FarmData(
        key=spec["key"],
        grower=spec["grower"],
        farm=spec["farm"],
        table_prefix=spec["table_prefix"],
        label=spec["label"],
        state=spec["state"],
        county=spec["county"],
        county_fips=str(spec["county_fips"]),
        utm_epsg=int(spec["utm_epsg"]),
        color=spec["color"],
        boundary=boundary,
        inventory=inventory,
        cdl=cdl,
        weather=weather,
        selection=selection,
        paths={
            "farm_dir": str(farm_dir),
            "boundary": str(boundary_path),
            "inventory": str(inventory_path),
            "cdl": str(cdl_path),
            "csb_selection": str(selection_path),
            "weather_files": [str(path) for path in weather_paths],
        },
    )


def load_dataset(profile: dict[str, Any], data_root: Path) -> dict[str, FarmData]:
    """Load every farm declared in the profile, keyed by short profile key."""
    farms: dict[str, FarmData] = {}
    for spec in profile["farms"]:
        key = spec["key"]
        if key in farms:
            raise DataError(f"Duplicate farm key in profile: {key}")
        farms[key] = load_farm(spec, data_root)
    return farms


def load_counties(
    profile: dict[str, Any],
    data_root: Path,
    spec: dict[str, Any] | None = None,
) -> CountyData | None:
    """Load the local Census TIGER county layer for the profile's farms.

    The shared geoadmin payload is produced by the pipeline and is not
    downloaded here.  Parquet is preferred when present because it can be
    filtered to three counties before reading geometry.
    """
    if spec is None:
        spec = profile.get("expected", {}).get("county_layer")
    if not spec:
        return None

    expected_vintage = str(spec.get("vintage", ""))
    fips = sorted({str(item["county_fips"]) for item in profile["farms"]})
    base = data_root / "data-pipeline" / "shared" / "geoadmin" / "l2_counties"
    parquet_path = base / "counties_usa.parquet"
    geojson_path = base / "counties_usa.geojson"

    if parquet_path.is_file():
        frame = gpd.read_parquet(
            parquet_path, filters=[("fips", "in", fips)]
        )
        path = parquet_path
    elif geojson_path.is_file():
        frame = gpd.read_file(geojson_path)
        path = geojson_path
        frame = frame[frame["fips"].astype(str).isin(fips)].copy()
    else:
        raise DataError(
            "County outlines are declared in the profile but no local "
            f"counties layer was found under {base}"
        )

    frame["fips"] = frame["fips"].astype(str)
    frame = frame[frame["fips"].isin(fips)].copy()
    if len(frame) != len(fips):
        missing = sorted(set(fips) - set(frame["fips"]))
        raise DataError(f"County layer is missing FIPS codes: {missing}")
    if frame.crs is None:
        raise DataError(f"County layer has no CRS: {path}")
    frame = frame.to_crs(4326).sort_values("fips").reset_index(drop=True)

    source_name = str(frame["source_name"].iloc[0])
    vintage = str(frame["source_vintage"].iloc[0])
    if spec.get("source_name") and source_name != str(spec["source_name"]):
        raise DataError(
            f"County source is {source_name}, expected {spec['source_name']}"
        )
    if expected_vintage and vintage != expected_vintage:
        raise DataError(
            f"County vintage is {vintage}, expected {expected_vintage}"
        )

    return CountyData(
        frame=frame,
        path=str(path),
        source_name=source_name,
        vintage=vintage,
    )
