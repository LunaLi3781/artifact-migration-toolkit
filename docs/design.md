# Storage and recovery model

The source is an exported file tree. It can be removed from the exercise
after a successful capture and an independent vault check. A real operator
should retain a known-good original and a second backup until the destination
has passed its own application-level checks.

## What a snapshot represents

The following files make up one portable vault.

| Path | Purpose |
| --- | --- |
| `format` | The literal marker `artifact-toolkit/v1` |
| `objects/<first two hex digits>/<sha256>` | Raw bytes, shared across all snapshots |
| `manifests/<snapshot-id>.json` | Canonical index of relative file names, sizes and SHA-256 digests |
| `staging/` | Transient files created while reading a source |
| `quarantine/<run-id>/<relative path>` | Originals preserved during an explicit repair |

The manifest has a `format` string and a `files` array. Each entry has `path`,
`size` in bytes and `sha256` in lowercase hex. File names use forward slashes.
Entries are sorted by path in Unicode code point order. Object keys are sorted.
JSON is UTF-8 with no extra spaces and one trailing LF. The snapshot ID is the
lowercase SHA-256 digest of these exact bytes. No timestamps, absolute paths or
random run IDs enter the manifest.

A repeat capture reads and verifies every file. It stores new content only once.
This saves space across releases but still requires reading unchanged data.
An unsuccessful capture may leave unreferenced blobs. The manifest is the
commit record. A new one becomes visible only after object and sidecar checks
and a second scan for source changes. This version has no automatic garbage
collection.

## Integrity boundaries

- Keep the full ID in a trusted record outside the vault. An ID obtained from an
  untrusted vault cannot authenticate a publisher. The format has no signatures
  or encryption.
- Snapshot checks optional `.sha256` and `.sha512` files against the adjacent
  artifact. The first whitespace-delimited field must be the hexadecimal digest.
  An orphan, mismatch or sidecar over 4 KiB blocks the snapshot. Other metadata,
  including legacy checksum files, is preserved as opaque content.
- `check` validates the pinned manifest, every referenced object, and the
  supported sidecars. `verify` checks the destination against the pinned
  manifest even if a stored blob has since become unavailable.
- The tool rejects traversal, absolute names, duplicate entries, case-folding
  and Unicode normalization collisions, links and special files. It rejects
  some otherwise legal names to improve portability.
- Treat all paths as trusted, exclusive local locations. Concurrent mutation,
  adversarial filesystem changes, mount aliases, abrupt power loss and
  filesystem-specific naming rules are outside the guarantees. Use a frozen
  export. The second scan is a best-effort change detector.

## Repair sequence

1. Load and validate the pinned manifest. Optionally select the direct contents
   of exact Maven version directories. The group ID maps dots to slashes.
2. Compare existing files by size and SHA-256. Scan the destination for unsafe
   paths and untracked files. Return a read-only plan unless `--apply` is set.
3. Stop before any writes if changed files exist without `--repair`. Preflight
   all objects needed by this repair. Unrelated objects are outside this check.
4. Copy the original conflicting bytes into a fresh quarantine folder. Confirm
   each digest and flush the file before replacing the destination.
5. Stream into a temporary file beside the target, check size and digest, flush
   and atomically replace that one file. Recheck all selected files afterward.

The whole repository is not one transaction. If a process stops, completed files
remain in place and the next invocation verifies them before continuing. A hard
kill can leave a temporary file, which will be reported as an extra in a target.
Inspect unexpected files manually. Nothing prunes them. Protect quarantine copies
with the same access rules used for backup data.

## Resource usage

The copy buffer is 1 MiB. Manifest construction, comparison, path validation
and JSON reporting retain data proportional to the file count in memory. Large
directories are sorted. A scoped restore still scans the destination to detect
path conflicts. The current implementation is sequential and intended for
testing on local exports before evaluation at larger scales.

## Interpreting the drill

The sample begins with synthetic jars, POMs, two checksum files per module and
a shared notice. Its first partial restore and the following full restore show
how a completed coordinate can be reused. A unit test separately injects a
write error between files. The Java exercise checks one restored class with
a local Java source launcher. It does not resolve a transitive dependency
graph, rebuild a repository manager's indexes or prove a production recovery
objective.

To compare runs, record OS, Python, JDK, storage, module count and dataset size.
Keep independent measurements for capture, comparison, repair and verification.
Repeat runs on the same data and report the distribution. A single timing is
useful for troubleshooting but insufficient to define a service-level target.
