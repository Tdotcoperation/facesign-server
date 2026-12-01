import html
import json
import secrets
import time
from pathlib import Path
from fastapi import Request, Form, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from . import VERSION
from .storage import db, digest, audit, limit
from .api import SCOPES


def install_admin(app, require_admin, page):
    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # FastAPI's default detail can echo an uploaded image or secret.
        return JSONResponse({"detail": {"code": "INVALID_REQUEST", "message": "요청 형식과 필수 항목을 확인해 주세요."}}, status_code=422)

    @app.get("/flow")
    def flow_page():
        return FileResponse(Path(__file__).resolve().parents[1] / "assets/flow.html", headers={"Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; media-src 'self' blob:; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})

    @app.get("/consolemanager/operations")
    def operations(req: Request):
        require_admin(req)
        with db() as c:
            keys = c.execute("SELECT id,name,scopes,revoked FROM api_keys ORDER BY created DESC").fetchall()
            profiles = c.execute("SELECT fid,owner,account,revision FROM profiles ORDER BY updated DESC LIMIT 100").fetchall()
            consents = c.execute("SELECT policy,operation,accepted,withdrawn FROM consents ORDER BY id DESC LIMIT 100").fetchall()
            events = c.execute("SELECT created,event,subject FROM audit ORDER BY id DESC LIMIT 100").fetchall()
            integrity = c.execute("PRAGMA quick_check").fetchone()[0]
        esc = lambda v: html.escape(str(v))
        key_rows = "".join('<li>'+esc(k["name"])+" · "+esc(k["scopes"])+(' · 폐기됨' if k["revoked"] else '<form method="post" action="/consolemanager/keys/revoke"><input type="hidden" name="key_id" value="'+esc(k["id"])+'"><button>이 키를 폐기하기</button></form>')+'</li>' for k in keys)
        profile_rows = "".join('<tr><td>'+esc(p["fid"])+'</td><td>'+esc(p["account"])+'</td><td>'+str(p["revision"])+ '<br><a href="/consolemanager/profiles/'+esc(p["fid"])+ '/delete">삭제하기</a></td></tr>' for p in profiles)
        consent_rows = "".join('<li>v'+str(c["policy"])+" · "+esc(c["operation"])+" · "+time.strftime("%Y-%m-%d %H:%M UTC",time.gmtime(c["accepted"]))+(" · 철회됨" if c["withdrawn"] else " · 동의됨")+'</li>' for c in consents)
        logs = "".join('<li>'+esc(time.strftime("%Y-%m-%d %H:%M UTC",time.gmtime(e["created"])))+" · "+esc(e["event"])+" · "+esc(e["subject"])+"</li>" for e in events)
        return page('''<h1>운영 관리</h1><p>v'''+VERSION+''' · 정확도 및 위조 방지 검증 전입니다.</p><p><a href="/consolemanager">관리자 콘솔</a> · <a href="/consolemanager/diagnostics">시스템 진단</a></p><h2>API 키</h2><p>키는 신뢰할 수 있는 연동 서버에서만 보관해 주세요. 브라우저에 넣지 마세요.</p><form method="post" action="/consolemanager/keys"><label>연동 서비스 이름</label><input name="name" required maxlength="80"><label>권한 (쉼표로 구분)</label><input name="scopes" value="register,authenticate,manage" required><button>키를 발급하기</button></form><ul>'''+key_rows+'''</ul><h2>FID 목록</h2><p>최근 100건입니다. 삭제와 재등록은 연결된 서비스에서 본인 확인 후 요청해 주세요.</p><table><tr><th>FID</th><th>계정</th><th>리비전</th></tr>'''+profile_rows+'''</table><h2>동의 및 철회 기록</h2><ul>'''+consent_rows+'''</ul><h2>암호화 백업</h2><p>백업 비밀번호를 안전한 곳에 별도로 보관해 주세요. 복구는 서버 종료 후 RESTORE.cmd에서 진행해 주세요. 복구 시 과거 삭제 데이터의 부활을 방지하기 위해 생체 프로필은 복구하지 않으며 다시 동의하고 등록해야 합니다.</p><form method="post" action="/consolemanager/backup"><label>백업 비밀번호 (16자 이상)</label><input type="password" name="password" minlength="16" maxlength="256" required><button>암호화 백업을 다운로드하기</button></form><h2>상태 및 감사 로그</h2><p>데이터베이스 검사: '''+esc(integrity)+'''</p><ul>'''+logs+'''</ul>''')

    @app.post("/consolemanager/keys")
    def create_key(req: Request, name: str = Form(...), scopes: str = Form(...)):
        require_admin(req)
        selected = sorted(set(scopes.split(",")))
        if not 1 <= len(name.strip()) <= 80 or not selected or not set(selected) <= SCOPES:
            raise HTTPException(400, "이름과 API 권한을 확인해 주세요.")
        token = "fsk_"+secrets.token_urlsafe(32)
        key_id = secrets.token_urlsafe(16)
        with db() as c:
            c.execute("INSERT INTO api_keys VALUES(?,?,?,?,?,NULL)", (key_id, name.strip(), digest(token), json.dumps(selected), time.time()))
            audit(c, "key_issued", key_id)
        return page('<h1>API 키가 발급되었습니다.</h1><p>이 화면에서 한 번만 표시됩니다. 안전하게 보관해 주세요.</p><pre>'+token+'</pre><p>키 ID: '+key_id+'</p><a href="/consolemanager/operations">운영 관리로 돌아가기</a>')

    @app.get("/consolemanager/profiles/{fid}/delete")
    def delete_confirmation(fid: str, req: Request):
        require_admin(req)
        return page('<h1>생체정보 삭제를 확인해 주세요.</h1><p>사용자의 철회 요청을 확인한 뒤 진행해 주세요. 이 작업은 되돌릴 수 없습니다.</p><pre>'+html.escape(fid)+'</pre><form method="post"><label>관리자 비밀번호</label><input type="password" name="password" required maxlength="256"><label><input type="checkbox" name="confirmed" value="yes" required> 해당 생체정보를 영구 삭제합니다.</label><button>확인하고 삭제하기</button></form>')

    @app.post("/consolemanager/profiles/{fid}/delete")
    def admin_delete(fid: str, req: Request, password: str = Form(...), confirmed: str = Form(...)):
        require_admin(req)
        if not limit("admin-delete", 5):
            raise HTTPException(429, "잠시 후 다시 시도해 주세요.")
        from argon2 import PasswordHasher
        from argon2.exceptions import VerificationError
        with db(immediate=True) as c:
            admin = c.execute("SELECT password FROM admin WHERE id=1").fetchone()
            try:
                verified = confirmed == "yes" and len(password) <= 256 and PasswordHasher().verify(admin[0], password)
            except (VerificationError, TypeError):
                verified = False
            if not verified:
                raise HTTPException(403, "관리자 비밀번호와 삭제 확인 항목을 확인해 주세요.")
            profile = c.execute("SELECT * FROM profiles WHERE fid=?", (fid,)).fetchone()
            if not profile:
                raise HTTPException(404, "프로필을 찾을 수 없습니다.")
            c.execute("DELETE FROM profiles WHERE fid=?", (fid,))
            c.execute("DELETE FROM flows WHERE owner=? AND account=?", (profile["owner"],profile["account"]))
            c.execute("DELETE FROM results WHERE fid=?", (fid,))
            c.execute("DELETE FROM grants WHERE fid=?", (fid,))
            c.execute("UPDATE consents SET withdrawn=? WHERE owner=? AND account=? AND withdrawn IS NULL", (time.time(),profile["owner"],profile["account"]))
            audit(c, "profile_deleted_by_admin")
        return RedirectResponse("/consolemanager/operations",303)

    @app.post("/consolemanager/keys/revoke")
    def revoke(req: Request, key_id: str = Form(...)):
        require_admin(req)
        with db(immediate=True) as c:
            c.execute("UPDATE api_keys SET revoked=? WHERE id=?", (time.time(), key_id))
            c.execute("DELETE FROM flows WHERE owner=?", (key_id,))
            c.execute("DELETE FROM grants WHERE owner=?", (key_id,))
            c.execute("DELETE FROM results WHERE owner=?", (key_id,))
            audit(c, "key_revoked", key_id)
        return RedirectResponse("/consolemanager/operations",303)

    @app.get("/consolemanager/diagnostics")
    def diagnostics(req: Request):
        require_admin(req)
        from .models import MODELS, verified_path
        state = {}
        for name in MODELS:
            try:
                verified_path(name)
                state[name] = "해시 검사 통과"
            except RuntimeError as exc:
                state[name] = str(exc)
        with db() as c:
            integrity = c.execute("PRAGMA quick_check").fetchone()[0]
        return page('<h1>시스템 진단</h1><pre>'+html.escape(json.dumps({"version": VERSION, "database": integrity, "models": state, "passive_pad": "미구현", "glasses_detector": "미구현", "passkey": "미구현", "authentication_success": "차단됨"}, ensure_ascii=False, indent=2))+'</pre><a href="/consolemanager/operations">운영 관리로 돌아가기</a>')

    @app.post("/consolemanager/backup")
    def backup(req: Request, password: str = Form(...)):
        require_admin(req)
        if not 16 <= len(password) <= 256:
            raise HTTPException(400, "백업 비밀번호를 16~256자로 입력해 주세요.")
        if not limit("backup", 2, 60):
            raise HTTPException(429, "잠시 후 백업을 다시 시도해 주세요.")
        from .backup import create_backup
        from fastapi.responses import Response
        return Response(create_backup(password), media_type="application/octet-stream", headers={"Content-Disposition": 'attachment; filename="facesign-backup.fsb"'})
