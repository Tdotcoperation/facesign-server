import concurrent.futures
import json
import time
import pytest
from facesign import storage
from facesign.api import Frame, process_frame
from facesign.vision import DIRECTIONS, VisionError

POSES = {"front":[0,.5],"up":[0,.3],"up_right":[-.2,.3],"right":[-.2,.5],"down_right":[-.2,.7],"down":[0,.7],"down_left":[.2,.7],"left":[.2,.5],"up_left":[.2,.3]}


def request(client, headers, operation="register", **body):
    r=client.post(f"/v1/{operation}/request",headers=headers,json={"account":"user1",**body})
    assert r.status_code==200,r.text
    token=r.json()["session_token"]
    return token, {"Authorization":"Bearer "+token}


def accept(client, h, glasses=False):
    r=client.post('/v1/flow/consent',headers=h,json={"version":1,"accepted":True,"glasses":glasses})
    assert r.status_code==200,r.text


def allow_next(token):
    with storage.db() as c:
        row=c.execute("SELECT payload FROM flows WHERE token=?",(storage.digest(token),)).fetchone()
        payload=storage.decrypt(row[0],storage.digest(token));payload['last_at']=0
        c.execute("UPDATE flows SET payload=? WHERE token=?",(storage.encrypt(payload,storage.digest(token)),storage.digest(token)))


def scan(client,token,h,monkeypatch,rounds=1):
    def extract(image):
        i=int(image.split('-')[-1])
        return {"embedding":[1.0]+[0.0]*127,"pose":POSES[DIRECTIONS[i%9]],"quality":{"sharpness":100}}
    monkeypatch.setattr('facesign.api.engine.extract',extract)
    for i in range(9*rounds):
        allow_next(token)
        r=client.post('/v1/flow/frame',headers=h,json={"image":f"test-frame-{i}","sequence":i})
        assert r.status_code==200,r.text
        assert r.json()['completed']==i+1
    return r


def enroll(client,account,monkeypatch):
    token,h=request(client,account)
    accept(client,h);scan(client,token,h,monkeypatch)
    r=client.post('/v1/flow/complete',headers=h,json={"confirmed":True})
    assert r.status_code==200,r.text
    code=r.json()['code']
    result=client.post('/v1/register/result',headers=account,json={"code":code})
    assert result.status_code==200,result.text
    return result.json()['fid']


def management(client,account,fid,operation):
    r=client.post('/v1/management-grants',headers=account,json={"account":"user1","fid":fid})
    assert r.status_code==200,r.text
    return request(client,account,operation,fid=fid,grant=r.json()['grant'])


def test_legacy_admin_and_policy_preserved(client):
    import server
    with storage.db() as c:
        c.execute('INSERT INTO admin VALUES(1,?,?)',('old-admin',server.ph.hash('preserved-password')))
        c.execute('INSERT INTO policies VALUES(7,?,?)',('{}',time.time()))
    storage.initialize()
    assert client.post('/consolemanager/login',data={'username':'old-admin','password':'preserved-password'}).status_code==200
    with storage.db() as c:
        assert c.execute('SELECT version FROM policies').fetchone()[0]==7


def test_consent_before_decoder(client,account,monkeypatch):
    token,h=request(client,account)
    def forbidden(image):
        pytest.fail('Decoder must not be called before consent')
    monkeypatch.setattr('facesign.api.engine.extract',forbidden)
    r=client.post('/v1/flow/frame',headers=h,json={"image":"not-an-image","sequence":0})
    assert r.status_code==403
    assert client.post('/v1/flow/consent',headers=h,json={'version':1,'accepted':False}).status_code==409
    assert client.post('/v1/flow/consent',headers={**h,'Origin':'https://evil.example'},json={'version':1,'accepted':True}).status_code==403
    del client.headers['Origin']
    assert client.get('/v1/flow',headers=h).status_code==200
    assert client.post('/v1/flow/consent',headers=h,json={'version':1,'accepted':True}).status_code==403


def test_registration_encrypted_one_use_result_and_tenant_isolation(client,account,monkeypatch):
    token,h=request(client,account);accept(client,h);scan(client,token,h,monkeypatch)
    r=client.post('/v1/flow/complete',headers=h,json={'confirmed':True});assert r.status_code==200,r.text
    code=r.json()['code']
    assert client.post('/v1/register/result',headers={'Authorization':'Bearer app2-secret'},json={'code':code}).status_code==410
    result=client.post('/v1/register/result',headers=account,json={'code':code})
    assert result.status_code==200 and not result.json()['authenticated']
    assert client.post('/v1/register/result',headers=account,json={'code':code}).status_code==410
    assert client.post('/v1/flow/complete',headers=h,json={'confirmed':True}).status_code==410
    with storage.db() as c:
        row=c.execute('SELECT * FROM profiles').fetchone()
        assert b'embeddings' not in row['encrypted']
        assert len(storage.decrypt(row['encrypted'],row['fid'])['embeddings'])==9
        assert c.execute('SELECT payload FROM flows WHERE token=?',(storage.digest(token),)).fetchone()[0] is None


def test_reregister_cancel_and_atomic_replace(client,account,monkeypatch):
    fid=enroll(client,account,monkeypatch)
    with storage.db() as c: old=c.execute('SELECT encrypted FROM profiles').fetchone()[0]
    token,h=management(client,account,fid,'reregister');accept(client,h)
    assert client.post('/v1/flow/complete',headers=h,json={'confirmed':True}).status_code==409
    assert client.post('/v1/flow/cancel',headers=h,json={}).status_code==200
    with storage.db() as c: assert c.execute('SELECT encrypted FROM profiles').fetchone()[0]==old
    token,h=management(client,account,fid,'reregister');accept(client,h);scan(client,token,h,monkeypatch)
    assert client.post('/v1/flow/complete',headers=h,json={'confirmed':True}).status_code==200
    with storage.db() as c:
        row=c.execute('SELECT * FROM profiles').fetchone()
        assert row['fid']==fid and row['revision']==2 and row['encrypted']!=old


def test_delete_requires_grant_and_confirmation(client,account,monkeypatch):
    fid=enroll(client,account,monkeypatch)
    assert client.post('/v1/delete/request',headers=account,json={'account':'user1','fid':fid}).status_code==403
    token,h=management(client,account,fid,'delete')
    assert client.post('/v1/flow/complete',headers=h,json={'confirmed':False}).status_code==400
    assert client.post('/v1/flow/complete',headers=h,json={'confirmed':True}).status_code==200
    with storage.db() as c:
        assert c.execute('SELECT count(*) FROM profiles').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM consents WHERE withdrawn IS NULL').fetchone()[0]==0


def test_glasses_requires_eighteen_samples(client,account,monkeypatch):
    token,h=request(client,account);accept(client,h,True)
    scan(client,token,h,monkeypatch)
    assert client.post('/v1/flow/complete',headers=h,json={'confirmed':True}).status_code==409
    for i in range(9,18):
        allow_next(token)
        r=client.post('/v1/flow/frame',headers=h,json={'image':f'test-frame-{i}','sequence':i})
        assert r.status_code==200,r.text
    assert client.post('/v1/flow/complete',headers=h,json={'confirmed':True}).status_code==200


def test_expiry_policy_change_and_revocation(client,account):
    token,h=request(client,account);accept(client,h)
    with storage.db() as c: c.execute("INSERT INTO policies(body,created) VALUES('{}',?)",(time.time(),))
    assert client.post('/v1/flow/frame',headers=h,json={'image':'invalid-image','sequence':0}).status_code==409
    with storage.db() as c: c.execute('UPDATE api_keys SET revoked=?',(time.time(),))
    assert client.get('/v1/flow',headers=h).status_code==410
    assert client.post('/v1/register/request',headers=account,json={'account':'user2'}).status_code==401


def test_auth_never_succeeds_without_pad(client,account,monkeypatch):
    fid=enroll(client,account,monkeypatch)
    token,h=request(client,account,'authenticate',fid=fid);accept(client,h)
    r=client.post('/v1/authenticate/image',headers=h,json={'image':'test-frame-0','sequence':0})
    assert r.status_code==200 and r.json()['authenticated'] is False
    r=client.post('/v1/flow/complete',headers=h,json={'confirmed':True})
    assert r.status_code==503 and r.json()['detail']['code']=='PAD_NOT_VALIDATED'
    with storage.db() as c: assert c.execute('SELECT count(*) FROM results').fetchone()[0]==0


def test_websocket_consent_and_origin(client,account,monkeypatch):
    fid=enroll(client,account,monkeypatch)
    token,h=request(client,account,'authenticate',fid=fid)
    with client.websocket_connect('ws://127.0.0.1/v1/authenticate/live',headers={'Origin':'http://127.0.0.1'}) as ws:
        ws.send_json({'token':token})
        assert ws.receive_json()['error']['code']=='CONSENT_REQUIRED'
    accept(client,h)
    with client.websocket_connect('ws://127.0.0.1/v1/authenticate/live',headers={'Origin':'http://127.0.0.1'}) as ws:
        ws.send_json({'token':token})
        result=ws.receive_json();assert result['challenge'] in ('left','right','up') and not result['authenticated']
        ws.send_json({'image':'test-frame-0','sequence':0})
        assert ws.receive_json()['authenticated'] is False


def test_replay_rejected(client,account,monkeypatch):
    token,h=request(client,account);accept(client,h)
    monkeypatch.setattr('facesign.api.engine.extract',lambda image:{'embedding':[1.]+[0.]*127,'pose':[0,.5],'quality':{}})
    data={'image':'same-frame-1','sequence':0}
    assert client.post('/v1/flow/frame',headers=h,json=data).status_code==200
    allow_next(token)
    assert client.post('/v1/flow/frame',headers=h,json=data).status_code==409
    data['sequence']=1
    assert client.post('/v1/flow/frame',headers=h,json=data).status_code==409


def test_body_limit_and_errors_do_not_echo(client):
    r=client.post('/v1/flow/frame',content=b'x'*3_000_001)
    assert r.status_code==413
    r=client.post('/v1/flow/frame',json={'image':'secret-image','sequence':'secret-value'})
    assert r.status_code==422 and 'secret' not in r.text
    assert client.get('/v1/status',headers={'Host':'evil.example'}).status_code==400


def test_scopes_and_rate_limit(client,account):
    with storage.db() as c: c.execute("UPDATE api_keys SET scopes='[\"authenticate\"]' WHERE id='app1'")
    assert client.post('/v1/register/request',headers=account,json={'account':'a'}).status_code==403
    assert all(storage.limit('test-bucket',2) for _ in range(2))
    assert not storage.limit('test-bucket',2)


def test_expired_session_and_grant_replay(client,account,monkeypatch):
    fid=enroll(client,account,monkeypatch)
    g=client.post('/v1/management-grants',headers=account,json={'account':'user1','fid':fid}).json()['grant']
    token,h=request(client,account,'delete',fid=fid,grant=g)
    assert client.post('/v1/delete/request',headers=account,json={'account':'user1','fid':fid,'grant':g}).status_code==403
    with storage.db() as c: c.execute('UPDATE flows SET expires=0 WHERE token=?',(storage.digest(token),))
    assert client.post('/v1/flow/complete',headers=h,json={'confirmed':True}).status_code==410
    with storage.db() as c: assert c.execute('SELECT count(*) FROM profiles').fetchone()[0]==1


def test_concurrent_result_only_one_winner(client,account,monkeypatch):
    token,h=request(client,account);accept(client,h);scan(client,token,h,monkeypatch)
    code=client.post('/v1/flow/complete',headers=h,json={'confirmed':True}).json()['code']
    def exchange(_):
        return client.post('/v1/register/result',headers=account,json={'code':code}).status_code
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool: statuses=list(pool.map(exchange,range(4)))
    assert sorted(statuses)==[200,410,410,410]


def test_concurrent_reregistration_keeps_winning_profile(client,account,monkeypatch):
    fid=enroll(client,account,monkeypatch)
    a,ha=management(client,account,fid,'reregister');b,hb=management(client,account,fid,'reregister')
    accept(client,ha);accept(client,hb);scan(client,a,ha,monkeypatch);scan(client,b,hb,monkeypatch)
    assert client.post('/v1/flow/complete',headers=ha,json={'confirmed':True}).status_code==200
    assert client.post('/v1/flow/complete',headers=hb,json={'confirmed':True}).status_code==409
    with storage.db() as c: assert c.execute('SELECT revision FROM profiles').fetchone()[0]==2


def test_quality_failure_leaves_original_profile(client,account,monkeypatch):
    fid=enroll(client,account,monkeypatch)
    with storage.db() as c: original=c.execute('SELECT encrypted FROM profiles').fetchone()[0]
    token,h=management(client,account,fid,'reregister');accept(client,h)
    def reject(image): raise VisionError('품질이 낮습니다.')
    monkeypatch.setattr('facesign.api.engine.extract',reject)
    assert client.post('/v1/flow/frame',headers=h,json={'image':'test-frame-0','sequence':0}).status_code==422
    with storage.db() as c: assert c.execute('SELECT encrypted FROM profiles').fetchone()[0]==original


def test_admin_management_protected_and_revoke_cancels(client,account):
    import server
    assert client.get('/consolemanager/operations').status_code==401
    with storage.db() as c: c.execute('INSERT INTO admin VALUES(1,?,?)',('operator',server.ph.hash('a-safe-test-password')))
    assert client.post('/consolemanager/login',data={'username':'operator','password':'a-safe-test-password'}).status_code==200
    token,h=request(client,account);accept(client,h)
    r=client.post('/consolemanager/keys/revoke',data={'key_id':'app1'})
    assert r.status_code==200
    assert client.get('/v1/flow',headers=h).status_code==410
    assert client.post('/consolemanager/keys',headers={'Origin':'https://evil.example'},data={'name':'x','scopes':'register'}).status_code==403


def test_admin_withdrawal_after_revoked_api_key(client,account,monkeypatch):
    import server
    fid=enroll(client,account,monkeypatch)
    with storage.db() as c:
        c.execute('INSERT INTO admin VALUES(1,?,?)',('operator',server.ph.hash('a-safe-test-password')))
        c.execute('UPDATE api_keys SET revoked=?',(time.time(),))
    client.post('/consolemanager/login',data={'username':'operator','password':'a-safe-test-password'})
    path=f'/consolemanager/profiles/{fid}/delete'
    assert client.post(path,data={'password':'wrong','confirmed':'yes'}).status_code==403
    assert client.post(path,data={'password':'a-safe-test-password','confirmed':'yes'}).status_code==200
    with storage.db() as c: assert c.execute('SELECT count(*) FROM profiles').fetchone()[0]==0
