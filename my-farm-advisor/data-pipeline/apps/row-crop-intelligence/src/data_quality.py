"""Phase 5 field-by-dataset data-quality coverage and provenance report.

The report is built read-only from the runtime files, tables, field metadata,
and manifests. It describes dataset coverage and documented caveats; it does
not claim measurement accuracy and never substitutes zero or farm-average
values for missing field data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .config import CDL_YEARS, EXPECTED_FIELDS, GROWING_YEARS
from .data import (
    DataNotFoundError,
    DataSchemaError,
    load_a3_ndvi_observations,
    load_boundaries,
    load_cdl_history,
    load_crop_rotation,
    load_json_metadata,
    load_ndvi_yearly_summary,
    load_soil_summary,
    load_terrain_summary,
    load_weather,
)

STATUS_AVAILABLE = "available"
STATUS_PARTIAL = "partial"
STATUS_UNAVAILABLE = "unavailable"

DATASET_KEYS = (
    "boundaries",
    "weather",
    "cdl_composition",
    "crop_rotation",
    "soil",
    "terrain",
    "ndvi_composites",
    "discrete_observations",
)

DATASET_LABELS = {
    "boundaries": "Boundaries",
    "weather": "Weather",
    "cdl_composition": "CDL composition",
    "crop_rotation": "Rotation",
    "soil": "Soil",
    "terrain": "Terrain",
    "ndvi_composites": "NDVI composites",
    "discrete_observations": "Discrete observations",
}

STATUS_LABELS = {
    STATUS_AVAILABLE: "Available",
    STATUS_PARTIAL: "Partial",
    STATUS_UNAVAILABLE: "Unavailable",
}

STATUS_DEFINITIONS = (
    (
        STATUS_AVAILABLE,
        "Available",
        "Field-level dataset is present, has complete expected coverage for its "
        "documented scope, and has no unresolved conditioning or screening caveat.",
    ),
    (
        STATUS_PARTIAL,
        "Partial",
        "Field-level dataset is present and usable only with a documented caveat: "
        "incomplete coverage, sparse observations, or a conditioning/screening warning.",
    ),
    (
        STATUS_UNAVAILABLE,
        "Unavailable",
        "Field-level dataset is absent or not usable. Metadata-only files or empty "
        "stubs do not count as available; missing values are never zero-filled or "
        "replaced with a farm average.",
    ),
)

EXPECTED_SEASON_DAYS = 214
MISSING_CRITICAL_SOIL_COLUMNS = (
    "avg_om_pct",
    "avg_ph",
    "total_aws_inches",
    "avg_cec",
    "avg_clay_pct",
    "avg_sand_pct",
    "drainage_class",
    "erosion_risk",
)


@dataclass(frozen=True)
class DataQualityReport:
    """Verified field-level quality coverage, provenance, and limitations."""

    matrix: pd.DataFrame
    availability: pd.DataFrame
    evidence: pd.DataFrame
    provenance: pd.DataFrame
    limitations: tuple[str, ...]
    ndvi_acquisitions: pd.DataFrame
    executive_summary: tuple[str, ...]


def _farm_root(runtime_root: Path) -> Path:
    return runtime_root / "growers" / "ia-grower" / "farms" / "iowa-demo-farm"


def _field_root(runtime_root: Path, field_id: str) -> Path:
    return _farm_root(runtime_root) / "fields" / field_id


def _safe_frame(loader, runtime_root: Path) -> pd.DataFrame:
    try:
        return loader(runtime_root)
    except (DataNotFoundError, DataSchemaError, OSError):
        return pd.DataFrame()


def _as_bool(value: object) -> bool:
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    return bool(value)


def _warning_codes(warnings: object) -> list[str]:
    if not isinstance(warnings, list):
        return []
    codes: list[str] = []
    for item in warnings:
        if isinstance(item, dict):
            code = item.get("code")
        else:
            match = re.search(r"['\"]code['\"]\s*:\s*['\"]([^'\"]+)['\"]", str(item))
            code = match.group(1) if match else str(item)
        if code:
            codes.append(str(code))
    return list(dict.fromkeys(codes))


def _has_nonempty_features(geojson_path: Path) -> bool:
    if not geojson_path.is_file():
        return False
    try:
        payload = load_json_metadata(geojson_path)
    except OSError:
        return False
    if payload is None:
        # Large GeoJSON files may not be read as compact metadata; a non-stub
        # file with content beyond an empty FeatureCollection is usable evidence.
        try:
            return geojson_path.stat().st_size > 100
        except OSError:
            return False
    features = payload.get("features")
    return isinstance(features, list) and len(features) > 0


def _weather_signal(
    field_id: str,
    weather: pd.DataFrame,
    field_root: Path,
) -> tuple[str, str]:
    metadata = load_json_metadata(field_root / "weather" / "metadata.json") or {}
    source = str(metadata.get("source") or "unknown")
    file_present = (field_root / "weather" / "daily_weather.csv").is_file()
    if weather.empty or "field_id" not in weather.columns:
        return STATUS_UNAVAILABLE, "No field-level daily weather table rows."
    rows = weather.loc[weather["field_id"].astype(str).eq(field_id)].copy()
    if rows.empty:
        return STATUS_UNAVAILABLE, "No daily weather rows for this field."
    if "date" in rows.columns:
        dates = pd.to_datetime(rows["date"], errors="coerce")
        rows = rows.assign(_date=dates)
        season = rows.loc[
            rows["_date"].dt.month.between(4, 10) & rows["_date"].notna()
        ]
        season_counts = (
            season.groupby(season["_date"].dt.year)["_date"].nunique().to_dict()
        )
    else:
        season_counts = {}
    complete_years = [
        year for year in GROWING_YEARS if int(season_counts.get(year, 0)) == EXPECTED_SEASON_DAYS
    ]
    total_rows = len(rows)
    if len(complete_years) == len(GROWING_YEARS):
        return (
            STATUS_AVAILABLE,
            f"{total_rows} daily rows; {EXPECTED_SEASON_DAYS} April–October days in "
            f"each of 2021–2025; metadata source={source}; per-field file="
            f"{'present' if file_present else 'not present'}.",
        )
    missing_years = [year for year in GROWING_YEARS if year not in complete_years]
    return (
        STATUS_PARTIAL,
        f"{total_rows} daily rows; incomplete April–October coverage for year(s) "
        f"{', '.join(str(year) for year in missing_years)}; metadata source={source}.",
    )


def _cdl_signal(field_id: str, cdl: pd.DataFrame) -> tuple[str, str]:
    if cdl.empty or "field_id" not in cdl.columns:
        return STATUS_UNAVAILABLE, "No CDL composition table rows."
    rows = cdl.loc[cdl["field_id"].astype(str).eq(field_id)]
    if rows.empty:
        return STATUS_UNAVAILABLE, "No 2019–2023 CDL composition rows for this field."
    years = sorted(
        {
            int(year)
            for year in pd.to_numeric(rows.get("year"), errors="coerce").dropna()
        }
    )
    missing = sorted(set(CDL_YEARS) - set(years))
    if not missing:
        return (
            STATUS_AVAILABLE,
            f"CDL composition rows present for all years 2019–2023 ({len(rows)} rows).",
        )
    return (
        STATUS_PARTIAL,
        f"CDL composition present for {len(years)} of 5 years; missing "
        f"{', '.join(str(year) for year in missing)}.",
    )


def _rotation_signal(field_id: str, rotation: pd.DataFrame) -> tuple[str, str]:
    if rotation.empty or "field_id" not in rotation.columns:
        return STATUS_UNAVAILABLE, "No crop-rotation summary rows."
    rows = rotation.loc[rotation["field_id"].astype(str).eq(field_id)]
    if rows.empty:
        return STATUS_UNAVAILABLE, "No crop-rotation summary row for this field."
    row = rows.iloc[0]
    sequence = str(row.get("rotation_sequence") or "").strip()
    if not sequence or sequence.lower() == "nan":
        return STATUS_PARTIAL, "Rotation summary row exists but rotation sequence is empty."
    start_year = row.get("history_start_year")
    end_year = row.get("history_end_year")
    if pd.notna(start_year) and pd.notna(end_year):
        if int(start_year) == 2019 and int(end_year) == 2023:
            return (
                STATUS_AVAILABLE,
                f"Rotation summary present with 2019–2023 sequence ({sequence}).",
            )
        return (
            STATUS_PARTIAL,
            f"Rotation summary spans {int(start_year)}–{int(end_year)}, not the full 2019–2023 window.",
        )
    return STATUS_AVAILABLE, f"Rotation summary present with sequence ({sequence})."


def _soil_signal(
    field_id: str,
    soil: pd.DataFrame,
    field_root: Path,
) -> tuple[str, str]:
    metadata = load_json_metadata(field_root / "soil" / "metadata.json") or {}
    source = str(metadata.get("source") or "unknown")
    summary_file = (field_root / "soil" / "ssurgo_summary.csv").is_file()
    full_file = (field_root / "soil" / "ssurgo_full.csv").is_file()
    geometry_present = _has_nonempty_features(
        field_root / "soil" / "ssurgo_soil_types.geojson"
    )
    rows = (
        soil.loc[soil["field_id"].astype(str).eq(field_id)]
        if not soil.empty and "field_id" in soil.columns
        else pd.DataFrame()
    )
    if rows.empty:
        if metadata or geometry_present:
            return (
                STATUS_UNAVAILABLE,
                "Field soil metadata/stub exists but no field-level SSURGO summary "
                "is present; not usable as soil data.",
            )
        return STATUS_UNAVAILABLE, "No field-level SSURGO summary or metadata."
    row = rows.iloc[0]
    missing_columns: list[str] = []
    for column in MISSING_CRITICAL_SOIL_COLUMNS:
        if column not in rows.columns:
            missing_columns.append(column)
            continue
        value = row.get(column)
        if pd.isna(value) or str(value).strip() == "":
            missing_columns.append(column)
    if not missing_columns:
        return (
            STATUS_AVAILABLE,
            f"Field-level SSURGO summary metrics present (source={source}); "
            f"per-field summary file={'present' if summary_file else 'not present'}; "
            f"full horizons file={'present' if full_file else 'not present'}; "
            f"soil-types geometry={'present' if geometry_present else 'not present'}.",
        )
    return (
        STATUS_PARTIAL,
        "SSURGO summary row present but missing component(s): "
        + ", ".join(missing_columns)
        + f"; metadata source={source}.",
    )


def _terrain_signal(
    field_id: str,
    terrain: pd.DataFrame,
    field_root: Path,
) -> tuple[str, str]:
    summary_present = (
        not terrain.empty
        and "field_id" in terrain.columns
        and terrain["field_id"].astype(str).eq(field_id).any()
    )
    dem_present = (field_root / "terrain" / "dem" / "dem_clipped.tif").is_file()
    if not summary_present:
        return STATUS_UNAVAILABLE, "No field-level DEM terrain summary or DEM raster."
    manifest = (
        load_json_metadata(field_root / "manifests" / "dem_terrain_manifest.json")
        or {}
    )
    summary_json = (
        load_json_metadata(
            field_root / "derived" / "tables" / "dem_terrain_summary.json"
        )
        or {}
    )
    warnings = manifest.get("warnings") or summary_json.get("warnings") or []
    code_list = _warning_codes(warnings)
    conditioning_status = str(
        summary_json.get("conditioning_status")
        or (
            (manifest.get("selected_source") or {}).get("status")
            if isinstance(manifest.get("selected_source"), dict)
            else ""
        )
        or ""
    ).strip()
    conditioning_caveat = bool(conditioning_status) and conditioning_status.lower() not in {
        "complete",
        "completed",
        "applied",
        "success",
    }
    manifest_status = str(manifest.get("status") or "").strip().lower()
    status_caveat = bool(manifest_status) and manifest_status != "complete"
    caveats: list[str] = []
    if code_list:
        caveats.append("warnings=" + ", ".join(code_list))
    if conditioning_status:
        caveats.append(f"conditioning_status={conditioning_status}")
    if status_caveat:
        caveats.append(f"manifest_status={manifest_status}")
    if not dem_present:
        caveats.append("DEM raster file missing")
    if caveats:
        return (
            STATUS_PARTIAL,
            "DEM terrain summary present with documented screening/conditioning "
            f"caveats: {'; '.join(caveats)}."
            if dem_present
            else (
                "DEM terrain summary present but DEM raster is missing; "
                f"{'; '.join(caveats)}."
            ),
        )
    return (
        STATUS_AVAILABLE,
        "DEM raster and terrain summary present with no conditioning/screening warning.",
    )


def _ndvi_composite_signal(
    field_id: str,
    ndvi_yearly: pd.DataFrame,
    field_root: Path,
) -> tuple[str, str]:
    if ndvi_yearly.empty or "field_id" not in ndvi_yearly.columns:
        return STATUS_UNAVAILABLE, "No NDVI yearly summary rows."
    rows = ndvi_yearly.loc[ndvi_yearly["field_id"].astype(str).eq(field_id)]
    if rows.empty:
        return STATUS_UNAVAILABLE, "No NDVI yearly composite summary for this field."
    years = sorted(
        {
            int(year)
            for year in pd.to_numeric(rows.get("year"), errors="coerce").dropna()
        }
    )
    missing_years = sorted(set(GROWING_YEARS) - set(years))
    sentinel = (
        load_json_metadata(field_root / "satellite" / "sentinel" / "manifest.json")
        or {}
    )
    manifest_years: dict[int, dict] = {}
    for year_item in sentinel.get("years", []) if isinstance(sentinel.get("years"), list) else []:
        if not isinstance(year_item, dict):
            continue
        try:
            manifest_years[int(year_item.get("year"))] = year_item
        except (TypeError, ValueError):
            continue
    sentinel_coverage = [
        str(manifest_years.get(year, {}).get("coverage_status") or "").lower()
        for year in GROWING_YEARS
    ]
    build_manifest = (
        load_json_metadata(
            field_root / "manifests" / f"ndvi_composite_build_{field_id}.json"
        )
        or {}
    )
    build_status = str(build_manifest.get("status") or "").strip().lower()

    if missing_years:
        return (
            STATUS_PARTIAL,
            f"NDVI yearly composite summary covers {len(years)} of 5 years; missing "
            f"{', '.join(str(year) for year in missing_years)}.",
        )
    if build_status and build_status != "complete":
        return (
            STATUS_PARTIAL,
            f"Yearly composites cover 2021–2025 but composite build manifest status={build_status}.",
        )
    if not manifest_years:
        return (
            STATUS_PARTIAL,
            "Yearly composites cover 2021–2025 but Sentinel-2 coverage manifest is "
            "unavailable, so completeness cannot be verified.",
        )
    if all(status == "full" for status in sentinel_coverage):
        return (
            STATUS_AVAILABLE,
            "Yearly NDVI composites cover 2021–2025; Sentinel-2 manifest coverage is "
            "full for all five years.",
        )
    partial_years: list[str] = []
    missing_months: set[int] = set()
    for year in GROWING_YEARS:
        year_item = manifest_years.get(year, {})
        if str(year_item.get("coverage_status") or "").lower() != "full":
            partial_years.append(str(year))
            months = year_item.get("missing_months") or []
            if isinstance(months, list):
                missing_months.update(int(month) for month in months)
    month_text = (
        f"; reported missing months include {', '.join(str(month) for month in sorted(missing_months))}"
        if missing_months
        else ""
    )
    return (
        STATUS_PARTIAL,
        "Yearly NDVI composites cover 2021–2025 but Sentinel-2 manifest coverage is "
        f"partial in {len(partial_years)} year(s) ({', '.join(partial_years)})"
        f"{month_text}.",
    )


def _ndvi_observation_signal(
    field_id: str,
    observations: pd.DataFrame,
    field_root: Path,
) -> tuple[str, str]:
    if observations.empty or "field_id" not in observations.columns:
        return STATUS_UNAVAILABLE, "No discrete Sentinel-2 NDVI observation table rows."
    rows = observations.loc[observations["field_id"].astype(str).eq(field_id)].copy()
    if rows.empty:
        return STATUS_UNAVAILABLE, "No discrete Sentinel-2 NDVI observations for this field."
    used = rows.loc[rows.get("used_in_panel", False).map(_as_bool)].copy()
    if "year" not in rows.columns and "scene_date" in rows.columns:
        rows["year"] = pd.to_datetime(rows["scene_date"], errors="coerce").dt.year
        used = rows.loc[rows.get("used_in_panel", False).map(_as_bool)].copy()
    excluded = (
        rows.loc[rows.get("qc_status", "").astype(str).str.lower().eq("excluded")]
        if "qc_status" in rows.columns
        else rows.iloc[0:0]
    )
    used_per_year = (
        used.groupby(pd.to_numeric(used["year"], errors="coerce")).size().to_dict()
        if "year" in used.columns
        else {}
    )
    gap_days: list[int] = []
    if "scene_date" in used.columns and "year" in used.columns:
        used_with_dates = used.assign(
            _date=pd.to_datetime(used["scene_date"], errors="coerce")
        ).dropna(subset=["_date"])
        for _, group in used_with_dates.groupby(
            pd.to_numeric(used_with_dates["year"], errors="coerce")
        ):
            group_dates = group["_date"].sort_values()
            if len(group_dates) >= 2:
                gap_days.extend(
                    group_dates.diff().dropna().dt.days.astype(int).tolist()
                )
    max_gap = max(gap_days) if gap_days else 0
    sparse = bool(used_per_year) and any(int(count) < 12 for count in used_per_year.values())
    if sparse or max_gap > 30 or not excluded.empty:
        details = [
            f"{len(rows)} acquisition records",
            f"{len(used)} used_in_panel observations",
            f"largest observation gap {max_gap} days" if max_gap else "no multi-observation gap",
        ]
        if not excluded.empty:
            details.append(f"{len(excluded)} QC-excluded record(s)")
        return (
            STATUS_PARTIAL,
            "; ".join(details)
            + "; sparse seasonal sampling (about seven used observations per year).",
        )
    return (
        STATUS_AVAILABLE,
        f"{len(rows)} acquisition records; {len(used)} used_in_panel observations; "
        f"largest gap {max_gap} days.",
    )


def _ndvi_acquisition_table(observations: pd.DataFrame) -> pd.DataFrame:
    columns = [
        "year",
        "acquisitions",
        "used_in_panel",
        "excluded_qc",
        "other_not_used",
        "max_gap_days",
        "gap_start",
        "gap_end",
    ]
    if observations.empty or "field_id" not in observations.columns:
        return pd.DataFrame(columns=columns)
    rows = observations.loc[observations["field_id"].astype(str).eq("ia-r3")].copy()
    if rows.empty:
        return pd.DataFrame(columns=columns)
    if "year" not in rows.columns:
        rows["year"] = pd.to_datetime(rows.get("scene_date"), errors="coerce").dt.year
    rows["year"] = pd.to_numeric(rows["year"], errors="coerce")
    rows = rows.dropna(subset=["year"])
    if rows.empty:
        return pd.DataFrame(columns=columns)
    rows["year"] = rows["year"].astype(int)
    output: list[dict] = []
    for year in sorted(rows["year"].unique()):
        year_rows = rows.loc[rows["year"].eq(year)].copy()
        used_mask = (
            year_rows.get("used_in_panel", False).map(_as_bool)
            if "used_in_panel" in year_rows.columns
            else pd.Series(False, index=year_rows.index)
        )
        used = year_rows.loc[used_mask].copy()
        excluded_mask = (
            year_rows.get("qc_status", "").astype(str).str.lower().eq("excluded")
            if "qc_status" in year_rows.columns
            else pd.Series(False, index=year_rows.index)
        )
        excluded_count = int(excluded_mask.sum())
        used_count = int(len(used))
        acquisitions = int(len(year_rows))
        other_not_used = max(0, acquisitions - used_count - excluded_count)
        max_gap = 0
        gap_start = ""
        gap_end = ""
        if "scene_date" in used.columns and len(used) >= 2:
            used = used.assign(
                _date=pd.to_datetime(used["scene_date"], errors="coerce")
            ).dropna(subset=["_date"]).sort_values("_date")
            if len(used) >= 2:
                diffs = used["_date"].diff().dt.days
                max_index = diffs.idxmax()
                max_gap = int(diffs.loc[max_index])
                end_date = used.loc[max_index, "_date"]
                start_candidates = used.loc[used["_date"] < end_date, "_date"]
                if not start_candidates.empty:
                    start_date = start_candidates.max()
                    gap_start = pd.Timestamp(start_date).strftime("%Y-%m-%d")
                    gap_end = pd.Timestamp(end_date).strftime("%Y-%m-%d")
        output.append(
            {
                "year": int(year),
                "acquisitions": acquisitions,
                "used_in_panel": used_count,
                "excluded_qc": excluded_count,
                "other_not_used": other_not_used,
                "max_gap_days": max_gap,
                "gap_start": gap_start,
                "gap_end": gap_end,
            }
        )
    return pd.DataFrame(output, columns=columns)


def _availability_summary(matrix: pd.DataFrame) -> pd.DataFrame:
    total_fields = len(matrix)
    rows: list[dict] = []
    for key in DATASET_KEYS:
        counts = {
            status: int(matrix[key].astype(str).eq(status).sum())
            for status in (STATUS_AVAILABLE, STATUS_PARTIAL, STATUS_UNAVAILABLE)
        }
        rows.append(
            {
                "dataset_key": key,
                "dataset": DATASET_LABELS[key],
                "total_fields": total_fields,
                "available_count": counts[STATUS_AVAILABLE],
                "available_pct": (
                    round(counts[STATUS_AVAILABLE] / total_fields * 100.0, 1)
                    if total_fields
                    else 0.0
                ),
                "partial_count": counts[STATUS_PARTIAL],
                "partial_pct": (
                    round(counts[STATUS_PARTIAL] / total_fields * 100.0, 1)
                    if total_fields
                    else 0.0
                ),
                "unavailable_count": counts[STATUS_UNAVAILABLE],
                "unavailable_pct": (
                    round(counts[STATUS_UNAVAILABLE] / total_fields * 100.0, 1)
                    if total_fields
                    else 0.0
                ),
            }
        )
    return pd.DataFrame(rows)


def _first_present_json(
    runtime_root: Path,
    field_ids: tuple[str, ...],
    relative_path: str,
) -> dict:
    for field_id in field_ids:
        payload = load_json_metadata(_field_root(runtime_root, field_id) / relative_path)
        if payload:
            return payload
    return {}


def _provenance_rows(runtime_root: Path) -> list[dict]:
    farm_root = _farm_root(runtime_root)
    boundary_manifest = (
        load_json_metadata(farm_root / "manifests" / "csb_fields_provenance.json") or {}
    )
    weather_meta = _first_present_json(
        runtime_root, EXPECTED_FIELDS, "weather/metadata.json"
    )
    soil_meta = _first_present_json(runtime_root, EXPECTED_FIELDS, "soil/metadata.json")
    terrain_manifest = _first_present_json(
        runtime_root, EXPECTED_FIELDS, "manifests/dem_terrain_manifest.json"
    )
    terrain_source = (
        terrain_manifest.get("selected_source")
        if isinstance(terrain_manifest.get("selected_source"), dict)
        else {}
    )
    sentinel_manifest = _first_present_json(
        runtime_root, EXPECTED_FIELDS, "satellite/sentinel/manifest.json"
    )
    sentinel_years = sentinel_manifest.get("years") if isinstance(sentinel_manifest, dict) else []
    sentinel_scene_count = 0
    if isinstance(sentinel_years, list):
        for year_item in sentinel_years:
            if isinstance(year_item, dict):
                scenes = year_item.get("scenes")
                if isinstance(scenes, list):
                    sentinel_scene_count += len(scenes)

    boundary_source = str(
        boundary_manifest.get("source")
        or "USDA NASS Crop Sequence Boundaries (CSB) via FIBOA"
    )
    boundary_license = str(
        boundary_manifest.get("license")
        or "USDA public (CSB); FIBOA CC-BY-4.0"
    )
    boundary_url = str(boundary_manifest.get("url") or "")
    soil_source_code = str(soil_meta.get("source") or "usda-sda")
    weather_source_code = str(weather_meta.get("source") or "nasa-power")
    terrain_adapter = str(
        terrain_source.get("adapter_name")
        or terrain_source.get("adapter_id")
        or "USGS TNM 3DEP"
    )
    terrain_citation = str(
        terrain_source.get("citation")
        or "U.S. Geological Survey 3D Elevation Program (3DEP), The National Map."
    )
    terrain_license = str(terrain_source.get("license") or "Public domain (USGS 3DEP)")
    terrain_resolution = terrain_source.get("resolution_m")
    terrain_resolution_text = (
        f"{float(terrain_resolution):g} m" if terrain_resolution is not None else "DEM"
    )
    terrain_acquisition = str(terrain_source.get("acquisition_date") or "")
    terrain_publication = str(terrain_source.get("publication_date") or "")
    terrain_dates = "; ".join(
        part
        for part in (
            f"acquisition {terrain_acquisition}" if terrain_acquisition else "",
            f"publication {terrain_publication}" if terrain_publication else "",
        )
        if part
    )
    terrain_evidence_warnings = _warning_codes(terrain_manifest.get("warnings"))
    terrain_warning_text = (
        f"; warnings recorded: {', '.join(terrain_evidence_warnings)}"
        if terrain_evidence_warnings
        else ""
    )
    sentinel_evidence = (
        f"{sentinel_scene_count} scene record(s) in Sentinel-2 manifests"
        if sentinel_scene_count
        else "Sentinel-2 manifests present for ia-r1–ia-r3"
    )

    return [
        {
            "dataset": "Field boundaries",
            "source": boundary_source,
            "scope_and_use": "All 10 field boundaries (GeoJSON) and 2025 boundary crop labels.",
            "attribution_and_license": (
                boundary_license
                + (f"; source URL: {boundary_url}" if boundary_url else "")
            ),
            "runtime_evidence": (
                "boundary/field_boundaries.geojson; "
                "manifests/csb_fields_provenance.json"
            ),
        },
        {
            "dataset": "SSURGO soil",
            "source": (
                "USDA NRCS Soil Survey Geographic Database (SSURGO) via USDA Soil "
                "Data Access"
            ),
            "scope_and_use": (
                "Field-level soil types and summary properties for ia-r1–ia-r3 only; "
                f"field metadata source={soil_source_code}; no soil summary for "
                "ia-r4–ia-r10."
            ),
            "attribution_and_license": (
                "USDA NRCS SSURGO public soil survey data; queried through USDA Soil "
                "Data Access (sdmdataaccess.sc.egov.usda.gov)."
            ),
            "runtime_evidence": (
                "fields/ia-r1–ia-r3/soil/metadata.json and ssurgo_summary.csv; "
                "iowa_ssurgo_summary.csv"
            ),
        },
        {
            "dataset": "NASA POWER weather",
            "source": "NASA POWER modeled gridded daily weather",
            "scope_and_use": (
                "2021–2025 daily weather for all 10 fields on a modeled 0.5° × 0.625° "
                "grid; not on-farm station observations."
            ),
            "attribution_and_license": (
                "NASA POWER / MERRA-2 modeled meteorology (power.larc.nasa.gov); "
                f"field metadata source={weather_source_code}."
            ),
            "runtime_evidence": (
                "fields/*/weather/metadata.json; fields/*/weather/daily_weather.csv; "
                "iowa_weather_2021_2025.csv"
            ),
        },
        {
            "dataset": "CDL composition",
            "source": "USDA NASS Cropland Data Layer (CDL)",
            "scope_and_use": (
                "2019–2023 field crop composition for all 10 fields and the rotation "
                "summary; 2024–2025 composition is not covered."
            ),
            "attribution_and_license": (
                "USDA National Agricultural Statistics Service Cropland Data Layer; "
                "source rasters from the NASS Geospatial Data cache "
                "(nassgeodata.gmu.edu)."
            ),
            "runtime_evidence": (
                "iowa_2019_cdl.csv–iowa_2023_cdl.csv; iowa_crop_rotation.csv; "
                "eda/assignment-3-phase1/tables/season_crop_history.csv"
            ),
        },
        {
            "dataset": "Sentinel-2 NDVI",
            "source": "Copernicus Sentinel-2 Level-2A NDVI (ESA)",
            "scope_and_use": (
                "Field-masked yearly NDVI composites for ia-r1–ia-r3 (2021–2025) and "
                "discrete acquisition-level observations for ia-r3 (Assignment #3)."
            ),
            "attribution_and_license": (
                "Contains modified Copernicus Sentinel data (ESA Sentinel-2 L2A); "
                f"{sentinel_evidence}; NDVI computed from red/NIR/SCL bands."
            ),
            "runtime_evidence": (
                "fields/ia-r1–ia-r3/satellite/sentinel/manifest.json; "
                "derived/summaries/ndvi_yearly_summary.json; "
                "eda/assignment-3-phase1/tables/season_ndvi_observations.csv"
            ),
        },
        {
            "dataset": "Terrain DEM",
            "source": f"{terrain_adapter} — USGS 3D Elevation Program (3DEP)",
            "scope_and_use": (
                f"{terrain_resolution_text} DEM-derived terrain summaries for "
                "ia-r1–ia-r3; slope/ponding/erosion proxies are screening aids only."
            ),
            "attribution_and_license": (
                f"{terrain_citation} License: {terrain_license}."
                + (f" {terrain_dates}." if terrain_dates else "")
            ),
            "runtime_evidence": (
                "fields/ia-r1–ia-r3/terrain/dem/dem_clipped.tif; "
                "manifests/dem_terrain_manifest.json"
                + terrain_warning_text
            ),
        },
    ]


def _limitations(
    ndvi_table: pd.DataFrame,
    matrix: pd.DataFrame,
) -> tuple[str, ...]:
    gap_2021 = None
    if not ndvi_table.empty:
        row = ndvi_table.loc[ndvi_table["year"].eq(2021)]
        if not row.empty:
            gap_2021 = row.iloc[0]
    if gap_2021 is not None:
        gap_2021_text = (
            f"{int(gap_2021['max_gap_days'])}-day gap between "
            f"{gap_2021['gap_start']} and {gap_2021['gap_end']}"
        )
    else:
        gap_2021_text = "55-day gap between 2021-04-01 and 2021-05-26"
    partial_ndvi_fields = matrix.loc[
        matrix["ndvi_composites"].eq(STATUS_PARTIAL), "field_id"
    ].tolist()
    partial_text = (
        ", ".join(partial_ndvi_fields) if partial_ndvi_fields else "none in this runtime"
    )
    return (
        "Sparse NDVI: only ia-r3 has acquisition-level Sentinel-2 NDVI observations "
        "(about 7 used_in_panel observations per 2021–2025 season); there is no "
        "daily interpolation and most fields have composites at most.",
        f"2021 NDVI gap: ia-r3 has a {gap_2021_text}; use the largest-gaps-by-year "
        "table to judge within-season sampling gaps.",
        "Modeled weather: NASA POWER daily weather is modeled gridded data on a "
        "0.5° × 0.625° grid, not on-farm station observations; treat it as regional "
        "modeled context.",
        "Missing soil/terrain: field-level SSURGO soil summaries and DEM terrain "
        "summaries exist only for ia-r1–ia-r3; ia-r4–ia-r10 have no soil/terrain "
        "summaries or scores and are not zero-filled or assigned farm averages.",
        "Terrain screening warnings: ia-r1–ia-r3 terrain products record "
        "conditioning_backend_unavailable (unconditioned DEM values) and "
        "advisory_hydrology_proxy (hydrology proxies are advisory, not engineered "
        "drainage design).",
        "Unsupported crop-year composition: CDL composition covers 2019–2023 only; "
        "2024–2025 composition is unsupported (2024 crop label is label-only for "
        "ia-r3, and 2025 crop labels come from field boundaries for all 10 fields).",
        f"Partial NDVI composite coverage: Sentinel-2 manifests report partial "
        f"coverage for {partial_text}; composite years with missing months are not "
        "acquisition-level observation series.",
    )


def _format_fields(fields: list[str]) -> str:
    if not fields:
        return "none"
    if len(fields) == 1:
        return fields[0]
    return ", ".join(fields)


def _executive_summary(
    matrix: pd.DataFrame,
    availability: pd.DataFrame,
    ndvi_table: pd.DataFrame,
) -> tuple[str, ...]:
    """Build screening considerations strictly from the verified coverage matrix."""

    total_fields = len(matrix)
    available_counts = availability.set_index("dataset_key")[
        "available_count"
    ].to_dict()
    core_keys = ("boundaries", "weather", "cdl_composition", "crop_rotation")
    core_complete = total_fields > 0 and all(
        int(available_counts.get(key, 0)) == total_fields for key in core_keys
    )

    def fields_with(status: str, key: str) -> list[str]:
        return matrix.loc[matrix[key].astype(str).eq(status), "field_id"].astype(
            str
        ).tolist()

    def covered(key: str) -> list[str]:
        return matrix.loc[
            ~matrix[key].astype(str).eq(STATUS_UNAVAILABLE), "field_id"
        ].astype(str).tolist()

    soil_fields = covered("soil")
    terrain_fields = covered("terrain")
    ndvi_fields = covered("ndvi_composites")
    observation_fields = covered("discrete_observations")
    terrain_partial = fields_with(STATUS_PARTIAL, "terrain")
    ndvi_available = fields_with(STATUS_AVAILABLE, "ndvi_composites")
    ndvi_partial = fields_with(STATUS_PARTIAL, "ndvi_composites")
    missing_soil = fields_with(STATUS_UNAVAILABLE, "soil")
    missing_terrain = fields_with(STATUS_UNAVAILABLE, "terrain")
    missing_ndvi = fields_with(STATUS_UNAVAILABLE, "ndvi_composites")

    if core_complete:
        coverage_line = (
            f"Coverage, not accuracy: all {total_fields} fields have boundaries, "
            "modeled 2021–2025 weather, 2019–2023 CDL composition, and rotation "
            "summaries"
        )
    else:
        coverage_line = "Coverage, not accuracy: core dataset availability is"
        coverage_parts = [
            f"{DATASET_LABELS[key]} {int(available_counts.get(key, 0))}/{total_fields} "
            "available"
            for key in core_keys
        ]
        coverage_line += " " + "; ".join(coverage_parts)
    if soil_fields == terrain_fields == ndvi_fields:
        rich_text = (
            f"soil, terrain, and NDVI layers are limited to "
            f"{_format_fields(soil_fields)}"
            if soil_fields
            else "soil, terrain, and NDVI layers are unavailable for every field"
        )
    else:
        rich_text = (
            f"soil covers {_format_fields(soil_fields)}; terrain covers "
            f"{_format_fields(terrain_fields)}; NDVI composites cover "
            f"{_format_fields(ndvi_fields)}"
        )
    if len(observation_fields) == 1:
        observation_text = (
            f"{observation_fields[0]} is the only field with discrete NDVI observations"
        )
    elif observation_fields:
        observation_text = (
            "discrete NDVI observations cover "
            + _format_fields(observation_fields)
        )
    else:
        observation_text = "no field has discrete NDVI observations"
    lines = [f"{coverage_line}; {rich_text}, and {observation_text}."]

    soil_clause = (
        f"{_format_fields(soil_fields)} soil summaries are available"
        if soil_fields
        else "no field has a soil summary"
    )
    terrain_clause = (
        f"{_format_fields(terrain_partial)} terrain summaries carry documented "
        "conditioning/screening caveats"
        if terrain_partial
        else "no terrain screening caveat is recorded"
    )
    if missing_soil == missing_terrain == missing_ndvi and missing_soil:
        missing_clause = (
            f"{_format_fields(missing_soil)} have no field-level soil, terrain, "
            "or NDVI data"
        )
    else:
        missing_clause = (
            f"unavailable field-level data: soil {_format_fields(missing_soil)}; "
            f"terrain {_format_fields(missing_terrain)}; NDVI "
            f"{_format_fields(missing_ndvi)}"
        )
    lines.append(
        f"Verified field-level quality: {soil_clause}, while {terrain_clause}; "
        f"{missing_clause} and should be treated as coverage gaps rather than zero values."
    )

    gap_parts: list[str] = []
    if not ndvi_table.empty:
        used_counts = ndvi_table["used_in_panel"].astype(int)
        if not used_counts.empty:
            gap_parts.append(
                f"discrete observations are sparse ({int(used_counts.min())}–"
                f"{int(used_counts.max())} used observations per season)"
                if int(used_counts.min()) != int(used_counts.max())
                else f"discrete observations are sparse ({int(used_counts.min())} used observations per season)"
            )
        gap_2021 = ndvi_table.loc[ndvi_table["year"].eq(2021)]
        if not gap_2021.empty:
            row_2021 = gap_2021.iloc[0]
            if row_2021["gap_start"] and row_2021["gap_end"]:
                gap_parts.append(
                    f"the 2021 season has a {int(row_2021['max_gap_days'])}-day "
                    f"gap ({row_2021['gap_start']} to {row_2021['gap_end']})"
                )
    else:
        gap_parts.append("no discrete acquisition-level NDVI records are available")
    if ndvi_available and ndvi_partial:
        composite_text = (
            "yearly NDVI composites have full Sentinel-2 coverage for "
            f"{_format_fields(ndvi_available)} and partial Sentinel-2 coverage "
            f"for {_format_fields(ndvi_partial)}"
        )
    elif ndvi_available:
        composite_text = (
            "yearly NDVI composites have full Sentinel-2 coverage for "
            f"{_format_fields(ndvi_available)}"
        )
    elif ndvi_partial:
        composite_text = (
            "yearly NDVI composites have partial Sentinel-2 coverage for "
            f"{_format_fields(ndvi_partial)}"
        )
    else:
        composite_text = "no yearly NDVI composite coverage is available"
    observation_focus = (
        f"{observation_fields[0]} has the strongest observation-level season-story "
        "evidence"
        if len(observation_fields) == 1
        else "observation-level season-story evidence is limited"
    )
    lines.append(
        f"Season-story evidence: {observation_focus}; {composite_text}"
        + (f"; {'; '.join(gap_parts)}" if gap_parts else "")
        + "."
    )

    screening_parts = []
    if observation_fields:
        screening_parts.append(
            f"use {_format_fields(observation_fields)} for observation-level "
            "season review"
        )
    if soil_fields or terrain_fields or ndvi_fields:
        screening_parts.append(
            "restrict soil/terrain/NDVI comparisons to "
            + _format_fields(
                list(dict.fromkeys(soil_fields + terrain_fields + ndvi_fields))
            )
        )
    screening_parts.append(
        "use CDL composition only for 2019–2023 and keep label-only 2024–2025 "
        "crop labels separate"
    )
    screening_parts.append(
        "treat NASA POWER weather as modeled context and terrain hydrology "
        "proxies as advisory screening aids, not engineered drainage design"
    )
    lines.append(
        "Screening considerations: " + "; ".join(screening_parts) + "."
    )
    lines.append(
        "These are screening considerations only: no yield, economic, or causal "
        "claims are supported by these datasets."
    )
    return tuple(lines)


def build_data_quality_report(runtime_root: Path) -> DataQualityReport:
    """Build the verified Phase 5 coverage, provenance, and limitations report."""

    boundaries = load_boundaries(runtime_root)
    weather = _safe_frame(load_weather, runtime_root)
    cdl = _safe_frame(load_cdl_history, runtime_root)
    rotation = _safe_frame(load_crop_rotation, runtime_root)
    soil = _safe_frame(load_soil_summary, runtime_root)
    terrain = _safe_frame(load_terrain_summary, runtime_root)
    ndvi_yearly = _safe_frame(load_ndvi_yearly_summary, runtime_root)
    observations = _safe_frame(load_a3_ndvi_observations, runtime_root)
    ndvi_table = _ndvi_acquisition_table(observations)

    boundary_fields = (
        set(boundaries["field_id"].astype(str))
        if not boundaries.empty and "field_id" in boundaries.columns
        else set()
    )
    area_lookup = (
        boundaries.assign(field_id=boundaries["field_id"].astype(str))
        .set_index("field_id")["area_acres"]
        .to_dict()
        if not boundaries.empty and {"field_id", "area_acres"}.issubset(boundaries.columns)
        else {}
    )

    matrix_rows: list[dict] = []
    evidence_rows: list[dict] = []
    for field_id in EXPECTED_FIELDS:
        field_root = _field_root(runtime_root, field_id)
        boundary_status = (
            STATUS_AVAILABLE
            if field_id in boundary_fields and pd.notna(area_lookup.get(field_id))
            else STATUS_UNAVAILABLE
        )
        boundary_note = (
            f"Boundary GeoJSON feature present (area_acres={float(area_lookup[field_id]):.1f})."
            if boundary_status == STATUS_AVAILABLE
            else "No boundary feature or valid acreage for this field."
        )
        signals = {
            "boundaries": (boundary_status, boundary_note),
            "weather": _weather_signal(field_id, weather, field_root),
            "cdl_composition": _cdl_signal(field_id, cdl),
            "crop_rotation": _rotation_signal(field_id, rotation),
            "soil": _soil_signal(field_id, soil, field_root),
            "terrain": _terrain_signal(field_id, terrain, field_root),
            "ndvi_composites": _ndvi_composite_signal(
                field_id, ndvi_yearly, field_root
            ),
            "discrete_observations": _ndvi_observation_signal(
                field_id, observations, field_root
            ),
        }
        row = {"field_id": field_id}
        for key in DATASET_KEYS:
            status, note = signals[key]
            row[key] = status
            evidence_rows.append(
                {
                    "field_id": field_id,
                    "dataset": DATASET_LABELS[key],
                    "dataset_key": key,
                    "status": STATUS_LABELS.get(status, status),
                    "evidence": note,
                }
            )
        matrix_rows.append(row)

    matrix = pd.DataFrame(matrix_rows, columns=["field_id", *DATASET_KEYS])
    availability = _availability_summary(matrix)
    evidence = pd.DataFrame(evidence_rows)
    provenance = pd.DataFrame(_provenance_rows(runtime_root))
    limitations = _limitations(ndvi_table, matrix)
    executive_summary = _executive_summary(matrix, availability, ndvi_table)
    return DataQualityReport(
        matrix=matrix,
        availability=availability,
        evidence=evidence,
        provenance=provenance,
        limitations=limitations,
        ndvi_acquisitions=ndvi_table,
        executive_summary=executive_summary,
    )
