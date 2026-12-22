"""Compare current runtime files with the approved Phase 2 baseline manifest."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from .dependencies import sha256_file


def load_baseline_manifest(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    required = {"relative_path", "bytes", "sha256", "mtime_ns"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Baseline manifest {path} missing columns: {sorted(missing)}")
    return frame


def compare_runtime_to_baseline(
    runtime_base: Path,
    baseline_manifest_path: Path,
    expected_new_prefixes: list[str] | None = None,
    hash_all: bool = False,
) -> dict[str, Any]:
    """Check baseline files for missing/changed content and scan for new files.

    Fast mode checks recorded size and mtime_ns first and hashes only files whose
    metadata differs. ``hash_all=True`` recomputes SHA-256 for every baseline
    file.
    """
    baseline = load_baseline_manifest(baseline_manifest_path)
    baseline_paths = set(baseline["relative_path"].astype(str))
    changed: list[dict[str, Any]] = []
    missing: list[str] = []
    metadata_changed_but_same_hash = 0
    hash_checked = 0
    for row in baseline.itertuples(index=False):
        relative = str(row.relative_path)
        path = runtime_base / relative
        if not path.is_file():
            missing.append(relative)
            continue
        stat = path.stat()
        metadata_same = (
            int(stat.st_size) == int(row.bytes)
            and int(stat.st_mtime_ns) == int(row.mtime_ns)
        )
        if hash_all or not metadata_same:
            hash_checked += 1
            current_sha = sha256_file(path)
            if current_sha != str(row.sha256):
                changed.append(
                    {
                        "relative_path": relative,
                        "baseline_sha256": str(row.sha256),
                        "current_sha256": current_sha,
                        "baseline_bytes": int(row.bytes),
                        "current_bytes": int(stat.st_size),
                    }
                )
            elif not metadata_same:
                metadata_changed_but_same_hash += 1

    new_files: list[str] = []
    for root_name in ["growers", "shared", "eda"]:
        root = runtime_base / root_name
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(runtime_base).as_posix()
            if relative not in baseline_paths:
                new_files.append(relative)
    prefixes = tuple(prefix.rstrip("/") + "/" for prefix in (expected_new_prefixes or []))
    expected_new = [
        relative
        for relative in new_files
        if not prefixes or any(relative.startswith(prefix) for prefix in prefixes)
    ]
    unexpected_new = [
        relative
        for relative in new_files
        if prefixes and not any(relative.startswith(prefix) for prefix in prefixes)
    ]
    return {
        "baseline_manifest": str(baseline_manifest_path),
        "baseline_file_count": int(len(baseline)),
        "verification_mode": "sha256_all" if hash_all else "size_mtime_plus_hash_on_mismatch",
        "sha256_recomputed_count": int(hash_checked),
        "baseline_files_changed": len(changed),
        "baseline_files_missing": len(missing),
        "metadata_changed_but_same_hash": metadata_changed_but_same_hash,
        "changed_files": changed,
        "missing_files": missing,
        "new_files_total": len(new_files),
        "new_files": new_files,
        "expected_new_files": len(expected_new),
        "unexpected_new_files": unexpected_new,
        "expected_new_prefixes": list(prefixes),
        "preserved": len(changed) == 0 and len(missing) == 0 and not unexpected_new,
    }
