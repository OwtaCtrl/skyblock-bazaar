"""Pack the database into one encrypted file, and unpack it again.

The GitHub job keeps the database as a file on a public release, so it is
encrypted with a random 32-byte key (the DB_KEY secret, base64-encoded).

File layout: MAGIC, a 12-byte nonce, then AES-256-GCM over the gzipped
SQLite file. GCM authenticates the data, so a wrong key or a damaged file is
refused instead of producing a broken database.
"""

import base64
import binascii
import gzip
import os
import sqlite3
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"SKYDB1\n"
NONCE_BYTES = 12
KEY_ENV = "DB_KEY"


class VaultError(Exception):
    """The key, the packed file or the database isn't usable."""


def key_from_text(text):
    """The 32-byte key from its base64 form, as stored in the DB_KEY secret."""
    try:
        key = base64.b64decode((text or "").strip(), validate=True)
    except (binascii.Error, ValueError):
        raise VaultError("the database key isn't valid base64") from None
    if len(key) != 32:
        raise VaultError(f"the database key should be 32 bytes, not {len(key)}")
    return key


def key_from_env(environ=os.environ):
    text = environ.get(KEY_ENV)
    if not text:
        raise VaultError(f"set {KEY_ENV} to the database key")
    return key_from_text(text)


def check_database(path):
    """Raise VaultError unless SQLite's integrity check passes."""
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            result = db.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            db.close()
    except sqlite3.DatabaseError as error:
        raise VaultError(f"{path} is not a usable database: {error}") from None
    if result != "ok":
        raise VaultError(f"{path} failed its integrity check: {result}")


def pack(db_path, out_path, key):
    """Check, compact, compress and encrypt the database into out_path. Returns its size."""
    db_path, out_path = Path(db_path), Path(out_path)
    check_database(db_path)
    with tempfile.TemporaryDirectory() as folder:
        compact = Path(folder) / "compact.sqlite3"
        # VACUUM INTO writes a consistent, defragmented copy: pruned order books leave free pages.
        db = sqlite3.connect(db_path)
        try:
            db.execute("VACUUM INTO ?", (str(compact),))
        finally:
            db.close()
        plain = gzip.compress(compact.read_bytes(), compresslevel=6, mtime=0)
    nonce = os.urandom(NONCE_BYTES)
    sealed = AESGCM(key).encrypt(nonce, plain, MAGIC)
    _write_atomically(out_path, MAGIC + nonce + sealed)
    return out_path.stat().st_size


def unpack(packed_path, db_path, key):
    """Decrypt packed_path into db_path, replacing it only once the result checks out."""
    packed_path, db_path = Path(packed_path), Path(db_path)
    data = packed_path.read_bytes()
    if not data.startswith(MAGIC):
        raise VaultError(f"{packed_path} is not a packed database")
    nonce = data[len(MAGIC):len(MAGIC) + NONCE_BYTES]
    try:
        plain = AESGCM(key).decrypt(nonce, data[len(MAGIC) + NONCE_BYTES:], MAGIC)
    except InvalidTag:
        raise VaultError(f"{packed_path} can't be decrypted: wrong key or a damaged file") from None
    temporary = _write_atomically(db_path.with_name(db_path.name + ".unpacking"), gzip.decompress(plain))
    try:
        check_database(temporary)
    except VaultError:
        temporary.unlink()
        raise
    os.replace(temporary, db_path)
    return db_path.stat().st_size


def _write_atomically(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_bytes(data)
    os.replace(partial, path)
    return path
