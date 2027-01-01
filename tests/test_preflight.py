"""Read-only parity with capture and restore on synthetic directory trees."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from artifact_toolkit import preflight, repository
from artifact_toolkit.storage import Failure


class PreflightTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.src = self.base / "private-export"
        self.dst = self.base / "private-destination"
        self.vault = self.base / "vault"
        self.src.mkdir()
        self.file = self.src / "confidential.jar"
        self.file.write_bytes(b"never print these bytes")

    def cli(self, *options, code=0):
        completed = subprocess.run(
            [sys.executable, "-B", "-m", "artifact_toolkit", "preflight",
             str(self.src), *map(str, options)],
            cwd=Path(__file__).resolve().parents[1], capture_output=True,
            encoding="utf-8", timeout=15)
        self.assertEqual(completed.returncode, code, completed.stderr)
        return completed

    def test_fresh_vault_parity_and_no_writes(self):
        (self.src / "copy").write_bytes(self.file.read_bytes())
        (self.src / "empty").touch()
        before = list(self.base.rglob("*"))
        result = preflight.assess(self.src, self.dst)
        self.assertEqual(list(self.base.rglob("*")), before)
        self.assertFalse(self.dst.exists())
        self.assertEqual(result["status"], "ready")
        snap = repository.snapshot(self.src, self.vault)
        self.assertEqual(result["source"], {
            "files": 3, "unique_objects": snap["new_objects"],
            "bytes": snap["bytes"], "vault_payload_bytes": snap["new_bytes"],
            "duplicate_bytes": self.file.stat().st_size})
        self.assertEqual(result["target"]["missing"], 3)
        self.assertEqual(result["target"]["write_bytes"], snap["bytes"])

    def test_drift_and_quarantine_match_repair(self):
        self.dst.mkdir()
        (self.dst / self.file.name).write_bytes(b"old")
        (self.dst / "only-here").write_bytes(b"keep")
        for folder in [self.src, self.dst]:
            (folder / "matching").write_bytes(b"same")
        (self.src / "absent").write_bytes(b"12345")
        result = preflight.assess(self.src, self.dst)
        self.assertEqual(result["status"], "review")
        self.assertEqual((self.dst / self.file.name).read_bytes(), b"old")
        self.assertFalse((self.dst / "absent").exists())
        self.assertNotIn("samples", result)
        sid = repository.snapshot(self.src, self.vault)["snapshot"]
        restore = repository.restore(self.vault, sid, self.dst, apply=True, repair=True)
        self.assertEqual(result["target"], {
            "matched": 1, "missing": 1, "changed": 1, "extra": 1,
            "write_bytes": restore["written_bytes"], "quarantine_bytes": 3})
        self.assertEqual(preflight.assess(self.src, self.dst)["status"], "review")
        (self.dst / "only-here").unlink()
        clean = preflight.assess(self.src, self.dst)
        self.assertEqual(clean["status"], "ready")
        self.assertEqual(clean["target"]["write_bytes"], 0)

    def test_same_length_different_content(self):
        self.dst.mkdir()
        (self.dst / self.file.name).write_bytes(b"X" * self.file.stat().st_size)
        self.assertEqual(preflight.assess(self.src, self.dst)["target"]["changed"], 1)

    def test_sidecars_match_capture(self):
        for alg in ("sha256", "sha512"):
            digest = hashlib.new(alg, self.file.read_bytes()).hexdigest()
            (self.src / (self.file.name + "." + alg)).write_text(digest.upper() + "  file")
        result = preflight.assess(self.src)
        self.assertNotIn("target", result)
        self.assertEqual(result["checksums"]["valid"], 2)
        self.assertEqual(repository.snapshot(self.src, self.vault)["sidecars_checked"], 2)

    def test_all_sidecar_failures_and_precedence(self):
        (self.src / "confidential.jar.sha256").write_text("wrong")
        (self.src / "confidential.jar.sha512").write_bytes(b"x" * 4097)
        (self.src / "orphan.sha256").touch()
        self.dst.mkdir()
        (self.dst / "extra").touch()
        result = preflight.assess(self.src, self.dst, details=2)
        self.assertEqual(result["checksums"], {
            "valid": 0, "oversized": 1, "mismatch": 1, "orphan": 1})
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(len(result["samples"]), 2)
        # Three checksum errors, four missing files and one destination-only file.
        self.assertEqual(result["omitted"], 6)
        with self.assertRaises(Failure):
            repository.snapshot(self.src, self.vault)

    def test_cli_redaction_and_explicit_bounded_details(self):
        (self.src / "confidential.jar.sha256").write_text("wrong")
        for options in [[], ["--html"]]:
            out = self.cli("--target", self.dst, *options, code=1)
            self.assertEqual(out.stderr, "")
            for value in [self.file.name, self.src.name, self.dst.name,
                          self.file.read_text(), hashlib.sha256(self.file.read_bytes()).hexdigest()]:
                self.assertNotIn(value, out.stdout)
        local = json.loads(self.cli("--target", self.dst, "--details", 1, code=1).stdout)
        self.assertEqual(local["samples"][0]["path"], self.file.name + ".sha256")
        self.assertEqual(local["omitted"], 2)

    def test_invalid_root_and_bounds_produce_no_report(self):
        self.file.unlink()
        for args in [[], ["--html"], ["--details", "-1"], ["--details", "1001"]]:
            err = self.cli(*args, code=2)
            self.assertEqual(err.stdout, "")
            self.assertNotIn(self.src.name, err.stderr)
            self.assertEqual(json.loads(err.stderr)["status"], "error")
        self.src.rmdir()
        self.cli(code=2)

    def test_report_is_bilingual_offline_and_zero_safe(self):
        self.file.write_bytes(b"")
        html = self.cli("--html").stdout
        self.assertIn("迁移预检", html)
        self.assertIn("Migration preflight", html)
        self.assertNotIn("<script", html)
        self.assertNotIn("https://", html)
        self.assertNotIn("Destination comparison", html)
        self.assertIn("No SHA-256", html)

    def test_review_exit_and_no_file_changes(self):
        self.dst.mkdir()
        (self.dst / "extra").touch()
        out = self.cli("--target", self.dst, code=1)
        self.assertEqual(json.loads(out.stdout)["status"], "review")
        self.assertEqual([p.name for p in self.dst.iterdir()], ["extra"])

    def test_directory_and_file_collisions(self):
        self.dst.mkdir()
        (self.dst / self.file.name.upper()).touch()
        with self.assertRaises(Failure):
            preflight.assess(self.src, self.dst)
        (self.dst / self.file.name.upper()).unlink()
        (self.dst / self.file.name).mkdir()
        with self.assertRaises(Failure):
            preflight.assess(self.src, self.dst)

    def test_refuse_overlap(self):
        for target in (self.base, self.src, self.src / "sub"):
            with self.assertRaises(Failure):
                preflight.assess(self.src, target)

    def test_default_error_hides_link_name(self):
        try:
            (self.src / "private-link").symlink_to(self.file)
        except OSError:
            self.skipTest("symlink creation unavailable")
        self.assertNotIn("private-link", self.cli(code=2).stderr)
        self.assertIn("private-link", self.cli("--details", 1, code=2).stderr)

    def test_reject_changes_in_either_tree(self):
        self.dst.mkdir()
        original = preflight.read_file
        for directory in [self.src, self.dst]:
            def mutate(path):
                (directory / "added").touch()
                return original(path)
            with patch.object(preflight, "read_file", side_effect=mutate):
                with self.assertRaisesRegex(Failure, "changed"):
                    preflight.assess(self.src, self.dst)
            (directory / "added").unlink()


if __name__ == "__main__":
    unittest.main()
