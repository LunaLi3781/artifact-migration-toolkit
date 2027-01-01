"""Command-line interface. Every successful command emits JSON unless --id-only."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .repository import check, restore, snapshot, verify
from .storage import Failure


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="artifact_toolkit",
                                description="Migrate and recover offline artifact repositories.")
    p.add_argument("--version", action="version", version=__version__)
    cmds = p.add_subparsers(dest="action", required=True)
    pre = cmds.add_parser("preflight", help="Read-only export checks and migration estimates")
    pre.add_argument("source", type=Path, help="Frozen export of regular files")
    pre.add_argument("--target", type=Path, help="Compare with a separate destination")
    mode = pre.add_mutually_exclusive_group()
    mode.add_argument("--details", type=int, default=0, metavar="N",
                      help="Include at most N relative paths in local JSON (0 to 1000)")
    mode.add_argument("--html", action="store_true",
                      help="Print an offline bilingual report with aggregate counts only")
    snap = cmds.add_parser("snapshot", help="Capture a read-only export into a vault")
    snap.add_argument("source", type=Path)
    snap.add_argument("vault", type=Path)
    snap.add_argument("--id-only", action="store_true", help="Print only the snapshot ID")
    for action, desc in [
        ("check", "Verify manifest, objects and published SHA-256/SHA-512 checksums"),
        ("verify", "Compare a target against a snapshot (exit 1 on drift)"),
        ("restore", "Plan a migration or repair. No changes unless --apply is given"),
    ]:
        sub = cmds.add_parser(action, help=desc, description=desc)
        sub.add_argument("vault", type=Path)
        sub.add_argument("snapshot_id")
        if action != "check":
            sub.add_argument("target", type=Path)
            sub.add_argument("--gav", action="append", metavar="GROUP:ARTIFACT:VERSION",
                             help="Only this exact Maven version directory. Repeatable.")
        if action == "restore":
            sub.add_argument("--apply", action="store_true", help="Write missing files")
            sub.add_argument("--repair", action="store_true",
                             help="Also quarantine and replace changed files")
    demo = cmds.add_parser("demo", help="Run a fault and recovery drill in a new directory")
    demo.add_argument("folder", type=Path)
    demo.add_argument("--modules", type=int, default=40, help="Number of modules (2 to 5000)")
    demo.add_argument("--java", action="store_true",
                      help="Build and consume a synthetic fixture with a JDK 17+")
    return p


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    if args.action == "preflight":
        from .preflight import command
        return command(args)
    try:
        if args.action == "snapshot":
            obj = snapshot(args.source, args.vault)
            if args.id_only:
                print(obj["snapshot"])
                return 0
        elif args.action == "check":
            obj = check(args.vault, args.snapshot_id)
        elif args.action == "verify":
            obj = verify(args.vault, args.snapshot_id, args.target, args.gav)
        elif args.action == "restore":
            obj = restore(args.vault, args.snapshot_id, args.target, args.gav,
                          apply=args.apply, repair=args.repair)
        else:
            from .drill import run
            obj = run(args.folder, args.modules, args.java)
        print(json.dumps(obj, indent=2, ensure_ascii=True))
        return 1 if obj.get("status") == "drift" else 0
    except (OSError, Failure, ValueError, RuntimeError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted. Repeat the command to resume.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
