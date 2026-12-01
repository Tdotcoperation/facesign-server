"""Isolated fixtures. Stubbed feature extraction tests protocol, NOT accuracy."""
import os
import tempfile
os.environ["FACESIGN_DATA_DIR"] = tempfile.mkdtemp(prefix="facesign-import-")
import pytest
from fastapi.testclient import TestClient
from facesign import storage
import server


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA", tmp_path)
    monkeypatch.setattr(storage, "DB", tmp_path / "console.sqlite3")
    storage.initialize()
    storage.master_key()
    with TestClient(server.app, base_url="http://127.0.0.1", client=("127.0.0.1", 12345)) as client:
        client.headers["Origin"] = "http://127.0.0.1"
        yield client


@pytest.fixture
def account(client):
    from facesign.storage import db, digest
    import json, time
    with db() as c:
        c.execute("INSERT INTO policies(body,created) VALUES(?,?)", (json.dumps({k: "테스트 운영 정책" for k in server.POLICY_FIELDS}), time.time()))
        for owner in ("app1", "app2"):
            c.execute("INSERT INTO api_keys VALUES(?,?,?,?,?,NULL)", (owner, owner, digest(owner+"-secret"), json.dumps(["register", "authenticate", "manage"]), time.time()))
    return {"Authorization": "Bearer app1-secret"}
