#!/usr/bin/env python3
"""Export one companion to a portable .cabundle file.

Usage:
    python export_companion.py <companion_id> [--scope base|full]
                               [--out DIR]
                               [--passphrase-file FILE]

base = definition + avatar + referenced voice asset (identity only)
full = base + chat log, memory, retained speech clips, photo gallery

Full-scope bundles contain personal history and are always encrypted;
a passphrase is mandatory for them. Supply it via --passphrase-file or
COMPANION_BUNDLE_PASSPHRASE (never on the command line). Base bundles
are encrypted only when a passphrase is supplied.
"""

import argparse
import sys

from app.companion_bundle import (
    BundleError,
    SCOPE_BASE,
    SCOPE_FULL,
    export_bundle,
    resolve_passphrase,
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
    parser.add_argument(
        "--passphrase-file",
        default=None,
        help="file holding the bundle passphrase (or use "
        "COMPANION_BUNDLE_PASSPHRASE); required for --scope full",
    )
    args = parser.parse_args(argv)

    try:
        passphrase = resolve_passphrase(
            args.passphrase_file,
            prompt=f"Bundle passphrase for {args.companion_id} "
            f"(scope {args.scope}): ",
            required=args.scope == SCOPE_FULL,
        )
        bundle_path, manifest = export_bundle(
            args.companion_id,
            scope=args.scope,
            out_dir=args.out,
            passphrase=passphrase,
        )
    except BundleError as exc:
        print(f"export failed: {exc}", file=sys.stderr)
        return 1

    total = sum(entry["bytes"] for entry in manifest["files"])
    print(f"bundle:   {bundle_path}")
    print(f"scope:    {manifest['scope']}")
    print(f"files:    {len(manifest['files'])} ({total:,} bytes)")
    print(f"encrypt:  {'yes' if manifest.get('encrypted') else 'no'}")
    if manifest["voice_assets"]:
        print(f"voices:   {', '.join(manifest['voice_assets'])}")
    for note in manifest["notes"]:
        print(f"note:     {note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
