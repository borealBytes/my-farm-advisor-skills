#!/usr/bin/env python3
"""Build the read-only Phase 3 synthesis for the Assignment 2 profile.

The builder reads only the approved Phase 2 CSVs, the A4 geometry addendum CSVs,
and ``run_manifest.json``.  It refuses to run if any approved figure or table hash
differs from the frozen snapshot, and it never writes outside
``<profile>/synthesis/``.

Usage::

    python scripts/build_synthesis.py --profile assignment2
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

MODULE_ROOT = Path(__file__).resolve().parent.parent
if str(MODULE_ROOT) not in sys.path:
    sys.path.insert(0, str(MODULE_ROOT))

from src.load import DataError, load_profile, resolve_data_root
from src.synthesis import (
    SynthesisError,
    build_synthesis,
    resolve_output_dir,
)


def _resolve_profile(name_or_path: str) -> Path:
    candidate = Path(name_or_path).expanduser()
    if candidate.is_file():
        return candidate.resolve()
    return (MODULE_ROOT / "profiles" / f"{name_or_path}.json").resolve()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build the read-only Phase 3 synthesis from approved outputs."
    )
    parser.add_argument(
        "--profile",
        default="assignment2",
        help="Profile name under profiles/ or a path to a profile JSON (default: assignment2)",
    )
    parser.add_argument(
        "--data-root",
        default=None,
        help="Runtime root containing data-pipeline/ (default: DATA_PIPELINE_DATA_ROOT)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Phase 2 output directory (default: <data-root>/data-pipeline/eda/field-comparison/<profile>)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        profile_path = _resolve_profile(args.profile)
        profile = load_profile(profile_path)
        data_root = resolve_data_root(args.data_root)
        output_dir = resolve_output_dir(
            profile["profile"], explicit=args.out, data_root=str(data_root)
        )
        print("Phase 3 field-comparison synthesis")
        print(f"  profile : {profile['profile']} ({profile_path})")
        print(f"  data    : {data_root}")
        print(f"  output  : {output_dir}")
        print(f"  synthesis: {output_dir / 'synthesis'}")

        paths = build_synthesis(
            profile=profile,
            profile_path=profile_path,
            data_root=data_root,
            output_dir=output_dir,
        )
    except (DataError, SynthesisError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("  approved Phase 2 figures and tables match the frozen snapshot")
    for label, path in paths.items():
        print(f"  wrote {label}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
