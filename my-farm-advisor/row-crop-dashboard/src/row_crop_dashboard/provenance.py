"""Hashing, deterministic serialization, and provenance helpers."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

from .dependencies import relative_to_runtime, sha256_file


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def file_record(path: str | Path, runtime_base: Path) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file():
        return {
            "relative_path": relative_to_runtime(path, runtime_base),
            "exists": False,
            "bytes": 0,
            "sha256": None,
        }
    return {
        "relative_path": relative_to_runtime(path, runtime_base),
        "exists": True,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def hash_path_list(paths: Iterable[Path], runtime_base: Path) -> dict[str, Any]:
    """Hash a deterministic list of files as one combined digest."""
    records = []
    total_bytes = 0
    for path in sorted({Path(item) for item in paths}, key=lambda p: str(p)):
        record = file_record(path, runtime_base)
        records.append(record)
        total_bytes += int(record["bytes"])
    digest = hashlib.sha256()
    for record in records:
        digest.update(
            f"{record['relative_path']}\0{record['sha256'] or 'MISSING'}\n".encode("utf-8")
        )
    return {
        "file_count": len(records),
        "total_bytes": total_bytes,
        "combined_sha256": digest.hexdigest(),
        "missing_count": sum(1 for record in records if not record["exists"]),
    }


def to_json_safe(value: Any) -> Any:
    """Convert numpy/pandas scalars and missing values to JSON-safe values."""
    if isinstance(value, dict):
        return {str(key): to_json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_json_safe(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return None if math.isnan(number) or math.isinf(number) else number
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    return value


def write_json(path: str | Path, data: dict[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(to_json_safe(data), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def write_csv(frame: pd.DataFrame, path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(target, index=False, na_rep="", lineterminator="\n")
