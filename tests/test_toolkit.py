"""Black-box filesystem tests built entirely from synthetic data."""
import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from artifact_toolkit import drill, repository as repo
from artifact_toolkit.__main__ import main
from artifact_toolkit.storage import CHUNK, Entry, Failure, Vault, decode, encode


class Repositories(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        base = Path(work.name).resolve()
        self.vault = base / "backup"
        self.source = base / "export"
        self.dest = base / "restored"
        self.source.mkdir()

    def write(self, path, data):
        file = self.source / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        return file

    def save(self):
        return repo.snapshot(self.source, self.vault)["snapshot"]

    def fixture(self, name="a", data=b"abc"):
        self.write(name, data)
        sid = self.save()
        repo.restore(self.vault, sid, self.dest, apply=True)
        return sid

    def test_migrate_stream_empty_unicode(self):
        self.write("nested/资源.zip", b"A" * (CHUNK + 9))
        self.write("empty", b"")
        sid = self.save()
        self.source.rename(self.source.parent / "offline")
        result = repo.restore(self.vault, sid, self.dest, apply=True)
        self.assertEqual(result["written_bytes"], CHUNK + 9)
        self.assertEqual(result["after"]["matched"], 2)
        self.assertEqual(repo.check(self.vault, sid)["status"], "ok")

    def test_same_content_one_object_and_repeat(self):
        self.write("aa", b"shared")
        self.write("bb", b"shared")
        s = repo.snapshot(self.source, self.vault)
        again = repo.snapshot(self.source, self.vault)
        self.assertEqual((s["new_objects"], again["new_objects"]), (1, 0))
        self.assertEqual(s["snapshot"], again["snapshot"])

    def test_previous_version_remains_recoverable(self):
        path = self.write("a", b"first")
        sid = self.save()
        path.write_bytes(b"second")
        other = self.save()
        self.assertNotEqual(sid, other)
        repo.restore(self.vault, sid, self.dest, apply=True)
        self.assertEqual((self.dest / "a").read_bytes(), b"first")
        self.assertEqual(repo.verify(self.vault, other, self.dest)["changed"], 1)

    def test_sidecars_sha256_sha512(self):
        self.write("a", b"data")
        for suffix in ("sha256", "sha512"):
            digest = hashlib.new(suffix, b"data").hexdigest().upper()
            self.write("a." + suffix, (digest + "  a\n").encode())
        self.assertEqual(repo.check(self.vault, self.save())["sidecars_checked"], 2)

    def test_invalid_or_orphan_checksum_never_commits(self):
        self.write("a.sha256", b"bad\n")
        with self.assertRaisesRegex(Failure, "Orphaned"):
            self.save()
        self.write("a", b"data")
        with self.assertRaisesRegex(Failure, "mismatch"):
            self.save()
        self.assertFalse((self.vault / "manifests").exists())

    def test_source_changes_during_snapshot(self):
        f = self.write("a", b"a")
        put = Vault.put

        def editing(*args):
            result = put(*args)
            f.write_bytes(b"modified")
            return result

        with patch.object(Vault, "put", editing), self.assertRaisesRegex(Failure, "changed"):
            self.save()
        self.assertFalse((self.vault / "manifests").exists())

    def test_empty_snapshot_and_unrelated_store(self):
        with self.assertRaises(Failure):
            self.save()
        self.write("a", b"file")
        self.vault.mkdir()
        (self.vault / "existing").touch()
        with self.assertRaises(Failure):
            self.save()

    def test_dry_run_never_writes(self):
        self.write("a", b"abc")
        sid = self.save()
        preview = repo.restore(self.vault, sid, self.dest)
        self.assertEqual(preview["selected_bytes"], 3)
        self.assertFalse(self.dest.exists())

    def test_changed_blocks_entire_batch(self):
        self.write("b", b"abc")
        sid = self.fixture()
        (self.dest / "a").unlink()
        (self.dest / "b").write_bytes(b"bad")
        with self.assertRaisesRegex(Failure, "repair"):
            repo.restore(self.vault, sid, self.dest, apply=True)
        self.assertFalse((self.dest / "a").exists())
        self.assertEqual((self.dest / "b").read_bytes(), b"bad")

    def test_integrity_detects_same_size_and_timestamp(self):
        sid = self.fixture()
        file = self.dest / "a"
        ts = file.stat().st_mtime_ns
        file.write_bytes(b"xyz")
        os.utime(file, ns=(ts, ts))
        self.assertEqual(repo.verify(self.vault, sid, self.dest)["changed"], 1)
        result = repo.restore(self.vault, sid, self.dest, repair=True, apply=True)
        self.assertEqual(file.read_bytes(), b"abc")
        self.assertEqual((self.vault / result["quarantine"] / "a").read_bytes(), b"xyz")
        self.assertEqual(repo.restore(self.vault, sid, self.dest, apply=True)["written"], 0)

    def test_extra_reported_and_preserved(self):
        sid = self.fixture()
        extra = self.dest / "unmanaged"
        extra.write_bytes(b"keep")
        result = repo.restore(self.vault, sid, self.dest, repair=True, apply=True)
        self.assertEqual(result["after"]["extra"], ["unmanaged"])
        self.assertEqual(result["status"], "drift")
        self.assertEqual(extra.read_bytes(), b"keep")

    def test_damaged_blob_blocks_copy_before_any_writes(self):
        self.write("a", b"a")
        self.write("b", b"b")
        sid = self.save()
        vault = Vault(self.vault)
        vault.blob(vault.load(sid)[1].sha256).write_bytes(b"x")
        for fn in [lambda: repo.restore(self.vault, sid, self.dest, apply=True),
                   lambda: repo.check(self.vault, sid), self.save]:
            with self.assertRaises(Failure):
                fn()
        self.assertFalse(self.dest.exists())

    def test_missing_blob_is_reported(self):
        self.write("a", b"a")
        sid = self.save()
        vault = Vault(self.vault)
        vault.blob(vault.load(sid)[0].sha256).unlink()
        with self.assertRaisesRegex(Failure, "Missing vault object"):
            repo.check(self.vault, sid)

    def test_wrong_digest_mid_copy_leaves_original(self):
        sid = self.fixture()
        (self.dest / "a").write_bytes(b"bad")
        vault = Vault(self.vault)
        blob = vault.blob(vault.load(sid)[0].sha256)
        actual_check = repo._check

        def late_corruption(*args):
            actual_check(*args)
            blob.write_bytes(b"xyz")

        with patch.object(repo, "_check", side_effect=late_corruption), self.assertRaises(Failure):
            repo.restore(self.vault, sid, self.dest, apply=True, repair=True)
        self.assertEqual((self.dest / "a").read_bytes(), b"bad")
        self.assertEqual(len(list(self.dest.iterdir())), 1)

    def test_resume_interrupted_restore(self):
        for name in "abc":
            self.write(name, name.encode())
        sid = self.save()
        copy = repo.copy_checked

        def interrupted(source, dest, *args, **kwargs):
            if dest.name == "b":
                raise OSError("Simulated disk full")
            copy(source, dest, *args, **kwargs)

        with patch.object(repo, "copy_checked", interrupted), self.assertRaises(OSError):
            repo.restore(self.vault, sid, self.dest, apply=True)
        retry = repo.restore(self.vault, sid, self.dest, apply=True)
        self.assertEqual((retry["before"]["matched"], retry["written"]), (1, 2))
        self.assertEqual(retry["status"], "ok")

    def test_scope_does_not_touch_other_coordinate(self):
        for n in range(3):
            self.write(drill.relative(n, "jar"), b"a")
        self.write(drill.relative(0, "pom"), b"pom")
        sid = self.save()
        selected = [drill.gav(0), drill.gav(1)]
        result = repo.restore(self.vault, sid, self.dest, selected, apply=True)
        self.assertEqual(result["written"], 3)
        self.assertFalse((self.dest / drill.relative(2, "jar")).exists())
        self.assertEqual(repo.verify(self.vault, sid, self.dest)["missing"], 1)
        for gav in ["a:b", "aa:bb:cc", "a..b:b:c", "a:b:../x", "a:b:*"]:
            with self.assertRaises(Failure):
                repo.verify(self.vault, sid, self.dest, [gav])

    def test_changed_manifest_and_bad_id(self):
        sid = self.fixture()
        file = Vault(self.vault).manifest(sid)
        file.write_bytes(file.read_bytes() + b" ")
        for bad in [sid, "", "../a", "a" * 65, "X" * 64]:
            with self.assertRaises(Failure):
                repo.check(self.vault, bad)

    def test_forged_manifest_paths_and_duplicates_rejected(self):
        for paths in [["../outside"], ["/abs"], ["."], ["dir//file"], ["C:/windows"],
                      ["con.txt"], ["x\\y"], ["x", "x"], ["x", "x/a"],
                      ["A/one", "a/two"], ["b", "a"], ["a\x00b"], ["a", "a."]]:
            with self.subTest(paths=paths):
                raw = encode([Entry(p, 1, "a" * 64) for p in paths])
                with self.assertRaises(Failure):
                    decode(raw, hashlib.sha256(raw).hexdigest())

    def test_exclude_overlaps(self):
        sid = self.fixture()
        with self.assertRaises(Failure):
            repo.snapshot(self.source, self.source / "vault")
        for p in (self.vault, self.vault / "target", self.vault.parent):
            with self.assertRaises(Failure):
                repo.restore(self.vault, sid, p, apply=True)

    def test_refuse_symlink_in_source_or_target(self):
        sid = self.fixture()
        for folder in (self.source, self.dest):
            try:
                (folder / "link").symlink_to(folder / "a")
            except OSError:
                self.skipTest("Symlinks unavailable")
        with self.assertRaises(Failure):
            self.save()
        with self.assertRaises(Failure):
            repo.restore(self.vault, sid, self.dest, apply=True, repair=True)

    def test_collision_with_target_directory(self):
        self.write("a/b", b"abc")
        sid = self.save()
        self.dest.mkdir()
        (self.dest / "a").touch()
        with self.assertRaises(Failure):
            repo.restore(self.vault, sid, self.dest, apply=True)
        self.assertTrue((self.dest / "a").is_file())

    def test_cli_exit_status_and_json(self):
        sid = self.fixture()
        out, err = io.StringIO(), io.StringIO()
        args = ["verify", str(self.vault), sid, str(self.dest)]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(main(args), 0)
            self.assertEqual(json.loads(out.getvalue())["matched"], 1)
            (self.dest / "a").unlink()
            self.assertEqual(main(args), 1)
            self.assertEqual(main(["check", str(self.vault), "bad"]), 2)
            self.assertIn("error", json.loads(err.getvalue()))

    def test_demo_isolated_and_repeat_protected(self):
        result = drill.run(self.dest, modules=3)
        self.assertEqual(result["files_verified"], 15)
        self.assertEqual(result["repeat_writes"], 0)
        self.assertEqual(result["repairs"], 2)
        self.assertEqual(result["java"], "Skipped")
        self.assertIn(result["snapshot"], (self.dest / "report.html").read_text())
        with self.assertRaises(Failure):
            drill.run(self.dest)


if __name__ == "__main__":
    unittest.main()
