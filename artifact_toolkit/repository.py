"""Snapshot a repository, compare a copy and repair only damaged artifacts."""
from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path
from typing import Callable

from .storage import (
    CHUNK, Entry, Failure, PathIndex, Vault, assert_no_links, copy_checked,
    disjoint, read_file, root, scan,
)


def sidecar_checks(entries: list[Entry], locate: Callable[[Entry], Path]):
    """Yield (path, problem or None) using the same rules on disk and in a vault."""
    files = {e.path: e for e in entries}
    for e in entries:
        parent, _, ext = e.path.rpartition(".")
        if ext not in ("sha256", "sha512"):
            continue
        if parent not in files:
            yield e.path, "orphan"
            continue
        if e.size > 4096:
            yield e.path, "oversized"
            continue
        with locate(e).open("rb") as stream:
            data = stream.read(4097)
        if len(data) > 4096:
            yield e.path, "oversized"
            continue
        tokens = data.split()
        expected = files[parent].sha256
        if ext == "sha512":
            h = hashlib.sha512()
            with locate(files[parent]).open("rb") as f:
                while block := f.read(CHUNK):
                    h.update(block)
            expected = h.hexdigest()
        valid = tokens and tokens[0].lower() == expected.encode("ascii")
        yield e.path, None if valid else "mismatch"


def _sidecars(vault: Vault, entries: list[Entry]) -> int:
    count = 0
    messages = {"orphan": "Orphaned checksum", "oversized": "Oversized checksum",
                "mismatch": "Checksum mismatch"}
    for name, problem in sidecar_checks(entries, lambda e: vault.blob(e.sha256)):
        if problem:
            raise Failure(f"{messages[problem]}: {name}")
        count += 1
    return count


def snapshot(source: str | Path, store: str | Path) -> dict:
    source, store = root(source), root(store)
    disjoint(source, store)
    before = scan(source)
    if not before:
        raise Failure("Missing or empty source repository")
    vault = Vault(store, create=True)
    entries, added, new_bytes = [], 0, 0
    for name in sorted(before):
        entry, created = vault.put(source / name, name)
        entries.append(entry)
        if created:
            added += 1
            new_bytes += entry.size
    checksums = _sidecars(vault, entries)
    if before != scan(source):
        raise Failure("Source changed. Quiesce writers and take a new snapshot.")
    return {"snapshot": vault.commit(entries), "files": len(entries),
            "bytes": sum(e.size for e in entries), "new_objects": added,
            "new_bytes": new_bytes, "sidecars_checked": checksums}


def _check(vault: Vault, entries: list[Entry]) -> dict:
    seen = {}
    for e in entries:
        if e.sha256 not in seen:
            blob = vault.blob(e.sha256)
            if not blob.is_file():
                raise Failure(f"Missing vault object for {e.path}")
            seen[e.sha256] = read_file(blob)
        if seen[e.sha256] != (e.size, e.sha256):
            raise Failure(f"Damaged vault object for {e.path}")
    return {"objects_checked": len(seen),
            "bytes_checked": sum(size for size, _ in seen.values())}


def check(store: str | Path, sid: str) -> dict:
    vault = Vault(store)
    entries = vault.load(sid)
    return {"snapshot": sid, "files": len(entries), **_check(vault, entries),
            "sidecars_checked": _sidecars(vault, entries), "status": "ok"}


def _folders(gavs: list[str] | None, entries: list[Entry]) -> set[str]:
    folders = set()
    available = {e.path.rpartition("/")[0] for e in entries}
    for gav in gavs or []:
        fields = gav.split(":")
        if (len(fields) != 3 or
                not all(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.+-]*", s)
                        for s in fields) or ".." in fields[0] or fields[0].endswith(".")):
            raise Failure(f"Expected literal group:artifact:version, got {gav!r}")
        group, name, version = fields
        folder = "/".join((group.replace(".", "/"), name, version))
        if folder not in available:
            raise Failure(f"No files for this exact Maven coordinate: {gav}")
        folders.add(folder)
    return folders


def _compare(entries: list[Entry], target: Path, folders: set[str]) -> dict:
    index = PathIndex()
    for entry in entries:
        index.add(entry.path)
    present = scan(target, index)
    expected = {e.path for e in entries}
    extra = sorted(p for p in present if p not in expected and
                   (not folders or p.rpartition("/")[0] in folders))
    changes = []
    for e in entries:
        if e.path not in present:
            changes.append({"kind": "missing", "path": e.path, "expected": e.sha256})
        else:
            size, digest = read_file(target / e.path)
            if (size, digest) != (e.size, e.sha256):
                changes.append({"kind": "changed", "path": e.path, "expected": e.sha256,
                                "actual": digest, "actual_bytes": size})
    missing = sum(item["kind"] == "missing" for item in changes)
    return {"status": "drift" if changes or extra else "ok",
            "files": len(entries), "matched": len(entries) - len(changes),
            "missing": missing, "changed": len(changes) - missing,
            "extra": extra, "differences": changes}


def _inputs(store: str | Path, sid: str, target: str | Path, gavs: list[str] | None):
    vault = Vault(store)
    target = root(target)
    disjoint(vault.base, target)
    entries = vault.load(sid)
    folders = _folders(gavs, entries)
    if folders:
        entries = [e for e in entries if e.path.rpartition("/")[0] in folders]
    return vault, target, entries, folders


def verify(store: str | Path, sid: str, target: str | Path,
           gavs: list[str] | None = None) -> dict:
    _, target, entries, folders = _inputs(store, sid, target, gavs)
    return {"snapshot": sid, "scope": gavs or ["*"], **_compare(entries, target, folders)}


def restore(store: str | Path, sid: str, target: str | Path,
            gavs: list[str] | None = None, *, apply: bool = False,
            repair: bool = False) -> dict:
    """A new empty target gives a migration. Repeating the operation resumes it."""
    vault, target, entries, folders = _inputs(store, sid, target, gavs)
    before = _compare(entries, target, folders)
    by_path = {e.path: e for e in entries}
    pending = [by_path[d["path"]] for d in before["differences"]]
    result = {"snapshot": sid, "scope": gavs or ["*"], "before": before,
              "selected_bytes": sum(e.size for e in pending),
              "needs_repair_flag": bool(before["changed"] and not repair),
              "written": 0, "written_bytes": 0, "quarantine": None}
    if not apply:
        return {**result, "status": "preview"}
    if result["needs_repair_flag"]:
        raise Failure("Changed files found. Review the preview, then use --apply --repair "
                      "to preserve the originals and replace them.")
    # Only objects needed for this repair are required. Recheck while streaming.
    _check(vault, pending)
    quarantine = vault.base / "quarantine" / uuid.uuid4().hex
    if before["changed"]:
        assert_no_links(quarantine)
        for diff in before["differences"]:
            if diff["kind"] == "changed":
                name = diff["path"]
                copy_checked(target / name, quarantine / name,
                             (diff["actual_bytes"], diff["actual"]))
        result["quarantine"] = quarantine.relative_to(vault.base).as_posix()
    for e, diff in zip(pending, before["differences"]):
        dest = target / e.path
        changed = diff["kind"] == "changed"
        if changed and read_file(dest) != (diff["actual_bytes"], diff["actual"]):
            raise Failure(f"Concurrent update detected: {e.path}")
        copy_checked(vault.blob(e.sha256), dest, (e.size, e.sha256), replace=changed)
        result["written"] += 1
        result["written_bytes"] += e.size
    after = _compare(entries, target, folders)
    return {**result, "after": after, "status": after["status"]}
