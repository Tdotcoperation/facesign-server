import secrets, sqlite3, time, html, hashlib
from pathlib import Path
from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
DB = DATA / "console.sqlite3"
ph = PasswordHasher()
app = FastAPI(title="Polaris Facesign", version="0.1.0-alpha", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
def db():
    c = sqlite3.connect(DB)
    c.execute("CREATE TABLE IF NOT EXISTS admin (id INTEGER PRIMARY KEY CHECK(id=1), username TEXT NOT NULL, password TEXT NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, expires REAL NOT NULL)")
    c.commit()
    return c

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
        raise HTTPException(403, "Invalid origin")

def page(body):
    return HTMLResponse("""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Polaris Facesign</title><style>
    :root{color-scheme:dark}*{box-sizing:border-box}body{font-family:system-ui,sans-serif;background:#101114;color:#eef0f4;display:grid;place-items:center;min-height:100vh;margin:0;padding:24px}main{width:min(100%,520px);background:#202228;border:1px solid #34363e;border-radius:28px;padding:32px}h1{font-size:26px}p{color:#aeb4c0;line-height:1.7}label{display:block;margin:16px 0 6px}input,button{width:100%;padding:15px;border-radius:14px;border:1px solid #454952;font:inherit}input{background:#17191e;color:white}button{margin-top:20px;background:#3182f6;color:white;border:0;cursor:pointer}small{color:#aeb4c0}.notice{padding:15px;background:#292c35;border-radius:14px}a{color:#60a5fa}</style><main><small>POLARIS / FACESIGN</small>"""+body+"</main></html>",headers={"Cache-Control":"no-store","X-Frame-Options":"DENY","Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})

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
    return page('<h1>관리자 콘솔</h1><p>서버 실행 중 · v0.1.0-alpha</p><div class="notice">생체인증 엔진 미연결. 등록 및 인식은 비활성화되어 있습니다.</div><form method="post" action="/consolemanager/logout"><button>로그아웃</button></form>')

@app.get("/consolemanager/setup")
def setup(req:Request):
    local(req)
    if configured():
        return RedirectResponse("/consolemanager")
    return page('<h1>관리자 계정을 설정해 주세요.</h1><form method="post"><label>아이디</label><input name="username" required maxlength="64" autocomplete="username"><label>비밀번호</label><input name="password" type="password" required minlength="12" maxlength="256" autocomplete="new-password"><label>비밀번호 확인</label><input name="confirm" type="password" required autocomplete="new-password"><button>설정 완료</button></form>')

@app.post("/consolemanager/setup")
def save(req:Request,username:str=Form(...),password:str=Form(...),confirm:str=Form(...)):
    local(req)
    if not 1<=len(username.strip())<=64 or not 12<=len(password)<=256 or password!=confirm:
        raise HTTPException(400,"Invalid credentials")
    with db() as c:
        try:
            c.execute("INSERT INTO admin VALUES(1,?,?)",(username.strip(),ph.hash(password)))
        except sqlite3.IntegrityError:
            raise HTTPException(409,"Already configured")
    return RedirectResponse("/consolemanager/login",303)

@app.get("/consolemanager/login")
def login(req:Request):
    local(req)
    return page('<h1>관리자 로그인</h1><form method="post"><label>아이디</label><input name="username" required autocomplete="username"><label>비밀번호</label><input name="password" type="password" required autocomplete="current-password"><button>로그인</button></form>')

attempts=[]
@app.post("/consolemanager/login")
def authenticate(req:Request,username:str=Form(...),password:str=Form(...)):
    local(req)
    now=time.time()
    attempts[:]=[t for t in attempts if now-t<60]
    if len(attempts)>=5:
        raise HTTPException(429,"Try again later")
    attempts.append(now)
    with db() as c:
        row=c.execute("SELECT username,password FROM admin WHERE id=1").fetchone()
        try:
            valid=bool(row and row[0]==username and len(password)<=256 and ph.verify(row[1],password))
        except VerificationError:
            valid=False
        if not valid:
            raise HTTPException(401,"Invalid credentials")
        token=secrets.token_urlsafe(32)
        c.execute("DELETE FROM sessions WHERE expires<=?",(now,))
        c.execute("INSERT INTO sessions VALUES(?,?)",(digest(token),now+3600))
    response=RedirectResponse("/consolemanager",303)
    response.set_cookie("facesign_session",token,httponly=True,samesite="strict",max_age=3600)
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
    return {"status":"RUNNING","biometric_engine":"UNAVAILABLE","version":"0.1.0-alpha"}

@app.get("/v1/version")
def version():
    return {"version":"0.1.0-alpha"}

@app.post("/v1/{operation}/request")
@app.post("/v1/{operation}/result")
def unavailable(operation:str):
    raise HTTPException(503,"Biometric engine is not configured")
