"""Packing the database for the GitHub job: encryption, integrity and safe replacement."""

import base64
import contextlib
import gzip
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from skyblock import cli, store, vault

KEY_TEXT = base64.b64encode(bytes(range(32))).decode()
KEY = vault.key_from_text(KEY_TEXT)


class VaultTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.db_path = self.root / "skyblock.sqlite3"
        db = store.connect(self.db_path)
        with db:
            db.executemany("INSERT INTO price_samples VALUES (?, 'hypixel', ?, ?, ?)",
                           [(f"ITEM_{n}", n * 1000, 10.0 + n, 9.0 + n) for n in range(500)])
        db.close()

    def tearDown(self):
        self.folder.cleanup()

    def rows(self, path):
        db = store.connect(path)
        try:
            return db.execute("SELECT * FROM price_samples ORDER BY product_id").fetchall()
        finally:
            db.close()

    def test_round_trip_keeps_every_row(self):
        packed = self.root / "db.enc"
        vault.pack(self.db_path, packed, KEY)
        restored = self.root / "restored.sqlite3"
        vault.unpack(packed, restored, KEY)
        self.assertEqual([tuple(row) for row in self.rows(restored)],
                         [tuple(row) for row in self.rows(self.db_path)])

    def test_packed_file_is_encrypted_and_fresh_each_time(self):
        first, second = self.root / "a.enc", self.root / "b.enc"
        vault.pack(self.db_path, first, KEY)
        vault.pack(self.db_path, second, KEY)
        data = first.read_bytes()
        self.assertTrue(data.startswith(vault.MAGIC))
        self.assertNotIn(b"SQLite format 3", data)
        self.assertNotIn(b"ITEM_1", data)
        self.assertNotEqual(data, second.read_bytes())  # a new nonce every time

    def test_wrong_key_or_damaged_file_is_refused_and_leaves_the_database_alone(self):
        packed = self.root / "db.enc"
        vault.pack(self.db_path, packed, KEY)
        target = self.root / "existing.sqlite3"
        target.write_bytes(b"keep me")

        with self.assertRaisesRegex(vault.VaultError, "wrong key or a damaged file"):
            vault.unpack(packed, target, bytes(32))
        damaged = bytearray(packed.read_bytes())
        damaged[-1] ^= 1
        packed.write_bytes(bytes(damaged))
        with self.assertRaisesRegex(vault.VaultError, "wrong key or a damaged file"):
            vault.unpack(packed, target, KEY)
        self.assertEqual(target.read_bytes(), b"keep me")
        self.assertEqual(sorted(path.name for path in self.root.iterdir()),
                         sorted(["db.enc", "existing.sqlite3", "skyblock.sqlite3"]))

    def test_a_decryptable_file_holding_a_broken_database_is_refused(self):
        broken = b"SQLite format 3\x00" + b"\x00" * 200
        nonce = bytes(vault.NONCE_BYTES)
        packed = self.root / "broken.enc"
        packed.write_bytes(vault.MAGIC + nonce +
                           AESGCM(KEY).encrypt(nonce, gzip.compress(broken), vault.MAGIC))
        target = self.root / "existing.sqlite3"
        target.write_bytes(b"keep me")
        with self.assertRaises(vault.VaultError):
            vault.unpack(packed, target, KEY)
        self.assertEqual(target.read_bytes(), b"keep me")
        self.assertEqual(sorted(path.name for path in self.root.iterdir()),
                         sorted(["broken.enc", "existing.sqlite3", "skyblock.sqlite3"]))

    def test_other_files_are_not_unpacked(self):
        other = self.root / "notes.txt"
        other.write_text("hello")
        with self.assertRaisesRegex(vault.VaultError, "not a packed database"):
            vault.unpack(other, self.root / "out.sqlite3", KEY)

    def test_a_broken_database_is_not_packed(self):
        broken = self.root / "broken.sqlite3"
        broken.write_bytes(b"SQLite format 3\x00" + b"\x00" * 200)
        with self.assertRaises(vault.VaultError):
            vault.pack(broken, self.root / "out.enc", KEY)
        self.assertFalse((self.root / "out.enc").exists())

    def test_keys_must_be_32_bytes_of_base64(self):
        for text in ("", "not base64!", base64.b64encode(bytes(16)).decode()):
            with self.subTest(text=text), self.assertRaises(vault.VaultError):
                vault.key_from_text(text)
        with self.assertRaisesRegex(vault.VaultError, "set DB_KEY"):
            vault.key_from_env({})
        self.assertEqual(vault.key_from_env({"DB_KEY": KEY_TEXT + "\n"}), KEY)

    def test_command_line_round_trip(self):
        packed = self.root / "db.enc"
        restored = self.root / "restored.sqlite3"
        output = io.StringIO()
        with mock.patch.dict(os.environ, {"DB_KEY": KEY_TEXT}), contextlib.redirect_stdout(output):
            self.assertEqual(cli.main(["--db", str(self.db_path), "vault", "pack", str(packed)]), 0)
            self.assertEqual(cli.main(["--db", str(restored), "vault", "unpack", str(packed)]), 0)
        self.assertIn("Packed skyblock.sqlite3 into db.enc", output.getvalue())
        self.assertEqual(len(self.rows(restored)), 500)

    def test_command_line_without_a_key_fails(self):
        errors = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stderr(errors):
            code = cli.main(["--db", str(self.db_path), "vault", "pack", str(self.root / "x.enc")])
        self.assertEqual(code, 1)
        self.assertIn("set DB_KEY", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
