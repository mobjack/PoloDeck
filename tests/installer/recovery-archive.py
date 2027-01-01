#!/usr/bin/env python3
"""Pure archive-validation tests; no Docker or application data."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
import sys

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("recovery", Path(__file__).resolve().parents[2] / "deploy/recovery.py")
recovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.archive = self.directory / "test.set"
        self.target = self.directory / "payload"
        self.data = b"PGDMP test fixture (not a real database dump)"
        self.manifest = {
            "format": recovery.FORMAT, "version": 1, "created_utc": "2027-01-01T00:00:00Z",
            "postgres_major": 16, "dump_format": "pg_dump-custom-public", "protection": "none",
            "payload_bytes": len(self.data), "payload_sha256": hashlib.sha256(self.data).hexdigest(),
        }

    def tearDown(self):
        self.temp.cleanup()

    def make(self, *, name="database.dump", manifest=None, extra=False, link=False):
        with tarfile.open(self.archive, "w:gz", format=tarfile.USTAR_FORMAT) as tar:
            raw = json.dumps(self.manifest if manifest is None else manifest).encode()
            recovery.add_entry(tar, "manifest.json", len(raw), io.BytesIO(raw))
            if link:
                entry = tarfile.TarInfo(name)
                entry.type = tarfile.SYMTYPE
                entry.linkname = "/outside"
                tar.addfile(entry)
            else:
                recovery.add_entry(tar, name, len(self.data), io.BytesIO(self.data))
            if extra:
                recovery.add_entry(tar, "extra", 1, io.BytesIO(b"x"))

    def test_valid(self):
        self.make()
        self.assertEqual(recovery.read_archive(self.archive, self.target), self.manifest)
        self.assertEqual(self.target.read_bytes(), self.data)

    def test_encrypted_payload_contract(self):
        self.manifest["protection"] = "age-scrypt"
        self.make(name="database.dump.age")
        self.assertEqual(recovery.read_archive(self.archive, self.target), self.manifest)

    def test_bad_hash(self):
        self.manifest["payload_sha256"] = "0" * 64
        self.make()
        with self.assertRaises(recovery.RecoveryError):
            recovery.read_archive(self.archive, self.target)

    def test_version(self):
        self.manifest["version"] = 2
        self.make()
        with self.assertRaises(recovery.RecoveryError):
            recovery.read_archive(self.archive, self.target)

    def test_oversize(self):
        self.manifest["payload_bytes"] = recovery.MAX_PAYLOAD + 1
        self.make()
        with self.assertRaises(recovery.RecoveryError):
            recovery.read_archive(self.archive, self.target)

    def test_traversal(self):
        self.make(name="../database.dump")
        with self.assertRaises(recovery.RecoveryError):
            recovery.read_archive(self.archive, self.target)
        self.assertFalse(self.target.exists())

    def test_symlink(self):
        self.make(link=True)
        with self.assertRaises(recovery.RecoveryError):
            recovery.read_archive(self.archive, self.target)
        self.assertFalse(self.target.exists())

    def test_extra_entry(self):
        self.make(extra=True)
        with self.assertRaises(recovery.RecoveryError):
            recovery.read_archive(self.archive, self.target)

    def test_truncated_gzip(self):
        self.make()
        self.archive.write_bytes(self.archive.read_bytes()[:-5])
        with self.assertRaises((EOFError, recovery.RecoveryError, OSError)):
            recovery.read_archive(self.archive, self.target)

    def test_destination_inside_installation(self):
        with self.assertRaises(recovery.RecoveryError):
            recovery.private_directory(self.directory / "backups", self.directory)


if __name__ == "__main__":
    unittest.main()
