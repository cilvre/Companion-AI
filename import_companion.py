#!/usr/bin/env python3
"""Import a companion from a .cabundle file.

Conflict rules (see docs/companion-export-design.md):
  - voice assets merge silently (content-addressed)
  - an existing definition aborts unless --force
  - existing data is skipped unless --replace-data (old data -> trash/)

The import refuses while a chat app is answering on the local port;
stop it first (app.services down) or pass --allow-live.

Encrypted bundles prompt for their passphrase; use --passphrase-file or
COMPANION_BUNDLE_PASSPHRASE for non-interactive use.
"""

import argparse
import sys

from app.companion_bundle import BundleError, import_bundle


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", help="path to a .cabundle file")
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing definition (diff shown on abort)",
    )
    parser.add_argument(
        "--replace-data",
        action="store_true",
        help="replace existing data; previous data moves to trash/",
    )
    parser.add_argument(
        "--allow-live",
        action="store_true",
        help="skip the running-app safety check",
    )
    parser.add_argument(
        "--passphrase-file",
        default=None,
        help="file holding the bundle passphrase (or use "
        "COMPANION_BUNDLE_PASSPHRASE); encrypted bundles otherwise "
        "prompt for it",
    )
    args = parser.parse_args(argv)

    try:
        report = import_bundle(
            args.bundle,
            force=args.force,
            replace_data=args.replace_data,
            allow_live=args.allow_live,
            passphrase_file=args.passphrase_file,
        )
    except BundleError as exc:
        print(f"import failed: {exc}", file=sys.stderr)
        return 1

    print(f"companion: {report['companion_id']} (scope {report['scope']})")
    for item in report["imported"]:
        print(f"imported: {item}")
    for item in report["skipped"]:
        print(f"skipped:  {item}")
    for note in report["notes"]:
        print(f"note:     {note}")
    print(
        "reminder: set this machine's speech provider in System Setup "
        "if voice is not already configured (see: python -m app.doctor)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
