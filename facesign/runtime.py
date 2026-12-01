import json
import os
from pathlib import Path
import socket


class InstanceLock:
    """OS-owned byte lock releases on crashes; stale files don't block restart."""
    def __init__(self, path):
        self.path = Path(path)
        self.file = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = self.path.open("a+b")
        try:
            self.file.seek(0)
            if self.file.read(1) == b"":
                self.file.write(b"0")
                self.file.flush()
            self.file.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.file.close()
            self.file = None
            raise RuntimeError("서버가 이미 실행 중입니다. 시스템 트레이를 확인해 주세요.") from exc
        return self

    def __exit__(self, *args):
        if self.file:
            self.file.close()


def reserve_port(config, host="127.0.0.1"):
    try:
        saved = int(json.loads(config.read_text())["port"])
        if not 1024 <= saved <= 65535:
            raise ValueError()
    except (OSError, ValueError, KeyError, TypeError):
        saved = 5828
    sock = socket.socket()
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        for port in dict.fromkeys([saved, *range(5828, 5929), 0]):
            try:
                sock.bind((host, port))
                break
            except OSError:
                continue
        else:
            raise RuntimeError("사용할 수 있는 포트가 없습니다.")
        actual = sock.getsockname()[1]
        temporary = config.with_suffix(".tmp")
        temporary.write_text(json.dumps({"port": actual}), encoding="utf-8")
        temporary.replace(config)
        return sock, saved, actual
    except BaseException:
        sock.close()
        raise
