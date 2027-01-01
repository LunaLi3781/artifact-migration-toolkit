# Migration preflight

Use this check before making a vault or changing a destination. The command reads a frozen filesystem export. It never contacts a repository server or executes the files it finds. Python 3.10 or later is enough.

## Start with synthetic data

From the project root, choose fresh paths for the drill and report. Keep redirected output outside both trees. Shell redirection opens the file before Python starts.

```sh
python3 -m artifact_toolkit demo trial
python3 -m artifact_toolkit preflight trial/destination
python3 -m artifact_toolkit preflight trial/destination --target new-copy --html > readiness.html
```

The last command treats a nonexistent destination as empty and leaves it absent. Check the spelling of the path. Opening the report requires no network connection. Use the language switch for English or Chinese.

## Compare your own export

Only use exports you are authorized to inspect. Keep writers paused and use separate, non-nested source and target directories. Avoid live repository server storage. This comparison covers the whole tree. It does not resolve Maven dependencies.

```sh
python3 -m artifact_toolkit preflight ./export --target ./destination
```

| Exit | Status | Interpretation |
| --- | --- | --- |
| 0 | ready | No detected blockers or conflicts. Missing files alone are normal for a new migration. |
| 1 | review | Existing content differs or destination-only files remain. Inspect before writing. |
| 1 | blocked | A supported checksum is orphaned, too large or incorrect. Fix the export first. This takes precedence over review. |
| 2 | error | The scan could not finish reliably. No report is emitted. Check stderr locally. |
| 130 | interrupted | Restart with stable inputs. |

Both review and blocked produce a report. Capture the exit code even if you redirect stdout. A successful preflight says nothing about free space, permissions for a later write, publisher authenticity, or application compatibility.

**Local diagnostics.** Add `--details 20` to request at most 20 relative path findings. The maximum is 1,000. Problems are ordered by source checksum failure, expected path difference and extra file. One path may have several findings. `omitted` counts findings beyond the limit. Diagnostic errors can include absolute paths. The HTML mode excludes this option. Default JSON and HTML reports omit paths, artifact identifiers, content and hashes. Review even the counts and sizes before sharing.

## Estimates

- `source.vault_payload_bytes` counts each distinct file content once in a new vault, including sidecars. An existing vault may need less. Zero-length files still count as objects.
- `source.duplicate_bytes` is the difference between the logical source size and the estimated payload. The estimate omits filesystem allocation, staging, manifests and quarantine.
- `target.write_bytes` sums the **source** sizes of missing and changed paths. It assumes all conflicts are repaired. The estimate is hypothetical when capture is blocked.
- `target.quarantine_bytes` sums the **destination** sizes of files that would be replaced. Those bytes belong in the vault. Target-only files are counted but never removed.
- `checksums` counts .sha256 and .sha512 sidecars using the same first-token and 4 KiB rules as snapshot. Files without sidecars are allowed. Two valid sidecars can refer to the same artifact.
- Without `--target`, the target section is absent. The command streams file contents, retains indexes proportional to path count and rescans both directories for changes. It assumes exclusive access. It cannot provide a point-in-time view of a live repository.

## Reproduce the sample

The [sample JSON](example/preflight.json) and [offline report](example/preflight.html) use a generated 120-module fixture. The following steps change only a temporary copy. Run from the repository root with JDK 17+ and a fresh output directory.

```sh
python3 -m artifact_toolkit demo validation --modules 120 --java
python3 - <<'PY'
import shutil
import tempfile
from pathlib import Path
from artifact_toolkit.preflight import assess
from artifact_toolkit.repository import snapshot, restore

source = Path("validation/destination").resolve()
with tempfile.TemporaryDirectory() as tmp:
    destination = Path(tmp).resolve() / "copy"
    vault = destination.parent / "vault"
    shutil.copytree(source, destination)
    jar = next(destination.rglob("fixture-0000-1.0.0.jar"))
    data = jar.read_bytes()
    jar.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    next(destination.rglob("fixture-0001-1.0.0.pom")).unlink()
    estimate = assess(source, destination)
    print(estimate)
    assert estimate["status"] == "review"
    saved = snapshot(source, vault)
    assert saved["new_bytes"] == estimate["source"]["vault_payload_bytes"]
    run = restore(vault, saved["snapshot"], destination, apply=True, repair=True)
    assert run["written_bytes"] == estimate["target"]["write_bytes"]
    original = vault / run["quarantine"] / jar.relative_to(destination)
    assert original.stat().st_size == estimate["target"]["quarantine_bytes"]
    assert assess(source, destination)["target"]["write_bytes"] == 0
PY
```

In the recorded local run, 598 files matched, one JAR had changed and one POM was missing. The estimates and measured values agreed at 76,664 payload bytes, 907 repair bytes and 699 quarantine bytes. Compiler versions can change JAR sizes. This exercises synthetic inputs only.
