# Contributing

Start by running the unit tests and the generated drill in a fresh directory.

```sh
python3 -m unittest discover -s tests -v
python3 -m artifact_toolkit demo drill-local --modules 12 --java
```

A useful bug report names the operating system, Python version, command,
expected behavior, actual exit code and the smallest synthetic reproducer.
For a recovery bug, include what should happen after a second attempt.

Keep credentials, customer identifiers, private paths, real manifests and
employer materials out of commits and issue reports. Use generated fixtures
that you are free to share. Include a regression test for changes in copy
semantics, path validation, manifest compatibility or error handling.

Promising next contributions include adding a synthetic Maven client build,
measuring memory use on larger trees, and comparing pre- and post-migration
metadata across documented export formats. Please describe any new network
access or required permissions before adding an adapter.
