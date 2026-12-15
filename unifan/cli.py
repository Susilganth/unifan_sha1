"""CLI and GUI entrypoints for UniFan."""

from __future__ import annotations

import argparse
import json
import sys

from .client import UniFanClient


def main_gui() -> None:
    from .gui import launch_gui

    launch_gui()


def main_ctl(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="unifan-ctl", description="UniFan CLI controller")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Show detected backends, fans, and temperatures")
    sub.add_parser("auto", help="Restore automatic fan control")
    p_set = sub.add_parser("set", help="Set manual fan speed percentage (0-100)")
    p_set.add_argument("percent", type=float)
    p_prof = sub.add_parser("profile", help="Set ACPI platform_profile")
    p_prof.add_argument("name", type=str)

    args = parser.parse_args(argv)
    client = UniFanClient()

    if args.command == "status":
        resp = client.request({"cmd": "status"})
    elif args.command == "auto":
        resp = client.request({"cmd": "set_auto"})
    elif args.command == "set":
        resp = client.request({"cmd": "set_manual", "percent": args.percent})
    elif args.command == "profile":
        resp = client.request({"cmd": "set_platform_profile", "profile": args.name})
    else:
        return 1

    print(json.dumps(resp, indent=2))
    return 0 if resp.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main_ctl())
