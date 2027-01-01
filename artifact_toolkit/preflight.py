"""Read-only export assessment. No vault, networking or output files required."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import __version__
from .repository import sidecar_checks
from .storage import Entry, Failure, PathIndex, disjoint, read_file, root, scan


def assess(source: Path | str, target: Path | str | None = None, *, details: int = 0) -> dict:
    """Estimate a fresh vault and, optionally, writes to an existing destination.

    Only a missing destination is treated as empty. Every source file is hashed.
    Target-only files are counted, never read or removed. Counts describe logical
    file sizes, not filesystem blocks or a guarantee of sufficient free space.
    """
    if type(details) is not int or not 0 <= details <= 1000:
        raise Failure("Details must be a number between 0 and 1000")
    source = root(source)
    if target is not None:
        target = root(target)
        try:
            disjoint(source, target)
        except Failure as exc:
            raise Failure("Use separate, non-nested source and destination directories") from exc

    samples = []
    total_issues = 0

    def note(kind, path):
        nonlocal total_issues
        total_issues += 1
        if len(samples) < details:
            samples.append({"kind": kind, "path": path})

    before = scan(source)
    if not before:
        raise Failure("Missing or empty source export")
    if target is not None:
        index = PathIndex()
        for name in before:
            index.add(name)
        present = scan(target, index)
    entries = [Entry(name, *read_file(source / name)) for name in sorted(before)]
    blobs = {e.sha256: e.size for e in entries}
    size = sum(e.size for e in entries)
    unique = sum(blobs.values())
    checks = dict(valid=0, mismatch=0, orphan=0, oversized=0)
    for name, issue in sidecar_checks(entries, lambda e: source / e.path):
        checks[issue or "valid"] += 1
        if issue:
            note("checksum_" + issue, name)

    blocked = any(checks[k] for k in ("orphan", "oversized", "mismatch"))
    result = {
        "format": "artifact-preflight/v1", "version": __version__,
        "status": "blocked" if blocked else "ready",
        "source": {"files": len(entries), "bytes": size, "unique_objects": len(blobs),
                   "vault_payload_bytes": unique, "duplicate_bytes": size - unique},
        "checksums": checks,
    }
    if target is not None:
        plan = dict(matched=0, missing=0, changed=0, extra=0,
                    write_bytes=0, quarantine_bytes=0)
        for entry in entries:
            if entry.path not in present:
                problem = "missing"
            else:
                actual = read_file(target / entry.path)
                if actual == (entry.size, entry.sha256):
                    plan["matched"] += 1
                    continue
                problem = "changed"
                plan["quarantine_bytes"] += actual[0]
            plan[problem] += 1
            plan["write_bytes"] += entry.size
            note(problem, entry.path)
        for name in sorted(present.keys() - before.keys()):
            plan["extra"] += 1
            note("extra", name)
        if present != scan(target):
            raise Failure("Destination changed during assessment")
        result["target"] = plan
        if not blocked and (plan["changed"] or plan["extra"]):
            result["status"] = "review"

    if before != scan(source):
        raise Failure("Source changed during assessment")
    if details:
        result.update(samples=samples, omitted=total_issues - len(samples))
    return result


def command(args) -> int:
    """Keep filesystem diagnostics out of the default report, even on failure."""
    try:
        if not 0 <= args.details <= 1000:
            raise Failure("--details must be in the range 0 to 1000")
        result = assess(args.source, args.target, details=args.details)
        if args.html:
            from .preflight_report import render
            sys.stdout.buffer.write(render(result).encode("utf-8"))
        else:
            print(json.dumps(result, indent=2))
        return 0 if result["status"] == "ready" else 1
    except (OSError, Failure, ValueError, RuntimeError) as exc:
        if not 0 <= args.details <= 1000:
            message = "--details must be in the range 0 to 1000"
        elif args.details:
            message = str(exc)
        else:
            message = ("Could not assess export. Check for missing, empty, overlapping, "
                       "unsafe or changing directories. Use --details 10 for local diagnostics.")
        print(json.dumps({"status": "error", "error": message}), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Preflight interrupted.", file=sys.stderr)
        return 130
