"""Encrypted consistent backups. Restore never resurrects biometric consent."""
import argparse
import getpass
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from .storage import DB, DATA, db, audit

MAGIC = b"FACESIGN-BACKUP-1\0"


def key(password, salt):
    if not 16 <= len(password) <= 256:
        raise ValueError("백업 비밀번호는 16~256자로 입력해 주세요.")
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(password.encode())


def create_backup(password):
    snapshot = sqlite3.connect(":memory:")
    try:
        with db() as source:
            source.backup(snapshot)
        # No capabilities, API secrets or biometric material in portable recovery.
        for table in ("profiles", "flows", "results", "grants", "sessions", "limits"):
            snapshot.execute("DELETE FROM "+table)
        snapshot.execute("UPDATE api_keys SET revoked=COALESCE(revoked,strftime('%s','now'))")
        snapshot.execute("UPDATE consents SET withdrawn=COALESCE(withdrawn,strftime('%s','now'))")
        snapshot.commit()
        snapshot.execute("VACUUM")
        raw = snapshot.serialize()
    finally:
        snapshot.close()
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    encrypted = AESGCM(key(password, salt)).encrypt(nonce, raw, MAGIC)
    with db() as c:
        audit(c, "configuration_backup_created")
    return MAGIC+salt+nonce+encrypted


def restore_backup(blob, password):
    if len(blob) > 100_000_000 or not blob.startswith(MAGIC):
        raise ValueError("지원되는 백업 파일이 아닙니다.")
    start = len(MAGIC)
    salt, nonce = blob[start:start+16], blob[start+16:start+28]
    raw = AESGCM(key(password, salt)).decrypt(nonce, blob[start+28:], MAGIC)
    DATA.mkdir(parents=True, exist_ok=True)
    fd, candidate = tempfile.mkstemp(prefix="restore-", suffix=".sqlite3", dir=DATA)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        c = sqlite3.connect(candidate)
        try:
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or c.execute("PRAGMA user_version").fetchone()[0] != 3:
                raise ValueError("백업 데이터 검증에 실패했습니다.")
            for table in ("profiles", "flows", "results", "grants", "sessions", "limits"):
                c.execute("DELETE FROM "+table)
            c.commit()
            c.execute("VACUUM")
        finally:
            c.close()
        # Caller must hold the same OS lock as launcher; old file stays on failure.
        os.replace(candidate, DB)
    finally:
        Path(candidate).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="관리자 설정과 정책을 복구합니다. 생체 프로필과 API 키는 다시 등록해 주세요.")
    parser.add_argument("file", nargs="?")
    args = parser.parse_args()
    path = args.file or input("복구할 .fsb 파일 경로를 입력해 주세요: ").strip('"')
    if input("현재 설정을 교체합니다. 계속하려면 복구를 입력해 주세요: ") != "복구":
        return
    from .runtime import InstanceLock
    with InstanceLock(DATA / "server.lock"):
        restore_backup(Path(path).read_bytes(), getpass.getpass("백업 비밀번호를 입력해 주세요: "))
    print("설정 복구가 완료되었습니다. API 키를 새로 발급하고 생체정보를 다시 등록해 주세요.")


if __name__ == "__main__":
    main()
