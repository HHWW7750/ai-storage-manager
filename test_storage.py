"""Run on Windows with CPython 3.12+. Uses only disposable fixture directories."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'skills/ai-storage-manager/scripts'))
import storage


class Migration(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.src = self.root / "缓存 cache"
        self.dst = self.root / "data" / "sample"
        self.backup = self.root / "缓存 cache.ai-storage-original"
        self.src.mkdir()
        (self.src / "empty").mkdir()
        (self.src / "item").write_bytes(b"original")
        self.addCleanup(self.unlink_fixture)

    def unlink_fixture(self):
        if self.src.is_junction():
            self.src.rmdir()

    def command(self, action, apply=True):
        return storage.transition(action, self.src, self.dst, "asm_test_no_app", apply)

    def test_lifecycle(self):
        self.assertFalse(self.command("move", False)["changed"])
        self.assertFalse(self.dst.exists())
        self.command("move")
        self.assertTrue(self.src.is_junction())
        self.assertTrue((self.dst / "empty").is_dir())
        self.assertTrue(self.command("verify")["backup_exists"])
        self.command("release", False)
        self.assertTrue(self.backup.is_dir())
        self.command("release")
        self.assertFalse(self.backup.exists())
        (self.src / "new").write_bytes(b"new")
        self.command("rollback")
        self.assertFalse(self.src.is_junction())
        self.assertEqual((self.src / "new").read_bytes(), b"new")
        self.assertTrue((self.dst / "item").exists())

    def test_changed_backup_kept(self):
        self.command("move")
        (self.src / "item").write_bytes(b"modified")
        with self.assertRaises(ValueError):
            self.command("release")
        self.assertEqual((self.backup / "item").read_bytes(), b"original")
        self.command("rollback")
        self.assertEqual((self.src / "item").read_bytes(), b"modified")

    def test_link_failure(self):
        with patch.object(storage, "junction", side_effect=OSError("simulated")):
            with self.assertRaises(OSError):
                self.command("move")
        self.assertEqual((self.src / "item").read_bytes(), b"original")
        self.assertFalse(self.src.is_junction())

    def test_changed_cache_release(self):
        self.command("move")
        (self.dst / "item").write_bytes(b"modified")
        self.assertTrue(self.command("release", False)["cache_changed"])
        storage.transition("release", self.src, self.dst, "asm_test_no_app", True, True)
        self.assertFalse(self.backup.exists())
        self.assertEqual((self.src / "item").read_bytes(), b"modified")

    def test_tampered_backup(self):
        self.command("move")
        (self.backup / "item").write_bytes(b"modified")
        with self.assertRaises(ValueError):
            storage.transition("release", self.src, self.dst, "asm_test_no_app", True, True)
        self.assertTrue(self.backup.exists())

    def test_wrong_target(self):
        self.command("move")
        self.src.rmdir()
        storage.junction(self.src, self.backup)
        with self.assertRaises(ValueError):
            self.command("rollback")
        self.assertTrue(self.backup.exists())

    def test_occupied(self):
        self.dst.mkdir(parents=True)
        with self.assertRaises(ValueError):
            self.command("move")

    def test_nested_junction(self):
        other = self.root / "other"
        other.mkdir()
        link = self.src / "link"
        storage.junction(link, other)
        try:
            self.assertEqual(storage.size(self.src, set())['skipped_links'], 1)
            with self.assertRaises(ValueError):
                self.command("move")
        finally:
            link.rmdir()

    def test_hardlinks(self):
        os.link(self.src / "item", self.src / "item2")
        self.assertEqual(storage.size(self.src, set())["bytes"], 8)
        with self.assertRaises(ValueError):
            self.command("move")

    def test_busy(self):
        with self.assertRaises(ValueError):
            storage.idle("python")

    def test_invalid_drive(self):
        with self.assertRaises(ValueError):
            storage.run("move", "grok-cache", "D:/any", True)


if __name__ == "__main__":
    unittest.main()
