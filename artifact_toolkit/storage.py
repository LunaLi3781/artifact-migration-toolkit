"""Portable paths, deterministic manifests and atomic file writes.

Use an offline export and exclusive access. These guards reject existing links.
They are not a sandbox against another process replacing a directory mid-run.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
import unicodedata
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import BinaryIO, Iterator

CHUNK = 1024 * 1024
FORMAT = "artifact-toolkit/v1"
SHA256 = re.compile(r"[0-9a-f]{64}")
RESERVED = {"con", "aux", "prn", "nul"} | {
    f"{name}{i}" for name in ("com", "lpt") for i in range(1, 10)
}


class Failure(Exception):
    """Refused operation or repository inconsistency."""


@dataclass(frozen=True)
class Entry:
    path: str
    size: int
    sha256: str


def path_key(path: str) -> str:
    return unicodedata.normalize("NFC", path).casefold()


def validate_path(path: str) -> None:
    if not isinstance(path, str) or not path or len(path.split("/")) > 128:
        raise Failure(f"Invalid path: {path!r}")
    for part in path.split("/"):
        if (not part or part[-1] in ". " or
                part.split(".")[0].lower() in RESERVED or
                re.search(r'[\\:*?"<>|\x00-\x1f\x7f\ud800-\udfff]', part)):
            raise Failure(f"Unsafe or non-portable path: {path!r}")


def assert_no_links(path: Path) -> None:
    """Reject links, including dangling links at any existing level."""
    for item in (*reversed(path.parents), path):
        if item.is_symlink() or getattr(item, "is_junction", lambda: False)():
            raise Failure(f"Refusing linked path: {item}")


def root(value: str | Path) -> Path:
    path = Path(value).expanduser().absolute()
    if ".." in path.parts:
        # Resolve parent traversal only after checking any link before it.
        assert_no_links(path)
        path = Path(os.path.abspath(path))
    assert_no_links(path)
    if path.exists() and not path.is_dir():
        raise Failure(f"Expected a directory: {path}")
    return path


def disjoint(left: Path, right: Path) -> None:
    a, b = (path_key(p.resolve().as_posix()).rstrip("/") + "/" for p in (left, right))
    if a.startswith(b) or b.startswith(a):
        raise Failure("Use separate, non-nested directories for the vault and repository")


class PathIndex:
    """Detect case, Unicode and file/directory collisions before any restore."""

    def __init__(self) -> None:
        self.seen: dict[str, tuple[str, bool]] = {}

    def add(self, name: str, directory: bool = False) -> None:
        validate_path(name)
        pieces = name.split("/")
        for i in range(1, len(pieces) + 1):
            part = "/".join(pieces[:i])
            value = (part, i < len(pieces) or directory)
            prev = self.seen.setdefault(path_key(part), value)
            if prev != value:
                raise Failure(f"Ambiguous paths: {prev[0]!r} and {part!r}")


def scan(base: Path, index: PathIndex | None = None) -> dict[str, tuple]:
    """Return relative file names and mutation indicators, never file contents."""
    index = index or PathIndex()
    files = {}
    if not base.exists():
        return files

    def visit(folder: Path) -> None:
        for child in sorted(folder.iterdir()):
            name = child.relative_to(base).as_posix()
            info = child.lstat()
            is_dir = stat.S_ISDIR(info.st_mode)
            if (not (is_dir or stat.S_ISREG(info.st_mode)) or
                    getattr(child, "is_junction", lambda: False)()):
                raise Failure(f"Refusing linked or special file: {name}")
            index.add(name, is_dir)
            if is_dir:
                visit(child)
            else:
                files[name] = (info.st_dev, info.st_ino, info.st_size,
                               info.st_mtime_ns, info.st_ctime_ns)

    visit(base)
    return files


def read_file(path: Path, output: BinaryIO | None = None) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    if not stat.S_ISREG(path.lstat().st_mode):
        raise Failure(f"Expected regular file: {path}")
    with path.open("rb") as stream:
        while data := stream.read(CHUNK):
            digest.update(data)
            size += len(data)
            if output is not None:
                output.write(data)
    return size, digest.hexdigest()


@contextmanager
def staged(folder: Path) -> Iterator[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=folder, prefix=".artifact-tmp-")
    os.close(handle)
    temp = Path(name)
    try:
        yield temp
    finally:
        temp.unlink(missing_ok=True)


def sync(stream: BinaryIO) -> None:
    stream.flush()
    os.fsync(stream.fileno())


def copy_checked(source: Path, target: Path, expected: tuple[int, str],
                 *, replace: bool = False) -> None:
    assert_no_links(target)
    with staged(target.parent) as temp:
        with temp.open("wb") as out:
            observed = read_file(source, out)
            if observed != expected:
                raise Failure(f"Content changed or corrupt: {source}")
            sync(out)
        if not replace and target.exists():
            raise Failure(f"Destination appeared during copy: {target}")
        os.replace(temp, target)


def encode(entries: list[Entry]) -> bytes:
    body = {"format": FORMAT, "files": [asdict(e) for e in entries]}
    return (json.dumps(body, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False, allow_nan=False) + "\n").encode()


def decode(data: bytes, snapshot_id: str) -> list[Entry]:
    if hashlib.sha256(data).hexdigest() != snapshot_id:
        raise Failure("Manifest differs from the requested snapshot ID")
    try:
        body = json.loads(data)
        if (not isinstance(body, dict) or body.get("format") != FORMAT or
                not isinstance(body.get("files"), list) or not body["files"]):
            raise Failure("Bad format or empty manifest")
        entries = [Entry(**record) for record in body["files"]]
    except (ValueError, TypeError, RecursionError) as exc:
        raise Failure("Invalid manifest") from exc
    index = PathIndex()
    previous = ""
    for item in entries:
        index.add(item.path)
        if (item.path <= previous or type(item.size) is not int or item.size < 0
                or not isinstance(item.sha256, str) or not SHA256.fullmatch(item.sha256)):
            raise Failure(f"Invalid, unsorted or duplicate entry: {item.path!r}")
        previous = item.path
    if data != encode(entries):
        raise Failure("Manifest is not canonical")
    return entries


class Vault:
    """An immutable snapshot catalog backed by shared SHA-256 blobs."""

    def __init__(self, path: str | Path, *, create: bool = False):
        self.base = root(path)
        marker = self.base / "format"
        assert_no_links(marker)
        if create and (not self.base.exists() or not any(self.base.iterdir())):
            self.base.mkdir(parents=True, exist_ok=True)
            with marker.open("x", encoding="ascii") as fd:
                fd.write(FORMAT)
        if not marker.is_file() or marker.read_bytes() != FORMAT.encode():
            raise Failure("Use an empty folder or an existing artifact vault")

    def blob(self, digest: str) -> Path:
        if not SHA256.fullmatch(digest):
            raise Failure("Invalid object digest")
        file = self.base / "objects" / digest[:2] / digest
        assert_no_links(file)
        return file

    def manifest(self, snapshot_id: str) -> Path:
        if not SHA256.fullmatch(snapshot_id):
            raise Failure("Expected a full lowercase 64-character snapshot ID")
        file = self.base / "manifests" / (snapshot_id + ".json")
        assert_no_links(file)
        return file

    def load(self, snapshot_id: str) -> list[Entry]:
        file = self.manifest(snapshot_id)
        if not file.is_file():
            raise Failure(f"Manifest missing: {snapshot_id}")
        return decode(file.read_bytes(), snapshot_id)

    def commit(self, entries: list[Entry]) -> str:
        raw = encode(entries)
        sid = hashlib.sha256(raw).hexdigest()
        file = self.manifest(sid)
        if file.exists():
            if not file.is_file() or file.read_bytes() != raw:
                raise Failure("Existing manifest is damaged")
        else:
            with staged(file.parent) as temp:
                with temp.open("wb") as out:
                    out.write(raw)
                    sync(out)
                os.replace(temp, file)
        return sid

    def put(self, source: Path, name: str) -> tuple[Entry, bool]:
        staging = self.base / "staging"
        assert_no_links(staging)
        with staged(staging) as temp:
            with temp.open("wb") as stream:
                size, digest = read_file(source, stream)
                sync(stream)
            file = self.blob(digest)
            added = not file.exists()
            if added:
                file.parent.mkdir(parents=True, exist_ok=True)
                os.replace(temp, file)
            if read_file(file) != (size, digest):
                raise Failure(f"Vault object failed verification: {digest}")
            return Entry(name, size, digest), added
