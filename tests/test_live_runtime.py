"""Real subprocess/network tests, no camera or fake authentication success."""
import datetime
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import ssl

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT=Path(__file__).resolve().parents[1]


def launch(folder,extra=None):
    env={**os.environ,'FACESIGN_DATA_DIR':str(folder),'FACESIGN_NO_TRAY':'1','FACESIGN_NO_BROWSER':'1',**(extra or {})}
    folder.mkdir(exist_ok=True)
    output=(folder/'process.log').open('ab')
    p=subprocess.Popen([sys.executable,str(ROOT/'launcher.py')],cwd=ROOT,env=env,stdout=output,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    output.close()
    return p


def ready(folder,context=None):
    scheme='https' if context else 'http'
    for _ in range(100):
        try:
            port=json.loads((folder/'server.json').read_text())['port']
            with urllib.request.urlopen(f'{scheme}://127.0.0.1:{port}/v1/status',context=context,timeout=.5) as r:
                assert json.load(r)['production_ready'] is False
            return port
        except (OSError,ValueError,KeyError): time.sleep(.1)
    raise AssertionError((folder/'process.log').read_text(encoding='utf-8',errors='replace'))


def test_real_launcher_duplicate_crash_and_restart(tmp_path):
    p=launch(tmp_path)
    try:
        port=ready(tmp_path)
        second=launch(tmp_path);assert second.wait(timeout=10)==1
        p.kill();p.wait(timeout=10)
        assert (tmp_path/'running.json').exists()
        p=launch(tmp_path);assert ready(tmp_path)==port
        log=(tmp_path/'server.log').read_text(encoding='utf-8')
        assert '정상적으로 종료되지' in log
    finally:
        if p.poll() is None: p.kill();p.wait(timeout=10)


def test_real_tls_listener(tmp_path):
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'localhost')])
    now=datetime.datetime.now(datetime.timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(minutes=1)).not_valid_after(now+datetime.timedelta(days=1)).add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1')),x509.DNSName('localhost')]),critical=False).sign(key,hashes.SHA256()))
    certpath=tmp_path/'cert.pem';keypath=tmp_path/'key.pem'
    certpath.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    keypath.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    context=ssl.create_default_context(cafile=str(certpath))
    p=launch(tmp_path,{'FACESIGN_TLS_CERT':str(certpath),'FACESIGN_TLS_KEY':str(keypath),'FACESIGN_HOSTS':'127.0.0.1'})
    try:
        port=ready(tmp_path,context)
        with urllib.request.urlopen(f'https://127.0.0.1:{port}/v1/status',context=context) as response:
            assert 'max-age' in response.headers['Strict-Transport-Security']
        from websockets.sync.client import connect
        with connect(f'wss://127.0.0.1:{port}/v1/authenticate/live',ssl=context,origin=f'https://127.0.0.1:{port}',proxy=None) as ws:
            ws.send(json.dumps({'token':'invalid-test-token'}))
            assert json.loads(ws.recv())['error']['code']=='SESSION_EXPIRED'
    finally:
        if p.poll() is None: p.kill();p.wait(timeout=10)
