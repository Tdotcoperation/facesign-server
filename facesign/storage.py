"""Additive SQLite schema and authenticated encryption. Never stores raw frames."""
import contextlib
import ctypes
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("FACESIGN_DATA_DIR", ROOT / "data")).resolve()
DB = DATA / "console.sqlite3"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@contextlib.contextmanager
def db(immediate=False):
    DATA.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA secure_delete=ON")
    try:
        if immediate:
            c.execute("BEGIN IMMEDIATE")
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()


def initialize():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS admin (id INTEGER PRIMARY KEY CHECK(id=1), username TEXT NOT NULL, password TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS policies (version INTEGER PRIMARY KEY, body TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS api_keys (id TEXT PRIMARY KEY, name TEXT NOT NULL, hash TEXT UNIQUE NOT NULL, scopes TEXT NOT NULL, created REAL NOT NULL, revoked REAL);
        CREATE TABLE IF NOT EXISTS profiles (fid TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES api_keys(id), account TEXT NOT NULL, encrypted BLOB NOT NULL, revision INTEGER NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, UNIQUE(owner,account));
        CREATE TABLE IF NOT EXISTS flows (token TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES api_keys(id), account TEXT NOT NULL, operation TEXT NOT NULL, fid TEXT, revision INTEGER, policy INTEGER NOT NULL, consent INTEGER NOT NULL DEFAULT 0, expires REAL NOT NULL, state TEXT NOT NULL, payload BLOB, challenge TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS results (code TEXT PRIMARY KEY, owner TEXT NOT NULL, operation TEXT NOT NULL, fid TEXT, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS grants (token TEXT PRIMARY KEY, owner TEXT NOT NULL, account TEXT NOT NULL, fid TEXT NOT NULL, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS consents (id INTEGER PRIMARY KEY, flow TEXT NOT NULL, owner TEXT NOT NULL, account TEXT NOT NULL, fid TEXT, policy INTEGER NOT NULL REFERENCES policies(version), operation TEXT NOT NULL, accepted REAL NOT NULL, withdrawn REAL);
        CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, created REAL NOT NULL, event TEXT NOT NULL, subject TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS limits (bucket TEXT PRIMARY KEY, started REAL NOT NULL, count INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS flows_expiry ON flows(expires);
        PRAGMA user_version=3;
        """)


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def dpapi(data, protect):
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    target = Blob()
    crypt = ctypes.windll.crypt32
    fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise OSError("Windows 암호화 키에 접근할 수 없습니다. 실행 계정을 확인해 주세요.")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        ctypes.windll.kernel32.LocalFree(target.data)


def master_key():
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / "master.key"
    if not path.exists():
        # Missing key must never silently replace an existing database's key.
        with db() as c:
            if c.execute("SELECT 1 FROM profiles LIMIT 1").fetchone() or c.execute("SELECT 1 FROM flows WHERE payload IS NOT NULL LIMIT 1").fetchone():
                raise RuntimeError("암호화 키가 없습니다. 원본 키 또는 백업을 복구해 주세요.")
        key = secrets.token_bytes(32)
        raw = b"DPAPI1" + dpapi(key, True) if os.name == "nt" else b"LOCAL1" + key
        try:
            with path.open("xb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            if os.name != "nt":
                path.chmod(0o600)
        except FileExistsError:
            pass
    raw = path.read_bytes()
    if raw.startswith(b"DPAPI1") and os.name == "nt":
        return dpapi(raw[6:], False)
    if raw.startswith(b"LOCAL1") and os.name != "nt" and len(raw) == 38:
        return raw[6:]
    raise RuntimeError("이 환경에서 암호화 키를 열 수 없습니다.")


def encrypt(value, context):
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(master_key()).encrypt(nonce, json.dumps(value, allow_nan=False).encode(), context.encode())


def decrypt(value, context):
    return json.loads(AESGCM(master_key()).decrypt(value[:12], value[12:], context.encode()))


def audit(c, event, subject=""):
    c.execute("INSERT INTO audit(created,event,subject) VALUES(?,?,?)", (time.time(), event, subject))


def cleanup(c):
    now = time.time()
    c.execute("DELETE FROM flows WHERE expires<=?", (now,))
    c.execute("DELETE FROM results WHERE expires<=?", (now,))
    c.execute("DELETE FROM grants WHERE expires<=?", (now,))
    c.execute("DELETE FROM sessions WHERE expires<=?", (now,))
    c.execute("DELETE FROM limits WHERE started<?", (now-3600,))


def limit(bucket, maximum=60, seconds=60):
    with db(immediate=True) as c:
        now = time.time()
        c.execute("INSERT INTO limits VALUES(?,?,1) ON CONFLICT(bucket) DO UPDATE SET count=CASE WHEN started<? THEN 1 ELSE count+1 END, started=CASE WHEN started<? THEN excluded.started ELSE started END", (bucket, now, now-seconds, now-seconds))
        row = c.execute("SELECT count FROM limits WHERE bucket=?", (bucket,)).fetchone()
    return row[0] <= maximum
