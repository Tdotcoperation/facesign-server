import secrets, sqlite3, time, html, hashlib, json, os, asyncio
from contextlib import asynccontextmanager
from facesign import VERSION
from facesign.storage import db, initialize, DATA, DB, cleanup, master_key, limit, audit
from facesign.api import router
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parent
initialize()
master_key()
ph = PasswordHasher()

@asynccontextmanager
async def lifespan(app):
    async def maintenance():
        while True:
            with db() as c:
                cleanup(c)
            await asyncio.sleep(30)
    worker = asyncio.create_task(maintenance())
    yield
    worker.cancel()
    try:
        await worker
    except asyncio.CancelledError:
        pass

app = FastAPI(title="Polaris Facesign", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", *filter(None, os.environ.get("FACESIGN_HOSTS", "").split(","))])

def configured():
    with db() as c:
        return c.execute("SELECT 1 FROM admin").fetchone() is not None

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def logged_in(req):
    with db() as c:
        return c.execute("SELECT 1 FROM sessions WHERE token=? AND expires>?", (digest(req.cookies.get("facesign_session", "")),time.time())).fetchone() is not None

def local(req):
    if req.client is None or req.client.host not in ("127.0.0.1","::1"):
        raise HTTPException(403)
    origin = req.headers.get("origin")
    if req.method == "POST" and origin != str(req.base_url).rstrip("/"):
        raise HTTPException(403, "원래 관리자 페이지에서 다시 시도해 주세요.")

def page(body):
    return HTMLResponse("""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Polaris Facesign</title><link rel="stylesheet" href="/assets/app.css"><script src="/assets/theme.js" defer></script><main><button type="button" id="theme" class="theme" aria-label="테마 변경">◐</button><small>POLARIS / FACESIGN</small>"""+body+"</main></html>",headers={"Cache-Control":"no-store","X-Frame-Options":"DENY","Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})

@app.get("/")
def root():
    return RedirectResponse("/consolemanager")

@app.get("/consolemanager")
def console(req:Request):
    local(req)
    if not configured():
        return RedirectResponse("/consolemanager/setup")
    if not logged_in(req):
        return RedirectResponse("/consolemanager/login")
    return page('<h1>관리자 콘솔</h1><p>서버 실행 중 · v0.3.0-alpha</p><div class="notice">실제 얼굴 특징 추출 및 실험용 등록을 지원합니다. 정확도와 위조 탐지는 미검증 상태이며 로그인 인증 성공은 차단됩니다.</div><p><a href="/consolemanager/operations">API 키 · FID · 진단 · 백업</a></p><p><a href="/consolemanager/privacy">운영자 정보 및 생체정보 처리 동의서 설정</a></p><p><a href="/consolemanager/consents">동의서 버전 관리</a></p><form method="post" action="/consolemanager/logout"><button>로그아웃</button></form>')

@app.get("/consolemanager/setup")
def setup(req:Request):
    local(req)
    if configured():
        return RedirectResponse("/consolemanager")
    return page('<h1>관리자 계정을 설정해 주세요.</h1><form method="post"><label for="username">아이디</label><input id="username" name="username" required maxlength="64" autocomplete="username"><label for="password">비밀번호</label><input id="password" name="password" type="password" required minlength="12" maxlength="256" autocomplete="new-password"><label for="confirm">비밀번호 확인</label><input id="confirm" name="confirm" type="password" required autocomplete="new-password"><button>설정 완료</button></form>')

@app.post("/consolemanager/setup")
def save(req:Request,username:str=Form(...),password:str=Form(...),confirm:str=Form(...)):
    local(req)
    if not 1<=len(username.strip())<=64 or not 12<=len(password)<=256 or password!=confirm:
        raise HTTPException(400,"아이디 또는 비밀번호를 확인해 주세요.")
    with db() as c:
        try:
            c.execute("INSERT INTO admin VALUES(1,?,?)",(username.strip(),ph.hash(password)))
        except sqlite3.IntegrityError:
            raise HTTPException(409,"관리자 계정이 이미 설정되어 있습니다.")
    return RedirectResponse("/consolemanager/login",303)

@app.get("/consolemanager/login")
def login(req:Request):
    local(req)
    return page('<h1>관리자 로그인</h1><form method="post"><label for="username">아이디</label><input id="username" name="username" required autocomplete="username"><label for="password">비밀번호</label><input id="password" name="password" type="password" required autocomplete="current-password"><button>로그인</button></form>')


@app.post("/consolemanager/login")
def authenticate(req:Request,username:str=Form(...),password:str=Form(...)):
    local(req)
    now=time.time()
    if not limit("admin-login", 5):
        raise HTTPException(429,"잠시 후 다시 로그인해 주세요.")
    with db() as c:
        row=c.execute("SELECT username,password FROM admin WHERE id=1").fetchone()
        try:
            valid=bool(row and row[0]==username and len(password)<=256 and ph.verify(row[1],password))
        except VerificationError:
            valid=False
        if not valid:
            raise HTTPException(401,"아이디 또는 비밀번호를 확인해 주세요.")
        token=secrets.token_urlsafe(32)
        c.execute("DELETE FROM sessions WHERE expires<=?",(now,))
        c.execute("INSERT INTO sessions VALUES(?,?)",(digest(token),now+3600))
    response=RedirectResponse("/consolemanager",303)
    response.set_cookie("facesign_session",token,httponly=True,samesite="strict",max_age=3600,secure=req.url.scheme=="https")
    return response

@app.post("/consolemanager/logout")
def logout(req:Request):
    local(req)
    with db() as c:
        c.execute("DELETE FROM sessions WHERE token=?",(digest(req.cookies.get("facesign_session","")),))
    response=RedirectResponse("/consolemanager/login",303)
    response.delete_cookie("facesign_session")
    return response

@app.get("/v1/status")
def status():
    from facesign.vision import engine
    return {"status": "RUNNING", "biometric_engine": "LOADED" if engine.detector is not None else "NOT_LOADED", "version": VERSION, "authentication_available": False, "pad": "UNAVAILABLE", "production_ready": False}

@app.get("/v1/version")
def version():
    return {"version": VERSION}

POLICY_FIELDS = {
    "operator": ("운영자 이름 또는 기관명", 200),
    "contact": ("개인정보 문의 연락처", 300),
    "purpose": ("처리 목적", 2000),
    "retention": ("보유 기간 및 파기 기준", 2000),
    "recipients": ("제3자 제공 및 위탁 여부와 범위", 2000),
    "withdrawal": ("동의 철회 및 삭제 요청 방법", 2000),
}
def require_admin(req):
    local(req)
    if not logged_in(req):
        raise HTTPException(401, "관리자로 로그인해 주세요.")

def latest_policy():
    with db() as c:
        row = c.execute("SELECT version,body FROM policies ORDER BY version DESC LIMIT 1").fetchone()
    return (row[0], json.loads(row[1])) if row else (0, {})

@app.get("/consolemanager/privacy")
def privacy(req: Request):
    require_admin(req)
    version, values = latest_policy()
    fields = "".join('<label>'+html.escape(label)+'</label><textarea name="'+key+'" required maxlength="'+str(limit)+'" style="width:100%;min-height:80px;border-radius:12px;background:#17191e;color:white;padding:12px;border:1px solid #454952">'+html.escape(values.get(key,""))+'</textarea>' for key,(label,limit) in POLICY_FIELDS.items())
    return page('<h1>운영자 정보 및 동의서 설정</h1><p>실제 처리 정책에 맞게 작성해 주세요. 저장할 때마다 새로운 동의서 버전이 생성됩니다.</p><p>현재 버전: '+str(version)+'</p><form method="post">'+fields+'<button>새 동의서 버전 저장</button></form><p><a href="/consolemanager">관리자 콘솔</a></p>')

@app.post("/consolemanager/privacy")
async def privacy_save(req: Request):
    require_admin(req)
    form = await req.form()
    values = {}
    for key,(_,limit) in POLICY_FIELDS.items():
        value = form.get(key,"")
        if not isinstance(value,str) or not 1 <= len(value.strip()) <= limit:
            raise HTTPException(400,"모든 정책 항목을 입력해 주세요.")
        values[key] = value.strip()
    with db() as c:
        c.execute("INSERT INTO policies(body,created) VALUES(?,?)",(json.dumps(values,ensure_ascii=False),time.time()))
    return RedirectResponse("/consolemanager/consents",303)

@app.get("/consolemanager/consents")
def consents(req: Request):
    require_admin(req)
    with db() as c:
        rows=c.execute("SELECT version,created FROM policies ORDER BY version DESC").fetchall()
    versions="".join("<li>v"+str(v)+" · "+time.strftime("%Y-%m-%d %H:%M:%S UTC",time.gmtime(t))+"</li>" for v,t in rows)
    return page('<h1>동의서 버전 관리</h1><p>동의서 버전입니다. 실제 사용자 동의 및 철회 기록은 운영 관리 화면에서 확인해 주세요.</p><ul>'+versions+'</ul><p><a href="/consolemanager/privacy">동의서 설정</a></p><p><a href="/register">신규 등록 동의서 미리보기</a></p><p><a href="/reregister">재등록 동의서 미리보기</a></p>')

@app.get("/register")
@app.get("/reregister")
def consent_preview(req: Request):
    require_admin(req)
    version,values=latest_policy()
    if not version:
        return page('<h1>동의서 설정 필요</h1><p>운영자가 처리 정책을 먼저 설정해야 합니다.</p><a href="/consolemanager/privacy">설정하기</a>')
    sections="".join("<h3>"+html.escape(label)+"</h3><p style='white-space:pre-wrap'>"+html.escape(values[key])+"</p>" for key,(label,_) in POLICY_FIELDS.items())
    mode="재등록" if req.url.path=="/reregister" else "신규 등록"
    return page('<h1>'+mode+'</h1><div role="dialog" aria-modal="true" aria-labelledby="consent-title" class="notice"><h2 id="consent-title">생체정보 수집 및 이용 동의</h2><p>동의서 v'+str(version)+' · 관리자 미리보기</p><div style="max-height:350px;overflow:auto"><h3>처리 예정 항목</h3><p>얼굴 영상, 얼굴 특징 데이터, FID, 안경 착용 여부</p>'+sections+'<h3>동의 거부</h3><p>동의를 거부할 수 있습니다. 거부하면 얼굴 등록을 진행할 수 없습니다.</p></div><p>관리자용 미리보기입니다. 실제 등록은 API에서 발급한 전용 요청 페이지에서 진행해 주세요.</p><button disabled style="opacity:.5">관리자 미리보기에서는 촬영하지 않습니다</button><p><a href="/consolemanager/consents">닫기</a></p></div>')

from facesign.web import install_admin
from facesign.middleware import SafetyMiddleware
install_admin(app, require_admin, page)
app.include_router(router)
app.mount("/assets", StaticFiles(directory=ROOT / "assets"), name="assets")
app.mount("/sdk", StaticFiles(directory=ROOT / "sdk"), name="sdk")
app.add_middleware(SafetyMiddleware)
