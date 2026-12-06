"""CLI for the service supervisor.

    python -m app.services up [web|tts] [--dry-run]
    python -m app.services down [web|tts]
    python -m app.services status
    python -m app.services logs <web|tts> [-n LINES]

Without a service name, up/down act on every owned service (tts
before web on up, reverse on down). Exit code is non-zero when any
service failed to reach its target state.
"""

from __future__ import annotations

import argparse
import sys

from app.services import (
    build_specs,
    start_service,
    stop_service,
    tail_log,
)

ORDER_UP = ["tts", "web"]
ORDER_DOWN = ["web", "tts"]


def _select(specs: dict, name: str | None) -> list:
    if name is None:
        return [specs[n] for n in ORDER_UP if n in specs]
    if name not in specs:
        available = ", ".join(sorted(specs)) or "(none)"
        print(
            f"service {name!r} is not owned on this machine "
            f"(owned: {available})",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return [specs[name]]


def cmd_up(args) -> int:
    specs = build_specs()
    targets = _select(specs, args.name)
    failures = 0
    for spec in targets:
        result = start_service(spec, dry_run=args.dry_run)
        action = result["action"]
        if action in ("failed", "still-running"):
            failures += 1
            marker = "FAIL"
        else:
            marker = " ok "
        detail = result.get("detail", "")
        if action == "dry-run":
            detail = "would run: " + " ".join(result.get("argv", []))
        print(f"[{marker}] {spec.name}: {action} {detail}".rstrip())
    return 1 if failures else 0


def cmd_down(args) -> int:
    specs = build_specs()
    if args.name is None:
        # Reverse launch order; only services present in the registry.
        targets = [s for n in ORDER_DOWN if (s := specs.get(n))]
    else:
        targets = _select(specs, args.name)
    failures = 0
    for spec in targets:
        result = stop_service(spec, force=args.force)
        action = result["action"]
        if action in ("still-running", "refused-external"):
            failures += 1
            marker = "FAIL"
        else:
            marker = " ok "
        print(
            f"[{marker}] {spec.name}: {action} "
            f"{result.get('detail', '')}".rstrip()
        )
    return 1 if failures else 0


def cmd_status(_args) -> int:
    specs = build_specs()
    failures = 0
    for name in ORDER_UP:
        if name not in specs:
            continue
        status = specs[name].status()
        state = status["state"]
        marker = {"running": " ok ", "stopped": "skip"}.get(
            state, "warn"
        )
        if state == "running-external":
            failures += 1
        pid = status["pid"] or "-"
        print(
            f"[{marker}] {name}: {state} "
            f"(pid={pid}, port={status['port']}, log={status['log']})"
        )
    return 1 if failures else 0


def cmd_logs(args) -> int:
    specs = build_specs()
    if args.name not in specs:
        print(
            f"service {args.name!r} is not owned on this machine",
            file=sys.stderr,
        )
        return 2
    print(tail_log(args.name, lines=args.lines))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.services",
        description="Cross-platform supervisor for companion-ai services.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    up = sub.add_parser("up", help="start services")
    up.add_argument("name", nargs="?")
    up.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would launch without starting anything",
    )
    up.set_defaults(func=cmd_up)

    down = sub.add_parser("down", help="stop services")
    down.add_argument("name", nargs="?")
    down.add_argument(
        "--force",
        action="store_true",
        help=(
            "also stop processes the supervisor did not start "
            "(port-based fallback)"
        ),
    )
    down.set_defaults(func=cmd_down)

    status = sub.add_parser("status", help="report service states")
    status.set_defaults(func=cmd_status)

    logs = sub.add_parser("logs", help="print recent service log lines")
    logs.add_argument("name")
    logs.add_argument("-n", "--lines", type=int, default=40)
    logs.set_defaults(func=cmd_logs)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
