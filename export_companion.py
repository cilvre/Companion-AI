#!/usr/bin/env python3
"""Export one companion to a portable .cabundle file.

Usage:
    python export_companion.py <companion_id> [--scope base|full]
                               [--out DIR]

base = definition + avatar + referenced voice asset (identity only)
full = base + chat log, memory, retained speech clips, photo gallery
"""

import argparse
import sys

from app.companion_bundle import (
    BundleError,
    SCOPE_BASE,
    SCOPE_FULL,
    export_bundle,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("companion_id")
    parser.add_argument(
        "--scope",
        choices=(SCOPE_BASE, SCOPE_FULL),
        default=SCOPE_BASE,
    )
    parser.add_argument("--out", default=None, help="output directory")
    args = parser.parse_args(argv)

    try:
        bundle_path, manifest = export_bundle(
            args.companion_id,
            scope=args.scope,
            out_dir=args.out,
        )
    except BundleError as exc:
        print(f"export failed: {exc}", file=sys.stderr)
        return 1

    total = sum(entry["bytes"] for entry in manifest["files"])
    print(f"bundle:   {bundle_path}")
    print(f"scope:    {manifest['scope']}")
    print(f"files:    {len(manifest['files'])} ({total:,} bytes)")
    if manifest["voice_assets"]:
        print(f"voices:   {', '.join(manifest['voice_assets'])}")
    for note in manifest["notes"]:
        print(f"note:     {note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
