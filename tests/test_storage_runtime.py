import json
import socket
import sqlite3
import pytest
from cryptography.exceptions import InvalidTag
from facesign import storage, backup
from facesign.runtime import InstanceLock, reserve_port


def test_encryption_tamper_and_context(client):
    blob=storage.encrypt({'embedding':[1,2,3]},'fid1')
    assert storage.decrypt(blob,'fid1')['embedding']==[1,2,3]
    with pytest.raises(InvalidTag): storage.decrypt(blob,'fid2')
    with pytest.raises(InvalidTag): storage.decrypt(blob[:-1]+bytes([blob[-1]^1]),'fid1')


def test_backup_integrity_and_safe_restore(client,account,monkeypatch):
    monkeypatch.setattr(backup,'DB',storage.DB);monkeypatch.setattr(backup,'DATA',storage.DATA)
    password='a-long-backup-password'
    blob=backup.create_backup(password)
    assert b'SQLite format' not in blob
    original=storage.DB.read_bytes()
    with pytest.raises(InvalidTag): backup.restore_backup(blob,'wrong-backup-password')
    assert storage.DB.read_bytes()==original
    with pytest.raises(InvalidTag): backup.restore_backup(blob[:-1]+bytes([blob[-1]^1]),password)
    backup.restore_backup(blob,password)
    with storage.db() as c:
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert c.execute('SELECT count(*) FROM policies').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM api_keys WHERE revoked IS NULL').fetchone()[0]==0


def test_lock_released_and_duplicate_prevented(tmp_path):
    path=tmp_path/'instance.lock'
    with InstanceLock(path):
        with pytest.raises(RuntimeError):
            with InstanceLock(path): pass
    with InstanceLock(path): pass


def test_port_conflict_and_reuse(tmp_path):
    busy=socket.socket();busy.bind(('127.0.0.1',0))
    occupied=busy.getsockname()[1]
    config=tmp_path/'server.json';config.write_text(json.dumps({'port':occupied}))
    sock,old,port=reserve_port(config)
    assert old==occupied and port!=occupied
    sock.close();busy.close()
    sock,old,actual=reserve_port(config)
    assert old==actual==port
    sock.close()


def test_model_tamper(tmp_path,monkeypatch):
    from facesign import models
    monkeypatch.setattr(models,'DIRECTORY',tmp_path)
    name=models.MODELS['yunet'][1]
    (tmp_path/name).write_bytes(b'wrong')
    with pytest.raises(RuntimeError): models.verified_path('yunet')


def test_bad_and_blank_images_are_rejected():
    import base64,cv2,numpy as np
    from facesign.vision import engine,VisionError
    with pytest.raises(VisionError): engine.extract('not an image')
    _,image=cv2.imencode('.jpg',np.zeros((480,640,3),np.uint8))
    with pytest.raises(VisionError): engine.extract(base64.b64encode(image).decode())
