#!/usr/bin/env python3
"""Canonical content digest for vendored/stripped payload trees.

SCHEME (this file IS the spec — do not reimplement it from prose):
  For every regular file under ROOT, excluding __pycache__/ *.pyc .DS_Store:
    line = f"{mode:o} {sha256hex(content)} {relpath}\n"
  relpath relative to ROOT, forward-slash, NO "./" prefix, NO trailing
  whitespace; lines sorted BYTEWISE by relpath (locale collation and bytewise
  order disagree on mixed-case names and silently fork the digest); digest =
  sha256 of the concatenated lines.

Distinct from the trio repo's mirror_diff_zero hook (which hashes git blob
OIDs from HEAD trees and needs a git repo): this works on any tree on disk —
reader-stripped mirrors, seeded profile homes, tarball extracts.

Usage:
  python3 mirror_digest.py ROOT                   # prints hex + file count
  python3 mirror_digest.py ROOT --expect HEX      # exit 1 on mismatch

Blessed constants must be self-evident by construction: hash each payload
subtree rooted at its own directory (a combined digest over a scratch dir
assembled by `cp -r` hides a scope degree of freedom).
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path


def digest_tree(root: Path) -> tuple[str, int]:
    lines: list[tuple[bytes, bytes]] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts or path.suffix == ".pyc" or path.name == ".DS_Store":
            continue
        rel = path.relative_to(root).as_posix()
        mode = path.stat().st_mode & 0o777
        h = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append((rel.encode(), f"{mode:o} {h} {rel}\n".encode()))
    lines.sort(key=lambda t: t[0])
    digest = hashlib.sha256(b"".join(l for _, l in lines)).hexdigest()
    return digest, len(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("root", help="tree root; paths are relative to this")
    ap.add_argument("--expect", help="hex digest to assert")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"ERROR: not a directory: {root}", file=sys.stderr)
        return 2
    digest, count = digest_tree(root)
    print(f"{digest} {count}")
    if args.expect and digest != args.expect:
        print(f"MISMATCH: expected {args.expect}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
