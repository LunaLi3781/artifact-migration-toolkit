# Artifact Migration & Recovery Toolkit

**Can you recover a build dependency if the original repository goes offline?**

This Python CLI snapshots a directory of exported artifacts and rebuilds it on
another machine. It checks file contents, identifies missing or changed files,
and can repair just one Maven version. The original server can be offline during
recovery. Everything runs locally with the Python standard library.

[中文上手指南](README.zh-CN.md) · [Storage and recovery design](docs/design.md) · [Example drill results](docs/example/drill.json)

## Try the offline drill

From the project root, with Python 3.10 or newer, choose a **new** output folder.

```sh
python3 -m artifact_toolkit demo drill
```

Open `drill/report.html` in a browser to compare the before and after states.
The report works offline in English and Chinese. `drill/drill.json` contains
the counts, hashes, per-step timings and verification results.

To actually compile and use a recovered JAR, add a JDK 17 or later on your PATH.
This command reproduces the scenario in the checked-in sample.

```sh
python3 -m artifact_toolkit demo drill-java --modules 120 --java
```

The drill builds a synthetic Maven-layout export, snapshots it twice, and removes
its temporary source. It restores one coordinate and resumes the migration. Then
it flips a byte in one JAR while preserving its size and modification time, and
deletes a POM in a different module. The drill checks that restoring the first
coordinate leaves the other fault alone. It recovers the missing POM, verifies
the whole tree and repeats the restore. The optional Java check runs a tiny
client against the JAR built by the drill. The ordinary repository commands never
execute the contents of artifacts.

| Observation | Recorded run |
| --- | ---: |
| Synthetic Maven modules | 120 |
| Files verified after recovery | 600 of 600 |
| Distinct stored blobs | 481 |
| Published SHA-256 sidecars checked | 240 |
| New blobs on a second snapshot | 0 |
| Files replaced or reconstructed during repair | 2 |
| Files written on a repeated restore | 0 |
| Java client result | `Scale.convert(6) = 42` |

These are functional checks on small, generated files. Timings and JAR digests
can vary by machine and Java compiler. This run makes no claim about production
throughput or external adoption.

## Check a migration before you create a vault

Available in the 0.2 development build. Use the completed drill above as a
synthetic source. Choose an unused path for the destination.

```sh
python3 -m artifact_toolkit preflight drill/destination --target new-copy
python3 -m artifact_toolkit preflight drill/destination --target new-copy --html > preflight.html
```

Compare a static export against a destination without copying files. See the
deduplicated payload estimate, checksum failures, conflicts, missing files and
bytes needed for repairs and quarantine. The default output omits paths and
hashes. Store reports outside both directories. A missing destination is
treated as empty. Read the [preflight guide](docs/preflight.md) for exit codes,
local diagnostics, limitations and a reproducible estimate check.

## Move an offline export

Use an authorized, quiescent export of regular files. Keep the export, vault and
destination in separate, non-overlapping directories. Start with a disposable
destination under your control. Avoid live repository data directories.

```sh
# 1. Capture. Save the snapshot ID separately from the vault.
SID=$(python3 -m artifact_toolkit snapshot ./export ./vault --id-only)
echo "$SID"

# 2. Check. To migrate to another machine, copy the entire vault there
# and supply the previously saved SID from a trusted record.
python3 -m artifact_toolkit check ./vault "$SID"

# 3. Preview before writing. The first command makes no changes.
python3 -m artifact_toolkit restore ./vault "$SID" ./destination
python3 -m artifact_toolkit restore ./vault "$SID" ./destination --apply

# 4. Compare the entire destination with the snapshot.
python3 -m artifact_toolkit verify ./vault "$SID" ./destination
```

If a write is interrupted, repeat the same command. Each matching file is
re-hashed and skipped. Different existing files block the write until you
explicitly request repair.

### Repair a single Maven version

Use the literal group, artifact and version from the export. The example
coordinate below is present in the demo. To run it against that demo, set
`SID` to the snapshot ID printed by the demo and use the demo's paths.

```sh
GAV=org.example.fixture:fixture-0000:1.0.0
python3 -m artifact_toolkit verify drill/vault "$SID" drill/destination --gav "$GAV"
python3 -m artifact_toolkit restore drill/vault "$SID" drill/destination --gav "$GAV"
python3 -m artifact_toolkit restore drill/vault "$SID" drill/destination --gav "$GAV" --apply --repair
```

- `--gav` selects direct files in that exact Maven version directory, including classifiers and sidecars. Repeat it to select more versions. No dependency graph is resolved.
- `--apply` creates missing files. Add `--repair` to save conflicting originals under `vault/quarantine/<run-id>/` before replacing them.
- Untracked files are reported and left in place. A full verification reports drift while they remain.
- `verify` compares the target with a pinned manifest. `check` reads every referenced vault object. Run both when validating an entire backup and its restoration.

| Exit code | Meaning |
| --- | --- |
| 0 | Success, including a read-only preview. Look at `before` for planned changes. |
| 1 | Preflight needs review or is blocked, or differences remain in `verify` or after an applied restore. |
| 2 | Invalid input, blocked operation, integrity failure or I/O error. |
| 130 | Interrupted. Inspect the destination and repeat when ready. |

## Scope and limitations

This version supports exported filesystem trees. It has no remote server API,
credential handling, ACL migration, index reconstruction, dependency resolution
or package publication. It preserves bytes and paths. File permissions,
timestamps, ownership and empty folders are outside the snapshot. Existing
symlinks, special files and ambiguous paths are rejected.

Use exclusive access to the directories during each operation. A snapshot ID
checks integrity against a value that you trust. It cannot prove who produced
the files. Keep a protected copy of the vault on separate storage. Review the
[failure cases and trust assumptions](docs/design.md) before using real data.

## Development

```sh
python3 -m unittest discover -s tests -v
python3 -m artifact_toolkit --help
```

No installation is required. With local build tooling available, `python3 -m pip install .` also exposes `artifact-toolkit`. See [Contributing](CONTRIBUTING.md)
for test and data-handling guidelines.

Licensed under [Apache-2.0](LICENSE).

## Share a drill result

Open a GitHub issue with the **Recovery drill feedback** form. Share the toolkit version, environment, commands and aggregate counts from synthetic inputs only. See the [v0.1.0 validation notes](docs/release-v0.1.0.md) for the expected behavior.
