#!/usr/bin/env bash
# macOS double-click entry point: Finder runs .command files in Terminal.
# All logic lives in start.sh so the two never drift.
exec bash "$(dirname "$0")/start.sh" "$@"
