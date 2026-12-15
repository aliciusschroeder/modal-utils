#!/usr/bin/env python3
"""
Scan the codebase for Registry instances and their registration calls,
then generate per-module .pyi stubs for IDE autocomplete.

Supports three registration patterns:
  1. registry.register("key", value)
  2. @registry("key") on class/function definitions
  3. registry("key", value) direct call for instances

Usage:
    uv run python scripts/generate_stubs.py
    uv run python scripts/generate_stubs.py --dry-run
    uv run python scripts/generate_stubs.py --verbose
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from modal_utils.scripts.generate_stubs import run

# ──────────────────── Config ────────────────────
SRC_ROOT = Path("src")
# ────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        description="Generate .pyi stubs for Registry instances"
    )
    parser.add_argument("--src", default=str(SRC_ROOT), help="Source root directory")
    parser.add_argument("--dry-run", action="store_true", help="Print without writing")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    src = Path(args.src)
    if not src.exists():
        print(f"Source root not found: {src}", file=sys.stderr)
        sys.exit(1)

    generated = run(src, dry_run=args.dry_run, verbose=args.verbose)
    if not args.dry_run:
        print(f"\nDone. Generated {len(generated)} stub(s).")


if __name__ == "__main__":
    main()
