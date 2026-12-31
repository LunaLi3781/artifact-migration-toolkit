# Artifact Migration & Recovery Toolkit v0.1.0

Take a snapshot of an exported Maven repository, restore it offline and repair one version at a time. The CLI runs with Python 3.10 or later and uses the standard library. No remote repository credentials are needed.

## Run a local drill

Unpack the source archive and open a terminal in the directory containing README.md. Use a new output directory for each run.

```sh
python3 -m unittest discover -s tests -v
python3 -m artifact_toolkit demo drill
```

To test whether a Java client can use a recovered JAR, install a JDK 17 or later and run the following command.

```sh
python3 -m artifact_toolkit demo drill-java --modules 120 --java
```

Open `drill-java/report.html` locally. Check `drill-java/drill.json` for counts and timings.

## Validation

In a local Linux run with Python 3.12.16 and OpenJDK 21, all 23 tests passed. The drill used 120 synthetic modules and removed the source before recovery. It detected a changed JAR and a missing POM, repaired both, verified all 600 files and wrote zero files on a repeat restore. The Java client returned `Scale.convert(6) = 42`.

These results apply to generated files on one machine. They do not measure production throughput or external usage.

## Scope

Use an offline export and keep the vault and destination separate. Save the snapshot ID in a trusted location. Restore previews changes by default. The tool does not migrate server settings or permissions, resolve dependencies or publish packages.

To report a problem, use the recovery drill issue form. Share only a synthetic reproducer and redacted output.
